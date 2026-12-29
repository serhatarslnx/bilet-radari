"""Geçici tanı: planı üret, uygulamanın kendi sayfasında haritayla görüntüle."""
import base64, json, shutil, subprocess, time, zlib, io
from datetime import datetime
from playwright.sync_api import sync_playwright
from radar import itinerary as I
s = time.time()
req = json.load(open("config/plans.json"))["plans"]["budapeste-mart"]
p = I.make(req, datetime.now()); p["requested_at"] = req["requested_at"]
print(">>> süre", round(time.time() - s), "boyut", len(json.dumps(p)), p["stays"][0].get("error"), p["stays"][0]["notes"])
mv = [i for d in p["stays"][0]["days"] for i in d["items"] if i["kind"] == "move"]
print(">>> hareket", len(mv), "çizgili", sum(any(l.get("g") for l in i.get("legs") or []) for i in mv), "tahmini", sum("tahmini" in i.get("text", "") for i in mv))
for i in (mv[0], mv[-1]): print(">>>", i["a"], i["b"], i["name"], i.get("text"))
shutil.copytree("docs", "/tmp/site"); shutil.copy("data/results.json", "/tmp/site/demo/"); shutil.copy("data/hotels.json", "/tmp/site/demo/"); shutil.copy("config/trips.json", "/tmp/site/demo/")
json.dump({"plans": {"budapeste-mart": p}}, open("/tmp/site/demo/plans.json", "w"))
sv = subprocess.Popen(["python3", "-m", "http.server", "8766", "-d", "/tmp/site"], stderr=subprocess.DEVNULL); time.sleep(1)
def out(n, b):
    e = base64.b64encode(b).decode()
    for i in range(0, len(e), 3000): print(f">>> IMG{n}", e[i:i + 3000])
with sync_playwright() as pw:
    b = pw.chromium.launch(); g = b.new_page(viewport={"width": 390, "height": 1000}, device_scale_factor=1.5, locale="tr-TR")
    g.on("pageerror", lambda e: print(">>> ERR", str(e)[:300]))
    g.goto("http://localhost:8766/#/trip/budapeste-mart"); g.wait_for_timeout(2500)
    g.click("[data-mtab=itinerary]"); g.wait_for_timeout(500); g.click('[data-pday="1"]')
    def snap(n):
        g.evaluate("document.querySelector('.pdays').scrollIntoView(); scrollBy(0,-70)"); g.wait_for_timeout(4000); out(n, g.screenshot(type="jpeg", quality=60))
    snap(1); g.click('.pstep [data-pstep="9"]'); snap(2)
    g.click('[data-pday="3"]'); snap(3); g.click('[data-pday="5"]'); g.wait_for_timeout(500); g.click('[data-pday="0"]'); g.wait_for_timeout(500); g.click('.pstep [data-pstep="0"]'); snap(4)
    print(">>> genişlik", g.evaluate("document.documentElement.scrollWidth"))
sv.kill()
