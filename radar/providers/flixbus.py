"""FlixBus – tren fiyatı alınamayan bacaklar için otobüs alternatifi.

FlixBus'ın kendi sitesinin kullandığı herkese açık arama servisi kullanılır; anahtar
gerekmez. Fiyatlar euro olarak istenir ve ayarlardaki para birimine çevrilir.
FlixBus biletine 1 kabin çantası ve 1 büyük bagaj (20 kg) dahildir.
"""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest
from .regiojet import norm

BASE = "https://global.api.flixbus.com/search"
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "bilet-radari (kisisel kullanim, github.com/serhatarslnx/bilet-radari)",
}


class FlixBusProvider(Provider):
    name = "flixbus"
    mode = "bus"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._ids: dict[tuple[str, str], str | None] = {}

    def _get(self, url: str, params: dict) -> dict | list:
        last: Exception | None = None
        for attempt in range(2):  # geçici ağ hatasında bir kez daha dene
            self.budget.take()
            try:
                r = self.session.get(url, params=params, timeout=30)
                r.raise_for_status()
                return r.json()
            except (requests.Timeout, requests.ConnectionError) as e:
                last = e
                continue
            except Exception as e:  # noqa: BLE001
                raise ProviderError(f"FlixBus sorgusu başarısız: {e}") from e
        raise ProviderError(f"FlixBus yanıt vermedi: {last}")

    def city_id(self, names: list[str], country: str) -> str | None:
        """Şehir adını FlixBus şehir kimliğine çevirir (çalışma başına şehir başına bir sorgu)."""
        key = (names[0], country)
        if key in self._ids:
            return self._ids[key]
        found = None
        for n in [x for x in names if x]:
            items = self._get(f"{BASE}/autocomplete/cities",
                              {"q": n, "lang": "en", "flixbus_cities_only": "false"})
            items = items if isinstance(items, list) else []
            want = norm(n)
            same_country = [x for x in items if not country or (x.get("country") or "").lower() == country.lower()]
            exact = [x for x in same_country if norm(x.get("name", "")) == want]
            pick = (exact or same_country or [None])[0]
            if pick and pick.get("id"):
                found = pick["id"]
                break
        self._ids[key] = found
        return found

    def search(self, req: SearchRequest, countries: tuple[str, str] = ("", "")) -> list[Offer]:
        a = self.city_id(req.origin_code.split("|"), countries[0])
        b = self.city_id(req.destination_code.split("|"), countries[1])
        if not a or not b or a == b:
            return []
        d = date.fromisoformat(req.date)
        data = self._get(f"{BASE}/service/v4/search", {
            "from_city_id": a, "to_city_id": b, "departure_date": d.strftime("%d.%m.%Y"),
            "products": '{"adult":%d}' % req.passengers, "currency": "EUR", "locale": "en",
            "search_by": "cities", "include_after_midnight_rides": "1",
        })
        results = []
        for t in (data.get("trips") or []) if isinstance(data, dict) else []:
            r = t.get("results") or {}
            results += list(r.values()) if isinstance(r, dict) else list(r)

        offers = []
        origin, dest = req.origin_code.split("|")[0], req.destination_code.split("|")[0]
        link = (f"https://shop.flixbus.com/search?departureCity={a}&arrivalCity={b}"
                f"&rideDate={d.strftime('%d.%m.%Y')}&adult={req.passengers}")
        for x in results:
            if (x.get("status") or "available") != "available":
                continue
            price = (x.get("price") or {}).get("total")
            dep_s = (x.get("departure") or {}).get("date") or ""
            arr_s = (x.get("arrival") or {}).get("date") or ""
            if price is None or not dep_s.startswith(req.date):
                continue
            try:
                dep, arr = datetime.fromisoformat(dep_s), datetime.fromisoformat(arr_s)
            except ValueError:
                continue
            legs = x.get("legs") or []
            kinds = {(lg.get("means_of_transport") or "bus").lower() for lg in legs} or {"bus"}
            offers.append(Offer(
                provider=self.name,
                mode="bus",
                origin=origin,
                destination=dest,
                date=req.date,
                price=self.fx.convert(float(price), "EUR"),
                currency=self.fx.target,
                carrier="FlixTrain" if kinds == {"train"} else "FlixBus",
                depart=dep.strftime("%H:%M"),
                arrive=arr.strftime("%H:%M"),
                arrive_day_offset=(arr.date() - dep.date()).days,
                stops=max(0, len(legs) - 1),
                duration_min=int((arr - dep).total_seconds() // 60),
                bags_included=True,
                link=link,
                note="Tren fiyatı alınamadığı için otobüs fiyatı gösteriliyor; 20 kg bagaj dahil.",
                price_eur=float(price),
            ))
        return offers
