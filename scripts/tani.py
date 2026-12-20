"""Geçici tanı: Budapeşte–Bratislava için FlixBus ve RegioJet (tüm araç tipleri) fiyatları."""
import json

import requests

H = {"User-Agent": "bilet-radari (kisisel)"}


def flix_city(q, cc):
    r = requests.get("https://global.api.flixbus.com/search/autocomplete/cities",
                     params={"q": q, "lang": "en", "country": cc, "flixbus_cities_only": "false"}, headers=H, timeout=30)
    return r.json()[0]["id"]


try:
    a, b = flix_city("Budapest", "hu"), flix_city("Bratislava", "sk")
    r = requests.get("https://global.api.flixbus.com/search/service/v4/search",
                     params={"from_city_id": a, "to_city_id": b, "departure_date": "07.03.2027",
                             "products": json.dumps({"adult": 1}), "currency": "EUR", "locale": "en", "search_by": "cities",
                             "include_after_midnight_rides": 1}, headers=H, timeout=30)
    print(f">>> flix search HTTP {r.status_code}")
    d = r.json()
    for uid, t in list((d.get("trips") or [{}])[0].get("results", {}).items())[:8]:
        print(">>>   ", t.get("departure", {}).get("date"), "→", t.get("arrival", {}).get("date"), t.get("status"),
              "fiyat", t.get("price", {}).get("total"), "araç", [x.get("means_of_transport") for x in t.get("legs", [])])
except Exception as e:  # noqa: BLE001
    print(f">>> flix HATA {type(e).__name__} {e}")

B = "https://brn-ybus-pubapi.sa.cz/restapi"
RH = {**H, "X-Lang": "en", "X-Currency": "EUR"}
try:
    locs = requests.get(f"{B}/consts/locations", headers=RH, timeout=30).json()
    ids = {}
    for c in locs:
        for city in c.get("cities", []):
            if city["name"] in ("Budapest", "Bratislava"):
                ids[city["name"]] = city["id"]
    print(">>> rj ids", ids)
    r = requests.get(f"{B}/routes/search/simple", headers=RH, timeout=30, params={
        "tariffs": "REGULAR", "toLocationType": "CITY", "toLocationId": ids["Bratislava"],
        "fromLocationType": "CITY", "fromLocationId": ids["Budapest"], "departureDate": "2027-03-07"})
    for x in (r.json().get("routes") or [])[:10]:
        print(">>>   rj", x.get("departureTime"), x.get("vehicleTypes"), x.get("priceFrom"), "bookable", x.get("bookable"), "free", x.get("freeSeatsCount"))
except Exception as e:  # noqa: BLE001
    print(f">>> rj HATA {type(e).__name__} {e}")
