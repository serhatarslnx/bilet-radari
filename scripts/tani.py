"""Geçici tanı: anahtarsız adaylar."""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
def leaf(e):
    while getattr(e, "exceptions", None): e = e.exceptions[0]
    return f"{type(e).__name__}: {str(e)[:300]}"
def body(res):
    sc = getattr(res, "structured_content", None)
    return json.dumps(sc, ensure_ascii=False) if sc else "".join(getattr(c, "text", "") for c in res.content).replace("\n", " | ")
async def skip():
    async with streamable_http_client("https://mcp.skiplagged.com/mcp") as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            q = await s.call_tool("sk_faq_search", {"query": "checked baggage fees included in price"})
            print(">>> FAQ", body(q)[:1200])
            first = True
            for a, b, d in [("ESB","BUD","2027-03-04"),("BUD","IST","2027-03-09"),("ESB","PRG","2027-03-05"),("PRG","ESB","2027-03-12"),("BUD","ESB","2027-03-13")]:
                res = await s.call_tool("sk_flights_search", {"origin": a, "destination": b, "departureDate": d, "currency": "TRY", "sort": "price", "limit": 6, "includeHiddenCity": False, "includeVirtualInterlining": False})
                print(">>> SKIP", a, b, d, getattr(res, "is_error", None), body(res)[:4500 if first else 1800]); first = False
                await asyncio.sleep(2)
async def lst(u):
    async with streamable_http_client(u) as (r, w, *_):
        async with ClientSession(r, w) as s:
            i = await s.initialize()
            print(">>> OK", u, (getattr(i, "instructions", "") or "")[:500].replace("\n", " | "))
            for t in (await s.list_tools()).tools:
                print(">>>  TOOL", t.name, (t.description or "")[:350].replace("\n", " | "), json.dumps((t.input_schema or {}).get("properties", {}), ensure_ascii=False)[:900])
async def main():
    for n, c in [("skiplagged", skip())] + [(u, lst(u)) for u in ["https://doorfarer.com/mcp", "https://mcp.maqami.co/mcp", "https://mcp.maqami.co"]]:
        try: await asyncio.wait_for(c, 150)
        except BaseException as e: print(">>> HATA", n, leaf(e))
asyncio.run(main())
