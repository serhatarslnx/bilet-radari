"""GetYourGuide önerileri: hangi günde rehberli tur, hangi yerde aracıdan bilet anlamlı.

Gemini yalnızca ne aranacağını söyler; bağlantı GetYourGuide'ın kendi arama sayfasına gider. Tur adı, fiyatı ya da
puanı yazılmaz: bunları veren ortaklık anahtarı yok ve site taranmıyor.
"""
from __future__ import annotations

import re

from .extras import S, _arr, _obj
from .providers.base import log
from .tickets import paid

VERSION = 1
SCHEMA = _obj(
    tours=_arr(_obj(date=S, title=S, why=S, query=S)),
    tickets=_arr(_obj(id=S, query=S)),
    do=_arr(_obj(id=S, query=S)))


def prompt(stay: dict) -> tuple[str, dict, dict]:
    places, does = {}, {}
    L = [f"{stay['label']} gezi planı aşağıda. GetYourGuide'da neyin aranmaya değer olduğunu seç. title ve why Türkçe, query İngilizce olsun.", "", "PLAN:"]
    for d in stay["days"]:
        stops = [i for i in d["items"] if i["kind"] in ("sight", "trip")]
        if not stops:
            continue
        L.append(f"{d['date']} {d.get('theme') or ''}{' (toplu taşımayla günübirlik gezi)' if d.get('trip') else ''}")
        for i in stops:
            pid = f"p{len(places)}"
            places[pid] = i
            L.append(f"  {pid} | {i['a']}–{i['b']} | {i.get('orig') or i['name']} | {i.get('cost') or 'ücret bilinmiyor'}")
    L.append("DENEYİMLER:")
    for n, x in enumerate((stay.get("musts") or {}).get("do") or []):
        does[f"m{n}"] = x
        L.append(f"  m{n} | {x['name']}")
    L += ["", "KURALLAR:",
          "- tours: bütün gezi için en çok 5, bir gün için en çok 2 tur. Yalnızca turun açıkça değer kattığı durumda: toplu taşımayla yorucu günübirlik rota, rehbersiz anlaşılması zor yer, tekne turu, yemek ya da akşam turu. Planla aynı günü yaz. Gerekmeyen güne tur koyma.",
          "  title: ne tür tur (\"Tuna Dirseği rehberli günübirlik tur\" gibi, belirli bir ürün adı değil). why: kendin gezmeye göre ne kazandırır, tek cümle; planın hangi kısmının yerine geçeceğini belirt.",
          "- tickets: bilet kuyruğu uzun olan, bileti tükenen ya da rehberli girişi yaygın olan ücretli yerler. Küçük, sakin ya da ücretsiz yerleri yazma.",
          "- do: GetYourGuide'da satılan bir deneyimse kimliği ve araması; bedava ya da kendi başına yapılanları yazma.",
          "- query: şehir ya da kasaba adını da içeren 2–5 kelimelik İngilizce arama (\"Budapest Danube Bend day trip\" gibi).",
          "- Fiyat, puan ya da firma adı yazma. title ve why içinde p/m kimliklerini değil yerlerin adını kullan."]
    return "\n".join(L), places, does


def suggest(stay: dict, ai) -> int:
    text, places, does = prompt(stay)
    r = ai.ask(text, SCHEMA)
    q = lambda x: " ".join((x.get("query") or "").split())[:80]
    days = {d["date"]: d for d in stay["days"]}
    for d in stay["days"]:
        d.pop("tours", None)
    names = {**places, **does}
    clean = lambda t: re.sub(r"\b[pm]\d+\b", lambda m: names.get(m.group(0), {}).get("name", ""), (t or "")).strip()
    total = 0
    for x in r.get("tours") or []:
        d = days.get(x.get("date"))
        if d and q(x) and x.get("title") and total < 5 and len(d.get("tours") or []) < 2:
            d.setdefault("tours", []).append({"title": clean(x["title"]), "why": clean(x.get("why")), "gyg": q(x)})
            total += 1
    for src, known in ((r.get("tickets"), {k: v for k, v in places.items() if paid(v)}), (r.get("do"), does)):
        for x in src or []:
            if x.get("id") in known and q(x):
                known[x["id"]]["gyg"] = q(x)
    stay["tours_v"] = VERSION
    log.info("tur önerisi %s: %d tur, %d bilet, %d deneyim", stay["label"], total, sum("gyg" in v for v in places.values()), sum("gyg" in v for v in does.values()))
    return total


def stage(store: dict, ai) -> int:
    n = 0
    for p in (store.get("plans") or {}).values():
        for s in p.get("stays") or []:
            if ai and s.get("days") and s.get("tours_v") != VERSION:
                suggest(s, ai)
                n += 1
    return n
