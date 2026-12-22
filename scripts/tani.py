"""Geçici tanı: Kiwi ve Enuygun aynı anda, 20 kg valizli."""
import asyncio, json, re
import requests
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from radar.providers.kiwi import _call
L = [("ESB","BUD","Ankara","Budapeşte","04.03.2027"),("BUD","IST,SAW","Budapeşte","İstanbul","09.03.2027"),("ESB","PRG","Ankara","Prag","05.03.2027"),
     ("PRG","ESB","Prag","Ankara","12.03.2027"),("BGY,MXP,LIN","ESB","Milano","Ankara","09.03.2027"),("BUD","ESB","Budapeşte","Ankara","13.03.2027"),("ESB","PRG","Ankara","Prag","17.05.2027")]
num = lambda s: float(re.sub(r"[^\d,]", "", s).replace(",", ".")) if s else None
async def main():
    async with streamable_http_client("https://ai.enuygun.com/mcp") as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            for a, b, ca, cb, d in L:
                print(">>> ##", a, b, d)
                K, E = {}, {}
                try:
                    k = await _call({"flyFrom": a, "flyTo": b, "departureDate": d.replace(".", "/"), "adults": 1, "currency": "TRY", "locale": "en", "sort": "price", "allow_self_transfer": False, "max_sector_stopovers": 1, "adults_hold_bags": [1]})
                    for i in k["itineraries"]:
                        K.setdefault(" ".join(x["flightNumber"] for x in i["outbound"]["segments"]), round(i["price"]))
                except BaseException as e: print(">>>  kiwi HATA", type(e).__name__)
                res = await s.call_tool("flight_search", {"origin": ca, "destination": cb, "departure_date": d, "adults": 1, "limit": 20, "checked_baggage_kg": 20})
                j = json.loads("".join(getattr(c, "text", "") for c in res.content))
                if not j.get("success"): print(">>>  enuygun HATA", str(j)[:500]); continue
                for f in j["data"]["flights"]["departure"]:
                    bf = f.get("baggage_fare")
                    p = num(bf["price"]) if bf else (num(f["price"]) if "no checked" not in f["baggage"] else None)
                    if p: E.setdefault(f["flight_numbers"], (p, num(f["price"]), f["airline"]))
                print(">>>  toplam", j["data"]["total_count"], "aranan", j["data"]["search_params"]["origin"], j["data"]["search_params"]["destination"])
                print(">>>  KIWI en ucuz", sorted(K.items(), key=lambda x: x[1])[:4])
                print(">>>  ENUY en ucuz", sorted(E.items(), key=lambda x: x[1][0])[:4])
                print(">>>  ORTAK", [(f, K[f], E[f][0]) for f in K if f in E])
                await asyncio.sleep(3)
try: asyncio.run(main())
except BaseException as e:
    while getattr(e, "exceptions", None): e = e.exceptions[0]
    print(">>> HATA", type(e).__name__, str(e)[:400])
H = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "bilet-radari"}
for u in ["https://mcp.turkishtechlab.com/mcp", "https://mcp.lastminute.com/mcp"]:
    try:
        r = requests.post(u, headers=H, timeout=30, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bilet-radari", "version": "1"}}})
        print(">>> RAW", u, r.status_code, r.headers.get("www-authenticate"), " ".join(r.text.split())[:500])
    except Exception as e: print(">>> RAW", u, type(e).__name__)
