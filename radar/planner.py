"""Tarih planlayıcı: pencere, esneklik ve konaklama alternatiflerinden aday güzergahlar üretir."""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import date, timedelta

from .models import Place, Trip, total_days


@dataclass(frozen=True)
class LegQuery:
    from_place: Place
    to_place: Place
    date: date
    mode: str  # flight | train | any

    @property
    def key(self) -> tuple:
        return (self.from_place.id, self.from_place.airports, self.to_place.id, self.to_place.airports,
                self.date.isoformat(), self.mode)


@dataclass(frozen=True)
class Candidate:
    places: tuple[Place, ...]  # kalkış, durak(lar), dönüş varışı
    stays: tuple[int, ...]
    leg_dates: tuple[date, ...]
    total_days: int
    flex: bool  # seçilen aralığın dışına taşıyor (esnetilmiş)

    @property
    def start(self) -> date:
        return self.leg_dates[0]

    @property
    def end(self) -> date:
        return self.leg_dates[-1]


def stay_options(trip: Trip) -> list[tuple[int, ...]]:
    """Her durak için konaklama ± varyasyon kombinasyonları (en az 1 gün)."""
    v = trip.stay_variation
    per_stop = []
    for s in trip.stops:
        opts = sorted({max(1, s.stay_days + delta) for delta in range(-v, v + 1)})
        per_stop.append(opts)
    return [tuple(c) for c in itertools.product(*per_stop)]


def leg_dates_for(start: date, stays: tuple[int, ...]) -> tuple[date, ...]:
    dates = [start]
    cur = start
    for d in stays:
        cur = cur + timedelta(days=d - 1)
        dates.append(cur)
    return tuple(dates)


def plan(trip: Trip, today: date) -> tuple[list[Candidate], list[LegQuery]]:
    earliest = today + timedelta(days=1)
    strict_lo, strict_hi = trip.window_start, trip.window_end
    lo = strict_lo - timedelta(days=trip.flex_days)
    hi = strict_hi + timedelta(days=trip.flex_days)
    lo = max(lo, earliest)

    place_combos = list(itertools.product(trip.origins, *[s.places for s in trip.stops], trip.destinations))
    candidates: list[Candidate] = []
    queries: dict[tuple, LegQuery] = {}

    for stays in stay_options(trip):
        span = total_days(list(stays))
        start = lo
        while start + timedelta(days=span - 1) <= hi:
            dates = leg_dates_for(start, stays)
            flex = not (dates[0] >= strict_lo and dates[-1] <= strict_hi)
            for places in place_combos:
                # aynı şehre geri dönen ardışık bacakları (ör. Ankara→Ankara) atla
                if any(places[i].id == places[i + 1].id for i in range(len(places) - 1)):
                    continue
                candidates.append(Candidate(places=places, stays=stays, leg_dates=dates, total_days=span, flex=flex))
                for i in range(len(places) - 1):
                    q = LegQuery(places[i], places[i + 1], dates[i], trip.modes[i])
                    queries.setdefault(q.key, q)
            start += timedelta(days=1)
    return candidates, list(queries.values())


def describe_window(trip: Trip) -> dict:
    return {
        "mode": trip.window_mode,
        "start": trip.window_start.isoformat(),
        "end": trip.window_end.isoformat(),
        "flex_start": (trip.window_start - timedelta(days=trip.flex_days)).isoformat(),
        "flex_end": (trip.window_end + timedelta(days=trip.flex_days)).isoformat(),
        "days": (trip.window_end - trip.window_start).days + 1,
    }
