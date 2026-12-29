"""Geçici tanı: havalimanından şehre giden hatlar, iki kaynak."""
import collections, os, time, requests
from radar.places import PlaceFinder, km
H = {"User-Agent": "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"}
print(">>> gemini", bool(os.environ.get("GEMINI_KEY")))
F = PlaceFinder(); T = "https://api.transitous.org/api/v1/"
def get(p, **q):
    time.sleep(.5); r = requests.get(T + p, params=q, headers=H, timeout=60)
    return r.json() if r.ok else print(">>>   HTTP", p, r.status_code, r.text[:150])
for c, city in [("BUD",(47.4979,19.0402)),("PRG",(50.087,14.421)),("MXP",(45.4642,9.19)),("BTS",(48.144,17.11)),("LIS",(38.708,-9.139)),("IST",(41.01,28.95)),("KIX",(34.694,135.502))]:
    try:
        ap = F.airport(c); print(">>> ##", c, ap)
        if not ap: continue
        a = ap[0]
        # 1) Transitous kalkış tablosu
        st = get("map/stops", min=f"{a[0]-.012},{a[1]-.018}", max=f"{a[0]+.012},{a[1]+.018}") or []
        print(">>>  durak", len(st), [(s.get("name"), s.get("stopId")) for s in st[:4]])
        seen = collections.Counter(); trip = {}
        for s in sorted(st, key=lambda s: km(a, (s["lat"], s["lon"])))[:4]:
            j = get("stoptimes", stopId=s["stopId"], time="2027-01-13T09:00:00Z", n=60, radius=300)
            for x in (j or {}).get("stopTimes", []):
                k = (x.get("mode"), x.get("routeShortName"), x.get("headsign")); seen[k] += 1; trip.setdefault(k, x.get("tripId"))
        print(">>>  hatlar", seen.most_common(14))
        for k, t in list(trip.items())[:1]:
            j = get("trip", tripId=t)
            if j: l = j["legs"][0]; print(">>>  trip", k, len(l.get("intermediateStops") or []), len((l.get("legGeometry") or {}).get("points", "")), l.get("routeColor"))
        # 2) OSM güzergah ilişkileri
        s0 = time.time()
        q = (f'[out:json][timeout:80];(node(around:900,{a[0]},{a[1]})[public_transport];node(around:900,{a[0]},{a[1]})[railway~"station|halt|stop"];node(around:900,{a[0]},{a[1]})[highway=bus_stop];)->.s;'
             'rel(bn.s)[type=route][route~"^(train|subway|light_rail|tram|monorail|bus|trolleybus)$"]->.r;'
             f'node(r.r)(around:2500,{city[0]},{city[1]})->.c;rel(bn.c)[type=route]->.d;rel.r.d;out body;')
        try:
            e = F.overpass(q); print(">>>  OSM", len(e), f"{time.time()-s0:.0f}s", sorted({(x["tags"].get("route"), x["tags"].get("ref"), x["tags"].get("colour"), x["tags"].get("interval")) for x in e}, key=str)[:16], [x["tags"].get("name") for x in e[:6]])
        except Exception as x: print(">>>  OSM", x)
    except Exception as x: print(">>>", c, type(x).__name__, str(x)[:200])
