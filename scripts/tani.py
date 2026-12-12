"""Geçici tanı (otel): tarih/para birimi/sayfa parametreleri ve otel detay sayfası."""
import base64
import os
import re

from primp import Client


def _v(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def f_int(f, v):
    return _v(f << 3) + _v(v)


def f_msg(f, b):
    return _v((f << 3) | 2) + _v(len(b)) + b


def date(y, m, d):
    return f_int(1, y) + f_int(2, m) + f_int(3, d)


def ts(ci, co, nights, cur="EUR", adults=None, x2=1):
    f2 = f_msg(1, f_int(1, 3)) + f_int(2, x2)
    stay = f_msg(2, f_msg(1, date(*ci)) + f_msg(2, date(*co))) + f_int(3, nights) + f_msg(6, f_int(1, adults or 1))
    f3 = f_msg(1, f_msg(3, b"")) + f_msg(2, stay)
    f5 = f_msg(1, f_msg(7, cur.encode()) + f_msg(12, f_int(1, 1)) + f_msg(3, b""))
    raw = f_int(1, 1) + f_msg(2, f2) + f_msg(3, f3) + f_msg(5, f5)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


os.makedirs("tani_out", exist_ok=True)
c = Client(impersonate="chrome_145", impersonate_os="macos", referer=True, cookie_store=True, timeout=60)
base = "https://www.google.com/travel/search"
ci, co = (2027, 3, 5), (2027, 3, 8)
variants = {
    "v1_ts": {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "ts": ts(ci, co, 3)},
    "v2_ts_a2": {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "ts": ts(ci, co, 3, adults=2)},
    "v3_ts_x2": {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "ts": ts(ci, co, 3, x2=2)},
    "v4_start20": {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "ts": ts(ci, co, 3), "start": "20"},
    "v5_qs": {"q": "hotels in Prague", "hl": "en-US", "gl": "us", "ts": ts(ci, co, 3), "qs": "CAE4AA", "ap": "MAE"},
    "v6_tr": {"q": "Prag otelleri", "hl": "tr", "gl": "tr", "ts": ts(ci, co, 3)},
}
first = None
for name, p in variants.items():
    r = c.get(base, params=p)
    h = r.text
    with open(f"tani_out/{name}.html", "w", encoding="utf-8") as f:
        f.write(h)
    m = re.search(r'"(USD|EUR|TRY)",\[\[(\d+),(\d+),(\d+)\],\[(\d+),(\d+),(\d+)\],(\d+)', h)
    if first is None:
        e = re.search(r'href="(/travel/hotels/entity/[^"?]+)', h)
        first = e.group(1) if e else None
    print(f">>> {name}: HTTP {r.status_code} len={len(h)} state={m.group(0) if m else None} "
          f"entities={len(set(re.findall(r'/travel/hotels/entity/([A-Za-z0-9_-]+)', h)))}")
if first:
    t = ts(ci, co, 3)
    for suffix in ["", "/reviews", "/prices", "/details", "/location"]:
        r = c.get("https://www.google.com" + first + suffix, params={"hl": "en-US", "gl": "us", "ts": t})
        nm = "e" + (suffix.replace("/", "_") or "_overview")
        with open(f"tani_out/{nm}.html", "w", encoding="utf-8") as f:
            f.write(r.text)
        print(f">>> {nm}: HTTP {r.status_code} len={len(r.text)}")
