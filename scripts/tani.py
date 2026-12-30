"""Geçici tanı: otel haritası ekran görüntüleri."""
import base64, shutil, subprocess, time
from playwright.sync_api import sync_playwright
shutil.copytree("docs", "/tmp/site")
for f in ("data/results.json", "data/hotels.json", "data/transit.json", "data/plans.json", "config/trips.json"): shutil.copy(f, "/tmp/site/demo/")
sv = subprocess.Popen(["python3", "-m", "http.server", "8766", "-d", "/tmp/site"], stderr=subprocess.DEVNULL); time.sleep(1)
def out(n, b):
    e = base64.b64encode(b).decode()
    for i in range(0, len(e), 3000): print(f">>> IMG{n}", e[i:i + 3000])
with sync_playwright() as pw:
    b = pw.chromium.launch(); g = b.new_page(viewport={"width": 390, "height": 1050}, device_scale_factor=1.4, locale="tr-TR")
    g.on("pageerror", lambda e: print(">>> ERR", str(e)[:300]))
    def go(t):
        g.goto(f"http://localhost:8766/#/trip/{t}"); g.wait_for_timeout(2000)
    def snap(n, sel):
        g.evaluate(f"document.querySelector('{sel}').scrollIntoView(); scrollBy(0,-70)"); g.wait_for_timeout(3500); out(n, g.screenshot(type="jpeg", quality=60))
    def at(n, js):
        g.evaluate(js); g.wait_for_timeout(1500); out(n, g.screenshot(type="jpeg", quality=60))
    go("budapeste-mart"); g.click("[data-mtab=itinerary]"); g.wait_for_timeout(500); g.click('[data-pday="2"]'); g.wait_for_timeout(1000)
    at(1, "document.querySelector('.tix').scrollIntoView(); scrollBy(0,-90)")
    g.click('[data-pday="3"]'); g.wait_for_timeout(1000); at(2, "document.querySelector('.tix').scrollIntoView(); scrollBy(0,-90)")
    at(3, "document.querySelector('.musts').scrollIntoView(); scrollBy(0,-90)")
    print(">>> genişlik", g.evaluate("document.documentElement.scrollWidth"), g.evaluate("[...document.querySelectorAll('a')].map(a=>a.href).filter(h=>/getyourguide/.test(h))[0]"))
sv.kill()

import urllib.request, urllib.error
try:
    r = urllib.request.urlopen(urllib.request.Request("https://www.getyourguide.com/s/?q=Danube%20Bend%20day%20trip%20Budapest&date_from=2027-03-07&date_to=2027-03-07", headers={"User-Agent": "bilet-radari/1.0 (kisisel kullanim)"}), timeout=30)
    h = r.read().decode("utf8", "replace"); import re; print(">>> gyg", r.status, r.url, re.findall("<title[^>]*>(.*?)</title>", h)[:1])
except urllib.error.HTTPError as e: print(">>> gyg", e.code, e.url)
except Exception as e: print(">>> gyg", type(e).__name__)
