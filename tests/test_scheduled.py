"""Zamanlanmış çalışmanın uçtan uca davranışı (sahte sağlayıcı ile)."""
import json
import shutil
from pathlib import Path

from radar import main as m

ROOT = Path(__file__).resolve().parent.parent


def setup(tmp_path, frequency):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    (tmp_path / "data").mkdir()
    trips = json.loads((tmp_path / "config" / "trips.json").read_text())
    for t in trips["trips"]:
        t["frequency"] = frequency
    (tmp_path / "config" / "trips.json").write_text(json.dumps(trips))
    s = json.loads((tmp_path / "config" / "settings.json").read_text())
    s["request_delay_seconds"] = [0, 0]
    (tmp_path / "config" / "settings.json").write_text(json.dumps(s))
    return tmp_path


def test_daily_trip_scanned_once_per_day(tmp_path):
    root = setup(tmp_path, "daily")
    first = m.run(root, mock=True, notify=False, scheduled=True)
    assert first is not None and first["trips"][0]["headline"]
    before = (root / "data" / "results.json").read_text()
    # aynı gün ikinci zamanlanmış çalışma: dosyalara dokunulmaz
    assert m.run(root, mock=True, notify=False, scheduled=True) is None
    assert (root / "data" / "results.json").read_text() == before
    # elle başlatılan tarama her zaman çalışır
    assert m.run(root, mock=True, notify=False) is not None


def test_hourly_trip_scanned_every_run(tmp_path):
    root = setup(tmp_path, "hourly")
    assert m.run(root, mock=True, notify=False, scheduled=True) is not None
    res = m.run(root, mock=True, notify=False, scheduled=True)
    assert res is not None and res["trips"][0]["frequency"] == "hourly"


def test_manual_trip_run_also_scans_new_trips(tmp_path):
    root = setup(tmp_path, "daily")
    m.run(root, mock=True, notify=False)
    trips = json.loads((root / "config" / "trips.json").read_text())
    new = json.loads(json.dumps(trips["trips"][0]))
    new["id"], new["name"] = "yeni", "Yeni"
    trips["trips"].append(new)
    (root / "config" / "trips.json").write_text(json.dumps(trips))
    res = m.run(root, mock=True, notify=False, only="budapeste-mart")
    by = {t["id"]: t for t in res["trips"]}
    assert by["yeni"].get("headline")  # yeni seyahat de tarandı
