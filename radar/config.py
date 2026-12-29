"""config/trips.json ve config/settings.json dosyalarını okur ve doğrular."""
from __future__ import annotations

import calendar
import json
from datetime import date
from pathlib import Path

from .models import BAGS, FREQUENCIES, MODES, Place, Stop, Trip, TripError

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SETTINGS: dict = {
    "currency": "TRY",
    "language": "en-US",
    "flight_provider": "kiwi",  # kiwi | google | serpapi
    "serpapi_fallback": True,  # Google bozulursa ve SERPAPI_KEY varsa SerpApi'ye geç
    "price_check": True,  # öne çıkan uçuşları Enuygun'da canlı karşılaştır
    "google_reference": True,  # SCRAPPA_KEY varsa Google Flights bilgi fiyatı (toplama katılmaz)
    "price_check_per_trip": 8,  # bir seyahat için en fazla sorgu
    "price_check_per_run": 48,  # bir çalışmada en fazla sorgu
    "train_providers": ["regiojet", "db", "tcdd"],
    "bus_fallback": True,  # tren fiyatı alınamazsa FlixBus otobüs fiyatını kullan
    "rail_schedules": True,  # fiyatsız tren bacağında Transitous'tan direkt tren saatlerini göster
    "max_requests_per_run": 400,
    "request_delay_seconds": [1.5, 3.5],
    "top_n": 5,
    "notify": {
        "on_first_result": True,
        "drop_percent": 5,
        "on_new_low": True,
        "daily_summary": False,
    },
    "fx_fallback": {"EUR": 44.0, "USD": 41.0, "HUF": 0.115, "CZK": 1.75, "PLN": 10.3, "CHF": 47.0, "GBP": 52.0},
    "gemini_model": "",  # boşsa hesapta açık en yeni Flash modeli seçilir
    "app_url": "",
    "daily_hour": 6,  # günlük seyahatlerin taranacağı saat (Türkiye saati)
    "hotels": {
        "enabled": True,
        "count": 20,          # her durak için öneri sayısı
        "min_score": 80,      # 100 üzerinden misafir puanı
        "max_eur": 150,       # gecelik üst sınır (vergiler dahil)
        "max_eur_ext": 200,   # yeterli otel çıkmazsa genişletilen sınır
        "refresh_hours": 24,  # aynı şehir/tarih için yeniden arama aralığı
    },
}


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_settings(root: Path = ROOT) -> dict:
    user = load_json(root / "config" / "settings.json", {})
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(s.get(k), dict):
            s[k].update(v)
        else:
            s[k] = v
    s["currency"] = str(s.get("currency") or "TRY").upper()
    return s


def _parse_date(value: str, what: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as e:
        raise TripError(f"{what} geçersiz tarih: {value!r}") from e


def _places(items, what: str) -> list[Place]:
    if not items:
        raise TripError(f"{what} için en az bir şehir seçilmeli")
    places = [Place.from_dict(p) for p in items]
    for p in places:
        if not p.airports and not p.rail:
            raise TripError(f"{what}: '{p.label}' için havalimanı ya da istasyon yok")
    return places


def parse_trip(d: dict) -> Trip:
    tid = str(d.get("id") or "").strip()
    if not tid:
        raise TripError("seyahatin id alanı boş")
    win = d.get("window") or {}
    mode = win.get("mode", "range")
    if mode == "month":
        try:
            y, m = (int(x) for x in str(win["month"]).split("-")[:2])
        except (KeyError, ValueError) as e:
            raise TripError("ay seçimi YYYY-MM biçiminde olmalı") from e
        start = date(y, m, 1)
        end = date(y, m, calendar.monthrange(y, m)[1])
    else:
        start = _parse_date(win.get("start"), "başlangıç")
        end = _parse_date(win.get("end"), "bitiş")
    if end < start:
        raise TripError("bitiş tarihi başlangıçtan önce olamaz")

    route = d.get("route") or {}
    travel = bool(d.get("travel", True))
    if not (travel or d.get("hotels", True) or d.get("itinerary", True)):
        raise TripError("yolculuk, konaklama ve gezi planından en az biri seçilmeli")
    origins = _places(route.get("origins"), "Kalkış") if travel else []
    destinations = _places(route.get("destinations"), "Dönüş varışı") if travel else []
    stops_raw = route.get("stops") or []
    if not stops_raw:
        raise TripError("en az bir durak (gidilecek şehir) gerekli")
    stops = []
    for i, s in enumerate(stops_raw, 1):
        days = int(s.get("stay_days") or 0)
        if days < 1:
            raise TripError(f"{i}. durak için konaklama en az 1 gün olmalı")
        stops.append(Stop(places=_places(s.get("places"), f"{i}. durak"), stay_days=days))

    modes = list(route.get("modes") or [])
    modes += ["flight"] * (len(stops) + 1 - len(modes))
    modes = modes[: len(stops) + 1]
    for m in modes:
        if m not in MODES:
            raise TripError(f"bilinmeyen ulaşım türü: {m}")

    manual = []
    raw_manual = list(route.get("manual_prices") or [])
    for i in range(len(modes)):
        m = raw_manual[i] if i < len(raw_manual) else None
        try:
            amount = float(m.get("amount")) if isinstance(m, dict) and m.get("amount") not in (None, "") else None
        except (TypeError, ValueError) as e:
            raise TripError(f"{i + 1}. bacak için elle girilen fiyat geçersiz") from e
        if amount is not None and amount > 0 and modes[i] != "flight":
            manual.append((amount, str(m.get("currency") or "EUR").upper()))
        else:
            manual.append(None)

    bags = d.get("bags", "checked")
    if bags not in BAGS:
        raise TripError(f"bilinmeyen valiz seçeneği: {bags}")

    frequency = d.get("frequency") or "daily"
    if frequency not in FREQUENCIES:
        raise TripError(f"bilinmeyen kontrol sıklığı: {frequency}")

    max_stops = d.get("max_stops", 1)
    target = d.get("target_price")
    return Trip(
        id=tid,
        name=d.get("name") or tid,
        active=bool(d.get("active", True)),
        window_start=start,
        window_end=end,
        window_mode=mode,
        flex_days=max(0, min(int(d.get("flex_days", 2)), 7)),
        origins=origins,
        stops=stops,
        destinations=destinations,
        modes=modes,
        stay_variation=max(0, min(int(d.get("stay_variation", 1)), 2)),
        bags=bags,
        passengers=max(1, min(int(d.get("passengers", 1)), 9)),
        max_stops=None if max_stops in (None, "", -1) else int(max_stops),
        target_price=float(target) if target not in (None, "") else None,
        frequency=frequency,
        hotels=bool(d.get("hotels", True)),
        travel=travel,
        itinerary=bool(d.get("itinerary", True)),
        manual_prices=manual,
        raw=d,
    )


def load_trips(root: Path = ROOT) -> tuple[list[Trip], list[dict]]:
    """(geçerli seyahatler, hata listesi) döner; hatalı bir seyahat diğerlerini durdurmaz."""
    data = load_json(root / "config" / "trips.json", {"trips": []})
    trips, errors = [], []
    for d in data.get("trips", []):
        try:
            trips.append(parse_trip(d))
        except (TripError, TypeError, ValueError) as e:
            errors.append({"trip_id": d.get("id"), "name": d.get("name"), "error": str(e)})
    return trips, errors
