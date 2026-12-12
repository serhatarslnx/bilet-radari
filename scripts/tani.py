"""Geçici tanı (otel): Google Hotels sayfası GitHub sunucusundan alınabiliyor mu? Ham HTML kaydedilir."""
import os

from primp import Client

os.makedirs("tani_out", exist_ok=True)
c = Client(impersonate="chrome_145", impersonate_os="macos", referer=True, cookie_store=True, timeout=60)
urls = {
    "a_plain": ("https://www.google.com/travel/search", {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "curr": "EUR"}),
    "b_dates": ("https://www.google.com/travel/search", {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "curr": "EUR",
                                                         "checkin": "2027-03-05", "checkout": "2027-03-08"}),
    "c_hotels_path": ("https://www.google.com/travel/hotels/Prague", {"hl": "en-US", "gl": "us", "curr": "EUR",
                                                                     "checkin": "2027-03-05", "checkout": "2027-03-08"}),
}
for name, (u, p) in urls.items():
    r = c.get(u, params=p)
    html = r.text
    with open(f"tani_out/{name}.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f">>> {name}: HTTP {r.status_code} url={str(r.url)[:160]} uzunluk={len(html)} "
          f"Mar5={'Mar 5' in html} '5 Mar'={'5 Mar' in html} €={'€' in html} AF_init={html.count('AF_initDataCallback')}")
