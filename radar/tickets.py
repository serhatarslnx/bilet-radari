"""Ücretli yerlerin resmi sitesi ve bilet sayfası.

Resmi adres yerin OpenStreetMap/Wikivoyage kaydından ve Wikidata'dan (P856) gelir. Site açılıp içindeki bilet
bağlantısı aranır. Adresler yapay zekaya yazdırılmaz; siteye robot erişimi kapalıysa yalnızca resmi site gösterilir.
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests

from .places import UA, norm
from .providers.base import log

VERSION = 1
KINDS = ("sight", "trip")
# norm() uygulanmış metinde aranır (aksansız, küçük harf)
TICKET = re.compile(r"\b(e ?)?tickets?\b|\bticketing\b|\bjegy(ek|ar|arak|vasarlas|penztar|vetel|valtas)?\b|\bbelepo|vstupenk|vstupne|\bbigliett|\bentradas?\b|\bbilhete|eintritt|\bkarten\b|billet|\bbilet|\bvstopnic|\bulaznic|ingresso|チケット")
BUY = re.compile(r"\bbuy|\bbook|\bonline|\bshop|\bpurchase|vasarl|koupit|zakoupit|\bkup|acquist|compr|kaufen|achet|reserv|satin al")
NOT = re.compile(r"gift|season|annual|conference|group|school|press|terms|condition|parking|lost|refund|ajandek|aszf|berlet|faq|newsletter|ticker|menu|silvestr|voucher|podmink|feltetel|obchodni|concert|koncert|vianoc|christmas")
SOCIAL = re.compile(r"(^|\.)((facebook|instagram|twitter|youtube|tiktok|linkedin|tripadvisor|google|apple|pinterest)\.[a-z.]+|x\.com)$")
GUIDE = re.compile(r"mapa?\.|guide|turist|tourist")  # Wikidata'da bazen resmi site yerine rehber sitesi yazılı


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.en, self._cur = [], None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and (a.get("hreflang") or "").lower().startswith("en") and a.get("href"):
            self.en = self.en or a["href"]
        if tag == "a" and a.get("href"):
            self._cur = [a["href"], (a.get("title") or a.get("aria-label") or "") + " "]
        elif tag == "img" and self._cur and a.get("alt"):
            self._cur[1] += a["alt"] + " "

    def handle_data(self, d):
        if self._cur:
            self._cur[1] += d

    def handle_endtag(self, tag):
        if tag == "a" and self._cur:
            self.links.append((self._cur[0], " ".join(self._cur[1].split())))
            self._cur = None


def parse(html: str) -> _Links:
    p = _Links()
    p.feed(html)
    return p


def _host(u: str) -> str:
    return re.sub(r"^www\.", "", (urlsplit(u).hostname or "").lower())


def _dom(u: str) -> str:
    return ".".join(_host(u).split(".")[-2:])


def score(href: str, text: str) -> int:
    """Bağlantının bilet sayfası olma puanı; 0: değil."""
    t, u = norm(text), norm(urlsplit(href).path.replace("/", " ") + " " + _host(href).split(".")[0])
    path = urlsplit(href).path
    if re.search(r"/(detail|produkt|product|event|events|news|clanek)/", path + "/") or re.search(r"/20\d\d/\d", path) or any(len(x) > 60 for x in path.split("/")):
        return 0  # tek bir etkinliğin ya da ürünün sayfası
    if len(t) > 70 or NOT.search(t) or NOT.search(u):
        return 0
    in_text, in_url = bool(TICKET.search(t)), bool(TICKET.search(u))
    if not in_text and not in_url:
        return 0
    return 3 * in_text + 2 * in_url + 3 * bool(BUY.search(t)) + bool(BUY.search(u))


def best_link(page: str, html: str) -> tuple[str, int] | None:
    top = None
    for href, text in parse(html).links:
        try:
            u = urljoin(page, href.strip()).split("#")[0]
            if not u.startswith(("http://", "https://")) or SOCIAL.search(_host(u)) or re.search(r"\.(pdf|jpe?g|png|docx?)$", u, re.I):
                continue
            s = score(u, text)
            if s and _dom(u) != _dom(page) and not re.search(r"ticket|jegy|vstup|bigliet|entrad|eintritt|bilet|billet", u, re.I):
                s = 0  # başka siteye giden, adresinden bilet olduğu anlaşılmayan bağlantı (hediyelik mağaza gibi)
        except ValueError:
            continue
        if s and u.rstrip("/") != page.rstrip("/") and (top is None or s > top[1]):
            top = (u, s)
    return top


class Tickets:
    def __init__(self, session=None):
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en,tr;q=0.7", "Accept": "text/html,*/*;q=0.5"})

    def _open(self, url):
        """(durum, son adres, html). durum: ok | blocked | dead"""
        try:
            r = self.s.get(url, timeout=(10, 20))
        except requests.exceptions.SSLError:
            return "blocked", url, ""
        except requests.RequestException:
            return "dead", url, ""
        if r.status_code in (404, 410) or r.status_code >= 500:
            return "dead", url, ""
        if not r.ok:
            return "blocked", url, ""
        if "html" not in r.headers.get("Content-Type", "html"):
            return "blocked", r.url, ""
        if "charset" not in r.headers.get("Content-Type", "").lower():
            r.encoding = r.apparent_encoding
        return "ok", r.url, r.text[:1_500_000]

    def find(self, urls: list[str]) -> dict:
        """İlk açılan resmi site ve varsa bilet sayfası."""
        tries = []
        for u in urls:
            root = "{0.scheme}://{0.netloc}/".format(urlsplit(u))
            tries += [u, root]
        site = None
        for u in dict.fromkeys(tries):
            state, final, html = self._open(u)
            if state == "dead" or GUIDE.search(_host(final)):
                continue
            if _host(final).split(".")[-2:] != _host(u).split(".")[-2:] and state == "ok" and len(html) < 3000:
                continue  # süresi dolmuş alan adı yönlendirmesi olabilir
            site = site or final
            if state != "ok":
                continue
            hit = best_link(final, html)
            en = parse(html).en
            if en and "/en" not in final:
                st2, f2, h2 = self._open(urljoin(final, en))
                if st2 == "ok":
                    site, hit = (f2 if site == final else site), best_link(f2, h2) or hit
            if hit:
                st, f3, h3 = self._open(hit[0])
                if st == "dead":
                    continue
                more = best_link(f3, h3) if st == "ok" and hit[1] < 8 else None
                if more and _dom(more[0]) in (_dom(final), _dom(hit[0])) and more[1] >= 6 and more[1] > hit[1] and self._open(more[0])[0] != "dead":
                    hit = more
                return {"site": f2 if en and "/en" not in final and st2 == "ok" else final, "ticket": hit[0]}
        return {"site": site} if site else {}


def paid(i: dict) -> bool:
    if re.search(r"dahil", i.get("cost") or "") and not i.get("eur"):
        return False  # başka bir yerin biletiyle geziliyor
    return i.get("kind") in KINDS and ((i.get("eur") or 0) > 0 or bool(re.search(r"\d", i.get("cost") or "")))


def enrich(stay: dict, finder, tickets: Tickets | None = None) -> int:
    """Konaklamadaki ücretli yerlere `site` ve `ticket` adreslerini yazar."""
    tk, jobs = tickets or Tickets(), []
    for i in (i for d in stay.get("days") or [] for i in d["items"] if paid(i)):
        urls = [i["url"]] if i.get("url") and "wikivoyage.org" not in i["url"] else []
        try:
            p = finder.resolve(i.get("orig") or i["name"], (i["lat"], i["lng"]), 1.0)
            if p and p.get("url") and p.get("fame"):  # yalnız Wikidata kaydı; ad aramasının sitesi rehber çıkabiliyor
                urls.append(p["url"])
        except Exception as e:  # noqa: BLE001
            log.info("resmi site araması %s: %s", i["name"], e)
        urls = [u for u in dict.fromkeys(urls) if u.startswith("http")]
        urls = [u for u in urls if not GUIDE.search(_host(u))]
        if urls:
            jobs.append((i, urls))
    with ThreadPoolExecutor(6) as ex:
        for (i, _), r in zip(jobs, ex.map(lambda j: _safe(tk, j[1]), jobs)):
            i.pop("site", None), i.pop("ticket", None)
            i.update(r)
    stay["links_v"] = VERSION
    n = sum(1 for i, _ in jobs if i.get("ticket"))
    log.info("bilet bağlantısı %s: %d yer, %d bilet sayfası", stay.get("label"), len(jobs), n)
    return n


def _safe(tk, urls):
    try:
        return tk.find(urls)
    except Exception as e:  # noqa: BLE001 – bozuk site planı etkilemesin
        log.info("bilet %s: %s", urls[0], type(e).__name__)
        return {}


def stage(store: dict, finder, budget: int = 300) -> int:
    """Bağlantısı henüz aranmamış planları tamamlar."""
    done, began = 0, time.time()
    for p in (store.get("plans") or {}).values():
        for s in p.get("stays") or []:
            if s.get("days") and s.get("links_v") != VERSION and time.time() - began < budget:
                enrich(s, finder)
                done += 1
    return done
