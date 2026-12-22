"""Geçici tanı: OctoTrip ham JSON-RPC + örnek arama."""
import json, requests
H = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "bilet-radari"}
URL = "https://mcp.octotrip.app/flights/mcp"
def rpc(body, h):
    r = requests.post(URL, json=body, headers=h, timeout=90)
    data = [l[5:].strip() for l in r.text.splitlines() if l.startswith("data:")]
    return r, (json.loads(data[-1]) if data else (r.json() if r.text.strip().startswith("{") else r.text))
try:
    r, j = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "bilet-radari", "version": "1"}}}, H)
    print(">>> init", r.status_code, json.dumps(j, ensure_ascii=False)[:1500])
    sid = r.headers.get("mcp-session-id"); h2 = {**H, **({"mcp-session-id": sid} if sid else {})}
    requests.post(URL, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h2, timeout=30)
    r, j = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, h2)
    tools = (j.get("result") or {}).get("tools") or []
    print(">>> tools-raw", json.dumps(j, ensure_ascii=False)[:300])
    for t in tools:
        print(">>> TOOL", t["name"], (t.get("description") or "")[:800].replace("\n", " | "))
        print(">>>   schema", json.dumps(t.get("inputSchema"), ensure_ascii=False)[:2000])
    # örnek arama: şemadan alan adlarını tahmin et
    for t in tools:
        props = (t.get("inputSchema") or {}).get("properties", {})
        keys = list(props)
        def pick(*names):
            return next((k for k in keys if any(n in k.lower() for n in names)), None)
        o, d, dt = pick("origin", "from", "departure_airport", "source"), pick("destination", "dest", "to", "arrival_airport"), pick("date", "depart")
        if not (o and d and dt):
            continue
        args = {o: "ESB", d: "BUD", dt: "2027-03-04"}
        for k in keys:
            kl = k.lower()
            if "currency" in kl: args[k] = "TRY"
            if "adult" in kl or kl == "passengers": args[k] = 1
            if "checked" in kl and "bag" in kl: args[k] = 1
        print(">>> CALL", t["name"], args)
        r, j = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": t["name"], "arguments": args}}, h2)
        res = j.get("result") or j
        print(">>> RESULT", json.dumps(res, ensure_ascii=False)[:6000])
        break
except Exception as e:  # noqa: BLE001
    import traceback; print(">>> HATA", type(e).__name__, e, traceback.format_exc()[-600:].replace("\n", " | "))
