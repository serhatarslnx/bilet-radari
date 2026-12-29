"""Gezi planı için yer bilgisi – hiçbir şehir önceden tanımlı değildir, hepsi istek anında aranır.

  * Wikidata   : şehri bulur, konumunu ve yerlerin bilinirliğini (kaç dilde maddesi var) verir.
  * Wikivoyage : görülecek yerler, açılış saatleri, ücret notları, günübirlik geziler (CC BY-SA).
  * OpenStreetMap (Overpass): outlet merkezleri ve makine tarafından okunabilir açılış saatleri.

Bütün kaynaklar ücretsizdir ve anahtar istemez.
"""
from __future__ import annotations

import math
import re
import time
import unicodedata

import requests

from .providers.base import log

UA = "bilet-radari/1.0 (kisisel kullanim; https://github.com/serhatarslnx/bilet-radari)"
WD = "https://www.wikidata.org/w/api.php"
WV = "https://en.wikivoyage.org/w/api.php"
OVERPASS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter")
LISTING = re.compile(r"\{\{\s*(see|do|buy|listing)\s*\|", re.I)


class PlacesError(RuntimeError):
    pass


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower().replace("ı", "i"))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def _balanced(text: str, start: int) -> int:
    """start'taki "{{" için eşleşen "}}" sonrası konum."""
    depth, i = 0, start
    while i < len(text) - 1:
        two = text[i:i + 2]
        if two == "{{":
            depth += 1
            i += 2
        elif two == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return i
        else:
            i += 1
    return len(text)


def _params(body: str) -> dict:
    parts, depth, cur, i = [], 0, "", 0
    while i < len(body):
        two = body[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            cur += two
            i += 2
        elif two in ("}}", "]]"):
            depth -= 1
            cur += two
            i += 2
        elif body[i] == "|" and depth <= 0:
            parts.append(cur)
            cur = ""
            i += 1
        else:
            cur += body[i]
            i += 1
    parts.append(cur)
    out = {}
    for p in parts:
        k, eq, v = p.partition("=")
        if eq:
            out[k.strip().lower()] = v.strip()
    return out


def clean(t: str) -> str:
    t = re.sub(r"<ref.*?</ref>|<!--.*?-->|<[^>]+>", "", t or "", flags=re.S)
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", t)
    t = re.sub(r"\{\{\s*(?:station|rint|lang)[^{}|]*\|([^{}|]*)[^{}]*\}\}", r"\1", t, flags=re.I)
    t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    return re.sub(r"\s+", " ", t.replace("'''", "").replace("''", "")).strip()


def parse_listings(text: str) -> list[dict]:
    out = []
    for m in LISTING.finditer(text):
        p = _params(text[m.end():_balanced(text, m.start()) - 2])
        name = clean(p.get("name", ""))
        try:
            lat, lng = float(p.get("lat", "")), float(p.get("long", ""))
        except ValueError:
            continue
        if not name:
            continue
        out.append({"kind": m.group(1).lower(), "name": name, "lat": lat, "lng": lng,
                    "hours": clean(p.get("hours", ""))[:160], "price": price if re.search(r"\d|free", price := clean(p.get("price", ""))[:120], re.I) and "; f" not in price else "",
                    "url": p.get("url", "") if p.get("url", "").startswith("http") else "",
                    "qid": p.get("wikidata", "") if re.fullmatch(r"Q\d+", p.get("wikidata", "")) else "",
                    "about": clean(p.get("content", ""))[:260]})
    return out


def section(text: str, *titles: str) -> str:
    for t in titles:
        m = re.search(rf"^==\s*{t}\s*==\s*$", text, re.M | re.I)
        if m:
            rest = text[m.end():]
            e = re.search(r"^==[^=].*==\s*$", rest, re.M)
            return rest[:e.start()] if e else rest
    return ""


def go_next(text: str) -> list[str]:
    """"Go next" bölümündeki maddelerin ilk bağlantıları (günübirlik gezi adayları)."""
    out = []
    for line in section(text, "Go next", "Nearby").splitlines():
        if line.lstrip().startswith(("*", "{{")):
            m = re.search(r"\[\[([^\]|#:]+)", line)
            if m and m.group(1).strip() not in out:
                out.append(m.group(1).strip())
    if len(out) < 3:  # madde yerine düz yazıyla anlatılmışsa bölümdeki bütün bağlantılar
        for m in re.finditer(r"\[\[([^\]|#:]+)", section(text, "Go next", "Nearby")):
            if m.group(1).strip() not in out:
                out.append(m.group(1).strip())
    return out


class PlaceFinder:
    def __init__(self, delay: float = 0.6):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.delay = delay

    def _json(self, url: str, params: dict, post: bool = False, timeout: int = 40, tries: int = 3):
        last = ""
        for i in range(tries):
            time.sleep(self.delay * (1 + 4 * i))
            try:
                r = self.s.post(url, data=params, timeout=timeout) if post else self.s.get(url, params=params, timeout=timeout)
                if r.ok:
                    return r.json()
                last = f"HTTP {r.status_code}"
                if r.status_code not in (429, 500, 502, 503, 504):
                    break
            except (requests.RequestException, ValueError) as e:
                last = type(e).__name__
        raise PlacesError(f"{url.split('/')[2]}: {last}")

    def entities(self, ids: list[str], props: str = "sitelinks") -> dict:
        out = {}
        ids = [i for i in dict.fromkeys(ids) if i]
        for i in range(0, len(ids), 50):
            out.update(self._json(WD, {"action": "wbgetentities", "format": "json", "ids": "|".join(ids[i:i + 50]),
                                       "props": props, "languages": "tr|en"}).get("entities") or {})
        return out

    def city(self, names: list[str], near: tuple[float, float] | None = None) -> dict:
        """Şehri bulur: {qid, title (Wikivoyage), lat, lng}. near: otel gibi bilinen bir nokta."""
        best = None
        for lang, n in [("tr", names[0])] + [("en", x) for x in names]:
            hits = self._json(WD, {"action": "wbsearchentities", "format": "json", "search": n, "language": lang,
                                   "type": "item", "limit": 7}).get("search") or []
            ents = self.entities([h["id"] for h in hits], "sitelinks|claims")
            for q, e in ents.items():
                links = e.get("sitelinks") or {}
                try:
                    c = e["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]
                    pos = (c["latitude"], c["longitude"])
                except (KeyError, IndexError):
                    continue
                if near and km(near, pos) > 60:
                    continue
                key = ("enwikivoyage" in links, len(links))
                if best is None or key > best[0]:
                    best = (key, {"qid": q, "title": (links.get("enwikivoyage") or {}).get("title"),
                                  "lat": pos[0], "lng": pos[1]})
            if best and best[0][0]:
                break
        if not best:
            raise PlacesError(f"{names[0]} bulunamadı")
        return best[1]

    def airport(self, code: str) -> list[tuple[float, float]]:
        """Havalimanının yolcu terminalleri (büyükten küçüğe), sonra merkez noktası.

        Wikidata'daki nokta çoğu zaman pistlerin ortasıdır ve oradan durağa yürünemez."""
        hits = self._json(WD, {"action": "query", "list": "search", "srsearch": f"haswbstatement:P238={code}", "format": "json"})
        ids = [x["title"] for x in (hits.get("query") or {}).get("search") or []][:3]
        centre = None
        for e in self.entities(ids, "claims").values() if ids else []:
            now = [x for x in (e.get("claims") or {}).get("P238") or [] if x.get("rank") != "deprecated" and "P582" not in (x.get("qualifiers") or {})
                   and ((x.get("mainsnak") or {}).get("datavalue") or {}).get("value") == code]
            if not now or "P3999" in e["claims"] or "P576" in e["claims"]:
                continue  # kod artık başka havalimanında ya da havalimanı kapanmış
            try:
                c = e["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]
                centre = (c["latitude"], c["longitude"])
                break
            except (KeyError, IndexError):
                continue
        if not centre:
            return []
        try:
            els = self.overpass(f"[out:json][timeout:40];(nwr(around:5000,{centre[0]},{centre[1]})[aeroway=terminal];"
                                f"node(around:5000,{centre[0]},{centre[1]})[aeroway=gate];);out tags center 600;")
        except PlacesError as e:
            log.warning("terminal: %s", e)
            return [centre]
        terms, gates = [], []
        for e in els:
            t, q = e.get("tags") or {}, e.get("center") or e
            if "lat" not in q:
                continue
            if t.get("aeroway") == "gate":
                gates.append((q["lat"], q["lon"]))
            elif not (re.search(r"cargo|general aviation|private|vip", str(t), re.I) or t.get("disused") or t.get("access") == "private"):
                terms.append((q["lat"], q["lon"]))
        # kapanmış terminaller haritada durabiliyor: biniş kapısı olmayan terminal kullanılmıyor sayılır
        live = sorted(((sum(km(p, g) < 0.7 for g in gates), p) for p in terms), reverse=True)
        live = [p for n, p in live if n >= 3][:2]
        return live or (terms if len(terms) == 1 else [centre])

    def pages(self, titles: list[str]) -> dict:
        out = {}
        for i in range(0, len(titles), 20):
            j = self._json(WV, {"action": "query", "format": "json", "formatversion": 2, "prop": "revisions",
                                "rvprop": "content", "rvslots": "main", "redirects": 1, "titles": "|".join(titles[i:i + 20])})
            for p in (j.get("query") or {}).get("pages") or []:
                if p.get("revisions"):
                    out[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
        return out

    def overpass(self, q: str) -> list[dict]:
        err = None
        for url in OVERPASS:
            try:
                return self._json(url, {"data": q}, post=True, timeout=90, tries=2).get("elements") or []
            except PlacesError as e:
                err = e
        raise err

    def guide(self, names: list[str], near: tuple[float, float] | None = None, want_day_trip: bool = True,
              want_outlet: bool = True) -> dict:
        c = self.city(names, near)
        centre = (c["lat"], c["lng"])
        notes, text, sights = [], "", []
        if c["title"]:
            text = self.pages([c["title"]]).get(c["title"], "")
            subs = list(dict.fromkeys(re.findall(rf"\[\[({re.escape(c['title'])}/[^\]|#]+)", text)))[:30]
            pages = [text] + list(self.pages(subs).values() if subs else [])
            for p in pages:
                sights += parse_listings(p)
        if sum(x["kind"] == "see" for x in sights) < 12:
            sights += self._osm_sights(centre, notes)
        # tekrarları at, merkeze uzak olanları şehir içi listesine alma
        uniq: dict[str, dict] = {}
        for x in sights:
            x["km"] = round(km(centre, (x["lat"], x["lng"])), 1)
            if x["km"] <= 16:
                k = x["qid"] or norm(x["name"])
                if k not in uniq or len(x["about"]) + len(x["hours"]) > len(uniq[k]["about"]) + len(uniq[k]["hours"]):
                    uniq[k] = x
        items = list(uniq.values())
        self._link_famous(items, centre, notes)
        ents = self.entities([x["qid"] for x in items])
        for x in items:
            x["fame"] = len((ents.get(x["qid"]) or {}).get("sitelinks") or {}) if x["qid"] else 0
        see = sorted((x for x in items if x["kind"] in ("see", "do")), key=lambda x: -x["fame"])[:60]
        out = {**c, "sights": see, "day_trips": [], "outlets": [], "notes": notes}
        if want_day_trip:
            out["day_trips"] = self._day_trips(text, centre)
        if want_outlet:
            out["outlets"] = self._outlets(centre, items, notes)
        return out

    def resolve(self, name: str, centre: tuple[float, float], max_km: float, local: str = "") -> dict | None:
        """Adı verilen yeri arar; şehre uzaklığı uymuyorsa yok sayar (uydurma yerlere karşı).

        Sıra: Wikidata ad araması, OpenStreetMap (Nominatim, yerel adıyla), Wikidata tam metin araması."""
        hits = self._json(WD, {"action": "wbsearchentities", "format": "json", "search": name, "language": "en",
                               "type": "item", "limit": 6}).get("search") or []
        best = self._best([h["id"] for h in hits], name, centre, max_km)
        if best:
            return best
        for q in dict.fromkeys(x for x in (local, local.split(",")[0], name) if x):
            p = self.nominatim(q, name, centre, max_km)
            if p:
                return p
        hits = (self._json(WD, {"action": "query", "list": "search", "srsearch": name, "srlimit": 8, "format": "json"}).get("query") or {}).get("search") or []
        return self._best([h["title"] for h in hits], name, centre, max_km)

    def nominatim(self, q, name, centre, max_km) -> dict | None:
        dla = max_km / 111
        dlo = dla / max(0.2, math.cos(math.radians(centre[0])))
        time.sleep(1.1)  # kullanım kuralı: saniyede en çok bir istek
        try:
            hits = self._json("https://nominatim.openstreetmap.org/search", {
                "q": q, "format": "jsonv2", "limit": 5, "extratags": 1, "bounded": 1,
                "viewbox": f"{centre[1] - dlo},{centre[0] + dla},{centre[1] + dlo},{centre[0] - dla}"}, tries=1)
        except PlacesError as e:
            log.warning("yer arama: %s", e)
            return None
        ok = [h for h in hits if h.get("category") in ("tourism", "historic", "amenity", "leisure", "natural", "building", "place", "man_made", "waterway", "boundary", "shop", "landuse")
              or h.get("type") in ("pedestrian", "square", "footway")]
        for h in sorted(ok, key=lambda h: -float(h.get("importance") or 0)):
            pos, t = (float(h["lat"]), float(h["lon"])), h.get("extratags") or {}
            if km(centre, pos) <= max_km:
                site = t.get("website") or ""
                return {"kind": "see", "name": name, "title": h.get("name"), "qid": t.get("wikidata", "").split(";")[0], "lat": pos[0], "lng": pos[1], "km": round(km(centre, pos), 1),
                        "fame": 0, "hours": "", "osm_hours": t.get("opening_hours", ""), "price": "", "url": site if site.startswith("http") else "", "about": ""}
        return None

    def _best(self, ids, name, centre, max_km) -> dict | None:
        ents = self.entities(ids, "sitelinks|claims|labels") if ids else {}
        best = None
        for q, e in ents.items():
            try:
                c = e["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]
            except (KeyError, IndexError):
                continue
            d = km(centre, (c["latitude"], c["longitude"]))
            fame = len(e.get("sitelinks") or {})
            if d <= max_km and (best is None or fame > best["fame"]):
                try:
                    url = e["claims"]["P856"][0]["mainsnak"]["datavalue"]["value"]
                except (KeyError, IndexError):
                    url = ""
                best = {"kind": "see", "name": ((e.get("labels") or {}).get("en") or {}).get("value") or name, "qid": q,
                        "lat": c["latitude"], "lng": c["longitude"], "km": round(d, 1), "fame": fame,
                        "hours": "", "price": "", "url": url, "about": ""}
        return best

    def _link_famous(self, items, centre, notes):
        """Wikivoyage'da Wikidata bağlantısı olmayan ünlü yerleri konum ve adla eşleştirir."""
        todo = [x for x in items if not x["qid"] and x["kind"] == "see"]
        if not todo:
            return
        q = (f'SELECT ?i ?l ?lat ?lon WHERE {{ SERVICE wikibase:around {{ ?i wdt:P625 ?c . bd:serviceParam wikibase:center '
             f'"Point({centre[1]} {centre[0]})"^^geo:wktLiteral ; wikibase:radius "10" . }} ?i wikibase:sitelinks ?n . FILTER(?n > 14) '
             '?i p:P625/psv:P625 [ wikibase:geoLatitude ?lat ; wikibase:geoLongitude ?lon ] . ?i rdfs:label ?l . FILTER(LANG(?l) = "en") }')
        try:
            rows = self._json("https://query.wikidata.org/sparql", {"query": q, "format": "json"}, timeout=60, tries=2)["results"]["bindings"]
        except (PlacesError, KeyError) as e:
            log.warning("wikidata eşleştirme: %s", e)
            return
        skip = {"the", "of", "budapest", "and", "museum", "church"}
        famous = [(r["i"]["value"].rsplit("/", 1)[-1], set(norm(r["l"]["value"]).split()) - skip,
                   (float(r["lat"]["value"]), float(r["lon"]["value"]))) for r in rows]
        for x in todo:
            words = set(norm(x["name"]).split()) - skip
            near = [(km((x["lat"], x["lng"]), pos), q) for q, w, pos in famous if words & w]
            if near and min(near)[0] < 0.3:
                x["qid"] = min(near)[1]

    def _osm_sights(self, centre, notes) -> list[dict]:
        q = (f'[out:json][timeout:60];(nwr(around:9000,{centre[0]},{centre[1]})[wikidata][tourism~"^(attraction|museum|viewpoint|gallery|zoo|aquarium)$"];'
             f'nwr(around:9000,{centre[0]},{centre[1]})[wikidata][historic~"^(castle|palace|monument|fort|church|archaeological_site)$"];);out center tags 400;')
        try:
            els = self.overpass(q)
        except PlacesError as e:
            notes.append(str(e))
            return []
        out = []
        for e in els:
            t = e.get("tags") or {}
            p = e.get("center") or e
            if t.get("name") and "lat" in p:
                out.append({"kind": "see", "name": t.get("name:tr") or t.get("name:en") or t["name"], "lat": p["lat"], "lng": p["lon"],
                            "hours": "", "osm_hours": t.get("opening_hours", ""), "price": "", "url": t.get("website", ""),
                            "qid": t.get("wikidata", "").split(";")[0], "about": ""})
        return out

    def _day_trips(self, text, centre) -> list[dict]:
        titles = go_next(text)[:40]
        if not titles:
            return []
        j = self._json(WV, {"action": "query", "format": "json", "formatversion": 2, "prop": "coordinates|pageprops|extracts",
                            "exintro": 1, "explaintext": 1, "exsentences": 2, "exlimit": 20, "colimit": "max", "redirects": 1,
                            "titles": "|".join(titles)})
        out = []
        for p in (j.get("query") or {}).get("pages") or []:
            co = (p.get("coordinates") or [None])[0]
            if not co:
                continue
            d = km(centre, (co["lat"], co["lon"]))
            if 12 <= d <= 130:
                out.append({"kind": "day_trip", "name": p["title"], "lat": co["lat"], "lng": co["lon"], "km": round(d, 1),
                            "qid": (p.get("pageprops") or {}).get("wikibase_item", ""), "about": (p.get("extract") or "")[:260],
                            "hours": "", "price": "", "url": "https://en.wikivoyage.org/wiki/" + p["title"].replace(" ", "_")})
        ents = self.entities([x["qid"] for x in out])
        for x in out:
            x["fame"] = len((ents.get(x["qid"]) or {}).get("sitelinks") or {})
        return sorted(out, key=lambda x: -x["fame"])[:14]

    def town(self, title: str, pos: tuple[float, float]) -> list[dict]:
        """Günübirlik gidilen yerdeki görülecek noktalar, yakın olandan başlayan yürüyüş sırasıyla."""
        text = next(iter(self.pages([title]).values()), "")
        subs = list(dict.fromkeys(re.findall(rf"\[\[({re.escape(title)}/[^\]|#]+)", text)))[:20]
        text += "\n".join(self.pages(subs).values()) if subs else ""
        items = [x for x in parse_listings(text) if x["kind"] == "see" and km(pos, (x["lat"], x["lng"])) < 8]
        ents = self.entities([x["qid"] for x in items])
        for x in items:
            x["fame"] = len((ents.get(x["qid"]) or {}).get("sitelinks") or {}) if x["qid"] else 0
        items = sorted(items, key=lambda x: -x["fame"])[:7]
        out = []
        while items:
            x = min(items, key=lambda i: km(pos, (i["lat"], i["lng"])))
            items.remove(x)
            out.append(x)
            pos = (x["lat"], x["lng"])
        return out

    def _outlets(self, centre, items, notes) -> list[dict]:
        out = [dict(x, kind="outlet", shop="mall") for x in items if x["kind"] == "buy" and "outlet" in x["name"].lower()
               and re.search(r"outlet (cent|mall|village|park)|brand|factory", x["about"].lower())]
        q = (f'[out:json][timeout:60];nwr(around:60000,{centre[0]},{centre[1]})[name~"outlet",i][shop~"^(mall|department_store|outlet)$"];'
             'out center tags 40;')
        try:
            for e in self.overpass(q):
                t, p = e.get("tags") or {}, e.get("center") or e
                if "lat" in p:
                    out.append({"kind": "outlet", "name": t["name"], "lat": p["lat"], "lng": p["lon"], "hours": "", "price": "",
                                "osm_hours": t.get("opening_hours", ""), "url": t.get("website") or t.get("contact:website") or "",
                                "qid": t.get("wikidata", ""), "about": "", "shop": t.get("shop")})
        except PlacesError as e:
            p = self.nominatim("outlet", "Outlet", centre, 60) or self.nominatim("outlet center", "Outlet", centre, 60)
            if p:
                out.append({**p, "kind": "outlet", "name": p.get("title") or "Outlet", "shop": "mall"})
            else:
                notes.append(f"Outlet araması: {e}")
        for x in out:
            x["km"] = round(km(centre, (x["lat"], x["lng"])), 1)
        keep: list[dict] = []
        for x in sorted(out, key=lambda x: (x.get("shop") == "department_store", x["km"])):
            small = x.get("shop") == "department_store" and x["km"] < 6  # şehir içindeki tek marka mağazası
            if not small and all(km((x["lat"], x["lng"]), (y["lat"], y["lng"])) > 0.8 for y in keep):
                keep.append(x)
        return keep[:6]
