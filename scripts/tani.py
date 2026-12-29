"""Geçici tanı: havalimanı hatları."""
import json, time
from radar.airport_lines import Lines
out = {}
for c, n in [("BUD",["Budapeşte","Budapest"]),("PRG",["Prag","Praha"]),("BGY",["Milano"]),("MXP",["Milano"]),("BTS",["Bratislava"]),("LIS",["Lizbon","Lisboa"]),("IST",["İstanbul","Istanbul"]),("KIX",["Osaka"])]:
    t = time.time()
    try:
        r = Lines().build(c, n); out[c] = r
        print(">>> ##", c, r["source"], f"{time.time()-t:.0f}s", len(json.dumps(r)))
        for l in r["lines"]: print(">>>   ", l["m"], l["ref"], l["c"], "dk", l["min"], "her", l["every"], "→", l["to"], len(l["stops"]), "çizgi", len(l["g"]), len(l.get("gs", [])), "| sonra", l.get("then") and (l["then"]["m"], l["then"]["ref"], l["then"]["at"], l["then"]["min"], len(l["then"]["stops"])))
    except Exception as e: print(">>> ##", c, type(e).__name__, str(e)[:200])
