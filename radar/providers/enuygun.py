"""Enuygun'un resmi MCP sunucusu (ai.enuygun.com) – öne çıkan uçuşlar için canlı fiyat karşılaştırması.

Anahtar ya da hesap gerekmez. Sorgu sınırı yayımlanmadığı için bütün takvim burada taranmaz: ucuz
günleri Kiwi.com bulur, yalnızca her seyahatin en iyi birkaç seçeneği buradan sorulur. Sunucu üst
üste hata verirse o çalışmada bir daha sorulmaz.

Enuygun da aracıdır; ödeme adımında servis bedeli ekleyebilir, bu yüzden fiyat "kesin" sayılmaz.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime

from ..models import Offer
from .base import Provider, ProviderError, log
from .kiwi import airline_links

URL = "https://ai.enuygun.com/mcp"
TIMEOUT = 60
BAG_KG = 20


async def _call(args: dict) -> dict:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(URL) as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("flight_search", args)
    text = "".join(getattr(c, "text", "") for c in res.content)
    if getattr(res, "is_error", False):
        raise ProviderError(f"Enuygun hata döndürdü: {text[:200]}")
    try:
        data = getattr(res, "structured_content", None) or json.loads(text)
    except ValueError as e:
        raise ProviderError("Enuygun yanıtı okunamadı") from e
    if not data.get("success"):
        raise ProviderError(f"Enuygun: {str(data.get('message') or data.get('error') or 'bilinmeyen hata')[:200]}")
    return data.get("data") or {}


def parse_price(s) -> float | None:
    """"7.868 TL" → 7868.0, "1.234,50 TL" → 1234.5"""
    if isinstance(s, (int, float)):
        return float(s) or None
    m = re.search(r"\d[\d.]*(?:,\d+)?", str(s or ""))
    return (float(m.group().replace(".", "").replace(",", ".")) or None) if m else None


def _when(s: str) -> tuple[datetime, str]:
    d, t, code = s.split()
    return datetime.strptime(f"{d} {t}", "%d.%m.%Y %H:%M"), code


class EnuygunProvider(Provider):
    name = "enuygun"
    mode = "flight"

    def __init__(self, settings, budget, fx):
        super().__init__(settings, budget, fx)
        self.consecutive_failures = 0

    @staticmethod
    def supports(trip) -> bool:
        """Kabin valizi ve çok yolcu için fiyatın neyi kapsadığı yanıttan kesin anlaşılmıyor; sorulmaz."""
        return trip.passengers == 1 and trip.bags in ("none", "checked")

    def search_leg(self, origin, destination, day: date, bags: str, max_stops: int | None) -> list[Offer]:
        args = {"origin": origin.label, "destination": destination.label,
                "departure_date": day.strftime("%d.%m.%Y"), "adults": 1, "limit": 20}
        if bags == "checked":
            args["checked_baggage_kg"] = BAG_KG
        if max_stops == 0:
            args["direct_flight"] = True
        self.budget.take()
        try:
            data = asyncio.run(asyncio.wait_for(_call(args), TIMEOUT))
        except ProviderError:
            self.consecutive_failures += 1
            raise
        except Exception as e:  # noqa: BLE001 – bağlantı, zaman aşımı, protokol hataları
            self.consecutive_failures += 1
            raise ProviderError(f"Enuygun'a ulaşılamadı: {type(e).__name__}: {str(e)[:160]}") from e
        self.consecutive_failures = 0
        flights = (data.get("flights") or {}).get("departure") or []
        out = [o for o in (self._offer(f, data, bags) for f in flights) if o]
        return [o for o in out if o.date == day.isoformat()
                and o.origin in origin.airports and o.destination in destination.airports
                and (max_stops is None or o.stops <= max_stops)]

    def _offer(self, f: dict, data: dict, bags: str) -> Offer | None:
        try:
            dep, a = _when(f["departure"])
            arr, b = _when(f["arrival"])
        except (KeyError, ValueError):
            return None
        price = parse_price(f.get("price"))
        if bags == "checked":
            fare = f.get("baggage_fare")
            if fare:
                price = parse_price(fare.get("price"))
            elif not re.search(r"\bchecked \d", f.get("baggage") or ""):
                return None  # valizli fiyatı bilinmeyen uçuş karşılaştırmaya girmez
        if not price:
            return None
        nums = (f.get("flight_numbers") or "").split()
        flights = " / ".join(nums)
        m = re.match(r"(?:(\d+)h)?(?:(\d+)m)?$", f.get("duration") or "")
        dur = (int(m.group(1) or 0) * 60 + int(m.group(2) or 0)) if m else 0
        day = dep.date().isoformat()
        return Offer(
            provider=self.name, mode="flight", origin=a, destination=b, date=day,
            price=self.fx.convert(price, data.get("currency") or "TRY"), currency=self.fx.target,
            carrier=f.get("airline") or "", depart=dep.strftime("%H:%M"), arrive=arr.strftime("%H:%M"),
            arrive_day_offset=(arr.date() - dep.date()).days, stops=int(f.get("stops") or 0),
            duration_min=dur or None, bags_included=True if bags == "checked" else None,
            link=data.get("search_url"),
            note=(f"{flights}, aktarma: {f['via']}" if f.get("via") else flights) or None,
            alt_links=airline_links([{"carrier": n[:2]} for n in nums], a, b, day, 1),
        )


def log_result(q, offers):
    log.info("enuygun %s→%s %s: %d teklif", q.from_place.label, q.to_place.label, q.date, len(offers))
