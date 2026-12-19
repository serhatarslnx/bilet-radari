"""Geçici tanı: hangi Google Flights sorguları bozuk? Başlık ve veri uzunluğu yazdırılır."""
import json
import re

from fast_flights import FlightQuery, Passengers, create_query
from selectolax.lexbor import LexborHTMLParser

from radar.providers.google_flights import session_fetcher

cases = [
    ("ESB", "BUD", "2027-03-04", 1, "en-US"), ("ESB", "BUD", "2027-03-04", 0, "en-US"), ("ESB", "BUD", "2027-03-04", 1, "tr"),
    ("ESB", "BUD", "2027-01-20", 1, "en-US"), ("ESB", "IST", "2027-03-04", 1, "en-US"), ("ESB", "PRG", "2027-03-04", 1, "en-US"),
    ("SAW", "BUD", "2027-03-04", 1, "en-US"), ("IST", "BUD", "2027-03-04", 1, "en-US"), ("BUD", "IST", "2027-03-10", 1, "en-US"),
    ("BUD", "ESB", "2027-03-10", 1, "en-US"), ("PRG", "IST", "2027-03-12", 1, "en-US"), ("ESB", "AMS", "2027-03-04", 1, "en-US"),
]
for rnd in (1, 2):
    f = session_fetcher()
    for o, d, dt, bags, lang in cases:
        q = create_query(flights=[FlightQuery(date=dt, from_airport=o, to_airport=d)], trip="one-way", seat="economy",
                         passengers=Passengers(adults=1), language=lang, currency="TRY", checked_bags=bags, carry_on_bags=0)
        html = f.fetch_html(q)
        t = re.search(r"<title>(.*?)</title>", html)
        s = LexborHTMLParser(html).css_first(r"script.ds\:1")
        n = None
        if s:
            try:
                n = len(json.loads(s.text().split("data:", 1)[1].rsplit(",", 1)[0]))
            except Exception as e:  # noqa: BLE001
                n = f"err {e}"
        print(f">>> tur{rnd} {o}-{d} {dt} bag={bags} {lang}: ds1={'var' if s else 'yok'} uzunluk={n} başlık={t.group(1)[:50] if t else None} sgsync={f.sgsync_count}")
