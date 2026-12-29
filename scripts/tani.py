"""Geçici tanı: Gemini ile plan."""
import base64, json, logging, os, time, zlib
from datetime import datetime
from radar import itinerary as I
K = os.environ.get("GEMINI_KEY", "").strip()
def P(*a): print(">>>", " ".join(map(str, a)).replace(K or "\0", "***"), flush=True)
class H(logging.Handler):
    def emit(self, r): P("LOG", r.getMessage()[:400])
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.INFO)
g = I.Gemini(K); res = {}
for k, req in json.load(open("config/plans.json"))["plans"].items():
    t = time.time(); r = I.Router(); p = I.make(req, datetime.now(), router=r, ai=g); p["requested_at"] = req["requested_at"]; res[k] = p
    P("##", k, g.used, round(time.time() - t), "sn", "kalan sefer", r.left, [(s.get("error"), s.get("notes")) for s in p["stays"]])
e = base64.b64encode(zlib.compress(json.dumps(res, ensure_ascii=False).encode(), 9)).decode()
for i in range(0, len(e), 3000): print(">>> B64", e[i:i + 3000])
