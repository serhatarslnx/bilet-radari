"""Geçici tanı: Gemini ile plan."""
import json, logging, os, time
from datetime import datetime
from radar import itinerary as I
class H(logging.Handler):
    def emit(self, r): print(">>> LOG", r.getMessage()[:400].replace(os.environ.get("GEMINI_KEY") or "\0", "***"))
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.INFO)
print(">>> anahtar var", bool(os.environ.get("GEMINI_KEY")))
for k, req in json.load(open("config/plans.json"))["plans"].items():
    t = time.time(); p = I.make(req, datetime.now())
    for s in p["stays"]:
        print(">>> ##", k, s["label"], "ai", s.get("ai"), round(time.time() - t), "sn", s.get("error"), s.get("notes"))
        for d in s["days"]:
            print(">>>", d["date"], d.get("theme"), "|", "; ".join(f"{i['a']} {i['name']}" for i in d["items"] if i["kind"] != "move"))
