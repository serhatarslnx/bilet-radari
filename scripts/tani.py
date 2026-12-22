"""Geçici tanı: Enuygun arama, valizli fiyat."""
import asyncio, json, time
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
async def main():
    async with streamable_http_client("https://ai.enuygun.com/mcp") as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            first = True
            for a, b, d in [("Ankara", "Budapeşte", "04.03.2027"), ("Budapeşte", "İstanbul", "09.03.2027"), ("Ankara", "Prag", "05.03.2027"), ("Prag", "Ankara", "12.03.2027"), ("Bergamo", "Ankara", "09.03.2027"), ("Budapeşte", "Ankara", "13.03.2027")]:
                for kg in ((None, 20) if first else (20,)):
                    args = {"origin": a, "destination": b, "departure_date": d, "adults": 1, "limit": 20}
                    if kg: args["checked_baggage_kg"] = kg
                    t = time.time()
                    res = await s.call_tool("flight_search", args)
                    txt = "".join(getattr(c, "text", "") for c in res.content)
                    sc = getattr(res, "structured_content", None)
                    print(">>> ##", a, b, d, "kg", kg, f"{time.time()-t:.1f}s", "err", getattr(res, "is_error", None), "len", len(txt), "sc", bool(sc))
                    body = json.dumps(sc, ensure_ascii=False) if sc else txt.replace("\n", " | ")
                    n = 14000 if first else 4500
                    for i in range(0, min(len(body), n), 4500): print(">>>  ", body[i:i+4500])
                    await asyncio.sleep(2)
                first = False
try: asyncio.run(main())
except BaseException as e:
    while getattr(e, "exceptions", None): e = e.exceptions[0]
    print(">>> HATA", type(e).__name__, str(e)[:500])
