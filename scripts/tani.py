"""Geçici tanı: Budapeşte–Bratislava treni için kaynaklar."""
import asyncio
import json

import requests

from radar.providers.kiwi import _call

H = {"User-Agent": "bilet-radari (kisisel)"}

# 1) Kiwi.com: tren/otobüs dönüyor mu?
for a, b in [("BUD", "BTS"), ("Budapest", "Bratislava")]:
    try:
        d = asyncio.run(_call({"flyFrom": a, "flyTo": b, "departureDate": "07/03/2027", "currency": "EUR"}))
        its = d.get("itineraries") or []
        print(f">>> kiwi {a}-{b}: {len(its)} sonuç", [(i["price"], [s.get("carrierName") for s in i["outbound"]["segments"]]) for i in its[:4]])
    except Exception as e:  # noqa: BLE001
        print(f">>> kiwi {a}-{b}: HATA {e}")

# 2) db.transport.rest (topluluk API'si, DB verisi)
B = "https://v6.db.transport.rest"
try:
    ids = {}
    for q in ["Budapest-Keleti", "Bratislava hl.st.", "Wien Hbf"]:
        r = requests.get(f"{B}/locations", params={"query": q, "results": 1}, headers=H, timeout=30)
        print(f">>> dbrest locations {q}: HTTP {r.status_code}", r.text[:150])
        ids[q] = r.json()[0]["id"]
    r = requests.get(f"{B}/journeys", params={"from": ids["Budapest-Keleti"], "to": ids["Bratislava hl.st."],
                                              "departure": "2027-03-07T06:00+01:00", "results": 6, "tickets": "true"},
                     headers=H, timeout=60)
    print(f">>> dbrest journeys: HTTP {r.status_code}")
    for j in (r.json().get("journeys") or [])[:6]:
        legs = j["legs"]
        print(">>>   ", legs[0].get("departure"), "→", legs[-1].get("arrival"), [l.get("line", {}).get("name") for l in legs],
              "fiyat", j.get("price"), "bilet", len(j.get("tickets") or []))
except Exception as e:  # noqa: BLE001
    print(f">>> dbrest HATA {type(e).__name__} {e}")

# 3) FlixBus (otobüs yedeği)
try:
    r = requests.get("https://global.api.flixbus.com/search/autocomplete/cities",
                     params={"q": "Bratislava", "lang": "en", "country": "sk", "flixbus_cities_only": "false"}, headers=H, timeout=30)
    print(f">>> flix autocomplete HTTP {r.status_code}", r.text[:200])
except Exception as e:  # noqa: BLE001
    print(f">>> flix HATA {e}")
