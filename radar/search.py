"""Sorguları uygun sağlayıcılara dağıtır, önbelleğe alır ve hataları toplar."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

from .models import Offer, Trip
from .planner import LegQuery
from .providers.base import FX, Budget, BudgetExceeded, Provider, ProviderError, SearchRequest, log
from .providers.db_rail import DBRailProvider
from .providers.enuygun import EnuygunProvider, log_result
from .providers.flixbus import FlixBusProvider
from .providers.google_flights import GoogleFlightsProvider
from .providers.kiwi import KiwiProvider
from .providers.mock import MockProvider
from .providers.regiojet import RegioJetProvider
from .providers.serpapi import SerpApiProvider
from .providers.tcdd import TCDDProvider
from .providers.transitous import TransitousSchedule


class Searcher:
    def __init__(self, settings: dict, mock: bool = False):
        self.settings = settings
        self.mock = mock
        delay = tuple(settings.get("request_delay_seconds") or (1.5, 3.5))
        self.budget = Budget(int(settings.get("max_requests_per_run", 400)), delay)
        self.serp_budget = Budget(int(settings.get("serpapi_max_per_run", 60)), (0.5, 1.0))
        self.fx = FX(settings["currency"], settings.get("fx_fallback", {}))
        self.fx_eur = FX("EUR", settings.get("fx_fallback", {}))
        self.cache: dict[tuple, list[Offer]] = {}
        self.errors: list[dict] = []
        self.notes: set[str] = set()
        self.provider_counts: dict[str, int] = {}
        self.flight_down = False
        self.bus = None
        self.schedule = None
        self.checker = None
        self.checked: dict[tuple, list[Offer] | None] = {}  # None: soruldu, yanıt alınamadı

        if mock:
            self.flight = MockProvider(settings, self.budget, self.fx, mode="flight")
            self.flight_chain = [self.flight]
            self.serp = None
            self.trains = {"db": MockProvider(settings, self.budget, self.fx, mode="train"),
                           "tcdd": MockProvider(settings, self.budget, self.fx, mode="train")}
            return

        self.serp = SerpApiProvider(settings, self.serp_budget, self.fx)
        # uçuş kaynakları sırası: seçilen kaynak önce, art arda başarısız olursa sıradakine geçilir
        chain: list[Provider] = []
        choice = settings.get("flight_provider") or "kiwi"
        if choice == "serpapi" and self.serp.available()[0]:
            chain.append(self.serp)
        if choice == "google":
            chain.append(GoogleFlightsProvider(settings, self.budget, self.fx))
        chain.append(KiwiProvider(settings, self.budget, self.fx))
        if not any(isinstance(p, GoogleFlightsProvider) for p in chain):
            chain.append(GoogleFlightsProvider(settings, self.budget, self.fx))
        if self.serp not in chain and settings.get("serpapi_fallback", True) and self.serp.available()[0]:
            chain.append(self.serp)
        self.flight_chain = chain
        if settings.get("price_check", True):
            self.checker = EnuygunProvider(settings, Budget(int(settings.get("price_check_per_run", 48)), (2.0, 4.0)), self.fx)
        self.flight: Provider = chain[0]
        self.trains = {}
        wanted = settings.get("train_providers") or []
        if "regiojet" in wanted:
            self.trains["regiojet"] = RegioJetProvider(settings, self.budget, self.fx)
        if "db" in wanted:
            self.trains["db"] = DBRailProvider(settings, self.budget, self.fx)
        if "tcdd" in wanted:
            tcdd = TCDDProvider(settings, self.budget, self.fx)
            ok, why = tcdd.available()
            if ok:
                self.trains["tcdd"] = tcdd
            else:
                self.notes.add(f"TCDD treni atlandı: {why}")
        if settings.get("bus_fallback", True):
            self.bus = FlixBusProvider(settings, self.budget, self.fx)
        if settings.get("rail_schedules", True):
            self.schedule = TransitousSchedule(Budget(40, (0.5, 1.0)))

    # -- yardımcılar -------------------------------------------------------
    def _run(self, provider: Provider, req: SearchRequest) -> list[Offer]:
        key = (provider.name, req.origin_code, req.destination_code, req.date, req.passengers, req.bags,
               req.max_stops, req.currency)
        if key in self.cache:
            return self.cache[key]
        offers = provider.search(req)
        for o in offers:  # tren biletlerinin euro karşılığı
            if o.mode == "train" and o.price > 0 and o.price_eur is None:
                try:
                    o.price_eur = self.fx_eur.convert(o.price, o.currency)
                except ProviderError:
                    pass
        self.cache[key] = offers
        self.provider_counts[provider.name] = self.provider_counts.get(provider.name, 0) + 1
        return offers

    NAMES = {"kiwi": "Kiwi.com", "google": "Google Flights", "serpapi": "SerpApi"}

    def _maybe_fallback(self):
        """Seçili uçuş kaynağı art arda 3 kez başarısız olursa zincirdeki sıradakine geç."""
        cur = self.flight
        if getattr(cur, "consecutive_failures", 0) < 3 or self.mock:
            return
        chain = getattr(self, "flight_chain", [cur])
        i = chain.index(cur) if cur in chain else len(chain)
        if i + 1 < len(chain):
            nxt = chain[i + 1]
            log.warning("%s art arda başarısız oldu; %s kaynağına geçiliyor", cur.name, nxt.name)
            note = f"{self.NAMES.get(cur.name, cur.name)} yanıt vermediği için {self.NAMES.get(nxt.name, nxt.name)} kullanıldı"
            if nxt.name == "serpapi":
                note += " (20 kg bagaj fiyata dahil değil)"
            self.notes.add(note)
            self.flight = nxt

    def _flight(self, trip: Trip, q: LegQuery) -> list[Offer]:
        if not q.from_place.airports or not q.to_place.airports or self.flight_down:
            return []
        offers: list[Offer] = []
        pairs = [(a, b) for a in q.from_place.airports for b in q.to_place.airports if a != b]
        if isinstance(self.flight, (SerpApiProvider, KiwiProvider)):
            pairs = [(",".join(q.from_place.airports), ",".join(q.to_place.airports))]
        for a, b in pairs:
            req = SearchRequest(a, b, q.date.isoformat(), trip.passengers, trip.bags, trip.max_stops,
                                self.settings["currency"])
            try:
                offers += self._run(self.flight, req)
            except ProviderError as e:
                self._error(trip, q, self.flight.name, str(e))
                self._maybe_fallback()
                if getattr(self.flight, "consecutive_failures", 0) >= 8 and self.flight is self.flight_chain[-1]:
                    self.flight_down = True
                    self.notes.add("Uçuş kaynağı art arda 8 kez yanıt vermediği için uçuş taraması bu çalışmada durduruldu")
                    break
        if any(o.provider == "kiwi" for o in offers):
            self.notes.add("Uçuş fiyatları aracı sitelerin (Kiwi.com, Enuygun) fiyatıdır; almadan önce havayolunun "
                           "kendi sitesine de bak")
        return offers

    def check_prices(self, trip: Trip, queries: list[LegQuery], result: dict, offers: dict[tuple, list[Offer]],
                     done: set) -> bool:
        """Öne çıkan seçeneklerin uçuşlarını Enuygun'da canlı sorar ve tekliflere ekler.

        `offers` yerinde güncellenir; `done` bu seyahatte bakılmış sorgulardır. Yeni bir şey sorulduysa True."""
        if self.checker is None or not self.checker.supports(trip):
            return False
        by_leg = {(q.from_place.label, q.to_place.label, q.date.isoformat()): q for q in queries}
        options = [result["headline"]] if result.get("headline") else []
        options += [g["options"][0] for g in result["groups"] if g["options"]]
        changed = False
        for opt in options:
            for leg in opt["legs"]:
                q = by_leg.get((leg["from_label"], leg["to_label"], leg["date"]))
                if leg["mode"] != "flight" or q is None or q.key in done:
                    continue
                if len(done) >= int(self.settings.get("price_check_per_trip", 8)):
                    return changed
                done.add(q.key)
                changed = True
                self._check_leg(trip, q, offers)
        return changed

    def _check_leg(self, trip: Trip, q: LegQuery, offers: dict[tuple, list[Offer]]):
        key = (q.from_place.id, q.to_place.id, q.date.isoformat(), trip.bags, trip.max_stops)
        if key not in self.checked:
            found = None
            if self.checker.consecutive_failures < 2:
                try:
                    found = self.checker.search_leg(q.from_place, q.to_place, q.date, trip.bags, trip.max_stops)
                    self.provider_counts["enuygun"] = self.provider_counts.get("enuygun", 0) + 1
                    log_result(q, found)
                except BudgetExceeded:
                    self.notes.add("Enuygun karşılaştırması için ayrılan sorgu sayısı doldu; kalan uçuşlarda ilk fiyat gösteriliyor")
                except ProviderError as e:
                    self._error(trip, q, "enuygun", str(e))
                    self.notes.add("Bazı uçuşlarda Enuygun ile canlı karşılaştırma yapılamadı")
            self.checked[key] = found
        found = self.checked[key]
        current = offers.get(q.key) or []
        at = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds")
        flights = [o for o in current if o.mode == "flight"]
        prices = {}
        for o in flights + (found or []):
            prices[o.provider] = round(min(o.price, prices.get(o.provider, o.price)), 2)
        check = {"ok": found is not None, "at": at, "prices": prices}
        merged = [Offer(**{**o.__dict__, "check": check}) if o.mode == "flight" else o for o in current]
        offers[q.key] = merged + [Offer(**{**o.__dict__, "check": check}) for o in found or []]

    def _train(self, trip: Trip, q: LegQuery) -> list[Offer]:
        """Tren fiyatını uygun bütün kaynaklardan sorar, hepsinin tekliflerini birleştirir."""
        both_tr = q.from_place.country == "TR" and q.to_place.country == "TR"
        if q.from_place.country == "TR" and not both_tr and not self.mock:
            self.notes.add("Türkiye'den Avrupa'ya tren fiyatı otomatik alınamıyor (yalnızca uçak arandı)")
            return []
        if both_tr:
            names = ["tcdd"]
            if "tcdd" not in self.trains:
                self.notes.add("Yurt içi tren için TCDD_TOKEN tanımlanmalı")
        else:
            names = ["db"] if self.mock else [n for n in ("regiojet", "db") if n in self.trains]
        offers: list[Offer] = []
        for name in names:
            provider = self.trains.get(name)
            if provider is None:
                continue
            a, b = q.from_place.rail, q.to_place.rail
            if name == "regiojet":  # RegioJet şehir adını hem yerel hem Türkçe adla eşleştirmeyi dener
                a, b = f"{a}|{q.from_place.label}", f"{b}|{q.to_place.label}"
            req = SearchRequest(a, b, q.date.isoformat(), trip.passengers, trip.bags, trip.max_stops,
                                self.settings["currency"])
            try:
                offers += self._run(provider, req)
            except ProviderError as e:
                if getattr(provider, "blocked", False):
                    self.notes.add(f"{provider.name.upper()} bu sunucudan gelen istekleri engelliyor; "
                                   "o kaynağın tren fiyatları alınamadı")
                else:
                    self._error(trip, q, provider.name, str(e))
        return offers

    def _error(self, trip: Trip, q: LegQuery, provider: str, msg: str):
        msg = msg.strip().splitlines()[0][:240] if msg.strip() else "bilinmeyen hata"
        log.warning("%s | %s→%s %s | %s", provider, q.from_place.label, q.to_place.label, q.date, msg)
        if len(self.errors) < 200:
            self.errors.append({
                "trip_id": trip.id,
                "provider": provider,
                "route": f"{q.from_place.label} → {q.to_place.label}",
                "date": q.date.isoformat(),
                "error": msg,
            })

    # -- ana giriş ---------------------------------------------------------
    def search_trip(self, trip: Trip, queries: list[LegQuery]) -> tuple[dict[tuple, list[Offer]], bool]:
        """(sorgu anahtarı → teklifler, bütçe doldu mu)"""
        out: dict[tuple, list[Offer]] = {}
        exhausted = False
        for q in queries:
            if exhausted:
                break
            modes = ["flight", "train"] if q.mode == "any" else [q.mode]
            offers: list[Offer] = []
            try:
                for m in modes:
                    offers += self._flight(trip, q) if m == "flight" else self._train(trip, q)
            except BudgetExceeded as e:
                self.notes.add(str(e) + " – bazı tarihler taranamadı")
                exhausted = True
            if not offers and q.mode in ("train", "any") and not exhausted:
                try:
                    offers = self._train_fallback(trip, q)
                except BudgetExceeded as e:
                    self.notes.add(str(e) + " – bazı tarihler taranamadı")
                    exhausted = True
                    offers = [self._unpriced_train(q)]
            out[q.key] = offers
        return out, exhausted

    @staticmethod
    def leg_index(trip: Trip, q: LegQuery) -> int:
        slots = [trip.origins] + [s.places for s in trip.stops]
        return next((i for i, ps in enumerate(slots) if any(p.id == q.from_place.id for p in ps)), 0)

    def _train_fallback(self, trip: Trip, q: LegQuery) -> list[Offer]:
        """Tren fiyatı alınamayan bacak: elle girilen fiyat, yoksa FlixBus, yoksa fiyatsız yer tutucu.
        Hepsine o günün direkt tren saatleri (Transitous) eklenir."""
        sched = self._schedule(q)
        idx = self.leg_index(trip, q)
        manual = trip.manual_prices[idx] if idx < len(trip.manual_prices) else None
        offers: list[Offer] = []
        if manual:
            offers = [self._manual(trip, q, *manual)]
        elif self.bus is not None:
            a, b = q.from_place.rail or q.from_place.label, q.to_place.rail or q.to_place.label
            req = SearchRequest(f"{a}|{q.from_place.label}", f"{b}|{q.to_place.label}", q.date.isoformat(),
                                trip.passengers, trip.bags, trip.max_stops, self.settings["currency"])
            key = ("flixbus", req.origin_code, req.destination_code, req.date, req.passengers)
            if key not in self.cache:
                try:
                    self.cache[key] = self.bus.search(req, (q.from_place.country, q.to_place.country))
                    self.provider_counts["flixbus"] = self.provider_counts.get("flixbus", 0) + 1
                except ProviderError as e:
                    self._error(trip, q, "flixbus", str(e))
                    self.cache[key] = []
            offers = [Offer(**{**o.__dict__}) for o in self.cache[key]]
            if offers:
                self.notes.add("Tren fiyatı alınamayan bacaklarda FlixBus otobüs fiyatı kullanıldı")
        if not offers:
            offers = [self._unpriced_train(q)]
        if sched:
            for o in offers:
                o.schedule = sched
        return offers

    def _schedule(self, q: LegQuery) -> list[dict]:
        if self.schedule is None:
            return []
        a, b = q.from_place.rail or q.from_place.label, q.to_place.rail or q.to_place.label
        try:
            return self.schedule.direct_trains(a, b, q.date.isoformat())
        except (ProviderError, BudgetExceeded) as e:
            log.warning("transitous | %s→%s | %s", a, b, e)
            return []

    def _manual(self, trip: Trip, q: LegQuery, amount: float, currency: str) -> Offer:
        a, b = q.from_place.rail or q.from_place.label, q.to_place.rail or q.to_place.label
        price = self.fx.convert(amount, currency)
        try:
            eur = self.fx_eur.convert(amount, currency)
        except ProviderError:
            eur = None
        return Offer(
            provider="manual", mode="train", origin=a, destination=b, date=q.date.isoformat(), price=price,
            currency=self.fx.target, carrier="Tren", bags_included=True, price_eur=eur,
            link="https://www.google.com/search?q=" + quote_plus(f"{a} {b} train {q.date.isoformat()}"),
            note="Fiyat elle girildi; otomatik tren fiyatı alınamadı.",
        )

    def _unpriced_train(self, q: LegQuery) -> Offer:
        """Tren fiyatı alınamayan bacak için yer tutucu: güzergah planda kalsın ama toplam fiyata eklenmesin."""
        self.notes.add("Bazı tren bacaklarının fiyatı alınamadı; bu bacaklar toplam fiyata dahil değil")
        a, b = q.from_place.rail or q.from_place.label, q.to_place.rail or q.to_place.label
        return Offer(
            provider="none", mode="train", origin=a, destination=b, date=q.date.isoformat(), price=0.0,
            currency=self.fx.target, carrier="Tren", bags_included=None,
            link="https://www.google.com/search?q=" + quote_plus(f"{a} {b} train {q.date.isoformat()}"),
            note="Tren fiyatı otomatik alınamadı; toplam fiyata dahil değil.",
        )


def configured_channels() -> list[str]:
    ch = []
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        ch.append("telegram")
    if os.environ.get("SMTP_HOST") and os.environ.get("MAIL_TO"):
        ch.append("email")
    if os.environ.get("NTFY_TOPIC"):
        ch.append("ntfy")
    return ch
