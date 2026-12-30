"""Gezi planı: seyahatteki her şehir için gün gün, saatli plan.

Uygulama `config/plans.json` içine bir istek yazar (yolculuk saatleri, seçilen oteller). Burada:
  1. Şehirdeki gerçek yerler açık kaynaklardan toplanır (radar/places.py).
  2. Gemini (GEMINI_KEY varsa) bu listeden seçip günlere dağıtır; listede olmayan bir yer önerirse
     Wikidata'da doğrulanır, bulunamazsa atılır. Anahtar yoksa ya da yanıt gelmezse basit seçim yapılır.
  3. Saatleri Gemini değil bu dosya hesaplar: varış, otele geçiş, açılış saatleri, toplu taşıma
     süreleri (Transitous), yemek araları ve dönüş için yola çıkış.
  4. Saatler belli olunca Gemini ikinci kez günü anlatır, mekan önerir (radar/extras.py).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import requests

from . import extras
from .places import PlaceFinder, PlacesError, km
from .providers.base import log

VERSION = 7
DAY_START, DAY_END = (9, 0), (21, 30)
FLIGHT_EXIT, FLIGHT_EARLY = 60, 150  # inişten çıkışa, kalkıştan önce havalimanında (dk)
TRAIN_EXIT, TRAIN_EARLY = 15, 30
OUTLET_MIN = 180
DOW_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MODE_TR = {"SUBWAY": "metro", "METRO": "banliyö treni", "TRAM": "tramvay", "BUS": "otobüs", "COACH": "otobüs", "FERRY": "vapur",
           "SUBURBAN": "banliyö treni", "FUNICULAR": "füniküler", "CABLE_CAR": "teleferik", "AERIAL_LIFT": "teleferik"}


# ------------------------------------------------------------------ açılış saatleri
_D = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6}
_DAY = r"(?:mo(?:n(?:day)?)?|tu(?:e(?:s(?:day)?)?)?|we(?:d(?:nesday)?)?|th(?:u(?:r(?:s(?:day)?)?)?)?|fr(?:i(?:day)?)?|sa(?:t(?:urday)?)?|su(?:n(?:day)?)?)s?"
_MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|summer|winter)", re.I)
_SEG = re.compile(rf"((?:\b{_DAY}\b(?:\s*-\s*\b{_DAY}\b)?[\s,&/]*(?:and\s+)?)+|daily|every ?day)?[\s:,]*(\d{{1,2}})[:.](\d\d)\s*-\s*(\d{{1,2}})[:.](\d\d)", re.I)


def _days(spec: str) -> set[int]:
    out = set()
    for m in re.finditer(rf"\b({_DAY})\b(?:\s*-\s*\b({_DAY})\b)?", spec, re.I):
        a = _D[m.group(1)[:2].lower()]
        b = _D[m.group(2)[:2].lower()] if m.group(2) else a
        out |= {(a + i) % 7 for i in range((b - a) % 7 + 1)}
    return out


def open_hours(text: str, day: date) -> list[tuple[int, int]] | None:
    """O günkü açık aralıklar (gün içi dakika). None: bilinmiyor, []: kapalı."""
    t = re.sub(r"[–—]", "-", text or "").replace(" to ", "-")
    if not t.strip():
        return None
    if "24/7" in t:
        return [(0, 1440)]
    t = ";".join(x for x in t.split(";") if not re.search(r"\boff\b", x))
    if _MONTH.search(t):
        return None  # mevsimlik saatler güvenle ayrıştırılamıyor; metin kullanıcıya olduğu gibi gösterilir
    wd, spans, any_spec, cur = day.weekday(), [], False, None
    for m in _SEG.finditer(t):
        spec = m.group(1)
        if spec:
            cur = set(range(7)) if re.match(r"daily|every", spec, re.I) else _days(spec)
            any_spec = True
        elif cur is None:
            cur = set(range(7))
        a, b = int(m.group(2)) * 60 + int(m.group(3)), int(m.group(4)) * 60 + int(m.group(5))
        if wd in cur:
            spans.append((a, b if b > a else b + 1440))
    c = re.search(r"closed((?:\s*(?:on|and|,|&)?\s*\b" + _DAY + r"\b(?:\s*-\s*\b" + _DAY + r"\b)?)+)", t, re.I)
    if c and wd in _days(c.group(1)):
        return []
    if spans:
        return spans
    return [] if any_spec else None


def hours_of(p: dict, day: date):
    return open_hours(p.get("osm_hours") or "", day) or open_hours(p.get("hours") or "", day)


# ------------------------------------------------------------------ ulaşım
def colour(c) -> str | None:
    c = str(c or "").lstrip("#")
    return "#" + c.lower() if re.fullmatch(r"[0-9a-fA-F]{6}", c) else None


def decode(points: str, precision: int = 7) -> list[tuple[float, float]]:
    out, i, lat, lng, f = [], 0, 0, 0, 10 ** precision
    while i < len(points):
        d = []
        for _ in range(2):
            shift = res = 0
            while True:
                b = ord(points[i]) - 63
                i += 1
                res |= (b & 31) << shift
                shift += 5
                if b < 32:
                    break
            d.append(~(res >> 1) if res & 1 else res >> 1)
        lat, lng = lat + d[0], lng + d[1]
        out.append((lat / f, lng / f))
    return out


def encode(pts: list[tuple[float, float]]) -> str:
    out, last = [], (0, 0)
    for p in pts:
        cur = (round(p[0] * 1e5), round(p[1] * 1e5))
        for a, b in zip(cur, last):
            v = a - b
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 32:
                out.append(chr((32 | (v & 31)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        last = cur
    return "".join(out)


def simplify(pts: list, tol: float) -> list:
    """Douglas–Peucker (metre). Dosya küçük kalsın diye yolun gözle görülmeyen ayrıntıları atılır."""
    if len(pts) < 3:
        return pts
    kx = 111320 * math.cos(math.radians(pts[0][0]))
    xy = [(p[1] * kx, p[0] * 110540) for p in pts]
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = xy[a], xy[b]
        dx, dy = x2 - x1, y2 - y1
        n = dx * dx + dy * dy
        far, idx = tol, None
        for i in range(a + 1, b):
            x, y = xy[i]
            t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / n)) if n else 0
            d = math.hypot(x - x1 - t * dx, y - y1 - t * dy)
            if d > far:
                far, idx = d, i
        if idx is not None:
            keep.add(idx)
            stack += [(a, idx), (idx, b)]
    return [pts[i] for i in sorted(keep)]


def shape(legs: list[dict]) -> str:
    """Bacakların çizgisi; uzun yolda daha kaba, şehir içinde ayrıntılı."""
    pts = []
    for lg in legs:
        g = lg.get("legGeometry") or {}
        if g.get("points"):
            pts += decode(g["points"], g.get("precision") or 7)
    if len(pts) < 2:
        return ""
    return encode(simplify(pts, max(6, km(pts[0], pts[-1]) * 1.5)))


class Router:
    """İki nokta arası ulaşım: yakınsa yürüme, değilse Transitous'tan gerçek sefer, o da yoksa tahmin."""
    URL = "https://api.transitous.org/api/v1/plan"

    def __init__(self, max_calls: int = 320, today: date | None = None):
        self.today = today or date.today()
        self.used_reference = False
        self.walks: dict = {}
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"
        self.left = max_calls
        self.errors = 0

    def go(self, a: tuple, b: tuple, when: datetime, tz: str | None = None, arrive_by: bool = False) -> dict:
        """a→b. arrive_by: `when` varılması gereken an. Dönen `legs` haritada çizilecek adımlardır."""
        d = km(a, b)
        walk = max(2, round(d * 1.3 / 4.6 * 60))
        link = f"https://www.google.com/maps/dir/?api=1&origin={a[0]:.5f},{a[1]:.5f}&destination={b[0]:.5f},{b[1]:.5f}&travelmode="
        ends = {"pa": [round(a[0], 5), round(a[1], 5)], "pb": [round(b[0], 5), round(b[1], 5)]}

        def on_foot():
            w = self._walk(a, b) if walk > 2 else None
            m = w["min"] if w and w["min"] < walk * 2.5 else walk
            return {"min": m, "how": f"Yürüyerek {m} dk", "mode": "walk", "link": link + "walking", **ends,
                    "legs": [w["leg"] if w and m == w["min"] else {"m": "yürüyüş", "min": m}]}
        if walk <= 20:
            return on_foot()
        r = self._transit(a, b, when, tz, arrive_by)
        if r and r["min"] < walk + 10:
            return {**r, **ends, "link": link + "transit"}
        if walk <= 35:
            return on_foot()
        est = round(12 + d * (3 if d < 15 else 1.3) + (0 if d < 15 else 25))
        return {"min": est, "how": f"Toplu taşıma, yaklaşık {est} dk (tahmini)", "mode": "transit", "est": True,
                "link": link + "transit", **ends, "legs": [{"m": "toplu taşıma", "min": est}]}

    def _get(self, params: dict) -> dict | None:
        if self.left <= 0 or self.errors >= 4:
            return None
        self.left -= 1
        time.sleep(0.4)
        try:
            r = self.s.get(self.URL, timeout=40, params=params)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            self.errors += 1
            log.warning("ulaşım: %s", type(e).__name__)
            return None

    def _walk(self, a, b) -> dict | None:
        key = tuple(round(x, 4) for x in (*a, *b))
        if key not in self.walks:
            j = self._get({"fromPlace": f"{a[0]},{a[1]}", "toPlace": f"{b[0]},{b[1]}", "directModes": "WALK", "transitModes": ""})
            it = ((j or {}).get("direct") or [None])[0]
            self.walks[key] = None
            if it:
                m = max(1, round(it["duration"] / 60))
                self.walks[key] = {"min": m, "leg": {"m": "yürüyüş", "min": m, "g": shape(it["legs"])}}
        return self.walks[key]

    def timezone(self, name: str, pos: tuple) -> str | None:
        try:
            r = self.s.get(self.URL.replace("/plan", "/geocode"), params={"text": name}, timeout=30)
            hits = [x for x in r.json() if x.get("tz") and km(pos, (x["lat"], x["lon"])) < 80]
            return hits[0]["tz"] if hits else None
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return None

    def _transit(self, a, b, when, tz, arrive_by=False) -> dict | None:
        from zoneinfo import ZoneInfo
        if (when.date() - self.today).days > 30:
            # şehir içi tarifeler genelde birkaç hafta öncesinden yayımlanıyor: aynı haftanın gününde yakın bir tarih
            ref = self.today + timedelta(days=3)  # bazı şehirler yalnız 10 gün ileriye yayımlıyor
            ref += timedelta(days=(when.weekday() - ref.weekday()) % 7)
            when = datetime.combine(ref, when.time())
            self.used_reference = True
        local = when.replace(tzinfo=ZoneInfo(tz or "Europe/Berlin"))
        q = {"fromPlace": f"{a[0]},{a[1]}", "toPlace": f"{b[0]},{b[1]}", "numItineraries": 3,
             **({"arriveBy": "true"} if arrive_by else {}),
             "time": local.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")}
        j = self._get(q)
        if j is not None and not j.get("itineraries") and km(a, b) > 6:
            # tepedeki kale gibi yerlerde durak uzakta kalıyor: daha uzun yürüyüşle bir kez daha
            j = self._get({**q, "maxPreTransitTime": 3000, "maxPostTransitTime": 3000})
        best = None
        for it in (j or {}).get("itineraries") or []:
            try:
                edge = datetime.fromisoformat(it["startTime" if arrive_by else "endTime"].replace("Z", "+00:00"))
                mins = round(abs((edge - local).total_seconds()) / 60)
                parts, legs = [], []
                if any(lg.get("mode") == "AIRPLANE" for lg in it["legs"]):
                    continue
                for lg in it["legs"]:
                    dur = max(1, round(lg["duration"] / 60))
                    if lg.get("mode") == "WALK":
                        if lg["duration"] >= 60:
                            legs.append({"m": "yürüyüş", "min": dur, "g": shape([lg])})
                        continue
                    kind = MODE_TR.get(lg["mode"], "tren")
                    line = " ".join((lg.get("routeShortName") or lg.get("displayName") or "").split())
                    if re.fullmatch(r"\d{5,}", line):
                        line = ""  # iç sefer numarası, yolcuya bir şey anlatmıyor
                    parts.append(f"{line} {kind}".strip() + f" ({lg['from']['name']} → {lg['to']['name']})")
                    legs.append({"m": kind, "line": line, "c": colour(lg.get("routeColor")), "tc": colour(lg.get("routeTextColor")),
                                 "from": lg["from"]["name"], "to": lg["to"]["name"], "min": dur, "g": shape([lg]),
                                 "head": lg.get("headsign") or ""})
            except (KeyError, ValueError):
                continue
            if parts and mins > 0 and (best is None or mins < best["min"]):
                best = {"min": mins, "how": f"{', sonra '.join(parts)}, {mins} dk", "mode": "transit", "legs": legs}
        return best if best and best["min"] < 300 else None


# ------------------------------------------------------------------ Gemini
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "days": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "date": {"type": "STRING"}, "theme": {"type": "STRING"}, "food": {"type": "STRING"},
            "items": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
                "id": {"type": "STRING"}, "name_tr": {"type": "STRING"}, "minutes": {"type": "INTEGER"}, "tip": {"type": "STRING"}, "hours": {"type": "STRING"}},
                "required": ["id", "name_tr", "minutes", "tip", "hours"]}}}, "required": ["date", "theme", "items", "food"]}},
        "backup": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "id": {"type": "STRING"}, "minutes": {"type": "INTEGER"}, "hours": {"type": "STRING"}}, "required": ["id", "minutes", "hours"]}},
        "day_trips": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "title": {"type": "STRING"}, "why": {"type": "STRING"}, "stops": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
                "id": {"type": "STRING"}, "name_tr": {"type": "STRING"}, "local": {"type": "STRING"}, "minutes": {"type": "INTEGER"}, "hours": {"type": "STRING"}},
                "required": ["id", "name_tr", "local", "minutes", "hours"]}}},
            "required": ["title", "why", "stops"]}},
        "day_trip_date": {"type": "STRING"}, "outlet_id": {"type": "STRING"}, "outlet_date": {"type": "STRING"}},
    "required": ["days", "backup", "day_trips", "day_trip_date", "outlet_id", "outlet_date"]}


class Gemini:
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, key: str, model: str = ""):
        self.h = {"x-goog-api-key": key}
        self.want = model
        self.used = None
        self._models = None
        self.busy: dict[str, int] = {}  # bu çalışmada yoğun ya da yavaş çıkan modeller sona alınır

    def models(self) -> list[str]:
        """Hesapta açık Flash modelleri, yeniden eskiye. Model adı koda gömülmez; Google adları sık değişiyor."""
        if self._models is None:
            r = requests.get(f"{self.BASE}/models", headers=self.h, params={"pageSize": 200}, timeout=30)
            r.raise_for_status()
            found = []
            for m in r.json().get("models") or []:
                n = m["name"].split("/")[-1]
                x = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?", n)
                if x and "generateContent" in (m.get("supportedGenerationMethods") or []):
                    found.append((x.group(2) is None, float(x.group(1)), n))
            self._models = ([self.want] if self.want else []) + [n for _, _, n in sorted(found, reverse=True)]
        return self._models

    def ask(self, prompt: str, schema: dict | None = None) -> dict:
        last, end = "uygun model yok", time.time() + 330
        effort = "low" if schema else "medium"  # anlatım için uzun düşünmeye gerek yok
        for m in sorted(self.models()[:6], key=lambda m: self.busy.get(m, 0)):
            for attempt in range(3):
                left = end - time.time()
                if left < 25:
                    raise RuntimeError(f"Gemini şu an çok yoğun ({last})")
                conf = {"temperature": 0.4, "responseMimeType": "application/json", "responseSchema": schema or SCHEMA}
                if effort and not m.startswith("gemini-2"):
                    conf["thinkingConfig"] = {"thinkingLevel": effort}
                try:
                    r = requests.post(f"{self.BASE}/models/{m}:generateContent", headers=self.h, timeout=(15, min(150, left)),
                                      json={"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": conf})
                except requests.RequestException as e:
                    last = type(e).__name__
                    break
                if r.ok:
                    try:
                        parts = r.json()["candidates"][0]["content"]["parts"]
                        out = json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
                        self.used = m
                        return out
                    except (KeyError, IndexError, ValueError):
                        last = "yanıt okunamadı"
                        continue
                last = f"HTTP {r.status_code}"
                if r.status_code in (400, 401, 403) and "API key" in r.text:
                    raise RuntimeError("Gemini anahtarı geçersiz")
                if r.status_code == 400 and effort and "hinking" in r.text:
                    effort = ""
                    continue
                if r.status_code not in (500, 503) or attempt:
                    break
                time.sleep(6)
            self.busy[m] = self.busy.get(m, 0) + 1
            log.warning("gemini %s: %s", m, last)
        raise RuntimeError(f"Gemini yanıt vermedi ({last})")


def prompt_for(label: str, days: list[dict], guide: dict, trip_day: bool, outlet: bool) -> str:
    def row(i, x, pre):
        bits = [f"{pre}{i}", x["name"], f"{x['km']} km", f"ün {x.get('fame', 0)}"]
        bits += [x.get("osm_hours") or x.get("hours") or "", x.get("about", "")[:140]]
        return " | ".join(b for b in bits if b)
    L = [f"{label} için yoğun ama uygulanabilir bir gezi planı hazırla. Yanıtın Türkçe olsun.", "", "GÜNLER (gezilebilir saatler):"]
    L += [f"- {d['date'].isoformat()} {DOW_TR[d['date'].weekday()]}: {d['a']:%H:%M}–{d['b']:%H:%M}" for d in days]
    L += ["", "YERLER (kimlik | ad | merkeze uzaklık | bilinirlik | saat | not):"] + [row(i, x, "s") for i, x in enumerate(guide["sights"])]
    if trip_day:
        L += ["", "ÇEVREDEKİ YERLEŞİMLER (fikir vermesi için):"] + ([row(i, x, "t") for i, x in enumerate(guide["day_trips"])] or ["(liste boş)"])
    if outlet:
        L += ["", "OUTLET ADAYLARI:"] + ([row(i, x, "o") for i, x in enumerate(guide["outlets"])] or ["(yok)"])
    L += ["", "KURALLAR:",
          "- Yerleri kimliğiyle ver. Şehrin mutlaka görülmesi gereken bir yeri listede yoksa kimlik olarak \"new:İngilizce adı\" yaz.",
          "- Uydurma yer, saat ya da fiyat yazma. Emin olmadığın bilgiyi ipucuna koyma.",
          "- Turistin gezmeyeceği yerleri (kütüphane, kurum, okul, ofis binası) alma.",
          "- Birbirine yakın yerleri aynı güne, yürüyüş sırasına göre diz. Kapalı olduğu güne koyma.",
          "- Her yeri en fazla bir kez kullan. En önemlileri ilk günlere koy.",
          "- Tam güne 6–8 yer, yarım güne süresine göre daha az. minutes: gerçekçi gezme süresi (dış görünüş 15–25, müze 75–120).",
          "- Akşam saatleri için manzara, meydan, köprü gibi geç saatte gezilebilen yerleri sona koy.",
          "- tip: tek kısa cümle, işe yarar bilgi. theme: günün kısa başlığı. food: o gün bölgede denenecek yerel yemek (mekan adı verme).",
          "- hours: o mevsimdeki ziyaret saatleri, OpenStreetMap opening_hours biçiminde (\"Tu-Su 10:00-18:00\" gibi); her saat gezilen açık alan \"24/7\". Bilmiyorsan boş bırak.",
          "- Uzun süreli tadilatta ya da kapalı olduğunu bildiğin yeri alma. Aynı türden iki hamamı ya da benzer iki müzeyi aynı güne koyma.",
          "- backup: zaman kalırsa eklenecek 8–12 yer; bir kısmı akşam da gezilebilen açık alan olsun."]
    L.append("- day_trips: şehrin çevresinde günübirlik en değerli 3 rotayı sırala. Başka bir büyük şehir ya da ülke değil, çevredeki turistik bölge olsun: "
             "tarihi kasaba, kale, manastır, saray, doğa. Aynı yöndeki 2–3 yerleşim tek rotada birleşebilir (Budapeşte için Estergon, Vişegrad ve Szentendre gibi). "
             "Toplu taşımayla gidilebilsin, ilk yere yol en çok 1,5–2 saat olsun. title: rotanın kısa Türkçe adı. why: neden bu rota, 1–2 cümle. "
             "stops: gezilecek somut yerler (kasabanın kendisi değil; bazilika, kale, meydan, müze), geziş sırasıyla 4–7 tane. id olarak \"new:İngilizce adı\" yaz; "
             "ad tek başına aranınca bulunacak kadar açık olsun (\"new:Esztergom Basilica\" gibi). local: yerel dildeki resmi adı ve kasabası (\"Fellegvár, Visegrád\" gibi). minutes: gezme süresi. "
             "day_trip_date: rotadaki yerlerin açık olduğu en uygun tam gün. O güne başka yer koyma."
             if trip_day else "- Günübirlik gezi yok: day_trips boş, day_trip_date \"\".")
    L.append("- outlet_id ve outlet_date: yarım günlük outlet için en iyi seçenek ve gün; günübirlik gezi gününe koyma, o güne yarım günlük yer koy."
             if outlet and guide["outlets"] else "- Outlet yok: outlet_id ve outlet_date \"\".")
    return "\n".join(L)


def simple_choice(days: list[dict], guide: dict, trip_day: bool, outlet: bool) -> dict:
    """Gemini yokken: en bilinen yerler, her gün birbirine yakın olanlar bir arada."""
    # çevre kasabalar uzaktaki büyük şehirlerin önüne geçsin
    near = sorted(range(len(guide["day_trips"])), key=lambda i: (guide["day_trips"][i]["km"] > 75, -guide["day_trips"][i].get("fame", 0)))
    pool = [(f"s{i}", x) for i, x in enumerate(guide["sights"]) if x["fame"] >= 5 or i < 25]
    full = [d for d in days if d["full"]]
    trip_date = full[len(full) // 2]["date"].isoformat() if trip_day and full else ""
    rest = [d for d in days if d["date"].isoformat() != trip_date]
    out_date = next((d["date"].isoformat() for d in reversed(rest) if d["full"]), "") if outlet else ""
    out = []
    for d in rest:
        n = max(0, int((d["b"] - d["a"]).total_seconds() / 3600 / 1.6)) // (2 if d["date"].isoformat() == out_date else 1)
        got = []
        while pool and len(got) < n:
            if not got:
                k = 0
            else:
                last = got[-1][1]
                k = min(range(min(len(pool), 25)), key=lambda j: km((last["lat"], last["lng"]), (pool[j][1]["lat"], pool[j][1]["lng"])) - pool[j][1]["fame"] / 60)
            got.append(pool.pop(k))
        out.append({"date": d["date"].isoformat(), "theme": "", "food": "",
                    "items": [{"id": i, "name_tr": x["name"], "minutes": 60 if "useum" in x["name"] or "allery" in x["name"] else 40, "tip": ""} for i, x in got]})
    return {"days": out, "backup": [{"id": i} for i, _ in pool[:12]], "day_trip_date": trip_date,
            "day_trips": [{"id": f"t{i}", "name_tr": guide["day_trips"][i]["name"], "why": ""} for i in near[:4]],
            "outlet_id": "o0" if guide["outlets"] else "", "outlet_date": out_date}


# ------------------------------------------------------------------ takvim
def _dt(day: str, hm: str | None, default: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hm or default}")


def windows(stay: dict, transfer_in: int, transfer_out: int) -> tuple[list[dict], dict]:
    """Şehirde geçirilen günler ve her gün gezilebilecek saatler; varış/ayrılış anları."""
    arr = datetime.fromisoformat(stay["arrive"])
    dep = datetime.fromisoformat(stay["depart"])
    fa, fd = stay.get("in_mode") == "flight", stay.get("out_mode") == "flight"
    out_station = arr + timedelta(minutes=FLIGHT_EXIT if fa else TRAIN_EXIT)
    at_hotel = out_station + timedelta(minutes=transfer_in)
    ready = at_hotel + timedelta(minutes=30)
    be_there = dep - timedelta(minutes=FLIGHT_EARLY if fd else TRAIN_EARLY)
    leave = be_there - timedelta(minutes=transfer_out)
    marks = {"arrive": arr, "out_station": out_station, "at_hotel": at_hotel, "ready": ready, "be_there": be_there, "leave": leave, "depart": dep}
    days, d = [], arr.date()
    while d <= dep.date():
        a, b = datetime(d.year, d.month, d.day, *DAY_START), datetime(d.year, d.month, d.day, *DAY_END)
        if d == ready.date() or d < ready.date():
            a = max(a, ready)
        if leave - timedelta(minutes=20) < b:
            b = leave - timedelta(minutes=20)
        elif leave < datetime(d.year, d.month, d.day) + timedelta(days=1, hours=7):
            b = b.replace(hour=20, minute=0)  # sabaha karşı yola çıkılacak: erken dön
        hours = (b - a).total_seconds() / 3600
        days.append({"date": d, "a": a, "b": b, "full": hours >= 9, "usable": hours >= 1})
        d += timedelta(days=1)
    return days, marks


def path(go: dict) -> dict:
    return {k: go.get(k) for k in ("legs", "pa", "pb")}


def _key(p):
    return p.get("qid") or p["name"]


class StayPlanner:
    def __init__(self, stay: dict, finder, router, ai, today: date):
        self.stay, self.finder, self.router, self.ai = stay, finder, router, ai
        self.notes: list[str] = []

    def build(self) -> dict:
        s = self.stay
        hotel = s.get("hotel") or None
        near = (hotel["lat"], hotel["lng"]) if hotel and hotel.get("lat") else None
        n_days = (date.fromisoformat(s["depart"][:10]) - date.fromisoformat(s["arrive"][:10])).days + 1
        names = [x for x in dict.fromkeys([re.split(r"\s+[–-]\s+", s["label"])[0], s.get("city") or ""]) if x]
        guide = self.finder.guide(names, near, n_days >= 3, n_days > 3)
        self.notes += [f"Bir kaynağa ulaşılamadı ({x})" for x in guide["notes"]]
        self.centre = (guide["lat"], guide["lng"])
        self.base = near or self.centre
        self.tz = self.router.timezone(names[-1], self.centre)
        tin, tout = self._transfer(hotel, "in"), self._transfer(hotel, "out")
        days, marks = windows(s, tin["min"], tout["min"])
        usable = [d for d in days if d["usable"]]
        full = [d for d in usable if d["full"]]
        want_trip = len(full) >= 2
        want_outlet = n_days > 3
        if want_outlet and not guide["outlets"]:
            self.notes.append("60 km içinde outlet merkezi bulunamadı; o yarım gün şehre ayrıldı.")
        want_outlet = want_outlet and bool(guide["outlets"])

        model, choice = None, None
        if self.ai and usable:
            try:
                choice = self.ai.ask(prompt_for(s["label"], usable, guide, want_trip, want_outlet))
                model = self.ai.used
            except Exception as e:  # noqa: BLE001
                log.warning("gemini: %s", e)
                self.notes.append(f"{e}. Plan bilinirlik sırasına göre hazırlandı.")
        if choice is None:
            choice = simple_choice(usable, guide, want_trip, want_outlet)
        self.ids = {f"{p}{i}": x for p, l in (("s", guide["sights"]), ("t", guide["day_trips"]), ("o", guide["outlets"])) for i, x in enumerate(l)}
        self.used: set = set()
        self.pool = [self._timed(p, x) for x in choice.get("backup") or [] if (p := self._place(x.get("id"), 16))]
        by_date = {d.get("date"): d for d in choice.get("days") or []}

        full_dates = [d["date"].isoformat() for d in full]
        trip_date = trip = None
        if want_trip:
            trip_date = choice.get("day_trip_date") if choice.get("day_trip_date") in full_dates else full_dates[len(full_dates) // 2]
            ranked = choice.get("day_trips") or []
            trip = self._pick_tour(ranked, date.fromisoformat(trip_date))
            if not trip:
                # rota sefere uymadıysa önce rotadaki kasabalar tek tek denenir
                towns = [{"id": f"t{i}", "name_tr": x["name"], "why": r.get("why") or ""} for r in ranked for y in r.get("stops") or []
                         if (p := self.ids.get(y.get("id"))) for i, x in enumerate(guide["day_trips"]) if km((p["lat"], p["lng"]), (x["lat"], x["lng"])) < 4]
                towns = list({x["id"]: x for x in reversed(towns)}.values())[::-1]
                rest = [r for r in ranked if r.get("id")] or simple_choice(usable, guide, True, False)["day_trips"]
                trip = self._pick_trip(towns + rest, date.fromisoformat(trip_date))
            if not trip:
                self.notes.append("Günübirlik gidilebilecek, ulaşımı uygun bir yer bulunamadı.")
        outlet = self.ids.get(choice.get("outlet_id")) if want_outlet else None
        if want_outlet and (not outlet or outlet.get("kind") != "outlet"):
            outlet = guide["outlets"][0]
        out_date = self._outlet_date(choice.get("outlet_date"), usable, trip_date if trip else None, outlet) if outlet else None
        if outlet and not out_date:
            self.notes.append("Outlet için yarım gün ayrılamadı.")

        if trip and trip.get("row"):
            self.used |= trip["keys"]
        out_days = []
        for d in days:
            iso = d["date"].isoformat()
            c = by_date.get(iso) or {}
            row = {"date": iso, "theme": c.get("theme") or "", "food": c.get("food") or "", "items": []}
            if d["date"] == marks["arrive"].date():
                self._arrival(row, marks, tin, hotel)
            if d["usable"]:
                if trip and iso == trip_date and trip.get("row"):
                    row.update(theme=f"Günübirlik: {trip['title']}", trip=True, summary=trip["why"])
                    row["items"] += trip["row"]["items"]
                elif trip and iso == trip_date:
                    self._trip_day(row, d, trip)
                else:
                    wanted = []
                    for it in c.get("items") or []:
                        p = self._place(it.get("id"), 25)
                        if p:
                            wanted.append({**self._timed(p, it), "name_tr": it.get("name_tr") or p["name"], "tip": it.get("tip") or "",
                                           "minutes": max(10, min(int(it.get("minutes") or 45), 240))})
                    self._city_day(row, d, wanted, outlet if iso == out_date else None)
            if d["date"] == marks["leave"].date():
                self._departure(row, marks, tout, hotel)
            out_days.append(row)
        if marks["leave"].hour < 6 and marks["leave"].date() == marks["depart"].date():
            self.notes.append(f"Dönüş için gece {marks['leave']:%H:%M} gibi yola çıkman gerekiyor. O saatte toplu taşıma seyrek olabilir; önceki gün gece hatlarını ya da taksiyi kontrol et.")
        musts = None
        if model:
            try:
                musts = extras.describe(self.ai, self.finder, s["label"], out_days, self.centre, hours_of)
            except Exception as e:  # noqa: BLE001 – anlatım gelmezse saatli plan yine işe yarar
                log.warning("anlatım: %s: %s", type(e).__name__, e)
                self.notes.append("Gemini gün özetlerini ve mekan önerilerini bu kez veremedi. Biraz sonra \"Planı yenile\" ile tekrar deneyebilirsin.")
        # yoğunluk yüzünden yedek modelle ya da eksik kaynakla çıkan plan sonraki taramalarda yeniden denenir
        rough = bool(self.ai) and (not musts or "lite" in (model or "") or bool(guide["notes"]))
        return {**({"musts": musts} if musts else {}), **({"rough": True} if rough else {}), "label": s["label"], "arrive": s["arrive"], "depart": s["depart"], "hotel": hotel and hotel["name"],
                "lat": round(self.base[0], 5), "lng": round(self.base[1], 5), "wikivoyage": guide["title"], "ai": model,
                "days": out_days, "notes": self.notes}

    # ---- seçim
    @staticmethod
    def _timed(p, x) -> dict:
        """Gemini'nin verdiği süre ve saat; saat yalnızca kaynaklarda saat yoksa kullanılır."""
        return {**p, "ai_hours": (x.get("hours") or "")[:80], "minutes": max(10, min(int(x.get("minutes") or p.get("minutes") or 45), 240))}

    def _place(self, pid, max_km, local="") -> dict | None:
        if not pid:
            return None
        if pid in self.ids:
            return self.ids[pid]
        if str(pid).startswith("new:"):
            name = str(pid)[4:].strip()
            try:
                p = self.finder.resolve(name, self.centre, max_km, local) if name else None
            except PlacesError:
                p = None
            if not p:
                log.info("doğrulanamayan yer atıldı: %s", name)
                return None
            same = next((x for x in self.ids.values() if x.get("qid") and x["qid"] == p["qid"]), None)
            self.ids[pid] = same or p
            return self.ids[pid]
        return None

    def _pick_tour(self, ranked, day) -> dict | None:
        """Çevre rotası: durakları sırayla gerçek seferlerle dener, en az iki yer sığan ilk rotayı alır."""
        for r in ranked[:3]:
            stops = [{**self._timed(p, x), "name_tr": x.get("name_tr") or p["name"]}
                     for x in (r.get("stops") or [])[:7] if (p := self._place(x.get("id"), 110, x.get("local") or ""))]
            if len(stops) < 2 or max(p["km"] for p in stops) < 8:
                continue
            before, self.used = self.used, set(self.used)
            row = self._tour(stops, day)
            keys, self.used = self.used - before, before
            if row:
                return {"title": r.get("title") or stops[0]["name_tr"], "why": r.get("why") or "", "row": row, "keys": keys}
            log.info("günübirlik rota uygun değil: %s", r.get("title"))
        return None

    def _tour(self, stops, day) -> dict | None:
        mk = lambda h, m=0: datetime(day.year, day.month, day.day, h, m)
        row, st, lunch, n = {"items": []}, {"t": mk(8, 30), "pos": self.base}, False, 0
        self._breakfast(row, mk(8, 30))
        for p in stops:
            if n and not lunch and st["t"] >= mk(12, 15):
                self._meal(row, st, "Öğle yemeği", 50)
                lunch = True
            go = self.router.go(st["pos"], (p["lat"], p["lng"]), st["t"], self.tz)
            if go["min"] > (150 if not n else 100) or (go.get("est") and go["min"] > 25):
                log.info("rota durağı atlandı: %s, %s dk%s", p["name"], go["min"], " (sefer yok)" if go.get("est") else "")
                continue  # sefer bulunamadı ya da çok uzun
            if self._try(row, st, p, mk(20) - timedelta(minutes=km((p["lat"], p["lng"]), self.base) * 1.2), day, kind="sight" if n else "trip"):
                n += 1
            else:
                log.info("rota durağı sığmadı ya da kapalı: %s %s", p["name"], st["t"].strftime("%H:%M"))
        if n < 2:
            return None
        if not lunch:
            self._meal(row, st, "Öğle yemeği", 50)
        ret = self.router.go(st["pos"], self.base, st["t"], self.tz)
        back = st["t"] + timedelta(minutes=ret["min"])
        if ret.get("est") or back > mk(22):
            log.info("rota dönüşü uygun değil: %s dk, %s", ret["min"], back.strftime("%H:%M"))
            return None
        self._add(row, st["t"], back, "move", "Şehre dönüş", text=ret["how"], link=ret["link"], **path(ret))
        if back <= mk(21, 15):
            st["t"] = max(back, mk(18, 45))
            self._meal(row, st, "Akşam yemeği", 70)
        return row

    def _pick_trip(self, ranked, day) -> dict | None:
        for r in ranked[:6]:
            p = self._place(r.get("id"), 160)
            if not p or p["km"] < 10:
                continue
            go = self.router.go(self.base, (p["lat"], p["lng"]), datetime.combine(day, datetime.min.time()).replace(hour=8, minute=30), self.tz)
            if go["min"] <= 165:
                return {**p, "name_tr": r.get("name_tr") or p["name"], "why": r.get("why") or "", "go": go}
        return None

    def _outlet_date(self, want, days, trip_date, outlet):
        ok = [d["date"].isoformat() for d in days if (d["b"] - d["a"]).total_seconds() / 3600 >= 6
              and d["date"].isoformat() != trip_date and hours_of(outlet, d["date"]) != []]
        return want if want in ok else ok[-1] if ok else None

    # ---- yerleştirme
    def _add(self, row, a, b, kind, name, **kw):
        row["items"].append({"a": a.strftime("%H:%M"), "b": b.strftime("%H:%M"), "kind": kind, "name": name,
                             **{k: v for k, v in kw.items() if v not in (None, "", False)}})

    def _transfer(self, hotel, way) -> dict:
        s = self.stay
        mode = s.get("in_mode" if way == "in" else "out_mode")
        if mode == "flight":
            arr, dep = datetime.fromisoformat(s["arrive"]), datetime.fromisoformat(s["depart"])
            codes = re.findall(r"\b[A-Z]{3}\b", (s.get("in_text" if way == "in" else "out_text") or "").rsplit(",", 1)[-1])
            code = codes[-1 if way == "in" else 0] if len(codes) == 2 else None
            try:
                spots = self.finder.airport(code) if code else []
            except PlacesError:
                spots = []
            spots = [p for p in spots if km(p, self.base) < 150]
            go = None
            for pos in spots:
                r = (self.router.go(pos, self.base, arr + timedelta(minutes=FLIGHT_EXIT), self.tz) if way == "in" else
                     self.router.go(self.base, pos, dep - timedelta(minutes=FLIGHT_EARLY), self.tz, True))
                go = go or r
                known = ((hotel or {}).get("airport") or {}).get("transit")
                # Google'ın otel için verdiği süreden çok uzun rota, eksik hat verisi demektir (gece seferleri hariç)
                odd = known and r["min"] > known * 1.6 + 10 and 7 <= (arr if way == "in" else dep).hour < 23
                if not r.get("est") and r["min"] <= 180 and not odd:
                    return r
            if go:
                taxi = ((hotel or {}).get("airport") or {}).get("taxi")
                if way == "out" and taxi and (dep.hour < 9 or dep.hour >= 23):
                    return {**go, "min": taxi + 10, "how": f"Taksi, yaklaşık {taxi} dk. Bu saat için toplu taşıma seferi bulunamadı.",
                            "legs": [{"m": "taksi", "min": taxi}]}
                m = ((hotel or {}).get("airport") or {}).get("transit")
                if m:
                    return {**go, "min": m, "how": f"Toplu taşımayla yaklaşık {m} dk", "legs": [{"m": "toplu taşıma", "min": m}]}
                return go
            m = ((hotel or {}).get("airport") or {}).get("transit")
            return {"min": m or 55, "how": f"Toplu taşımayla yaklaşık {m or 55} dk" + ("" if m else " (tahmini)"), "est": not m}
        return {"min": 30, "how": "Toplu taşıma ya da yürüyerek yaklaşık 30 dk (tahmini)", "est": True}

    def _arrival(self, row, m, tin, hotel):
        fl = self.stay.get("in_mode") == "flight"
        if self.stay.get("in_mode"):
            self._add(row, m["arrive"], m["out_station"], "arrive", "İniş, pasaport ve bagaj" if fl else "Şehre varış", text=self.stay.get("in_text"))
        self._add(row, m["out_station"], m["at_hotel"], "move", "Otele geçiş" if hotel else "Şehir merkezine geçiş", text=tin["how"], link=tin.get("link"), **path(tin))
        self._add(row, m["at_hotel"], m["ready"], "hotel", (hotel or {}).get("name") or "Konaklama yeri", text="Giriş saati gelmediyse valizi bırak.")

    def _departure(self, row, m, tout, hotel):
        fl = self.stay.get("out_mode") == "flight"
        a = m["leave"] - timedelta(minutes=20)
        self._add(row, a, m["leave"], "hotel", "Otelden ayrılış" if hotel else "Dönüş hazırlığı", text="Valizi al.")
        if self.stay.get("out_mode"):
            self._add(row, m["leave"], m["be_there"], "move", "Havalimanına geçiş" if fl else "Gara geçiş", text=tout["how"] + (" Terminalini biletinden kontrol et." if fl else ""), link=tout.get("link"), **path(tout))
            self._add(row, m["be_there"], m["depart"], "depart", "Uçuş" if fl else "Kalkış", text=self.stay.get("out_text"))

    def _breakfast(self, row, before):
        a = before - timedelta(minutes=45)
        self._add(row, a, before, "meal", "Kahvaltı", text="Otelinde kahvaltı varsa orada yap.")

    def _meal(self, row, st, name, minutes, food=""):
        a = st["t"]
        st["t"] = a + timedelta(minutes=minutes)
        self._add(row, a, st["t"], "meal", name, text=food)

    def _try(self, row, st, p, end, day, minutes=None, kind="sight") -> bool:
        """p'yi şimdiki konumdan sonraya koyar; kapalıysa ya da sığmıyorsa False."""
        if _key(p) in self.used:
            return False
        hrs = known = hours_of(p, day)
        if hrs is None and p.get("ai_hours"):
            hrs = open_hours(p["ai_hours"], day)
        if hrs == []:
            return False
        go = self.router.go(st["pos"], (p["lat"], p["lng"]), st["t"], self.tz)
        a = st["t"] + timedelta(minutes=go["min"])
        dur = minutes or p.get("minutes") or 45
        if hrs:
            m0 = datetime.combine(day, datetime.min.time())
            fit = None
            for o, c in hrs:
                s0 = max(a, m0 + timedelta(minutes=o))
                room = (m0 + timedelta(minutes=c) - s0).total_seconds() / 60
                if s0 - a <= timedelta(minutes=25) and room >= min(dur, 40):
                    fit = (s0, min(dur, int(room)))
                    break
            if not fit:
                return False
            a, dur = fit
        b = a + timedelta(minutes=dur)
        if b > end:
            return False
        if go["min"] > 2:
            self._add(row, a - timedelta(minutes=go["min"]), a, "move", "", text=go["how"], link=go["link"], **path(go))
        self.used.add(_key(p))
        hours = p.get("osm_hours") or p.get("hours")
        self._add(row, a, b, kind, p.get("name_tr") or p["name"], orig=p["name"] if p.get("name_tr") and p["name_tr"] != p["name"] else None,
                  text=p.get("tip"), hours=hours, unsure=known is None and bool(hours), price=p.get("price"), url=p.get("url"), lat=round(p["lat"], 5), lng=round(p["lng"], 5))
        st["t"], st["pos"] = b, (p["lat"], p["lng"])
        return True

    def _city_day(self, row, d, wanted, outlet):
        day, end = d["date"], d["b"]
        st = {"t": d["a"], "pos": self.base}
        mk = lambda h, m=0: datetime(day.year, day.month, day.day, h, m)
        dt = mk(18) if end <= mk(20, 30) else mk(18, 45)  # sabaha karşı uçuş varsa erken yemek
        lunch, dinner = d["a"] >= mk(14, 30) or end <= mk(12, 30), end <= dt or d["a"] >= mk(20, 45)
        if d["a"] <= mk(10) and end >= mk(10, 30):
            self._breakfast(row, d["a"])
        back = 25  # akşam otele dönüş payı
        # Gemini outlet'i yer listesine de koyduysa yalnız outlet olarak işlenir
        near = lambda p: outlet and (_key(p) == _key(outlet) or ("outlet" in p["name"].lower() and km((p["lat"], p["lng"]), (outlet["lat"], outlet["lng"])) < 1))
        queue, late = [p for p in wanted if not near(p)], []
        shop_done = outlet is None
        guard = 0
        while guard < 60:
            guard += 1
            if not lunch and st["t"] >= mk(12, 30):
                self._meal(row, st, "Öğle yemeği", 50, row["food"])
                lunch = True
                continue
            if not shop_done and lunch and st["t"] >= mk(12, 30):
                shop_done = True
                if self._try(row, st, outlet, end, day, OUTLET_MIN, "outlet"):
                    continue
                self.notes.append(f"{outlet['name']} {day.day}.{day.month} gününe sığmadı.")
            if not dinner and st["t"] >= dt:
                self._meal(row, st, "Akşam yemeği", 70, "" if row["items"] and any(i["name"] == "Öğle yemeği" and i.get("text") for i in row["items"]) else row["food"])
                dinner = True
                continue
            placed = False
            while queue:
                p = queue.pop(0)
                if self._try(row, st, p, end - timedelta(minutes=back), day):
                    placed = True
                    break
                late.append(p)
            if not placed:
                near = sorted((p for p in late + self.pool if _key(p) not in self.used), key=lambda p: km(st["pos"], (p["lat"], p["lng"])))
                placed = any(self._try(row, st, p, end - timedelta(minutes=back), day) for p in near[:6] if km(st["pos"], (p["lat"], p["lng"])) < 5)
            if placed:
                continue
            nxt = [x for x, done in ((mk(12, 30), lunch), (dt, dinner)) if not done and x > st["t"] and x < end]
            if nxt:
                gap = nxt[0] - st["t"]
                if gap >= timedelta(minutes=40):
                    self._add(row, st["t"], nxt[0], "free", "Serbest zaman", text="Kahve molası ya da çevrede yürüyüş.")
                st["t"] = nxt[0]
                continue
            break
        self.pool += [p for p in late if _key(p) not in self.used]
        if row["items"] and row["items"][-1]["kind"] not in ("hotel",) and km(st["pos"], self.base) > 0.2:
            go = self.router.go(st["pos"], self.base, st["t"], self.tz)
            self._add(row, st["t"], st["t"] + timedelta(minutes=go["min"]), "move", "Otele dönüş", text=go["how"], link=go["link"], **path(go))

    def _trip_day(self, row, d, trip):
        day = d["date"]
        mk = lambda h, m=0: datetime(day.year, day.month, day.day, h, m)
        row["theme"] = f"Günübirlik: {trip['name_tr']}"
        row["trip"] = True
        go, pos = trip["go"], (trip["lat"], trip["lng"])
        st = {"t": mk(8, 30) + timedelta(minutes=go["min"]), "pos": pos}
        self._breakfast(row, mk(8, 30))
        self._add(row, mk(8, 30), st["t"], "move", f"{trip['name_tr']} yolu", text=go["how"], link=go["link"], **path(go))
        self.used.add(_key(trip))
        self._add(row, st["t"], st["t"] + timedelta(minutes=20), "trip", trip["name_tr"], text=trip["why"], url=trip.get("url"), lat=round(pos[0], 5), lng=round(pos[1], 5))
        st["t"] += timedelta(minutes=20)
        try:
            spots = self.finder.town(trip["name"], pos)
        except PlacesError:
            spots = []
        ret = self.router.go(pos, self.base, mk(17), self.tz)
        leave = max(st["t"] + timedelta(hours=3), min(mk(18), mk(20, 30) - timedelta(minutes=ret["min"])))
        lunch = False
        for p in spots + [None]:
            if not lunch and st["t"] >= mk(12, 30):
                self._meal(row, st, "Öğle yemeği", 50)
                lunch = True
            if p and km(st["pos"], (p["lat"], p["lng"])) < 6:
                self._try(row, st, {**p, "minutes": 60 if re.search("museum|castle|palace|cathedral", p["name"], re.I) else 35}, leave - timedelta(minutes=15), day)
        if leave - st["t"] > timedelta(minutes=30):
            self._add(row, st["t"], leave, "free", "Serbest gezi", text="Merkezde yürüyüş ve mola.")
        back = leave + timedelta(minutes=ret["min"])
        self._add(row, leave, back, "move", "Şehre dönüş", text=ret["how"], link=ret["link"], **path(ret))
        if back <= mk(21, 30):
            st["t"] = max(back, mk(18, 45))
            self._meal(row, st, "Akşam yemeği", 70)


# ------------------------------------------------------------------ istekler
def request_hash(req: dict) -> str:
    body = {k: req.get(k) for k in ("stays", "requested_at")}
    return hashlib.sha1(json.dumps([VERSION, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def make(req: dict, now: datetime, finder=None, router=None, ai=None) -> dict:
    finder, router = finder or PlaceFinder(), router or Router(today=now.date())
    stays = []
    for s in (req.get("stays") or [])[:8]:
        log.info("== Gezi planı: %s ==", s.get("label"))
        try:
            stays.append(StayPlanner(s, finder, router, ai, now.date()).build())
        except Exception as e:  # noqa: BLE001 – bir şehirdeki hata diğerlerini durdurmasın
            log.warning("gezi planı %s: %s: %s", s.get("label"), type(e).__name__, e)
            stays.append({"label": s.get("label"), "arrive": s.get("arrive"), "depart": s.get("depart"), "days": [],
                          "error": f"Plan hazırlanamadı: {str(e)[:160]}"})
    return {"at": now.isoformat(timespec="seconds"), "stays": stays, "ref_timetable": bool(getattr(router, "used_reference", False))}


def stage(requests_: dict, store: dict, trip_ids: set[str], now: datetime, settings: dict, limit: int = 3, **deps) -> int:
    """Yeni ya da değişmiş istekleri işler. Dönen değer: hazırlanan plan sayısı."""
    plans = store.setdefault("plans", {})
    for k in [k for k in plans if k not in trip_ids or k not in requests_]:
        del plans[k]
    ai = deps.pop("ai", None)
    key = os.environ.get("GEMINI_KEY", "").strip()
    if ai is None and key:
        ai = Gemini(key, settings.get("gemini_model") or "")
    done, began = 0, time.time()
    # hiç yapılmamış istekler, yeniden denenecek eksik planların önünde
    for tid, req in sorted(requests_.items(), key=lambda kv: (plans.get(kv[0]) or {}).get("hash") == request_hash(kv[1])):
        if time.time() - began > 600:
            break  # kalanlar bir sonraki çalışmada; tarama beklemesin
        h = request_hash(req)
        old = plans.get(tid) or {}
        if old.get("hash") != h:
            old = {}
        tries = old.get("tries", 0)
        weak = lambda p: sum(1 for s in p.get("stays") or [] if s.get("rough") or s.get("error"))
        again = bool(old and ai and weak(old) and tries < 4 and now - datetime.fromisoformat(old["at"]) > timedelta(hours=2))
        if tid not in trip_ids or (old and not again) or done >= limit:
            continue
        new = {"hash": h, "requested_at": req.get("requested_at"), "ai_ready": bool(ai), **make(req, now, ai=ai, **deps), "tries": tries + 1}
        if again and weak(new) >= weak(old):
            plans[tid] = {**old, "at": new["at"], "tries": tries + 1}
        else:
            plans[tid] = new
        done += 1
    return done
