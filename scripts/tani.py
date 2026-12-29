"""Geçici tanı: Gemini ile plan."""
import json, logging, os, time
from datetime import datetime
from radar import itinerary as I
K = os.environ.get("GEMINI_KEY", "").strip()
def P(*a): print(">>>", " ".join(map(str, a)).replace(K or "\0", "***"), flush=True)
class H(logging.Handler):
    def emit(self, r): P("LOG", r.getMessage()[:400])
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.INFO)
P("anahtar var", bool(K), "boşluk var", any(c.isspace() for c in K))
g = I.Gemini(K)
try: P("modeller", g.models())
except Exception as e: P("model listesi", type(e).__name__, getattr(getattr(e, "response", None), "status_code", ""))
req = json.load(open("config/plans.json"))["plans"]["prag-8l3q"]
t = time.time(); p = I.make(req, datetime.now(), ai=g)
for s in p["stays"]:
    P("##", s["label"], "ai", s.get("ai"), g.used, round(time.time() - t), "sn", s.get("error"), s.get("notes"))
    for d in s["days"]:
        P(d["date"], d.get("theme"), "|", "; ".join(f"{i['a']} {i['name']}" for i in d["items"] if i["kind"] != "move"))
