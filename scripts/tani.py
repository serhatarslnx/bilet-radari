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
    go("budapeste-mart"); g.click("[data-mtab=hotels]"); g.wait_for_timeout(2500)
    snap(1, "#hmap")
    g.click('[data-aline="1"]'); snap(2, "#hmap")
    g.evaluate("document.querySelectorAll('.hpin')[2].parentElement.click()"); g.wait_for_timeout(300); g.click("[data-mpick]"); g.wait_for_timeout(300)
    print(">>> seçildi", g.evaluate("[document.querySelectorAll('.hotel.picked').length, document.querySelectorAll('.hpin.mine').length]"))
    g.click("[data-mtab=itinerary]"); g.wait_for_timeout(500); g.click('[data-pday="1"]'); g.wait_for_timeout(1000)
    g.click('.pstep [data-pstep="2"]'); snap(3, ".pdays")
    go("prag-8l3q"); g.click("[data-mtab=hotels]"); g.wait_for_timeout(2000); g.click('[data-aline="3"]'); snap(4, "#hmap")
    print(">>> genişlik", g.evaluate("document.documentElement.scrollWidth"))
    g.goto("about:blank"); go("prag-budapeste-bratislava-pmxc"); g.click("[data-mtab=hotels]"); g.wait_for_timeout(1000); g.click('[data-htab="1"]'); g.wait_for_timeout(1500)
    print(">>> bratislava", g.evaluate("[document.querySelectorAll('.hpin').length, document.querySelectorAll('[data-aline]').length]"))
    g.goto("about:blank"); go("avrupa-t2qp"); g.click("[data-mtab=hotels]"); g.wait_for_timeout(1500)
    print(">>> milano", g.evaluate("[document.querySelectorAll('.hpin').length, document.querySelector('.alines')?.innerText]"))
sv.kill()
