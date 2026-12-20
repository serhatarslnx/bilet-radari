"""Geçici tanı: Transitous istasyon→istasyon direkt trenler."""
import requests

H = {"User-Agent": "bilet-radari (kisisel, github.com/serhatarslnx/bilet-radari)"}
B = "https://api.transitous.org/api/v1"
def geo(q):
    return requests.get(f"{B}/geocode", params={"text": q}, headers=H, timeout=30).json()
def stops(city):
    return [x for x in geo(city) if x.get("type") == "STOP" and set(x.get("modes") or []) & {"LONG_DISTANCE", "HIGHSPEED_RAIL"}]
try:
    S = {c: stops(c) for c in ["Budapest", "Bratislava", "Praha", "Budapest Keleti", "Budapest Nyugati", "Bratislava hlavna stanica", "Praha hlavni nadrazi"]}
    for c, l in S.items():
        print(">>> stops", c, [(x["name"], x["id"]) for x in l[:5]])
    def plan(a, b, t, **kw):
        r = requests.get(f"{B}/plan", params={"fromPlace": a, "toPlace": b, "time": t, "numItineraries": 10, "transitModes": "RAIL", **kw}, headers=H, timeout=60)
        j = r.json(); out = []
        for it in j.get("itineraries") or []:
            legs = [l for l in it["legs"] if l.get("mode") != "WALK"]
            out.append((it["startTime"][5:16], it["endTime"][11:16], len(legs), [(l.get("routeShortName"), l["from"]["name"], l["to"]["name"]) for l in legs]))
        return r.status_code, out
    bra = S["Bratislava hlavna stanica"][0]["id"] if S["Bratislava hlavna stanica"] else S["Bratislava"][0]["id"]
    for src in (S["Budapest Keleti"][:3] + S["Budapest Nyugati"][:2]):
        for t in ["2027-03-07T05:00:00Z", "2027-01-20T05:00:00Z"]:
            s, out = plan(src["id"], bra, t)
            d = [o for o in out if o[2] == 1]
            print(">>> plan", src["name"], src["id"][:25], t[:10], s, "toplam", len(out), "direkt", d[:6])
    prg = S["Praha hlavni nadrazi"][0]["id"] if S["Praha hlavni nadrazi"] else S["Praha"][0]["id"]
    s, out = plan(bra, prg, "2027-03-09T05:00:00Z")
    print(">>> BRA-PRG", s, len(out), [o for o in out if o[2] == 1][:6])
except Exception as e:  # noqa: BLE001
    import traceback; print(">>> HATA", type(e).__name__, e, traceback.format_exc()[-400:])
