"""Geçici tanı: gezi planı uçtan uca."""
import json, os, time
from datetime import datetime
from radar import itinerary as I
h = json.load(open("data/hotels.json"))["stays"]
def hotel(k):
    x = h[k]["hotels"][0]; return {f: x.get(f) for f in ("name","lat","lng","airport","station")}
k = next(k for k in h if k.startswith("Budapest|2027-03-04|2027-03-09"))
reqs = {"stays": [
 {"label":"Budapeşte","city":"Budapest","arrive":"2027-03-04T13:35","depart":"2027-03-09T05:00","in_mode":"flight","out_mode":"flight","in_text":"AJet VF109","out_text":"Wizz W62429","hotel":hotel(k)},
 {"label":"Osaka","city":"Osaka","arrive":"2027-04-10T12:00","depart":"2027-04-12T18:00"}]}
key = os.environ.get("GEMINI_KEY","").strip(); print(">>> gemini anahtarı", "var" if key else "yok")
s = time.time(); p = I.make(reqs, datetime.now(), ai=I.Gemini(key) if key else None); print(">>> süre", round(time.time()-s))
for st in p["stays"]:
    print(">>> ##", st["label"], st.get("ai"), st.get("error"), st.get("notes"), st.get("hotel"))
    for d in st["days"]:
        print(">>> --", d["date"], d["theme"], "|", d["food"])
        for i in d["items"]: print(">>>    ", i["a"], i["b"], i["kind"], i["name"][:45], "|", (i.get("text") or "")[:110], "|", (i.get("hours") or "")[:40], "?" if i.get("unsure") else "")
