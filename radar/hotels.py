"""Otel önerileri: Google Hotels (google.com/travel) sayfalarından, anahtar gerektirmez.

Akış (her şehir + giriş/çıkış tarihi için):
  1. Birkaç farklı aramayla ("hotels in X", "cheap hotels in X", "hotels near X main train station"...)
     aday otel havuzu toplanır. Her liste sayfası ~20 otel getirir; birleşince 60–100 aday olur.
  2. Puanı (100 üzerinden) ve gecelik fiyatı (vergiler dahil, kişi sayısına göre) uymayanlar elenir.
     Önce 150 € sınırı denenir, yeterli otel çıkmazsa 200 €'ya kadar genişletilir.
  3. Kalanlar için otelin kendi sayfası açılır: özel banyo var mı, kahvaltı dahil ve hariç en ucuz
     oda fiyatları, yakındaki metro/tren istasyonları, havalimanından toplu taşıma süresi ve öne
     çıkan misafir yorumları buradan alınır.
  4. İstasyona yakın olanlara öncelik verilerek istenen sayıda otel seçilir, ucuzdan pahalıya sıralanır.

Resmi olmayan bir yöntemdir; Google sayfa yapısını değiştirirse ayrıştırma bozulabilir. Bozulursa
uçuş ve tren taraması etkilenmez, yalnızca otel listesi gelmez ve sonuçlara not düşülür.
"""
from __future__ import annotations

import base64
import html as htmlmod
import json
import random
import re
import time
from datetime import date
from urllib.parse import urlencode

from .providers.base import log

SEARCH_URL = "https://www.google.com/travel/search"
ENTITY_URL = "https://www.google.com/travel/hotels/entity/"

QUERIES = (
    "hotels in {c}",
    "cheap hotels in {c}",
    "hotels near {c} main train station",
    "hotels near metro station in {c}",
    "3 star hotels in {c}",
    "4 star hotels in {c}",
)

ALGO_VERSION = 2  # seçim kuralları değişince kayıtlı listeler yenilensin

DEFAULTS = {
    "enabled": True,
    "count": 20,           # her durak için öneri sayısı
    "min_score": 80,       # 100 üzerinden misafir puanı (Google 5'lik puan × 20)
    "max_eur": 150,        # gecelik üst sınır (vergiler dahil)
    "max_eur_ext": 200,    # yeterli otel çıkmazsa genişletilen sınır
    "refresh_hours": 24,   # aynı şehir/tarih için yeniden arama aralığı
    "max_details": 34,     # şehir başına açılacak en fazla otel sayfası
    "max_searches_per_run": 3,  # bir çalışmada aranacak en fazla şehir/tarih (Google sınırına takılmamak için)
    "pool_target": 60,     # bu kadar aday toplanınca yeni liste aramasına gerek yok
}


class RateLimited(Exception):
    """Google kısa süreliğine istekleri sınırladı (HTTP 429)."""

# Google'ın yorum konusu adları → Türkçe
TOPICS_TR = {
    "Breakfast": "kahvaltı", "Service": "hizmet", "Property": "tesis", "Location": "konum",
    "Restaurant": "restoran", "Sleep": "uyku/sessizlik", "Room": "oda", "Rooms": "odalar",
    "Bathroom": "banyo", "Cleanliness": "temizlik", "Wellness": "wellness", "Spa": "spa",
    "Pool": "havuz", "Bar": "bar", "Fitness": "spor salonu", "Parking": "otopark", "Wi-Fi": "Wi‑Fi",
    "Internet": "internet", "Nature": "doğa", "Atmosphere": "atmosfer", "Family": "aile",
    "Accessibility": "erişilebilirlik", "Kitchen": "mutfak", "Business": "iş seyahati",
    "Nightlife": "gece hayatı", "Value": "fiyat/performans", "Food": "yemek", "Staff": "personel",
    "Transit": "ulaşım", "Airport shuttle": "havalimanı servisi", "Kid-friendliness": "çocuk dostu",
    "Safety": "güvenlik", "Noise": "gürültü", "Comfort": "konfor", "Amenities": "olanaklar",
    "Pet-friendliness": "evcil hayvan", "Beach": "plaj", "Sightseeing": "gezilecek yerler",
    "Public transit": "toplu taşıma", "Bar or lounge": "bar", "Bathroom and toiletries": "banyo",
    "Room amenities": "oda olanakları", "Air conditioning": "klima", "Food and beverage": "yiyecek-içecek",
    "Room entertainment": "odadaki TV ve eğlence", "Family friendly": "aile dostu", "Heating": "ısıtma",
    "Elevator": "asansör", "Check-in": "giriş işlemleri", "Housekeeping": "oda temizliği", "Beds": "yataklar",
    "Hot water": "sıcak su", "Views": "manzara", "View": "manzara", "Price": "fiyat", "Shopping": "alışveriş",
}
TOPICS_TR_LOWER = {k.lower(): v for k, v in TOPICS_TR.items()}


def topic_tr(name: str) -> str:
    return TOPICS_TR_LOWER.get(name.lower(), name.lower())

STATION_WORDS = ("subway", "metro", "train", "rail", "light rail", "underground", "s-bahn", "u-bahn")


# ---------------------------------------------------------------------------
# Google'ın "ts" parametresi (tarih, kişi sayısı, para birimi) – protobuf, base64
def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _int(f: int, v: int) -> bytes:
    return _varint(f << 3) + _varint(v)


def _msg(f: int, b: bytes) -> bytes:
    return _varint((f << 3) | 2) + _varint(len(b)) + b


def _date(d: date) -> bytes:
    return _int(1, d.year) + _int(2, d.month) + _int(3, d.day)


def ts_param(checkin: date, checkout: date, adults: int = 1, currency: str = "EUR") -> str:
    nights = max(1, (checkout - checkin).days)
    stay = (_msg(2, _msg(1, _date(checkin)) + _msg(2, _date(checkout)) + _int(3, nights))
            + _msg(6, _int(1, max(1, adults))))
    raw = (_int(1, 1) + _msg(2, _msg(1, _int(1, 3)) + _int(2, 1)) + _msg(3, _msg(1, _msg(3, b"")) + _msg(2, stay))
           + _msg(5, _msg(1, _msg(7, currency.encode()) + _msg(12, _int(1, 1)) + _msg(3, b""))))
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


# ---------------------------------------------------------------------------
# sayfa verisi
def ds_blocks(page: str) -> dict:
    """Sayfadaki AF_initDataCallback({key:'ds:N', data:[...]}) bloklarını JSON olarak döndürür."""
    out = {}
    dec = json.JSONDecoder()
    for m in re.finditer(r"AF_initDataCallback\(\{key: '(ds:\d+)', hash: '\d+', data:", page):
        try:
            out[m.group(1)], _ = dec.raw_decode(page, m.end())
        except ValueError:
            continue
    return out


def _lists(o):
    """İç içe yapıdaki bütün listeleri (özyinelemesiz) gezer."""
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, list):
            yield x
            stack.extend(x)
        elif isinstance(x, dict):
            stack.extend(x.values())


def g(o, *path):
    """Güvenli iç içe erişim: g(x, 2, 19, 0) → x[2][19][0] ya da None."""
    for p in path:
        try:
            o = o[p]
        except (IndexError, KeyError, TypeError):
            return None
    return o


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def minutes(s) -> int | None:
    """'7 min', '1 hr 5 min' → dakika."""
    if not isinstance(s, str):
        return None
    h = re.search(r"(\d+)\s*h", s)
    m = re.search(r"(\d+)\s*min", s)
    if not h and not m:
        return None
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def _price_text(s) -> float | None:
    if not isinstance(s, str):
        return None
    m = re.search(r"([\d.,]+)", s.replace(" ", "").replace("\xa0", ""))
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def _is_hotel(e) -> bool:
    return (isinstance(e, list) and len(e) > 20 and isinstance(e[1], str) and isinstance(e[20], str)
            and e[20].startswith("Ch") and isinstance(g(e, 2, 0), list) and len(e[2][0]) == 2
            and _num(e[2][0][0]) is not None)


def parse_nearby(block) -> dict:
    """Otel kaydındaki 'yakındaki yerler' bölümü: istasyonlar ve havalimanı süreleri.

    Kategori 2 = toplu taşıma durakları, 3 = havalimanı. Süre türleri: 2 = yürüme, 3 = toplu taşıma,
    0/8 = araç (taksi)."""
    stations, airports = [], []
    for item in block or []:
        cat = g(item, 0)
        for p in g(item, 1, 2) or []:
            if not isinstance(p, list) or not isinstance(g(p, 0), str):
                continue
            modes = {}
            for m in g(p, 2) or []:
                if isinstance(m, list) and len(m) > 1:
                    modes[m[0]] = minutes(m[1])
            if cat == 2:
                kind = g(p, 3, 1) or ""
                stations.append({"name": p[0], "type": kind, "walk": modes.get(2), "car": modes.get(8) or modes.get(0),
                                 "rail": any(w in kind.lower() for w in STATION_WORDS)})
            elif cat == 3:
                airports.append({"name": p[0], "transit": modes.get(3), "taxi": modes.get(0) or modes.get(8)})
    return {"stations": stations, "airports": airports}


def parse_topics(block) -> list[dict]:
    out = []
    for x in block or []:
        name, total, pos, neg = g(x, 4), _num(g(x, 2)), _num(g(x, 7)), _num(g(x, 8))
        if isinstance(name, str) and total:
            out.append({"name": name, "total": int(total), "pos": int(pos or 0), "neg": int(neg or 0)})
    return out


def parse_list(page: str, nights: int) -> tuple[list[dict], str | None]:
    """Arama sonuç sayfasındaki oteller ve Google'ın anladığı yer adı."""
    blocks = ds_blocks(page)
    data = blocks.get("ds:0")
    place = None
    m = re.search(r'\[null,"([^"]+)","0x[0-9a-f]+:0x[0-9a-f]+"\]', page)
    if m:
        place = m.group(1)
    amen = {}
    for name, text in re.findall(r"Amenities for ([^:<\"]{1,150}): ([^<\"]{1,800})", page):
        amen[htmlmod.unescape(name).strip()] = [a.strip() for a in htmlmod.unescape(text).split(",") if a.strip()]
    hotels = []
    seen = set()
    for e in _lists(data):
        if not _is_hotel(e) or e[20] in seen:
            continue
        seen.add(e[20])
        info = g(e, 6, 2)
        total = g(info, 44)
        nightly = None
        if isinstance(total, list) and _num(g(total, 3)):
            nightly = total[3] / max(1, nights)
        elif _price_text(g(info, 1, 1)):
            nightly = _price_text(g(info, 1, 1))
        elif _num(g(info, 1, 2)):
            nightly = g(info, 1, 2)
        scores = {}
        for s in g(e, 2, 12, 5) or []:
            try:
                scores[int(s[0])] = float(s[1])
            except (TypeError, ValueError, IndexError):
                pass
        cats = [c[0] for c in (g(e, 2, 31, 0) or []) if isinstance(c, list) and len(c) > 1 and c[1] == 1]
        rating = g(e, 7, 0)
        hotels.append({
            "token": e[20],
            "name": e[1],
            "lat": e[2][0][0], "lng": e[2][0][1],
            "rating": round(_num(g(rating, 0)), 1) if _num(g(rating, 0)) else None,
            "reviews": int(g(rating, 1) or 0) if _num(g(rating, 1)) else 0,
            "nightly": round(nightly, 2) if nightly else None,
            "deal": g(info, 7, 3, 3, 0) if isinstance(g(info, 7, 3, 3, 0), str) else None,
            "transit_score": scores.get(2),
            "airport_score": scores.get(3),
            "category": cats[0] if cats else None,
            "topics": parse_topics(g(e, 7, 9)),
            "about": g(e, 11, 0) if isinstance(g(e, 11, 0), str) else None,
            "amenities": amen.get(e[1], []),
            **parse_nearby(g(e, 2, 19)),
        })
    return hotels, place


BAD_ROOM = re.compile(r"dorm|bed in|shared|bunk|capsule|\bpod\b|mixed|female|male", re.I)


def _is_rate(r) -> bool:
    return (isinstance(r, list) and len(r) > 12 and isinstance(r[4], list) and len(r[4]) >= 4
            and isinstance(r[4][0], str) and _num(r[4][2]) is not None and isinstance(r[1], list) and bool(r[1])
            and isinstance(r[1][0], int) and not isinstance(r[1][0], bool))


def _rates(data, adults: int, skipped: list | None = None) -> list[dict]:
    """Otel sayfasındaki oda fiyatları: [{room, nightly, breakfast, guests}].

    Yatakhane, ortak banyolu oda gibi seçenekler elenir (adları `skipped` listesine eklenir);
    kişi sayısından küçük odalar alınmaz."""
    out = []
    for room in _lists(data):
        if not (len(room) > 2 and isinstance(room[0], str) and isinstance(room[2], list) and room[2]
                and all(_is_rate(r) for r in room[2])):
            continue
        if BAD_ROOM.search(room[0]):
            if skipped is not None:
                skipped.append(room[0])
            continue
        for r in room[2]:
            if r[1][0] < adults:
                continue
            nightly = _num(r[4][3]) or _num(r[4][2])
            out.append({"room": room[0], "nightly": round(nightly, 2), "breakfast": g(r, 12, 8, 0) == [1],
                        "guests": r[1][0]})
    return out


def _highlights(data) -> list[dict]:
    """Google'ın 'öne çıkanlar' kartları: başlık + kısa misafir yorumu."""
    out = []
    for h in _lists(data):
        if (len(h) > 1 and isinstance(h[0], list) and h[0] and all(
                isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], int) for x in h[0])
                and isinstance(h[1], list) and h[1] and isinstance(g(h, 1, 0, 1), str)):
            title = "".join(x[0] for x in h[0]).strip()
            quote = re.sub(r"\s+", " ", h[1][0][1]).strip()
            if len(quote) > 180:
                quote = quote[:177].rsplit(" ", 1)[0] + "…"
            if title and not any(o["title"] == title for o in out):
                out.append({"title": title, "quote": quote})
    return out[:3]


def _amenity_items(page: str) -> list[tuple[str, bool]]:
    """'Hakkında' bölümündeki olanaklar: (ad, var mı). Onay işaretli olanlar var sayılır."""
    items = []
    for li in re.findall(r'<li class="[^"]*">(.*?)</li>', page, flags=re.S):
        if "<svg" not in li:
            continue
        text = htmlmod.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", li, flags=re.S)))
        text = re.sub(r"\s+", " ", text).strip()
        if not text or len(text) > 120:
            continue
        ok = 'd="M9 16.17' in li and not text.lower().startswith("no ")
        items.append((text, ok))
    return items


def parse_entity(page: str, adults: int) -> dict:
    blocks = ds_blocks(page)
    data = blocks.get("ds:1") or blocks
    skipped: list[str] = []
    rates = _rates(data, adults, skipped)
    items = _amenity_items(page)
    names = {t.lower(): ok for t, ok in items}
    private = None
    if any(t.startswith("private bathroom") and ok for t, ok in names.items()):
        private = True
    elif any("shared bathroom" in t and ok for t, ok in names.items()):
        private = False
    shower = any(("shower" in t) and ok for t, ok in names.items())
    hotel = next((x for x in _lists(data) if _is_hotel(x)), None)
    near = parse_nearby(g(hotel, 2, 19)) if hotel else {"stations": [], "airports": []}
    incl = [r["nightly"] for r in rates if r["breakfast"]]
    excl = [r["nightly"] for r in rates if not r["breakfast"]]
    return {
        "private_bath": private,
        "shower": shower,
        "price_breakfast": min(incl) if incl else None,
        "price_room_only": min(excl) if excl else None,
        "rates": len(rates),
        "skipped_rooms": len(skipped),
        "highlights": _highlights(data),
        **near,
    }


# ---------------------------------------------------------------------------
# özet ve seçim
def review_summary(h: dict) -> str:
    topics = [t for t in h.get("topics") or [] if t["total"] >= 8]
    liked = sorted([t for t in topics if t["pos"] / t["total"] >= 0.7], key=lambda t: -t["total"])[:3]
    weak = sorted([t for t in topics if t["neg"] / t["total"] >= 0.25], key=lambda t: -t["neg"] / t["total"])[:2]
    parts = []
    if liked:
        parts.append("Beğenilen: " + ", ".join(
            f"{topic_tr(t['name'])} (%{round(100 * t['pos'] / t['total'])} olumlu)" for t in liked))
    if weak:
        parts.append("Şikâyet: " + ", ".join(
            f"{topic_tr(t['name'])} (%{round(100 * t['neg'] / t['total'])} olumsuz)" for t in weak))
    elif topics:
        parts.append("Belirgin bir şikâyet konusu yok")
    return ". ".join(parts) + ("." if parts else "")


def best_station(h: dict) -> dict | None:
    """Gösterilecek istasyon: 15 dakika içinde metro/tren varsa en yakını, yoksa en yakın durak."""
    rails = [s for s in h.get("stations") or [] if s.get("rail") and s.get("walk") is not None and s["walk"] <= 15]
    if rails:
        return min(rails, key=lambda s: s["walk"])
    others = [s for s in h.get("stations") or [] if s.get("walk") is not None]
    return min(others, key=lambda s: s["walk"]) if others else None


def near_rail(h: dict, walk_max: int = 10) -> bool:
    s = best_station(h)
    return bool(s and s.get("rail") and s["walk"] is not None and s["walk"] <= walk_max)


HOTELISH = ("gcid:inn", "gcid:motel", "gcid:bed_and_breakfast", "gcid:guest_house", "gcid:lodging", "gcid:pension")


def kind(h: dict) -> str:
    """hotel | guesthouse | other (hostel, kiralık daire vb.)"""
    c = (h.get("category") or "").lower()
    n = (h.get("name") or "").lower()
    if not c or "hostel" in c or "hostel" in n or "capsule" in c:
        return "other"
    if "hotel" in c:
        return "hotel"
    return "guesthouse" if c in HOTELISH else "other"


# ---------------------------------------------------------------------------
class HotelSearch:
    def __init__(self, settings: dict, delay: tuple[float, float] = (1.5, 3.0)):
        self.cfg = {**DEFAULTS, **(settings.get("hotels") or {})}
        self.delay = delay
        self.gl = (settings.get("hotel_country") or "tr").lower()
        self._client = None
        self.requests = 0
        self.limited = 0  # bu çalışmada alınan 429 sayısı

    def client(self):
        if self._client is None:
            from primp import Client
            self._client = Client(impersonate="chrome_145", impersonate_os="macos", referer=True,
                                  cookie_store=True, timeout=60)
        return self._client

    def _get(self, url: str, params: dict, want: str) -> str | None:
        """Sayfayı getirir; beklenen veri yoksa (ara sayfa vb.) yeni oturumla iki kez daha dener."""
        for attempt in range(3):
            time.sleep(random.uniform(*self.delay))
            try:
                r = self.client().get(url, params=params)
                self.requests += 1
                text = r.text or ""
                if r.status_code == 200 and want in text:
                    return text
                if r.status_code == 429 or "/sorry/" in str(r.url):
                    self.limited += 1
                    log.warning("otel: Google istekleri sınırladı (429), %s. kez", self.limited)
                    if self.limited >= 4:
                        raise RateLimited("Google otel aramasını geçici olarak sınırladı")
                    self._client = None
                    time.sleep(random.uniform(20, 40))
                    continue
                log.warning("otel: beklenen içerik gelmedi (HTTP %s, %s)", r.status_code, str(r.url)[:120])
            except RateLimited:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("otel: istek hatası: %s", e)
            self._client = None
            time.sleep(random.uniform(3, 6) * (attempt + 1))
        return None

    def link(self, token: str, ts: str) -> str:
        return ENTITY_URL + token + "/prices?" + urlencode({"ts": ts, "hl": "tr", "gl": self.gl, "curr": "EUR"})

    def search(self, city: str, checkin: date, checkout: date, adults: int = 1, alt_names: tuple[str, ...] = ()) -> dict:
        nights = max(1, (checkout - checkin).days)
        ts = ts_param(checkin, checkout, adults, "EUR")
        pool: dict[str, dict] = {}
        place = None
        names = [city] + [n for n in alt_names if n and n != city]
        for name in names:
            for q in QUERIES:
                page = self._get(SEARCH_URL, {"q": q.format(c=name), "hl": "en-US", "gl": self.gl, "ts": ts},
                                 "AF_initDataCallback")
                if not page:
                    continue
                found, pl = parse_list(page, nights)
                place = place or pl
                for h in found:
                    pool.setdefault(h["token"], h)
                if len(pool) >= int(self.cfg["pool_target"]):
                    break
            if pool:
                break
        if not pool:
            return {"status": "error", "message": "Google Hotels'tan otel listesi alınamadı.", "hotels": []}

        min_rating = self.cfg["min_score"] / 20
        base = [h for h in pool.values() if h["nightly"] and (h["rating"] or 0) >= min_rating and kind(h) != "other"]
        count = int(self.cfg["count"])
        limit = float(self.cfg["max_eur"])
        within = [h for h in base if h["nightly"] <= limit]
        if len(within) < count:
            limit = float(self.cfg["max_eur_ext"])
            within = [h for h in base if h["nightly"] <= limit]

        # sayfasını açarak doğrula: önce istasyona yakın ve ucuz olanlar
        order = sorted(within, key=lambda h: (not (near_rail(h) or (h.get("transit_score") or 0) >= 4.5), h["nightly"]))
        verified, unknown, checked, rejected = [], [], 0, {"shared_bath": 0, "no_rate": 0}
        for h in order:
            # özel banyosu teyitli otel sayısı yetene kadar ya da sayfa sınırına kadar bak
            if len(verified) >= count or checked >= int(self.cfg["max_details"]):
                break
            page = self._get(ENTITY_URL + h["token"], {"hl": "en-US", "gl": self.gl, "ts": ts}, "AF_initDataCallback")
            checked += 1
            if page:
                d = parse_entity(page, adults)
                if d["private_bath"] is False or (not d["rates"] and d["skipped_rooms"]):
                    rejected["shared_bath"] += 1  # ortak banyo ya da yalnızca yatakhane/ortak banyolu oda fiyatı var
                    continue
                if d["stations"]:
                    h["stations"] = d["stations"]
                if d["airports"]:
                    h["airports"] = d["airports"]
                h.update({k: d[k] for k in ("private_bath", "shower", "price_breakfast", "price_room_only",
                                            "highlights")})
                h["checked"] = True
            else:
                h.update({"private_bath": None, "checked": False})
            if h.get("private_bath") is None and kind(h) != "hotel":
                continue  # banyo bilgisi yok ve otel değil (pansiyon vb.) → güvenli tarafta kal
            lows = [p for p in (h.get("price_room_only"), h.get("price_breakfast")) if p]
            h["low"] = min(lows) if lows else h["nightly"]
            if h["low"] > limit * 1.1:
                rejected["no_rate"] += 1
                continue
            (verified if h.get("private_bath") else unknown).append(h)
        # önce özel banyosu teyitli olanlar; yetmezse banyo bilgisi olmayan oteller
        chosen = verified[:count] + unknown[:max(0, count - len(verified))]

        out = []
        for h in sorted(chosen, key=lambda h: (h["low"], h["name"])):
            st = best_station(h)
            ap = min((a for a in h.get("airports") or [] if a.get("transit") or a.get("taxi")),
                     key=lambda a: a.get("transit") or 999, default=None)
            bf_amen = next((a for a in h.get("amenities") or [] if a.lower().startswith(("free breakfast", "breakfast"))), None)
            out.append({
                "name": h["name"],
                "score": round(h["rating"] * 20) if h.get("rating") else None,
                "rating": h.get("rating"),
                "reviews": h.get("reviews"),
                "price": round(h["low"], 2),
                "price_room_only": h.get("price_room_only"),
                "price_breakfast": h.get("price_breakfast"),
                "list_price": h["nightly"],
                "breakfast_note": bf_amen,
                "private_bath": h.get("private_bath"),
                "shower": h.get("shower"),
                "station": st,
                "near_rail": near_rail(h),
                "airport": ap,
                "transit_score": h.get("transit_score"),
                "airport_score": h.get("airport_score"),
                "summary": review_summary(h),
                "highlights": h.get("highlights") or [],
                "deal": h.get("deal"),
                "lat": h["lat"], "lng": h["lng"],
                "link": self.link(h["token"], ts),
            })
        return {
            "status": "ok" if out else "empty",
            "place": place,
            "currency": "EUR",
            "limit_eur": limit,
            "extended": limit > float(self.cfg["max_eur"]),
            "pool": len(pool),
            "eligible": len(within),
            "checked": checked,
            "rejected": rejected,
            "hotels": out,
            "message": None if out else "Kriterlere uyan otel bulunamadı.",
        }


# ---------------------------------------------------------------------------
# seyahat bağlantısı
def stays_for(trip, option: dict) -> list[dict]:
    """En iyi seçeneğin bacak tarihlerinden her durağın giriş/çıkış tarihleri."""
    from datetime import timedelta

    legs, places = option.get("legs") or [], option.get("places") or []
    out = []
    for i, stop in enumerate(trip.stops):
        if i + 1 >= len(legs) or i + 1 >= len(places):
            break
        label = places[i + 1]
        place = next((p for p in stop.places if p.label == label), stop.places[0])
        a, b = legs[i], legs[i + 1]
        try:
            cin = date.fromisoformat(a["date"]) + timedelta(days=int(a.get("arrive_day_offset") or 0))
            cout = date.fromisoformat(b["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if cout <= cin:
            continue
        city = place.rail or place.label
        out.append({
            "stop": i,
            "label": place.label,
            "city": city,
            "country": place.country,
            "checkin": cin.isoformat(),
            "checkout": cout.isoformat(),
            "nights": (cout - cin).days,
            "adults": trip.passengers,
            "key": f"{city}|{cin.isoformat()}|{cout.isoformat()}|{trip.passengers}",
        })
    return out


def mock_search(city: str, checkin: date, checkout: date, adults: int = 1, count: int = 20) -> dict:
    """Ağa çıkmadan, arayüz ve testler için örnek otel listesi."""
    rnd = random.Random(f"{city}{checkin}{checkout}")
    stations = [("Merkez Garı", "Train"), ("Meydan", "Subway"), ("Opera", "Subway"), ("Eski Şehir", "Subway"),
                ("Nehir Kıyısı", "Tram"), ("Pazar Yeri", "Bus")]
    topics = ["Breakfast", "Location", "Service", "Room", "Cleanliness", "Sleep"]
    hotels = []
    for i in range(count):
        st, kind_ = rnd.choice(stations)
        walk = rnd.randint(2, 18)
        room = round(rnd.uniform(45, 145), 2)
        bf = round(room + rnd.uniform(8, 25), 2) if rnd.random() < 0.8 else None
        rating = round(rnd.uniform(4.0, 4.8), 1)
        tp = [{"name": t, "total": rnd.randint(20, 300), "pos": 0, "neg": 0} for t in rnd.sample(topics, 4)]
        for t in tp:
            t["pos"] = int(t["total"] * rnd.uniform(0.55, 0.95))
            t["neg"] = int((t["total"] - t["pos"]) * rnd.uniform(0.3, 0.9))
        h = {"topics": tp}
        hotels.append({
            "name": f"Örnek Otel {i + 1}",
            "score": round(rating * 20), "rating": rating, "reviews": rnd.randint(150, 6000),
            "price": min(p for p in (room, bf) if p), "price_room_only": room, "price_breakfast": bf,
            "list_price": room, "breakfast_note": None, "private_bath": True, "shower": True,
            "station": {"name": st, "type": kind_, "walk": walk, "car": None, "rail": kind_ in ("Train", "Subway")},
            "near_rail": kind_ in ("Train", "Subway") and walk <= 10,
            "airport": {"name": "Havalimanı", "transit": rnd.randint(30, 60), "taxi": rnd.randint(20, 40)},
            "transit_score": round(rnd.uniform(3.5, 5), 1), "airport_score": round(rnd.uniform(3.3, 4.2), 1),
            "summary": review_summary(h), "highlights": [], "deal": None, "lat": 0, "lng": 0,
            "link": "https://www.google.com/travel/hotels",
        })
    hotels.sort(key=lambda h: h["price"])
    return {"status": "ok", "place": city, "currency": "EUR", "limit_eur": 150, "extended": False, "pool": 80,
            "eligible": 40, "checked": count, "rejected": {"shared_bath": 0, "no_rate": 0}, "hotels": hotels,
            "message": None, "mock": True}
