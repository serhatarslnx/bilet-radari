"""Geçici tanı: güzergah çizgileri, havalimanı konumu."""
import json, os, requests
H = {"User-Agent": "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"}
print(">>> gemini", bool(os.environ.get("GEMINI_KEY")))
def plan(lab, **p):
    r = requests.get("https://api.transitous.org/api/v1/plan", params={"numItineraries": 2, **p}, headers=H, timeout=60); j = r.json()
    print(">>> ##", lab, r.status_code, str(j)[:200] if not r.ok else "", "its", len(j.get("itineraries", [])), "direct", len(j.get("direct", [])))
    for it in (j.get("itineraries", [])[:1] + j.get("direct", [])[:1]):
        print(">>>  it", it["startTime"], it["endTime"], it["duration"])
        for l in it["legs"]:
            g = l.get("legGeometry") or {}
            print(">>>   ", l["mode"], l.get("routeShortName"), l.get("routeColor"), l["duration"], l["from"]["name"], l["from"]["lat"], l["from"]["lon"], "→", l["to"]["name"], l["startTime"][11:16], {k: v for k, v in g.items() if k != "points"}, (g.get("points") or "")[:40], [k for k in l if k not in ("from","to","intermediateStops","legGeometry","steps")][:30])
A, P, Z = "47.48018,19.0682", "47.50694,19.04556", "47.5142,19.0779"
plan("transit", fromPlace=A, toPlace=P, time="2027-01-14T14:52:00Z")
plan("walk", fromPlace="47.5019,19.0341", toPlace="47.4965,19.0396", time="2027-01-14T14:52:00Z", directModes="WALK", transitModes="")
plan("walk2", fromPlace="47.5019,19.0341", toPlace="47.4965,19.0396", time="2027-01-14T14:52:00Z", directModes="WALK")
plan("gece arriveBy", fromPlace=A, toPlace="47.4369,19.2556", time="2027-01-12T01:30:00Z", arriveBy="true")
plan("milano yuru", fromPlace="45.4642,9.19", toPlace="45.4705,9.1793", time="2027-01-14T14:52:00Z", directModes="WALK")
for c in ("BUD", "MXP", "PRG"):
    r = requests.get("https://www.wikidata.org/w/api.php", params={"action": "query", "list": "search", "srsearch": f"haswbstatement:P238={c}", "format": "json"}, headers=H, timeout=30).json()
    print(">>>", c, [x["title"] for x in r["query"]["search"][:4]])
r = requests.get("https://tile.openstreetmap.org/12/2264/1431.png", headers={**H, "Referer": "https://serhatarslnx.github.io/"}, timeout=30); print(">>> tile", r.status_code, len(r.content))
