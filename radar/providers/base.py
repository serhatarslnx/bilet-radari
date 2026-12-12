"""Sağlayıcı arayüzü ve ortak yardımcılar."""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass

import requests

from ..models import Offer

log = logging.getLogger("radar")


class ProviderError(Exception):
    """Sorgu yapılamadı (engellendi, yetki yok, yanıt bozuk...)."""


class BudgetExceeded(Exception):
    pass


@dataclass
class SearchRequest:
    origin_code: str  # havalimanı kodu ya da istasyon araması
    destination_code: str
    date: str  # YYYY-MM-DD
    passengers: int
    bags: str  # none | cabin | checked
    max_stops: int | None
    currency: str


class Budget:
    def __init__(self, limit: int, delay: tuple[float, float] = (1.5, 3.5)):
        self.limit = limit
        self.used = 0
        self.delay = delay
        self._last = 0.0

    def take(self):
        if self.used >= self.limit:
            raise BudgetExceeded(f"çalışma başına sorgu sınırı ({self.limit}) doldu")
        wait = random.uniform(*self.delay) - (time.monotonic() - self._last)
        if wait > 0 and self.used > 0:
            time.sleep(wait)
        self.used += 1
        self._last = time.monotonic()


class Provider:
    name = "base"
    mode = "flight"

    def __init__(self, settings: dict, budget: Budget, fx: "FX"):
        self.settings = settings
        self.budget = budget
        self.fx = fx

    def available(self) -> tuple[bool, str]:
        return True, ""

    def search(self, req: SearchRequest) -> list[Offer]:
        raise NotImplementedError


class FX:
    """Para birimi çevirici. Kur: frankfurter.dev (ECB), olmazsa ayarlardaki yedek kurlar."""

    def __init__(self, target: str, fallback: dict[str, float]):
        self.target = target.upper()
        self.fallback = {k.upper(): float(v) for k, v in (fallback or {}).items()}
        self.rates: dict[str, float] = {}
        self.source = "yok"

    def _load(self, base: str):
        try:
            r = requests.get(
                "https://api.frankfurter.dev/v1/latest",
                params={"base": base, "symbols": self.target},
                timeout=15,
            )
            r.raise_for_status()
            rate = float(r.json()["rates"][self.target])
            self.rates[base] = rate
            self.source = "ECB (frankfurter.dev)"
        except Exception as e:  # noqa: BLE001
            log.warning("Kur alınamadı (%s→%s): %s; yedek kur kullanılacak", base, self.target, e)
            if self.target == "TRY" and base in self.fallback:
                self.rates[base] = self.fallback[base]
            elif base == "TRY" and self.target in self.fallback:
                self.rates[base] = 1 / self.fallback[self.target]
            elif base in self.fallback and self.target in self.fallback:
                self.rates[base] = self.fallback[base] / self.fallback[self.target]
            else:
                raise ProviderError(f"{base}→{self.target} kuru bulunamadı") from e
            self.source = "ayarlardaki yedek kur"

    def convert(self, amount: float, currency: str) -> float:
        currency = (currency or self.target).upper()
        if currency == self.target:
            return float(amount)
        if currency not in self.rates:
            self._load(currency)
        return float(amount) * self.rates[currency]


def jitter_sleep(a: float, b: float):
    time.sleep(random.uniform(a, b))
