"""TCDD Taşımacılık (YHT ve ana hat trenleri, yurt içi).

DENEYSEL ve iki kısıtı var:
1. TCDD API'si bir yetki anahtarı (JWT) ister. ebilet.tcddtasimacilik.gov.tr'de bir sefer
   arayıp tarayıcı geliştirici araçlarından "train-availability" isteğinin Authorization
   başlığını kopyalayın ve TCDD_TOKEN gizli değişkenine yapıştırın. Anahtar zamanla
   geçersiz olur; o zaman yenilemek gerekir.
2. TCDD siteleri yurt dışı IP'leri zaman zaman engelliyor. GitHub sunucuları ABD'de olduğu
   için sorgu başarısız olursa taramayı kendi bilgisayarınızda çalıştırabilirsiniz.
"""
from __future__ import annotations

import json
import os
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest

URL = "https://web-api-prod-ytp.tcddtasimacilik.gov.tr/tms/train/train-availability?environment=dev&userId=1"
TR_TZ = timezone(timedelta(hours=3))

# Birden çok istasyonu olan şehirler için tercih sırası (ilk sonuç veren kullanılır)
PREFERRED = {
    "ankara": ["ANKARA GAR"],
    "istanbul": ["İSTANBUL(PENDİK)", "İSTANBUL(SÖĞÜTLÜÇEŞME)", "İSTANBUL(HALKALI)"],
    "izmir": ["İZMİR (BASMANE)"],
    "eskisehir": ["ESKİŞEHİR"],
    "konya": ["KONYA"],
    "sivas": ["SİVAS"],
    "bilecik": ["BİLECİK YHT", "BİLECİK"],
    "polatli": ["POLATLI YHT", "POLATLI"],
    "izmit": ["İZMİT YHT"],
    "kocaeli": ["İZMİT YHT"],
    "adana": ["ADANA"],
    "kayseri": ["KAYSERİ"],
}


def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).strip()


def _when(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, TR_TZ)
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return dt.astimezone(TR_TZ) if dt.tzinfo else dt
    except ValueError:
        return None


class TCDDProvider(Provider):
    name = "tcdd"
    mode = "train"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        data = json.loads((Path(__file__).resolve().parent.parent / "data" / "tcdd_stations.json").read_text("utf-8"))
        self.stations = data["stations"]
        self.by_name = {s["name"]: s for s in self.stations}

    def available(self):
        if not os.environ.get("TCDD_TOKEN"):
            return False, "TCDD_TOKEN tanımlı değil"
        return True, ""

    def resolve(self, query: str) -> list[dict]:
        key = norm(query)
        if key in PREFERRED:
            return [self.by_name[n] for n in PREFERRED[key] if n in self.by_name]
        exact = [s for s in self.stations if norm(s["name"]) == key]
        if exact:
            return exact[:1]
        return [s for s in self.stations if norm(s["name"]).startswith(key)][:1]

    def _post(self, a: dict, b: dict, day: str, n: int) -> dict:
        prev = date.fromisoformat(day) - timedelta(days=1)
        body = {
            "searchRoutes": [{
                "departureStationId": a["id"],
                "departureStationName": a["name"],
                "arrivalStationId": b["id"],
                "arrivalStationName": b["name"],
                "departureDate": prev.strftime("%d-%m-%Y") + " 21:00:00",
            }],
            "passengerTypeCounts": [{"id": 0, "count": n}],
            "searchReservation": False,
            "searchType": "DOMESTIC",
            "blTrainTypes": ["TURISTIK_TREN"],
        }
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "tr",
            "Authorization": os.environ["TCDD_TOKEN"].strip(),
            "Content-Type": "application/json",
            "Origin": "https://ebilet.tcddtasimacilik.gov.tr",
            "unit-id": "3895",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36",
        }
        self.budget.take()
        try:
            r = requests.post(URL, json=body, headers=headers, timeout=45)
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"TCDD'ye bağlanılamadı (yurt dışı IP engeli olabilir): {e}") from e
        if r.status_code in (401, 403):
            raise ProviderError("TCDD yetki anahtarı (TCDD_TOKEN) geçersiz ya da süresi dolmuş")
        if not r.ok:
            raise ProviderError(f"TCDD hatası: HTTP {r.status_code}")
        return r.json()

    def search(self, req: SearchRequest) -> list[Offer]:
        froms, tos = self.resolve(req.origin_code), self.resolve(req.destination_code)
        if not froms or not tos:
            return []
        for a in froms:
            for b in tos:
                data = self._post(a, b, req.date, req.passengers)
                offers = self._parse(data, a, b, req)
                if offers:
                    return offers
        return []

    def _parse(self, data: dict, a: dict, b: dict, req: SearchRequest) -> list[Offer]:
        offers = []
        for leg in data.get("trainLegs") or []:
            for av in leg.get("trainAvailabilities") or []:
                trains = av.get("trains") or []
                if not trains or av.get("minPrice") in (None, 0):
                    continue
                seats = sum(c.get("availabilityCount") or 0
                            for t in trains for c in (t.get("cabinClassAvailabilities") or []))
                if seats <= 0:
                    continue
                segs = [s for t in trains for s in (t.get("trainSegments") or [])]
                dep = _when(segs[0].get("departureTime")) if segs else None
                arr = _when(segs[-1].get("arrivalTime")) if segs else None
                offers.append(Offer(
                    provider=self.name,
                    mode="train",
                    origin=a["name"],
                    destination=b["name"],
                    date=req.date,
                    price=self.fx.convert(float(av["minPrice"]) * req.passengers, "TRY"),
                    currency=self.fx.target,
                    carrier="TCDD · " + ", ".join(dict.fromkeys(t.get("commercialName") or "" for t in trains)),
                    depart=dep.strftime("%H:%M") if dep else None,
                    arrive=arr.strftime("%H:%M") if arr else None,
                    arrive_day_offset=(arr.date() - dep.date()).days if dep and arr else 0,
                    stops=max(0, len(trains) - 1),
                    duration_min=int((arr - dep).total_seconds() // 60) if dep and arr else None,
                    bags_included=True,
                    link="https://ebilet.tcddtasimacilik.gov.tr/",
                    note=f"{seats} boş koltuk",
                ))
        return offers
