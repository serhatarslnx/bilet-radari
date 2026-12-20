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
                sch = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}
                for k, v in (sch.get("properties") or {}).items():
                    print(">>> PARAM", t.name, k, "|", json.dumps({x: v.get(x) for x in ("type", "default", "enum", "minimum", "maximum")}, ensure_ascii=False), "|", (v.get("description") or "")[:300])
                print(">>> ZORUNLU", sch.get("required"))
                print(">>> ACIKLAMA", (getattr(t, "description", "") or "")[:1500].replace("\n", " "))
            for args in [
                {"flyFrom": "ESB", "flyTo": "BUD", "departureDate": "01/03/2027", "departureDateTo": "31/03/2027", "currency": "EUR"},
                {"flyFrom": "BUD", "flyTo": "IST", "departureDate": "08/03/2027", "departureDateFlexDays": 2, "currency": "TRY"},
            ]:
                try:
                    res = await s.call_tool("search-flight", args)
                    txt = "".join(getattr(c, "text", "") for c in res.content)
                    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
                    if sc:
                        its = sc.get("itineraries") or []
                        print(">>> SORGU", sc.get("query"), "sonuç", len(its), "anahtarlar", list(sc.keys()))
                        for it in its:
                            o = it.get("outbound") or {}
                            segs = o.get("segments") or []
                            print(">>>   ", it.get("price"), sc.get("currency"), o.get("departureTime"), "→", o.get("arrivalTime"), "aktarma", o.get("stops"),
                                  "/".join(f"{x.get('carrierName')} {x.get('flightNumber')}" for x in segs), "bagaj", it.get("baggage"))
                    print(">>> SONUÇ hata=", getattr(res, "is_error", getattr(res, "isError", None)), "uzunluk=", len(txt))

                except Exception as e:  # noqa: BLE001
                    print(">>> ÇAĞRI HATASI", type(e).__name__, e)


asyncio.run(main())
