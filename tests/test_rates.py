from datetime import datetime

from radar.rates import fetch, stage


class R:
    def __init__(self, r): self.r = r
    def raise_for_status(self): pass
    def json(self): return {"rates": self.r}


def test_rates(tmp_path):
    f = lambda: fetch(lambda u, **k: R({"USD": 1.2, "HUF": 390, "GEL": 3}) if "er-api" in u else R({"USD": 1.1, "HUF": 400}))
    assert f() == {"USD": 1.1, "HUF": 400, "GEL": 3, "EUR": 1.0}
    now = datetime(2026, 12, 30)
    assert stage(tmp_path, now, f) and not stage(tmp_path, now, f) and not stage(tmp_path, datetime(2026, 12, 31), dict)
