"""Geçici tanı: Kiwi ham yanıtı, fiyat alanları."""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def run():
    async with streamable_http_client("https://mcp.kiwi.com") as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            for t in tools.tools:
                print(">>> TOOL", t.name, (t.description or "")[:1500].replace("\n", " | "))
                props = (t.input_schema or {}).get("properties", {})
                for k, v in props.items():
                    print(">>>   param", k, json.dumps(v, ensure_ascii=False)[:300])
            base = {"flyFrom": "ESB", "flyTo": "BUD", "departureDate": "04/03/2027", "adults": 1, "locale": "en", "sort": "price", "allow_self_transfer": False}
            for label, extra in [("TRY bagaj", {"currency": "TRY", "adults_hold_bags": [1]}),
                                 ("TRY bagajsız", {"currency": "TRY"}),
                                 ("EUR bagaj", {"currency": "EUR", "adults_hold_bags": [1]}),
                                 ("EUR bagaj+kabin", {"currency": "EUR", "adults_hold_bags": [1], "adults_hand_bags": [1]})]:
                res = await s.call_tool("search-flight", {**base, **extra})
                d = getattr(res, "structured_content", None) or {}
                its = d.get("itineraries") or []
                print(">>> ==", label, "top-keys", list(d.keys()), "currency", d.get("currency"), "n", len(its))
                for it in its[:5]:
                    o = it.get("outbound") or {}
                    print(">>>    ", it.get("price"), {k: v for k, v in it.items() if k not in ("outbound", "inbound", "bookingUrl")}, o.get("departureTime"), [x.get("flightNumber") for x in o.get("segments", [])], it.get("bookingUrl"))
                if label == "TRY bagaj" and its:
                    print(">>> RAW", json.dumps(its[0], ensure_ascii=False)[:2500])
                    txt = "".join(getattr(c, "text", "") for c in res.content)
                    print(">>> TEXT", txt[:1500].replace("\n", " | "))
asyncio.run(run())
