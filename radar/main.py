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

from . import hotels as hotel_mod
from . import airport_lines, itinerary, rates, scrappa, tickets, tours
from .places import PlaceFinder
from .config import ROOT, load_json, load_settings, load_trips
from .models import Trip
from .notify import build_message, decide, send_all
from .optimizer import best_offer, calendars, optimize
from .planner import LegQuery, describe_window, leg_dates_for, plan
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


SETTINGS_AFFECTING_RESULTS = ("currency", "flight_provider", "train_providers", "top_n", "language")


def settings_fingerprint(settings: dict) -> str:
    import hashlib
    relevant = {k: settings.get(k) for k in SETTINGS_AFFECTING_RESULTS}
    return hashlib.sha1(json.dumps(relevant, sort_keys=True).encode()).hexdigest()[:12]


def run(root: Path = ROOT, only: str | None = None, mock: bool = False, notify: bool = True,
        scheduled: bool = False, changed_only: bool = False) -> dict | None:
    """Taramayı yapar.

    Hangi seyahatlerin taranacağı:
      - yeni ya da tanımı değişmiş seyahatler her zaman,
      - only verilirse o seyahat,
      - scheduled ise sırası gelenler (saatlik/günlük),
      - changed_only ise yalnızca yeni/değişmiş olanlar,
      - hiçbiri verilmemişse (elle "hepsini tara") tüm aktif seyahatler.
    Taranacak seyahat yoksa dosyalara dokunmadan None döner."""
    settings = load_settings(root)
    trips, config_errors = load_trips(root)
    now = datetime.now(TR_TZ)
    today = now.date()
    prev_results = load_json(root / "data" / "results.json", {})
    settings_fp = settings_fingerprint(settings)
    settings_changed = prev_results.get("settings_fingerprint") not in (None, settings_fp)
    prev_by_id = {t["id"]: t for t in prev_results.get("trips", [])}
    history = load_json(root / "data" / "history.json", {})

    searcher = Searcher(settings, mock=mock)
    out_trips, sent_log = [], []
    app_url = os.environ.get("APP_URL") or settings.get("app_url") or ""
    daily_hour = int(settings.get("daily_hour", 6))
    scanned = 0

    for trip in trips:
        prev = prev_by_id.get(trip.id)
        never = not prev or prev.get("fingerprint") != trip.fingerprint() or settings_changed
        if not trip.active:
            skip = True
        elif never or (only and trip.id == only):
            skip = False
        elif only or changed_only:
            skip = True
        elif scheduled:
            skip = not is_due(trip, prev, now, daily_hour)
        else:
            skip = False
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
        if not trip.travel:  # yalnızca konaklama ve/veya gezi: tarihler sabit, uçuş aranmaz
            out_trips.append(fixed_trip(trip, now, today))
            continue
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
        done: set = set()
        for _ in range(3):  # fiyatlar değişince öne çıkan seçenek de değişebilir; yenisini de sor
            if not searcher.check_prices(trip, queries, result, offers, done):
                break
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
            pts.append({"t": today.isoformat(), "p": price,
                        "s": result["headline"]["start"], "e": result["headline"]["end"]})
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

    hotel_cache = load_json(root / "data" / "hotels.json", {"stays": {}})
    hotel_updates = hotel_stage(trips, out_trips, hotel_cache, settings, now, mock, searcher.notes,
                                allow_refresh=not (only or changed_only))
    air_store = load_json(root / "data" / "transit.json", {})
    air_updates = 0 if mock else airport_lines.stage(trips, out_trips, air_store, hotel_cache, now)
    if air_updates:
        (root / "data" / "transit.json").write_text(json.dumps(air_store, ensure_ascii=False, separators=(",", ":")), "utf-8")

    if not mock:
        rates.stage(root, now)
        plan_stage(root, trips, now, settings)

    if (scheduled or changed_only or only) and scanned == 0 and not hotel_updates and not air_updates:
        log.info("Taranacak seyahat yok")
        return None

    ref_store = load_json(root / "data" / "scrappa.json", {})
    ref_calls = 0 if mock else scrappa.stage(trips, out_trips, ref_store, settings, now, searcher.notes)
    if ref_calls:
        searcher.provider_counts["scrappa"] = ref_calls

    results = {
        "generated_at": now.isoformat(timespec="seconds"),
        "settings_fingerprint": settings_fp,
        "currency": settings["currency"],
        "mock": mock,
        "requests": dict(searcher.provider_counts),
        "requests_total": searcher.budget.used,
        "fx_source": searcher.fx.source,
        "eur_rate": eur_rate(searcher),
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
    if ref_calls:
        (root / "data" / "scrappa.json").write_text(json.dumps(ref_store, ensure_ascii=False, separators=(",", ":")), "utf-8")
    if hotel_updates or not (root / "data" / "hotels.json").exists():
        hotel_cache["generated_at"] = now.isoformat(timespec="seconds")
        (root / "data" / "hotels.json").write_text(
            json.dumps(hotel_cache, ensure_ascii=False, separators=(",", ":")), "utf-8")
    results["hotel_updates"] = hotel_updates
    return results


def fixed_trip(trip: Trip, now: datetime, today) -> dict:
    """Yolculuk aranmayan seyahat: varış günü pencere başıdır, duraklar konaklama süresine göre dizilir."""
    dates = leg_dates_for(trip.window_start, tuple(s.stay_days for s in trip.stops))
    return {
        "id": trip.id, "name": trip.name, "active": True, "frequency": trip.frequency, "travel": False,
        "fingerprint": trip.fingerprint(), "searched_at": now.isoformat(timespec="seconds"),
        "base_total_days": trip.base_total_days, "groups": [], "calendars": [], "headline": None,
        "fixed": {"start": dates[0].isoformat(), "end": dates[-1].isoformat(), "total_days": trip.base_total_days,
                  "places": [""] + [s.places[0].label for s in trip.stops] + [""],
                  "legs": [{"date": d.isoformat()} for d in dates]},
        **({"message": "Bu seyahatin tarihi geçmiş."} if dates[-1] < today else {}),
    }


def plan_stage(root: Path, trips: list[Trip], now: datetime, settings: dict) -> int:
    """Uygulamadan istenen gezi planlarını hazırlar (config/plans.json → data/plans.json)."""
    wanted = load_json(root / "config" / "plans.json", {}).get("plans") or {}
    path = root / "data" / "plans.json"
    if not wanted and not path.exists():
        return 0
    store = load_json(path, {"plans": {}})
    before = json.dumps(store, sort_keys=True)
    try:
        n = itinerary.stage(wanted, store, {t.id for t in trips if t.itinerary}, now, settings)
    except Exception as e:  # noqa: BLE001 – gezi planı hatası fiyat taramasını etkilemesin
        log.warning("gezi planı: %s: %s", type(e).__name__, e)
        return 0
    try:
        tickets.stage(store, PlaceFinder())
    except Exception as e:  # noqa: BLE001 – bağlantılar ek bilgi
        log.warning("bilet bağlantıları: %s: %s", type(e).__name__, e)
    try:
        key = os.environ.get("GEMINI_KEY", "").strip()
        tours.stage(store, itinerary.Gemini(key) if key else None)
    except Exception as e:  # noqa: BLE001 – sonraki taramada yeniden denenir
        log.warning("tur önerileri: %s: %s", type(e).__name__, e)
    if json.dumps(store, sort_keys=True) != before:
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(store, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return n


def eur_rate(searcher: Searcher) -> float | None:
    """1 avronun ayarlardaki para birimindeki karşılığı (otel fiyatlarının yanında gösterilir)."""
    try:
        return round(searcher.fx.convert(1, "EUR"), 4)
    except Exception:  # noqa: BLE001
        return None


def hotel_stage(trips: list[Trip], out_trips: list[dict], cache: dict, settings: dict, now: datetime,
                mock: bool, notes: set, allow_refresh: bool = True) -> int:
    """Her seyahatin en iyi seçeneğindeki duraklar için otel önerilerini günceller.

    Eksik olanlar her çalışmada, eskiyenler (varsayılan 24 saat) yalnızca zamanlanmış ya da tam
    taramada aranır. Bir çalışmada en fazla birkaç şehir/tarih aranır ki tarama uzamasın.
    Dönen değer: aranan şehir/tarih sayısı."""
    cfg = {**hotel_mod.DEFAULTS, **(settings.get("hotels") or {})}
    cfg_fp = "|".join([str(hotel_mod.ALGO_VERSION)] + [str(cfg[k]) for k in ("count", "min_score", "max_eur", "max_eur_ext")])
    stays = cache.setdefault("stays", {})
    by_id = {t.id: t for t in trips}
    needed: dict[str, dict] = {}
    for t in out_trips:
        trip = by_id.get(t["id"])
        if not cfg["enabled"] or not trip or not trip.active or not trip.hotels or not (t.get("headline") or t.get("fixed")):
            t["hotel_stays"] = []
            continue
        t["hotel_stays"] = hotel_mod.stays_for(trip, t.get("headline") or t["fixed"])
        for s in t["hotel_stays"]:
            needed.setdefault(s["key"], s)

    def priority(key):  # önce hiç aranmamışlar, sonra hatalılar, en son eskiyenler
        e = stays.get(key)
        return 0 if not e else 1 if e.get("status") == "error" else 2

    searcher = None
    done = 0
    for key in sorted(needed, key=priority):
        s = needed[key]
        entry = stays.get(key)
        age_h = None
        if entry and entry.get("searched_at"):
            try:
                age_h = (now - datetime.fromisoformat(entry["searched_at"])).total_seconds() / 3600
            except ValueError:
                age_h = None
        fresh = age_h is not None and age_h < float(cfg["refresh_hours"]) and entry.get("status") != "error"
        same_cfg = bool(entry) and entry.get("cfg") == cfg_fp
        if entry and same_cfg and (fresh or not allow_refresh):
            continue
        if done >= int(cfg["max_searches_per_run"]):
            notes.add("Bazı duraklar için otel araması bir sonraki çalışmaya kaldı")
            break
        cin, cout = datetime.fromisoformat(s["checkin"]).date(), datetime.fromisoformat(s["checkout"]).date()
        log.info("== Otel: %s %s → %s ==", s["label"], s["checkin"], s["checkout"])
        try:
            if mock:
                res = hotel_mod.mock_search(s["city"], cin, cout, s["adults"], int(cfg["count"]))
            else:
                searcher = searcher or hotel_mod.HotelSearch(settings)
                res = searcher.search(s["city"], cin, cout, s["adults"], alt_names=(s["label"],))
        except hotel_mod.RateLimited:
            notes.add("Google otel aramasını geçici olarak sınırladı; kalan duraklar sonraki çalışmada aranacak")
            break
        except Exception as e:  # noqa: BLE001 – otel hatası uçuş sonuçlarını etkilemesin
            log.warning("otel araması başarısız: %s", e)
            res = {"status": "error", "message": f"Otel araması başarısız: {str(e)[:160]}", "hotels": []}
        done += 1
        if res["status"] == "error":
            notes.add(f"{s['label']} için otel listesi alınamadı")
            if entry and entry.get("hotels"):
                entry["refresh_error"] = res.get("message")
                continue
        stays[key] = {**res, **{k: s[k] for k in ("label", "city", "checkin", "checkout", "nights", "adults")},
                      "searched_at": now.isoformat(timespec="seconds"), "cfg": cfg_fp}

    # artık hiçbir seyahatin kullanmadığı eski kayıtları temizle
    for key in list(stays):
        if key in needed:
            continue
        try:
            old = (now - datetime.fromisoformat(stays[key].get("searched_at", ""))).days >= 2
        except ValueError:
            old = True
        if old:
            del stays[key]
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(prog="radar", description="Bilet Radarı taraması")
    ap.add_argument("--trip", default="", help="yalnızca bu id'li seyahati tara")
    ap.add_argument("--mock", action="store_true", default=os.environ.get("RADAR_MOCK") == "1",
                    help="ağa çıkmadan demo fiyatlarla çalış")
    ap.add_argument("--no-notify", action="store_true", help="bildirim gönderme")
    ap.add_argument("--scheduled", action="store_true",
                    help="zamanlanmış çalışma: yalnızca sırası gelen (saatlik ya da günlük) seyahatleri tara")
    ap.add_argument("--changed-only", action="store_true",
                    help="yalnızca yeni ya da tanımı değişmiş seyahatleri tara (kayıt sonrası)")
    ap.add_argument("--root", default=str(ROOT), help="proje klasörü")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(levelname)s %(message)s")
    for noisy in ("primp", "rquest", "urllib3", "httpx", "mcp"):  # her isteği yazan kütüphane kayıtlarını kıs
        logging.getLogger(noisy).setLevel(logging.WARNING)
    res = run(Path(a.root), a.trip or None, a.mock, not a.no_notify, a.scheduled, a.changed_only)
    if res is None:
        print("Taranacak seyahat yok, tarama yapılmadı.")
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
