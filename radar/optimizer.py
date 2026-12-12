"""Aday güzergahları bulunan fiyatlarla birleştirip en uygun seçenekleri gruplar."""
from __future__ import annotations

from collections import defaultdict

from .models import Offer, Trip
from .planner import Candidate, LegQuery


def best_offer(offers: list[Offer] | None) -> Offer | None:
    if not offers:
        return None
    return min(offers, key=lambda o: o.price)


def group_label(trip: Trip, total_days: int, flex: bool) -> str:
    parts = [f"{total_days} gün"]
    if total_days == trip.base_total_days:
        parts.append("istediğin süre")
    parts.append(f"tarihler ±{trip.flex_days} gün esnetilmiş" if flex else "seçtiğin aralıkta")
    return ", ".join(parts)


def optimize(trip: Trip, candidates: list[Candidate], best: dict[tuple, Offer | None], top_n: int = 5) -> dict:
    groups: dict[tuple[int, bool], list[dict]] = defaultdict(list)
    missing = 0
    for c in candidates:
        legs = []
        total = 0.0
        ok = True
        for i in range(len(c.places) - 1):
            q = LegQuery(c.places[i], c.places[i + 1], c.leg_dates[i], trip.modes[i])
            o = best.get(q.key)
            if o is None:
                ok = False
                break
            leg = o.to_dict()
            leg["from_label"] = c.places[i].label
            leg["to_label"] = c.places[i + 1].label
            legs.append(leg)
            total += o.price
        if not ok:
            missing += 1
            continue
        groups[(c.total_days, c.flex)].append({
            "start": c.start.isoformat(),
            "end": c.end.isoformat(),
            "total_days": c.total_days,
            "stays": list(c.stays),
            "flex": c.flex,
            "places": [p.label for p in c.places],
            "total": round(total, 2),
            "bags_included": all(leg.get("bags_included") is not False for leg in legs),
            "missing_prices": sum(1 for leg in legs if leg.get("provider") == "none"),
            "legs": legs,
        })

    base = trip.base_total_days

    def order(k):
        days, flex = k
        return (flex, days != base, abs(days - base), days)

    out_groups = []
    for key in sorted(groups, key=order):
        opts = sorted(groups[key], key=lambda o: (o["total"], o["start"]))
        out_groups.append({
            "key": f"{key[0]}-{'flex' if key[1] else 'strict'}",
            "label": group_label(trip, key[0], key[1]),
            "total_days": key[0],
            "flex": key[1],
            "is_base": key[0] == base,
            "count": len(opts),
            "options": opts[:top_n],
        })

    headline = None
    for pick in (
        lambda g: not g["flex"] and g["is_base"],
        lambda g: not g["flex"],
        lambda g: True,
    ):
        cands = [g["options"][0] for g in out_groups if pick(g) and g["options"]]
        if cands:
            headline = min(cands, key=lambda o: o["total"])
            break

    return {"groups": out_groups, "headline": headline, "unpriced_candidates": missing}


def calendars(trip: Trip, queries: list[LegQuery], best: dict[tuple, Offer | None]) -> list[dict]:
    """Her bacak/şehir çifti için gün gün en düşük fiyat (arayüzdeki takvim için)."""
    # bacak sırasını bulmak için: kalkış yerleri 0. bacak, durak i -> i. bacak ...
    stops_ids = [[p.id for p in trip.origins]] + [[p.id for p in s.places] for s in trip.stops]
    cal: dict[tuple, dict] = {}
    for q in queries:
        o = best.get(q.key)
        k = (q.from_place.id, q.to_place.id, q.mode)
        if k not in cal:
            idx = next((i for i, ids in enumerate(stops_ids) if q.from_place.id in ids), 0)
            cal[k] = {
                "leg": idx,
                "from": q.from_place.label,
                "to": q.to_place.label,
                "mode": q.mode,
                "prices": {},
            }
        d = q.date.isoformat()
        cal[k]["prices"][d] = round(o.price, 2) if o and o.provider != "none" else None  # fiyatsız tren: boş
    out = sorted(cal.values(), key=lambda c: (c["leg"], c["from"], c["to"]))
    for c in out:
        c["prices"] = dict(sorted(c["prices"].items()))
    return out
