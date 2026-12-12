"""Geçici tanı betiği: tren kaynaklarına GitHub sunucusundan erişilebiliyor mu?"""
import json

import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Accept-Language": "en"}


def show(name, r):
    body = r.text[:500].replace("\n", " ")
    print(f"### {name}: HTTP {r.status_code} {r.headers.get('content-type', '')}\n    {body}\n")


def tryget(name, url, **kw):
    try:
        r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=30, **kw)
        show(name, r)
        return r
    except Exception as e:  # noqa: BLE001
        print(f"### {name}: HATA {e}\n")


# RegioJet
RJ = "https://brn-ybus-pubapi.sa.cz/restapi"
h = {"X-Lang": "en", "X-Currency": "EUR"}
r = tryget("regiojet locations", f"{RJ}/consts/locations", headers=h)
ids = {}
if r is not None and r.ok:
    try:
        data = r.json()
        for country in data:
            for city in country.get("cities", []):
                if city.get("name") in ("Prague", "Bratislava", "Budapest", "Vienna", "Brno"):
                    ids[city["name"]] = city["id"]
                    print("   city", city["name"], city["id"], "stations:",
                          [(s.get("id"), s.get("name")) for s in city.get("stations", [])][:4])
        print("   örnek şehir kaydı:", json.dumps(data[0]["cities"][0])[:400])
    except Exception as e:  # noqa: BLE001
        print("   json hatası", e)
if "Bratislava" in ids and "Prague" in ids:
    for a, b in (("Budapest", "Bratislava"), ("Bratislava", "Prague")):
        if a not in ids or b not in ids:
            continue
        r = tryget(f"regiojet search {a}->{b}", f"{RJ}/routes/search/simple", headers=h, params={
            "tariffs": "REGULAR", "fromLocationType": "CITY", "fromLocationId": ids[a],
            "toLocationType": "CITY", "toLocationId": ids[b], "departureDate": "2027-03-07"})
        if r is not None and r.ok:
            js = r.json()
            routes = js.get("routes", [])
            print("   rota sayısı", len(routes), "anahtarlar", list(js.keys()))
            for x in routes[:3]:
                print("   ", json.dumps(x)[:600])

# Omio öneri (yer kimliği) uç noktaları
for u in ("https://www.omio.com/suggester-api/v5/position?term=Bratislava&locale=en",
          "https://www.omio.com/GoEuroAPI/rest/api/v5/position?term=Bratislava&locale=en"):
    tryget("omio " + u.split("/")[3], u)

# ÖBB ve Trainline erişim durumu
tryget("oebb init", "https://shop.oebbtickets.at/api/domain/v1/init")
tryget("oebb tickets init", "https://tickets.oebb.at/api/domain/v3/init?userId=anonym-tani-1")
tryget("trainline locations", "https://www.thetrainline.com/api/locations-search/v2/search?searchTerm=Prague&locale=en-GB")
tryget("db orte", "https://int.bahn.de/web/api/reiseloesung/orte?suchbegriff=Budapest&typ=HALTESTELLEN&limit=2")
