"""Sahte sağlayıcı: ağa çıkmadan, tekrarlanabilir fiyatlar üretir.

Kurulumdan önce arayüzü denemek ve testler için kullanılır (RADAR_MOCK=1 ya da --mock).
"""
from __future__ import annotations

import hashlib
from datetime import date

from ..models import Offer
from .base import Provider, SearchRequest

CARRIERS = ["Pegasus", "Turkish Airlines", "AJet", "Wizz Air", "SunExpress"]


def _rnd(*parts) -> float:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


class MockProvider(Provider):
    name = "mock"

    def __init__(self, *a, mode: str = "flight", **kw):
        super().__init__(*a, **kw)
        self.mode = mode

    def search(self, req: SearchRequest) -> list[Offer]:
        self.budget.delay = (0, 0)
        self.budget.take()
        d = date.fromisoformat(req.date)
        base = 2600 if self.mode == "flight" else 900
        weekday_factor = {4: 1.25, 6: 1.3, 1: 0.85, 2: 0.9}.get(d.weekday(), 1.0)
        offers = []
        for i in range(3):
            r = _rnd(req.origin_code, req.destination_code, req.date, i, self.mode)
            if r < 0.07:
                continue
            price = base * weekday_factor * (0.7 + r) * (1 + 0.15 * i)
            bag = 0 if req.bags == "none" else (650 if self.mode == "flight" else 0)
            hour = 6 + int(r * 14)
            stops = 0 if r < 0.55 else 1
            offers.append(Offer(
                provider=self.name,
                mode=self.mode,
                origin=req.origin_code,
                destination=req.destination_code,
                date=req.date,
                price=round((price + bag) * req.passengers, 0),
                currency=self.fx.target,
                carrier=CARRIERS[int(r * 100) % len(CARRIERS)] if self.mode == "flight" else "Tren",
                depart=f"{hour:02d}:{int(r * 6) * 10:02d}",
                arrive=f"{(hour + 2 + stops * 2) % 24:02d}:{int(r * 5) * 10:02d}",
                stops=stops,
                duration_min=150 + stops * 140,
                bags_included=None if req.bags == "none" else True,
                link=None,
                note="DEMO verisi",
            ))
        return offers
