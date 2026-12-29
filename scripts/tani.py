"""Geçici tanı: gezi planı uçtan uca, çıktı JSON."""
import base64, json, os, time, zlib
from datetime import datetime
from radar import itinerary as I
h = json.load(open("data/hotels.json"))["stays"]
def hotel(p):
    x = next(v for k, v in h.items() if k.startswith(p))["hotels"][0]; return {f: x.get(f) for f in ("name","lat","lng","airport","station")}
R = lambda l,c,a,d,ho: {"label":l,"city":c,"arrive":a,"depart":d,"in_mode":"flight","out_mode":"flight","in_text":"","out_text":"","hotel":ho}
key = os.environ.get("GEMINI_KEY","").strip()
s = time.time()
p = I.make({"stays":[R("Budapeşte","Budapest","2027-03-04T13:35","2027-03-09T05:00",hotel("Budapest|2027-03-04|2027-03-09")), R("Milano","Milano","2027-03-04T12:10","2027-03-09T13:10",hotel("Milano|")), {"label":"Osaka","city":"Osaka","arrive":"2027-04-10T12:00","depart":"2027-04-13T18:00"}]}, datetime.now(), ai=I.Gemini(key) if key else None)
print(">>> süre", round(time.time()-s), "anahtar", bool(key), p["ref_timetable"])
b = base64.b64encode(zlib.compress(json.dumps(p, ensure_ascii=False).encode(), 9)).decode()
for i in range(0, len(b), 3000): print(">>> B64", b[i:i+3000])
