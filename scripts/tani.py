"""Geçici tanı: Transitous (MOTIS) Budapeşte–Bratislava tren saatleri."""
import requests

H = {"User-Agent": "bilet-radari (kisisel, github.com/serhatarslnx/bilet-radari)"}
B = "https://api.transitous.org/api/v1"
try:
    pts = {}
    for q in ["Budapest-Keleti", "Bratislava hlavná stanica"]:
        r = requests.get(f"{B}/geocode", params={"text": q}, headers=H, timeout=30)
        j = r.json()
        print(f">>> geocode {q}: HTTP {r.status_code} {[ (x.get('name'), x.get('id'), x.get('type')) for x in j[:2]]}")
        pts[q] = j[0]["id"]
    r = requests.get(f"{B}/plan", params={"fromPlace": pts["Budapest-Keleti"], "toPlace": pts["Bratislava hlavná stanica"],
                                         "time": "2027-03-07T06:00:00+01:00", "numItineraries": 6}, headers=H, timeout=60)
    print(f">>> plan HTTP {r.status_code}")
    for it in (r.json().get("itineraries") or [])[:6]:
        legs = [l for l in it["legs"] if l.get("mode") != "WALK"]
        print(">>>   ", it["startTime"], "→", it["endTime"], "aktarma", it.get("transfers"),
              [(l.get("mode"), l.get("routeShortName"), l.get("agencyName"), (l.get("fare") or l.get("fareTransfers"))) for l in legs])
    print(">>> anahtarlar", list(r.json().keys())[:12])
except Exception as e:  # noqa: BLE001
    print(f">>> HATA {type(e).__name__} {e}")
