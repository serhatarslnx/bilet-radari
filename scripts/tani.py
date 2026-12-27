"""Geçici tanı: Google Flights güvenilir mi? Üç kaynak yan yana."""
import time
from datetime import date
from radar.config import load_settings
from radar.models import Place
from radar.providers.base import Budget, FX, SearchRequest
from radar.providers.google_flights import GoogleFlightsProvider
from radar.providers.kiwi import KiwiProvider
from radar.providers.enuygun import EnuygunProvider
S = load_settings(); X = FX("TRY", S["fx_fallback"])
G, K, E = (P(S, Budget(60, (2, 4)), X) for P in (GoogleFlightsProvider, KiwiProvider, EnuygunProvider))
C = {"ESB": "Ankara", "BUD": "Budapeşte", "IST": "İstanbul", "SAW": "İstanbul", "PRG": "Prag", "BGY": "Milano"}
def top(f):
    s = time.time()
    try:
        o = sorted(f(), key=lambda x: x.price)
        return f"n={len(o)} {time.time()-s:.0f}s", [(x.carrier, x.depart, x.stops, round(x.price), x.bags_included) for x in o[:3]]
    except BaseException as e: return f"HATA {type(e).__name__} {str(e)[:160]}"
for rnd in range(2):
    for a, b, d in [("ESB","BUD","2027-03-04"),("BUD","IST","2027-03-09"),("BUD","SAW","2027-03-09"),("ESB","PRG","2027-03-04"),("PRG","SAW","2027-03-09"),("PRG","ESB","2027-03-12"),("BGY","ESB","2027-03-09"),("ESB","PRG","2027-05-17"),("PRG","ESB","2027-05-22")]:
        r = SearchRequest(a, b, d, 1, "checked", 1, "TRY")
        print(">>> ##", rnd, a, b, d); print(">>>   G", top(lambda: G.search(r)), flush=True)
        if rnd == 0:
            print(">>>   K", top(lambda: K.search(r)))
            print(">>>   E", top(lambda: E.search_leg(Place(a, C[a], "", (a,)), Place(b, C[b], "", (b,)), date.fromisoformat(d), "checked", 1)), flush=True)
