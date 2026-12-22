"""Kiwi.com'un resmi uçuş arama sunucusu (mcp.kiwi.com).

Kiwi.com bu sunucuyu yapay zekâ asistanları için açtı; anahtar ya da hesap gerekmez. Sunucu MCP
protokolüyle konuşur, tek araç kullanılır: search-flight.

- Valiz: `adults_hold_bags` (20 kg bagaj) ve `adults_hand_bags` (kabin valizi) verilince fiyat bu
  valizleri içerir; yanıttaki `baggage` alanı da neyin dahil olduğunu söyler.
- Birden fazla havalimanı virgülle verilebilir (IST,SAW).
- Bir istek tarih aralığı kapsayabilir; en ucuz 15 sonuç döner. Sorgu sayısını azaltmak için aynı
  güzergahta birkaç günlük pencere tek istekle çekilir, eksik kalan gün ayrıca sorulur.
- Ayrı biletli aktarmalar (virtual interlining) varsayılan olarak kapalıdır; bağlantı kaçarsa
  havayolu sorumluluk almaz.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from urllib.parse import quote

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest, log

URL = "https://mcp.kiwi.com"
TIMEOUT = 60

# Kiwi bileti aracı olarak satar; fiyatına kendi hizmet bedelini ve valiz ücretini ekler. Türk
# havayollarında fark büyük olabiliyor (ör. AJet'te ~5.000 ₺ olan valizli bilet Kiwi'de ~8.700 ₺).
# Bu yüzden her uçuşa havayolunun kendi fiyatına bakılacak bağlantılar eklenir.
AIRLINE_SITES = {
    "VF": ("AJet", "https://ajet.com/tr"),
    "PC": ("Pegasus", "https://www.flypgs.com"),
    "TK": ("Türk Hava Yolları", "https://www.turkishairlines.com/tr-tr/"),
    "XQ": ("SunExpress", "https://www.sunexpress.com/tr-tr/"),
    "W6": ("Wizz Air", "wizz"), "W4": ("Wizz Air", "wizz"), "W9": ("Wizz Air", "wizz"), "5W": ("Wizz Air", "wizz"),
    "FR": ("Ryanair", "ryanair"), "RK": ("Ryanair", "ryanair"),
}


def airline_links(segs: list[dict], origin: str, dest: str, day: str, adults: int) -> list[dict]:
    """Google Flights karşılaştırması + uçuşu yapan havayollarının kendi siteleri."""
    q = quote(f"Flights to {dest} from {origin} on {day} oneway {adults} adult")
    links = [{"name": "Google Flights'ta havayolu fiyatlarını karşılaştır",
              "url": f"https://www.google.com/travel/flights?q={q}&curr=TRY&hl=tr"}]
    seen = set()
    for s in segs:
        code = s.get("carrier")
        if code not in AIRLINE_SITES:
            continue
        name, url = AIRLINE_SITES[code]
        if name in seen:
            continue
        seen.add(name)
        if url == "wizz":
            url = f"https://wizzair.com/tr-tr/booking/select-flight/{origin}/{dest}/{day}/null/{adults}/0/0/null"
        elif url == "ryanair":
            url = (f"https://www.ryanair.com/tr/tr/trip/flights/select?adults={adults}&teens=0&children=0&infants=0"
                   f"&dateOut={day}&isReturn=false&originIata={origin}&destinationIata={dest}")
        links.append({"name": f"{name} sitesinde bak", "url": url})
    return links


def _dmy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


async def _call(args: dict) -> dict:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(URL) as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("search-flight", args)
    if getattr(res, "is_error", getattr(res, "isError", False)):
        text = "".join(getattr(c, "text", "") for c in res.content)
        raise ProviderError(f"Kiwi.com hata döndürdü: {text[:200]}")
    data = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    if not data:
        import json

        text = "".join(getattr(c, "text", "") for c in res.content)
        try:
            data = json.loads(text)
        except ValueError as e:
            raise ProviderError("Kiwi.com yanıtı okunamadı") from e
    if data.get("error"):
        raise ProviderError(f"Kiwi.com: {str(data['error'])[:200]}")
    return data


class KiwiProvider(Provider):
    name = "kiwi"
    mode = "flight"

    def __init__(self, settings, budget, fx):
        super().__init__(settings, budget, fx)
        self.window = max(1, int(settings.get("kiwi_window_days", 3)))
        self.self_transfer = bool(settings.get("kiwi_self_transfer", False))
        self.consecutive_failures = 0
        # (güzergah, valiz, yolcu, aktarma, para birimi) -> {tarih: [teklifler]}
        self._days: dict[tuple, dict[str, list[Offer]]] = {}

    # -- istek ------------------------------------------------------------
    def _args(self, req: SearchRequest, start: date, end: date | None) -> dict:
        args = {
            "flyFrom": req.origin_code,
            "flyTo": req.destination_code,
            "departureDate": _dmy(start),
            "adults": req.passengers,
            "currency": req.currency,
            "locale": "en",
            "sort": "price",
            "allow_self_transfer": self.self_transfer,
        }
        if end and end > start:
            args["departureDateTo"] = _dmy(end)
        if req.bags in ("checked", "both"):
            args["adults_hold_bags"] = [1] * req.passengers
        if req.bags in ("cabin", "both"):
            args["adults_hand_bags"] = [1] * req.passengers
        if req.max_stops is not None:
            args["max_sector_stopovers"] = req.max_stops
        return args

    def _fetch(self, req: SearchRequest, start: date, end: date | None) -> list[Offer]:
        self.budget.take()
        args = self._args(req, start, end)
        try:
            data = asyncio.run(asyncio.wait_for(_call(args), TIMEOUT))
        except ProviderError:
            self.consecutive_failures += 1
            raise
        except Exception as e:  # noqa: BLE001 – bağlantı, zaman aşımı, protokol hataları
            self.consecutive_failures += 1
            raise ProviderError(f"Kiwi.com'a ulaşılamadı: {type(e).__name__}: {str(e)[:160]}") from e
        self.consecutive_failures = 0
        offers = [o for o in (self._offer(it, req, data.get("currency") or req.currency)
                              for it in data.get("itineraries") or []) if o]
        log.debug("kiwi %s→%s %s..%s: %d teklif", req.origin_code, req.destination_code, start, end, len(offers))
        return offers

    def _offer(self, it: dict, req: SearchRequest, currency: str) -> Offer | None:
        out = it.get("outbound") or {}
        segs = out.get("segments") or []
        price = it.get("price")
        dep, arr = out.get("departureTime"), out.get("arrivalTime")
        if not price or not dep or not segs:
            return None
        try:
            d0, d1 = datetime.fromisoformat(dep), datetime.fromisoformat(arr)
        except (TypeError, ValueError):
            return None
        bag = it.get("baggage") or {}
        want_hold = req.bags in ("checked", "both")
        want_hand = req.bags in ("cabin", "both")
        ok = ((not want_hold or (bag.get("checkedBag") or 0) >= 1)
              and (not want_hand or (bag.get("cabinBag") or 0) >= 1))
        carriers = []
        for s in segs:
            n = s.get("carrierName") or s.get("carrier")
            if n and n not in carriers:
                carriers.append(n)
        flights = " / ".join(s.get("flightNumber") or "" for s in segs if s.get("flightNumber"))
        price_conv = self.fx.convert(float(price), currency)
        origin, dest = out.get("from") or req.origin_code, out.get("to") or req.destination_code
        return Offer(
            provider=self.name,
            mode="flight",
            origin=origin,
            destination=dest,
            date=d0.date().isoformat(),
            price=price_conv,
            currency=self.fx.target,
            carrier=" + ".join(carriers),
            depart=d0.strftime("%H:%M"),
            arrive=d1.strftime("%H:%M"),
            arrive_day_offset=(d1.date() - d0.date()).days,
            stops=int(out.get("stops") or max(0, len(segs) - 1)),
            duration_min=int((out.get("durationSeconds") or it.get("totalDurationSeconds") or 0) // 60) or None,
            bags_included=ok if req.bags != "none" else None,
            link=it.get("bookingUrl"),
            note=(f"{flights}, aktarma: {', '.join(out.get('route', [])[1:-1])}" if len(segs) > 1 else flights) or None,
            alt_links=airline_links(segs, origin, dest, d0.date().isoformat(), req.passengers),
        )

    # -- arayüz -----------------------------------------------------------
    def search(self, req: SearchRequest) -> list[Offer]:
        key = (req.origin_code, req.destination_code, req.bags, req.passengers, req.max_stops, req.currency)
        days = self._days.setdefault(key, {})
        if req.date in days:
            return days[req.date]
        start = date.fromisoformat(req.date)
        if self.window > 1:
            end = start + timedelta(days=self.window - 1)
            got: dict[str, list[Offer]] = {}
            for o in self._fetch(req, start, end):
                got.setdefault(o.date, []).append(o)
            # fiyata göre sıralı ilk 15 sonuçta bir günün herhangi bir uçuşu varsa en ucuzu da vardır
            for d, lst in got.items():
                days.setdefault(d, lst)
            if req.date in days:
                return days[req.date]
        # pencerede bu güne sonuç düşmediyse yalnızca bu günü sor
        offers = [o for o in self._fetch(req, start, None) if o.date == req.date]
        days[req.date] = offers
        return offers
