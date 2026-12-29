"""Gezi planı: ağa çıkmadan, sahte yer ve ulaşım verisiyle."""
import json
from datetime import date, datetime

from radar import itinerary as I
from radar.places import go_next, parse_listings

NOW = datetime(2026, 12, 29, 20, 0)


def spot(i, **kw):
    return {"kind": "see", "name": f"Yer {i}", "lat": 47.5 + i * 0.004, "lng": 19.05, "km": 1, "fame": 50 - i, "hours": "", "price": "",
            "url": "", "qid": f"Q{i}", "about": "", **kw}


class Finder:
    def __init__(self, outlets=True):
        self.o = outlets

    def guide(self, names, near, trip, outlet):
        return {"title": "X", "lat": 47.5, "lng": 19.05, "notes": [], "sights": [spot(i) for i in range(1, 50)],
                "day_trips": [spot(90, name="Uzak", km=60, lat=48.0)] if trip else [],
                "outlets": [spot(95, kind="outlet", name="Outlet", osm_hours="Mo-Su 10:00-20:00")] if outlet and self.o else []}

    def resolve(self, name, centre, max_km, local=""):
        return spot(70, name=name) if name == "Parliament" else None

    def town(self, title, pos):
        return [spot(80 + i, lat=48.0 + i / 500) for i in range(4)]


class Router:
    def go(self, a, b, when, tz=None, arrive_by=False):
        return {"min": 60 if abs(a[0] - b[0]) > 0.3 else 12, "how": "metro", "link": "x"}

    def timezone(self, *a):
        return None


STAY = {"label": "Budapeşte", "city": "Budapest", "arrive": "2027-03-04T13:35", "depart": "2027-03-09T05:00", "in_mode": "flight",
        "out_mode": "flight", "hotel": {"name": "Otel", "lat": 47.5, "lng": 19.05, "airport": {"transit": 47}}}


def make(stay=STAY, ai=None, **kw):
    return I.make({"stays": [stay]}, NOW, Finder(**kw), Router(), ai)["stays"][0]


def test_hours():
    mon, tue, sat = date(2027, 3, 8), date(2027, 3, 9), date(2027, 3, 6)
    assert I.open_hours("Tue–Sun 10:00–18:00", mon) == [] and I.open_hours("Tue–Sun 10:00–18:00", tue) == [(600, 1080)]
    assert I.open_hours("10:00–18:00, closed Tuesdays", tue) == []
    assert I.open_hours("Mo-Fr 09:00-20:30; Sa 09:30-20:00", sat) == [(570, 1200)]
    assert I.open_hours("Mo-We 09:00-20:00; Sa 09:00-18:00; Jan 01 off, Dec 26-27 off", sat) == [(540, 1080)]
    assert I.open_hours("Nov-Mar: Mon-Sat 09:00-11:30", mon) is None and I.open_hours("Only from outside", mon) is None
    assert I.open_hours("24/7", mon) == [(0, 1440)]


def test_plan_rules_without_ai():
    p = make()
    assert "error" not in p, p
    days = {d["date"]: d for d in p["days"]}
    first = days["2027-03-04"]["items"]
    assert [i["kind"] for i in first[:3]] == ["arrive", "move", "hotel"] and first[1]["b"] == "15:22"
    last = days["2027-03-09"]["items"]
    assert [i["kind"] for i in last] == ["hotel", "move", "depart"] and last[1]["a"] == "01:43"
    assert max(i["b"] for i in days["2027-03-08"]["items"]) <= "20:45"  # gece yola çıkılacak
    kinds = [i["kind"] for d in p["days"] for i in d["items"]]
    assert kinds.count("trip") == 1 and kinds.count("outlet") == 1
    trip_day = next(d for d in p["days"] if any(i["kind"] == "trip" for i in d["items"]))
    assert not any(i["kind"] == "outlet" for i in trip_day["items"])
    names = [i["name"] for d in p["days"] for i in d["items"] if i["kind"] == "sight"]
    assert len(names) == len(set(names)) > 15
    for d in p["days"]:
        for a, b in zip(d["items"], d["items"][1:]):
            assert a["b"] <= b["a"], (d["date"], a, b)


def test_short_stay_has_no_outlet_or_trip():
    p = make({**STAY, "depart": "2027-03-06T18:00"})  # 3 gün, tek tam gün
    kinds = {i["kind"] for d in p["days"] for i in d["items"]}
    assert "outlet" not in kinds and "trip" not in kinds
    assert any("outlet" in n for n in make(outlets=False)["notes"])


def test_ai_choice_is_verified():
    class AI:
        used = "gemini-x"

        def ask(self, prompt, schema=None):
            assert "Budapeşte" in prompt and "Otel" not in prompt  # otel adı dışarı gönderilmez

            def it(i):
                return {"id": i, "name_tr": f"TR {i}", "minutes": 60, "tip": "ipucu"}
            return {"days": [{"date": "2027-03-05", "theme": "Kale", "food": "gulaş", "items": [it("new:Parliament"), it("new:Uydurma"), it("s3"), it("s999")]}],
                    "backup": [], "day_trips": [{"id": "t0", "name_tr": "Uzak yer", "why": "güzel"}], "day_trip_date": "2027-03-07",
                    "outlet_id": "o0", "outlet_date": "2027-03-08"}
    p = make(ai=AI())
    d = next(x for x in p["days"] if x["date"] == "2027-03-05")
    assert [i["name"] for i in d["items"] if i["kind"] == "sight"] == ["TR new:Parliament", "TR s3"] and p["ai"] == "gemini-x"
    assert next(x for x in p["days"] if x["date"] == "2027-03-07")["theme"] == "Günübirlik: Uzak yer"


def test_stage_only_new_requests(monkeypatch):
    monkeypatch.delenv("GEMINI_KEY", raising=False)
    store, req = {}, {"t1": {"requested_at": "a", "stays": [STAY]}, "yok": {"requested_at": "a", "stays": [STAY]}}
    deps = dict(finder=Finder(), router=Router())
    assert I.stage(req, store, {"t1"}, NOW, {}, **deps) == 1 and I.stage(req, store, {"t1"}, NOW, {}, **deps) == 0
    req["t1"]["requested_at"] = "b"
    assert I.stage(req, store, {"t1"}, NOW, {}, **deps) == 1
    assert I.stage(req, store, set(), NOW, {}, **deps) == 0 and store["plans"] == {}


def test_wikivoyage_parsing():
    t = """==See==
* {{see
| name=[[Castle|Kale]] | lat=1.5 | long=2.5 | hours=Tue–Sun 10:00–18:00 | wikidata=Q12 | content=Nice {{convert|1|km}} view }}
* {{see | name=No coords }}
==Go next==
* '''[[Szentendre]]''' — town
"""
    x, = parse_listings(t)
    assert (x["name"], x["lat"], x["qid"]) == ("Kale", 1.5, "Q12") and go_next(t) == ["Szentendre"]


def test_trip_without_travel(tmp_path):
    from radar.config import parse_trip
    from radar.main import run
    d = {"id": "g", "name": "Gezi", "travel": False, "window": {"mode": "range", "start": "2027-04-10", "end": "2027-04-10"},
         "route": {"stops": [{"places": [{"id": "a", "label": "Osaka", "rail": "Osaka"}], "stay_days": 3},
                             {"places": [{"id": "b", "label": "Kyoto", "rail": "Kyoto"}], "stay_days": 2}]}}
    assert parse_trip(d).origins == []
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "trips.json").write_text(json.dumps({"trips": [d]}))
    t = run(tmp_path, mock=True, notify=False)["trips"][0]
    assert t["fixed"]["end"] == "2027-04-13"
    assert [(s["checkin"], s["checkout"]) for s in t["hotel_stays"]] == [("2027-04-10", "2027-04-12"), ("2027-04-12", "2027-04-13")]


def test_shape_roundtrip():
    pts = [(47.5, 19.05), (47.50001, 19.0505), (47.5, 19.051), (47.51, 19.06)]
    back = I.decode(I.encode(pts), 5)
    assert all(abs(a - b) < 1e-5 for p, q in zip(pts, back) for a, b in zip(p, q))
    assert I.simplify(pts, 6) == [pts[0], pts[2], pts[3]]  # 1 metrelik sapma atılır


def test_airport_transfer_uses_route():
    class F(Finder):
        def airport(self, code):
            assert code == "BUD"
            return [(47.43, 19.25)]

    class R(Router):
        def go(self, a, b, when, tz=None, arrive_by=False):
            if a == (47.43, 19.25):
                return {"min": 40, "how": "100E otobüs", "link": "l", "pa": [1, 2], "pb": [3, 4], "legs": [{"m": "otobüs", "line": "100E", "min": 35}]}
            if b == (47.43, 19.25):
                assert arrive_by and when == datetime(2027, 3, 9, 2, 30)
                return {"min": 80, "est": True, "how": "?", "link": "l", "legs": []}
            return super().go(a, b, when, tz)
    s = {**STAY, "in_text": "AJet, VF109, ESB → BUD", "out_text": "Wizz, W6, BUD → IST", "hotel": {**STAY["hotel"], "airport": {"transit": 47, "taxi": 26}}}
    p = I.make({"stays": [s]}, NOW, F(), R(), None)["stays"][0]
    mv = next(i for i in p["days"][0]["items"] if i["kind"] == "move")
    assert mv["b"] == "15:15" and mv["legs"][0]["line"] == "100E"
    out = p["days"][-1]["items"][1]
    assert out["legs"] == [{"m": "taksi", "min": 26}] and out["a"] == "01:54"


def test_tour_descriptions_and_venues():
    class F(Finder):
        def resolve(self, name, centre, max_km, local=""):
            pos = {"Bazilika": 47.79, "Kale": 47.785}.get(name)
            return spot(200 + len(name), name=name, lat=pos, km=33) if pos else None

        def overpass(self, q):
            assert "Kiado" in q
            return [{"lat": 47.504, "lon": 19.051, "tags": {"name": "Kiadó Kocsma", "opening_hours": "Mo-Su 08:00-22:00"}}]

    class R(Router):
        def go(self, a, b, when, tz=None, arrive_by=False):
            return {"min": 60 if abs(a[0] - b[0]) > 0.2 else 12, "how": "tren", "link": "x"}

    class AI:
        used = "g"

        def ask(self, prompt, schema=None):
            assert "Otel" not in prompt
            v = [{"name": "Kiado", "order": "çorba", "why": "yerel"}, {"name": "Hayalet", "order": "x", "why": "y"}]
            if schema:
                return {"days": [{"date": "2027-03-05", "summary": "Güzel gün.", "breakfast": [], "lunch": v, "dinner": []}], "must_do": [{"name": "Tekne", "why": "x"}],
                        "places": [{"id": f"p{i}", "name_tr": f"Ad {i}", "why": "neden", "see": "ne", "price": "3.000 HUF", "price_eur": 7.5} for i in range(40)],
                        "must_eat": [{"name": "Gulaş", "what": "et", "where": ["Kiado", "Yok"]}], "must_drink": []}
            it = [{"id": f"s{i}", "name_tr": f"TR {i}", "minutes": 60, "tip": ""} for i in (1, 2, 3)]
            return {"days": [{"date": "2027-03-05", "theme": "T", "food": "", "items": it}], "backup": [], "outlet_id": "o0", "outlet_date": "2027-03-08", "day_trip_date": "2027-03-07",
                    "day_trips": [{"title": "Tuna Dirseği", "why": "güzel", "stops": [{"id": "new:Bazilika", "name_tr": "B", "minutes": 60}, {"id": "new:Kale", "name_tr": "K", "minutes": 60}]}]}
    p = I.make({"stays": [STAY]}, NOW, F(), R(), AI())["stays"][0]
    assert "error" not in p, p
    trip = next(d for d in p["days"] if d["date"] == "2027-03-07")
    assert trip["theme"] == "Günübirlik: Tuna Dirseği" and [i["kind"] for i in trip["items"] if i["kind"] in ("trip", "sight")] == ["trip", "sight"]
    d = next(x for x in p["days"] if x["date"] == "2027-03-05")
    assert d["summary"] == "Güzel gün." and d["items"][0]["name"] == "Kahvaltı"
    s = next(i for i in d["items"] if i["kind"] == "sight")
    assert (s["name"], s["orig"], s["why"], s["cost"], s["eur"]) == ("Ad 0", "Yer 1", "neden", "3.000 HUF", 7.5) or s["why"] == "neden"
    lunch = next(i for i in d["items"] if i["name"] == "Öğle yemeği")["venues"]
    assert [(v["name"], bool(v.get("ok"))) for v in lunch] == [("Kiado", True), ("Hayalet", False)]
    assert p["musts"]["eat"][0]["where"][0]["ok"] and "ok" not in p["musts"]["eat"][0]["where"][1]
    for d in p["days"]:
        for a, b in zip(d["items"], d["items"][1:]):
            assert a["b"] <= b["a"], (d["date"], a, b)
