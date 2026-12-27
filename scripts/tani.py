"""Geçici tanı: Scrappa Google Flights. Anahtar yazdırılmaz."""
import json, os, time
import requests
K = os.environ.get("SCRAPPA_KEY", "").strip()
print(">>> anahtar", "var" if K else "yok", "| şifreli site verisine benziyor" if K.startswith("eyJpdiI6") else "")
def clean(s): return " ".join(s.split()).replace(K, "***") if K else s
first = True
for a, b, d, extra in ([("ESB","BUD","2027-03-04",{"include_baggage":1}),("ESB","PRG","2027-05-17",{"include_baggage":1}),("ESB","PRG","2027-03-04",{}),("PRG","SAW","2027-03-09",{}),("BUD","IST","2027-03-09",{})] if K else []):
    try:
        s = time.time()
        r = requests.get("https://scrappa.co/api/flights/one-way", headers={"x-api-key": K, "Accept": "application/json"}, timeout=90,
            params={"origin": a, "destination": b, "departure_date": d, "currency": "TRY", "gl": "tr", "hl": "en", "sort_by": "cheapest", "max_stops": "one_or_fewer", **extra})
        print(">>> ##", a, b, d, r.status_code, f"{time.time()-s:.0f}s", {k: v for k, v in r.headers.items() if "limit" in k.lower() or "credit" in k.lower()})
        if not r.ok:
            print(">>>  ", clean(r.text)[:500])
            if r.status_code in (401, 402, 403, 429): break
            continue
        j = r.json(); print(">>>   anahtarlar", list(j)[:15], "meta", clean(json.dumps(j.get("search_metadata"), ensure_ascii=False))[:500])
        f = j.get("flights") or []
        if first or extra: print(">>>   HAM", clean(json.dumps(f[:1], ensure_ascii=False))[:2500]); print(">>>   DİĞER", clean(json.dumps({k: v for k, v in j.items() if k != "flights"}, ensure_ascii=False))[:1500])
        first = False
        print(">>>   n", len(f), [clean(json.dumps({k: v for k, v in x.items() if not isinstance(v, (list, dict))}, ensure_ascii=False))[:260] for x in f[:4]])
    except Exception as e: print(">>> HATA", type(e).__name__, clean(str(e))[:200])
    time.sleep(3)
