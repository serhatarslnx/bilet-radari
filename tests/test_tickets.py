"""Bilet sayfası arama: ağa çıkmadan."""
from radar.tickets import Tickets, best_link, enrich, paid, score


def test_best_link():
    h = '<a href="/gift-tickets">Gift tickets</a><a href="/news">News</a><a href="/jegyek">Jegyek</a><a href="https://tickets.x.hu/en">Buy tickets online</a><a href="javascript:x">Tickets</a>'
    assert best_link("https://x.hu/", h)[0] == "https://tickets.x.hu/en"
    assert best_link("https://x.cz/", '<a href="/vstupne">Vstupné</a>')[0] == "https://x.cz/vstupne"
    assert best_link("https://x.cz/", '<a href="/o-nas">O nás</a>') is None


class Fake(Tickets):
    pages = {"https://a.hu/": ("ok", '<a href="/tickets">Tickets</a>'), "https://a.hu/tickets": ("ok", '<a href="https://shop.a.hu/">Buy tickets online</a>'),
             "https://shop.a.hu/": ("ok", ""), "https://b.hu/": ("blocked", "")}

    def _open(self, u):
        st, h = self.pages.get(u, ("dead", ""))
        return st, u, h


def test_find_and_enrich():
    t = Fake()
    assert t.find(["https://a.hu/eski"]) == {"site": "https://a.hu/", "ticket": "https://shop.a.hu/"}
    assert t.find(["https://b.hu/"]) == {"site": "https://b.hu/"} and t.find(["https://yok.hu/"]) == {}

    class F:
        def resolve(self, name, c, k, local=""):
            return {"url": "https://a.hu/", "fame": 9}
    s = {"label": "X", "days": [{"items": [{"kind": "sight", "name": "M", "lat": 1, "lng": 1, "eur": 5}, {"kind": "sight", "name": "P", "lat": 1, "lng": 1, "eur": 0, "cost": "Ücretsiz"}]}]}
    assert enrich(s, F(), t) == 1 and s["days"][0]["items"][0]["ticket"] == "https://shop.a.hu/" and "site" not in s["days"][0]["items"][1]
    assert score("https://b.hu/online-jegyesoktatas", "Jegyesoktatás") == 0 and score("https://b.hu/jegyarak", "Jegyárak") > 0
    assert not paid({"kind": "meal", "eur": 5})
