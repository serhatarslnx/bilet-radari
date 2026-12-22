"""Geçici tanı: OctoTrip Flights MCP araçları."""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def run():
    async with streamable_http_client("https://mcp.octotrip.app/flights/mcp") as (r, w, *_):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            print(">>> server", getattr(init, "server_info", None) or getattr(init, "serverInfo", None))
            print(">>> instructions", (getattr(init, "instructions", "") or "")[:1500].replace("\n", " | "))
            tools = await s.list_tools()
            for t in tools.tools:
                print(">>> TOOL", t.name, (t.description or "")[:1200].replace("\n", " | "))
                print(">>>   schema", json.dumps(t.input_schema, ensure_ascii=False)[:2500])
try:
    asyncio.run(run())
except Exception as e:  # noqa: BLE001
    import traceback; print(">>> HATA", type(e).__name__, e, traceback.format_exc()[-800:].replace("\n", " | "))
