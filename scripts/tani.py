"""Geçici tanı: Google Flights sayfası neden okunamıyor? Ham sayfa kaydedilir, ayrıştırma hatası yazdırılır."""
import os
import traceback

from fast_flights import FlightQuery, Passengers, create_query
from fast_flights.parser import parse

from radar.providers.google_flights import session_fetcher

os.makedirs("tani_out", exist_ok=True)
f = session_fetcher()
for name, o, d, dt, bags in [("esb_bud", "ESB", "BUD", "2027-03-04", 1), ("esb_bud_nobag", "ESB", "BUD", "2027-03-04", 0),
                             ("ist_bud", "IST", "BUD", "2027-03-10", 1)]:
    q = create_query(flights=[FlightQuery(date=dt, from_airport=o, to_airport=d)], trip="one-way", seat="economy",
                     passengers=Passengers(adults=1), language="en-US", currency="TRY", checked_bags=bags, carry_on_bags=0)
    html = f.fetch_html(q)
    with open(f"tani_out/{name}.html", "w", encoding="utf-8") as fh:
        fh.write(html)
    try:
        res = parse(html)
        print(f">>> {name}: OK {len(res)} uçuş, ilk fiyat {res[0].price if res else None}")
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc().strip().splitlines()
        print(f">>> {name}: HATA {type(e).__name__}: {e} | {' / '.join(x.strip() for x in tb[-4:])} | uzunluk={len(html)}")
