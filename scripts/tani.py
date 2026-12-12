"""Geçici tanı betiği (2): genel tren kaynakları GitHub sunucusundan çalışıyor mu?"""
import json

import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Accept-Language": "en-GB,en;q=0.9"}


def out(name, r):
    print(f">>> {name}: HTTP {r.status_code} {r.headers.get('content-type', '')}")
    print("    " + r.text[:700].replace("\n", " "))


s = requests.Session()
s.headers.update(UA)

# Trainline: konum + sefer arama
try:
    r = s.get("https://www.thetrainline.com/api/locations-search/v2/search",
              params={"searchTerm": "Bratislava", "locale": "en-GB"}, timeout=30)
    out("trainline konum Bratislava", r)
    a = r.json()["searchLocations"][0]["code"]
    r = s.get("https://www.thetrainline.com/api/locations-search/v2/search",
              params={"searchTerm": "Prague", "locale": "en-GB"}, timeout=30)
    b = r.json()["searchLocations"][0]["code"]
    print("    kodlar", a, b)
    body = {
        "passengers": [{"id": "p1", "dateOfBirth": "1990-01-01", "cardIds": []}],
        "isEurope": True, "cards": [],
        "transitDefinitions": [{"direction": "outward", "origin": a, "destination": b,
                                "journeyDate": {"type": "departAfter", "time": "2027-03-07T00:00:00"}}],
        "type": "single", "maximumJourneys": 5, "includeRealtime": False,
        "transportModes": ["mixed"], "directSearch": False,
        "composition": ["through", "interchangeSplit"],
    }
    r = s.post("https://www.thetrainline.com/api/journey-search/", json=body, timeout=40,
               headers={"Content-Type": "application/json", "x-version": "4.43.30000",
                        "Origin": "https://www.thetrainline.com", "Referer": "https://www.thetrainline.com/"})
    out("trainline sefer arama", r)
except Exception as e:  # noqa: BLE001
    print(">>> trainline HATA", e)

# FlixBus / FlixTrain
try:
    r = s.get("https://global.api.flixbus.com/search/autocomplete/cities",
              params={"q": "Bratislava", "lang": "en", "country": "", "flixbus_cities_only": "false"}, timeout=30)
    out("flixbus şehir", r)
except Exception as e:  # noqa: BLE001
    print(">>> flixbus HATA", e)

# Omio rota sayfası (yer kimliği için)
try:
    r = s.get("https://www.omio.com/trains/bratislava/prague", timeout=30, headers={"Accept": "text/html"})
    print(f">>> omio rota sayfası: HTTP {r.status_code}, 'Just a moment' var mı: {'Just a moment' in r.text}, "
          f"semantic-key var mı: {'goeuro-page-semantic-key' in r.text}")
except Exception as e:  # noqa: BLE001
    print(">>> omio HATA", e)
