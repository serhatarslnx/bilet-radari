"""Bilet Radarı – tarama komutu.

    python -m radar                 # tüm aktif seyahatleri tara
    python -m radar --trip ID       # yalnızca bir seyahat
    python -m radar --mock          # ağa çıkmadan demo verisiyle çalış
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import ROOT, load_json, load_settings, load_trips
from .models import Trip
from .notify import build_message, decide, send_all
from .optimizer import best_offer, calendars, optimize
from .planner import LegQuery, describe_window, plan
from .providers.base import log
from .search import Searcher, configured_channels

TR_TZ = timezone(timedelta(hours=3))


def prioritized(trip: Trip, candidates, queries):
    """Bütçe biterse önce asıl istenen (aralık içi, istenen süre) tarihler taransın."""
    rank: dict[tuple, int] = {}
    for c in candidates:
        r = (1 if c.flex else 0) * 2 + (0 if c.total_days == trip.base_total_days else 1)
        for i in range(len(c.places) - 1):
            k = LegQuery(c.places[i], c.places[i + 1], c.leg_dates[i], trip.modes[i]).key
            rank[k] = min(rank.get(k, 9), r)
    return sorted(queries, key=lambda q: (rank.get(q.key, 9), q.date))


def is_due(trip: Trip, prev: dict | None, now: datetime, daily_hour: int) -> bool:
    """Zamanlanmış (saatlik) çalışmada bu seyahatin sırası geldi mi?

    Saatlik seyahatler her çalışmada taranır. Günlük olanlar, belirlenen saatten sonraki ilk
    çalışmada ve o gün henüz taranmamışlarsa taranır; GitHub'ın zamanlayıcısı gecikse de gün atlanmaz.
    """
    if trip.frequency == "hourly":
        return True
    if not prev or not prev.get("searched_at") or prev.get("fingerprint") != trip.fingerprint():
        return True
    try:
        last = datetime.fromisoformat(prev["searched_at"]).astimezone(TR_TZ)
    except ValueError:
        return True
    if now - last > timedelta(hours=30):
        return True
    return now.hour >= daily_hour and last.date() < now.date()


def run(root: Path = ROOT, only: str | None = None, mock: bool = False, notify: bool = True,
        scheduled: bool = False) -> dict | None:
    """Taramayı yapar. scheduled=True ise yalnızca sırası gelen seyahatler taranır;
    hiçbirinin sırası gelmemişse dosyalara dokunmadan None döner."""
    settings = load_settings(root)
    trips, config_errors = load_trips(root)
    now = datetime.now(TR_TZ)
    today = now.date()
    prev_results = load_json(root / "data" / "results.json", {})
    prev_by_id = {t["id"]: t for t in prev_results.get("trips", [])}
    history = load_json(root / "data" / "history.json", {})

    searcher = Searcher(settings, mock=mock)
    out_trips, sent_log = [], []
    app_url = os.environ.get("APP_URL") or settings.get("app_url") or ""
    daily_hour = int(settings.get("daily_hour", 6))
    scanned = 0

    for trip in trips:
        prev = prev_by_id.get(trip.id)
        never = not prev or prev.get("fingerprint") != trip.fingerprint()  # yeni ya da değişmiş seyahat
        skip = not trip.active or (only and trip.id != only and not never) or (
            scheduled and not only and not is_due(trip, prev, now, daily_hour))
        if skip:
            if trip.id in prev_by_id:
                kept = dict(prev_by_id[trip.id])
                kept["stale"] = not trip.active
                kept["active"] = trip.active
                kept["name"] = trip.name
                kept["frequency"] = trip.frequency
                out_trips.append(kept)
            else:
                out_trips.append({"id": trip.id, "name": trip.name, "active": trip.active, "groups": [],
                                  "headline": None, "message": "Henüz taranmadı"})
            continue

        log.info("== %s ==", trip.name)
        scanned += 1
        candidates, queries = plan(trip, today)
        base = {
            "id": trip.id,
            "name": trip.name,
            "active": True,
            "frequency": trip.frequency,
            "window": describe_window(trip),
            "base_total_days": trip.base_total_days,
            "fingerprint": trip.fingerprint(),
            "searched_at": now.isoformat(timespec="seconds"),
            "candidate_count": len(candidates),
            "query_count": len(queries),
        }
        if not candidates:
            out_trips.append({**base, "groups": [], "headline": None, "calendars": [],
                              "message": "Bu tarih aralığında uygun bir gün kalmadı (geçmiş tarih ya da süre pencereden uzun)."})
            continue

        offers, exhausted = searcher.search_trip(trip, prioritized(trip, candidates, queries))
        best = {k: best_offer(v) for k, v in offers.items()}
        result = optimize(trip, candidates, best, int(settings.get("top_n", 5)))
        trip_out = {**base, **result, "calendars": calendars(trip, queries, best), "partial": exhausted}
        if not result["headline"]:
            trip_out["message"] = "Fiyat bulunamadı. Hata listesine bakın ya da tarihleri/şehirleri kontrol edin."

        # geçmiş ve bildirim
        h = history.get(trip.id)
        reason = decide(trip, result, h, settings)
        if result["headline"]:
            price = result["headline"]["total"]
            if not h or h.get("fingerprint") != trip.fingerprint():
                h = {"fingerprint": trip.fingerprint(), "points": [], "all_time_low": None}
            pts = [p for p in h.get("points", []) if p["t"] != today.isoformat()]
            pts.append({"t": today.isoformat(), "p": price})
            h["points"] = pts[-90:]
            h["last_price"] = price
            h["all_time_low"] = min(price, h["all_time_low"]) if h.get("all_time_low") is not None else price
            history[trip.id] = h
            trip_out["trend"] = h["points"]
            trip_out["all_time_low"] = h["all_time_low"]
        if reason and notify:
            title, body = build_message(trip.name, reason, result, settings["currency"], app_url)
            channels = send_all(title, body, app_url)
            if trip.id in history:
                history[trip.id]["last_notified_price"] = result["headline"]["total"]
            sent_log.append({"trip_id": trip.id, "reason": reason, "channels": channels})
            trip_out["last_notification"] = {"at": now.isoformat(timespec="seconds"), "reason": reason,
                                             "channels": channels}
        out_trips.append(trip_out)

    if scheduled and scanned == 0:
        log.info("Bu saat sırası gelen seyahat yok")
        return None

    results = {
        "generated_at": now.isoformat(timespec="seconds"),
        "currency": settings["currency"],
        "mock": mock,
        "requests": dict(searcher.provider_counts),
        "requests_total": searcher.budget.used,
        "fx_source": searcher.fx.source,
        "notification_channels": configured_channels(),
        "notifications": sent_log,
        "notes": sorted(searcher.notes),
        "errors": searcher.errors,
        "config_errors": config_errors,
        "trips": out_trips,
    }
    (root / "data").mkdir(exist_ok=True)
    # saatlik taramada her saat commit'lendiği için dosyayı sıkıştırılmış yaz
    (root / "data" / "results.json").write_text(json.dumps(results, ensure_ascii=False, separators=(",", ":")), "utf-8")
    (root / "data" / "history.json").write_text(json.dumps(history, ensure_ascii=False, indent=1), "utf-8")
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(prog="radar", description="Bilet Radarı taraması")
    ap.add_argument("--trip", default="", help="yalnızca bu id'li seyahati tara")
    ap.add_argument("--mock", action="store_true", default=os.environ.get("RADAR_MOCK") == "1",
                    help="ağa çıkmadan demo fiyatlarla çalış")
    ap.add_argument("--no-notify", action="store_true", help="bildirim gönderme")
    ap.add_argument("--scheduled", action="store_true",
                    help="zamanlanmış çalışma: yalnızca sırası gelen (saatlik ya da günlük) seyahatleri tara")
    ap.add_argument("--root", default=str(ROOT), help="proje klasörü")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(levelname)s %(message)s")
    res = run(Path(a.root), a.trip or None, a.mock, not a.no_notify, a.scheduled)
    if res is None:
        print("Bu saat sırası gelen seyahat yok, tarama yapılmadı.")
        return 0
    for t in res["trips"]:
        h = t.get("headline")
        price = f"{h['total']:,.0f} {res['currency']}" if h else "-"
        print(f"{t['name']}: en iyi {price}  ({t.get('query_count', 0)} sorgu)")
    print(f"Toplam istek: {res['requests_total']}  hata: {len(res['errors'])}  not: {'; '.join(res['notes']) or '-'}")
    for e in res["config_errors"]:
        print(f"Yapılandırma hatası [{e.get('name') or e.get('trip_id')}]: {e['error']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
