"""SerpApi Google Flights motoru (isteğe bağlı, SERPAPI_KEY gerekir; ücretsiz planda ayda 250 sorgu).

Not: SerpApi yalnızca kabin valizi filtresini destekler; 20 kg bagaj ücreti fiyata eklenmez
ve sonuçta "valiz hariç" olarak işaretlenir.
"""
from __future__ import annotations

import os

import requests

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest

STOPS_PARAM = {None: 0, 0: 1, 1: 2, 2: 3}


class SerpApiProvider(Provider):
    name = "serpapi"
    mode = "flight"

    def available(self):
        if not os.environ.get("SERPAPI_KEY"):
            return False, "SERPAPI_KEY tanımlı değil"
        return True, ""

    def search(self, req: SearchRequest) -> list[Offer]:
        params = {
            "engine": "google_flights",
            "departure_id": req.origin_code,
            "arrival_id": req.destination_code,
            "outbound_date": req.date,
            "type": 2,  # tek yön
            "currency": req.currency,
            "hl": "en",
            "adults": req.passengers,
            "stops": STOPS_PARAM.get(req.max_stops, 0),
            "api_key": os.environ["SERPAPI_KEY"],
        }
        if req.bags in ("cabin", "both"):
            params["bags"] = req.passengers
        self.budget.take()
        try:
            r = requests.get("https://serpapi.com/search.json", params=params, timeout=60)
            data = r.json()
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"SerpApi hatası: {e}") from e
        if data.get("error"):
            if "hasn't returned any results" in data["error"]:
                return []
            raise ProviderError(f"SerpApi: {data['error']}")
        link = (data.get("search_metadata") or {}).get("google_flights_url")
        offers = []
        for item in (data.get("best_flights") or []) + (data.get("other_flights") or []):
            segs = item.get("flights") or []
            if not segs or item.get("price") is None:
                continue
            dep = segs[0]["departure_airport"]
            arr = segs[-1]["arrival_airport"]
            dep_t = (dep.get("time") or " ").split(" ")
            arr_t = (arr.get("time") or " ").split(" ")
            offers.append(Offer(
                provider=self.name,
                mode="flight",
                origin=dep.get("id", req.origin_code),
                destination=arr.get("id", req.destination_code),
                date=req.date,
                price=self.fx.convert(item["price"], req.currency),
                currency=self.fx.target,
                carrier=", ".join(dict.fromkeys(s.get("airline", "") for s in segs)),
                depart=dep_t[-1] or None,
                arrive=arr_t[-1] or None,
                arrive_day_offset=1 if arr_t[0] and dep_t[0] and arr_t[0] > dep_t[0] else 0,
                stops=len(segs) - 1,
                duration_min=item.get("total_duration"),
                bags_included=False if req.bags in ("checked", "both") else (True if req.bags == "cabin" else None),
                link=link,
                note="20 kg bagaj ücreti hariç (SerpApi)" if req.bags in ("checked", "both") else None,
            ))
        return offers
