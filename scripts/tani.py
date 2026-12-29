"""Geçici tanı: elenen hatlar."""
from radar import airport_lines as A
from radar.itinerary import km
class D(A.Lines):
    def _line(self, tid, mode, name, head, spots, centre):
        r = super()._line(tid, mode, name, head, spots, centre)
        j = self._get("trip", tripId=tid) if not r else None
        lg = ((j or {}).get("legs") or [None])[0]
        info = ""
        if lg:
            pl = [lg["from"], *(lg.get("intermediateStops") or []), lg["to"]]
            info = (len(pl), pl[0]["name"], pl[-1]["name"], [round(min(km(s,(p["lat"],p["lon"])) for s in spots),1) for p in pl][:12], [round(km(centre,(p["lat"],p["lon"])),1) for p in pl][-6:])
        print(">>>   ", "OK " if r else "RED", mode, name, "|", head, r and round(r["gap"],1), info, "" if (r or lg) else str(tid)[:80])
        return r
    def _get(self, path, **q):
        r = super()._get(path, **q)
        if path == "map/stops": print(">>>  stops", len(r or []), [(s["name"], round(s["lat"],4), round(s["lon"],4)) for s in (r or [])][:30])
        if path == "stoptimes": print(">>>  st", q["stopId"], len((r or {}).get("stopTimes") or []), sorted({(x["mode"], x.get("routeShortName") or x.get("displayName") or "") for x in (r or {}).get("stopTimes") or []})[:25])
        return r
    def _onward(self, x, centre, t0):
        r = super()._onward(x, centre, t0); print(">>>  onward", x["ref"], x["n"], r and r["ref"]); return r
for c, n in [("BUD",["Budapeşte","Budapest"]),("PRG",["Prag","Praha"]),("BGY",["Milano"]),("IST",["İstanbul","Istanbul"])]:
    print(">>> ##", c)
    f = D(); sp = f.f.airport(c); ce = f.f.city(n); print(">>>", sp, ce["lat"], ce["lng"])
    f._transitous(sp, (ce["lat"], ce["lng"]))
q = '[out:json][timeout:80];nwr(around:2500,41.2626747,28.7425028)[~"^(railway|public_transport)$"~"station|stop_position"];out center tags;'
for e in A.PlaceFinder().overpass(q)[:20]: print(">>>", e["type"], e.get("tags",{}).get("name"), e.get("lat") or e.get("center"), e.get("lon"), {k:v for k,v in e["tags"].items() if k in("railway","public_transport","subway","station")})
