"""Google Flights (fast-flights kütüphanesi ile, anahtar gerektirmez).

Valiz: Google Flights'ın "Bags" filtresi kullanılır; fiyatlar havayollarının bildirdiği
tahmini valiz ücretini içerir. Bu resmi olmayan bir yöntemdir; Google sayfa yapısını
değiştirirse bozulabilir. O durumda `pip install -U fast-flights` genelde yeter.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlparse

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest, log


URL = "https://www.google.com/travel/flights"


def session_fetcher():
    """Çerezleri koruyan tek bir oturumla Google Flights sayfasını getiren entegrasyon.

    fast-flights her sorguda yeni bir oturum açıyor; Google bazı yeni oturumları önce bir
    "sgsync" ara sayfasına yönlendiriyor ve o sayfada uçuş verisi olmuyor. Aynı oturumu
    sürdürmek ve ara sayfaya düşünce asıl adresi yeniden istemek bu sorunu gideriyor.
    """
    from fast_flights.integrations.base import FetchIntegration

    class SessionFetch(FetchIntegration):
        def __init__(self):
            self._client = None

        def client(self):
            if self._client is None:
                from primp import Client
                self._client = Client(impersonate="chrome_145", impersonate_os="macos", referer=True,
                                      cookie_store=True, timeout=60)
            return self._client

        def fetch_html(self, q, /) -> str:
            params = q.params() if hasattr(q, "params") else {"q": q}
            res = self.client().get(URL, params=params)
            final = str(getattr(res, "url", "") or "")
            if "sgsync" in final:
                target = parse_qs(urlparse(final).query).get("url", [None])[0]
                log.debug("google: sgsync ara sayfası, asıl adres yeniden isteniyor")
                res = self.client().get(target) if target else self.client().get(URL, params=params)
            return res.text

    return SessionFetch()


def _fmt_time(t: tuple[int, int]) -> str:
    return f"{t[0]:02d}:{t[1]:02d}"


class GoogleFlightsProvider(Provider):
    name = "google"
    mode = "flight"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.consecutive_failures = 0
        self._fetcher = None

    @property
    def fetcher(self):
        if self._fetcher is None:
            self._fetcher = session_fetcher()
        return self._fetcher

    def _query(self, req: SearchRequest):
        from fast_flights import FlightQuery, Passengers, create_query

        n = req.passengers
        return create_query(
            flights=[FlightQuery(date=req.date, from_airport=req.origin_code, to_airport=req.destination_code,
                                 max_stops=req.max_stops)],
            trip="one-way",
            seat="economy",
            passengers=Passengers(adults=n),
            language=self.settings.get("language") or "en-US",
            currency=req.currency,
            checked_bags=n if req.bags in ("checked", "both") else 0,
            carry_on_bags=n if req.bags in ("cabin", "both") else 0,
        )

    def link(self, req: SearchRequest) -> str:
        q = self._query(req)
        params = q.params()
        params["hl"] = "tr"
        return "https://www.google.com/travel/flights/search?" + urlencode(params)

    def search(self, req: SearchRequest) -> list[Offer]:
        from fast_flights import FlightsNotFound, get_flights

        q = self._query(req)
        result = None
        for attempt in (1, 2):
            self.budget.take()
            try:
                result = get_flights(q, integration=self.fetcher)
                break
            except FlightsNotFound:
                # Google bu yanıtı "hata durumu" ile döndürüyor; yoğun güzergahlarda bile ara sıra
                # oluyor ve kısa bir beklemeden sonra genelde sonuç geliyor.
                if attempt == 1:
                    log.info("google %s→%s %s: sonuç gelmedi, tekrar deneniyor",
                             req.origin_code, req.destination_code, req.date)
                    time.sleep(random.uniform(6, 12))
                    continue
                self.consecutive_failures = 0
                return []
            except Exception as e:  # noqa: BLE001 - kütüphane sayfa değişince çeşitli hatalar atabilir
                # Google bazen araya bir yönlendirme sayfası (sgsync) koyuyor; kısa bir beklemeyle
                # ikinci deneme çoğunlukla düzgün sonuç veriyor.
                if attempt == 1:
                    log.info("google %s→%s %s: ilk deneme okunamadı, tekrar deneniyor",
                             req.origin_code, req.destination_code, req.date)
                    time.sleep(random.uniform(4, 8))
                    continue
                self.consecutive_failures += 1
                raise ProviderError(f"Google Flights yanıtı okunamadı: {type(e).__name__}: {e}") from e
        self.consecutive_failures = 0

        link = self.link(req)
        offers: list[Offer] = []
        for f in result:
            if f.price is None or not f.flights:
                continue
            segs = f.flights
            first, last = segs[0], segs[-1]
            try:
                dep_date = datetime(*first.departure.date)
                arr_date = datetime(*last.arrival.date)
                day_offset = (arr_date - dep_date).days
            except (TypeError, ValueError):
                day_offset = 0
            duration = sum(s.duration or 0 for s in segs)
            for a, b in zip(segs, segs[1:]):
                try:
                    arr = datetime(*a.arrival.date, *a.arrival.time)
                    dep = datetime(*b.departure.date, *b.departure.time)
                    duration += max(0, int((dep - arr) / timedelta(minutes=1)))
                except (TypeError, ValueError):
                    pass
            offers.append(Offer(
                provider=self.name,
                mode="flight",
                origin=first.from_airport.code,
                destination=last.to_airport.code,
                date=req.date,
                price=self.fx.convert(f.price, req.currency),
                currency=self.fx.target,
                carrier=", ".join(dict.fromkeys(f.airlines)),
                depart=_fmt_time(first.departure.time),
                arrive=_fmt_time(last.arrival.time),
                arrive_day_offset=day_offset,
                stops=len(segs) - 1,
                duration_min=duration or None,
                bags_included=True if req.bags != "none" else None,
                link=link,
                note="Google tahmini valiz ücreti dahil" if req.bags != "none" else None,
            ))
        log.debug("google %s→%s %s: %d sonuç", req.origin_code, req.destination_code, req.date, len(offers))
        return offers
