"""Geçici tanı: OctoTrip ham JSON-RPC."""
import json, requests
H = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "bilet-radari"}
for url in ["https://mcp.octotrip.app/flights/mcp", "https://mcp.octotrip.app/mcp", "https://mcp.octotrip.app/flights"]:
    try:
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "bilet-radari", "version": "1"}}}
        r = requests.post(url, json=body, headers=H, timeout=30)
        print(">>>", url, r.status_code, dict((k, v) for k, v in r.headers.items() if k.lower() in ("content-type", "mcp-session-id", "www-authenticate")), r.text[:600].replace("\n", " | "))
        sid = r.headers.get("mcp-session-id")
        if r.ok:
            h2 = {**H, **({"mcp-session-id": sid} if sid else {})}
            requests.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h2, timeout=30)
            r2 = requests.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=h2, timeout=30)
            print(">>>   tools", r2.status_code, r2.text[:3500].replace("\n", " | "))
    except Exception as e:  # noqa: BLE001
        print(">>>", url, "HATA", type(e).__name__, e)
