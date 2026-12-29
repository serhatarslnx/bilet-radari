"""Veri modelleri: seyahat tanımı, yer, teklif."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date

MODES = ("flight", "train", "any")  # teklifler ayrıca "bus" olabilir (tren yerine otobüs)
FREQUENCIES = ("daily", "hourly")
BAGS = ("none", "cabin", "checked", "both")  # both = kabin + 20 kg bagaj


@dataclass(frozen=True)
class Place:
    """Bir şehir/havalimanı grubu. Uçuş için `airports`, tren için `rail` kullanılır."""

    id: str
    label: str
    country: str = ""
    airports: tuple[str, ...] = ()
    rail: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Place":
        airports = tuple(a.strip().upper() for a in d.get("airports", []) if a.strip())
        pid = d.get("id") or (airports[0] if airports else d.get("label", "?"))
        return cls(
            id=str(pid),
            label=d.get("label") or pid,
            country=d.get("country", ""),
            airports=airports,
            rail=d.get("rail") or d.get("label") or "",
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["airports"] = list(self.airports)
        return d


@dataclass
class Stop:
    places: list[Place]
    stay_days: int  # varış ve ayrılış günleri dahil


@dataclass
class Trip:
    id: str
    name: str
    active: bool
    window_start: date
    window_end: date
    window_mode: str  # "range" | "month"
    flex_days: int
    origins: list[Place]
    stops: list[Stop]
    destinations: list[Place]
    modes: list[str]  # her bacak için: flight | train | any
    stay_variation: int
    bags: str
    passengers: int
    max_stops: int | None
    target_price: float | None
    frequency: str = "daily"  # daily: günde bir, hourly: saatte bir
    hotels: bool = True  # duraklar için otel önerisi aransın mı
    travel: bool = True  # uçuş/tren aransın mı; kapalıysa tarihler sabittir (pencere başı + konaklama)
    itinerary: bool = True  # gezi planı bölümü açık mı
    manual_prices: list = field(default_factory=list)  # bacak başına (tutar, para birimi) ya da None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def leg_count(self) -> int:
        return len(self.stops) + 1

    @property
    def base_total_days(self) -> int:
        return total_days([s.stay_days for s in self.stops])

    def fingerprint(self) -> str:
        """Tanım değişince geçmiş karşılaştırması sıfırlansın diye özet."""
        relevant = {k: v for k, v in self.raw.items() if k not in ("name", "active", "target_price", "notes", "frequency", "hotels", "itinerary")}
        return hashlib.sha1(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def total_days(stays: list[int]) -> int:
    """Her durakta varış ve ayrılış günü dahil sayıldığı için ardışık duraklar bir günü paylaşır."""
    return sum(stays) - (len(stays) - 1)


@dataclass
class Offer:
    provider: str
    mode: str  # flight | train
    origin: str
    destination: str
    date: str  # YYYY-MM-DD
    price: float  # tüm yolcular için toplam, ayarlardaki para biriminde
    currency: str
    carrier: str = ""
    depart: str | None = None  # "07:10"
    arrive: str | None = None
    arrive_day_offset: int = 0
    stops: int = 0
    duration_min: int | None = None
    bags_included: bool | None = None  # istenen valiz fiyata dahil mi
    link: str | None = None
    note: str | None = None
    price_eur: float | None = None  # tren biletlerinde euro karşılığı
    schedule: list[dict] | None = None  # fiyatsız tren bacağı için o günün direkt tren saatleri
    alt_links: list[dict] | None = None  # aracı fiyatlarında havayolunun kendi fiyatına bakma bağlantıları
    check: dict | None = None  # ikinci kaynakla canlı karşılaştırma: {ok, at, prices: {kaynak: en düşük}}

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("schedule", "alt_links", "check"):
            if d.get(k) is None:
                d.pop(k)
        d["price"] = round(self.price, 2)
        if self.price_eur is not None:
            d["price_eur"] = round(self.price_eur, 2)
        return d


class TripError(ValueError):
    pass
