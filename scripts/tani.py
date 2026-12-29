"""Geçici tanı: rastgele şehirlerde yer bilgisi yeterli mi?"""
import time, traceback
from radar.places import PlaceFinder
F = PlaceFinder()
for names in [["Budapeşte","Budapest"],["Prag","Praha"],["Bratislava"],["Milano"],["Tiflis","Tbilisi"],["Lizbon","Lisboa"],["Saraybosna","Sarajevo"],["Osaka"]]:
    s = time.time()
    try:
        g = F.guide(names)
        print(">>> ##", names[0], g["title"], round(g["lat"],3), round(g["lng"],3), f"{time.time()-s:.0f}s", "yer", len(g["sights"]), "saatli", sum(bool(x["hours"]) for x in g["sights"]), g["notes"])
        print(">>>   GÖR", [(x["name"][:28], x["fame"], x["km"], x["hours"][:30]) for x in g["sights"][:16]])
        print(">>>   UZAK", [(x["name"], x["fame"], x["km"]) for x in g["day_trips"][:8]])
        print(">>>   OUTLET", [(x["name"], x.get("shop"), x["km"], x.get("osm_hours")) for x in g["outlets"][:6]])
    except Exception as e: print(">>> HATA", names, type(e).__name__, str(e)[:200], traceback.format_exc()[-300:].replace("\n"," | "))
