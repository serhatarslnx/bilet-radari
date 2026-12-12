"""docs/locations.json dosyasını OurAirports verisinden üretir.

Kullanım:
    git clone --depth 1 https://github.com/davidmegginson/ourairports-data /tmp/oa
    python scripts/build_locations.py /tmp/oa docs/locations.json

Çıktı biçimi (boyutu küçük tutmak için diziler):
    {"places": [[id, etiket, ülke, "IST SAW", tür(c=şehir, a=havalimanı), alt yazı, tren araması], ...]}
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# Birden çok havalimanı olan ve OurAirports'ta farklı ilçe adlarıyla geçen şehirler
METROS = {
    "IST": ("İstanbul", "TR", ["IST", "SAW"], "İstanbul"),
    "LON": ("Londra", "GB", ["LHR", "LGW", "STN", "LTN", "LCY", "SEN"], "London"),
    "PAR": ("Paris", "FR", ["CDG", "ORY", "BVA"], "Paris"),
    "MIL": ("Milano", "IT", ["MXP", "LIN", "BGY"], "Milano"),
    "ROM": ("Roma", "IT", ["FCO", "CIA"], "Roma"),
    "MOW": ("Moskova", "RU", ["SVO", "DME", "VKO"], ""),
    "STO": ("Stokholm", "SE", ["ARN", "BMA", "NYO"], "Stockholm"),
    "OSL": ("Oslo", "NO", ["OSL", "TRF", "RYG"], "Oslo"),
    "BRU": ("Brüksel", "BE", ["BRU", "CRL"], "Bruxelles"),
    "VCE": ("Venedik", "IT", ["VCE", "TSF"], "Venezia"),
    "WAW": ("Varşova", "PL", ["WAW", "WMI"], "Warszawa"),
    "TYO": ("Tokyo", "JP", ["HND", "NRT"], ""),
    "NYC": ("New York", "US", ["JFK", "EWR", "LGA"], ""),
    "WAS": ("Washington", "US", ["IAD", "DCA", "BWI"], ""),
    "CHI": ("Chicago", "US", ["ORD", "MDW"], ""),
    "DXB": ("Dubai", "AE", ["DXB", "DWC"], ""),
    "THR": ("Tahran", "IR", ["IKA", "THR"], ""),
    "SEL": ("Seul", "KR", ["ICN", "GMP"], ""),
    "SHA": ("Şanghay", "CN", ["PVG", "SHA"], ""),
    "BJS": ("Pekin", "CN", ["PEK", "PKX"], ""),
    "BKK": ("Bangkok", "TH", ["BKK", "DMK"], ""),
    "SAO": ("São Paulo", "BR", ["GRU", "CGH", "VCP"], ""),
    "BUE": ("Buenos Aires", "AR", ["EZE", "AEP"], ""),
    "OSA": ("Osaka", "JP", ["KIX", "ITM"], ""),
}

# Türkiye: il adını kullan, ama aynı ildeki uzak havalimanlarını ayrı tut
TR_OVERRIDES = {"GZP": "Alanya (Gazipaşa)", "EDO": "Edremit", "DLM": "Dalaman", "BJV": "Bodrum",
                "COV": "Çukurova (Mersin/Adana)", "NAV": "Kapadokya (Nevşehir)", "OGU": "Ordu-Giresun",
                "RZV": "Rize-Artvin"}

EXONYMS = {
    "Vienna": "Viyana", "Budapest": "Budapeşte", "Prague": "Prag", "Kraków": "Krakov", "Krakow": "Krakov",
    "Athens": "Atina", "Naples": "Napoli", "Florence": "Floransa", "Munich": "Münih", "Cologne": "Köln",
    "Nuremberg": "Nürnberg", "Zurich": "Zürih", "Zürich": "Zürih", "Geneva": "Cenevre", "Copenhagen": "Kopenhag",
    "Lisbon": "Lizbon", "Barcelona": "Barselona", "Seville": "Sevilla", "Belgrade": "Belgrad", "Sofia": "Sofya",
    "Bucharest": "Bükreş", "Sarajevo": "Saraybosna", "Skopje": "Üsküp", "Tirana": "Tiran", "Ljubljana": "Lübliyana",
    "Thessaloniki": "Selanik", "Kyiv": "Kiev", "Tbilisi": "Tiflis", "Baku": "Bakü", "Cairo": "Kahire",
    "Beirut": "Beyrut", "Jeddah": "Cidde", "Medina": "Medine", "Beijing": "Pekin", "Seoul": "Seul",
    "Edinburgh": "Edinburg", "Frankfurt am Main": "Frankfurt", "Dusseldorf": "Düsseldorf", "Tunis": "Tunus",
    "Algiers": "Cezayir", "Casablanca": "Kazablanka", "Marrakech": "Marakeş", "Singapore": "Singapur",
    "Mexico City": "Meksiko", "Moscow": "Moskova", "Warsaw": "Varşova", "Brussels": "Brüksel",
    "Stockholm": "Stokholm", "London": "Londra", "Rome": "Roma", "Milan": "Milano", "Venice": "Venedik",
    "Luqa": "Malta", "Gothenburg": "Göteborg", "Salzburg": "Salzburg", "Bratislava": "Bratislava",
    "Tallinn": "Tallinn", "Riga": "Riga", "Vilnius": "Vilnius", "Hanover": "Hannover", "Kutaisi": "Kutaisi",
    "Batumi": "Batum", "Yerevan": "Erivan", "Ashgabat": "Aşkabat", "Tashkent": "Taşkent", "Almaty": "Almatı",
    "Bishkek": "Bişkek", "Damascus": "Şam", "Baghdad": "Bağdat", "Erbil": "Erbil", "Kuwait City": "Kuveyt",
    "Riyadh": "Riyad", "Muscat": "Maskat", "Abu Dhabi": "Abu Dabi", "Manama": "Manama", "Doha": "Doha",
}

# Deutsche Bahn aramasında yerel adlar daha iyi sonuç verir
RAIL_LOCAL = {
    "Vienna": "Wien", "Prague": "Praha", "Munich": "München", "Cologne": "Köln", "Warsaw": "Warszawa",
    "Brussels": "Bruxelles", "Copenhagen": "København", "Rome": "Roma", "Milan": "Milano", "Venice": "Venezia",
    "Florence": "Firenze", "Naples": "Napoli", "Zurich": "Zürich", "Geneva": "Genève", "Belgrade": "Beograd",
    "Bucharest": "Bucuresti", "Kraków": "Kraków", "Krakow": "Kraków", "Nuremberg": "Nürnberg", "Lisbon": "Lisboa",
    "Athens": "Athina", "Thessaloniki": "Thessaloniki", "Frankfurt am Main": "Frankfurt(Main)", "Hanover": "Hannover",
    "Gothenburg": "Göteborg", "Dusseldorf": "Düsseldorf",
}


def clean_city(municipality: str) -> str:
    m = re.split(r"[,(]", municipality or "")[0].strip()
    return m


def main(src: Path, dest: Path):
    rows = list(csv.DictReader((src / "airports.csv").open(encoding="utf-8")))
    regions = {r["code"]: r["name"] for r in csv.DictReader((src / "regions.csv").open(encoding="utf-8"))}
    airports = [r for r in rows if r["scheduled_service"] == "yes" and r["iata_code"].strip()
                and r["type"] in ("large_airport", "medium_airport")]
    by_code = {r["iata_code"]: r for r in airports}
    metro_codes = {c: k for k, (_, _, codes, _) in METROS.items() for c in codes}

    groups: dict[tuple, dict] = {}
    order: dict[tuple, int] = defaultdict(int)
    for r in airports:
        code, cc = r["iata_code"], r["iso_country"]
        rank = 0 if r["type"] == "large_airport" else 1
        if code in metro_codes:
            k = metro_codes[code]
            label, cc, _, rail = METROS[k]
            gkey = (cc, "metro:" + k)
            groups.setdefault(gkey, {"id": "city:" + k, "label": label, "cc": cc, "airports": [], "rail": rail or label})
        else:
            if cc == "TR":
                label = TR_OVERRIDES.get(code) or regions.get(r["iso_region"], "").replace(" Province", "") \
                    or clean_city(r["municipality"])
                rail = label
            else:
                city = clean_city(r["municipality"]) or r["name"]
                label = EXONYMS.get(city, city)
                rail = RAIL_LOCAL.get(city, city)
            gkey = (cc, label)
            groups.setdefault(gkey, {"id": "city:" + code, "label": label, "cc": cc, "airports": [], "rail": rail})
        groups[gkey]["airports"].append(code)
        order[gkey] = min(order.get(gkey, 9), rank) if gkey in order else rank

    places = []
    for gkey, g in groups.items():
        codes = sorted(g["airports"], key=lambda c: (by_code[c]["type"] != "large_airport", c))
        if len(codes) == 1:
            sub = by_code[codes[0]]["name"]
            places.append([g["id"], g["label"], g["cc"], codes[0], "c", sub, g["rail"], order[gkey]])
        else:
            places.append([g["id"], g["label"], g["cc"], " ".join(codes), "c", "Tüm havalimanları", g["rail"], order[gkey]])
            for c in codes:
                places.append([c, f"{g['label']} – {c}", g["cc"], c, "a", by_code[c]["name"], g["rail"], 2])
    places.sort(key=lambda p: (p[2], p[7], p[1]))
    out = {"source": "OurAirports (public domain), tarifeli seferi olan büyük/orta havalimanları",
           "places": [p[:7] for p in places]}
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"{len(places)} yer yazıldı → {dest} ({dest.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
