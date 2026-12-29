"""Geçici tanı: çevre rotası ve mekan araması (Gemini'siz)."""
import logging, time
from datetime import date
from radar import itinerary as I, extras as E
from radar.places import PlaceFinder, OVERPASS
def P(*a): print(">>>", *a, flush=True)
class H(logging.Handler):
    def emit(self, r): P("LOG", r.getMessage()[:300])
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.INFO)
import requests
for u in OVERPASS + ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]:
    t = time.time()
    try: r = requests.post(u, data={"data": "[out:json][timeout:20];node(around:500,47.4979,19.0402)[amenity=cafe];out 3;"}, timeout=40, headers={"User-Agent": "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"}); P(u, r.status_code, round(time.time() - t, 1), len(r.text))
    except Exception as e: P(u, type(e).__name__)
f, R = PlaceFinder(), I.Router()
s = I.StayPlanner({"label": "Budapeşte"}, f, R, None, date.today()); s.centre = s.base = (47.4983, 19.0408); s.tz = "Europe/Budapest"; s.ids = {}; s.used = set()
def st(n, l, m, h=""): return {"id": "new:" + n, "name_tr": n, "local": l, "minutes": m, "hours": h}
tour = {"title": "Tuna Dirseği", "why": "", "stops": [st("Esztergom Basilica", "Esztergomi bazilika, Esztergom", 75), st("Esztergom Castle Museum", "Vármúzeum, Esztergom", 45), st("Visegrad Royal Palace", "Királyi Palota, Visegrád", 45),
    st("Visegrad Citadel", "Fellegvár, Visegrád", 60), st("Szentendre Main Square", "Fő tér, Szentendre", 45), st("Margit Kovacs Ceramic Museum", "Kovács Margit Kerámiamúzeum, Szentendre", 45)]}
for d in (date(2027, 3, 6), date(2027, 3, 7)):
    r = s._pick_tour([tour], d)
    for i in (r or {"row": {"items": []}})["row"]["items"]: P(d, i["a"], i["b"], i["name"], (i.get("text") or "")[:160])
names = ["Hungarikum Bisztró", "Kisharang Étkezde", "Menza", "Ruszwurm Cukrászda", "Fatál Étterem", "Hayalet Lokantası", "Gettó Gulyás", "Molnár's Kürtőskalács"]
t = time.time(); v = E.find_venues(f, names, s.centre, []); P("mekan", round(time.time() - t), {k: len(x) for k, x in v.items()})
f.overpass = lambda q: []
t = time.time(); v = E.find_venues(f, names, s.centre, []); P("nominatim", round(time.time() - t), v)
P("outlet", f.nominatim("outlet", "Outlet", s.centre, 60), f.nominatim("outlet", "Outlet", (50.0875, 14.42), 60))
