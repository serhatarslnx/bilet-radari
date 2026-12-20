"""Geçici tanı: Transitous sorgu biçimleri + FlixBus şehir araması."""
import json
import requests

H = {"User-Agent": "bilet-radari (kisisel, github.com/serhatarslnx/bilet-radari)"}
B = "https://api.transitous.org/api/v1"
def geo(q, **kw):
    r = requests.get(f"{B}/geocode", params={"text": q, **kw}, headers=H, timeout=30)
    return r.json()
try:
    for q in ["Budapest", "Bratislava", "Praha", "Wien"]:
        j = geo(q)
        print(">>> geo", q, [(x.get("name"), x.get("type"), round(x.get("lat",0),3), round(x.get("lon",0),3), x.get("id")[:30], x.get("tz"), x.get("category"), x.get("modes")) for x in j[:5]])
    print(">>> keys", list(geo("Budapest")[0].keys()))
    def plan(a, b, **kw):
        p = {"fromPlace": a, "toPlace": b, "time": "2027-03-07T05:00:00Z", "numItineraries": 8, **kw}
        r = requests.get(f"{B}/plan", params=p, headers=H, timeout=60)
        j = r.json()
        out = []
        for it in j.get("itineraries") or []:
            legs = [l for l in it["legs"] if l.get("mode") != "WALK"]
            out.append((it["startTime"][11:16], it["endTime"][11:16], it.get("transfers"), [(l.get("mode"), l.get("routeShortName"), l["from"].get("name"), l["to"].get("name"), l["from"].get("tz")) for l in legs]))
        return r.status_code, out
    bud = geo("Budapest")[0]; bra = geo("Bratislava")[0]
    c = lambda x: f"{x['lat']},{x['lon']}"
    for label, kw in [("koord", {}), ("koord RAIL", {"transitModes": "RAIL"}), ("koord RAIL maxPreTransitTime", {"transitModes": "RAIL", "maxPreTransitTime": 1800, "maxPostTransitTime": 1800})]:
        s, out = plan(c(bud), c(bra), **kw)
        print(">>> plan", label, s)
        for o in out: print(">>>    ", o)
    s, out = plan("sk-zsr_5500003", c(bra), transitModes="RAIL")
    print(">>> plan zsr-id", s)
    for o in out: print(">>>    ", o)
    s, out = plan(c(bra), c(geo("Praha")[0]), transitModes="RAIL")
    print(">>> plan BRA-PRG", s)
    for o in out[:4]: print(">>>    ", o)
    s = requests.get(f"{B}/plan", params={"fromPlace": c(bud), "toPlace": c(bra), "time": "2027-03-07T05:00:00Z", "transitModes": "RAIL"}, headers=H, timeout=60).json()
    l = [l for l in s["itineraries"][0]["legs"] if l["mode"] != "WALK"][0]
    print(">>> legkeys", list(l.keys())); print(">>> fromkeys", list(l["from"].keys()))
except Exception as e:  # noqa: BLE001
    import traceback; print(">>> HATA", type(e).__name__, e, traceback.format_exc()[-400:])
try:
    for q in ["Budapest", "Bratislava"]:
        r = requests.get("https://global.api.flixbus.com/search/autocomplete/cities", params={"q": q, "lang": "en", "flixbus_cities_only": "false"}, headers=H, timeout=30)
        print(">>> flix", q, r.status_code, [(x.get("name"), x.get("country"), x.get("id")) for x in r.json()[:3]])
except Exception as e:  # noqa: BLE001
    print(">>> FLIX HATA", e)
