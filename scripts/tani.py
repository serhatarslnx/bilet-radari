"""Geçici tanı: gerçek otel araması (Prag)."""
import json
import logging
import os
import time
from datetime import date

from radar.hotels import HotelSearch

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
os.makedirs("tani_out", exist_ok=True)
t0 = time.time()
hs = HotelSearch({"hotels": {}})
res = hs.search("Praha", date(2027, 3, 9), date(2027, 3, 13), 1, alt_names=("Prag",))
print(f">>> süre={time.time() - t0:.0f}s istek={hs.requests} durum={res['status']} havuz={res.get('pool')} "
      f"uygun={res.get('eligible')} bakılan={res.get('checked')} elenen={res.get('rejected')} sınır={res.get('limit_eur')}")
for h in res["hotels"]:
    st = h["station"] or {}
    print(f">>> {h['price']:7.2f} oda={h['price_room_only']} kahv={h['price_breakfast']} {h['score']} {h['name'][:30]} | "
          f"{st.get('name')} {st.get('type')} {st.get('walk')}dk | hav={h['airport']} | banyo={h['private_bath']}")
with open("tani_out/praha.json", "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=1)
