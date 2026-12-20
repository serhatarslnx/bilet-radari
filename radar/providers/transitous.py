"""Transitous – Avrupa geneli ücretsiz ve açık tren tarifesi (fiyat içermez).

Fiyatı alınamayan tren bacaklarında o günün direkt tren seferlerini göstermek için
kullanılır. api.transitous.org topluluk tarafından işletilen bir MOTIS sunucusudur;
nazik kullanım için her şehir çifti bir çalışmada bir kez sorgulanır.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .base import Budget, ProviderError
from .regiojet import norm

BASE = "https://api.transitous.org/api/v1"
HEADERS = {"User-Agent": "bilet-radari (kisisel kullanim, github.com/serhatarslnx/bilet-radari)"}
RAIL_MODES = {"HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL", "REGIONAL_RAIL", "REGIONAL_FAST_RAIL", "RAIL"}


def train_name(raw: str) -> str:
    """Farklı veri kaynaklarındaki adları birleştirir: "railjet 174" / "rj 174" → "RJ 174"."""
    n = " ".join((raw or "Tren").split())
    n = re.sub(r"(?i)^railjet\s*xpress\b", "RJX", n)
    n = re.sub(r"(?i)^railjet\b", "RJ", n)
    m = re.match(r"^([A-Za-z]{1,4})(\s*\d.*)$", n)
    return (m.group(1).upper() + " " + m.group(2).strip()) if m else n


class TransitousSchedule:
    def __init__(self, budget: Budget | None = None):
        self.budget = budget or Budget(30, (0.5, 1.0))
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._stations: dict[str, list[dict]] = {}
        self._cache: dict[tuple[str, str], list[dict]] = {}

    def _get(self, path: str, params: dict):
        self.budget.take()
        last: Exception | None = None
        for _ in range(2):
            try:
                r = self.session.get(f"{BASE}/{path}", params=params, timeout=45)
                r.raise_for_status()
                return r.json()
            except (requests.Timeout, requests.ConnectionError) as e:
                last = e
            except Exception as e:  # noqa: BLE001
                raise ProviderError(f"Transitous sorgusu başarısız: {e}") from e
        raise ProviderError(f"Transitous yanıt vermedi: {last}")

    def stations(self, city: str) -> list[dict]:
        """Şehrin uzun mesafe tren istasyonları (adı şehir adıyla başlayanlar önce)."""
        if city not in self._stations:
            items = self._get("geocode", {"text": city})
            want = norm(city)
            st = [x for x in items if x.get("type") == "STOP"
                  and set(x.get("modes") or []) & {"LONG_DISTANCE", "HIGHSPEED_RAIL"}]
            # adı şehirle başlayan ve hızlı tren duran (ana) istasyonlar önce
            st.sort(key=lambda x: (not norm(x.get("name", "")).startswith(want),
                                   "HIGHSPEED_RAIL" not in (x.get("modes") or [])))
            self._stations[city] = st[:3]
        return self._stations[city]

    def direct_trains(self, a: str, b: str, day: str, limit: int = 8) -> list[dict]:
        """a→b direkt trenler: [{dep, arr, name, from, to, day_offset}] (yerel saat).

        Tarife günden güne pek değişmediği için şehir çifti başına bir kez sorulur;
        sonuç ilk sorulan günün tarifesidir.
        """
        key = (a, b)
        if key in self._cache:
            return self._cache[key]
        self._cache[key] = []  # hata olursa aynı çalışmada tekrar denenmesin
        froms, tos = self.stations(a), self.stations(b)
        found: dict[str, dict] = {}
        t0 = datetime.combine(date.fromisoformat(day), datetime.min.time(), timezone.utc) + timedelta(hours=3)
        calls = 0
        for s in froms:
            for d in tos:
                if calls >= 9 or len(found) >= limit:
                    break
                calls += 1
                data = self._get("plan", {"fromPlace": s["id"], "toPlace": d["id"], "time": t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                          "numItineraries": 10, "transitModes": "RAIL"})
                for it in data.get("itineraries") or []:
                    legs = [lg for lg in it.get("legs") or [] if lg.get("mode") != "WALK"]
                    if len(legs) != 1 or legs[0].get("mode") not in RAIL_MODES:
                        continue
                    lg = legs[0]
                    tz_a = ZoneInfo((lg.get("from") or {}).get("tz") or "Europe/Berlin")
                    tz_b = ZoneInfo((lg.get("to") or {}).get("tz") or "Europe/Berlin")
                    try:
                        dep = datetime.fromisoformat(lg["startTime"].replace("Z", "+00:00")).astimezone(tz_a)
                        arr = datetime.fromisoformat(lg["endTime"].replace("Z", "+00:00")).astimezone(tz_b)
                    except (KeyError, ValueError):
                        continue
                    if dep.date().isoformat() != day:
                        continue
                    name = train_name(lg.get("routeShortName") or lg.get("displayName") or "")
                    k = norm(name).replace(" ", "")
                    if k in found:  # aynı tren farklı veri kaynaklarında tekrar edebiliyor
                        continue
                    found[k] = {"dep": dep.strftime("%H:%M"), "arr": arr.strftime("%H:%M"), "name": name,
                                "from": (lg.get("from") or {}).get("name", ""), "to": (lg.get("to") or {}).get("name", ""),
                                "day_offset": (arr.date() - dep.date()).days}
        out = sorted(found.values(), key=lambda x: x["dep"])[:limit]
        self._cache[key] = out
        return out
