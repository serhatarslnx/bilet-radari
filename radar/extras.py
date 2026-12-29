"""Gezi planının anlatımı: gün özeti, her yer için neden/ne/ücret, yeme içme önerileri, kaçırılmaması gerekenler.

Metinleri Gemini yazar. Önerdiği mekanlar OpenStreetMap'te adıyla aranır; bulunanın konumu, saati ve sitesi
oradan gelir, bulunamayan "doğrulanamadı" diye işaretlenir. Otelin adı ve yeri Gemini'ye gönderilmez.
"""
from __future__ import annotations

import re
from datetime import date

from .places import PlacesError, km, norm
from .providers.base import log

S, A, O = {"type": "STRING"}, "ARRAY", "OBJECT"


def _obj(**p):
    return {"type": O, "properties": p, "required": list(p)}


def _arr(x):
    return {"type": A, "items": x}


VENUE = _obj(name=S, area=S, order=S, why=S, price=S)
SCHEMA = _obj(
    days=_arr(_obj(date=S, summary=S, breakfast=_arr(VENUE), lunch=_arr(VENUE), dinner=_arr(VENUE))),
    places=_arr(_obj(id=S, name_tr=S, why=S, see=S, price=S, price_eur={"type": "NUMBER"}, booking=S)),
    must_do=_arr(_obj(name=S, why=S)),
    must_eat=_arr(_obj(name=S, what=S, where=_arr(S))),
    must_drink=_arr(_obj(name=S, what=S, where=_arr(S))))
KINDS = ("sight", "trip", "outlet")
MEALS = {"Kahvaltı": "breakfast", "Öğle yemeği": "lunch", "Akşam yemeği": "dinner"}
FOOD = "restaurant|cafe|bar|pub|biergarten|fast_food|food_court|ice_cream|marketplace"
GENERIC = set("""restaurant restaurante ristorante restoran restaurace etterem vendeglo cafe caffe kaffee kavehaz kave kavarna coffee bistro bistrot bar pub
brasserie trattoria osteria pizzeria the and und et y e i a la le les el il lo der die das de du di da u v na hostinec hospoda pivovar taverna
taberna bakery konditorei cukraszda budapest praha prague wien vienna milano roma lisboa""".split())


def _mins(i):
    a, b = (int(x[:2]) * 60 + int(x[3:]) for x in (i["a"], i["b"]))
    return (b - a) % 1440


def prompt(label: str, days: list[dict]) -> tuple[str, dict]:
    ids: dict[str, dict] = {}
    L = [f"{label} için gezi planı hazır. Şimdi gezgine Türkçe anlat. Tüm metinler doğal ve akıcı Türkçe olsun.", "", "PLAN:"]
    for d in days:
        stops = [i for i in d["items"] if i["kind"] in KINDS]
        trip = any(i["kind"] == "trip" for i in stops)
        L.append(f"{d['date']} {d.get('theme') or ''}")
        prev = None
        for i in d["items"]:
            if i["name"] == "Şehre dönüş":
                prev = f"{label} şehir merkezi"
            if i["kind"] in KINDS:
                pid = f"p{len(ids)}"
                ids[pid] = i
                prev = i["name"]
                known = f" | kaynaktaki ücret: {i['price'][:120]}" if i.get("price") else ""
                L.append(f"  {pid} | {i['a']}–{i['b']} ({_mins(i)} dk) | {i.get('orig') or i['name']}{known}")
            elif i["kind"] == "meal" and i["name"] in MEALS and not (trip and i["name"] == "Kahvaltı"):
                near = prev or (stops[0].get("orig") or stops[0]["name"] if stops else label)
                L.append(f"  {MEALS[i['name']]} | {i['a']} | yakınında: {near}")
    L += ["", "İSTENENLER:",
          "- days: plandaki her gün için summary: o gün ne için nereye gidildiğini, neler görüleceğini ve günün nasıl akacağını anlatan 2–4 cümle. Gezilecek yer yoksa kısa yaz.",
          "- breakfast, lunch, dinner: o gün planda o öğün varsa, yazılan yerin yürüme mesafesinde 3'er mekan. Yoksa boş liste. Yerel, sevilen, hâlâ açık olduğundan emin olduğun gerçek mekanlar; zincir ve turist tuzağı olmasın.",
          "  Bir mekanı bütün planda yalnız bir kez öner. name: tabeladaki özgün adı, eksiz. area: semt ya da şehir. order: orada ne yenir. why: neden orası, tek cümle. price: kişi başı yaklaşık tutar, yerel para birimiyle.",
          "- places: her p kimliği için name_tr: Türkçe adı (yerleşik karşılığı yoksa anlaşılır çevirisi, özel ad korunur); why: neden gidiyoruz, 1–2 cümle; see: orada tam olarak ne göreceğiz, neye dikkat edelim, 2–3 cümle.",
          "  price: yetişkin girişi, yerel para birimiyle (\"3.000 HUF\" gibi) ya da \"Ücretsiz\"; dışarıdan geziliyorsa bunu belirt (\"Dışarısı ücretsiz, içerisi 3.000 HUF\"). Emin değilsen \"Bilinmiyor\". price_eur: planda gerekecek yetişkin girişi avro olarak, ücretsizse 0, bilinmiyorsa -1. Süresi kısa olan ya da akşam geç saatte gezilen yer dışarıdan geziliyor demektir, onlara 0 yaz. AB vatandaşı olmayan yetişkin ücretini esas al.",
          "  booking: önceden bilet gerekiyorsa tek kısa cümle, gerekmiyorsa boş.",
          "- must_do: bu şehre gelip yapmadan dönülmemesi gereken 5–7 deneyim (yalnız yer adı değil, deneyim).",
          "- must_eat: yemeden dönülmemesi gereken 5–7 yerel yemek ve tatlı; must_drink: içmeden dönülmemesi gereken 3–5 içecek, alkolsüz seçenek de olsun. what: nedir, tek cümle; domuz eti içeriyorsa belirt. where: bunu iyi yapan 1–2 gerçek mekanın özgün adı.",
          "- Uydurma mekan, saat ya da ücret yazma."]
    return "\n".join(L), ids


def words(name: str) -> set[str]:
    w = set(norm(name).split())
    return {x for x in w if x not in GENERIC and len(x) > 1} or w


def same(a: str, b: str) -> bool:
    x, y = words(a), words(b)
    return bool(x and y) and (x <= y or y <= x)


def find_venues(finder, names: list[str], centre, others: list) -> dict[str, list[dict]]:
    """Mekan adlarını OSM'de arar; ad → aynı adlı mekanlar."""
    keys = set()
    for n in names:
        w = max(words(n), key=len, default="")
        raw = next((t for t in re.split(r"[^\w]+", n) if norm(t) == w), "") if w else ""
        if len(raw) >= 3:
            keys.add("".join(c if c.isascii() and c.isalnum() else "." for c in raw))
    if not keys:
        return {}
    rx = "|".join(sorted(keys))
    spots = [(14000, centre)] + [(5000, p) for p in others]
    q = "[out:json][timeout:80];(" + "".join(
        f'nwr(around:{r},{p[0]},{p[1]})[amenity~"^({FOOD})$"][name~"{rx}",i];nwr(around:{r},{p[0]},{p[1]})[shop~"^(bakery|pastry|confectionery|coffee|deli)$"][name~"{rx}",i];'
        for r, p in spots) + ");out center tags 900;"
    try:
        els = finder.overpass(q)
    except PlacesError as e:
        log.warning("mekan doğrulama: %s", e)
        els = []
    out: dict[str, list[dict]] = {}
    for e in els:
        t, p = e.get("tags") or {}, e.get("center") or e
        if "lat" not in p or t.get("disused") or not t.get("name"):
            continue
        for n in names:
            if same(n, t["name"]):
                site = t.get("website") or t.get("contact:website") or ""
                out.setdefault(n, []).append({"lat": round(p["lat"], 5), "lng": round(p["lon"], 5), "osm_hours": t.get("opening_hours", ""),
                                              "url": site if site.startswith("http") else ""})
    # harita sunucusu yanıt vermediyse ya da ad farklı yazılmışsa tek tek ad araması
    left = [n for n in names if n not in out][:45]
    for n in left if hasattr(finder, "nominatim") else []:
        for c, r in ((centre, 14), *((p, 6) for p in others[:2])):
            p = finder.nominatim(n, n, c, r)
            if p:
                out[n] = [{k: p[k] for k in ("lat", "lng", "osm_hours", "url")}]
                break
    return out


def _near(found, pos, limit):
    best = min(found, key=lambda v: km(pos, (v["lat"], v["lng"])), default=None)
    return best if best and km(pos, (best["lat"], best["lng"])) <= limit else None


def describe(ai, finder, label: str, days: list[dict], centre, hours_of) -> dict:
    """Günleri yerinde zenginleştirir, şehir genelindeki `musts` bilgisini döndürür."""
    text, ids = prompt(label, days)
    r = ai.ask(text, SCHEMA)
    for x in r.get("places") or []:
        i = ids.get(x.get("id"))
        if not i:
            continue
        if x.get("name_tr"):
            i.setdefault("orig", i["name"])
            i["name"] = x["name_tr"]
            if i["orig"] == i["name"]:
                del i["orig"]
        for k in ("why", "see", "booking"):
            if x.get(k):
                i[k] = x[k].strip()
        if x.get("price") and not re.match(r"bilinmiyor", x["price"], re.I):
            i["cost"] = x["price"].strip()
        eur = x.get("price_eur")
        if isinstance(eur, (int, float)) and 0 <= eur < 500:
            i["eur"] = round(eur, 1)
    by = {d.get("date"): d for d in r.get("days") or []}
    sets = [(k, r.get(k) or []) for k in ("must_eat", "must_drink")]
    names = [v["name"] for d in by.values() for m in MEALS.values() for v in d.get(m) or [] if v.get("name")]
    names += [w for _, l in sets for x in l for w in x.get("where") or []]
    far = [(i["lat"], i["lng"]) for d in days for i in d["items"] if i["kind"] in KINDS and km(centre, (i["lat"], i["lng"])) > 13]
    others: list = []
    for p in far:
        if all(km(p, q) > 3 for q in others):
            others.append(p)
    found = find_venues(finder, list(dict.fromkeys(names)), centre, others[:5])
    used: set = set()
    for d in days:
        c = by.get(d["date"]) or {}
        if c.get("summary"):
            d["summary"] = c["summary"].strip()
        stops = [i for i in d["items"] if i["kind"] in KINDS]
        pos = (stops[0]["lat"], stops[0]["lng"]) if stops else centre
        trip = any(i["kind"] == "trip" for i in stops)
        for i in d["items"]:
            if i["name"] == "Şehre dönüş":
                pos = centre
            if i["kind"] in KINDS:
                pos = (i["lat"], i["lng"])
            if i["kind"] != "meal" or i["name"] not in MEALS or (trip and i["name"] == "Kahvaltı"):
                continue
            good, loose = [], []
            for v in c.get(MEALS[i["name"]]) or []:
                n = (v.get("name") or "").strip()
                if not n or norm(n) in used:
                    continue
                row = {k: v[k].strip() for k in ("name", "area", "order", "why", "price") if v.get(k)}
                hit = _near(found.get(v["name"]) or [], pos, 6)
                if not hit:
                    loose.append(row)
                    continue
                hrs = hours_of(hit, date.fromisoformat(d["date"]))
                t = int(i["a"][:2]) * 60 + int(i["a"][3:])
                if hrs is not None and not any(o <= t + 20 and c >= t + 45 for o, c in hrs):
                    continue  # o saatte kapalı
                row.update({k: x for k, x in hit.items() if x}, ok=True, walk=max(1, round(km(pos, (hit["lat"], hit["lng"])) * 1300 / 77)))
                good.append(row)
            good.sort(key=lambda v: v["walk"] > 20)
            good = [v for v in good if v["walk"] <= 30] or ([] if loose else good[:1])
            pick = (good + loose)[:3 if len(good) >= 3 else max(2, len(good))]
            used |= {norm(v["name"]) for v in pick}
            if pick:
                i["venues"] = pick
    musts = {"do": [x for x in r.get("must_do") or [] if x.get("name")]}
    for k, l in sets:
        rows = []
        for x in l:
            where = []
            for w in x.get("where") or []:
                hit = _near(found.get(w) or [], centre, 14)
                where.append({"name": w, **({"lat": hit["lat"], "lng": hit["lng"], "ok": True} if hit else {})})
            rows.append({"name": x.get("name"), "what": x.get("what"), "where": where})
        musts[k[5:]] = rows
    n = sum(1 for d in days for i in d["items"] for v in i.get("venues") or [])
    log.info("mekan: %d öneri, %d doğrulandı", n, sum(1 for d in days for i in d["items"] for v in i.get("venues") or [] if v.get("ok")))
    return musts
