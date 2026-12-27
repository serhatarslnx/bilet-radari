from datetime import date

import pytest

from radar.config import parse_trip
from radar.models import Offer, TripError, total_days
from radar.notify import decide
from radar.optimizer import optimize
from radar.planner import LegQuery, plan

ANK = {"id": "city:ANK", "label": "Ankara", "country": "TR", "airports": ["ESB"]}
BUD = {"id": "city:BUD", "label": "Budapeşte", "country": "HU", "airports": ["BUD"]}
VIE = {"id": "city:VIE", "label": "Viyana", "country": "AT", "airports": ["VIE"]}
IST = {"id": "city:IST", "label": "İstanbul", "country": "TR", "airports": ["IST", "SAW"]}
TODAY = date(2026, 12, 10)


def trip(**over):
    d = {
        "id": "t1",
        "name": "Test",
        "window": {"mode": "range", "start": "2027-03-04", "end": "2027-03-12"},
        "flex_days": 2,
        "route": {"origins": [ANK], "stops": [{"places": [BUD], "stay_days": 6}], "destinations": [IST]},
        "stay_variation": 1,
    }
    d.update(over)
    return parse_trip(d)


def test_total_days_inclusive():
    assert total_days([6]) == 6
    assert total_days([3, 3]) == 5  # Budapeşte'den ayrılış günü Viyana'ya varış günü


def test_user_example_counts():
    t = trip()
    cands, queries = plan(t, TODAY)
    strict6 = [c for c in cands if c.total_days == 6 and not c.flex]
    assert [c.start.day for c in strict6] == [4, 5, 6, 7]
    assert all(c.end.day <= 12 for c in strict6)
    assert {c.total_days for c in cands} == {5, 6, 7}
    flex6 = [c for c in cands if c.total_days == 6 and c.flex]
    assert sorted(c.start.day for c in flex6) == [2, 3, 8, 9]
    # gidiş 2–10 Mart, dönüş 6–14 Mart → 9 + 9 benzersiz sorgu
    assert len(queries) == 18


def test_no_variation_no_flex():
    t = trip(flex_days=0, stay_variation=0)
    cands, _ = plan(t, TODAY)
    assert {(c.start.day, c.end.day) for c in cands} == {(4, 9), (5, 10), (6, 11), (7, 12)}


def test_month_mode():
    t = trip(window={"mode": "month", "month": "2027-02"}, flex_days=0, stay_variation=0)
    cands, _ = plan(t, TODAY)
    assert cands[0].start == date(2027, 2, 1)
    assert max(c.end for c in cands) == date(2027, 2, 28)
    assert len(cands) == 28 - 6 + 1


def test_past_dates_dropped():
    t = trip(window={"mode": "range", "start": "2026-12-08", "end": "2026-12-20"}, flex_days=0, stay_variation=0)
    cands, _ = plan(t, TODAY)
    assert min(c.start for c in cands) == date(2026, 12, 11)


def test_multi_stop_and_alternatives():
    t = trip(route={"origins": [ANK], "stops": [{"places": [BUD], "stay_days": 3}, {"places": [VIE, BUD], "stay_days": 3}],
                    "destinations": [ANK], "modes": ["flight", "train", "flight"]},
             flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    # BUD→BUD olan kombinasyon elenir, yalnızca Viyana kalır
    assert {c.places[2].id for c in cands} == {"city:VIE"}
    c = cands[0]
    assert c.leg_dates[1] - c.leg_dates[0] == date(2027, 3, 6) - date(2027, 3, 4)
    assert c.total_days == 5
    assert {q.mode for q in queries} == {"flight", "train"}


def test_validation():
    with pytest.raises(TripError):
        trip(window={"mode": "range", "start": "2027-03-12", "end": "2027-03-04"})
    with pytest.raises(TripError):
        trip(route={"origins": [ANK], "stops": [], "destinations": [IST]})


def _offer(q: LegQuery, price):
    return Offer("t", "flight", "A", "B", q.date.isoformat(), price, "TRY", bags_included=True)


def test_optimizer_picks_cheapest_and_groups():
    t = trip(flex_days=0, stay_variation=1)
    cands, queries = plan(t, TODAY)
    best = {}
    for q in queries:
        price = 1000 + q.date.day * 10
        if q.date.day == 6 and q.from_place.id == "city:ANK":
            price = 100  # 6 Mart gidiş çok ucuz
        best[q.key] = _offer(q, price)
    res = optimize(t, cands, best, top_n=3)
    keys = [g["key"] for g in res["groups"]]
    assert keys[0] == "6-strict"
    assert res["headline"]["start"] == "2027-03-06"
    assert res["headline"]["total"] == 100 + 1000 + 11 * 10
    assert all(len(g["options"]) <= 3 for g in res["groups"])


def test_missing_prices_skip_candidates():
    t = trip(flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    best = {q.key: (_offer(q, 500) if q.date.day != 4 else None) for q in queries}
    res = optimize(t, cands, best)
    assert res["unpriced_candidates"] == 1
    assert res["groups"][0]["count"] == 3


def test_notify_rules():
    t = trip(target_price=5000)
    res = {"headline": {"total": 4900}, "groups": []}
    assert decide(t, res, None, {"currency": "TRY", "notify": {}}).startswith("İlk")
    prev = {"fingerprint": t.fingerprint(), "last_price": 5200, "all_time_low": 5100}
    assert "Hedef" in decide(t, res, prev, {"currency": "TRY", "notify": {}})
    t2 = trip()
    prev2 = {"fingerprint": t2.fingerprint(), "last_price": 6000, "all_time_low": 5000}
    assert decide(t2, {"headline": {"total": 5900}}, prev2, {"currency": "TRY", "notify": {"drop_percent": 5}}) is None
    assert "düştü" in decide(t2, {"headline": {"total": 5600}}, prev2, {"currency": "TRY", "notify": {"drop_percent": 5}})


# --- kontrol sıklığı -------------------------------------------------------
from datetime import datetime, timedelta, timezone  # noqa: E402

from radar.main import is_due  # noqa: E402

TR = timezone(timedelta(hours=3))


def test_frequency_parsing():
    assert trip().frequency == "daily"
    assert trip(frequency="hourly").frequency == "hourly"
    with pytest.raises(TripError):
        trip(frequency="minutely")
    # sıklık değişince geçmiş sıfırlanmasın
    assert trip(frequency="hourly").fingerprint() == trip().fingerprint()


def test_is_due():
    t = trip()
    now = datetime(2027, 1, 10, 9, 17, tzinfo=TR)
    prev = {"fingerprint": t.fingerprint(), "searched_at": "2027-01-10T06:17:00+03:00"}
    assert is_due(trip(frequency="hourly"), prev, now, 6)
    assert not is_due(t, prev, now, 6)                       # bugün zaten tarandı
    prev_y = dict(prev, searched_at="2027-01-09T06:17:00+03:00")
    assert not is_due(t, prev_y, datetime(2027, 1, 10, 5, 17, tzinfo=TR), 6)  # saat daha gelmedi
    assert is_due(t, prev_y, datetime(2027, 1, 10, 6, 17, tzinfo=TR), 6)
    assert is_due(t, prev_y, datetime(2027, 1, 10, 7, 40, tzinfo=TR), 6)      # gecikmeli çalışma
    assert is_due(t, None, now, 6)                           # hiç taranmamış
    assert is_due(t, dict(prev, fingerprint="baska"), now, 6)  # tanım değişmiş


def test_drop_measured_from_last_notified():
    t = trip()
    rules = {"currency": "TRY", "notify": {"drop_percent": 5, "on_new_low": True}}
    # 8000'de bildirildi, fiyat 9000'e çıktı, şimdi 8500: son bildirilene göre düşüş yok
    prev = {"fingerprint": t.fingerprint(), "last_price": 9000, "all_time_low": 8000, "last_notified_price": 8000}
    assert decide(t, {"headline": {"total": 8500}}, prev, rules) is None
    # 7500: hem yeni en düşük hem düşüş
    assert decide(t, {"headline": {"total": 7500}}, prev, rules) is not None


def test_unpriced_train_leg_keeps_trip(monkeypatch):
    from radar.search import Searcher
    t = trip(route={"origins": [ANK], "stops": [{"places": [BUD], "stay_days": 3}, {"places": [VIE], "stay_days": 3}],
                    "destinations": [ANK], "modes": ["flight", "train", "flight"]}, flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    s = Searcher({"currency": "TRY", "train_providers": [], "max_requests_per_run": 100,
                  "request_delay_seconds": [0, 0], "bus_fallback": False, "rail_schedules": False}, mock=False)
    monkeypatch.setattr(s, "_flight", lambda trip_, q: [_offer(q, 1000)])
    offers, _ = s.search_trip(t, queries)
    best = {k: v[0] for k, v in offers.items()}
    res = optimize(t, cands, best)
    o = res["headline"]
    assert o["missing_prices"] == 1 and o["total"] == 2000
    assert [l["provider"] for l in o["legs"]] == ["t", "none", "t"]


def test_train_fallback_order(monkeypatch):
    """Tren fiyatı yoksa: elle girilen fiyat > FlixBus > fiyatsız; tren saatleri hepsine eklenir."""
    from radar.models import Offer
    from radar.search import Searcher
    route = {"origins": [ANK], "stops": [{"places": [BUD], "stay_days": 3}, {"places": [VIE], "stay_days": 3}],
             "destinations": [ANK], "modes": ["flight", "train", "flight"]}
    sched = [{"dep": "07:30", "arr": "09:55", "name": "RJ 174", "from": "Budapest-Nyugati", "to": "Wien", "day_offset": 0}]

    def searcher():
        s = Searcher({"currency": "TRY", "train_providers": [], "max_requests_per_run": 100,
                      "request_delay_seconds": [0, 0], "fx_fallback": {"EUR": 44.0}}, mock=False)
        s.fx.rates["EUR"] = 44.0
        s.fx_eur.rates["TRY"] = 1 / 44.0
        monkeypatch.setattr(s, "_flight", lambda trip_, q: [_offer(q, 1000)])
        monkeypatch.setattr(s.schedule, "direct_trains", lambda a, b, d: sched)
        return s

    # 1) FlixBus fiyatı toplama girer
    t = trip(route=route, flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    s = searcher()
    bus = Offer("flixbus", "bus", "Budapest", "Wien", "x", 550.0, "TRY", carrier="FlixBus", price_eur=12.5)
    monkeypatch.setattr(s.bus, "search", lambda req, c: [bus])
    offers, _ = s.search_trip(t, queries)
    res = optimize(t, cands, {k: min(v, key=lambda o: o.price) for k, v in offers.items()})
    legs = res["headline"]["legs"]
    assert [l["mode"] for l in legs] == ["flight", "bus", "flight"]
    assert res["headline"]["total"] == 2550 and res["headline"]["missing_prices"] == 0
    assert legs[1]["schedule"][0]["name"] == "RJ 174" and "schedule" not in legs[0]

    # 2) elle girilen fiyat otobüsün önüne geçer (otobüs sorulmaz)
    t = trip(route={**route, "manual_prices": [None, {"amount": 30, "currency": "EUR"}, None]}, flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    s = searcher()
    monkeypatch.setattr(s.bus, "search", lambda req, c: (_ for _ in ()).throw(AssertionError("sorulmamalı")))
    offers, _ = s.search_trip(t, queries)
    res = optimize(t, cands, {k: min(v, key=lambda o: o.price) for k, v in offers.items()})
    leg = res["headline"]["legs"][1]
    assert leg["provider"] == "manual" and leg["price"] == 1320 and leg["price_eur"] == 30
    assert leg["schedule"] == sched

    # 3) ikisi de yoksa fiyatsız yer tutucu, saatler yine görünür
    t = trip(route=route, flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)
    s = searcher()
    monkeypatch.setattr(s.bus, "search", lambda req, c: [])
    offers, _ = s.search_trip(t, queries)
    res = optimize(t, cands, {k: min(v, key=lambda o: o.price) for k, v in offers.items()})
    leg = res["headline"]["legs"][1]
    assert leg["provider"] == "none" and leg["schedule"] == sched and res["headline"]["missing_prices"] == 1


def test_manual_price_parsing():
    route = {"origins": [ANK], "stops": [{"places": [BUD], "stay_days": 3}], "destinations": [ANK],
             "modes": ["flight", "train"], "manual_prices": [{"amount": 50, "currency": "EUR"}, {"amount": "25", "currency": "eur"}]}
    t = trip(route=route)
    assert t.manual_prices == [None, (25.0, "EUR")]  # uçak bacağına elle fiyat uygulanmaz


def test_price_check_merges_and_survives_failure(monkeypatch):
    from radar.models import Offer
    from radar.providers.base import ProviderError
    from radar.search import Searcher
    t = trip(flex_days=0, stay_variation=0)
    cands, queries = plan(t, TODAY)

    def go(leg):
        s = Searcher({"currency": "TRY", "train_providers": [], "request_delay_seconds": [0, 0]})
        s.checker.budget.delay = (0, 0)
        offers = {q.key: [_offer(q, 1000)] for q in queries}
        n = {"c": 0}

        def fake(a, b, day, bags, stops):
            n["c"] += 1
            return leg(s, day)
        monkeypatch.setattr(s.checker, "search_leg", fake)
        pick = lambda: optimize(t, cands, {k: min(v, key=lambda o: o.price) for k, v in offers.items()})
        res, done = pick(), set()
        for _ in range(3):
            if not s.check_prices(t, queries, res, offers, done):
                break
            res = pick()
        return s, res["headline"], n["c"]

    _, h, n = go(lambda s, d: [Offer("enuygun", "flight", "X", "Y", d.isoformat(), 800, "TRY")])
    assert h["total"] == 1600 and n <= 8
    assert h["legs"][0]["provider"] == "enuygun" and h["legs"][0]["check"]["prices"]["enuygun"] == 800

    def boom(s, d):
        s.checker.consecutive_failures += 1
        raise ProviderError("429")
    s, h, n = go(boom)
    assert h["total"] == 2000 and n == 2 and h["legs"][0]["check"]["ok"] is False


def test_scrappa_reference_only_and_quota(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from radar import scrappa
    t = trip()
    now = datetime(2026, 12, 27, 13, 0, tzinfo=timezone(timedelta(hours=3)))
    calls = []

    def fake(key, o, d, day, ms, cur):
        calls.append(day)
        return [{"price": 5519, "carrier": "Pegasus", "ids": ["PC1"]}, {"price": 5846, "carrier": "AJet", "ids": ["VF3013", "VF109"]}]
    monkeypatch.setattr(scrappa, "fetch", fake)

    def out(n):
        legs = [{"mode": "flight", "origin": "ESB", "destination": "BUD", "date": f"2027-03-{i + 1:02d}", "price": 7892,
                 "note": "VF3013 / VF109, aktarma: SAW"} for i in range(n)]
        return [{"id": t.id, "headline": {"total": 1, "legs": legs}, "groups": []}]
    s, store, o = {"currency": "TRY"}, {}, out(20)
    assert scrappa.stage([t], o, store, s, now, set(), "k") == scrappa.DAILY  # günlük sınır
    leg = o[0]["headline"]["legs"][0]
    assert leg["ref"]["same"] == 5846 and leg["ref"]["low"] == 5519 and leg["price"] == 7892 and o[0]["headline"]["total"] == 1
    assert "ref" not in o[0]["headline"]["legs"][19]
    assert scrappa.stage([t], out(5), store, s, now + timedelta(hours=5), set(), "k") == 0  # aynı gün tekrar sorulmaz
    store["used"] = scrappa.MONTHLY
    assert scrappa.stage([t], out(5), store, s, now + timedelta(days=1), set(), "k") == 0  # aylık sınır
    assert scrappa.stage([t], out(5), store, s, now + timedelta(days=6), set(), "k") == 5  # yeni ay
    assert scrappa.stage([t], out(5), {}, s, now, set(), "") == 0  # anahtar yok
