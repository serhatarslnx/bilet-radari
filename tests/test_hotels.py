"""Otel araması: ts parametresi, sayfa ayrıştırma, özet ve seçim."""
import json
from datetime import date

from radar import hotels as H
from radar.config import parse_trip


def page(blocks: dict, extra_html: str = "") -> str:
    parts = [f"<script>AF_initDataCallback({{key: '{k}', hash: '1', data:{json.dumps(v)}, sideChannel: {{}}}});</script>"
             for k, v in blocks.items()]
    return "<html><body>" + extra_html + "".join(parts) + "</body></html>"


def hotel_entry(name, token, rating, total_with_tax, nights, station=("Muzeum", "Subway", "7 min"), cat="gcid:hotel"):
    e = [None] * 26
    loc = [None] * 37
    loc[0] = [50.07, 14.42]
    loc[12] = [None, None, None, "", None, [[1, "4.4"], [2, "4.6"], [3, "3.6"]]]
    loc[19] = [
        [2, [2, None, [[station[0], None, [[2, station[2]]], [273, station[1]]]]]],
        [3, [3, None, [["Letiště Praha", None, [[0, "35 min"], [3, "52 min"]]]]]],
    ]
    loc[31] = [[[cat, 1]]]
    e[1], e[2], e[20] = name, loc, token
    info = [None] * 45
    info[1] = [f"€{round(total_with_tax / nights)}", "", total_with_tax / nights, None, 0]
    info[44] = [total_with_tax * 0.85, total_with_tax * 0.15, 0, total_with_tax]
    e[6] = [None, None, info]
    rev = [None] * 10
    rev[0] = [rating, 1392]
    rev[9] = [[0, 0.6, 67, None, "Breakfast", 1, "Breakfast", 60, 3], [0, 0.1, 33, None, "Sleep", 0, "Sleep", 13, 14]]
    e[7] = rev
    e[11] = ["Açıklama"]
    return e


def rate(guests, base, with_tax, breakfast):
    r = [None] * 19
    r[0] = "/aclk?x"
    r[1] = [guests]
    r[4] = [f"€{round(base)}", f"€{round(with_tax)}", base, with_tax, round(base), round(with_tax)]
    r[12] = [None, [0], None, None, None, None, None, None, [[1] if breakfast else None, None, None, [[1]]]]
    return r


def test_ts_param_matches_google_format():
    # Google'ın kendi ürettiği örnek: 26–28 Mart 2026, 2 gece, 1 yetişkin, USD
    assert H.ts_param(date(2026, 3, 26), date(2026, 3, 28), 1, "USD") == \
        "CAESBgoCCAMQARogCgIaABIaEhQKBwjqDxADGBoSBwjqDxADGBwYAjICCAEqDQoLOgNVU0RiAggBGgA"


def test_parse_list_reads_price_rating_and_transit():
    data = [[[[None, [[34, {"397419284": [hotel_entry("Hotel A", "ChAAA", 4.1, 161.0, 3)]}],
                      [34, {"397419284": [hotel_entry("Flat B", "ChBBB", 4.5, 120.0, 3, cat=None)]}]]]]]]
    html = page({"ds:0": data}, '<div aria-label="Amenities for Hotel A: Free breakfast, Free Wi-Fi, Bar">x</div>')
    hotels, _ = H.parse_list(html, 3)
    a = next(h for h in hotels if h["name"] == "Hotel A")
    assert a["nightly"] == round(161.0 / 3, 2) and a["rating"] == 4.1 and a["reviews"] == 1392
    assert a["transit_score"] == 4.6 and a["airport_score"] == 3.6
    assert a["stations"][0] == {"name": "Muzeum", "type": "Subway", "walk": 7, "car": None, "rail": True}
    assert a["airports"][0]["transit"] == 52 and a["airports"][0]["taxi"] == 35
    assert a["amenities"][0] == "Free breakfast"
    assert H.kind(a) == "hotel"
    b = next(h for h in hotels if h["name"] == "Flat B")
    assert H.kind(b) == "other"  # kiralık daire: elenir


def test_parse_entity_breakfast_prices_and_bathroom():
    rooms = [
        ["Single Room", [], [rate(1, 52, 61, False), rate(1, 72, 84, True)]],
        ["Bed in 6-Bed Dormitory", [], [rate(1, 20, 23, False)]],  # yatakhane: elenmeli
        ["Double Room", [], [rate(2, 60, 72, False), rate(2, 80, 95, True)]],
    ]
    data = [[None, None, None, None, None, None, [None, None, [None, None, [["Booking.com"], *([None] * 6), rooms]]]]]
    li_ok = '<li class="IXICF"><svg><path d="M9 16.17L4.83 12z"/></svg><span>Private bathroom</span></li>'
    li_no = '<li class="IXICF"><svg><path d="M12 2C6.48 2z"/></svg><span>No pools</span></li>'
    d = H.parse_entity(page({"ds:1": data}, li_ok + li_no), adults=1)
    assert d["private_bath"] is True
    assert d["price_room_only"] == 61 and d["price_breakfast"] == 84


def test_parse_entity_shared_bathroom_rejected():
    li = '<li class="IXICF"><svg><path d="M9 16.17L4.83 12z"/></svg><span>Shared bathroom</span></li>'
    assert H.parse_entity(page({"ds:1": [[]]}, li), adults=1)["private_bath"] is False


def test_review_summary_turkish():
    h = {"topics": [{"name": "Breakfast", "total": 67, "pos": 60, "neg": 3},
                    {"name": "Sleep", "total": 33, "pos": 13, "neg": 14}]}
    s = H.review_summary(h)
    assert "kahvaltı (%90 olumlu)" in s and "uyku/sessizlik (%42 olumsuz)" in s


def test_minutes():
    assert H.minutes("7 min") == 7 and H.minutes("1 hr 5 min") == 65 and H.minutes(None) is None


def test_stays_from_best_option():
    trip = parse_trip({
        "id": "t", "name": "t", "window": {"start": "2027-03-04", "end": "2027-03-14"},
        "route": {"origins": [{"id": "ESB", "label": "Ankara", "country": "TR", "airports": ["ESB"]}],
                  "stops": [{"places": [{"id": "BUD", "label": "Budapeşte", "country": "HU", "airports": ["BUD"],
                                         "rail": "Budapest"}], "stay_days": 4},
                            {"places": [{"id": "PRG", "label": "Prag", "country": "CZ", "airports": ["PRG"],
                                         "rail": "Praha"}], "stay_days": 3}],
                  "destinations": [{"id": "ESB", "label": "Ankara", "country": "TR", "airports": ["ESB"]}]},
    })
    option = {"places": ["Ankara", "Budapeşte", "Prag", "Ankara"],
              "legs": [{"date": "2027-03-04", "arrive_day_offset": 0}, {"date": "2027-03-07"},
                       {"date": "2027-03-09"}]}
    stays = H.stays_for(trip, option)
    assert [(s["city"], s["checkin"], s["checkout"], s["nights"]) for s in stays] == [
        ("Budapest", "2027-03-04", "2027-03-07", 3), ("Praha", "2027-03-07", "2027-03-09", 2)]


def test_dorm_only_rates_are_skipped():
    rooms = [["Bed in 8-Bed Mixed Dormitory", [], [rate(1, 20, 23, False)]]]
    data = [[None, None, None, None, None, None, [None, None, [None, None, [["Hostelworld"], *([None] * 6), rooms]]]]]
    d = H.parse_entity(page({"ds:1": data}), adults=1)
    assert d["rates"] == 0 and d["skipped_rooms"] == 1 and d["price_room_only"] is None
