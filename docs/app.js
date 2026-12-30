/* Bilet Radarı – istemci. Veriler GitHub deposunda durur; bu sayfa GitHub API'si ile okur/yazar. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const view = $("#view");

/* ---------- biçimlendirme ---------- */
const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
const MONTHS_LONG = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const DAYS = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"];
const parseISO = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const toISO = (d) => d.toISOString().slice(0, 10);
const addDays = (d, n) => new Date(d.getTime() + n * 86400000);
const fmtDate = (iso) => { const d = parseISO(iso); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`; };
const fmtDow = (iso) => DAYS[parseISO(iso).getUTCDay()];
function fmtRange(a, b) {
  const x = parseISO(a), y = parseISO(b);
  if (x.getUTCMonth() === y.getUTCMonth()) return `${x.getUTCDate()}–${y.getUTCDate()} ${MONTHS[y.getUTCMonth()]}`;
  return `${fmtDate(a)} – ${fmtDate(b)}`;
}
function fmtMoney(v, cur = "TRY") {
  if (v == null) return "–";
  try { return new Intl.NumberFormat("tr-TR", { style: "currency", currency: cur, maximumFractionDigits: 0 }).format(v); }
  catch { return `${Math.round(v)} ${cur}`; }
}
// Avro ve dolar karşılıkları (data/rates.json: 1 avronun karşılıkları).
const FX_SIGN = { "€": "EUR", "$": "USD", "£": "GBP", "₺": "TRY", "TL": "TRY", "FT": "HUF", "KČ": "CZK", "KC": "CZK", "ZŁ": "PLN", "ZL": "PLN", "¥": "JPY", "₾": "GEL", "₽": "RUB", "₴": "UAH", "₩": "KRW", "฿": "THB", "LEI": "RON", "ЛВ": "BGN", "KN": "HRK", "₪": "ILS", "₹": "INR", "₫": "VND" };
const toEur = (v, c) => { const r = c === "EUR" ? 1 : S.rates?.eur?.[c]; return r ? v / r : null; };
const small = (v, c) => new Intl.NumberFormat("tr-TR", { style: "currency", currency: c, currencyDisplay: "narrowSymbol", minimumFractionDigits: 0, maximumFractionDigits: v < 10 ? 1 : 0 }).format(v);
function fx(v, c = "TRY") {
  const e = v == null ? null : toEur(v, c), usd = S.rates?.eur?.USD;
  if (e == null) return "";
  return [c !== "EUR" && small(e, "EUR"), c !== "USD" && usd && small(e * usd, "USD")].filter(Boolean).join(" / ");
}
const fxTag = (v, c) => { const x = fx(v, c); return x ? `<small class="fx">${x}</small>` : ""; };
const fxIn = (v, c) => { const x = fx(v, c); return fmtMoney(v, c) + (x ? ` (${x})` : ""); };
// Metin içindeki tutarlar: "Kubbe 3.200 HUF" → "Kubbe 3.200 HUF (€8 / $9)".
const FX_CUR = `(?:[A-Z]{3}(?![A-Za-z])|Ft|Kč|zł|TL|lei|kn|лв|[€$£₺¥₾₽₴₩฿₪₹₫])`, FX_NUM = `\\d{1,3}(?:[.\\s\u00a0,]\\d{3})+(?:[.,]\\d{1,2})?|\\d+(?:[.,]\\d{1,2})?`;
const FX_RE = new RegExp(`(?:(${FX_CUR})\\s?)?(${FX_NUM})(?:\\s?[-–]\\s?(${FX_NUM}))?(?:\\s?(${FX_CUR}))?`, "g");
function amounts(text) {
  return [...String(text).matchAll(FX_RE)].map((m) => {
    const c = [m[4], m[1]].filter(Boolean).map((x) => FX_SIGN[x.toUpperCase()] || x.toUpperCase()).find((x) => x === "EUR" || S.rates?.eur?.[x]);
    const n = (x) => Number(x.replace(/[.,\s\u00a0](?=\d{3}(\D|$))/g, "").replace(",", "."));
    return c && { i: m.index, len: m[0].length, c, v: n(m[2]), to: m[3] ? n(m[3]) : null };
  }).filter(Boolean);
}
function fxText(text) {
  let out = String(text ?? "");
  amounts(out).reverse().forEach((a) => {
    const lo = fx(a.v, a.c), hi = a.to != null && fx(a.to, a.c);
    if (lo) out = `${out.slice(0, a.i + a.len)} (${hi ? lo.split(" / ").map((x, k) => `${x}–${hi.split(" / ")[k]}`).join(" / ") : lo})${out.slice(a.i + a.len)}`;
  });
  return out;
}
const fmtNum = (v) => new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(v);
const fmtDur = (m) => (m ? `${Math.floor(m / 60)} sa ${m % 60 ? (m % 60) + " dk" : ""}`.trim() : "");
function fmtWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
const norm = (s) => String(s || "").toLocaleLowerCase("tr").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ı/g, "i");
const BAGS = { none: "Valizsiz", cabin: "Kabin valizi dahil", checked: "20 kg bagaj dahil", both: "Kabin valizi + 20 kg bagaj dahil" };
const MODES = { flight: "Uçak", train: "Tren", any: "İkisi de" };
const FREQ = { daily: "Günde bir", hourly: "Saatte bir" };

function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.setAttribute("role", "status");
  t.textContent = msg;
  document.body.append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}

/* ---------- yerel ayarlar ---------- */
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* özel mod */ } },
};
let cfg = store.get("radar.cfg", { repo: "", branch: "main", token: "" });
const isDemo = () => !(cfg.repo && cfg.token);

/* ---------- GitHub API ---------- */
const b64enc = (str) => { const b = new TextEncoder().encode(str); let s = ""; b.forEach((c) => (s += String.fromCharCode(c))); return btoa(s); };
const b64dec = (b64) => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\n/g, "")), (c) => c.charCodeAt(0)));

const gh = {
  async req(path, opt = {}) {
    const r = await fetch(`https://api.github.com/repos/${cfg.repo}${path}`, {
      cache: "no-store",
      ...opt,
      headers: { Authorization: `Bearer ${cfg.token}`, "X-GitHub-Api-Version": "2022-11-28", Accept: "application/vnd.github+json", ...(opt.headers || {}) },
    });
    if (!r.ok) {
      let msg = `GitHub ${r.status}`;
      try { msg += ": " + (await r.json()).message; } catch { /* */ }
      const e = new Error(msg); e.status = r.status; throw e;
    }
    return r;
  },
  async getJson(path) {
    const r = await this.req(`/contents/${path}?ref=${encodeURIComponent(cfg.branch || "main")}&_=${Date.now()}`);
    const j = await r.json();
    return { data: JSON.parse(b64dec(j.content)), sha: j.sha };
  },
  async getRaw(path) {
    const r = await this.req(`/contents/${path}?ref=${encodeURIComponent(cfg.branch || "main")}&_=${Date.now()}`, { headers: { Accept: "application/vnd.github.raw+json" } });
    return JSON.parse(await r.text());
  },
  async put(path, obj, sha, message) {
    const body = { message, content: b64enc(JSON.stringify(obj, null, 2) + "\n"), branch: cfg.branch || "main" };
    if (sha) body.sha = sha;
    const r = await this.req(`/contents/${path}`, { method: "PUT", body: JSON.stringify(body) });
    return (await r.json()).content.sha;
  },
  async dispatch(trip = "") {
    await this.req(`/actions/workflows/radar.yml/dispatches`, { method: "POST", body: JSON.stringify({ ref: cfg.branch || "main", inputs: { trip } }) });
  },
  async lastRun() {
    const r = await this.req(`/actions/workflows/radar.yml/runs?per_page=1&_=${Date.now()}`);
    return (await r.json()).workflow_runs?.[0] || null;
  },
};

/* ---------- uygulama durumu ---------- */
const S = { rates: null, transit: null, plans: null, planReq: { version: 1, plans: {} }, planReqSha: null, tab: {}, trips: [], tripsSha: null, results: null, hotels: null, hotelTab: {}, settings: {}, settingsSha: null, places: null, run: null, loaded: false, error: null };

async function loadAll() {
  S.error = null;
  try {
    if (isDemo()) {
      const [t, r, h] = await Promise.all([fetch("demo/trips.json").then((x) => x.json()), fetch("demo/results.json").then((x) => x.json()),
        fetch("demo/hotels.json").then((x) => x.json()).catch(() => null)]);
      S.trips = store.get("radar.demoTrips", null) || t.trips;
      S.results = r;
      S.hotels = h;
      S.rates = await fetch("demo/rates.json").then((x) => x.json()).catch(() => null);
      S.transit = await fetch("demo/transit.json").then((x) => x.json()).catch(() => null);
      S.plans = await fetch("demo/plans.json").then((x) => x.json()).catch(() => null);
      S.settings = store.get("radar.demoSettings", {});
    } else {
      const t = await gh.getJson("config/trips.json").catch((e) => { if (e.status === 404) return { data: { trips: [] }, sha: null }; throw e; });
      S.trips = t.data.trips || []; S.tripsSha = t.sha;
      [S.results, S.hotels] = await Promise.all([gh.getRaw("data/results.json").catch(() => null), gh.getRaw("data/hotels.json").catch(() => null)]);
      await loadPlans();
      const s = await gh.getJson("config/settings.json").catch(() => ({ data: {}, sha: null }));
      S.settings = s.data; S.settingsSha = s.sha;
      pollRun();
    }
  } catch (e) {
    S.error = e.message;
  }
  S.loaded = true;
}

async function loadPlans() {
  const [d, q, a, fxr] = await Promise.all([gh.getRaw("data/plans.json").catch(() => null), gh.getJson("config/plans.json").catch(() => null), gh.getRaw("data/transit.json").catch(() => null), gh.getRaw("data/rates.json").catch(() => null)]);
  S.rates = fxr || S.rates;
  S.transit = a || S.transit;
  S.plans = d;
  if (q) { S.planReq = q.data; S.planReqSha = q.sha; }
}

async function loadPlaces() {
  if (S.places) return S.places;
  const j = await fetch("locations.json").then((r) => r.json());
  S.places = j.places.map(([id, label, cc, codes, kind, sub, rail]) => ({ id, label, cc, codes: codes.split(" "), kind, sub, rail, key: norm(`${label} ${codes} ${sub} ${rail}`) }));
  return S.places;
}

/* Yazma işlemleri sıraya alınır: art arda yapılan kayıtlar birbirini beklemeden çakışmaz.
   Depodaki dosya bu arada değişmişse (409) güncel sürümü alıp bir kez daha yazar. */
let writeChain = Promise.resolve();
function queued(fn) {
  const p = writeChain.then(fn, fn);
  writeChain = p.catch(() => {});
  return p;
}
async function putWithRetry(path, obj, shaKey, message) {
  try {
    S[shaKey] = await gh.put(path, obj, S[shaKey], message);
  } catch (e) {
    if (![409, 422].includes(e.status)) throw e;
    S[shaKey] = (await gh.getJson(path).catch(() => ({ sha: null }))).sha;
    S[shaKey] = await gh.put(path, obj, S[shaKey], message);
  }
}
function saveTrips(message) {
  if (isDemo()) { store.set("radar.demoTrips", S.trips); return Promise.resolve(); }
  return queued(async () => {
    await putWithRetry("config/trips.json", { version: 1, trips: S.trips }, "tripsSha", message);
    setTimeout(pollRun, 6000);
  });
}

/* ---------- tarama durumu ---------- */
let pollTimer = null;
async function pollRun() {
  if (isDemo()) return;
  clearTimeout(pollTimer);
  try {
    const run = await gh.lastRun();
    const was = S.run && ["queued", "in_progress"].includes(S.run.status);
    S.run = run;
    const running = run && ["queued", "in_progress", "waiting", "pending"].includes(run.status);
    renderStatus();
    if (running) pollTimer = setTimeout(pollRun, 15000);
    else if (was) {
      S.results = await gh.getRaw("data/results.json").catch(() => S.results);
      S.hotels = await gh.getRaw("data/hotels.json").catch(() => S.hotels);
      await loadPlans();
      toast(run.conclusion === "success" ? "Tarama bitti, sonuçlar güncellendi." : "Tarama hatayla bitti. Ayrıntı GitHub Actions sayfasında.", run.conclusion !== "success");
      route();
    }
  } catch { /* durum bilgisi alınamadı, sessiz geç */ }
}
function renderStatus() {
  const el = $("#status");
  const running = S.run && ["queued", "in_progress", "waiting", "pending"].includes(S.run.status);
  el.classList.toggle("running", !!running);
  if (isDemo()) el.textContent = "Demo";
  else if (running) el.textContent = "Taranıyor…";
  else if (S.results?.generated_at) el.textContent = `Son tarama ${fmtWhen(S.results.generated_at)}`;
  else el.textContent = "";
}

/* ---------- yardımcılar ---------- */
const resultFor = (id) => S.results?.trips?.find((t) => t.id === id);
const cur = () => S.results?.currency || S.settings.currency || "TRY";
const MODULES = { travel: "Yolculuk", hotels: "Konaklama", itinerary: "Gezi planı" };
const hasMod = (t, m) => t[m] !== false && (m !== "hotels" || S.settings?.hotels?.enabled !== false);
const routeText = (t) => (hasMod(t, "travel") ? [t.route.origins, ...t.route.stops.map((s) => s.places), t.route.destinations] : t.route.stops.map((s) => s.places))
  .map((ps) => ps.map((p) => p.label).join(" / ") || "?").join(" → ");

function windowText(t) {
  const w = t.window;
  if (!hasMod(t, "travel")) return fmtRange(w.start, toISO(addDays(parseISO(w.start), totalDays(t) - 1)));
  if (w.mode === "month") { const [y, m] = w.month.split("-").map(Number); return `${MONTHS_LONG[m - 1]} ${y} boyunca`; }
  return `${fmtRange(w.start, w.end)} aralığı`;
}
const totalDays = (t) => t.route.stops.reduce((a, s) => a + Number(s.stay_days || 0), 0) - (t.route.stops.length - 1);

/* ---------- fiyat geçmişi ---------- */
// Her gün için o günkü son taramanın en uygun toplamı (data/history.json'dan).
function trendInfo(r) {
  const pts = (r?.trend || []).filter((x) => x && x.p > 0);
  if (pts.length < 2) return pts.length ? { pts } : null;
  const last = pts[pts.length - 1], prev = pts[pts.length - 2];
  const diff = last.p - prev.p;
  const pct = prev.p ? (diff / prev.p) * 100 : 0;
  let low = pts[0];
  pts.forEach((x) => { if (x.p < low.p) low = x; });
  const gap = Math.round((parseISO(last.t) - parseISO(prev.t)) / 86400000);
  return { pts, last, prev, diff, pct, low, since: gap === 1 ? "dünden beri" : `önceki kayda göre (${fmtDate(prev.t)})` };
}

const fmtPct = (v) => new Intl.NumberFormat("tr-TR", { maximumFractionDigits: Math.abs(v) < 10 ? 1 : 0 }).format(Math.abs(v));

function deltaHtml(ti, curr) {
  if (!ti?.prev) return "";
  if (Math.abs(ti.diff) < 1) return `<span class="delta flat"><span aria-hidden="true">＝</span> Değişmedi</span> <span class="since">${ti.since}</span>`;
  const down = ti.diff < 0;
  return `<span class="delta ${down ? "down" : "up"}"><span aria-hidden="true">${down ? "▼" : "▲"}</span> ${fmtMoney(Math.abs(ti.diff), curr)} ${down ? "düştü" : "arttı"} (%${fmtPct(ti.pct)})</span> <span class="since">${ti.since}</span>`;
}

// Liste kartı için küçük eğri: gri geçmiş, pembe nokta = bugünkü fiyat. En az 3 gün olunca çizilir.
function miniTrend(ti) {
  if (!ti || ti.pts.length < 3) return "";
  const pts = ti.pts.slice(-14), w = 96, h = 26, pad = 4;
  const ys = pts.map((x) => x.p), lo = Math.min(...ys), hi = Math.max(...ys);
  const X = (i) => pad + (i / (pts.length - 1)) * (w - 2 * pad);
  const Y = (v) => (hi === lo ? h / 2 : pad + ((hi - v) / (hi - lo)) * (h - 2 * pad));
  const line = pts.map((x, i) => `${X(i).toFixed(1)},${Y(x.p).toFixed(1)}`).join(" ");
  const li = pts.length - 1;
  return `<svg class="mini" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Son ${pts.length} günün fiyatı: en düşük ${fmtMoney(lo, cur())}, en yüksek ${fmtMoney(hi, cur())}, şimdi ${fmtMoney(ys[li], cur())}">
    <polyline points="${line}" fill="none" stroke="var(--ink-2)" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${X(li).toFixed(1)}" cy="${Y(ys[li]).toFixed(1)}" r="3.5" fill="var(--magenta)" stroke="var(--paper)" stroke-width="1.5"/>
  </svg>`;
}

function listTrend(r) {
  const ti = trendInfo(r);
  if (!ti?.prev || !r?.headline) return "";
  return `<div class="trend-row"><p>${deltaHtml(ti, cur())}</p>${miniTrend(ti)}</div>`;
}

function historyHtml(r, curr) {
  const ti = trendInfo(r);
  if (!ti) return "";
  let html = `<section class="history"><h3>Fiyat geçmişi</h3>`;
  if (!ti.prev) return html + `<p>İlk kayıt ${fmtDate(ti.pts[0].t)}: ${fmtMoney(ti.pts[0].p, curr)}. Grafik ertesi günün taramasından sonra oluşur.</p></section>`;
  const lowTxt = ti.low === ti.last ? "Şu anki fiyat, takip başladığından beri en düşüğü." : `Takip başladığından beri en düşük: ${fxIn(ti.low.p, curr)} (${fmtDate(ti.low.t)}).`;
  html += `<p class="hdelta">${deltaHtml(ti, curr)}</p><p>${lowTxt}</p>
    <div class="tchart" id="tchart"></div>
    <p class="hnote">Her gün o günkü son taramadaki en uygun seçeneğin toplamı. Seyahatin şehir, tarih ya da süre ayarını değiştirirsen geçmiş baştan başlar.</p>
    <details class="htable"><summary>Tablo olarak gör</summary><table><thead><tr><th>Gün</th><th>Fiyat</th><th>Değişim</th><th>En uygun tarihler</th></tr></thead><tbody>${ti.pts.slice().reverse().map((x, i, arr) => {
      const p = arr[i + 1];
      const d = p ? x.p - p.p : null;
      return `<tr><td>${fmtDate(x.t)}</td><td>${fmtMoney(x.p, curr)}</td><td>${d == null ? "–" : Math.abs(d) < 1 ? "0" : `${d < 0 ? "▼" : "▲"} ${fmtMoney(Math.abs(d), curr)}`}</td><td>${x.s ? fmtRange(x.s, x.e) : "–"}</td></tr>`;
    }).join("")}</tbody></table></details></section>`;
  return html;
}

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

let trendData = null;
function drawTrend(r = trendData) {
  trendData = r;
  const box = $("#tchart");
  const ti = trendInfo(r);
  if (!box || !ti?.prev) return;
  const curr = cur(), pts = ti.pts;
  const W = Math.max(280, box.clientWidth), H = 170, L = 62, R = 18, T = 16, B = 28;
  const t0 = parseISO(pts[0].t).getTime(), t1 = parseISO(pts[pts.length - 1].t).getTime();
  const X = (iso) => L + ((parseISO(iso).getTime() - t0) / (t1 - t0 || 1)) * (W - L - R);
  const ys = pts.map((x) => x.p);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || hi * 0.1;
  lo -= span * 0.35; hi += span * 0.1;  // altta "en düşük" etiketine yer kalsın
  const step = niceStep((hi - lo) / 3);
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const Y = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
  let g = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Fiyat geçmişi: ${pts.length} gün, en düşük ${fmtMoney(ti.low.p, curr)}, şimdi ${fmtMoney(ti.last.p, curr)}">`;
  ticks.forEach((v) => {
    g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="gl"/><text x="${L - 8}" y="${Y(v) + 4}" class="yl">${fmtMoney(v, curr)}</text>`;
  });
  const xl = [0, pts.length - 1];
  if (pts.length >= 5 && W > 340) xl.splice(1, 0, Math.floor((pts.length - 1) / 2));
  xl.forEach((i, k) => {
    const anchor = k === 0 ? "start" : k === xl.length - 1 ? "end" : "middle";
    g += `<text x="${X(pts[i].t)}" y="${H - 8}" class="xl" text-anchor="${anchor}">${fmtDate(pts[i].t)}</text>`;
  });
  g += `<polyline class="ln" points="${pts.map((x) => `${X(x.t).toFixed(1)},${Y(x.p).toFixed(1)}`).join(" ")}"/>`;
  if (pts.length <= 31) pts.slice(0, -1).forEach((x) => { g += `<circle class="pt" cx="${X(x.t)}" cy="${Y(x.p)}" r="4"/>`; });
  const last = ti.last;
  g += `<circle class="now" cx="${X(last.t)}" cy="${Y(last.p)}" r="5.5"/>`;
  g += `<text class="lab" x="${X(last.t)}" y="${Y(last.p) - 12}" text-anchor="end">Şimdi ${fmtMoney(last.p, curr)}</text>`;
  if (ti.low !== last) {
    const lx = X(ti.low.t), anchor = lx < L + 60 ? "start" : lx > W - R - 60 ? "end" : "middle";
    g += `<circle class="lowring" cx="${lx}" cy="${Y(ti.low.p)}" r="8"/><text class="lab low" x="${lx}" y="${Y(ti.low.p) + 24}" text-anchor="${anchor}">en düşük ${fmtMoney(ti.low.p, curr)}</text>`;
  }
  g += `<line class="cross" x1="0" x2="0" y1="${T - 8}" y2="${H - B}" visibility="hidden"/>`;
  g += `<rect class="hit" x="${L - 10}" y="0" width="${W - L - R + 20}" height="${H}" tabindex="0" aria-label="Günlere göre fiyat; ok tuşlarıyla gezin"/></svg><div class="ttip" hidden></div>`;
  box.innerHTML = g;

  const svg = box.querySelector("svg"), cross = box.querySelector(".cross"), tip = box.querySelector(".ttip"), hit = box.querySelector(".hit");
  let cur_i = pts.length - 1;
  const show = (i) => {
    cur_i = Math.max(0, Math.min(pts.length - 1, i));
    const x = pts[cur_i], px = X(x.t);
    cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
    const p = pts[cur_i - 1];
    const d = p ? x.p - p.p : null;
    tip.innerHTML = `<b>${fmtMoney(x.p, curr)}</b>${fxTag(x.p, curr)}<span>${fmtDate(x.t)} ${fmtDow(x.t)} taraması</span>${x.s ? `<span>En uygun: ${fmtRange(x.s, x.e)}</span>` : ""}${d == null ? "" : `<span>${Math.abs(d) < 1 ? "Önceki güne göre değişmedi" : `Önceki güne göre ${d < 0 ? "▼" : "▲"} ${fmtMoney(Math.abs(d), curr)}`}</span>`}`;
    tip.hidden = false;
    const tw = tip.offsetWidth;
    tip.style.left = `${Math.min(Math.max(px - tw / 2, 0), W - tw)}px`;
    tip.style.top = `${Math.max(Y(x.p) - tip.offsetHeight - 14, 0)}px`;
  };
  const hide = () => { cross.setAttribute("visibility", "hidden"); tip.hidden = true; };
  const nearest = (ev) => {
    const rect = svg.getBoundingClientRect(), px = ev.clientX - rect.left;
    let best = 0;
    pts.forEach((x, i) => { if (Math.abs(X(x.t) - px) < Math.abs(X(pts[best].t) - px)) best = i; });
    return best;
  };
  hit.addEventListener("pointermove", (ev) => show(nearest(ev)));
  hit.addEventListener("pointerdown", (ev) => show(nearest(ev)));
  hit.addEventListener("pointerleave", (ev) => { if (ev.pointerType === "mouse") hide(); });
  hit.addEventListener("focus", () => show(cur_i));
  hit.addEventListener("blur", hide);
  hit.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowLeft") { show(cur_i - 1); ev.preventDefault(); }
    if (ev.key === "ArrowRight") { show(cur_i + 1); ev.preventDefault(); }
  });
}

/* ---------- liste ---------- */
function renderList() {
  setChrome("Bilet Radarı", false, "list");
  let html = "";
  if (isDemo()) html += `<p class="banner">Demo verisi gösteriliyor. Kendi taramanı başlatmak için <a href="#/settings">Ayarlar</a>'dan GitHub deposunu bağla.</p>`;
  if (S.error) html += `<p class="banner">Veriler okunamadı: ${esc(S.error)}. <a href="#/settings">Bağlantıyı kontrol et</a>.</p>`;
  for (const e of S.results?.config_errors || []) html += `<p class="banner">“${esc(e.name || e.trip_id)}” taranamadı: ${esc(e.error)}</p>`;
  if (!S.trips.length) {
    view.innerHTML = html + `<div class="empty"><h2>Henüz seyahat yok</h2><p>Tarih aralığını, şehirleri ve konaklama süresini gir; radar her gün en uygun gidiş-dönüş günlerini arasın.</p><a class="btn accent" href="#/new">Seyahat ekle</a></div>`;
    return;
  }
  html += `<ul class="trips">`;
  for (const t of S.trips) {
    const r = resultFor(t.id), h = r?.headline;
    html += `<li><a class="trip ${t.active === false ? "inactive" : ""}" href="#/trip/${encodeURIComponent(t.id)}">
      <h2>${esc(t.name)}</h2>
      <div class="price">${!hasMod(t, "travel") ? `<small>${Object.keys(MODULES).filter((m) => hasMod(t, m)).map((m) => MODULES[m]).join(" ve ")}</small>` : h ? `<b>${fmtMoney(h.total, cur())}</b>${fxTag(h.total, cur())}<small>${fmtRange(h.start, h.end)}, ${h.total_days} gün</small>` : `<small>${t.active === false ? "Duraklatıldı" : r?.message ? "Sonuç yok" : "Tarama bekleniyor"}</small>`}</div>
      <div class="route">${esc(routeText(t))}</div>
      <div class="when">${esc(windowText(t))}, ${totalDays(t)} gün${t.frequency === "hourly" ? ", saatlik kontrol" : ""}</div>
      ${listTrend(r)}
    </a></li>`;
  }
  view.innerHTML = html + `</ul>`;
}

/* ---------- detay ---------- */
function ribbon(r, curr) {
  const cals = r?.calendars || [];
  if (!cals.length || !r.window) return "";
  const dates = new Set();
  cals.forEach((c) => Object.keys(c.prices).forEach((d) => dates.add(d)));
  const cols = [...dates].sort();
  if (!cols.length) return "";
  // aradaki boş günleri de göster
  const all = [];
  for (let d = parseISO(cols[0]); d <= parseISO(cols[cols.length - 1]); d = addDays(d, 1)) all.push(toISO(d));
  const head = r.headline;
  const picks = new Set((head?.legs || []).map((l, i) => `${l.from_label}|${l.to_label}|${l.date}`));
  const lastLeg = Math.max(...cals.map((c) => c.leg));
  const gridCols = `auto repeat(${all.length}, minmax(48px, 1fr))`;
  let h = `<div class="ribbon-wrap"><div class="ribbon" style="grid-template-columns:${gridCols}" role="table" aria-label="Gün gün en düşük fiyatlar">`;
  const at = (row, col) => `grid-row:${row};grid-column:${col}`;
  h += `<div class="lbl" style="${at(1, 1)}" role="columnheader"></div>`;
  all.forEach((d, ci) => {
    const dow = parseISO(d).getUTCDay();
    h += `<div class="dhead ${dow === 0 || dow === 6 ? "we" : ""}" style="${at(1, ci + 2)}" role="columnheader"><b>${parseISO(d).getUTCDate()}</b>${fmtDow(d)}</div>`;
  });
  const si = all.indexOf(r.window.start), ei = all.indexOf(r.window.end);
  if (si >= 0 || ei >= 0) h += `<div class="band" style="grid-row:1;grid-column:${2 + Math.max(si, 0)} / ${2 + (ei >= 0 ? ei : all.length - 1) + 1}" title="Seçtiğin aralık"></div>`;
  cals.forEach((c, ri) => {
    const vals = Object.values(c.prices).filter((v) => v != null).sort((a, b) => a - b);
    const q = (p) => vals[Math.floor(p * (vals.length - 1))];
    const [q1, q2, q3] = [q(0.25), q(0.5), q(0.75)];
    const min = vals[0];
    const name = c.leg === 0 ? "Gidiş" : c.leg === lastLeg ? "Dönüş" : `${c.leg + 1}. bacak`;
    h += `<div class="lbl" style="${at(ri + 2, 1)}" role="rowheader" title="${esc(c.from)} → ${esc(c.to)}"><span><b>${name}</b><br>${esc(c.to)}${c.mode === "train" ? " (tren)" : ""}</span></div>`;
    all.forEach((d, ci) => {
      const v = c.prices[d];
      const pos = at(ri + 2, ci + 2);
      if (!(d in c.prices)) { h += `<div class="cell" style="${pos}" role="cell" aria-label="${fmtDate(d)} aranmadı"></div>`; return; }
      if (v == null) { h += `<div class="cell na" style="${pos}" role="cell" aria-label="${fmtDate(d)} fiyat yok">–</div>`; return; }
      const cls = v <= q1 ? "p4" : v <= q2 ? "p3" : v <= q3 ? "p2" : "p1";
      const pick = picks.has(`${c.from}|${c.to}|${d}`);
      h += `<div class="cell ${cls} ${v === min ? "min" : ""} ${pick ? "pick" : ""}" style="${pos}" role="cell" data-row="${ri}" data-pick="${pick ? 1 : 0}" aria-label="${fmtDate(d)} ${fmtMoney(v, curr)}">${fmtNum(v)}</div>`;
    });
  });
  h += `<svg class="route" aria-hidden="true"></svg></div></div>
    <div class="legend"><span><i style="background:var(--water-4)"></i>Ucuz</span><span><i style="background:var(--water-1)"></i>Pahalı</span><span><i style="box-shadow:inset 0 0 0 2px var(--magenta)"></i>Satırın en ucuzu</span><span><i style="background:var(--magenta)"></i>Önerilen seyahat</span><span><i style="background:var(--ink);height:3px"></i>Seçtiğin aralık</span></div>`;
  return h;
}

let ribbonScrolled = null;
function drawRoute() {
  const rib = $(".ribbon");
  if (!rib) return;
  const svg = $("svg.route", rib);
  const picks = $$('.cell[data-pick="1"]', rib);
  // önerilen seyahat ekranda görünsün diye şeridi ilk açılışta oraya kaydır
  const wrap = rib.parentElement;
  if (picks.length && ribbonScrolled !== location.hash) {
    ribbonScrolled = location.hash;
    const lbl = $(".lbl", rib).getBoundingClientRect().width;
    wrap.scrollLeft = Math.max(0, picks[0].offsetLeft - lbl - 60);
  }
  if (picks.length < 2) { svg.innerHTML = ""; return; }
  const base = rib.getBoundingClientRect();
  const box = (c) => { const b = c.getBoundingClientRect(); return { x: b.left - base.left + b.width / 2, top: b.top - base.top, bottom: b.bottom - base.top }; };
  // seyir haritasındaki rota gibi: satırlar arasındaki boşluktan geçen magenta çizgi
  let d = "";
  for (let i = 1; i < picks.length; i++) {
    const a = box(picks[i - 1]), b = box(picks[i]);
    const y = (a.bottom + b.top) / 2, r = Math.min(6, Math.abs(b.x - a.x) / 2);
    const dir = b.x >= a.x ? 1 : -1;
    d += `M${a.x},${a.bottom} L${a.x},${y - r} Q${a.x},${y} ${a.x + dir * r},${y} L${b.x - dir * r},${y} Q${b.x},${y} ${b.x},${y + r} L${b.x},${b.top} `;
  }
  svg.setAttribute("width", rib.scrollWidth);
  svg.setAttribute("height", rib.scrollHeight);
  svg.innerHTML = `<path d="${d}" fill="none" stroke="#b4166f" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>`;
}

function legHtml(l, curr) {
  const off = l.arrive_day_offset ? ` (+${l.arrive_day_offset})` : "";
  const times = l.depart ? `, ${l.depart} → ${l.arrive || "?"}${off}` : "";
  const bits = [`${l.origin} → ${l.destination}`, l.carrier, l.stops ? `${l.stops} aktarma` : (l.mode !== "train" ? "direkt" : ""), fmtDur(l.duration_min)].filter(Boolean);
  const warn = l.bags_included === false ? `<div class="warn">Valiz ücreti bu fiyata dahil değil</div>` : "";
  const note = l.note ? `<div class="ld">${esc(l.note)}</div>` : "";
  const unpriced = l.provider === "none";
  const linkText = { none: "Tren seferlerine bak", manual: "Tren seferlerine bak", flixbus: "FlixBus'ta aç", kiwi: "Kiwi.com'da aç", enuygun: "Enuygun'da aç", google: "Google Flights'ta aç", serpapi: "Google Flights'ta aç" }[l.provider]
    || (l.mode === "flight" ? "Bilet sitesinde aç" : "Bilet sitesinde aç");
  const link = l.link ? `<a href="${esc(l.link)}" target="_blank" rel="noopener">${linkText}</a>` : "";
  const eur = unpriced ? "" : fxTag(l.price, curr);
  const tag = l.mode === "bus" ? `<span class="ltag">Otobüs</span>` : l.provider === "manual" ? `<span class="ltag">Elle girildi</span>`
    : l.provider === "kiwi" ? `<span class="ltag">Kiwi fiyatı</span>` : l.provider === "enuygun" ? `<span class="ltag">Enuygun fiyatı</span>` : "";
  return `<li class="${l.mode}${l.provider === "manual" ? " manual" : ""}"><div class="lt">${fmtDate(l.date)} ${fmtDow(l.date)}${esc(times)}</div>
    <div class="lp">${unpriced ? "Fiyat yok" : fmtMoney(l.price, curr)}${eur}</div>
    <div class="ld">${tag}${esc(bits.join(", "))}</div>${note}${checkHtml(l, curr)}${refHtml(l, curr)}${warn}${scheduleHtml(l)}${altHtml(l)}${link}</li>`;
}

const SOURCES = { kiwi: "Kiwi", enuygun: "Enuygun", google: "Google Flights", serpapi: "Google Flights" };
function checkHtml(l, curr) {
  const c = l.check;
  if (!c) return "";
  if (!c.ok) return `<div class="ld">Enuygun ile canlı karşılaştırma yapılamadı.</div>`;
  const at = new Date(c.at).toLocaleString("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const p = Object.entries(c.prices).sort((a, b) => a[1] - b[1]).map(([k, v]) => `${SOURCES[k] || k} ${fxIn(v, curr)}`);
  if (!c.prices.enuygun) p.push("Enuygun'da uygun uçuş yok");
  return `<div class="ld">O günün en ucuzu: ${esc(p.join(", "))} (${esc(at)})</div>`;
}

function refHtml(l, curr) {
  const r = l.ref;
  if (!r) return "";
  const at = new Date(r.at).toLocaleString("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const p = [];
  if (r.same != null) p.push(`bu uçuş ${fxIn(r.same, curr)}`);
  if (r.same == null || r.low < r.same) p.push(`en ucuz ${fxIn(r.low, curr)}${r.carrier ? ` ${r.carrier}` : ""}`);
  return `<div class="ld">Google Flights: ${esc(p.join(", "))}. Valiz ücreti hariç olabilir, toplama katılmaz (${esc(at)})</div>`;
}

function altHtml(l) {
  const a = l.alt_links || [];
  if (!a.length) return "";
  return `<div class="alt"><p>Kiwi ve Enuygun aracıdır, ödeme adımında servis bedeli ekleyebilir. Almadan önce havayolunun sitesine de bak.</p>${a.map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>`).join("")}</div>`;
}

function scheduleHtml(l) {
  const s = l.schedule || [];
  if (!s.length) return "";
  const rows = s.map((x) => `<li><b>${esc(x.dep)} → ${esc(x.arr)}${x.day_offset ? ` (+${x.day_offset})` : ""}</b> ${esc(x.name)}<span>${esc(x.from)} → ${esc(x.to)}</span></li>`).join("");
  return `<details class="sched"><summary>Direkt tren saatleri (${s.length})</summary><ul>${rows}</ul><p>Saatler Transitous tarifesinden; fiyat içermez. Bileti operatörün sitesinden al.</p></details>`;
}

function renderDetail(id) {
  const t = S.trips.find((x) => x.id === id);
  if (!t) { location.hash = "#/"; return; }
  setChrome(t.name, true, "list");
  const r = resultFor(id), curr = cur();
  const h = r?.headline;
  const td = totalDays(t);
  const variation = Number(t.stay_variation || 0);
  const alt = variation ? ` (${[...Array(variation)].map((_, i) => [td - i - 1, td + i + 1]).flat().filter((x) => x > 0).sort((a, b) => a - b).join(", ")} gün de deneniyor)` : "";
  const mods = Object.keys(MODULES).filter((m) => hasMod(t, m));
  const tab = mods.includes(S.tab[id]) ? S.tab[id] : mods[0];
  const travel = hasMod(t, "travel");
  let html = `<section class="detail-head"><h2>${esc(t.name)}</h2>
    <p>${esc(routeText(t))}</p>
    ${!travel ? `<p>${esc(windowText(t))}, ${td} gün</p>` : `<p>${esc(windowText(t))}${t.flex_days ? `, ±${t.flex_days} gün esneklik` : ""}, ${td} gün${alt}</p>
    <p>${BAGS[t.bags || "checked"]}, ${t.passengers || 1} yolcu${t.target_price ? `, hedef ${fxIn(t.target_price, curr)}` : ""}</p>
    <p>${t.frequency === "hourly" ? "Saatte bir kontrol ediliyor" : `Günde bir kontrol ediliyor (${String(S.settings.daily_hour ?? 6).padStart(2, "0")}:00 sonrası)`}</p>`}`;
  if (h) html += `<div class="headline"><b>${fmtMoney(h.total, curr)}</b>${fxTag(h.total, curr)}<span>${fmtRange(h.start, h.end)}, ${fmtDow(h.start)}–${fmtDow(h.end)}, ${h.total_days} gün</span></div>`;
  html += `<div class="row" style="margin-top:12px">
      <button class="btn primary" id="scan">Şimdi tara</button>
      <a class="btn" href="#/edit/${encodeURIComponent(t.id)}">Düzenle</a>
      <button class="btn ghost" id="toggle">${t.active === false ? "Taramayı sürdür" : "Duraklat"}</button>
    </div></section>`;
  if (!r) html += `<p class="banner">Bu seyahat henüz taranmadı. Kaydettikten sonra tarama birkaç dakika içinde başlar.</p>`;
  else if (r.message) html += `<p class="banner">${esc(r.message)}</p>`;
  if (r?.stale) html += `<p class="banner">Bu sonuçlar ${fmtWhen(r.searched_at)} tarihli, seyahat duraklatılmış.</p>`;
  if (r?.partial) html += `<p class="banner">Sorgu sınırı dolduğu için bazı tarihler taranamadı. Ayarlar'dan sınırı artırabilir ya da esnekliği azaltabilirsin.</p>`;
  if (mods.length > 1) html += `<div class="seg mtabs" role="group" aria-label="Bölüm">${mods.map((m) => `<button type="button" data-mtab="${m}" aria-pressed="${m === tab}">${MODULES[m]}</button>`).join("")}</div>`;
  html += `<div class="mod" data-mod="travel" ${tab === "travel" ? "" : "hidden"}>`;
  if (travel) html += ribbon(r, curr) + historyHtml(r, curr);

  const hasAlt = [t.route.origins, ...t.route.stops.map((x) => x.places), t.route.destinations].some((l) => l.length > 1);
  (r?.groups || []).forEach((g, gi) => {
    const parts = [];
    if (g.is_base) parts.push("istediğin süre");
    parts.push(g.flex ? `tarihler ±${t.flex_days} gün esnetilmiş` : "seçtiğin aralıkta");
    const desc = parts.join(", ");
    const howMany = g.count > g.options.length ? `${g.count} olasılıktan en uygun ${g.options.length} tanesi.` : `${g.count} olasılığın hepsi.`;
    html += `<section class="group"><h3>${g.total_days} gün</h3><p>${desc[0].toLocaleUpperCase("tr") + desc.slice(1)}. ${howMany}</p>`;
    g.options.forEach((o, oi) => {
      const multi = o.stays.length > 1 ? `, konaklama ${o.stays.join(" + ")} gün` : "";
      const places = hasAlt ? `, ${o.places.join(" → ")}` : "";
      html += `<details class="opt" ${gi === 0 && oi === 0 ? "open" : ""}><summary>
          <span class="dates">${fmtRange(o.start, o.end)}</span>
          <span class="total">${fmtMoney(o.total, curr)}${fxTag(o.total, curr)}</span>
          <span class="sub">${fmtDow(o.start)}–${fmtDow(o.end)}${multi}${esc(places)}${o.bags_included ? "" : ", valiz kısmen hariç"}${o.missing_prices ? ", tren fiyatı hariç" : ""}</span>
        </summary><ul class="legs">${o.legs.map((l) => legHtml(l, curr)).join("")}</ul></details>`;
    });
    html += `</section>`;
  });

  html += `</div><div class="mod" data-mod="hotels" id="hotels" ${tab === "hotels" ? "" : "hidden"}>${hotelsHtml(t, r)}</div>
    <div class="mod" data-mod="itinerary" id="itin" ${tab === "itinerary" ? "" : "hidden"}>${hasMod(t, "itinerary") ? planHtml(t, r) : ""}</div>`;

  if (S.results) {
    const res = S.results;
    const errs = (res.errors || []).filter((e) => e.trip_id === id);
    html += `<div class="meta">
      <p>${r?.searched_at ? `Taranma: ${fmtWhen(r.searched_at)}. ` : ""}${r?.query_count ? `${r.query_count} gün/güzergah sorgulandı. ` : ""}${res.mock ? "Fiyatlar demo amaçlı üretildi. " : ""}</p>
      ${(res.notes || []).length ? `<ul>${res.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
      ${errs.length ? `<details><summary>${errs.length} sorgu başarısız oldu</summary><ul>${errs.map((e) => `<li>${esc(e.route)} ${fmtDate(e.date)}, ${esc(e.provider)}: ${esc(e.error)}</li>`).join("")}</ul></details>` : ""}
      <p style="margin-top:18px"><button class="btn danger" id="del">Seyahati sil</button></p>
    </div>`;
  }
  view.innerHTML = html;
  requestAnimationFrame(drawRoute);
  requestAnimationFrame(() => drawTrend(r));
  bindHotelTabs(t, r);
  bindPlan(t, r);
  $$("[data-mtab]").forEach((b) => (b.onclick = () => openTab(t.id, b.dataset.mtab)));

  $("#scan").onclick = async (ev) => {
    if (isDemo()) { toast("Demo modunda tarama yapılamaz. Önce Ayarlar'dan depoyu bağla.", true); return; }
    ev.target.disabled = true;
    try { await queued(() => gh.dispatch(t.id)); toast("Tarama sıraya alındı. Önündeki taramalar bitince başlar."); setTimeout(pollRun, 5000); }
    catch (e) { toast(e.message, true); }
    ev.target.disabled = false;
  };
  $("#toggle").onclick = async () => {
    t.active = t.active === false;
    try { await saveTrips(`${t.name}: ${t.active ? "tarama sürdürüldü" : "duraklatıldı"}`); toast(t.active ? "Tarama sürdürülüyor." : "Duraklatıldı."); route(); }
    catch (e) { t.active = !t.active; toast(e.message, true); }
  };
  const del = $("#del");
  if (del) del.onclick = async () => {
    if (!confirm(`“${t.name}” silinsin mi?`)) return;
    const before = S.trips;
    S.trips = S.trips.filter((x) => x.id !== id);
    try { await saveTrips(`${t.name} silindi`); toast("Seyahat silindi."); location.hash = "#/"; }
    catch (e) { S.trips = before; toast(e.message, true); }
  };
}

function openTab(id, m) {
  S.tab[id] = m;
  $$("[data-mtab]").forEach((x) => x.setAttribute("aria-pressed", x.dataset.mtab === m));
  $$(".mod").forEach((x) => (x.hidden = x.dataset.mod !== m));
  if (m === "travel") { drawRoute(); drawTrend(); }
  if (m === "hotels") drawHotelMap(S.trips.find((x) => x.id === id), S.results?.trips?.find((x) => x.id === id));
  if (m === "itinerary") drawPlanMap(S.trips.find((x) => x.id === id));
}

/* ---------- gezi planı ---------- */
// Seçilen otel bu cihazda tutulur; plan istenince otelin bilgisi isteğin içine kopyalanır.
const picks = () => store.get("radar.hotelPick", {});
// En uygun tarih değişince otel anahtarı da değişir; aynı şehirde daha önce seçilen otel listede varsa o geçerli kalır.
const pickName = (key) => {
  const all = picks(), names = S.hotels?.stays?.[key]?.hotels?.map((h) => h.name) || [];
  if (key in all) return all[key];
  return Object.entries(all).reverse().find(([k, n]) => n && k.split("|")[0] === key.split("|")[0] && names.includes(n))?.[1];
};
const pickedHotel = (key) => S.hotels?.stays?.[key]?.hotels?.find((h) => h.name === pickName(key));
const planTimes = (id) => store.get("radar.planTimes", {})[id] || {};

// Planın dayandığı duraklar: yolculuk varsa en uygun seçeneğin saatleri, yoksa elle girilen saatler.
function planStays(t, r) {
  const o = r?.headline || r?.fixed;
  if (!o) return [];
  const legs = o.legs, tm = planTimes(t.id);
  return t.route.stops.map((s, i) => {
    const a = legs[i], b = legs[i + 1];
    if (!a || !b) return null;
    const place = s.places.find((p) => p.label === o.places?.[i + 1]) || s.places[0];
    const cin = toISO(addDays(parseISO(a.date), Number(a.arrive_day_offset) || 0));
    const mode = (l) => (!l.mode || l.provider === "none" && !l.depart ? null : l.mode === "flight" ? "flight" : "train");
    const text = (l) => [l.carrier, (l.note || "").split(",")[0].length < 30 ? (l.note || "").split(",")[0] : "", l.origin && `${l.origin} → ${l.destination}`].filter(Boolean).join(", ");
    const key = (r.hotel_stays || []).find((x) => x.stop === i)?.key;
    const h = key && pickedHotel(key);
    return {
      label: place.label, city: place.rail || place.label, key,
      arrive: `${cin}T${a.arrive || tm[`a${i}`] || "12:00"}`, depart: `${b.date}T${b.depart || tm[`d${i}`] || "18:00"}`,
      in_mode: mode(a), out_mode: mode(b), in_text: a.mode ? text(a) : "", out_text: b.mode ? text(b) : "", needA: !a.arrive, needD: !b.depart,
      hotel: h ? { name: h.name, lat: h.lat, lng: h.lng, airport: h.airport, station: h.station } : null,
    };
  }).filter(Boolean);
}
const planBody = (stays) => stays.map(({ key, needA, needD, ...s }) => s);
const KIND = { arrive: "Varış", move: "Ulaşım", hotel: "Konaklama", sight: "", meal: "Yemek", free: "Mola", outlet: "Outlet", trip: "Günübirlik", depart: "Dönüş" };

// "Tu-Su 10:00-18:00" gibi saatleri Türkçe gösterir.
const DAY_TR = { mo: "Pzt", tu: "Sal", we: "Çar", th: "Per", fr: "Cum", sa: "Cmt", su: "Paz" };
const trHours = (h) => String(h).replace(/24\/7/g, "her zaman").replace(/\b(mo|tu|we|th|fr|sa|su)(n|e|es|esday|day|d|dnesday|nesday|u|ur|urs|ursday|rsday|i|t|turday|urday)?s?\b\.?/gi, (m, d) => DAY_TR[d.toLowerCase()])
  .replace(/,?\s*\bPH\b(\s*off)?/g, (m, off) => (off ? " (resmi tatilde kapalı)" : "")).replace(/\boff\b|\bclosed\b/gi, "kapalı").replace(/\bdaily\b/gi, "her gün").replace(/;\s*/g, "; ").replace(/-/g, "–");
const gmPlace = (name, area, x) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([name, area].filter(Boolean).join(", ") || `${x.lat},${x.lng}`)}`;
const outLink = (href, text) => `<a href="${esc(href)}" target="_blank" rel="noopener">${text}</a>`;

function venuesHtml(m, city) {
  return `<ul class="venues">${m.venues.map((v) => `<li><b>${outLink(gmPlace(v.name, v.area && v.area !== city ? `${v.area}, ${city}` : city, v), esc(v.name))}</b>${v.price ? ` <span class="vp">≈ ${esc(fxText(v.price))}</span>` : ""}
    <div>${[v.order, v.why].filter(Boolean).map(esc).join(". ")}</div>
    <div class="ld">${[v.area && esc(v.area), v.walk && `${v.walk} dk yürüme`, v.osm_hours && `Açık: ${esc(trHours(v.osm_hours))}`, !v.ok && "Konumu doğrulanamadı, gitmeden Google'da bak"].filter(Boolean).join(". ")}</div></li>`).join("")}</ul>`;
}
const mealsOf = (d) => d.items.filter((x) => x.kind === "meal" && x.venues?.length);

function mustsHtml(m, city) {
  if (!m) return "";
  const where = (x) => x.where?.length ? `<div class="ld">Nerede: ${x.where.map((w) => outLink(gmPlace(w.name, city, w), esc(w.name)) + (w.ok ? "" : " (doğrulanamadı)")).join(", ")}</div>` : "";
  const list = (title, rows, f) => rows?.length ? `<h5>${title}</h5><ul>${rows.map((x) => `<li><b>${esc(x.name)}</b><div>${esc(x[f] || "")}</div>${where(x)}${x.gyg ? `<div class="pl">${outLink(gyg(x.gyg), "GetYourGuide'da ara")}</div>` : ""}</li>`).join("")}</ul>` : "";
  return `<details class="musts" open><summary><b>${esc(city)}: bunlar olmadan dönme</b></summary>${list("Mutlaka yap", m.do, "why")}${list("Yemeden dönme", m.eat, "what")}${list("İçmeden dönme", m.drink, "what")}</details>`;
}

const isWeb = (u) => /^https?:\/\//.test(u || "");
// Resmi site ve bilet bağlantıları. Wikivoyage adresi resmi site değil, rehberdir.
function siteLinks(i) {
  const site = [i.site, i.url].find(isWeb), guide = site && /wikivoyage\.org/.test(site);
  return [isWeb(i.ticket) && outLink(i.ticket, "Bilet sayfası"), site && outLink(site, guide ? "Rehber" : "Resmi site")].filter(Boolean);
}
// GetYourGuide'ın kendi arama sayfası; seyahat günü seçili açılır.
const gyg = (q, date) => `https://www.getyourguide.com/s/?q=${encodeURIComponent(q)}${date ? `&date_from=${date}&date_to=${date}` : ""}`;
const GYG_NOTE = `<p class="hmeta">GetYourGuide aracıdır. Fiyatı resmi gişeden yüksek olabilir; karşılığında rehber, sıra beklememe ya da ücretsiz iptal sunabilir. Almadan önce ikisini karşılaştır.</p>`;
function toursHtml(d) {
  if (!d.tours?.length) return "";
  return `<div class="tix"><h4>Rehberli tur seçeneği</h4><ul>${d.tours.map((x) => `<li><div><b>${esc(x.title)}</b><div class="ld">${esc(x.why)}</div></div><div class="tl">${outLink(gyg(x.gyg, d.date), "GetYourGuide")}</div></li>`).join("")}</ul></div>`;
}
// Günün ücretli yerleri, bilet bağlantılarıyla.
function ticketsHtml(d, city) {
  const x = d.items.filter((i) => STOP_KINDS.includes(i.kind) && (i.eur || !/dahil/.test(i.cost || "")) && (i.eur > 0 || /\d/.test(i.cost || "")));
  if (!x.length) return "";
  return `<div class="tix"><h4>Biletler</h4><ul>${x.map((i) => { const l = siteLinks(i); return `<li><div><b>${esc(i.name)}</b><div class="ld">≈ ${esc(fxText(i.cost || fmtMoney(i.eur, "EUR")))}</div></div><div class="tl">${l.length ? l.join("") : `<span class="ld">Resmi site bulunamadı</span>${outLink(`https://www.google.com/search?q=${encodeURIComponent(`${i.orig || i.name} ${city} official tickets`)}`, "Google'da ara")}`}${i.gyg ? outLink(gyg(i.gyg, d.date), "GetYourGuide") : ""}</div></li>`; }).join("")}</ul></div>`;
}

// Günün giriş ücretleri: avro toplamı ve lira karşılığı.
function dayCost(d) {
  const x = d.items.filter((i) => STOP_KINDS.includes(i.kind));
  if (!x.some((i) => i.eur != null)) return "";
  // Avro tutarı, metindeki tek yerel fiyattan güncel kurla hesaplanır; yoksa planın tahmini kullanılır.
  const val = (i) => { const a = amounts(i.cost || ""); return i.eur > 0 && a.length === 1 && a[0].to == null ? toEur(a[0].v, a[0].c) : i.eur || 0; };
  const sum = x.reduce((a, i) => a + val(i), 0), miss = x.filter((i) => i.eur == null).length, rate = S.results?.eur_rate;
  return `<p class="dcost">${sum ? `Giriş ücretleri toplamı yaklaşık <b>${fmtMoney(Math.round(sum), "EUR")}</b>${fx(sum, "EUR") ? ` / ${fx(sum, "EUR")}` : ""}${rate ? ` / ${fmtMoney(sum * rate, cur())}` : ""}` : "Bugünkü yerler ücretsiz"}${miss ? `; ${miss} yerin ücreti bilinmiyor` : ""}.</p>`;
}

// Günün duraklarını Google Haritalar'da rota olarak açar. Bağlantı en çok 9 ara durak alır.
function dayRoute(d, s) {
  const pts = d.items.filter((i) => STOP_KINDS.includes(i.kind)).map((i) => `${i.lat},${i.lng}`);
  if (!pts.length) return "";
  const base = `${s.lat},${s.lng}`, far = d.trip, all = [...(d.items.some((i) => i.kind === "arrive") ? [] : [base]), ...pts].slice(0, 11);
  if (all.length < 2) return outLink(`https://www.google.com/maps/search/?api=1&query=${all[0]}`, "Google Haritalar'da aç");
  const way = all.slice(1, -1);
  return outLink(`https://www.google.com/maps/dir/?api=1&origin=${all[0]}&destination=${all[all.length - 1]}${way.length ? `&waypoints=${encodeURIComponent(way.join("|"))}` : ""}&travelmode=${far ? "driving" : "walking"}`, "Günün rotasını Google Haritalar'da aç");
}

function planItem(i) {
  const map = i.lat ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${i.orig || i.name}`)}%20${i.lat},${i.lng}` : "";
  if (i.kind === "move") return `<li class="mv"><span class="pt">${esc(i.a)}</span><div>${i.name ? `<b>${esc(i.name)}</b> ` : ""}${i.link ? `<a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.text)}</a>` : esc(i.text || "")}</div></li>`;
  const hours = i.hours ? `<div class="ld">Açık: ${esc(trHours(i.hours))}${i.unsure && /\d/.test(i.hours) ? " (o gün açık mı, kontrol et)" : ""}</div>` : "";
  const links = [map && `<a href="${esc(map)}" target="_blank" rel="noopener">Harita</a>`, ...siteLinks(i)].filter(Boolean).join(" ");
  return `<li class="${i.kind}"><span class="pt">${esc(i.a)}<small>${esc(i.b)}</small></span><div>
    <b>${esc(i.name)}</b>${i.kind === "outlet" || i.kind === "trip" ? ` <span class="ltag">${KIND[i.kind]}</span>` : ""}${i.orig ? `<div class="ld">${esc(i.orig)}</div>` : ""}
    ${i.why ? `<div>${esc(i.why)}</div>` : i.text ? `<div>${esc(i.text)}</div>` : ""}${hours}${i.cost ? `<div class="ld">Ücret: yaklaşık ${esc(fxText(i.cost))}</div>` : i.price ? `<div class="ld">Ücret notu: ${esc(fxText(i.price))}</div>` : ""}${i.venues ? `<div class="ld">${i.venues.map((v) => esc(v.name)).join(", ")}</div>` : ""}${links ? `<div class="pl">${links}</div>` : ""}</div></li>`;
}

function planHtml(t, r) {
  const stays = planStays(t, r);
  const done = S.plans?.plans?.[t.id], req = S.planReq?.plans?.[t.id];
  let html = `<section class="plan"><h3>Gezi planı</h3>`;
  if (!stays.length) return html + `<p>Plan, yolculuk sonuçları gelince hazırlanabilir. Önce bir tarama yap.</p></section>`;
  const waiting = req && req.requested_at !== done?.requested_at;
  const changed = req && !waiting && JSON.stringify(planBody(stays)) !== JSON.stringify(req.stays);
  html += `<ul class="pbase">${stays.map((s, i) => `<li><b>${esc(s.label)}</b> ${fmtDate(s.arrive.slice(0, 10))} ${s.needA ? `<input type="time" data-ptime="a${i}" value="${s.arrive.slice(11)}" aria-label="${esc(s.label)} varış saati">` : s.arrive.slice(11)} – ${fmtDate(s.depart.slice(0, 10))} ${s.needD ? `<input type="time" data-ptime="d${i}" value="${s.depart.slice(11)}" aria-label="${esc(s.label)} ayrılış saati">` : s.depart.slice(11)}
      <div class="ld">${s.hotel ? `Otel: ${esc(s.hotel.name)}` : `Otel seçilmedi, plan şehir merkezine göre yapılır.${hasMod(t, "hotels") && s.key ? ` <button type="button" class="linkbtn" data-gohotel="${i}">Otel seç</button>` : ""}`}</div></li>`).join("")}</ul>`;
  if (changed) html += `<p class="banner">Uçuş, saat ya da otel seçimin bu plandan sonra değişti. Aşağıdaki plan eski bilgilere göre.</p>`;
  html += waiting ? `<p class="banner">Plan hazırlanıyor. Genelde birkaç dakika sürer, sıradaki tarama varsa onun bitmesini bekler.</p>` : "";
  html += `<button class="btn ${done && !changed ? "" : "accent"}" id="mkplan" ${waiting ? "disabled" : ""}>${done ? "Planı yenile" : "Gezi planı yap"}</button>`;
  if (done) {
    const ai = done.stays.some((s) => s.ai);
    html += `<p class="hmeta">${fmtWhen(done.at)} tarihinde hazırlandı. ${ai ? "Yerleri Gemini seçti, anlatımı ve mekan önerilerini de o yazdı; konum, açılış saati ve ulaşım açık kaynaklardan. Ücretler tahminidir." : "Gemini kullanılmadı; yerler bilinirlik sırasına göre seçildi."}${done.ref_timetable ? " Bu tarihin şehir içi tarifesi henüz yayımlanmadığı için ulaşım, yakın bir tarihin aynı günündeki seferlere göre hesaplandı." : ""} Gitmeden önce açılış saatlerini resmi sitelerden kontrol et.</p>`;
    const sel = Math.min(S.planTab?.[t.id] || 0, done.stays.length - 1), s = done.stays[sel];
    if (done.stays.length > 1) html += `<div class="seg htabs" role="group" aria-label="Şehir">${done.stays.map((x, i) => `<button type="button" data-ptab="${i}" aria-pressed="${i === sel}">${esc(x.label)}</button>`).join("")}</div>`;
    if (s.error) html += `<p class="banner">${esc(s.error)}</p>`;
    if (s.rough && ai && (done.tries || 1) < 4) html += `<p class="banner">Gemini ya da harita kaynağı yoğundu, bu plan eksik bilgiyle hazırlandı. Sonraki taramalarda kendiliğinden yeniden denenecek.</p>`;
    if (s.notes?.length) html += `<ul class="pnotes">${s.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
    const days = s.days.filter((d) => d.items.length);
    if (days.length) {
      const di = Math.min(S.planDay?.[t.id] || 0, days.length - 1), d = days[di];
      html += `<div class="pdays" role="group" aria-label="Gün">${days.map((x, i) => `<button type="button" data-pday="${i}" aria-pressed="${i === di}"><b>${parseISO(x.date).getUTCDate()}</b>${fmtDow(x.date)}</button>`).join("")}</div>
        <h4 class="ptheme">${fmtDate(d.date)} ${fmtDow(d.date)}${d.theme ? `: ${esc(d.theme)}` : ""}</h4>
        ${d.summary ? `<p class="dsum">${esc(d.summary)}</p>` : ""}${dayCost(d)}
        <div class="pmap" id="pmap" role="region" aria-label="Günün haritası"></div>
        <div class="pstep" id="pstep" aria-live="polite"></div>
        <p class="pl gday">${dayRoute(d, s)}</p>
        <details class="pday" ${S.planText ? "open" : ""}><summary><b>Yazılı plan</b></summary><ol>${d.items.map(planItem).join("")}</ol></details>`;
    }
    html += mustsHtml(s.musts, s.label);
    if (s.wikivoyage) html += `<p class="hmeta">Yer bilgileri: <a href="https://en.wikivoyage.org/wiki/${encodeURIComponent(s.wikivoyage)}" target="_blank" rel="noopener">Wikivoyage</a> (CC BY-SA), Wikidata, © OpenStreetMap katkıcıları. Ulaşım: Transitous.${S.rates ? ` Kurlar (${fmtDate(S.rates.date)}): Avrupa Merkez Bankası, ${outLink("https://www.exchangerate-api.com", "Exchange Rate API")}.` : ""}</p>`;
  }
  return html + `</section>`;
}

/* ---------- günün haritası ---------- */
let leaflet = null;
function loadLeaflet() {
  leaflet = leaflet || new Promise((ok, no) => {
    const c = document.createElement("link"); c.rel = "stylesheet"; c.href = "vendor/leaflet/leaflet.css"; document.head.append(c);
    const e = document.createElement("script"); e.src = "vendor/leaflet/leaflet.js"; e.onload = () => ok(window.L);
    e.onerror = () => { leaflet = null; no(new Error("Harita yüklenemedi")); };
    document.head.append(e);
  });
  return leaflet;
}
function decodeLine(str) {
  const out = []; let i = 0, la = 0, lo = 0;
  const next = () => { let b, sh = 0, r = 0; do { b = str.charCodeAt(i++) - 63; r |= (b & 31) << sh; sh += 5; } while (b >= 32); return r & 1 ? ~(r >> 1) : r >> 1; };
  while (i < str.length) { la += next(); lo += next(); out.push([la / 1e5, lo / 1e5]); }
  return out;
}
const MODE_COLOR = { "metro": "#1d5fa8", "tramvay": "#b07a00", "otobüs": "#1f7a5c", "vapur": "#3a7ca5", "taksi": "#8a5a00" };
// Bazı hatların rengi beyaza yakın; haritada görünmediği için onlarda ulaşım türünün rengi kullanılır.
const pale = (c) => { const v = parseInt(c.slice(1), 16); return (0.3 * (v >> 16) + 0.59 * ((v >> 8) & 255) + 0.11 * (v & 255)) > 225; };
const lineColor = (l) => l.c && !pale(l.c) ? l.c : MODE_COLOR[l.m] || "#6b3fa0";
const STOP_KINDS = ["sight", "outlet", "trip"];

// Günü "durak + oraya nasıl gidilir" adımlarına çevirir.
function daySteps(d, s) {
  const base = [s.lat, s.lng], hotel = s.hotel || "Şehir merkezi";
  const steps = []; let from = { name: hotel, pos: base }, move = null, n = 0, pre = [];
  const first = d.items[0];
  d.items.forEach((x, i) => {
    if (x.kind === "move") {
      move = x;
      if (x.name === "Otele geçiş" || x.name === "Şehir merkezine geçiş") { if (first.kind === "arrive") from = { name: first.name.startsWith("İniş") ? "Havalimanı" : "Varış yeri", pos: x.pa }; steps.push({ mark: "H", name: hotel, pos: base, from, move, a: x.b, kind: "hotel", far: true }); from = { name: hotel, pos: base }; move = null; }
      else if (x.name === "Otele dönüş" || x.name === "Şehre dönüş") { steps.push({ mark: "H", name: x.name, pos: base, from, move, a: x.b, kind: "hotel" }); from = { name: hotel, pos: base }; move = null; }
      else if (x.name === "Havalimanına geçiş" || x.name === "Gara geçiş") { steps.push({ mark: x.name[0] === "H" ? "✈" : "G", name: x.name[0] === "H" ? "Havalimanı" : "Gar", pos: x.pb, from, move, a: x.b, kind: "depart", far: true }); move = null; }
    } else if (STOP_KINDS.includes(x.kind)) {
      n++;
      const pos = [x.lat, x.lng];
      steps.push({ mark: String(n), name: x.name, pos, from, move, a: x.a, b: x.b, kind: x.kind, item: x });
      from = { name: `${n}. ${x.name}`, pos }; move = null;
    } else if (x.kind === "meal" || x.kind === "free") {
      if (!steps.length) pre.push(x);
      else (steps[steps.length - 1].after = steps[steps.length - 1].after || []).push(x);
    }
  });
  if (steps.length) steps[0].before = pre;
  return steps;
}
const stepLegs = (st) => st.move?.legs?.length ? st.move.legs : st.move ? [{ m: /^Yürüyerek/.test(st.move.text || "") ? "yürüyüş" : "toplu taşıma" }] : [{ m: "yürüyüş", min: 2 }];
const HHMM = (a, b) => { const m = (x) => Number(x.slice(0, 2)) * 60 + Number(x.slice(3)); return (m(b) - m(a) + 1440) % 1440; };

function stepHtml(steps, k, d, city) {
  const nav = (k >= 0) ? `<div class="pnav"><button type="button" class="btn" data-pstep="${k - 1}">${k === 0 ? "Tüm gün" : "Önceki"}</button><span>${k + 1} / ${steps.length}</span><button type="button" class="btn" data-pstep="${k + 1 < steps.length ? k + 1 : -1}">${k + 1 < steps.length ? "Sonraki" : "Tüm gün"}</button></div>` : "";
  if (k < 0) {
    return `<ol class="pover">${steps.map((s, i) => `<li><button type="button" data-pstep="${i}"><i class="pin k-${s.kind}">${s.mark}</i><span><b>${esc(s.name)}</b><small>${esc(s.a)}${s.b ? `–${esc(s.b)}` : ""}${s.item?.cost ? `, ${esc(fxText(s.item.cost))}` : ""}</small></span>
      <span class="pmini">${stepLegs(s).filter((l, _, a) => l.m !== "yürüyüş" || a.length === 1).map((l) => l.m === "yürüyüş" ? `${s.move ? HHMM(s.move.a, s.move.b) : 2} dk yürü` : badge(l)).join(" ")}</span></button></li>`).join("")}</ol>${ticketsHtml(d, city)}${toursHtml(d)}${d.tours?.length || d.items.some((i) => i.gyg) ? GYG_NOTE : ""}${mealsOf(d).length ? `<div class="meals"><h4>Nerede yenir</h4>${mealsOf(d).map((m) => `<h5>${esc(m.name)}, ${esc(m.a)}</h5>${venuesHtml(m, city)}`).join("")}</div>` : ""}`;
  }
  const s = steps[k], x = s.item || {}, m = s.move;
  const legs = stepLegs(s).map((l) => l.m === "yürüyüş" ? `<li class="w"><b>Yürü</b>${l.min ? ` ${l.min} dk` : ""}</li>`
    : `<li style="--lc:${lineColor(l)}">${badge(l)} ${l.from ? `<b>${esc(l.from)}</b> durağından bin${l.head ? `, ${esc(l.head)} yönü` : ""}<br><b>${esc(l.to)}</b> durağında in${l.min ? `, ${l.min} dk` : ""}` : `${l.min ? `yaklaşık ${l.min} dk` : ""} (hat bilgisi yok)`}</li>`).join("");
  return `${nav}<p class="pfrom">${esc(s.from.name)} <span aria-hidden="true">→</span></p>
    <h4><i class="pin k-${s.kind}">${s.mark}</i> ${esc(s.name)}</h4>
    <p class="ld">${m ? `${esc(m.a)} çıkış, ${esc(m.b)} varış, ${HHMM(m.a, m.b)} dk` : "Hemen yanında"}${m && /tahmini/.test(m.text || "") ? " (tahmini)" : ""}</p>
    <ol class="plegs">${legs}</ol>
    ${s.b ? `<p><b>${esc(s.a)}–${esc(s.b)}</b> burada, ${HHMM(s.a, s.b)} dk.${x.cost ? ` Ücret: yaklaşık <b>${esc(fxText(x.cost))}</b>.` : ""}</p>` : ""}
    ${x.why ? `<p>${esc(x.why)}</p>` : ""}${x.see ? `<p><b>Ne göreceğiz:</b> ${esc(x.see)}</p>` : ""}${x.text ? `<p><b>İpucu:</b> ${esc(x.text)}</p>` : ""}${x.booking ? `<p><b>Bilet:</b> ${esc(x.booking)}</p>` : ""}${isWeb(x.ticket) ? `<p><a class="btn primary tbuy" href="${esc(x.ticket)}" target="_blank" rel="noopener">Resmi bilet sayfası</a></p>` : ""}${x.gyg ? `<p>${outLink(gyg(x.gyg, d.date), "GetYourGuide'da tur ve bilet ara")}</p>` : ""}
    ${s.name === "Havalimanı" ? `<p>Terminalini biletinden kontrol et.</p>` : ""}
    ${x.hours ? `<p class="ld">Açık: ${esc(trHours(x.hours))}</p>` : ""}
    ${[...(s.before || []), ...(s.after || [])].map((y) => `<p><b>${esc(y.a)}</b> ${esc(y.name)}${y.text ? `: ${esc(y.text)}` : ""}</p>${y.venues ? venuesHtml(y, city) : ""}`).join("")}
    <div class="pl">${m?.link ? `<a href="${esc(m.link)}" target="_blank" rel="noopener">Google Haritalar'da yol tarifi</a>` : ""}${s.item ? outLink(gmPlace(x.orig || x.name, city, x), "Fotoğraf ve yorumlar") : ""}${siteLinks({ ...x, ticket: null }).join("")}</div>`;
}
const badge = (l) => `<span class="lbadge" style="background:${lineColor(l)};color:${l.c && !pale(l.c) && l.tc ? l.tc : "#fff"}">${esc([l.line, l.m].filter(Boolean).join(" "))}</span>`;

let pmap = null;
async function drawPlanMap(t) {
  const box = $("#pmap"), panel = $("#pstep");
  if (!box || box.closest("[hidden]") || box.dataset.ready) return;
  box.dataset.ready = "1";
  const done = S.plans.plans[t.id], s = done.stays[Math.min(S.planTab?.[t.id] || 0, done.stays.length - 1)];
  const days = s.days.filter((d) => d.items.length), d = days[Math.min(S.planDay?.[t.id] || 0, days.length - 1)];
  const steps = daySteps(d, s);
  let L = null;
  const groups = [];
  let map = null, all = null;
  // Haritada her zaman görünen otel: şu an seçili olan; seçim yoksa planın yapıldığı otel.
  const cur = planStays(t, S.results?.trips?.find((x) => x.id === t.id)).find((x) => x.label === s.label)?.hotel;
  const mine = cur?.lat ? cur : { name: s.hotel || "Şehir merkezi", lat: s.lat, lng: s.lng };
  const select = (k, pan = true) => {
    panel.innerHTML = stepHtml(steps, k, d, s.label);
    $$("[data-pstep]", panel).forEach((b) => (b.onclick = () => select(Number(b.dataset.pstep))));
    if (!map) return;
    groups.forEach((g, i) => {
      const on = k < 0 || i === k;
      g.lines.forEach((l) => l.setStyle({ opacity: on ? l.options.o0 : 0.18 }));
      g.marker?.getElement()?.classList.toggle("dim", !(on || i === k - 1));
      g.marker?.setZIndexOffset(i === k ? 1000 : 0);
      if (i === k) g.lines.forEach((l) => l.bringToFront());
    });
    let b = k < 0 ? all : groups[k].bounds;
    // Otel adıma yakınsa kadraja alınır; günübirlik gezi gibi uzak adımlarda harita gereksiz küçülmesin.
    if (k >= 0 && mine.lat && b.isValid() && !steps[k].far && L.latLng(mine.lat, mine.lng).distanceTo(b.getCenter()) < 9000) b = L.latLngBounds(b.getSouthWest(), b.getNorthEast()).extend([mine.lat, mine.lng]);
    if (pan && b.isValid()) map.fitBounds(b, { padding: [34, 34], maxZoom: 16, animate: !matchMedia("(prefers-reduced-motion: reduce)").matches });
  };
  select(-1, false);
  try { L = await loadLeaflet(); } catch (e) { box.textContent = `${e.message}. İnternet bağlantını kontrol et.`; return; }
  if (!document.contains(box)) return;
  pmap?.remove();
  map = pmap = L.map(box, { scrollWheelZoom: false, zoomControl: true, attributionControl: true });
  map.attributionControl.setPrefix(false);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
  all = L.latLngBounds([]);
  map.setView([s.lat, s.lng], 13);
  const seen = new Set();
  steps.forEach((st, i) => {
    const g = { lines: [], bounds: L.latLngBounds([]) };
    const straight = [st.from.pos, st.pos].filter((p) => p && p[0] != null);
    const legs = stepLegs(st), drawn = legs.some((l) => l.g);
    const add = (pts, l) => {
      const walk = l.m === "yürüyüş";
      if (!walk) g.lines.push(L.polyline(pts, { color: "#fff", weight: 9, opacity: 0.9, o0: 0.9, interactive: false }).addTo(map));
      g.lines.push(L.polyline(pts, walk ? { color: "#14213d", weight: 4, dashArray: "1 8", lineCap: "round", opacity: 0.9, o0: 0.9 } : { color: lineColor(l), weight: 5, opacity: 1, o0: 1, ...(l.g ? {} : { dashArray: "10 8" }) }).addTo(map).on("click", () => select(i)));
      pts.forEach((p) => g.bounds.extend(p));
    };
    if (drawn) legs.forEach((l) => l.g && add(decodeLine(l.g), l));
    else if (straight.length === 2) add(straight, legs.find((l) => l.m !== "yürüyüş") || legs[0]);
    straight.forEach((p) => g.bounds.extend(p));
    if (st.pos && st.pos[0] != null) {
      const key = st.mark === "H" ? "H" : i;
      if (key === "H") seen.add("H");
      else if (!seen.has(key)) {
        seen.add(key);
        g.marker = L.marker(st.pos, { icon: L.divIcon({ className: "", html: `<i class="pin k-${st.kind}">${st.mark}</i>`, iconSize: [30, 30], iconAnchor: [15, 15] }), title: st.name, alt: st.name, keyboard: true }).addTo(map).on("click", () => select(i));
      }
      if (!st.far) all.extend(st.pos);
    }
    groups.push(g);
  });
  mealsOf(d).forEach((m) => m.venues.filter((v) => v.lat).forEach((v) => L.circleMarker([v.lat, v.lng], { radius: 7, color: "#fff", weight: 2, fillColor: "#8a5a00", fillOpacity: 1 })
    .bindTooltip(`${esc(v.name)} (${esc(m.name.toLocaleLowerCase("tr"))})`).addTo(map)));
  // Otel her adımda görünür kalır: soluklaştırılmaz ve en üstte durur.
  const hotelPin = (pos, name) => L.marker(pos, { icon: L.divIcon({ className: "", html: `<i class="pin k-hotel">H</i>`, iconSize: [30, 30], iconAnchor: [15, 15] }), title: name, alt: name, zIndexOffset: 2000 }).addTo(map)
    .bindTooltip(esc(name), { permanent: true, direction: "bottom", offset: [0, 13], className: "hname" });
  if (mine.lat) { hotelPin([mine.lat, mine.lng], mine.name); all.extend([mine.lat, mine.lng]); }
  // Plan başka bir otele (ya da merkeze) göre yapıldıysa çizgiler oradan başlar; o nokta da küçük bir işaretle kalır.
  if (s.lat && mine.name !== (s.hotel || "Şehir merkezi")) L.marker([s.lat, s.lng], { icon: L.divIcon({ className: "", html: `<i class="pin k-centre">${s.hotel ? "H" : "★"}</i>`, iconSize: [30, 30], iconAnchor: [15, 15] }), title: s.hotel || "Şehir merkezi", alt: s.hotel || "Şehir merkezi" }).addTo(map)
    .bindTooltip(esc(s.hotel ? `Planın eski oteli: ${s.hotel}` : "Plan şehir merkezine göre yapılmış"));
  if (s.lat) all.extend([s.lat, s.lng]);
  if (steps.every((x) => x.far)) groups.forEach((g) => all.extend(g.bounds));
  select(-1);
}

function bindPlan(t, r) {
  const redraw = () => { $("#itin").innerHTML = planHtml(t, r); bindPlan(t, r); };
  drawPlanMap(t);
  $$("[data-pday]").forEach((b) => (b.onclick = () => { (S.planDay = S.planDay || {})[t.id] = Number(b.dataset.pday); const x = b.parentElement.scrollLeft; redraw(); $(".pdays").scrollLeft = x; }));
  const txt = $(".pday"); if (txt) txt.ontoggle = () => { S.planText = txt.open; };
  $$("[data-ptab]").forEach((b) => (b.onclick = () => { (S.planTab = S.planTab || {})[t.id] = Number(b.dataset.ptab); if (S.planDay) S.planDay[t.id] = 0; redraw(); }));
  $$("[data-gohotel]").forEach((b) => (b.onclick = () => { S.hotelTab[t.id] = Number(b.dataset.gohotel); $("#hotels").innerHTML = hotelsHtml(t, r); bindHotelTabs(t, r); openTab(t.id, "hotels"); scrollTo(0, 0); }));
  $$("[data-ptime]").forEach((el) => (el.onchange = () => {
    const all = store.get("radar.planTimes", {});
    all[t.id] = { ...all[t.id], [el.dataset.ptime]: el.value };
    store.set("radar.planTimes", all);
    redraw();
  }));
  const b = $("#mkplan");
  if (b) b.onclick = async () => {
    if (isDemo()) { toast("Demo modunda plan yapılamaz. Önce Ayarlar'dan depoyu bağla.", true); return; }
    b.disabled = true;
    const old = S.planReq.plans[t.id];
    S.planReq.plans[t.id] = { requested_at: new Date().toISOString(), stays: planBody(planStays(t, r)) };
    try {
      await queued(() => putWithRetry("config/plans.json", S.planReq, "planReqSha", `${t.name}: gezi planı istendi`));
      toast("Gezi planı sıraya alındı.");
      setTimeout(pollRun, 6000);
    } catch (e) { if (old) S.planReq.plans[t.id] = old; else delete S.planReq.plans[t.id]; toast(e.message, true); }
    redraw();
  };
}

/* ---------- oteller ---------- */
const STATION_TYPE = { Subway: "metro", Train: "tren", "Light rail": "hafif raylı", Tram: "tramvay", Bus: "otobüs" };
const HL_START = [[/^Guests liked the /i, "Misafirler beğenmiş: "], [/^Guests praised the /i, "Övülen: "],
  [/^One of the few hotels in the area with /i, "Bölgede az otelde olan: "], [/^Walking distance to /i, "Yürüme mesafesinde: "]];
const HL_WORDS = { service: "hizmet", breakfast: "kahvaltı", "breakfast buffet": "açık büfe kahvaltı", location: "konum", staff: "personel",
  room: "oda", rooms: "odalar", cleanliness: "temizlik", "room service": "oda servisi", restaurant: "restoran", view: "manzara",
  "fitness center": "spor salonu", pool: "havuz", value: "fiyat/performans", bathroom: "banyo", comfort: "konfor" };
function hlTitle(s) {
  const m = s.match(/^Guests mentioned [“"](.+)[”"] (\d+) times$/i);
  if (m) return `Misafirler “${m[1]}” sözünü ${m[2]} kez geçirmiş`;
  for (const [re, tr] of HL_START) if (re.test(s)) { const rest = s.replace(re, ""); return tr + (HL_WORDS[rest.toLowerCase()] || rest); }
  return s;
}

function hotelHtml(h, nights, rate, key, lines = [], no = 0) {
  const on = key && pickName(key) === h.name;
  const eur = (v) => fmtMoney(v, "EUR") + (fx(v, "EUR") ? ` / ${fx(v, "EUR")}` : "");
  const prices = [];
  if (h.price_room_only) prices.push(`<span><b>${eur(h.price_room_only)}</b> kahvaltısız</span>`);
  if (h.price_breakfast) prices.push(`<span><b>${eur(h.price_breakfast)}</b> kahvaltı dahil</span>`);
  if (!prices.length) prices.push(`<span><b>${eur(h.price)}</b> en düşük${h.breakfast_note ? `, ${esc(h.breakfast_note === "Free breakfast" ? "ücretsiz kahvaltı" : h.breakfast_note === "Breakfast ($)" ? "kahvaltı ücretli" : "kahvaltı var")}` : ""}</span>`);
  const total = `${nights} gece ${eur(h.price * nights)}${rate ? `, ≈ ${fmtMoney(h.price * nights * rate, cur())}` : ""}`;
  const st = h.station;
  const station = st ? `${esc(st.name)} (${esc(STATION_TYPE[st.type] || String(st.type || "durak").toLocaleLowerCase("tr"))}), ${st.walk} dk yürüme` : "Yakın durak bilgisi yok";
  const ap = h.airport;
  const air = ap && (ap.transit || ap.taxi) ? `Havalimanından ${[ap.transit && `toplu taşımayla ${ap.transit} dk`, ap.taxi && `taksiyle ${ap.taxi} dk`].filter(Boolean).join(", ")}` : "";
  const bath = h.private_bath ? "Özel banyolu oda" : "Banyo bilgisi Google'da yok";
  const quotes = (h.highlights || []).filter((x) => x.quote);
  const near = lineStops(h, lines).filter((x) => x.walk <= 15);
  return `<li id="hotel-${no}" class="hotel${h.near_rail ? " near" : ""}${on ? " picked" : ""}">
    <div class="hn"><a href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.name)}</a></div>
    <div class="hscore"><b>${h.score ?? "–"}</b><small>/100</small></div>
    <div class="hp">${prices.join("")}</div>
    <div class="hd">${total}. ${h.reviews ? `${fmtNum(h.reviews)} yorum. ` : ""}${bath}.</div>
    <div class="hd st">${station}${h.near_rail ? ` <span class="tag">istasyona yakın</span>` : ""}</div>
    ${air ? `<div class="hd">${air}</div>` : ""}
    ${near.length ? `<div class="hd hl">Havalimanı hattı: ${near.map((x) => `<span>${lineBadges(x.line)} ${esc(x.stop)}, ${x.walk} dk yürüme</span>`).join("")}</div>` : ""}
    ${h.summary ? `<div class="hs">${esc(h.summary)}</div>` : ""}
    ${quotes.length ? `<details class="hq"><summary>Öne çıkan yorumlar</summary>${quotes.map((q) => `<p><b>${esc(hlTitle(q.title))}</b><br>“${esc(q.quote)}”</p>`).join("")}</details>` : ""}
    ${key ? `<div class="hd"><button type="button" class="btn ${on ? "primary" : ""} pickh" data-hpick="${esc(h.name)}" aria-pressed="${!!on}">${on ? "Seçildi" : "Bu oteli seç"}</button></div>` : ""}
  </li>`;
}

/* ---------- otel haritası ve havalimanı hatları ---------- */
const LINE_COLORS = ["#c2410c", "#8b2fa0", "#1f7a5c", "#1d5fa8", "#8a5a00", "#b3123f", "#0e7490"];
const rgbGap = (a, b) => Math.hypot(...[16, 8, 0].map((k) => ((parseInt(a.slice(1), 16) >> k) & 255) - ((parseInt(b.slice(1), 16) >> k) & 255)));
// Hattın kendi rengi kullanılır; iki hattın rengi birbirine yakınsa ayırt edilsin diye ikincisine başka renk verilir.
function airLines(s) {
  const c = S.transit?.cities?.[s.air];
  const used = [];
  return (c?.lines || []).map((l) => {
    let col = l.c && !pale(l.c) ? l.c.toLowerCase() : null;
    const free = (x) => used.every((u) => rgbGap(u, x) > 60);
    if (!col || !free(col)) col = LINE_COLORS.find((x) => free(x) && (!l.then || rgbGap(x, lineColor(l.then)) > 60)) || "#6b3fa0";
    used.push(col);
    return { ...l, col };
  });
}
const lb = (ref, col) => `<span class="lbadge" style="background:${col};color:#fff">${esc(ref)}</span>`;
const lineBadges = (l) => lb(l.ref, l.col) + (l.then ? ` + ${lb(l.then.ref, lineColor(l.then))}` : "");
const kmTo = (a, b) => { const r = Math.PI / 180, x = (b[1] - a[1]) * r * Math.cos((a[0] + b[0]) / 2 * r), y = (b[0] - a[0]) * r; return Math.hypot(x, y) * 6371; };
// Otelin her hatta en yakın durağı. Yürüme süresi kuş uçuşu mesafeden tahmindir (%30 dolaşma payı, dakikada 80 m).
function lineStops(h, lines) {
  if (!h.lat) return [];
  return lines.map((line) => {
    const best = [...line.stops, ...(line.then?.stops || [])].reduce((a, p) => { const d = kmTo([h.lat, h.lng], [p[1], p[2]]); return !a || d < a.d ? { d, stop: p[0] } : a; }, null);
    return best && { line, stop: best.stop, walk: Math.max(1, Math.round(best.d * 1300 / 80)) };
  }).filter(Boolean).sort((a, b) => a.walk - b.walk);
}
const lineText = (l) => [`<b>${esc(l.to)}</b>${l.min ? `, ${l.min} dk` : ""}${l.every ? `, ${l.every} dk'da bir` : ""}`,
  l.then && `sonra ${esc([l.then.ref, l.then.m].join(" "))} ile merkeze${l.then.min ? ` ${l.then.min} dk` : ""}`].filter(Boolean).join("; ");

function hotelMapHtml(s) {
  const lines = airLines(s), c = S.transit?.cities?.[s.air];
  return `<div class="pmap" id="hmap" role="region" aria-label="Oteller haritası"></div>
    <div id="hsel" class="hsel" aria-live="polite"><p class="hmeta">Fiyata dokununca otelin bilgisi burada açılır.</p></div>
    ${lines.length ? `<h4 class="ahead">Havalimanından şehre hatlar (${esc(c.code)})</h4>
      <ul class="alines">${lines.map((l, i) => `<li><button type="button" data-aline="${i}" aria-pressed="false"><span class="ab">${lineBadges(l)}</span><span>${lineText(l)}</span></button></li>`).join("")}</ul>
      <p class="hmeta">Bir hatta dokununca haritada yalnızca o hat kalır, durağı 10 dk yürüme içindeki oteller öne çıkar. Yürüme süreleri yaklaşıktır.${c.source === "osm" ? " Bu şehirde sefer sıklığı bilgisi yok." : " Sıklık hafta içi öğleden önceye göredir."} Hatlar: ${c.source === "osm" ? "" : "Transitous, "}© OpenStreetMap katkıcıları.</p>`
      : c && !lines.length ? `<p class="hmeta">${esc(c.code)} havalimanı için açık kaynaklarda hat bilgisi bulunamadı.</p>` : s.air ? `<p class="hmeta">Havalimanı hatları bir sonraki taramada eklenecek.</p>` : ""}`;
}

let hmap = null;
async function drawHotelMap(t, r) {
  const box = $("#hmap"), panel = $("#hsel");
  if (!box || box.closest("[hidden]") || box.dataset.ready) return;
  box.dataset.ready = "1";
  const stays = r.hotel_stays, s = stays[Math.min(S.hotelTab[t.id] || 0, stays.length - 1)];
  const hotels = S.hotels.stays[s.key].hotels, lines = airLines(s), c = S.transit?.cities?.[s.air];
  let L;
  try { L = await loadLeaflet(); } catch (e) { box.textContent = `${e.message}. İnternet bağlantını kontrol et.`; return; }
  if (!document.contains(box)) return;
  hmap?.remove();
  const map = hmap = L.map(box, { scrollWheelZoom: false });
  map.attributionControl.setPrefix(false);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fit = (b, max = 15) => b.isValid() && map.fitBounds(b, { padding: [30, 30], maxZoom: max, animate: !still });
  const home = L.latLngBounds(hotels.filter((h) => h.lat).map((h) => [h.lat, h.lng]));
  map.setView(home.isValid() ? home.getCenter() : c?.centre || [0, 0], 13);
  let line = -1, chosen = -1;

  const drawn = lines.map((l) => {
    const g = L.layerGroup(), bounds = L.latLngBounds([]), dots = L.layerGroup();
    const one = (x, col, dash) => {
      const parts = (x.gs?.length ? x.gs : x.g ? [x.g] : []).map(decodeLine).filter((p) => p.length > 1);
      if (!parts.length) parts.push(x.stops.map((p) => [p[1], p[2]]));
      parts.forEach((p) => {
        L.polyline(p, { color: "#fff", weight: 8, opacity: 0.85, interactive: false }).addTo(g);
        L.polyline(p, { color: col, weight: 4.5, ...(dash ? { dashArray: "9 7" } : {}) }).addTo(g).on("click", () => pickLine(lines.indexOf(l)));
      });
      x.stops.forEach((p) => {
        bounds.extend([p[1], p[2]]);
        L.circleMarker([p[1], p[2]], { radius: 5, color: col, weight: 2.5, fillColor: "#fff", fillOpacity: 1 }).bindTooltip(esc(`${x.ref}: ${p[0]}`)).addTo(dots);
      });
    };
    if (l.then) one(l.then, lineColor(l.then), true);
    one(l, l.col);
    g.addTo(map);
    return { g, bounds, dots };
  });
  if (c?.airport) L.marker(c.airport, { icon: L.divIcon({ className: "", html: `<i class="pin k-depart">✈</i>`, iconSize: [30, 30], iconAnchor: [15, 15] }), title: `Havalimanı (${c.code})`, alt: "Havalimanı" }).addTo(map);
  if (c?.centre) L.marker(c.centre, { icon: L.divIcon({ className: "", html: `<i class="pin k-centre">★</i>`, iconSize: [30, 30], iconAnchor: [15, 15] }), title: "Şehir merkezi", alt: "Şehir merkezi" }).addTo(map).bindTooltip("Şehir merkezi");

  const marks = hotels.map((h, i) => h.lat ? L.marker([h.lat, h.lng], { icon: L.divIcon({ className: "hpin-w", html: `<b class="hpin">${fmtMoney(h.price, "EUR")}</b>`, iconSize: [0, 0] }), title: h.name, alt: h.name, riseOnHover: true }).addTo(map).on("click", () => show(i)) : null);
  const near = (h) => line < 0 || (lineStops(h, [lines[line]])[0]?.walk ?? 99) <= 10;
  const paint = () => {
    const mine = pickName(s.key);
    marks.forEach((m, i) => {
      if (!m) return;
      const el = m.getElement().firstElementChild, on = i === chosen, my = hotels[i].name === mine;
      el.classList.toggle("on", on); el.classList.toggle("mine", my); el.classList.toggle("off", !near(hotels[i]) && !on && !my);
      m.setZIndexOffset(on ? 3000 : my ? 2000 : near(hotels[i]) ? 500 : 0);
    });
  };
  function show(i) {
    chosen = i;
    const h = hotels[i], on = pickName(s.key) === h.name;
    panel.innerHTML = `<h4>${esc(h.name)}</h4><p>${h.score ?? "–"}/100, gecelik <b>${fmtMoney(h.price, "EUR")}${fx(h.price, "EUR") ? ` / ${fx(h.price, "EUR")}` : ""}</b>${h.station ? `, ${esc(h.station.name)} ${h.station.walk} dk yürüme` : ""}</p>
      ${lines.length ? `<ul class="hlines">${lineStops(h, lines).slice(0, 4).map((x) => `<li>${lineBadges(x.line)} ${esc(x.stop)}, ${x.walk > 25 ? "yürümeye uzak" : `${x.walk} dk yürüme`}</li>`).join("")}</ul>` : ""}
      <div class="hbtn">${hasMod(t, "itinerary") ? `<button type="button" class="btn ${on ? "primary" : ""}" data-mpick aria-pressed="${on}">${on ? "Seçildi" : "Bu oteli seç"}</button>` : ""}<button type="button" class="btn" data-mgo>Listede göster</button></div>`;
    const b = $("[data-mpick]", panel);
    if (b) b.onclick = () => { pickHotel(t, r, h.name); show(i); };
    $("[data-mgo]", panel).onclick = () => $(`#hotel-${i}`)?.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "center" });
    paint();
  }
  function pickLine(k) {
    line = line === k ? -1 : k;
    $$("[data-aline]").forEach((b) => b.setAttribute("aria-pressed", Number(b.dataset.aline) === line));
    drawn.forEach((d, i) => {
      if (line < 0 || line === i) d.g.addTo(map); else d.g.remove();
      if (line === i) d.dots.addTo(map); else d.dots.remove();
    });
    if (line < 0) { fit(home); if (chosen < 0) panel.innerHTML = `<p class="hmeta">Fiyata dokununca otelin bilgisi burada açılır.</p>`; }
    else {
      const b = L.latLngBounds(home.getSouthWest(), home.getNorthEast()).extend(drawn[line].bounds); if (c.airport) b.extend(c.airport);
      fit(b);
      chosen = -1;
      const n = hotels.filter((h) => h.lat && near(h)).length;
      panel.innerHTML = `<p>${lineBadges(lines[line])} durağı 10 dk yürüme içinde olan <b>${n}</b> otel var${n ? "; haritada koyu görünenler" : ""}.</p>`;
    }
    paint();
  }
  $$("[data-aline]").forEach((b) => (b.onclick = () => { pickLine(Number(b.dataset.aline)); box.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "nearest" }); }));
  box.repaint = paint;
  // Uzaktan bakınca fiyat etiketleri üst üste biner; o ölçekte oteller nokta olur.
  const size = () => box.classList.toggle("far", map.getZoom() < 12);
  map.on("zoomend", size); size();
  fit(home);
  const i = hotels.findIndex((h) => h.name === pickName(s.key) && h.lat);
  if (i >= 0) show(i); else paint();
}

function hotelsHtml(t, r) {
  if (t.hotels === false || S.settings?.hotels?.enabled === false) return "";
  const stays = r?.hotel_stays || [];
  if (!stays.length) return r?.headline || r?.fixed ? `<section class="hotels"><h3>Oteller</h3><p>Otel önerileri bir sonraki taramada eklenecek.</p></section>` : "";
  const sel = Math.min(S.hotelTab[t.id] || 0, stays.length - 1);
  const s = stays[sel];
  const e = S.hotels?.stays?.[s.key];
  const rate = S.results?.eur_rate;
  const hc = { min_score: 80, max_eur: 150, max_eur_ext: 200, count: 20, ...(S.settings.hotels || {}) };
  let html = `<section class="hotels"><h3>Oteller</h3>
    <p>${r.fixed ? "Seçtiğin tarihlerle" : "En uygun seçeneğin tarihleriyle"}. Fiyatlar gecelik, vergiler dahil, ${s.adults || 1} kişilik oda. Puanı ${hc.min_score}/100 ve üzeri oteller; özel banyosu teyitli olanlar ve metro ya da tren istasyonuna yakın olanlar öncelikli, liste ucuzdan pahalıya.</p>`;
  if (stays.length > 1) html += `<div class="seg htabs" role="group" aria-label="Durak">${stays.map((x, i) => `<button type="button" data-htab="${i}" aria-pressed="${i === sel}">${esc(x.label)}</button>`).join("")}</div>`;
  html += `<p class="hwhen"><b>${esc(s.label)}</b>, ${fmtRange(s.checkin, s.checkout)}, ${s.nights} gece</p>`;
  if (!e) html += `<p class="banner">Bu durak için otel araması sırada, bir sonraki taramada gelir.</p>`;
  else if (e.status === "error") html += `<p class="banner">${esc(e.message || "Otel listesi alınamadı.")} Bir sonraki taramada yeniden denenecek.</p>`;
  else if (!e.hotels?.length) html += `<p class="banner">Kriterlere uyan otel bulunamadı (${fmtMoney(e.limit_eur, "EUR")} sınırına kadar arandı).</p>`;
  else {
    const lim = e.extended ? `${fmtMoney(hc.max_eur, "EUR")} sınırında yeterli otel çıkmadığı için ${fmtMoney(e.limit_eur, "EUR")}'ya kadar genişletildi` : `${fmtMoney(e.limit_eur, "EUR")} sınırı içinde`;
    html += `<p class="hmeta">${e.hotels.length} otel, ${lim}. ${e.pool ? `${e.pool} otel tarandı. ` : ""}${e.mock ? "Demo verisi. " : ""}Güncelleme: ${fmtWhen(e.searched_at)}.</p>
      ${hotelMapHtml(s)}
      <ol class="hotel-list">${e.hotels.map((h, i) => hotelHtml(h, s.nights, rate, hasMod(t, "itinerary") ? s.key : null, airLines(s), i)).join("")}</ol>
      <p class="hmeta">Otel adına dokununca Google Otel sayfası bu tarihlerle açılır; oradan rezervasyon sitelerini karşılaştırabilirsin.</p>`;
  }
  return html + `</section>`;
}

function bindHotelTabs(t, r) {
  $$("[data-htab]").forEach((b) => (b.onclick = () => {
    S.hotelTab[t.id] = Number(b.dataset.htab);
    $("#hotels").innerHTML = hotelsHtml(t, r);
    bindHotelTabs(t, r);
  }));
  $$("[data-hpick]", $("#hotels")).forEach((b) => (b.onclick = () => pickHotel(t, r, b.dataset.hpick)));
  drawHotelMap(t, r);
}

function pickHotel(t, r, name) {
  const key = r.hotel_stays[Math.min(S.hotelTab[t.id] || 0, r.hotel_stays.length - 1)].key;
  const all = picks();
  all[key] = pickName(key) === name ? null : name;
  store.set("radar.hotelPick", all);
  $$("[data-hpick]", $("#hotels")).forEach((x) => {
    const on = all[key] === x.dataset.hpick;
    x.textContent = on ? "Seçildi" : "Bu oteli seç";
    x.classList.toggle("primary", on);
    x.setAttribute("aria-pressed", on);
    x.closest(".hotel").classList.toggle("picked", on);
  });
  if ($("#itin")) { $("#itin").innerHTML = planHtml(t, r); bindPlan(t, r); }
  $("#hmap")?.repaint?.();
  toast(all[key] ? "Otel seçildi. Gezi planı bölümünden planını yapabilirsin." : "Otel seçimi kaldırıldı.");
}

/* ---------- düzenleyici ---------- */
const ANKARA = { id: "city:ESB", label: "Ankara", country: "TR", airports: ["ESB"], rail: "Ankara" };

function newTrip() {
  const s = addDays(new Date(Date.UTC(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())), 30);
  return {
    id: "", name: "", active: true,
    window: { mode: "range", start: toISO(s), end: toISO(addDays(s, 8)) },
    flex_days: 2,
    route: { origins: [{ ...ANKARA }], stops: [{ places: [], stay_days: 6 }], destinations: [{ ...ANKARA }], modes: ["flight", "flight"] },
    stay_variation: 1, bags: "checked", passengers: 1, max_stops: 1, target_price: null, frequency: "daily",
  };
}

function estimate(t) {
  let S0, E0;
  if (t.window.mode === "month") {
    if (!t.window.month) return null;
    const [y, m] = t.window.month.split("-").map(Number);
    S0 = new Date(Date.UTC(y, m - 1, 1)); E0 = new Date(Date.UTC(y, m, 0));
  } else {
    if (!t.window.start || !t.window.end) return null;
    S0 = parseISO(t.window.start); E0 = parseISO(t.window.end);
  }
  if (E0 < S0) return { error: "Bitiş tarihi başlangıçtan önce." };
  const today = new Date(); const tomorrow = new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate() + 1));
  const f = Number(t.flex_days || 0);
  const lo = new Date(Math.max(addDays(S0, -f), tomorrow)), hi = addDays(E0, f);
  const v = Number(t.stay_variation || 0);
  const stops = t.route.stops;
  let combos = [[]];
  for (const s of stops) {
    const opts = [...new Set([...Array(2 * v + 1)].map((_, i) => Math.max(1, Number(s.stay_days) - v + i)))];
    combos = combos.flatMap((c) => opts.map((o) => [...c, o]));
  }
  const slots = [t.route.origins, ...stops.map((s) => s.places), t.route.destinations];
  const keys = new Map();
  let cands = 0;
  for (const st of combos) {
    const span = st.reduce((a, b) => a + b, 0) - (st.length - 1);
    for (let d = lo; addDays(d, span - 1) <= hi; d = addDays(d, 1)) {
      cands++;
      let cur = d;
      for (let i = 0; i < slots.length - 1; i++) {
        for (const a of slots[i]) for (const b of slots[i + 1]) {
          if (a.id === b.id) continue;
          const mode = t.route.modes[i] || "flight";
          const fl = mode !== "train" ? Math.max(1, (a.airports?.length || 0) * (b.airports?.length || 0)) : 0;
          const tr = mode !== "flight" ? 1 : 0;
          keys.set(`${i}|${a.id}|${b.id}|${toISO(cur)}`, fl + tr);
        }
        cur = addDays(cur, st[i] - 1);
      }
    }
  }
  const requests = [...keys.values()].reduce((a, b) => a + b, 0);
  cands *= slots.reduce((a, l) => a * Math.max(1, l.length), 1);
  return { span: totalDays(t), cands, requests, lo: toISO(lo), hi: toISO(hi), windowDays: Math.round((E0 - S0) / 86400000) + 1 };
}

let draft = null;
function renderEdit(id) {
  const existing = id ? S.trips.find((x) => x.id === id) : null;
  if (id && !existing) { location.hash = "#/"; return; }
  if (!draft || draft._for !== (id || "new")) {
    draft = existing ? JSON.parse(JSON.stringify(existing)) : newTrip();
    draft._for = id || "new";
  }
  setChrome(existing ? "Seyahati düzenle" : "Yeni seyahat", !!existing, existing ? "list" : "new");
  const t = draft, w = t.window;
  const travel = t.travel !== false;
  if (!travel && w.mode === "month") { w.mode = "range"; w.start = w.start || `${w.month}-01`; }
  const chips = (list, slot) => list.map((p, i) => `<span class="chip">${esc(p.label)} <small>${esc((p.airports || []).join(" "))}</small><button type="button" aria-label="${esc(p.label)} kaldır" data-rm="${slot}:${i}">×</button></span>`).join("")
    + `<button type="button" class="chip add" data-add="${slot}">${list.length ? "Alternatif şehir ekle" : "Şehir seç"}</button>`;
  const manualRow = (i) => {
    if ((t.route.modes[i] || "flight") === "flight") return "";
    const m = (t.route.manual_prices || [])[i] || {};
    const cur = m.currency || "EUR";
    return `<div class="manual-price"><label for="mp${i}">Elle tren fiyatı</label>
      <input type="number" id="mp${i}" min="0" step="any" inputmode="decimal" data-manual="${i}" value="${m.amount ?? ""}" placeholder="boş">
      <select data-mcur="${i}" aria-label="${i + 1}. bacak elle fiyat para birimi">${["EUR", "TRY"].map((c) => `<option ${c === cur ? "selected" : ""}>${c}</option>`).join("")}</select>
      <div class="hint">Otomatik tren fiyatı bulunamazsa toplamda bu fiyat kullanılır. Boş bırakırsan otobüs fiyatı denenir.</div></div>`;
  };
  const modeSeg = (i) => `<div class="leg-mode"><span>Ulaşım</span><div class="seg" role="group" aria-label="${i + 1}. bacak ulaşım türü">${Object.entries(MODES).map(([k, v]) => `<button type="button" data-mode="${i}:${k}" aria-pressed="${(t.route.modes[i] || "flight") === k}">${v}</button>`).join("")}</div></div>${manualRow(i)}`;

  let stopsHtml = "";
  t.route.stops.forEach((s, i) => {
    stopsHtml += `<div class="node"><h4>${t.route.stops.length > 1 ? `${i + 1}. durak` : "Gidilecek şehir"}${t.route.stops.length > 1 ? `<button type="button" class="btn ghost x" data-rmstop="${i}">Durağı kaldır</button>` : ""}</h4>
      ${travel ? modeSeg(i) : ""}
      <div class="chips" style="margin-top:10px">${chips(s.places, `s${i}`)}</div>
      <label class="stay">Konaklama <input type="number" min="1" max="60" value="${s.stay_days}" data-stay="${i}" aria-label="${i + 1}. durak konaklama günü"> gün <span class="hint">(varış ve ayrılış günü dahil)</span></label>
    </div>`;
  });

  view.innerHTML = `<form class="form" id="f" novalidate>
    <div class="field"><label for="name">Seyahat adı</label><input type="text" id="name" value="${esc(t.name)}" placeholder="ör. Budapeşte – Mart" required></div>

    <div class="field"><span class="label">Bu seyahatte ne planlansın?</span>
      ${[["travel", "Uçuş / yolculuk planı", "En uygun gün ve biletleri arar."], ["hotels", "Konaklama", "Her şehir için otel önerir."], ["itinerary", "Gezi planı", "Gün gün, saatli gezi planı çıkarır."]].map(([k, l, h]) => `<label class="check"><input type="checkbox" data-module="${k}" ${t[k] === false ? "" : "checked"}><span>${l}<small class="hint">${h}</small></span></label>`).join("")}
    </div>

    ${!travel ? `<div class="field"><label for="start">Varış günü</label><input type="date" id="start" value="${esc(w.start || "")}"><div class="hint">Dönüş günü, aşağıdaki konaklama sürelerinden hesaplanır. Varış ve dönüş saatini Gezi planı bölümünde girersin.</div></div>` : `<div class="field"><span class="label">Tarih</span>
      <div class="seg" role="group" aria-label="Tarih türü"><button type="button" data-wmode="range" aria-pressed="${w.mode !== "month"}">Tarih aralığı</button><button type="button" data-wmode="month" aria-pressed="${w.mode === "month"}">Bütün ay</button></div>
      ${w.mode === "month"
        ? `<div style="margin-top:10px"><input type="month" id="month" value="${esc(w.month || (w.start || "").slice(0, 7))}" aria-label="Ay"></div><div class="hint">Ayın en uygun günleri aranır.</div>`
        : `<div class="two" style="margin-top:10px"><input type="date" id="start" value="${esc(w.start || "")}" aria-label="En erken gidiş"><input type="date" id="end" value="${esc(w.end || "")}" aria-label="En geç dönüş"></div><div class="hint">En erken gidiş ve en geç dönüş günü.</div>`}
    </div>
    <div class="field"><label for="flex">Tarih esnekliği</label>
      <select id="flex">${[0, 1, 2, 3].map((n) => `<option value="${n}" ${Number(t.flex_days) === n ? "selected" : ""}>${n ? `±${n} gün esnet, ayrıca öner` : "Esnetme"}</option>`).join("")}</select>
    </div>`}

    <div class="route-edit">
      ${travel ? `<div class="node"><h4>Kalkış</h4><div class="chips">${chips(t.route.origins, "o")}</div></div>` : ""}
      ${stopsHtml}
      <div class="node"><button type="button" class="btn ghost" id="addstop" style="padding-left:0">+ Ara durak ekle</button></div>
      ${travel ? `<div class="node end"><h4>Dönüş varışı</h4>${modeSeg(t.route.stops.length)}<div class="chips" style="margin-top:10px">${chips(t.route.destinations, "d")}</div></div>` : ""}
    </div>

    ${!travel ? `<div class="field"><label for="pax">Kişi</label><input type="number" id="pax" min="1" max="9" value="${t.passengers || 1}"></div>` : `<label class="check"><input type="checkbox" id="vary" ${Number(t.stay_variation) ? "checked" : ""}> <span>Bir gün kısa ve uzun konaklamayı da öner</span></label>

    <div class="field"><label for="bags">Valiz</label><select id="bags">${Object.entries(BAGS).map(([k, v]) => `<option value="${k}" ${t.bags === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
    <div class="two">
      <div class="field"><label for="pax">Yolcu</label><input type="number" id="pax" min="1" max="9" value="${t.passengers || 1}"></div>
      <div class="field"><label for="stops">Aktarma</label><select id="stops">${[["", "Fark etmez"], ["0", "Yalnızca direkt"], ["1", "En fazla 1"], ["2", "En fazla 2"]].map(([v, l]) => `<option value="${v}" ${String(t.max_stops ?? "") === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    </div>
    <div class="field"><label for="target">Hedef fiyat (isteğe bağlı)</label><input type="number" id="target" min="0" step="100" value="${t.target_price ?? ""}" placeholder="Bu tutarın altına inince haber ver"></div>
    <div class="field"><label for="freq">Kontrol sıklığı</label><select id="freq">${Object.entries(FREQ).map(([k, v]) => `<option value="${k}" ${(t.frequency || "daily") === k ? "selected" : ""}>${v}</option>`).join("")}</select>
      <div class="hint">Saatte bir kontrolde bu seyahat her saat yeniden aranır. Google'ın sorguları engelleme ihtimali arttığı için saatlik kontrolü birkaç seyahatle sınırlı tut.</div></div>`}

    <div class="summary" id="sum" aria-live="polite"></div>
    <div class="actions row"><button class="btn accent" type="submit">${existing ? "Kaydet" : "Kaydet ve taramayı başlat"}</button><a class="btn ghost" href="${existing ? `#/trip/${encodeURIComponent(existing.id)}` : "#/"}" id="cancel">Vazgeç</a></div>
  </form>`;

  const sum = () => {
    const el = $("#sum");
    if (!travel) { el.innerHTML = w.start ? `<b>Toplam ${totalDays(t)} gün</b>, ${esc(windowText(t))}. Uçuş aranmaz.` : "Varış gününü seç."; return; }
    const e = estimate(t);
    if (!e) { el.textContent = "Tarihleri seç."; return; }
    if (e.error) { el.textContent = e.error; return; }
    const emptySlot = [t.route.origins, ...t.route.stops.map((x) => x.places), t.route.destinations].some((l) => !l.length);
    const limit = Number(S.settings.max_requests_per_run || 400);
    el.innerHTML = `<b>Toplam ${e.span} gün</b> (her durakta varış ve ayrılış günü dahil). ${w.mode === "month" ? windowText(t).replace(" boyunca", "") : `${e.windowDays} günlük aralık`}${t.flex_days ? `, esneklikle ${fmtRange(e.lo, e.hi)}` : ""}.<br>${emptySlot ? "Şehirleri seçince sorgu sayısı hesaplanır." : e.cands ? `${fmtNum(e.cands)} tarih ve şehir kombinasyonu, yaklaşık ${fmtNum(e.requests)} sorgu.` : "Bu ayarlarla uygun gün kalmıyor: süreyi kısalt ya da aralığı genişlet."}${t.frequency === "hourly" && !emptySlot && e.cands ? ` Saatlik kontrolde günde yaklaşık ${fmtNum(e.requests * 24)} sorgu eder.` : ""}${e.requests > limit ? ` <span class="warn">Tarama başına sorgu sınırını (${limit}) aşıyor; esnekliği azalt ya da Ayarlar'dan sınırı artır.</span>` : ""}`;
  };
  sum();

  const f = $("#f");
  f.addEventListener("input", (ev) => {
    const el = ev.target;
    if (el.id === "name") t.name = el.value;
    if (el.id === "start") w.start = el.value;
    if (el.id === "end") w.end = el.value;
    if (el.id === "month") w.month = el.value;
    if (el.id === "flex") t.flex_days = Number(el.value);
    if (el.id === "vary") t.stay_variation = el.checked ? 1 : 0;
    if (el.id === "bags") t.bags = el.value;
    if (el.id === "pax") t.passengers = Math.max(1, Math.min(9, Number(el.value) || 1));
    if (el.id === "stops") t.max_stops = el.value === "" ? null : Number(el.value);
    if (el.id === "target") t.target_price = el.value === "" ? null : Number(el.value);
    if (el.id === "freq") t.frequency = el.value;
    if (el.dataset.module) {
      t[el.dataset.module] = el.checked;
      if (["travel", "hotels", "itinerary"].every((k) => t[k] === false)) { t[el.dataset.module] = true; el.checked = true; toast("En az bir bölüm seçili kalmalı.", true); }
      else if (el.dataset.module === "travel") { renderEdit(id); return; }
    }
    if (el.dataset.stay != null) t.route.stops[Number(el.dataset.stay)].stay_days = Math.max(1, Number(el.value) || 1);
    if (el.dataset.manual != null || el.dataset.mcur != null) {
      const i = Number(el.dataset.manual ?? el.dataset.mcur);
      const mp = (t.route.manual_prices = t.route.manual_prices || []);
      while (mp.length <= i) mp.push(null);
      const amount = $(`[data-manual="${i}"]`, f).value;
      mp[i] = amount === "" || Number(amount) <= 0 ? null : { amount: Number(amount), currency: $(`[data-mcur="${i}"]`, f).value };
    }
    sum();
  });
  f.addEventListener("click", async (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.dataset.wmode) {
      w.mode = b.dataset.wmode;
      if (w.mode === "month" && !w.month) w.month = (w.start || toISO(new Date())).slice(0, 7);
      if (w.mode === "range" && !w.start && w.month) { w.start = `${w.month}-01`; w.end = `${w.month}-10`; }
      renderEdit(id);
    } else if (b.dataset.mode) {
      const [i, m] = b.dataset.mode.split(":"); t.route.modes[Number(i)] = m; renderEdit(id);
    } else if (b.dataset.rm) {
      const [slot, i] = b.dataset.rm.split(":"); slotList(t, slot).splice(Number(i), 1); renderEdit(id);
    } else if (b.dataset.add) {
      const p = await pickPlace(b.dataset.add === "o" || b.dataset.add === "d" ? "TR" : null);
      if (p) { const l = slotList(t, b.dataset.add); if (!l.some((x) => x.id === p.id)) l.push(p); renderEdit(id); }
    } else if (b.dataset.rmstop) {
      t.route.stops.splice(Number(b.dataset.rmstop), 1);
      t.route.modes.splice(Number(b.dataset.rmstop) + 1, 1);
      if (t.route.manual_prices) t.route.manual_prices.splice(Number(b.dataset.rmstop) + 1, 1);
      renderEdit(id);
    } else if (b.id === "addstop") {
      t.route.stops.push({ places: [], stay_days: 3 });
      t.route.modes.splice(t.route.stops.length - 1, 0, "flight");
      if (t.route.manual_prices) t.route.manual_prices.splice(t.route.stops.length - 1, 0, null);
      renderEdit(id);
    }
  });
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const problems = [];
    if (!t.name.trim()) problems.push("seyahat adı");
    if (travel && !t.route.origins.length) problems.push("kalkış şehri");
    if (travel && !t.route.destinations.length) problems.push("dönüş varışı");
    t.route.stops.forEach((s, i) => { if (!s.places.length) problems.push(`${i + 1}. durak şehri`); });
    if (!travel && w.start) w.end = toISO(addDays(parseISO(w.start), totalDays(t) - 1));
    const e = travel ? estimate(t) : w.start ? {} : null;
    if (!e || e.error) problems.push("geçerli tarih");
    if (problems.length) { toast(`Eksik: ${problems.join(", ")}`, true); return; }
    while (t.route.modes.length < t.route.stops.length + 1) t.route.modes.push("flight");
    t.route.modes = t.route.modes.slice(0, t.route.stops.length + 1);
    const mp = t.route.modes.map((m, i) => (m !== "flight" && t.route.manual_prices?.[i]) || null);
    if (mp.some(Boolean)) t.route.manual_prices = mp; else delete t.route.manual_prices;
    const clean = JSON.parse(JSON.stringify(t)); delete clean._for;
    if (!clean.id) clean.id = slug(clean.name) + "-" + Math.random().toString(36).slice(2, 6);
    const before = S.trips;
    S.trips = existing ? S.trips.map((x) => (x.id === existing.id ? clean : x)) : [...S.trips, clean];
    const btn = $("button[type=submit]", f); btn.disabled = true;
    try {
      await saveTrips(`${existing ? "Seyahat güncellendi" : "Yeni seyahat"}: ${clean.name}`);
      draft = null;
      toast(isDemo() ? "Bu cihazda kaydedildi (demo)." : "Kaydedildi. Tarama sıraya alındı.");
      location.hash = `#/trip/${encodeURIComponent(clean.id)}`;
    } catch (err) { S.trips = before; btn.disabled = false; toast(err.message, true); }
  });
  $("#cancel").addEventListener("click", () => { draft = null; });
}
function slotList(t, slot) {
  if (slot === "o") return t.route.origins;
  if (slot === "d") return t.route.destinations;
  return t.route.stops[Number(slot.slice(1))].places;
}
const slug = (s) => norm(s).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 30) || "seyahat";

/* ---------- yer seçici ---------- */
let regionNames;
try { regionNames = new Intl.DisplayNames(["tr"], { type: "region" }); } catch { regionNames = { of: (c) => c }; }
const countryName = (cc) => { try { return regionNames.of(cc) || cc; } catch { return cc; } };

async function pickPlace(defaultCountry) {
  const places = await loadPlaces();
  const dlg = $("#picker"), sel = $("#picker-country"), q = $("#picker-q"), list = $("#picker-list");
  if (!sel.options.length) {
    const ccs = [...new Set(places.map((p) => p.cc))].map((cc) => [cc, countryName(cc)]).sort((a, b) => (a[0] === "TR" ? -1 : b[0] === "TR" ? 1 : a[1].localeCompare(b[1], "tr")));
    sel.innerHTML = `<option value="">Tüm ülkeler</option>` + ccs.map(([cc, n]) => `<option value="${cc}">${esc(n)}</option>`).join("");
  }
  sel.value = defaultCountry ?? store.get("radar.lastCountry", "");
  q.value = "";
  const draw = () => {
    const cc = sel.value, needle = norm(q.value.trim());
    let items = places.filter((p) => (!cc || p.cc === cc) && (!needle || p.key.includes(needle)));
    if (!cc && !needle) items = items.filter((p) => p.kind === "c" && ["TR", "DE", "HU", "AT", "CZ", "IT", "FR", "GB", "NL", "ES", "GR"].includes(p.cc));
    if (needle) items.sort((a, b) => (norm(a.label).startsWith(needle) ? 0 : 1) - (norm(b.label).startsWith(needle) ? 0 : 1) || (a.codes.join(" ") === needle.toUpperCase() ? -1 : 0));
    list.innerHTML = items.slice(0, 250).map((p, i) => `<li class="${p.kind === "a" ? "sub" : ""}"><button type="button" data-i="${places.indexOf(p)}">
      <span class="pl">${esc(p.label)}${cc ? "" : `, ${esc(countryName(p.cc))}`}</span><span class="pc">${esc(p.codes.join(" "))}</span><span class="ps">${esc(p.sub)}</span></button></li>`).join("")
      || `<li style="padding:16px">Sonuç yok. Farklı bir yazım ya da havalimanı kodu dene.</li>`;
  };
  draw();
  return new Promise((resolve) => {
    const done = (val) => { sel.oninput = q.oninput = list.onclick = $("#picker-close").onclick = dlg.onclose = null; dlg.close(); resolve(val); };
    sel.oninput = () => { store.set("radar.lastCountry", sel.value); draw(); };
    q.oninput = draw;
    list.onclick = (ev) => {
      const b = ev.target.closest("button[data-i]");
      if (!b) return;
      const p = places[Number(b.dataset.i)];
      done({ id: p.id, label: p.label, country: p.cc, airports: p.codes, rail: p.rail });
    };
    $("#picker-close").onclick = () => done(null);
    dlg.onclose = () => resolve(null);
    dlg.showModal();
    setTimeout(() => q.focus(), 50);
  });
}

/* ---------- ayarlar ---------- */
function renderSettings() {
  setChrome("Ayarlar", false, "settings");
  const s = { currency: "TRY", flight_provider: "kiwi", max_requests_per_run: 400, train_providers: ["regiojet", "db", "tcdd"], ...S.settings };
  const n = { on_first_result: true, drop_percent: 5, on_new_low: true, daily_summary: false, ...(S.settings.notify || {}) };
  const channels = S.results?.notification_channels || [];
  const h = { enabled: true, max_eur: 150, max_eur_ext: 200, min_score: 80, count: 20, ...(S.settings.hotels || {}) };
  view.innerHTML = `<form class="form" id="cf">
    <h2 style="font:600 22px/1.2 var(--font);margin:18px 0 0">GitHub bağlantısı</h2>
    <p class="hint">Seyahatler ve sonuçlar senin GitHub deponda durur. Anahtar yalnızca bu cihazda saklanır.</p>
    <div class="field"><label for="repo">Depo</label><input type="text" id="repo" value="${esc(cfg.repo)}" placeholder="kullanici-adi/bilet-radari" autocapitalize="off" spellcheck="false"></div>
    <div class="field"><label for="token">Erişim anahtarı (fine-grained token)</label><input type="password" id="token" value="${esc(cfg.token)}" placeholder="github_pat_…" autocomplete="off">
      <div class="hint">Yalnızca bu depo için; Contents ve Actions izinleri “Read and write”. Kurulum rehberinde adım adım anlatılıyor.</div></div>
    <div class="field"><label for="branch">Dal</label><input type="text" id="branch" value="${esc(cfg.branch || "main")}"></div>
    <div class="row" style="margin-top:14px"><button class="btn primary" type="button" id="connect">Bağlan ve kaydet</button>${isDemo() ? "" : `<button class="btn ghost" type="button" id="forget">Bağlantıyı kaldır</button>`}</div>

    <h2 style="font:600 22px/1.2 var(--font);margin:34px 0 0">Tarama</h2>
    <div class="two">
      <div class="field"><label for="currency">Para birimi</label><select id="currency">${["TRY", "EUR", "USD"].map((c) => `<option ${s.currency === c ? "selected" : ""}>${c}</option>`).join("")}</select></div>
      <div class="field"><label for="limit">Tarama başına sorgu sınırı</label><input type="number" id="limit" min="20" max="2000" value="${s.max_requests_per_run}"></div>
    </div>
    <div class="field"><label for="provider">Uçuş fiyat kaynağı</label><select id="provider">
      <option value="kiwi" ${!["google", "serpapi"].includes(s.flight_provider) ? "selected" : ""}>Kiwi.com + Enuygun karşılaştırması (ücretsiz)</option>
      <option value="google" ${s.flight_provider === "google" ? "selected" : ""}>Google Flights (17 Aralık'tan beri çalışmıyor)</option>
      <option value="serpapi" ${s.flight_provider === "serpapi" ? "selected" : ""}>SerpApi (anahtar gerekir, bagaj hariç)</option></select></div>
    <div class="field"><span class="label">Tren kaynakları</span>
      <label class="check"><input type="checkbox" id="tp-rj" ${s.train_providers.includes("regiojet") ? "checked" : ""}><span>Orta Avrupa: RegioJet (Çekya, Slovakya, Macaristan, Avusturya ve çevresi)</span></label>
      <label class="check"><input type="checkbox" id="tp-db" ${s.train_providers.includes("db") ? "checked" : ""}><span>Avrupa: Deutsche Bahn (GitHub sunucularını engelliyor; ev sunucusunda çalışır)</span></label>
      <label class="check"><input type="checkbox" id="tp-tcdd" ${s.train_providers.includes("tcdd") ? "checked" : ""}><span>Türkiye: TCDD (deneysel, TCDD_TOKEN gerekir)</span></label></div>

    <h2 style="font:600 22px/1.2 var(--font);margin:34px 0 0">Oteller</h2>
    <p class="hint">Her seyahatin en uygun seçeneğindeki duraklar için Google Otel'den öneri toplanır, günde bir yenilenir. Sınırdaki otel sayısı yetmezse genişletme tutarına kadar aranır. Puan 100 üzerindendir; sayı her durak içindir.</p>
    <label class="check"><input type="checkbox" id="h-on" ${h.enabled !== false ? "checked" : ""}><span>Otel önerilerini ara</span></label>
    <div class="two">
      <div class="field"><label for="h-max">Gecelik sınır (€)</label><input type="number" id="h-max" min="20" max="2000" value="${h.max_eur}"></div>
      <div class="field"><label for="h-ext">Genişletme (€)</label><input type="number" id="h-ext" min="20" max="3000" value="${h.max_eur_ext}"></div>
    </div>
    <div class="two">
      <div class="field"><label for="h-score">En düşük puan</label><input type="number" id="h-score" min="50" max="100" value="${h.min_score}"></div>
      <div class="field"><label for="h-count">Öneri sayısı</label><input type="number" id="h-count" min="5" max="40" value="${h.count}"></div>
    </div>

    <h2 style="font:600 22px/1.2 var(--font);margin:34px 0 0">Bildirimler</h2>
    <p class="hint">${channels.length ? `Etkin kanallar: ${channels.join(", ")}.` : "Henüz bildirim kanalı tanımlı değil. Telegram, e-posta ya da ntfy için kurulum rehberindeki gizli değişkenleri ekle."}</p>
    <label class="check"><input type="checkbox" id="n-first" ${n.on_first_result ? "checked" : ""}><span>Yeni seyahatin ilk sonucu çıkınca</span></label>
    <label class="check"><input type="checkbox" id="n-low" ${n.on_new_low ? "checked" : ""}><span>Şimdiye kadarki en düşük fiyat görülünce</span></label>
    <div class="field"><label for="n-drop">Fiyat şu oranda düşünce haber ver (%)</label><input type="number" id="n-drop" min="0" max="90" value="${n.drop_percent}"></div>
    <label class="check"><input type="checkbox" id="n-daily" ${n.daily_summary ? "checked" : ""}><span>Değişiklik olmasa da her gün özet gönder</span></label>
    <div class="actions static row"><button class="btn accent" type="button" id="savesettings">Tarama ayarlarını kaydet</button></div>
  </form>`;

  $("#connect").onclick = async () => {
    const next = { repo: $("#repo").value.trim().replace(/^https:\/\/github\.com\//, "").replace(/\/$/, ""), token: $("#token").value.trim(), branch: $("#branch").value.trim() || "main" };
    if (!/^[\w.-]+\/[\w.-]+$/.test(next.repo) || !next.token) { toast("Depo “kullanıcı/depo” biçiminde olmalı ve anahtar boş olmamalı.", true); return; }
    const old = cfg; cfg = next;
    try {
      const r = await gh.req("");
      const repo = await r.json();
      if (!repo.permissions?.push) throw new Error("Anahtarın bu depoya yazma izni yok (Contents: Read and write).");
      store.set("radar.cfg", cfg);
      S.loaded = false; await loadAll(); renderStatus();
      toast(`${repo.full_name} bağlandı.`);
      location.hash = "#/";
    } catch (e) {
      cfg = old;
      toast(e instanceof TypeError ? "GitHub'a ulaşılamadı. Önizleme sürümündeysen uygulamayı kendi GitHub Pages adresinde aç." : e.message, true);
    }
  };
  const forget = $("#forget");
  if (forget) forget.onclick = async () => { cfg = { repo: "", token: "", branch: "main" }; store.set("radar.cfg", cfg); await loadAll(); renderStatus(); toast("Bağlantı kaldırıldı, demo gösteriliyor."); route(); };
  $("#savesettings").onclick = async () => {
    const next = { ...S.settings, currency: $("#currency").value, max_requests_per_run: Number($("#limit").value) || 400, flight_provider: $("#provider").value,
      train_providers: [$("#tp-rj").checked && "regiojet", $("#tp-db").checked && "db", $("#tp-tcdd").checked && "tcdd"].filter(Boolean),
      notify: { ...(S.settings.notify || {}), on_first_result: $("#n-first").checked, on_new_low: $("#n-low").checked, drop_percent: Number($("#n-drop").value) || 0, daily_summary: $("#n-daily").checked },
      hotels: { ...(S.settings.hotels || {}), enabled: $("#h-on").checked, max_eur: Number($("#h-max").value) || 150,
        max_eur_ext: Math.max(Number($("#h-ext").value) || 200, Number($("#h-max").value) || 150),
        min_score: Number($("#h-score").value) || 80, count: Number($("#h-count").value) || 20 } };
    try {
      if (isDemo()) store.set("radar.demoSettings", next);
      else await queued(() => putWithRetry("config/settings.json", next, "settingsSha", "Tarama ayarları güncellendi"));
      S.settings = next; toast("Ayarlar kaydedildi.");
    } catch (e) { toast(e.message, true); }
  };
}

/* ---------- yönlendirme ---------- */
function setChrome(title, back, tab) {
  $("#title").textContent = title;
  $("#back").hidden = !back;
  $$("nav.tabs a").forEach((a) => (a.dataset.tab === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  document.title = title === "Bilet Radarı" ? title : `${title} – Bilet Radarı`;
}
$("#back").onclick = () => (history.length > 1 ? history.back() : (location.hash = "#/"));

function route() {
  if (!S.loaded) { view.innerHTML = `<p style="padding:30px 0">Yükleniyor…</p>`; return; }
  const [, page, arg] = (location.hash || "#/").split("/");
  const a = arg ? decodeURIComponent(arg) : null;
  if (page !== "edit" && page !== "new") draft = null;
  if (page === "trip") renderDetail(a);
  else if (page === "edit") renderEdit(a);
  else if (page === "new") renderEdit(null);
  else if (page === "settings") renderSettings();
  else renderList();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
window.addEventListener("resize", () => requestAnimationFrame(() => { drawRoute(); drawTrend(); }));
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollRun(); });

(async () => {
  route();
  await loadAll();
  renderStatus();
  route();
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
})();
