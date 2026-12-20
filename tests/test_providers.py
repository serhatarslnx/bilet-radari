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
