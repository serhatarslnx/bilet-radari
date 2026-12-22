"""Geçici tanı: resmi seyahat MCP sunucuları - araç listesi."""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
S = {"enuygun": "https://ai.enuygun.com/mcp", "thy": "https://mcp.turkishtechlab.com/mcp",
     "lastminute": "https://mcp.lastminute.com/mcp", "edreams": "https://mcp.edreams.com/mcp",
     "skiplagged": "https://mcp.skiplagged.com/mcp", "maqami": "https://mcp.maqami.co/mcp",
     "expedia": "https://mcp.expedia.com/mcp"}
def leaf(e):
    while getattr(e, "exceptions", None): e = e.exceptions[0]
    return f"{type(e).__name__}: {str(e)[:300]}"
async def one(n, u):
    async with streamable_http_client(u) as (r, w, *_):
        async with ClientSession(r, w) as s:
            i = await s.initialize()
            print(">>> ##", n, "OK", (getattr(i, "instructions", "") or "")[:1200].replace("\n", " | "))
            for t in (await s.list_tools()).tools:
                fl = any(k in t.name.lower() for k in ("flight", "calendar", "airport", "sk_"))
                print(">>>  TOOL", t.name, (t.description or "")[:1500 if fl else 80].replace("\n", " | "))
                if fl: print(">>>    schema", json.dumps(t.input_schema, ensure_ascii=False)[:3500])
async def main():
    for n, u in S.items():
        try: await asyncio.wait_for(one(n, u), 60)
        except BaseException as e: print(">>> ##", n, "HATA", leaf(e))
asyncio.run(main())
