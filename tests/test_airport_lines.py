"""Havalimanı hatları: ağa çıkmadan."""
from datetime import date

from radar.airport_lines import Lines, line_name
from radar.itinerary import encode

AIR, MID, CEN = (47.43, 19.26), (47.46, 19.15), (47.498, 19.04)


def pl(n, p, h, m):
    return {"name": n, "lat": p[0], "lon": p[1], "arrival": f"2027-01-06T{h:02d}:{m:02d}:00Z", "departure": f"2027-01-06T{h:02d}:{m:02d}:00Z"}


class Fake(Lines):
    def _get(self, path, **q):
        if path == "map/stops":
            return [{"name": "Airport 2", "stopId": "A", "lat": AIR[0], "lon": AIR[1], "tz": "Europe/Budapest"}]
        if path == "stoptimes":
            mk = lambda r, i, t: {"mode": "BUS", "routeShortName": r, "headsign": "x", "tripId": f"{r}-{i}", "place": {"departure": t}}
            return {"stopTimes": [mk("100E", i, f"2027-01-06T09:{i * 10:02d}:00Z") for i in range(6)] + [mk("200E", i, f"2027-01-06T09:{i * 10:02d}:00Z") for i in range(6)]
                    + [mk("FlixBus 1", 1, "2027-01-06T09:00:00Z"), mk("BACK", 1, "2027-01-06T09:00:00Z")]}
        if path == "trip":
            r = q["tripId"].split("-")[0]
            pts = {"100E": [pl("Airport 2", AIR, 9, 0), pl("Deák", CEN, 9, 40)], "200E": [pl("Airport 2", AIR, 9, 0), pl("Kispest", MID, 9, 25)],
                   "BACK": [pl("Deák", CEN, 9, 0), pl("Airport 2", AIR, 9, 40)], "M3": [pl("Kispest", MID, 9, 0), pl("Corvin", (47.48, 19.07), 9, 15), pl("Deák", CEN, 9, 20)]}[r]
            return {"legs": [{"mode": "BUS", "from": pts[0], "intermediateStops": pts[1:-1], "to": pts[-1], "routeColor": "009ee3",
                              "legGeometry": {"points": encode([(p["lat"], p["lon"]) for p in pts]), "precision": 5}}]}
        if path == "plan":
            return {"itineraries": [{"duration": 1500, "legs": [{"mode": "SUBWAY", "routeShortName": "M3", "tripId": "M3-1", "from": pl("Kispest", MID, 9, 0), "to": pl("Deák", CEN, 9, 20)}]}]}


def test_direct_and_transfer_lines():
    out = Fake(finder=object(), today=date(2026, 12, 30))._transitous([AIR], CEN)
    assert [(x["ref"], x["min"], x["every"]) for x in out] == [("100E", 40, 10), ("200E", 25, 10)]
    assert out[0]["stops"][-1][0] == "Deák" and "then" not in out[0] and out[0]["g"]
    assert out[1]["then"]["ref"] == "M3" and [s[0] for s in out[1]["then"]["stops"]] == ["Kispest", "Corvin", "Deák"]


def test_line_name():
    assert line_name({"routeShortName": "ラピートα16号"}) == "ラピート" and line_name({"routeShortName": "2945060", "headsign": "天王寺"}) == "天王寺"
