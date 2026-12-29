"""Geçici tanı: şehir içi ulaşım sorguları."""
import time, requests
H = {"User-Agent": "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"}
A, P, Z = "47.48018,19.0682", "47.50694,19.04556", "47.5142,19.0779"
for ver in ("v1", "v5"):
  for lab, a, b, t, ex in [("mart", A, P, "2027-03-04T14:52:00Z", {}), ("mart2", A, Z, "2027-03-05T08:00:00Z", {}), ("ocak", A, P, "2027-01-07T14:52:00Z", {}), ("osaka", "34.694,135.502", "34.6455,135.514", "2027-04-10T05:05:00Z", {}), ("osaka-ocak", "34.694,135.502", "34.6455,135.514", "2027-01-09T05:05:00Z", {}), ("istanbul", "41.0082,28.9784","41.0766,29.0573","2027-01-09T09:05:00Z",{}), ("milano","45.4642,9.19","45.478,9.124","2027-03-05T09:00:00Z",{})]:
    s = time.time()
    try:
        r = requests.get(f"https://api.transitous.org/api/{ver}/plan", params={"fromPlace": a, "toPlace": b, "time": t, "numItineraries": 3, **ex}, headers=H, timeout=60)
        j = r.json() if r.ok else {}
        print(">>>", ver, lab, r.status_code, f"{time.time()-s:.1f}s", "" if r.ok else r.text[:200], "direct", [round(x["duration"]/60) for x in j.get("direct", [])], [(i["startTime"][5:16], i["endTime"][11:16], [(l["mode"], l.get("routeShortName")) for l in i["legs"] if l["mode"] != "WALK"]) for i in j.get("itineraries", [])[:3]])
    except Exception as e: print(">>>", ver, lab, type(e).__name__, f"{time.time()-s:.1f}s")
    time.sleep(1)
