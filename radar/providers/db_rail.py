"""Deutsche Bahn (int.bahn.de) – Avrupa trenleri için günün en düşük fiyatı ("Tagesbestpreis").

DENEYSEL: Resmi olmayan uç nokta (db-vendo-client projesinin kullandığı web API'si).
DB'nin satmadığı bazı uluslararası güzergahlarda fiyat gelmeyebilir ya da kısmi fiyat
("Teilpreis") dönebilir; bu durumda sonuç not ile işaretlenir.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

import requests

from ..models import Offer
from .base import Provider, ProviderError, SearchRequest

BASE = "https://int.bahn.de/web/api"
HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Accept-Language": "en",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36",
}
PRODUCTS = ["ICE", "EC_IC", "IR", "REGIONAL", "SBAHN", "BUS", "SCHIFF", "UBAHN", "TRAM", "ANRUFPFLICHTIG"]


def _hhmm(ts: str | None) -> str | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "")).strftime("%H:%M")
    except ValueError:
        return None


class DBRailProvider(Provider):
    name = "db"
    mode = "train"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._stations: dict[str, dict | None] = {}
        self.blocked = False

    def _check_block(self, e: Exception):
        resp = getattr(e, "response", None)
        if resp is not None and resp.status_code in (401, 403, 429):
            self.blocked = True

    def station(self, query: str) -> dict | None:
        key = query.strip().lower()
        if self.blocked:
            raise ProviderError("Deutsche Bahn bu sunucudan gelen istekleri engelliyor")
        if key in self._stations:
            return self._stations[key]
        self.budget.take()
        try:
            r = self.session.get(f"{BASE}/reiseloesung/orte",
                                 params={"suchbegriff": query, "typ": "HALTESTELLEN", "limit": 5}, timeout=30)
            r.raise_for_status()
            items = r.json()
        except Exception as e:  # noqa: BLE001
            self._check_block(e)
            raise ProviderError(f"DB istasyon araması başarısız ({query}): {e}") from e
        st = next((i for i in items if i.get("id")), None)
        self._stations[key] = st
        return st

    def search(self, req: SearchRequest) -> list[Offer]:
        a, b = self.station(req.origin_code), self.station(req.destination_code)
        if not a or not b:
            return []
        body = {
            "abfahrtsHalt": a["id"],
            "ankunftsHalt": b["id"],
            "anfrageZeitpunkt": f"{req.date}T00:00:00",
            "ankunftSuche": "ABFAHRT",
            "klasse": "KLASSE_2",
            "produktgattungen": PRODUCTS,
            "reisende": [{
                "typ": "ERWACHSENER",
                "ermaessigungen": [{"art": "KEINE_ERMAESSIGUNG", "klasse": "KLASSENLOS"}],
                "alter": [],
                "anzahl": req.passengers,
            }],
            "schnelleVerbindungen": True,
            "sitzplatzOnly": False,
            "bikeCarriage": False,
            "reservierungsKontingenteVorhanden": False,
            "nurDeutschlandTicketVerbindungen": False,
            "deutschlandTicketVorhanden": False,
        }
        if req.max_stops is not None:
            body["maxUmstiege"] = max(req.max_stops, 0) + 1  # trende aktarma sınırı uçuştan daha esnek tutulur
        self.budget.take()
        try:
            r = self.session.post(f"{BASE}/angebote/tagesbestpreis", json=body, timeout=60)
            r.raise_for_status()
            data = r.json()
        except Exception as e:  # noqa: BLE001
            self._check_block(e)
            raise ProviderError(f"DB fiyat sorgusu başarısız: {e}") from e

        link = ("https://int.bahn.de/en/buchung/fahrplan/suche#sts=true"
                f"&so={quote(a.get('name', ''))}&zo={quote(b.get('name', ''))}"
                f"&soid={quote(a['id'])}&zoid={quote(b['id'])}&hd={req.date}T08:00:00&kl=2")
        offers = []
        intervals = data.get("intervalle") or data.get("tagesbestPreisIntervalle") or []
        for iv in intervals:
            for v in iv.get("verbindungen") or []:
                j = {**v, **(v.get("verbindung") or {})}
                price = (j.get("angebotsPreis") or (j.get("angebote") or {}).get("preise", {}).get("gesamt", {}).get("ab")
                         or j.get("abPreis") or {})
                if not price.get("betrag"):
                    continue
                parts = [p for p in (j.get("verbindungsAbschnitte") or [])
                         if (p.get("verkehrsmittel") or {}).get("typ") not in ("WALK", "FUSSWEG", "TRANSFER")]
                if not parts:
                    continue
                dep, arr = parts[0].get("abfahrtsZeitpunkt"), parts[-1].get("ankunftsZeitpunkt")
                day_offset = 0
                try:
                    day_offset = (datetime.fromisoformat(arr[:10]) - datetime.fromisoformat(dep[:10])).days
                except (TypeError, ValueError):
                    pass
                partial = bool(j.get("hasTeilpreis") or j.get("teilpreis"))
                names = [(p.get("verkehrsmittel") or {}).get("name") or "" for p in parts]
                dur = j.get("verbindungsDauerInSeconds") or j.get("ezVerbindungsDauerInSeconds")
                offers.append(Offer(
                    provider=self.name,
                    mode="train",
                    origin=a.get("name", req.origin_code),
                    destination=b.get("name", req.destination_code),
                    date=req.date,
                    price=self.fx.convert(price["betrag"], price.get("waehrung", "EUR")),
                    currency=self.fx.target,
                    carrier="DB · " + ", ".join(dict.fromkeys(n for n in names if n)),
                    depart=_hhmm(dep),
                    arrive=_hhmm(arr),
                    arrive_day_offset=day_offset,
                    stops=int(j.get("umstiegsAnzahl", len(parts) - 1)),
                    duration_min=int(dur) // 60 if dur else None,
                    bags_included=True,
                    price_eur=float(price["betrag"]) if price.get("waehrung", "EUR") == "EUR" else None,
                    link=link,
                    note="kısmi fiyat: güzergahın bir bölümü DB dışında satılıyor" if partial else None,
                ))
        return offers
