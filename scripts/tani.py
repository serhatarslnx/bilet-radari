"""Geçici tanı: terminal seçimi."""
from datetime import datetime, date
from radar.places import PlaceFinder
from radar.itinerary import Router
F, R = PlaceFinder(), Router()
for c, city, tz in [("BUD",(47.4979,19.0402),"Europe/Budapest"),("PRG",(50.087,14.421),"Europe/Prague"),("MXP",(45.4642,9.19),"Europe/Rome"),("BTS",(48.144,17.11),"Europe/Bratislava"),("ESB",(39.92,32.854),"Europe/Istanbul"),("IST",(41.01,28.95),"Europe/Istanbul"),("KIX",(34.694,135.502),"Asia/Tokyo"),("LIS",(38.708,-9.139),"Europe/Lisbon")]:
    try:
        a = F.airport(c); print(">>>", c, [(round(x,4),round(y,4)) for x,y in a])
        for p in a[:1]:
            g = R.go(p, city, datetime(2027,1,14,14,35), tz); print(">>>    gel", g["how"][:260])
            g = R.go(city, p, datetime(2027,1,12,2,30), tz, True); print(">>>    gece", g["how"][:260])
    except Exception as e: print(">>>", c, type(e).__name__, e)
