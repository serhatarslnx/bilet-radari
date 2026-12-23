"""Sağlayıcıların yanıt dönüştürme mantığı (ağa çıkmadan, örnek yanıtlarla)."""
import fast_flights
from fast_flights.model import Airport, CarbonEmission, Flights, SimpleDatetime, SingleFlight

from radar.providers import google_flights as gf
from radar.providers.base import FX, Budget, SearchRequest
from radar.providers.db_rail import DBRailProvider
from radar.providers.tcdd import TCDDProvider, norm

SETTINGS = {"currency": "TRY", "language": "en-US"}


def fx():
    f = FX("TRY", {"EUR": 44.0})
    f.rates["EUR"] = 44.0
    return f


def seg(a, b, d, dep, arr, arr_d=None, dur=120):
    return SingleFlight(Airport(a, a), Airport(b, b), SimpleDatetime(d, dep), SimpleDatetime(arr_d or d, arr), dur, "A320")


def test_google_conversion(monkeypatch):
    res = fast_flights.ResultList([
        Flights("multi", 3500, ["Pegasus"], [seg("ESB", "SAW", (2027, 3, 6), (6, 0), (7, 10), dur=70),
                                             seg("SAW", "BUD", (2027, 3, 6), (8, 40), (9, 15), dur=155)],
                CarbonEmission(1, 1)),
        Flights("PC", None, ["Pegasus"], [seg("ESB", "BUD", (2027, 3, 6), (6, 0), (7, 0))], CarbonEmission(1, 1)),
    ])
    monkeypatch.setattr(fast_flights, "get_flights", lambda q, **k: res)
    p = gf.GoogleFlightsProvider(SETTINGS, Budget(10, (0, 0)), fx())
    req = SearchRequest("ESB", "BUD", "2027-03-06", 1, "checked", 1, "TRY")
    offers = p.search(req)
    assert len(offers) == 1  # fiyatsız olan atlanır
    o = offers[0]
    assert (o.price, o.stops, o.depart, o.arrive, o.origin, o.destination) == (3500, 1, "06:00", "09:15", "ESB", "BUD")
    assert o.duration_min == 70 + 155 + 90
    assert o.bags_included is True
    assert o.link.startswith("https://www.google.com/travel/flights/search?tfs=")
    q = p._query(req)
    assert q.checked_bags == 1 and q.carry_on_bags == 0 and q.currency == "TRY"


def test_google_error_counts(monkeypatch):
    def boom(q, **k):
        raise AttributeError("'NoneType' object has no attribute 'text'")
    monkeypatch.setattr(fast_flights, "get_flights", boom)
    monkeypatch.setattr(gf.time, "sleep", lambda s: None)
    p = gf.GoogleFlightsProvider(SETTINGS, Budget(10, (0, 0)), fx())
    req = SearchRequest("ESB", "BUD", "2027-03-06", 1, "none", None, "TRY")
    for _ in range(3):
        try:
            p.search(req)
        except Exception:
            pass
    assert p.consecutive_failures == 3
    assert p.budget.used == 3  # okunamayan sayfa sağlayıcı düzeyinde tekrar denenmez (getirici dener)


def test_google_no_route_is_empty_not_error(monkeypatch):
    def no_route(q, **k):
        raise TypeError("'NoneType' object is not subscriptable")
    monkeypatch.setattr(fast_flights, "get_flights", no_route)
    p = gf.GoogleFlightsProvider(SETTINGS, Budget(10, (0, 0)), fx())
    assert p.search(SearchRequest("BTS", "PRG", "2027-03-07", 1, "checked", 1, "TRY")) == []
    assert p.consecutive_failures == 0


def test_db_parse(monkeypatch):
    p = DBRailProvider(SETTINGS, Budget(10, (0, 0)), fx())
    p._stations = {"budapest": {"id": "A=1@O=Budapest-Keleti@L=5500017@", "name": "Budapest-Keleti"},
                   "wien": {"id": "A=1@O=Wien Hbf@L=8103000@", "name": "Wien Hbf"}}

    class R:
        ok = True

        def raise_for_status(self):
            pass

        def json(self):
            return {"intervalle": [{"verbindungen": [{
                "verbindung": {
                    "verbindungsAbschnitte": [
                        {"verkehrsmittel": {"typ": "PUBLICTRANSPORT", "name": "RJX 62"},
                         "abfahrtsZeitpunkt": "2027-03-07T08:40:00", "ankunftsZeitpunkt": "2027-03-07T11:19:00"}],
                    "umstiegsAnzahl": 0, "verbindungsDauerInSeconds": 9540},
                "angebotsPreis": {"betrag": 19.9, "waehrung": "EUR"}}]}]}

    monkeypatch.setattr(p.session, "post", lambda *a, **k: R())
    offers = p.search(SearchRequest("Budapest", "Wien", "2027-03-07", 1, "checked", 1, "TRY"))
    assert len(offers) == 1
    o = offers[0]
    assert round(o.price, 1) == round(19.9 * 44, 1)
    assert (o.depart, o.arrive, o.stops, o.duration_min, o.mode) == ("08:40", "11:19", 0, 159, "train")


def test_tcdd_resolve_and_parse(monkeypatch):
    monkeypatch.setenv("TCDD_TOKEN", "x")
    p = TCDDProvider(SETTINGS, Budget(10, (0, 0)), fx())
    assert norm("İstanbul") == "istanbul" and norm("ESKİŞEHİR") == "eskisehir"
    assert p.resolve("Ankara")[0]["name"] == "ANKARA GAR"
    assert p.resolve("İstanbul")[0]["name"] == "İSTANBUL(PENDİK)"
    assert p.resolve("Eskişehir")[0]["name"] == "ESKİŞEHİR"
    data = {"trainLegs": [{"trainAvailabilities": [
        {"minPrice": 930, "trains": [{"commercialName": "YHT ANKARA - İSTANBUL",
                                      "trainSegments": [{"departureTime": "2027-03-06T06:00:00",
                                                         "arrivalTime": "2027-03-06T10:15:00"}],
                                      "cabinClassAvailabilities": [{"availabilityCount": 12}]}]},
        {"minPrice": 800, "trains": [{"commercialName": "DOLU", "trainSegments": [],
                                      "cabinClassAvailabilities": [{"availabilityCount": 0}]}]},
    ]}]}
    monkeypatch.setattr(p, "_post", lambda *a: data)
    offers = p.search(SearchRequest("Ankara", "İstanbul", "2027-03-06", 2, "checked", 1, "TRY"))
    assert len(offers) == 1
    assert offers[0].price == 1860 and offers[0].depart == "06:00" and offers[0].duration_min == 255


class _Res:
    def __init__(self, url, text):
        self.url, self.text = url, text


SGSYNC = "https://www.google.com/sgsync?url=https://www.google.com/travel/flights?tfs%3DABC%26curr%3DTRY&sig=x"


def _query():
    return gf.GoogleFlightsProvider(SETTINGS, Budget(10, (0, 0)), fx())._query(
        SearchRequest("ESB", "BUD", "2027-03-06", 1, "checked", 1, "TRY"))


def test_session_fetch_follows_sgsync(monkeypatch):
    calls = []

    def get(url, params=None):
        calls.append(url)
        if len(calls) == 1:
            return _Res(SGSYNC, "<html>sync</html>")
        return _Res(url, '<script class="ds:1">data</script>')

    f = gf.session_fetcher()
    monkeypatch.setattr(f, "client", lambda: type("C", (), {"get": staticmethod(get)})())
    assert "ds:1" in f.fetch_html(_query())
    assert calls[1] == "https://www.google.com/travel/flights?tfs=ABC&curr=TRY"


def test_session_fetch_new_session_after_repeated_sgsync(monkeypatch):
    calls, sessions = [], []
    f = gf.session_fetcher()

    def make_client():
        if f._client is None:
            f._client = object()
            sessions.append(f._client)

        def get(url, params=None):
            calls.append(url)
            if len(calls) <= 3:  # ilk istek, adres takibi ve ilk yeni oturum ara sayfaya düşer
                return _Res(SGSYNC, "<html>sync</html>")
            return _Res(url, '<script class="ds:1">data</script>')
        return type("C", (), {"get": staticmethod(get)})()

    monkeypatch.setattr(f, "client", make_client)
    monkeypatch.setattr(gf.time, "sleep", lambda s: None)
    assert "ds:1" in f.fetch_html(_query())
    assert len(calls) == 4 and len(sessions) == 3 and f.sgsync_count == 2


def test_google_not_found_retried_once(monkeypatch):
    calls = {"n": 0}

    def nf(q, **k):
        calls["n"] += 1
        raise fast_flights.FlightsNotFound("no flights found; received error")
    monkeypatch.setattr(fast_flights, "get_flights", nf)
    monkeypatch.setattr(gf.time, "sleep", lambda s: None)
    p = gf.GoogleFlightsProvider(SETTINGS, Budget(10, (0, 0)), fx())
    assert p.search(SearchRequest("ESB", "BUD", "2027-03-04", 1, "checked", 1, "TRY")) == []
    assert calls["n"] == 2 and p.consecutive_failures == 0


def test_regiojet_parse(monkeypatch):
    from radar.providers.regiojet import RegioJetProvider

    class R:
        def __init__(self, js):
            self.js = js

        def raise_for_status(self):
            pass

        def json(self):
            return self.js

    locations = [{"country": "Czech Republic", "cities": [{"id": 10202003, "name": "Prague", "aliases": ["Praha", "Prag"]}]},
                 {"country": "Slovakia", "cities": [{"id": 10202001, "name": "Bratislava", "aliases": []}]}]
    routes = {"routes": [
        {"departureTime": "2027-03-07T05:17:00.000+01:00", "arrivalTime": "2027-03-07T09:52:00.000+01:00",
         "vehicleTypes": ["TRAIN"], "transfersCount": 0, "freeSeatsCount": 292, "priceFrom": 11.9, "bookable": True},
        {"departureTime": "2027-03-07T08:00:00.000+01:00", "arrivalTime": "2027-03-07T13:00:00.000+01:00",
         "vehicleTypes": ["TRAIN", "BUS"], "transfersCount": 1, "freeSeatsCount": 10, "priceFrom": 5.0, "bookable": True},
        {"departureTime": "2027-03-09T05:17:00.000+01:00", "arrivalTime": "2027-03-09T09:52:00.000+01:00",
         "vehicleTypes": ["TRAIN"], "transfersCount": 0, "freeSeatsCount": 292, "priceFrom": 3.0, "bookable": True},
    ]}
    p = RegioJetProvider(SETTINGS, Budget(10, (0, 0)), fx())
    monkeypatch.setattr(p.session, "get", lambda url, **k: R(locations if url.endswith("locations") else routes))
    offers = p.search(SearchRequest("Bratislava|Bratislava", "Praha|Prag", "2027-03-07", 2, "checked", 1, "TRY"))
    assert len(offers) == 1  # otobüslü ve başka günkü seferler elenir
    o = offers[0]
    assert round(o.price, 2) == round(11.9 * 2 * 44, 2)
    assert (o.depart, o.arrive, o.duration_min, o.stops, o.carrier) == ("05:17", "09:52", 275, 0, "RegioJet")
    assert p.search(SearchRequest("Ankara|Ankara", "Praha|Prag", "2027-03-07", 1, "none", 1, "TRY")) == []


def _kiwi_itinerary(day, hh, price, carrier="Wizz Air", num="W62488", checked=1):
    return {
        "price": price, "bookingUrl": "https://kiwi.com/u/x",
        "baggage": {"personalItem": 1, "cabinBag": 0, "checkedBag": checked},
        "outbound": {"from": "ESB", "to": "BUD", "departureTime": f"{day}T{hh}:00", "arrivalTime": f"{day}T{hh}:30",
                     "durationSeconds": 7200, "stops": 0, "route": ["ESB", "BUD"],
                     "segments": [{"carrierName": carrier, "flightNumber": num}]},
    }


def test_kiwi_window_and_bags(monkeypatch):
    from radar.providers import kiwi as K
    from radar.providers.base import FX, Budget, SearchRequest

    calls = []

    async def fake_call(args):
        calls.append(args)
        if "departureDateTo" in args:  # 3 günlük pencere: 11 ve 13 Mart'ta uçuş var, 12'de yok
            return {"currency": "TRY", "itineraries": [_kiwi_itinerary("2027-03-11", "10", 4056),
                                                        _kiwi_itinerary("2027-03-13", "11", 4500)]}
        return {"currency": "TRY", "itineraries": [_kiwi_itinerary("2027-03-12", "09", 6000)]}

    monkeypatch.setattr(K, "_call", fake_call)
    fx = FX("TRY", {})
    fx.rates = {"TRY": 1.0}
    p = K.KiwiProvider({}, Budget(50, (0, 0)), fx)
    req = lambda d: SearchRequest("ESB", "BUD", d, 1, "checked", None, "TRY")  # noqa: E731
    a = p.search(req("2027-03-11"))
    assert a[0].price == 4056 and a[0].bags_included is True and a[0].carrier == "Wizz Air"
    assert calls[0]["adults_hold_bags"] == [1] and calls[0]["departureDateTo"] == "13/03/2027"
    assert p.search(req("2027-03-13"))[0].price == 4500  # pencereden, yeni istek yok
    assert len(calls) == 1
    b = p.search(req("2027-03-12"))  # pencerede yoktu: yeni pencere + tek gün
    assert b[0].price == 6000


def test_flixbus_conversion(monkeypatch):
    from radar.providers.flixbus import FlixBusProvider
    p = FlixBusProvider(SETTINGS, Budget(10, (0, 0)), fx())
    calls = []

    def fake(url, params):
        calls.append(url)
        if "autocomplete" in url:
            return {"Budapest": [{"name": "Budapest", "country": "hu", "id": "B1"}, {"name": "Budapest Airport", "country": "hu", "id": "B2"}],
                    "Bratislava": [{"name": "Bratislava Airport", "country": "sk", "id": "X"}, {"name": "Bratislava", "country": "sk", "id": "S1"}]}[params["q"]]
        assert params["from_city_id"] == "B1" and params["to_city_id"] == "S1" and params["departure_date"] == "07.03.2027"
        return {"trips": [{"results": {
            "a": {"status": "available", "price": {"total": 12.49}, "departure": {"date": "2027-03-07T07:00:00+01:00"},
                  "arrival": {"date": "2027-03-07T09:30:00+01:00"}, "legs": [{"means_of_transport": "bus"}]},
            "b": {"status": "full", "price": {"total": 5}, "departure": {"date": "2027-03-07T08:00:00+01:00"},
                  "arrival": {"date": "2027-03-07T10:30:00+01:00"}, "legs": []},
            "c": {"status": "available", "price": {"total": 9}, "departure": {"date": "2027-03-08T00:30:00+01:00"},
                  "arrival": {"date": "2027-03-08T03:00:00+01:00"}, "legs": []}}}]}

    monkeypatch.setattr(p, "_get", fake)
    req = SearchRequest("Budapest|Budapeşte", "Bratislava|Bratislava", "2027-03-07", 1, "checked", 1, "TRY")
    out = p.search(req, ("HU", "SK"))
    assert len(out) == 1
    o = out[0]
    assert (o.mode, o.carrier, o.depart, o.arrive, o.duration_min, o.bags_included) == ("bus", "FlixBus", "07:00", "09:30", 150, True)
    assert round(o.price, 2) == round(12.49 * 44, 2) and o.price_eur == 12.49 and "rideDate=07.03.2027" in o.link
    p.search(req, ("HU", "SK"))
    assert sum("autocomplete" in c for c in calls) == 2  # şehir kimlikleri önbellekte


def test_transitous_direct_trains(monkeypatch):
    from radar.providers.transitous import TransitousSchedule
    s = TransitousSchedule(Budget(20, (0, 0)))
    plans = []

    def leg(mode, name, a, b, t0, t1):
        return {"mode": mode, "routeShortName": name, "startTime": t0, "endTime": t1,
                "from": {"name": a, "tz": "Europe/Budapest"}, "to": {"name": b, "tz": "Europe/Bratislava"}}

    def fake(path, params):
        if path == "geocode":
            return [{"type": "PLACE", "name": params["text"]},
                    {"type": "STOP", "name": "Budapest-Nyugati", "id": "NY", "modes": ["LONG_DISTANCE"]},
                    {"type": "STOP", "name": "Kőbánya", "id": "KO", "modes": ["REGIONAL_RAIL"]},
                    {"type": "STOP", "name": "Bratislava hl.st.", "id": "BR", "modes": ["LONG_DISTANCE"]}]
        plans.append(params["fromPlace"])
        return {"itineraries": [
            {"legs": [leg("WALK", "", "x", "y", "", ""), leg("HIGHSPEED_RAIL", "RJ 174", "Budapest-Nyugati", "Bratislava hl.st.", "2027-03-07T06:30:00Z", "2027-03-07T08:55:00Z")]},
            {"legs": [leg("LONG_DISTANCE", "rj  174", "Budapest-Nyugati pu", "Bratislava", "2027-03-07T06:25:00Z", "2027-03-07T08:55:00Z")]},
            {"legs": [leg("LONG_DISTANCE", "EC 140", "Kelenföld", "Wien", "2027-03-07T07:30:00Z", "2027-03-07T10:00:00Z"),
                      leg("REGIONAL_RAIL", "REX 2", "Wien", "Bratislava", "2027-03-07T10:30:00Z", "2027-03-07T11:30:00Z")]},
            {"legs": [leg("LONG_DISTANCE", "EC 130", "Budapest-Nyugati", "Bratislava hl.st.", "2027-03-07T06:12:00Z", "2027-03-07T08:44:00Z")]},
        ]}

    monkeypatch.setattr(s, "_get", fake)
    out = s.direct_trains("Budapest", "Bratislava", "2027-03-07")
    assert [(x["dep"], x["arr"], x["name"]) for x in out] == [("07:12", "09:44", "EC 130"), ("07:30", "09:55", "RJ 174")]
    n = len(plans)
    assert s.direct_trains("Budapest", "Bratislava", "2027-03-08") == out and len(plans) == n  # şehir çifti başına bir kez


def test_regiojet_retries_once(monkeypatch):
    import requests
    from radar.providers.regiojet import RegioJetProvider
    import radar.providers.regiojet as rj
    monkeypatch.setattr(rj.time, "sleep", lambda s: None)
    p = RegioJetProvider(SETTINGS, Budget(10, (0, 0)), fx())
    n = {"c": 0}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"routes": []}

    def get(url, params=None, timeout=None):
        n["c"] += 1
        if n["c"] == 1:
            raise requests.ConnectTimeout("zaman aşımı")
        return R()

    monkeypatch.setattr(p.session, "get", get)
    assert p._get("u") == {"routes": []} and n["c"] == 2


def test_train_name():
    from radar.providers.transitous import train_name
    assert [train_name(x) for x in ["railjet 174", "rj  276", "EC 130", "railjet xpress 1160", "gyorsvonat 842", ""]] == \
        ["RJ 174", "RJ 276", "EC 130", "RJX 1160", "gyorsvonat 842", "Tren"]


def test_kiwi_airline_links():
    from radar.providers.kiwi import airline_links
    segs = [{"carrier": "VF"}, {"carrier": "VF"}, {"carrier": "W6"}, {"carrier": "LH"}]
    links = airline_links(segs, "ESB", "BUD", "2027-03-04", 1)
    names = [x["name"] for x in links]
    assert names[0].startswith("Google Flights") and "ESB" in links[0]["url"] and "2027-03-04" in links[0]["url"]
    assert names[1:] == ["AJet sitesinde bak", "Wizz Air sitesinde bak"]
    assert links[2]["url"] == "https://wizzair.com/tr-tr/booking/select-flight/ESB/BUD/2027-03-04/null/1/0/0/null"


def _eny(num, dep, arr, price, bag=None, baggage="cabin 1x4 kg, no checked bag", stops=0):
    f = {"airline": "AJet", "flight_numbers": num, "departure": dep, "arrival": arr, "stops": stops,
         "duration": "5h40m", "price": price, "baggage": baggage}
    if bag:
        f["baggage_fare"] = {"price": bag}
    return f


def test_enuygun_bag_fares_and_filters(monkeypatch):
    from datetime import date
    from radar.models import Place
    from radar.providers import enuygun as E
    seen = {}

    async def fake(args):
        seen.update(args)
        d = "04.03.2027"
        return {"currency": "TRY", "search_url": "https://www.enuygun.com/x", "flights": {"departure": [
            _eny("VF1 VF2", f"{d} 09:55 ESB", f"{d} 13:35 BUD", "6.128 TL", "7.868 TL", stops=1),
            _eny("LH1", f"{d} 07:00 ESB", f"{d} 13:40 BUD", "20.761 TL", baggage="cabin 1x8 kg, checked 1x23 kg"),
            _eny("XX1", f"{d} 07:00 ESB", f"{d} 13:40 BUD", "100 TL"),  # valizli fiyatı yok
            _eny("YY1", f"{d} 07:00 SAW", f"{d} 13:40 BUD", "100 TL", "200 TL"),  # istenmeyen havalimanı
            _eny("ZZ1", f"{d} 07:00 ESB", f"{d} 13:40 BUD", "100 TL", "200 TL", stops=2)]}}

    monkeypatch.setattr(E, "_call", fake)
    p = E.EnuygunProvider({}, Budget(5, (0, 0)), fx())
    out = p.search_leg(Place("a", "Ankara", "TR", ("ESB",)), Place("b", "Budapeşte", "HU", ("BUD",)), date(2027, 3, 4), "checked", 1)
    assert seen["checked_baggage_kg"] == 20 and seen["departure_date"] == "04.03.2027"
    assert [(o.price, o.duration_min) for o in out] == [(7868, 340), (20761, 340)]
    assert out[0].alt_links[1]["name"] == "AJet sitesinde bak" and out[0].bags_included
    assert E.parse_price("1.234,50 TL") == 1234.5
