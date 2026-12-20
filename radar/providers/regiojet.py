"""RegioJet – Çekya, Slovakya, Macaristan, Avusturya ve çevresinde tren (ve otobüs) fiyatları.

RegioJet'in herkese açık web API'si kullanılır; anahtar gerekmez ve GitHub sunucularından
erişilebilir. Yalnızca RegioJet'in kendi seferlerini kapsar: aynı güzergahta başka bir
şirketin (ör. MÁV, ZSSK, ČD) treni varsa onun fiyatı burada görünmez.
"""
from __future__ import annotations

import time
import unicodedata
from datetime import datetime

import requests

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest

BASE = "https://brn-ybus-pubapi.sa.cz/restapi"
HEADERS = {
    "Accept": "application/json",
    "X-Lang": "en",
    "X-Currency": "EUR",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36",
}


def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).strip()


class RegioJetProvider(Provider):
    name = "regiojet"
    mode = "train"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._cities: dict[str, int] | None = None

    def _get(self, url: str, params: dict | None = None, timeout: int = 40):
        """Zaman aşımı ya da bağlantı hatasında kısa bir beklemeyle bir kez daha dener."""
        for attempt in range(2):
            try:
                r = self.session.get(url, params=params, timeout=timeout)
                r.raise_for_status()
                return r.json()
            except (requests.Timeout, requests.ConnectionError):
                if attempt:
                    raise
                time.sleep(5)

    def cities(self) -> dict[str, int]:
        """Şehir adı ve takma adları → RegioJet şehir kimliği (çalışma başına bir kez indirilir)."""
        if self._cities is None:
            self.budget.take()
            try:
                data = self._get(f"{BASE}/consts/locations", timeout=30)
            except Exception as e:  # noqa: BLE001
                raise ProviderError(f"RegioJet şehir listesi alınamadı: {e}") from e
            out: dict[str, int] = {}
            for country in data:
                for city in country.get("cities", []):
                    for n in [city.get("name", "")] + list(city.get("aliases") or []):
                        if n:
                            out.setdefault(norm(n), city["id"])
            self._cities = out
        return self._cities

    def city_id(self, *names: str) -> int | None:
        table = self.cities()
        for n in names:
            if n and norm(n) in table:
                return table[norm(n)]
        return None

    def search(self, req: SearchRequest) -> list[Offer]:
        a = self.city_id(*req.origin_code.split("|"))
        b = self.city_id(*req.destination_code.split("|"))
        if not a or not b or a == b:
            return []
        self.budget.take()
        try:
            routes = self._get(f"{BASE}/routes/search/simple", params={
                "tariffs": "REGULAR", "fromLocationType": "CITY", "fromLocationId": a,
                "toLocationType": "CITY", "toLocationId": b, "departureDate": req.date}).get("routes") or []
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"RegioJet sorgusu başarısız: {e}") from e

        offers = []
        for x in routes:
            dep_s, arr_s = x.get("departureTime") or "", x.get("arrivalTime") or ""
            if not dep_s.startswith(req.date):  # API sonraki günlerin seferlerini de döndürebiliyor
                continue
            if set(x.get("vehicleTypes") or []) != {"TRAIN"}:  # yalnızca baştan sona tren olanlar
                continue
            if not x.get("bookable", True) or not x.get("freeSeatsCount") or x.get("priceFrom") is None:
                continue
            try:
                dep, arr = datetime.fromisoformat(dep_s), datetime.fromisoformat(arr_s)
            except ValueError:
                continue
            offers.append(Offer(
                provider=self.name,
                mode="train",
                origin=req.origin_code.split("|")[0],
                destination=req.destination_code.split("|")[0],
                date=req.date,
                price=self.fx.convert(float(x["priceFrom"]) * req.passengers, "EUR"),
                currency=self.fx.target,
                carrier="RegioJet",
                depart=dep.strftime("%H:%M"),
                arrive=arr.strftime("%H:%M"),
                arrive_day_offset=(arr.date() - dep.date()).days,
                stops=int(x.get("transfersCount") or 0),
                duration_min=int((arr - dep).total_seconds() // 60),
                bags_included=True,
                link="https://regiojet.com/",
                note=f"{x['freeSeatsCount']} boş koltuk",
                price_eur=float(x["priceFrom"]) * req.passengers,
            ))
        return offers
