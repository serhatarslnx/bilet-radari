"""Günlük kurlar: 1 avronun diğer para birimlerindeki karşılığı (data/rates.json).

Avrupa Merkez Bankası (frankfurter.dev); orada olmayan para birimleri için open.er-api.com. Uygulama her
fiyatın avro ve dolar karşılığını bununla gösterir.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import requests

from .providers.base import log


def fetch(get=requests.get) -> dict:
    out = {}
    for url, params in (("https://open.er-api.com/v6/latest/EUR", {}), ("https://api.frankfurter.dev/v1/latest", {"base": "EUR"})):
        try:
            r = get(url, params=params, timeout=20)
            r.raise_for_status()
            out.update({k: round(float(v), 6) for k, v in r.json()["rates"].items() if float(v) > 0})  # ECB sonra gelir, üstüne yazar
        except Exception as e:  # noqa: BLE001
            log.warning("kur %s: %s", url.split("/")[2], type(e).__name__)
    return {**out, "EUR": 1.0} if "USD" in out else {}


def stage(root: Path, now: datetime, fetcher=fetch) -> bool:
    path = root / "data" / "rates.json"
    try:
        old = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        old = {}
    if old.get("date") == now.date().isoformat():
        return False
    eur = fetcher()
    if not eur:
        return False  # eski kur kalır; ekranda tarihi yazar
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"date": now.date().isoformat(), "eur": eur}, separators=(",", ":")), "utf-8")
    return True
