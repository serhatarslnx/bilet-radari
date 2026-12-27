"""Geçici tanı: bütün ücretsiz kaynaklar bugün çalışıyor mu?"""
import asyncio, json, time
from datetime import date
import requests
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from radar.config import load_settings
from radar.models import Place
from radar.providers.base import Budget, FX, SearchRequest
S = load_settings(); FXT = FX("TRY", S["fx_fallback"]); B = lambda: Budget(20, (1, 2))
A, U = Place("a", "Ankara", "TR", ("ESB",)), Place("b", "Budapeşte", "HU", ("BUD",))
def leaf(e):
    while getattr(e, "exceptions", None): e = e.exceptions[0]
    return f"{type(e).__name__}: {' '.join(str(e).split())[:260]}"
def t(name, fn):
    s = time.time()
    try: print(">>>", name, "|", fn(), f"| {time.time()-s:.0f}s", flush=True)
    except BaseException as e: print(">>>", name, "| HATA", leaf(e), f"| {time.time()-s:.0f}s", flush=True)
def top(o): return len(o), [(x.carrier, x.depart, round(x.price)) for x in sorted(o, key=lambda x: x.price)[:3]]
def R(a="ESB", b="BUD", d="2027-03-04"): return SearchRequest(a, b, d, 1, "checked", 1, "TRY")
def kiwi():
    from radar.providers.kiwi import KiwiProvider; return top(KiwiProvider(S, B(), FXT).search(R()))
def eny():
    from radar.providers.enuygun import EnuygunProvider; return top(EnuygunProvider(S, B(), FXT).search_leg(A, U, date(2027, 3, 4), "checked", 1))
def google():
    from radar.providers.google_flights import GoogleFlightsProvider; return top(GoogleFlightsProvider(S, B(), FXT).search(R()))
def fli():
    from fli.search import SearchFlights
    from fli.models import Airport, FlightSearchFilters, FlightSegment, PassengerInfo
    f = FlightSearchFilters(passenger_info=PassengerInfo(adults=1), flight_segments=[FlightSegment(departure_airport=[[Airport.ESB, 0]], arrival_airport=[[Airport.BUD, 0]], travel_date="2027-03-04")])
    r = SearchFlights().search(f); return "sonuç", len(r or []), [getattr(x, "price", None) for x in (r or [])[:3]]
def regio():
    from radar.providers.regiojet import RegioJetProvider; return top(RegioJetProvider(S, B(), FXT).search(R("Bratislava", "Praha", "2027-03-09")))
def flix():
    from radar.providers.flixbus import FlixBusProvider; return top(FlixBusProvider(S, B(), FXT).search(R("Budapest", "Bratislava", "2027-03-07"), ("HU", "SK")))
def db():
    from radar.providers.db_rail import DBRailProvider; return top(DBRailProvider(S, B(), FXT).search(R("Berlin", "Praha", "2027-03-09")))
def trans():
    from radar.providers.transitous import TransitousSchedule; return TransitousSchedule(B()).direct_trains("Budapest", "Bratislava", "2027-03-07")[:3]
def mcp(url, tool=None, args=None):
    async def go():
        async with streamable_http_client(url) as (r, w, *_):
            async with ClientSession(r, w) as s:
                await s.initialize(); n = [x.name for x in (await s.list_tools()).tools]
                if not tool: return "bağlandı", n[:12]
                x = await s.call_tool(tool, args)
                sc = getattr(x, "structured_content", None)
                return getattr(x, "is_error", None), " ".join((json.dumps(sc) if sc else "".join(getattr(c, "text", "") for c in x.content)).split())[:900]
    return lambda: asyncio.run(asyncio.wait_for(go(), 70))
def raw(url):
    def f():
        r = requests.get(url, timeout=25, headers={"User-Agent": "bilet-radari"}); return r.status_code, " ".join(r.text.split())[:120]
    return f
for n, f in [("Kiwi", kiwi), ("Enuygun", eny), ("Google fast-flights", google), ("Google fli", fli),
    ("Skiplagged", mcp("https://mcp.skiplagged.com/mcp", "sk_flights_search", {"origin": "ESB", "destination": "BUD", "departureDate": "2027-03-04", "currency": "TRY", "sort": "price", "limit": 4, "includeHiddenCity": False, "includeVirtualInterlining": False})),
    ("Doorfarer", mcp("https://doorfarer.com/mcp")), ("MAQAMI", mcp("https://mcp.maqami.co/mcp")),
    ("THY", mcp("https://mcp.turkishtechlab.com/mcp")), ("lastminute", mcp("https://mcp.lastminute.com/mcp")),
    ("OctoTrip", mcp("https://mcp.octotrip.app/flights/mcp")), ("eDreams", mcp("https://mcp.edreams.com/mcp")), ("Expedia", mcp("https://mcp.expedia.com/mcp")),
    ("RegioJet", regio), ("FlixBus", flix), ("Transitous", trans), ("DB", db), ("db.transport.rest", raw("https://v6.db.transport.rest/locations?query=Berlin&results=1"))]:
    t(n, f)
