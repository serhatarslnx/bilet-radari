"""Geçici tanı: Google Flights adres/parmak izi varyantları."""
import json
import os
import re

from fast_flights import FlightQuery, Passengers, create_query
from primp import Client
from selectolax.lexbor import LexborHTMLParser

os.makedirs("tani_out", exist_ok=True)
q = create_query(flights=[FlightQuery(date="2027-03-04", from_airport="IST", to_airport="BUD")], trip="one-way",
                 seat="economy", passengers=Passengers(adults=1), language="en-US", currency="TRY", checked_bags=1,
                 carry_on_bags=0)
p = q.params()
V = {
    "A_flights": ("https://www.google.com/travel/flights", p, "chrome_145"),
    "B_search": ("https://www.google.com/travel/flights/search", p, "chrome_145"),
    "C_search_tfu": ("https://www.google.com/travel/flights/search", {**p, "tfu": "EgYIABAAGAA"}, "chrome_145"),
    "D_gl": ("https://www.google.com/travel/flights/search", {**p, "gl": "TR"}, "chrome_145"),
    "E_safari": ("https://www.google.com/travel/flights/search", p, "safari_18.5"),
    "F_firefox": ("https://www.google.com/travel/flights/search", p, "firefox_139"),
    "G_q": ("https://www.google.com/travel/flights", {"q": "Flights to BUD from IST on 2027-03-04 one way", "hl": "en-US", "curr": "TRY"}, "chrome_145"),
}
for rnd in (1, 2):
    for name, (url, params, imp) in V.items():
        try:
            c = Client(impersonate=imp, impersonate_os="macos", referer=True, cookie_store=True, timeout=60)
        except Exception as e:  # noqa: BLE001
            print(f">>> {name}: istemci yok {e}")
            continue
        r = c.get(url, params=params)
        h = r.text
        t = re.search(r"<title>(.*?)</title>", h)
        s = LexborHTMLParser(h).css_first(r"script.ds\:1")
        n = None
        if s:
            try:
                n = len(json.loads(s.text().split("data:", 1)[1].rsplit(",", 1)[0]))
            except Exception as e:  # noqa: BLE001
                n = f"err {e}"
        keys = re.findall(r"AF_initDataCallback\(\{key: '([^']+)'", h)
        print(f">>> tur{rnd} {name}: HTTP {r.status_code} son={str(r.url)[:90]} ds1uz={n} anahtarlar={keys} başlık={t.group(1)[:40] if t else None} boy={len(h)}")
        if rnd == 1:
            with open(f"tani_out/{name}.html", "w", encoding="utf-8") as fh:
                fh.write(h)
