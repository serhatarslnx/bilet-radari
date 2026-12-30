"""Geçici tanı: bilet bağlantıları."""
import json, time
from radar.places import PlaceFinder
from radar import tickets
s = json.load(open("data/plans.json")); t = time.time(); tickets.stage(s, PlaceFinder(), 600); print(">>> sn", round(time.time() - t))
for p in s["plans"].values():
    for y in p["stays"]:
        for d in y["days"]:
            for i in d["items"]:
                if tickets.paid(i): print(">>>", i["name"], "|", i.get("url"), "|", i.get("site"), "|", i.get("ticket"))
