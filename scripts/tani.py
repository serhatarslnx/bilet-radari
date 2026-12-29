"""Geçici tanı: çevre rotası ve mekan araması (Gemini'siz)."""
import logging, time
from datetime import date
from radar import itinerary as I, extras as E
from radar.places import PlaceFinder, OVERPASS
def P(*a): print(">>>", *a, flush=True)
class H(logging.Handler):
    def emit(self, r): P("LOG", r.getMessage()[:300])
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.INFO)

f, R = PlaceFinder(), I.Router()
s = I.StayPlanner({"label": "Budapeşte"}, f, R, None, date.today()); s.centre = s.base = (47.4983, 19.0408); s.tz = "Europe/Budapest"; s.ids = {}; s.used = set()
def st(n, l, m, h=""): return {"id": "new:" + n, "name_tr": n, "local": l, "minutes": m, "hours": h}
tour = {"title": "Tuna Dirseği", "why": "", "stops": [st("Esztergom Basilica", "Esztergomi bazilika, Esztergom", 75), st("Esztergom Castle Museum", "Vármúzeum, Esztergom", 45), st("Visegrad Royal Palace", "Királyi Palota, Visegrád", 45),
    st("Visegrad Citadel", "Fellegvár, Visegrád", 60), st("Szentendre Main Square", "Fő tér, Szentendre", 45), st("Margit Kovacs Ceramic Museum", "Kovács Margit Kerámiamúzeum, Szentendre", 45)]}
for d in (date(2027, 3, 6), date(2027, 3, 7)):
    r = s._pick_tour([tour], d)
    for i in (r or {"row": {"items": []}})["row"]["items"]: P(d, i["a"], i["b"], i["name"], (i.get("text") or "")[:160])

for a, b in (((47.7936, 18.9801), (47.6667, 19.0757)), ((47.7936, 18.9801), s.base)):
    from datetime import datetime
    print(">>>", R.go(a, b, datetime(2027, 3, 6, 15, 0), "Europe/Budapest")["how"])
