"""Scrappa (Google Flights verisi) – öne çıkan uçuşlar için yalnızca bilgi amaçlı fiyat.

Google'ın bu fiyatına valiz ücreti dahil olmayabilir (ör. AJet'te valiz bilgisi boş geliyor), bu
yüzden toplam fiyata, sıralamaya ve bildirimlere KATILMAZ; bacağa `ref` olarak eklenir.

Ücretsiz plan ayda 500 kredi, arama başına 1 kredi. Kullanım data/scrappa.json içinde sayılır:
her uçuş günde bir kez sorulur, günlük ve aylık üst sınır aşılmaz.
Anahtar SCRAPPA_KEY gizli değerinden okunur; hiçbir dosyaya ya da kayda yazılmaz.
"""
from __future__ import annotations

import os
import re
from datetime import datetime

import requests

from .providers.base import log

URL = "https://scrappa.co/api/flights/one-way"
DAILY, MONTHLY, REFRESH_H, KEEP_H = 14, 440, 20, 48


def flight_ids(text: str | None) -> tuple[str, ...]:
    """"VF3013 / VF109, aktarma: SAW" → ("VF3013", "VF109")"""
    head = (text or "").split(",")[0]
    return tuple(re.sub(r"\s", "", x) for x in head.split("/") if x.strip())


def fetch(key: str, origin: str, dest: str, day: str, max_stops: int | None, currency: str) -> list[dict]:
    params = {"origin": origin, "destination": dest, "departure_date": day, "currency": currency,
              "gl": "tr", "hl": "en", "sort_by": "cheapest"}
    if max_stops in (0, 1, 2):
        params["max_stops"] = ("nonstop", "one_or_fewer", "two_or_fewer")[max_stops]
    r = requests.get(URL, params=params, timeout=90, headers={"x-api-key": key, "Accept": "application/json"})
    r.raise_for_status()
    out = []
    for f in r.json().get("flights") or []:
        if f.get("price") and (f.get("currency") or currency) == currency:
            out.append({"price": f["price"], "carrier": f.get("airline_name") or "",
                        "ids": [f"{s.get('airline', '')}{s.get('flight_number', '')}" for s in f.get("legs") or []]})
    return out


def _age_h(entry: dict | None, now: datetime) -> float:
    try:
        return (now - datetime.fromisoformat(entry["at"])).total_seconds() / 3600
    except (TypeError, KeyError, ValueError):
        return 1e9


def stage(trips: list, out_trips: list[dict], store: dict, settings: dict, now: datetime, notes: set,
          key: str | None = None) -> int:
    """En iyi seçeneklerin uçuşlarını sorar ve bacaklara `ref` ekler. Dönen değer: harcanan sorgu."""
    key = (key if key is not None else os.environ.get("SCRAPPA_KEY", "")).strip()
    month, day = now.strftime("%Y-%m"), now.date().isoformat()
    if store.get("month") != month:
        store.update(month=month, used=0)
    if store.get("day") != day:
        store.update(day=day, used_today=0)
    fares = store.setdefault("fares", {})
    by_id = {t.id: t for t in trips}
    currency = settings["currency"]

    def leg_key(leg, trip):
        return f"{leg['origin']}|{leg['destination']}|{leg['date']}|{trip.max_stops}|{currency}"

    def usable(t):
        trip = by_id.get(t["id"])
        return trip if trip and trip.active and trip.passengers == 1 else None

    spent = 0
    stopped = not key or not settings.get("google_reference", True)
    for t in out_trips:
        trip = usable(t)
        for leg in ((t.get("headline") or {}).get("legs") or []) if trip else []:
            k = leg_key(leg, trip)
            if stopped or leg["mode"] != "flight" or _age_h(fares.get(k), now) < REFRESH_H:
                continue
            if store["used"] >= MONTHLY or store["used_today"] >= DAILY:
                stopped = True
                continue
            store["used"] += 1
            store["used_today"] += 1
            spent += 1
            try:
                flights = fetch(key, leg["origin"], leg["destination"], leg["date"], trip.max_stops, currency)
                fares[k] = {"at": now.isoformat(timespec="seconds"), "flights": flights[:20]}
            except Exception as e:  # noqa: BLE001 – bilgi amaçlı; taramayı etkilemesin
                code = getattr(getattr(e, "response", None), "status_code", None)
                log.warning("scrappa %s: %s", k, f"HTTP {code}" if code else type(e).__name__)
                notes.add("Google Flights bilgi fiyatı alınamadı" + (f" (Scrappa HTTP {code})" if code else ""))
                stopped = stopped or code in (401, 402, 403, 429)

    for k in [k for k, v in fares.items() if _age_h(v, now) > KEEP_H]:
        del fares[k]
    for t in out_trips:
        trip = usable(t)
        options = [t["headline"]] if t.get("headline") else []
        options += [o for g in t.get("groups") or [] for o in g["options"]]
        for leg in (x for o in options for x in o["legs"]):
            leg.pop("ref", None)
            entry = fares.get(leg_key(leg, trip)) if trip and leg["mode"] == "flight" else None
            if not entry or not entry["flights"]:
                continue
            ids = flight_ids(leg.get("note"))
            same = next((f["price"] for f in entry["flights"] if ids and tuple(f["ids"]) == ids), None)
            low = min(entry["flights"], key=lambda f: f["price"])
            leg["ref"] = {"at": entry["at"], "same": same, "low": low["price"], "carrier": low["carrier"]}
    return spent
