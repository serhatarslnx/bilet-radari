"""Geçici tanı: Kiwi.com resmi MCP sunucusu GitHub'dan çalışıyor mu, ne döndürüyor?"""
import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    async with streamable_http_client("https://mcp.kiwi.com") as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            for t in tools.tools:
                print(">>> ARAÇ", t.name, json.dumps(getattr(t, "input_schema", None) or getattr(t, "inputSchema", None), ensure_ascii=False)[:3000])
            for args in [
                {"flyFrom": "ESB", "flyTo": "BUD", "departureDate": "04/03/2027", "departureDateFlexRange": 0,
                 "curr": "EUR", "locale": "en", "passengers": {"adults": 1}},
            ]:
                try:
                    res = await s.call_tool("search-flight", args)
                    txt = "".join(getattr(c, "text", "") for c in res.content)
                    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
                    if sc:
                        print(">>> YAPILI " + json.dumps(sc, ensure_ascii=False)[:3000])
                    print(">>> SONUÇ hata=", getattr(res, "is_error", getattr(res, "isError", None)), "uzunluk=", len(txt))
                    print(">>> " + txt[:4000].replace("\n", "\n>>> "))
                except Exception as e:  # noqa: BLE001
                    print(">>> ÇAĞRI HATASI", type(e).__name__, e)


asyncio.run(main())
