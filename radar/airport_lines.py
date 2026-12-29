"""Havalimanından şehre giden hatlar: durakları, sıklığı ve yoluyla; otel seçerken haritada göstermek için.

Hatlar önceden tanımlı değildir. Transitous'un kalkış tablosundan havalimanındaki duraklar okunur, her
hattın bir seferi açılır. Merkeze kadar gitmeyen hatlarda (ör. 200E) merkeze götüren bağlantı hattı da
(ör. M3) eklenir. Kaynakta o şehir yoksa OpenStreetMap'teki güzergahlar kullanılır (sıklık bilinmez).
"""
from __future__ import annotations

import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from .itinerary import MODE_TR, colour, decode, encode, km, shape, simplify
from .places import UA, PlaceFinder, PlacesError
from .providers.base import log

VERSION = 1
BASE = "https://api.transitous.org/api/v1/"
NEAR_CENTRE, IN_CITY, MAX_LINES = 2.0, 14.0, 7
REFRESH_DAYS, RETRY_HOURS = 21, 20
LONG_COACH = re.compile(r"flixbus|blablacar|regiojet|eurolines", re.I)


def line_name(x: dict) -> str:
    n = " ".join((x.get("routeShortName") or x.get("displayName") or "").split())
    n = re.sub(r"[αβ]?\d+号$", "", n)  # Japonya: sefer numarası hat adına ekli
    if re.fullmatch(r"\d{5,}", n):
        n = x.get("routeLongName") or x.get("headsign") or ""
    return n[:24]


class Lines:
    def __init__(self, finder: PlaceFinder | None = None, today: date | None = None):
        self.f = finder or PlaceFinder()
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.today = today or date.today()

    def _get(self, path: str, **q):
        for i in range(2):
            time.sleep(0.4 + i)
            try:
                r = self.s.get(BASE + path, params=q, timeout=50)
                if r.ok:
                    return r.json()
            except (requests.RequestException, ValueError):
                pass
        return None

    def build(self, code: str, names: list[str], near=None) -> dict:
        spots = self.f.airport(code)
        if not spots:
            raise PlacesError(f"{code} havalimanı bulunamadı")
        c = self.f.city(names, near)
        centre = (c["lat"], c["lng"])
        lines = self._transitous(spots, centre)
        source = "transitous"
        if not lines:
            lines, source = self._osm(spots, centre), "osm"
        return {"code": code, "airport": [round(x, 5) for x in spots[0]], "centre": [round(x, 5) for x in centre],
                "source": source, "lines": lines[:MAX_LINES]}

    # ---- Transitous
    def _transitous(self, spots, centre) -> list[dict]:
        stops = {}
        for a in spots:
            for s in self._get("map/stops", min=f"{a[0] - .012},{a[1] - .018}", max=f"{a[0] + .012},{a[1] + .018}") or []:
                d = min(km(p, (s["lat"], s["lon"])) for p in spots)
                n = s.get("name") or ""
                if d < 1.3 and "Planes" not in s["stopId"] and (n not in stops or d < stops[n][0]):
                    stops[n] = (d, s["stopId"], s.get("tz"))
        near = sorted(stops.values())[:7]
        if not near:
            return []
        day = self.today + timedelta(days=14)
        while day.weekday() != 2:
            day += timedelta(days=1)
        tz = next((t for _, _, t in near if t), None) or "Europe/Berlin"
        t0 = datetime(day.year, day.month, day.day, 10, tzinfo=ZoneInfo(tz))
        deps: dict[tuple, dict] = defaultdict(dict)
        for _, sid, _ in near:
            j = self._get("stoptimes", stopId=sid, time=t0.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"), n=150, radius=150)
            for x in (j or {}).get("stopTimes") or []:
                name = line_name(x)
                if x.get("mode") == "AIRPLANE" or not name or LONG_COACH.search(name):
                    continue
                when = (x.get("place") or {}).get("departure")
                if when and x.get("tripId"):
                    deps[(x["mode"], name, x.get("headsign") or "")].setdefault(x["tripId"], (when, x))
        out = []
        for (mode, name, head), trips in sorted(deps.items(), key=lambda kv: -len(kv[1]))[:26]:
            first = min(trips.values(), key=lambda v: v[0])[1]
            ln = self._line(first["tripId"], mode, name, head, spots, centre)
            if not ln:
                continue
            end = (t0 + timedelta(hours=2)).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
            times = {v[0][:16] for v in trips.values() if v[0] < end}
            ln["n"] = len(times)
            out.append(ln)
        # aynı hattın farklı yönleri/varyantları: merkeze en çok yaklaşan kalsın, seferler toplansın
        best: dict[str, dict] = {}
        for ln in out:
            b = best.get(ln["ref"])
            if b is None:
                best[ln["ref"]] = ln
            else:
                keep, other = (ln, b) if ln["gap"] < b["gap"] - 0.2 else (b, ln)
                if other["gap"] < NEAR_CENTRE:
                    keep["n"] += other["n"]
                best[ln["ref"]] = keep
        direct = [x for x in best.values() if x["gap"] <= NEAR_CENTRE]
        feeders = [x for x in best.values() if x["gap"] > NEAR_CENTRE and x["n"] >= 4]
        res = [self._finish(x) for x in sorted(direct, key=lambda x: (x["n"] < 2, x["min"] / 1.0 + 60 / max(x["n"], 1)))]
        for x in sorted(feeders, key=lambda x: -x["n"])[:5]:
            nxt = self._onward(x, centre, t0)
            if nxt and nxt["ref"] not in [r["ref"] for r in res]:
                res.append({**self._finish(x), "then": nxt})
        return res

    def _line(self, trip_id, mode, name, head, spots, centre) -> dict | None:
        j = self._get("trip", tripId=trip_id)
        lg = ((j or {}).get("legs") or [None])[0]
        if not lg:
            return None
        pl = [lg["from"], *(lg.get("intermediateStops") or []), lg["to"]]
        pts = [(p["lat"], p["lon"]) for p in pl]
        i0 = min(range(len(pts)), key=lambda i: min(km(s, pts[i]) for s in spots))
        if i0 >= len(pts) - 1 or min(km(s, pts[i0]) for s in spots) > 1.6:
            return None  # burası son durak: şehre değil havalimanına gelen sefer
        rest = list(range(i0, len(pl)))
        i1 = min(rest, key=lambda i: km(centre, pts[i]))
        gap = km(centre, pts[i1])
        if i1 == i0 or gap > IN_CITY or gap > km(centre, pts[i0]) * 0.75:
            return None  # şehre yaklaşmıyor
        cut = [i for i in rest if i <= i1 or km(centre, pts[i]) < IN_CITY]
        t = lambda p, k: datetime.fromisoformat((p.get(k) or p.get("departure") or p.get("arrival")).replace("Z", "+00:00"))
        g = decode((lg.get("legGeometry") or {}).get("points") or "", (lg.get("legGeometry") or {}).get("precision") or 7)
        g = self._slice(g, pts[i0], pts[cut[-1]])
        return {"ref": name, "m": MODE_TR.get(mode, "tren"), "c": colour(lg.get("routeColor")), "head": head, "gap": gap,
                "min": round((t(pl[i1], "arrival") - t(pl[i0], "departure")).total_seconds() / 60),
                "to": pl[i1]["name"], "stops": [[pl[i]["name"], round(pts[i][0], 5), round(pts[i][1], 5)] for i in cut], "g": g,
                "arr": t(pl[i1], "arrival")}

    @staticmethod
    def _slice(g, a, b):
        if len(g) < 2:
            return ""
        ia = min(range(len(g)), key=lambda i: km(g[i], a))
        ib = min(range(ia, len(g)), key=lambda i: km(g[i], b))
        return encode(simplify(g[ia:ib + 1], 20)) if ib > ia else ""

    def _onward(self, x, centre, t0) -> dict | None:
        """Merkeze varmayan hattın ucundan merkeze götüren ilk hat (bütün duraklarıyla)."""
        best = None
        for st in ([x["stops"][-1]] if len(x["stops"]) < 4 else [x["stops"][-1], min(x["stops"], key=lambda s: km(centre, (s[1], s[2])))]):
            j = self._get("plan", fromPlace=f"{st[1]},{st[2]}", toPlace=f"{centre[0]},{centre[1]}", numItineraries=3,
                          time=t0.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"))
            for it in (j or {}).get("itineraries") or []:
                legs = [lg for lg in it["legs"] if lg["mode"] != "WALK"]
                if not legs or legs[0]["mode"] in ("COACH", "AIRPLANE"):
                    continue
                key = (legs[0]["mode"] not in ("SUBWAY", "METRO", "SUBURBAN", "TRAM", "REGIONAL_RAIL"), len(legs), it["duration"])
                if best is None or key < best[0]:
                    best = (key, legs[0], round(it["duration"] / 60), st[0])
        if not best or best[0][1] > 2:
            return None
        _, lg, mins, at = best
        full = ((self._get("trip", tripId=lg["tripId"]) or {}).get("legs") or [lg])[0]
        pl = [p for p in [full["from"], *(full.get("intermediateStops") or []), full["to"]] if km(centre, (p["lat"], p["lon"])) < IN_CITY]
        return {"ref": line_name(lg), "m": MODE_TR.get(lg["mode"], "tren"), "c": colour(lg.get("routeColor")), "at": lg["from"]["name"], "min": mins,
                "stops": [[p["name"], round(p["lat"], 5), round(p["lon"], 5)] for p in pl], "g": shape([full])}

    @staticmethod
    def _finish(x) -> dict:
        every = round(120 / x["n"]) if x["n"] >= 2 else None
        return {**{k: x[k] for k in ("ref", "m", "c", "min", "to", "stops", "g")}, "head": x["head"], "every": every}

    # ---- OpenStreetMap
    def _osm(self, spots, centre) -> list[dict]:
        a = spots[0]
        q = ('[out:json][timeout:90];(' + "".join(
            f'node(around:900,{p[0]},{p[1]})[{t}];' for p in spots[:2] for t in ("public_transport", 'railway~"station|halt|stop"', "highway=bus_stop")) + ')->.s;'
            'rel(bn.s)[type=route][route~"^(train|subway|light_rail|tram|monorail|bus|trolleybus)$"]->.r;'
            f'node(r.r)(around:{int(NEAR_CENTRE * 1000)},{centre[0]},{centre[1]})->.c;rel(bn.c)[type=route]->.d;rel.r.d;out geom;node(r);out;')
        try:
            els = self.f.overpass(q)
        except PlacesError as e:
            log.warning("havalimanı hatları: %s", e)
            return []
        names = {e["id"]: (e.get("tags") or {}).get("name") for e in els if e["type"] == "node"}
        kinds = {"subway": "metro", "light_rail": "hafif raylı", "tram": "tramvay", "monorail": "monoray", "train": "tren"}
        out = {}
        for e in (x for x in els if x["type"] == "relation"):
            t = e.get("tags") or {}
            st = [(names.get(m["ref"]) or "Durak", m["lat"], m["lon"]) for m in e.get("members") or []
                  if m["type"] == "node" and "lat" in m and re.match("stop|platform", m.get("role") or "")]
            ref = (t.get("ref") or t.get("name") or "")[:24]
            if len(st) < 2 or not ref or LONG_COACH.search(ref + str(t.get("operator"))):
                continue
            if km(a, st[0][1:]) > km(a, st[-1][1:]):
                continue  # dönüş yönü
            if ref in out and len(out[ref]["stops"]) >= len(st):
                continue
            seen, clean = set(), []
            for n, la, lo in st:
                if n not in seen or n == "Durak":
                    seen.add(n)
                    clean.append([n, round(la, 5), round(lo, 5)])
            ways = [[(p["lat"], p["lon"]) for p in m["geometry"] if p] for m in e["members"] if m["type"] == "way" and m.get("geometry") and not m.get("role")]
            iv = re.match(r"(?:(\d+):)?(\d+)(?::\d+)?$", t.get("interval") or "")
            out[ref] = {"ref": ref, "m": kinds.get(t.get("route"), "otobüs"), "c": colour(t.get("colour")), "min": None,
                        "to": min(clean, key=lambda s: km(centre, (s[1], s[2])))[0], "stops": clean, "g": "",
                        "gs": [encode(simplify(w, 20)) for w in ways if len(w) > 1], "head": t.get("to") or "",
                        "every": (int(iv.group(1) or 0) * 60 + int(iv.group(2))) if iv else None}
        return sorted(out.values(), key=lambda x: (x["m"] == "otobüs", len(x["stops"])))


def codes_for(trip, option: dict, stay: dict) -> list[str]:
    """Durağa uçakla gelinen (yoksa uçakla ayrılınan) havalimanı; yolculuk aranmıyorsa şehrin havalimanı."""
    legs, i = option.get("legs") or [], stay["stop"]
    if trip.travel:
        a, b = legs[i], legs[i + 1]
        return [x for x, l in ((a.get("destination"), a), (b.get("origin"), b)) if l.get("mode") == "flight" and re.fullmatch("[A-Z]{3}", x or "")][:1]
    place = next((p for p in trip.stops[i].places if p.label == stay["label"]), trip.stops[i].places[0])
    return list(place.airports)[:1]


def stage(trips, out_trips, store: dict, hotels: dict, now: datetime, limit: int = 3, maker=None) -> int:
    """Gereken şehirlerin hatlarını hazırlar, `hotel_stays` öğelerine `air` anahtarını yazar."""
    cities, need = store.setdefault("cities", {}), {}
    by_id = {t.id: t for t in trips}
    for t in out_trips:
        trip, opt = by_id.get(t["id"]), t.get("headline") or t.get("fixed")
        for s in t.get("hotel_stays") or []:
            code = (codes_for(trip, opt, s) if trip and opt else [None])[:1]
            if code and code[0]:
                s["air"] = f"{code[0]}|{s.get('city') or s['label']}"
                need[s["air"]] = (code[0], s)
    done = 0
    for k, (code, s) in need.items():
        e = cities.get(k)
        if e and e.get("v") == VERSION:
            age = (now - datetime.fromisoformat(e["at"])).total_seconds() / 3600
            if age < (REFRESH_DAYS * 24 if e.get("lines") else RETRY_HOURS):
                continue
        if done >= limit:
            break
        done += 1
        maker = maker or Lines(today=now.date())
        names = [x for x in dict.fromkeys([re.split(r"\s+[–-]\s+", s["label"])[0], s.get("city") or ""]) if x]
        hs = ((hotels.get("stays") or {}).get(s["key"]) or {}).get("hotels") or []
        near = next(((h["lat"], h["lng"]) for h in hs if h.get("lat")), None)
        try:
            r = maker.build(code, names, near)
        except Exception as x:  # noqa: BLE001 – harita eki; taramayı etkilemesin
            log.warning("havalimanı hatları %s: %s: %s", k, type(x).__name__, x)
            if e and e.get("lines"):
                continue
            r = {"code": code, "lines": []}
        cities[k] = {"v": VERSION, "at": now.isoformat(timespec="seconds"), **r}
        log.info("havalimanı hatları %s: %s", k, [x["ref"] for x in r["lines"]])
    return done
