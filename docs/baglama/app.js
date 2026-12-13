/* Bağlama Çalıştırıcı (uzun sap)
 * - Nota görselinden (JPEG/PNG) parça oluşturma: Claude görseli okur, ikinci turda kontrol eder, tempo yoksa web'de araştırır
 * - Porte üzerinde (VexFlow) nota adları ve sözlerle takip; sapta parmak, tel, tezene
 * - Doğru icra: tel modeli sentezi (çift tel, gövde rezonansı, tezene sesi, isteğe bağlı açık tel demi)
 * - Mikrofondan perde algılama (YIN), hata defteri, küçük parça → büyük parça → tamamı planı
 */
"use strict";
const $ = (s) => document.querySelector(s);
const VF = window.Vex && (window.Vex.Flow || window.Vex);
const LS = {
  get(k, d) { try { const v = JSON.parse(localStorage.getItem("bg:" + k)); return v ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("bg:" + k, JSON.stringify(v)); } catch (e) { console.warn(e); } },
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* ======================= Ayarlar ======================= */
const DEFAULTS = { apiKey: "", model: "claude-opus-5-5", offset: -1200, tol: 35, octFree: true, gate: 0.01, latency: 80,
  passAcc: 90, passCount: 2, neck: "uzun", duzen: "baglama", dem: true, fill: false, verify: true, akort: "Do-Fa-Sib", uclu: "duu", tzSheet: false, ghRepo: "", ghToken: "", rhythm: true, rtol: 110 };
let S = { ...DEFAULTS, ...LS.get("settings", {}) };
const saveSettings = () => LS.set("settings", S);

/* ======================= Nota yazımı ======================= */
const LETTER = { do: 0, re: 1, mi: 2, fa: 3, sol: 4, la: 5, si: 6, c: 0, d: 1, e: 2, f: 3, g: 4, a: 5, b: 6 };
const LET_CENTS = [-900, -700, -500, -400, -200, 0, 200]; // 4. oktav, La4 = 0
const LET_NAME = ["Do", "Re", "Mi", "Fa", "Sol", "La", "Si"];
const LET_LATIN = ["c", "d", "e", "f", "g", "a", "b"];
const ACC = { "#": 100, "♯": 100, b: -100, "♭": -100, k: -50, "+": 50 };
const ACC_TXT = { 100: "♯", "-100": "♭", "-50": "♭½", 50: "♯½", 0: "" };
const ACC_VF = { 100: "#", "-100": "b", "-50": "bs", 50: "+" };
const TOKEN = /^(do|re|mi|fa|sol|la|si|[a-g])(#|♯|b|♭|k|\+)?(\d)?(?::(\d*\.?\d+(?:\/\d+)?))?(?:@([0-5])?([↓↑duDU])?)?(~)?$/i;
const REST = /^(-|sus)(?::(\d*\.?\d+(?:\/\d+)?))?$/i;
/** "Donanım: Sib, Mib" → { map: {harf: sent}, spec: VexFlow anahtar adı, alter } */
const SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6], FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]; // Fa Do Sol Re La Mi Si / Si Mi La Re Sol Do Fa
const KEY_SHARP = ["C", "G", "D", "A", "E", "B", "F#", "C#"], KEY_FLAT = ["C", "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb"];
function parseKey(v) {
  const map = {}; let n = 0;
  for (const t of String(v).split(/[\s,;/]+/)) {
    const m = t.match(/^(do|re|mi|fa|sol|la|si|[a-g])(#|♯|b|♭|k|\+)$/i); if (!m) continue;
    map[LETTER[m[1].toLowerCase()]] = ACC[m[2]] ?? ACC[m[2].toLowerCase()]; n++;
  }
  if (!n) return null;
  const ks = Object.keys(map).map(Number), sharp = ks.every((k) => map[k] > 0), flat = ks.every((k) => map[k] < 0);
  let spec = null, alter = null;
  const ord = sharp ? SHARP_ORDER : flat ? FLAT_ORDER : null;
  if (ord && ks.length <= 7 && ord.slice(0, ks.length).every((k) => k in map)) {
    spec = (sharp ? KEY_SHARP : KEY_FLAT)[ks.length];
    alter = ord.slice(0, ks.length).map((k) => ACC_VF[map[k]]);
  }
  return { map, spec, alter };
}
/** "Akort: Do-Fa-Sib" → alt telin sesi; yazılı La4'ün çalınan yüksekliği (sent, 440 Hz'e göre) */
function akortOffset(v) {
  const m = String(v).trim().match(/^(do|re|mi|fa|sol|la|si|[a-g])(#|♯|b|♭)?/i);
  if (!m) return null;
  const rel = LET_CENTS[LETTER[m[1].toLowerCase()]] + (m[2] ? ACC[m[2]] ?? ACC[m[2].toLowerCase()] ?? 0 : 0);
  let best = rel, bd = Infinity;
  for (let o = -3; o <= 1; o++) { const c = rel + o * 1200, d = Math.abs(c + 1200) - (c > -1200 ? 0.5 : 0); if (d < bd) { bd = d; best = c; } }
  return best; // uzun sap La akortu = -1200 (alt tel La3); en yakın oktav seçilir
}
const parseDur = (s) => { if (!s) return 1; if (s.includes("/")) { const [a, b] = s.split("/").map(Number); return a / b; } return Number(s); };

/** algılanan perde (La4 = 0 sent) → okunur ad */
function centsLabel(c, withOct = false) {
  if (c == null) return "es";
  const st = Math.round(c / 50) * 50;
  const oct = Math.floor((st + 900) / 1200) + 4;
  const rel = st - (oct - 4) * 1200;
  let best = null;
  LET_CENTS.forEach((v, i) => {
    const d = rel - v;
    if ([0, -50, 50, -100, 100].includes(d)) {
      const score = Math.abs(d) + (d > 0 ? ([0, 3, 4].includes(i) ? 0 : 2) : 1); // Do♯, Fa♯, Sol♯; Si♭, Mi♭
      if (!best || score < best.score) best = { name: LET_NAME[i], d, score };
    }
  });
  return best ? best.name + ACC_TXT[best.d] + (withOct ? oct : "") : "?";
}
const nl = (n) => n.label || centsLabel(n.c);

function usulInfo(usul) {
  const m = (usul || "").match(/(\d+)\s*\/\s*(\d+)/);
  if (!m) return { num: 4, den: 4, bar: 4, ts: null };
  const num = +m[1], den = +m[2];
  return { num, den, bar: num * 4 / den, ts: `${num}/${den}` };
}

function parseSong(text) {
  const meta = { title: "", artist: "", tempo: null, usul: "", tempoSource: "", source: "", duzen: "", akort: "", akortOffset: null, key: null };
  const notes = [], lines = [], sections = [], bars = [], errors = [], printed = new Map();
  let beat = 0, prev = 0, pendingComment = "", sec = null, lastLine = null;
  const ensureSec = () => { if (!sec) { sec = { name: "Bölüm 1", lines: [] }; sections.push(sec); } };
  text.split(/\r?\n/).forEach((raw, ln) => {
    const line = raw.trim();
    if (!line) return;
    if (line.startsWith("//")) { pendingComment = (pendingComment ? pendingComment + " " : "") + line.slice(2).trim(); return; }
    if (line.startsWith(">")) { // söz satırı: önceki nota satırına hecelerle hizalanır
      if (!lastLine) return;
      const toks = line.slice(1).trim().split(/\s+/); let k = 0;
      for (let i = lastLine.start; i < lastLine.end; i++) {
        const n = notes[i]; if (n.c == null || n.tied) continue;
        const t = toks[k++]; if (t && t !== "_") n.lyric = t.replace(/_/g, " ");
      }
      return;
    }
    const h = line.match(/^#{1,3}(?!\d)\s*(.+)$/);
    if (h) { sec = { name: h[1].trim(), lines: [] }; sections.push(sec); return; }
    const m = line.match(/^(başlık|baslik|title|tempo|usul|ölçü|olcu|tempokaynak|kaynak|derleyen|notaya alan|notalayan|söz-müzik|söz müzik|söz\/müzik|sanatçı|sanatci|besteci|yöre|yore|düzen|duzen|akort|üçlü|uclu|donanım|donanim)\s*:\s*(.*)$/i);
    if (m) {
      const k = m[1].toLocaleLowerCase("tr");
      const v = m[2].trim();
      if (k.startsWith("ba") || k === "title") meta.title = v;
      else if (k === "düzen" || k === "duzen") { const d = v.toLocaleLowerCase("tr"); meta.duzen = /kara|bozuk/.test(d) ? "bozuk" : /ba[gğ]lama|normal/.test(d) ? "baglama" : ""; }
      else if (k === "üçlü" || k === "uclu") meta.uclu = /↓\s*↓|d\s*d|2\s*aşağı/i.test(v) ? "ddu" : "duu";
      else if (k === "donanım" || k === "donanim") meta.key = parseKey(v);
      else if (k === "akort") { meta.akort = v; meta.akortOffset = akortOffset(v); }
      else if (k === "tempo") { const n = parseFloat(v); if (n > 0) meta.tempo = n; }
      else if (k === "tempokaynak") meta.tempoSource = v;
      else if (["usul", "ölçü", "olcu"].includes(k)) meta.usul = v;
      else if (["kaynak", "derleyen", "notaya alan", "notalayan", "yöre", "yore"].includes(k)) meta.source += (meta.source ? " • " : "") + `${m[1]}: ${v}`;
      else meta.artist = v;
      return;
    }
    ensureSec();
    const L = { name: "", sec: sections.length - 1, start: notes.length, end: 0, comment: pendingComment };
    pendingComment = "";
    for (let tok of line.split(/[\s,]+/)) {
      if (!tok) continue;
      if (/^\|+[:]?$|^:\|+$|^\|\|$/.test(tok)) { bars.push(beat); continue; }
      const pm = tok.match(/^#(\d+)$/); if (pm) { printed.set(+beat.toFixed(4), +pm[1]); continue; } // notadaki ölçü numarası
      const lead = tok.startsWith("|"), trail = tok.endsWith("|");
      tok = tok.replace(/\|/g, "");
      if (lead) bars.push(beat);
      const bOpen = tok.startsWith("["), bClose = tok.endsWith("]"); // elle kiriş grubu: [Fa5:1/2 Mi5:1/2 Re5:1/2]
      tok = tok.replace(/[\[\]]/g, "");
      if (!tok) continue;
      let r;
      if ((r = tok.match(REST))) { const dur = parseDur(r[2]); notes.push({ c: null, dur, beat, line: lines.length, bOpen, bClose }); beat += dur; if (trail) bars.push(beat); continue; }
      if ((r = tok.match(TOKEN))) {
        const li = LETTER[r[1].toLowerCase()];
        const accV = r[2] ? ACC[r[2]] ?? ACC[r[2].toLowerCase()] ?? 0 : 0;
        const st = LET_CENTS[li] + accV;
        let c;
        if (r[3]) c = st + (Number(r[3]) - 4) * 1200;
        else { c = st; let bd = Infinity; for (let o = -2; o <= 2; o++) { const cc = st + o * 1200, d = Math.abs(cc - prev); if (d < bd) { bd = d; c = cc; } } }
        const dur = parseDur(r[4]);
        const fing = r[5] != null ? Number(r[5]) : null;
        const tz = r[6] ? (/[↓d]/i.test(r[6]) ? "↓" : "↑") : null;
        if (!(dur > 0)) { errors.push(`Satır ${ln + 1}: "${tok}" süresi okunamadı`); continue; }
        const oct = 4 + Math.round((c - st) / 1200);
        const n = { c, dur, beat, line: lines.length, label: LET_NAME[li] + ACC_TXT[accV], key: `${LET_LATIN[li]}/${oct}`, vfAcc: ACC_VF[accV], tie: !!r[7], fing, tz, bOpen, bClose, li, oct, accV };
        const p = notes[notes.length - 1];
        if (p && p.tie && p.c === c) n.tied = true; // bağ: önceki notanın devamı
        notes.push(n); prev = c; beat += dur;
        if (trail) bars.push(beat);
        continue;
      }
      errors.push(`Satır ${ln + 1}: "${tok}" anlaşılamadı`);
    }
    L.end = notes.length;
    if (L.end > L.start) { sec.lines.push(lines.length); lines.push(L); lastLine = L; }
  });
  const secs = sections.filter((s) => s.lines.length);
  secs.forEach((s, si) => s.lines.forEach((li, k) => { lines[li].name = `${s.name} · ${k + 1}`; lines[li].sec = si; }));
  const U = usulInfo(meta.usul);
  let barList = bars;
  if (!bars.length) { barList = []; for (let b = U.bar; b < beat - 1e-6; b += U.bar) barList.push(b); }
  return { meta, notes, lines, sections: secs, bars: barList, errors, totalBeats: beat, usul: U, printed };
}

/* Çalışma planı: küçük parçalar → büyük parçalar → tamamı */
function buildPlan(song) {
  const steps = [];
  const sig = (a, b) => song.notes.slice(a, b).map((n) => `${n.c}:${n.dur}${n.tie ? "~" : ""}`).join(" ");
  const seenL = new Set(), seenB = new Set();
  song.lines.forEach((l, i) => { // tekrar (|: :|, volta) açılınca aynı satır bir daha çalışılmaz
    const k = sig(l.start, l.end); if (seenL.has(k)) return; seenL.add(k);
    steps.push({ key: "k" + i, kind: "Küçük", name: l.name, start: l.start, end: l.end, comment: l.comment });
  });
  let bigs = song.sections.map((s, i) => ({ name: s.name, start: song.lines[s.lines[0]].start, end: song.lines[s.lines.at(-1)].end, key: "b" + i }));
  if (bigs.length <= 1 && song.lines.length > 2) {
    bigs = [];
    for (let i = 0; i < song.lines.length; i += 2) {
      const a = song.lines[i], b = song.lines[Math.min(i + 1, song.lines.length - 1)];
      bigs.push({ name: `${i + 1}–${Math.min(i + 2, song.lines.length)}. satırlar`, start: a.start, end: b.end, key: "b" + i });
    }
  }
  bigs = bigs.filter((b) => { const k = sig(b.start, b.end); if (seenB.has(k)) return false; seenB.add(k); return true; });
  if (bigs.length > 1) bigs.forEach((b) => steps.push({ ...b, kind: "Büyük" }));
  if (song.notes.length) steps.push({ key: "all", kind: "Tamamı", name: "Parçanın tamamı", start: 0, end: song.notes.length });
  return steps;
}

/* ======================= Bağlama (uzun sap) ======================= */
// Bir oktavdaki 17 perde (yaklaşık sent; bağlama perde düzeni)
const FRETS = [0, 90, 150, 204, 294, 350, 408, 498, 588, 650, 702, 792, 850, 906, 996, 1050, 1110];
const fretCents = (n) => Math.floor(n / 17) * 1200 + FRETS[n % 17];
const neckFrets = () => (S.neck === "kisa" ? 20 : 24); // uzun sap ~23-24 perde, kısa sap ~17-20
const neckMax = () => fretCents(neckFrets());
const DUZEN = {
  baglama: { name: "Bağlama düzeni", strings: [{ name: "Üst", note: "Re", c: -700 }, { name: "Orta", note: "Sol", c: -200 }, { name: "Alt", note: "La", c: 0 }] },
  bozuk: { name: "Bozuk (kara) düzen", strings: [{ name: "Üst", note: "Sol", c: -200 }, { name: "Orta", note: "Re", c: -700 }, { name: "Alt", note: "La", c: 0 }] },
};
const duzenKey = () => (song?.meta?.duzen || S.duzen);
const duzenObj = () => DUZEN[duzenKey()] || DUZEN.baglama;
const strings = () => duzenObj().strings;
/** çalınan yükseklik: parçanın akortu (Akort: başlığı) ya da ayarlardaki/kalibrasyondaki kayma */
const curAkort = () => (song?.meta?.akort || S.akort || "").trim();
const akKey = (a) => { const m = a.match(/^(do|re|mi|fa|sol|la|si|[a-g])(#|♯|b|♭)?/i); return m ? (m[1] + (m[2] || "")).toLowerCase().replace("♯", "#").replace("♭", "b") : ""; };
const effOffset = () => {
  const a = curAkort(); if (!a || akortOffset(a) == null) return S.offset;
  const c = LS.get("cal:ak:" + akKey(a), null); // bu akort için kalibrasyonla ölçülen gerçek yükseklik (oktav dahil)
  return c != null ? c : akortOffset(a);
};

function fretOn(s, c) {
  let rel = c - strings()[s].c;
  while (rel < 0) rel += 1200;
  while (rel > neckMax() + 30) rel -= 1200;
  const oct = Math.floor(rel / 1200), w = rel - oct * 1200;
  let bi = 0, bd = Infinity;
  FRETS.forEach((f, i) => { const d = Math.abs(f - w); if (d < bd) { bd = d; bi = i; } });
  const fret = Math.abs(1200 - w) < bd ? (oct + 1) * 17 : oct * 17 + bi;
  return { s, fret, cents: fretCents(fret) };
}
function chooseString(c) {
  const st = strings();
  if (c >= st[2].c - 10) return 2; // melodi teli (alt, La)
  let best = -1;
  st.forEach((x, i) => { if (x.c <= c + 10 && (best < 0 || x.c > st[best].c)) best = i; });
  return best < 0 ? st.reduce((a, x, i) => (x.c < st[a].c ? i : a), 0) : best;
}
/** her notaya tel, perde, parmak (öneri) ve tezene yönü ekler */
const FNAME = ["0 (boş)", "1 işaret", "2 orta", "3 yüzük", "4 serçe", "5 başparmak"];
/* ======================= Tezene motoru =======================
 * Kaynak: Benli (2023), "Bağlama öğretiminde ve icrasında tezene kalıplarının sistematiği",
 * Rast Müzikoloji Dergisi 11(3) 363-394 — Tablo 3-11 ve Figür 1.
 * - Vuruş içinde ikili bölünme: tezene birimi ızgarasında çift konum ↓, tek konum ↑
 *   (♪♬ = ↓ ↓↑, ♬♪ = ↓↑ ↓, ♬♬ = ↓↑↓↑, senkop ♬♪♬ = ↓ ↑ ↑, ♪.♬ = ↓ ↑, ♬♪. = ↓ ↑).
 * - Üçlü yapı (üçleme, 6/8-9/8-12/8 ve aksakların 3'lü grupları): ↓ ↑ ↑.
 *   Grup içinde onaltılık varsa her sekizlik başı ↓, araları ↑; onaltılıktan sonraki sekizlik ↓.
 * - Es sonrası tezene baştan (↓) başlar. Vuruş başındaki sekizlik esten sonra gelen üç sekizlik
 *   ("es + üçlü") normalde 1 aşağı 2 yukarı (↓ ↑ ↑) çalınır; bazı parçalarda 2 aşağı 1 yukarı (↓ ↓ ↑).
 *   Bu tercih Ayarlar'dan ya da parçaya "Üçlü: ↓↓↑" başlığıyla verilir.
 */
function usulGroups(U, usulText) {
  const m = String(usulText || "").match(/\(([\d+\s]+)\)|(\d+(?:\s*\+\s*\d+)+)/);
  let parts = m ? (m[1] || m[2]).split("+").map((x) => +x.trim()).filter(Boolean) : null;
  if (U.den === 8) {
    if (!parts || parts.reduce((a, b) => a + b, 0) !== U.num)
      parts = { 2: [2], 3: [3], 4: [2, 2], 5: [2, 3], 6: [3, 3], 7: [2, 2, 3], 8: [3, 2, 3], 9: [2, 2, 2, 3], 10: [3, 2, 2, 3], 12: [3, 3, 3, 3] }[U.num]
        || Array.from({ length: Math.ceil(U.num / 2) }, (_, k) => (k * 2 + 2 <= U.num ? 2 : 1));
    let t = 0; return parts.map((p) => { const g = { start: t, len: p / 2, tern: p === 3 }; t += p / 2; return g; });
  }
  const q = 4 / U.den; // dörtlük cinsinden bir usul zamanı
  return Array.from({ length: U.num }, (_, k) => ({ start: k * q, len: q, tern: false }));
}
const isTrip = (d) => Math.abs(d * 3 - Math.round(d * 3)) < 0.02 && Math.abs(d * 4 - Math.round(d * 4)) > 0.02;
/** porte dizgisindeki kiriş grupları: notadaki [ ] grupları ya da standart gruplama (4/4'te yarım ölçü, 3/4'te vuruş, x/8'de usul grubu) */
function beamGroups(song) {
  const N = song.notes, U = song.usul, out = [];
  const bars = [0, ...song.bars.filter((b) => b > 1e-6), song.totalBeats + 1];
  const win = U.den === 8 ? usulGroups(U, song.meta.usul).map((g) => [g.start, g.start + g.len]) :
    U.num % 2 === 0 ? Array.from({ length: U.num / 2 }, (_, k) => [k * 2 * 4 / U.den, (k + 1) * 2 * 4 / U.den]) :
    Array.from({ length: U.num }, (_, k) => [k * 4 / U.den, (k + 1) * 4 / U.den]);
  for (let b = 0; b < bars.length - 1; b++) {
    const idx = []; N.forEach((n, i) => { if (n.beat >= bars[b] - 1e-6 && n.beat < bars[b + 1] - 1e-6) idx.push(i); });
    if (!idx.length) continue;
    if (idx.some((i) => N[i].bOpen)) { // notadaki gruplar
      let g = null;
      for (const i of idx) { const n = N[i]; if (n.bOpen) g = []; if (g && n.c != null) g.push(i); if (n.bClose && g) { if (g.length > 1) out.push(g); g = null; } }
      continue;
    }
    for (const [w0, w1] of win) {
      let g = [];
      for (const i of idx) {
        const n = N[i], r = n.beat - bars[b];
        if (r < w0 - 1e-6 || r >= w1 - 1e-6) continue;
        if (n.c != null && n.dur <= 0.5 + 1e-6) g.push(i); else { if (g.length > 1) out.push(g); g = []; }
      }
      if (g.length > 1) out.push(g);
    }
  }
  return out;
}
function tezeneEngine(song) {
  const N = song.notes, U = song.usul, G = usulGroups(U, song.meta.usul);
  N.forEach((n, i) => { if (!n.tied) { let d = n.dur, j = i; while (N[j]?.tie && N[j + 1]?.tied) { d += N[j + 1].dur; j++; } n.full = d; } else n.full = 0; });
  const pat = (song.meta.uclu || S.uclu) === "ddu" ? ["↓", "↓", "↑"] : ["↓", "↑", "↑"];
  const bars = [0, ...song.bars];
  const mStart = (b) => { let s0 = 0; for (const x of bars) if (x <= b + 1e-6) s0 = x; return s0; };
  const groupOf = (b) => { const ms = mStart(b), r = b - ms; let g = G[G.length - 1]; for (const x of G) if (r >= x.start - 1e-6 && r < x.start + x.len - 1e-6) { g = x; break; } return { ...g, abs: ms + g.start }; };
  const prevEl = (i) => { for (let j = i - 1; j >= 0; j--) if (!N[j].tied) return N[j]; return null; };
  // Kiriş grupları (notada birleştirilmiş notalar) tezene birimidir: sekizliklerden oluşan grup ↓ ile başlar;
  // 2'li ↓↑, 3'lü ↓↑↑ (ya da ↓↓↑), 4'lü ↓↑↓↑. Onaltılık içeren gruplar vuruş ızgarasına göre (Benli, Tablo 6).
  const forced = new Map();
  for (const grp of beamGroups(song)) {
    const st = grp.map((i) => N[i]).filter((x) => !x.tied);
    if (st.length < 2 || !st.every((x) => Math.abs(x.full - 0.5) < 0.01 || (Math.abs(x.dur - 0.5) < 0.01))) continue;
    if (grp.some((i) => N[i].dur < 0.49)) continue;
    const p2 = st.length === 3 ? pat : st.map((_, k) => (k % 2 ? "↑" : "↓"));
    st.forEach((x, k) => forced.set(x, p2[k]));
  }
  N.forEach((n, i) => {
    n.tez = "↓";
    if (n.c == null || n.tied) return;
    if (forced.has(n)) { n.tez = forced.get(n); return; }
    const g = groupOf(n.beat), pos = n.beat - g.abs, prev = prevEl(i);
    const afterRest = prev && prev.c == null && pos > 0.01;
    if (isTrip(n.dur)) { const k = Math.round(pos / n.dur) % 3; n.tez = pat[k] || "↓"; return; }
    if (afterRest) { n.tez = "↓"; return; } // es sonrası tezene baştan
    const inG = N.filter((x) => !x.tied && x.beat >= g.abs - 1e-6 && x.beat < g.abs + g.len - 1e-6);
    const has16 = (a, b) => inG.some((x) => { const r = x.beat - g.abs; return r > a + 0.01 && r < b - 0.01 && Math.abs((r * 4) % 2 - 1) < 0.05; });
    if (!g.tern) {
      const offs = inG.map((x) => x.beat - g.abs);
      const u = offs.some((r) => Math.abs(r * 4 - Math.round(r * 4)) < 0.02 && Math.round(r * 4) % 2 === 1) || inG.some((x) => x.dur < 0.49 && !isTrip(x.dur)) ? 0.25 : 0.5;
      if (inG.length === 1 && pos < 0.01) { // vuruşta tek nota: 3/4'te ↓ ↑ ↑ (Benli, Tablo 4), diğerlerinde ↓
        n.tez = U.num === 3 && U.den === 4 && n.dur >= 0.99 ? ["↓", "↑", "↑"][Math.round((n.beat - mStart(n.beat)) / g.len) % 3] : "↓"; return; }
      const k = Math.round(pos / u);
      n.tez = k % 2 === 0 ? "↓" : "↑";
      return;
    }
    // üçlü grup (3 sekizlik)
    const j = Math.floor(pos / 0.5 + 1e-6), off = pos - j * 0.5;
    if (off > 0.01) { n.tez = "↑"; return; }
    if (j === 0) { n.tez = "↓"; return; }
    n.tez = has16((j - 1) * 0.5, j * 0.5 + 0.001) || (prev && prev.tez === "↑" && prev.dur < 0.49) ? "↓" : "↑";
  });
  if (S.tzSheet) N.forEach((n) => { if (n.tz && n.c != null) n.tez = n.tz; }); // notadaki oklar (isteğe bağlı)
}
function annotate(song) {
  tezeneEngine(song);
  let base = 90, lastS = 2;
  song.notes.forEach((n, i) => {
    // bağlı notaların toplam süresi
    if (!n.tied) { let d = n.dur, j = i; while (song.notes[j]?.tie && song.notes[j + 1]?.tied) { d += song.notes[j + 1].dur; j++; } n.full = d; }
    else n.full = 0;
    if (n.c == null) return;
    const s = n.fing === 5 ? 0 : n.fing === 0 && n.c >= -10 ? 2 : chooseString(n.c); // 5 = başparmakla üst tel
    const p = fretOn(s, n.c);
    if (s !== lastS) base = 90;
    lastS = s;
    let finger = 0;
    if (p.fret > 0) {
      const r = p.cents;
      if (r < base - 20) base = Math.max(90, r - 300);
      else if (r > base + 440) base = r;
      finger = Math.min(3, 1 + Math.floor((r - base + 20) / 150));
    }
    if (n.fing != null) finger = n.fing; // notada yazılı parmak
    n.pos = { ...p, finger };
  });
}

/* ======================= Ses motoru =======================
 * Bağlama sesi fiziksel modelle üretilir:
 * - Her tel: genişletilmiş Karplus–Strong (tezene biçimli üçgen uyarım, tezene konumu tarak filtresi,
 *   çelik telin sertliği için dağılım (all-pass) süzgeci, frekansa bağlı sönüm, kesin akort).
 * - Tel grupları: üst ve orta tel çift, alt tel üçlü (biri bir oktav pes "bam" teli); teller hafif
 *   farklı akortlu ve tezene yönüne göre birkaç ms arayla vurulur.
 * - Tekne: dut teknenin rezonansları (modal darbe yanıtı) ile evrişim, ardından küçük oda yankısı. */
let ac = null, master = null, bus = null, recDest = null;
function bodyIR(ctx) {
  const sr = ctx.sampleRate, len = Math.floor(sr * 0.32), ir = ctx.createBuffer(2, len, sr);
  // ladin göğüs + dut tekne: Helmholtz ~150 Hz, göğüs modları; yüksek modlar hızlı söner
  const modes = [[148, 0.07, 0.55], [232, 0.06, 1.0], [298, 0.045, 0.55], [405, 0.04, 0.8], [520, 0.035, 0.5], [655, 0.03, 0.55],
    [820, 0.026, 0.45], [1010, 0.022, 0.42], [1280, 0.018, 0.4], [1620, 0.015, 0.36], [2050, 0.012, 0.34], [2600, 0.01, 0.3],
    [3300, 0.008, 0.26], [4200, 0.006, 0.2], [5400, 0.005, 0.12]];
  for (let ch = 0; ch < 2; ch++) {
    const d = ir.getChannelData(ch), R = rng(11 + ch * 97);
    d[0] = 1.0;
    for (const [f, tau, amp] of modes) {
      const ff = f * (1 + (R() - 0.5) * 0.03), ph = R() * Math.PI * 2, w = (2 * Math.PI * ff) / sr, k = Math.exp(-1 / (tau * sr));
      let e = amp * 0.11;
      for (let i = 1; i < len; i++) { d[i] += e * Math.sin(w * i + ph); e *= k; if (e < 1e-6) break; }
    }
    let e = 0.05; const k = Math.exp(-1 / (0.012 * sr));
    for (let i = 1; i < len; i++) { d[i] += (R() * 2 - 1) * e; e *= k; }
  }
  return ir;
}
function roomIR(ctx) {
  const sr = ctx.sampleRate, len = Math.floor(sr * 1.1), ir = ctx.createBuffer(2, len, sr);
  for (let ch = 0; ch < 2; ch++) {
    const d = ir.getChannelData(ch), R = rng(5 + ch);
    let lp = 0;
    for (let i = 0; i < len; i++) {
      const t = i / sr, env = Math.exp(-t / 0.22) * (t < 0.008 ? t / 0.008 : 1);
      lp = lp * 0.6 + (R() * 2 - 1) * 0.4; // koyulaştırılmış kuyruk
      d[i] = lp * env;
    }
    [0.011, 0.017, 0.023, 0.031].forEach((tt, j) => { const i = Math.floor(tt * sr) + ch * 37; if (i < len) d[i] += 0.5 / (j + 1); });
  }
  return ir;
}
function buildChain(ctx) {
  const m = ctx.createGain(); m.gain.value = 0.9;
  const comp = ctx.createDynamicsCompressor(); comp.threshold.value = -14; comp.knee.value = 12; comp.ratio.value = 3; comp.attack.value = 0.004; comp.release.value = 0.15;
  m.connect(comp).connect(ctx.destination);
  const b = ctx.createGain();
  const hp = ctx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = 75; hp.Q.value = 0.7;
  const body = ctx.createConvolver(); body.normalize = true; body.buffer = bodyIR(ctx);
  const direct = ctx.createGain(); direct.gain.value = 0.32;      // telin doğrudan sesi
  const bodyG = ctx.createGain(); bodyG.gain.value = 0.95;       // teknenin sesi
  const pres = ctx.createBiquadFilter(); pres.type = "peaking"; pres.frequency.value = 2900; pres.gain.value = 2.5; pres.Q.value = 1;
  const hs = ctx.createBiquadFilter(); hs.type = "highshelf"; hs.frequency.value = 7500; hs.gain.value = -5;
  const mix = ctx.createGain();
  b.connect(hp); hp.connect(direct).connect(mix); hp.connect(body).connect(bodyG).connect(mix);
  mix.connect(pres).connect(hs);
  const room = ctx.createConvolver(); room.buffer = roomIR(ctx);
  const dry = ctx.createGain(); dry.gain.value = 0.92;
  const wet = ctx.createGain(); wet.gain.value = 0.14;
  hs.connect(dry).connect(m); hs.connect(room).connect(wet).connect(m);
  return { master: m, bus: b };
}
function audio() {
  if (!ac) {
    ac = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: "interactive" });
    ({ master, bus } = buildChain(ac));
  }
  if (ac.state === "suspended") ac.resume();
  return ac;
}
const pluckCache = new Map();
/** Tek çelik tel: genişletilmiş Karplus–Strong. {buf, P}: P = gerçek döngü uzunluğu (örnek), çalma hızı f·P/sr. */
function stringBuffer(ctx, freq, bright = 1) {
  const sr = ctx.sampleRate, key = `${sr}|${Math.round(freq * 4)}|${bright}`;
  if (pluckCache.has(key)) return pluckCache.get(key);
  const P0 = sr / freq;
  // çelik tel sertliği: all-pass katsayısı (pes tellerde biraz daha fazla dağılım)
  const a = -Math.min(0.55, 0.18 + 60 / freq);
  const w0 = (2 * Math.PI * freq) / sr;
  // H_ap = (a + e^-jw)/(1 + a e^-jw): faz gecikmesi (örnek)
  const ang = (re, im) => Math.atan2(im, re);
  const dAp = -(ang(a + Math.cos(w0), -Math.sin(w0)) - ang(1 + a * Math.cos(w0), -a * Math.sin(w0))) / w0;
  const sLp = 0.5 - Math.min(0.42, 0.06 + bright * 0.3); // döngü alçak geçiren: küçük = parlak
  const dLp = -ang((1 - sLp) + sLp * Math.cos(w0), -sLp * Math.sin(w0)) / w0;
  const N = Math.max(8, Math.floor(P0 - dAp - dLp));
  const P = N + dAp + dLp;
  const t60 = Math.max(2.2, Math.min(7, 7.5 - freq / 160));
  const len = Math.floor(sr * Math.min(t60 * 0.9, 5.5));
  const buf = ctx.createBuffer(1, len, sr), out = buf.getChannelData(0);
  // uyarım: tezenenin teli köprüye yakın (≈ %13) çekip bırakması → üçgen biçim + az gürültü
  const R = rng(Math.round(freq * 13)), ring = new Float32Array(N), pp = Math.max(2, Math.round(N * 0.13));
  for (let i = 0; i < N; i++) ring[i] = (i < pp ? i / pp : (N - i) / (N - pp)) + (R() * 2 - 1) * 0.08;
  // tezene ucu yumuşaklığı: hafif yumuşatma
  for (let p = 0; p < (bright > 0.8 ? 1 : 2); p++) for (let i = 1; i < N; i++) ring[i] = 0.6 * ring[i] + 0.4 * ring[i - 1];
  let mean = 0; for (let i = 0; i < N; i++) mean += ring[i]; mean /= N; for (let i = 0; i < N; i++) ring[i] -= mean;
  let mx = 0; for (let i = 0; i < N; i++) mx = Math.max(mx, Math.abs(ring[i])); for (let i = 0; i < N; i++) ring[i] /= mx || 1;
  const g = Math.pow(0.001, 1 / (freq * t60));
  let idx = 0, apX = 0, apY = 0, prev = 0;
  for (let i = 0; i < len; i++) {
    const v = ring[idx];
    out[i] = v;
    // döngü: alçak geçiren (iki uçlu) → sertlik all-pass → sönüm
    const lp = (1 - sLp) * v + sLp * prev; prev = v;
    const y = a * lp + apX - a * apY; apX = lp; apY = y;
    ring[idx] = g * y;
    idx = idx + 1 === N ? 0 : idx + 1;
  }
  // köprü tarafı: hızlı başlangıç parlaklığı (tezene "çıt"ı) için ilk 3 ms'ye hafif yükselti
  const res = { buf, P };
  pluckCache.set(key, res);
  return res;
}
const writtenToHz = (c) => 440 * Math.pow(2, (c + effOffset()) / 1200);
/** Tel grubu yapısı: [detune sent, kazanç, oktav] — üst/orta çift, alt üçlü (bam teli bir oktav pes) */
const COURSES = [[[0, 0.52, 0], [3.5, 0.48, 0]], [[0, 0.52, 0], [-3, 0.48, 0]], [[0, 0.42, 0], [2.6, 0.38, 0], [-1.5, 0.3, -1]]];
/** Bir notayı tel grubundan çalar. s: tel (0 üst, 1 orta, 2 alt), dir: "↓" / "↑" tezene yönü */
function pluck(c, t, dur, gain, out, s = 2, dir = "↓", ctx = ac, dest = bus) {
  const f = writtenToHz(c);
  const srcs = [];
  const course = COURSES[s] || COURSES[2];
  const order = dir === "↑" ? course.slice().reverse() : course; // tezene telleri sırayla vurur
  order.forEach(([det, amp, oct], k) => {
    const ff = f * Math.pow(2, oct + det / 1200);
    const { buf, P } = stringBuffer(ctx, ff, dir === "↑" ? 0.8 : 1);
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.playbackRate.value = (ff * P) / ctx.sampleRate;
    const g = ctx.createGain(), tt = t + k * (0.0035 + 0.0015 * (k % 2));
    g.gain.setValueAtTime(gain * amp, tt);
    const rel = tt + Math.max(0.05, dur);
    g.gain.setValueAtTime(gain * amp, rel);
    g.gain.setTargetAtTime(0.0001, rel, 0.035); // parmak kalkınca tel susar
    src.connect(g).connect(out || dest);
    src.start(tt); src.stop(rel + 0.25);
    srcs.push(src);
  });
  // tezene sesi: plastik ucun tele çarpması
  const sr = ctx.sampleRate, nb = ctx.createBuffer(1, Math.floor(sr * 0.008), sr), nd = nb.getChannelData(0), R = rng(Math.round(t * 1000));
  for (let i = 0; i < nd.length; i++) nd[i] = (R() * 2 - 1) * Math.pow(1 - i / nd.length, 3);
  const ns = ctx.createBufferSource(); ns.buffer = nb;
  const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = dir === "↑" ? 2600 : 3400; bp.Q.value = 1.1;
  const ng = ctx.createGain(); ng.gain.value = gain * 0.09;
  ns.connect(bp).connect(ng).connect(out || dest); ns.start(t);
  srcs.push(ns);
  return srcs;
}
function click(t, accent) {
  const o = ac.createOscillator(), g = ac.createGain();
  o.frequency.value = accent ? 1700 : 1150;
  g.gain.setValueAtTime(accent ? 0.3 : 0.16, t);
  g.gain.exponentialRampToValueAtTime(0.001, t + 0.035);
  o.connect(g).connect(master); o.start(t); o.stop(t + 0.04);
  return o;
}

/* ======================= Perde algılama (YIN) ======================= */
let mic = null, analyser = null, tbuf = null, yinBuf = null;
async function startMic() {
  audio();
  if (mic) return;
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  const src = ac.createMediaStreamSource(stream);
  analyser = ac.createAnalyser(); analyser.fftSize = 2048;
  src.connect(analyser);
  tbuf = new Float32Array(analyser.fftSize); yinBuf = new Float32Array(1024);
  mic = { stream, src };
}
function stopMic() { if (!mic) return; mic.stream.getTracks().forEach((t) => t.stop()); mic.src.disconnect(); mic = null; analyser = null; }
function yin(x, sr) {
  const W = 1024, tauMax = Math.min(1000, Math.floor(sr / 55)), tauMin = Math.floor(sr / 1400);
  const d = yinBuf; d[0] = 1; let run = 0;
  for (let tau = 1; tau < tauMax; tau++) {
    let s = 0; for (let j = 0; j < W; j++) { const df = x[j] - x[j + tau]; s += df * df; }
    run += s; d[tau] = run ? s * tau / run : 1;
  }
  let tau = -1;
  for (let t = tauMin; t < tauMax - 1; t++) if (d[t] < 0.15) { while (t + 1 < tauMax && d[t + 1] < d[t]) t++; tau = t; break; }
  if (tau < 0) return null;
  const a = d[tau - 1], b = d[tau], c = d[tau + 1], den = a - 2 * b + c;
  return { f: sr / (tau + (den ? (a - c) / (2 * den) : 0)), clarity: 1 - b };
}
const fold = (d) => ((d % 1200) + 1800) % 1200 - 600;
const det = { rms: 0, slow: 0, lastOnset: 0, hist: [], stable: null, lastStable: null, event: 0, onsets: [] };
const addOnset = (t) => { det.onsets.push(t); if (det.onsets.length > 400) det.onsets.splice(0, 100); };
function analyse(now) {
  if (!analyser) return;
  analyser.getFloatTimeDomainData(tbuf);
  let s = 0; for (let i = 0; i < tbuf.length; i++) s += tbuf[i] * tbuf[i];
  const rms = Math.sqrt(s / tbuf.length); det.rms = rms;
  if (rms > det.slow * 1.6 && rms > S.gate * 1.5 && now - det.lastOnset > 0.09) { det.lastOnset = now; det.event++; addOnset(now); }
  det.slow = det.slow * 0.93 + rms * 0.07;
  let c = null;
  if (rms > S.gate) { const p = yin(tbuf, ac.sampleRate); if (p && p.clarity > 0.8) c = 1200 * Math.log2(p.f / 440) - (calib ? 0 : effOffset()); }
  det.hist.push(c); if (det.hist.length > 6) det.hist.shift();
  const last = det.hist.slice(-3);
  if (last.every((v) => v != null) && Math.max(...last) - Math.min(...last) < 40) {
    const st = last.slice().sort((a, b) => a - b)[1];
    if (det.lastStable != null && Math.abs(fold(st - det.lastStable)) > 70) { det.event++; if (now - det.lastOnset > 0.09) { det.lastOnset = now; addOnset(now - 0.03); } } // çekme/hammer-on: yeni nota başlangıcı
    det.stable = st; det.lastStable = st;
  } else det.stable = null;
  if (c == null && rms < S.gate) det.lastStable = null;
}
const diffCents = (got, exp) => (S.octFree ? fold(got - exp) : got - exp);
const matches = (got, exp) => exp != null && got != null && Math.abs(diffCents(got, exp)) <= S.tol;

/* ======================= Görsel deposu (IndexedDB) ======================= */
const idb = (() => {
  let dbp = null;
  const open = () => dbp || (dbp = new Promise((res, rej) => { const r = indexedDB.open("baglama", 1); r.onupgradeneeded = () => r.result.createObjectStore("img"); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); }));
  const tx = async (mode, fn) => { const db = await open(); return new Promise((res, rej) => { const t = db.transaction("img", mode); const q = fn(t.objectStore("img")); t.oncomplete = () => res(q && q.result); t.onerror = () => rej(t.error); }); };
  return { get: (k) => tx("readonly", (s) => s.get(k)).catch(() => null), set: (k, v) => tx("readwrite", (s) => s.put(v, k)), del: (k) => tx("readwrite", (s) => s.delete(k)).catch(() => null) };
})();
async function fileToJpeg(file, max = 2200) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error(file.name + " açılamadı")); i.src = url; });
    const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas"); c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
    const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.9);
  } finally { URL.revokeObjectURL(url); }
}

/* ======================= Durum ======================= */
let songs = LS.get("songs", null);
const SAMPLE = `Başlık: Alıştırma – Hüseyni dizisi
Usul: 4/4
Tempo: 72
TempoKaynak: alıştırma temposu
// Alt telde (La teli). Tezene vuruşta aşağı, ara vuruşta yukarı.
## Çıkış
La4:1/2 Sik4:1/2 Do5:1/2 Re5:1/2 Mi5:1 Re5:1 |
Do5:1/2 Re5:1/2 Mi5:1/2 Fa#5:1/2 Mi5:2 |
## İniş
Mi5:1/2 Re5:1/2 Do5:1/2 Sik4:1/2 La4:1 Sik4:1 |
Do5:1/2 Sik4:1/2 La4:1/2 Sol4:1/2 La4:2 |
`;
if (!songs || !songs.length) { songs = [{ id: "ornek", text: SAMPLE }]; LS.set("songs", songs); }
let curId = LS.get("cur", songs[0].id);
let song, plan, stepIdx = 0, step = null, mode = "wait";
const run = { active: false, kind: null, t0: 0, statuses: [], idx: 0, sources: [], prevC: null, lastWrong: null, wrongEvent: -1, eventAtAdvance: 0,
  evalIdx: 0, samples: [], mistakes: 0, done: 0, ok: 0, beatOffset: 0, endBeat: 0, endAt: 0, viewBeat: 0, recorder: null, ver: 0 };
let flash = null;

const prog = () => LS.get("prog:" + curId, {});
const setProg = (p) => LS.set("prog:" + curId, p);
const errLog = () => LS.get("err:" + curId, []);
const runLog = () => LS.get("runs:" + curId, []);
const curSong = () => songs.find((s) => s.id === curId) || songs[0];
const tempoOf = () => song.meta.tempo || 80;
const bpm = () => tempoOf() * Number($("#speed").value) / 100;
const playable = (n) => n && n.c != null && !n.tied;

function loadSong() {
  const s = curSong(); curId = s.id; LS.set("cur", curId);
  song = parseSong(s.text); annotate(song);
  plan = buildPlan(song);
  const p = prog(), k = plan.findIndex((st) => !p[st.key]?.done);
  stepIdx = k < 0 ? Math.max(0, plan.length - 1) : k;
  layoutCache = null;
  renderSongList(); selectStep(stepIdx); renderErrors(); showOriginal();
  if (!song.meta.tempo && S.apiKey && !s.tempoTried) { s.tempoTried = true; LS.set("songs", songs); researchTempo(true); }
}
function renderSongList() {
  const sel = $("#song"); sel.innerHTML = "";
  songs.forEach((s) => { const o = document.createElement("option"); o.value = s.id; o.textContent = parseSong(s.text).meta.title || "Adsız parça"; sel.append(o); });
  sel.value = curId;
}
function renderPlan() {
  $("#song-title").textContent = song.meta.title || "Adsız parça";
  const t = $("#tempo-tag");
  t.innerHTML = song.meta.tempo
    ? `♩ = ${song.meta.tempo}${song.meta.usul ? " · " + esc(song.meta.usul) : ""}${song.meta.tempoSource ? ` · <span title="${esc(song.meta.tempoSource)}">tempo kaynağı: ${esc(song.meta.tempoSource.slice(0, 70))}</span>` : ""}`
    : `<span class="warn">Tempo yazılmamış, 80 varsayıldı.</span> ${S.apiKey ? "Yapay zekâ araştırıyor…" : "Ayarlar'a API anahtarı girersen doğru tempo araştırılır."}`;
  const ol = $("#steps"); ol.innerHTML = "";
  const p = prog(); let lastKind = "";
  plan.forEach((st, i) => {
    if (st.kind !== lastKind) { const li = document.createElement("li"); li.className = "sep"; li.textContent = st.kind === "Küçük" ? "Küçük parçalar" : st.kind === "Büyük" ? "Büyük parçalar" : "Final"; ol.append(li); lastKind = st.kind; }
    const li = document.createElement("li"), b = document.createElement("button"), pr = p[st.key] || {};
    const unlocked = i === 0 || p[plan[i - 1].key]?.done || pr.done;
    b.className = (pr.done ? "done " : "") + (i === stepIdx ? "cur " : "") + (unlocked ? "" : "locked");
    b.textContent = (pr.done ? "✓ " : "") + (st.kind === "Küçük" ? `${i + 1}` : st.name) + (pr.best != null ? ` · %${pr.best}` : "");
    b.title = `${st.name}${pr.passes ? ` — ${pr.passes} kez geçti` : ""}`;
    b.onclick = () => { if (!run.active) selectStep(i); };
    li.append(b); ol.append(li);
  });
}
function selectStep(i) {
  stepIdx = i; step = plan[i] ? { ...plan[i] } : null;
  renderPlan();
  if (!step) { $("#step-name").textContent = "Parçada nota yok. Parçalar düğmesinden nota yaz ya da nota görseli yükle."; return; }
  $("#step-name").textContent = `${step.kind === "Tamamı" ? "" : step.kind + " parça: "}${step.name}`;
  $("#comment").hidden = !step.comment; $("#comment").textContent = step.comment ? "İcra notu: " + step.comment : "";
  resetRun(); $("#result").hidden = true;
}
function resetRun() {
  run.statuses = new Array(song.notes.length).fill(null); run.ver++;
  run.idx = nextPlayable(step ? step.start : 0);
  run.viewBeat = step ? song.notes[step.start]?.beat ?? 0 : 0;
  run.mistakes = 0; run.ok = 0; run.done = 0; run.rhythmBad = 0; run.pitchBad = 0;
}
function nextPlayable(i) { while (i < (step?.end ?? 0) && !playable(song.notes[i])) i++; return i; }
const stepTotal = () => song.notes.slice(step.start, step.end).filter(playable).length;
function setStatus(i, s) { run.statuses[i] = s; run.ver++; }

/* ======================= Dinleme (doğru icra) ======================= */
function clickUnit() { return song.usul.den === 8 ? 0.5 : 1; }
function scheduleRange({ guide = true, countIn = 0 }) {
  const spb = 60 / bpm();
  const startBeat = song.notes[step.start].beat;
  const endN = song.notes[step.end - 1];
  const endBeat = endN.beat + endN.dur;
  const t0 = ac.currentTime + 0.2 + countIn * spb;
  if ($("#metro").checked) {
    const cu = clickUnit(), bar = song.usul.bar;
    for (let b = -countIn; b < endBeat - startBeat - 1e-6; b += cu) {
      const abs = startBeat + b;
      const accent = Math.abs(((abs % bar) + bar) % bar) < 1e-6;
      run.sources.push(click(t0 + b * spb, accent));
    }
  }
  if (guide) {
    const st = strings();
    for (let i = step.start; i < step.end; i++) {
      const n = song.notes[i];
      if (!playable(n)) continue;
      const t = t0 + (n.beat - startBeat) * spb;
      const durS = n.full * spb;
      const onBar = Math.abs(((n.beat % song.usul.bar) + song.usul.bar) % song.usul.bar) < 1e-6;
      const g = n.tez === "↓" ? (onBar ? 0.95 : 0.85) : 0.68;
      // bir sonraki nota aynı telde çalınırsa bu notayı susturur; son nota tınlar
      const isLast = i === step.end - 1 || !song.notes.slice(i + 1, step.end).some(playable);
      // başka telde çalınan sonraki notalar bu teli susturmaz: tel, aynı telde sonraki notaya ya da en çok 1,2 sn tınlar
      const sIdx = n.pos ? n.pos.s : 2;
      let ring = durS;
      if (!isLast) {
        let j = i + 1; while (j < step.end && !(playable(song.notes[j]))) j++;
        const nxN = song.notes[j];
        if (nxN && nxN.pos && nxN.pos.s !== sIdx) { let k = j; while (k < step.end && !(playable(song.notes[k]) && song.notes[k].pos && song.notes[k].pos.s === sIdx)) k++; ring = Math.min(((k < step.end ? song.notes[k].beat : endBeat) - n.beat) * spb, durS + 1.2); }
      }
      run.sources.push(...pluck(n.c, t, isLast ? durS + 1.2 : ring, g, null, sIdx, n.tez));
      if (S.fill && n.full >= 1) { // uzun notayı tezene tekrarıyla doldur
        for (let b = 0.5; b < n.full - 0.01; b += 0.5) run.sources.push(...pluck(n.c, t + b * spb, Math.min(0.5, n.full - b) * spb, b % 1 ? 0.5 : 0.6, null, n.pos ? n.pos.s : 2, b % 1 ? "↑" : "↓"));
      }
      if (S.dem && n.tez === "↓" && n.pos) { // açık tel demi: melodi dışındaki teller hafifçe tınlar
        st.forEach((x, si) => { if (si !== n.pos.s) run.sources.push(...pluck(x.c, t + 0.006 * (si + 1), Math.min(durS, spb) * 0.95, si === 0 ? 0.06 : 0.08, null, si, "↓")); });
      }
    }
  }
  run.t0 = t0; run.beatOffset = startBeat; run.endBeat = endBeat;
  return { t0, dur: (endBeat - startBeat) * spb };
}

let recordW = 0;
function startListen(record = false) {
  if (!step) return;
  audio(); stopAll();
  if (record) {
    if (!window.MediaRecorder || !canvas.captureStream) { alert("Bu tarayıcı video kaydını desteklemiyor."); return; }
    const type = ["video/mp4;codecs=avc1,mp4a", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm"].find((t) => MediaRecorder.isTypeSupported(t));
    if (!type) { alert("Bu tarayıcı video kaydını desteklemiyor."); return; }
    recordW = 1280; fit();
    recDest = ac.createMediaStreamDestination(); master.connect(recDest);
    const cs = canvas.captureStream(30);
    const stream = new MediaStream([...cs.getVideoTracks(), ...recDest.stream.getAudioTracks()]);
    const chunks = [], rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 5e6 });
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(chunks, { type }));
      a.download = `${(song.meta.title || "baglama").replace(/[^\wçğıöşüÇĞİÖŞÜ -]/g, "")} - ${step.name.replace(/[^\wçğıöşüÇĞİÖŞÜ -]/g, "")}.${type.includes("mp4") ? "mp4" : "webm"}`;
      a.click();
      try { master.disconnect(recDest); } catch { }
      recordW = 0; fit();
    };
    rec.start(); run.recorder = rec;
  }
  resetRun();
  run.active = true; run.kind = "listen";
  const { dur } = scheduleRange({ guide: true, countIn: record ? song.usul.bar : 0 });
  run.endAt = run.t0 + dur + 1.0;
  setButtons();
}

/* ======================= Çalışma (mikrofon) ======================= */
async function startPractice() {
  if (!step) return;
  try { await startMic(); } catch (e) { alert("Mikrofona erişilemedi: " + e.message + "\nTarayıcı izinlerini kontrol et."); return; }
  stopAll(); resetRun();
  run.active = true; run.kind = mode;
  run.prevC = null; run.lastWrong = null; run.wrongEvent = -1; run.eventAtAdvance = det.event;
  if (mode === "tempo") {
    const { dur } = scheduleRange({ guide: false, countIn: song.usul.bar });
    run.endAt = run.t0 + dur + S.latency / 1000 + 0.3;
    run.evalIdx = step.start; run.samples = [];
  }
  setButtons();
}
function stopAll(finish = false) {
  run.sources.forEach((s) => { try { s.stop(); } catch { } });
  run.sources = [];
  if (run.recorder) { run.recorder.stop(); run.recorder = null; }
  const wasPractice = run.active && (run.kind === "wait" || run.kind === "tempo");
  run.active = false;
  if (finish && wasPractice) finishRun();
  setButtons();
}
function setButtons() {
  $("#btn-stop").disabled = !run.active;
  ["#btn-play", "#btn-listen", "#btn-video"].forEach((s) => ($(s).disabled = run.active));
}
function recordMistake(i, got, kind = "yanlış", rh = null) {
  const n = song.notes[i], e = errLog();
  e.push({ t: Date.now(), i, step: step.key, exp: nl(n), got: got == null ? null : centsLabel(got), dc: got == null ? null : Math.round(diffCents(got, n.c)), kind, mode: run.kind, ...(rh ? { rh } : {}) });
  if (e.length > 3000) e.splice(0, e.length - 3000);
  LS.set("err:" + curId, e);
  run.mistakes++;
}
function tickWait(now) {
  const i = run.idx;
  if (i >= step.end) return;
  const n = song.notes[i], st = det.stable;
  if (st == null) return;
  const newEvent = det.event !== run.eventAtAdvance;
  const sameAsPrev = run.prevC != null && Math.abs(n.c - run.prevC) < 1;
  if (matches(st, n.c) && (newEvent || !sameAsPrev)) {
    const was = run.statuses[i];
    setStatus(i, was === "bad" ? "fix" : "ok");
    if (was !== "bad") run.ok++;
    run.done++; run.prevC = n.c; run.eventAtAdvance = det.event; run.lastWrong = null;
    run.idx = nextPlayable(i + 1);
    if (run.idx >= step.end) setTimeout(() => stopAll(true), 300);
    return;
  }
  if (newEvent && run.wrongEvent !== det.event && !(run.prevC != null && matches(st, run.prevC))) {
    const h = det.hist.slice(-5);
    const sameWrong = run.lastWrong != null && Math.abs(fold(st - run.lastWrong)) < 45;
    if (h.every((v) => v != null) && Math.max(...h) - Math.min(...h) < 45 && !sameWrong) {
      run.wrongEvent = det.event; run.lastWrong = st;
      setStatus(i, "bad"); recordMistake(i, st);
      flash = { t: now, txt: `Yanlış: ${centsLabel(st)} çaldın, ${nl(n)} olacaktı` };
    }
  }
}
function tickTempo(now) {
  const spb = 60 / bpm();
  const tb = (now - run.t0 - S.latency / 1000) / spb + run.beatOffset;
  while (run.evalIdx < step.end) {
    const n = song.notes[run.evalIdx];
    if (!playable(n)) { run.evalIdx++; continue; }
    if (tb < n.beat) break;
    if (tb < n.beat + n.full) { if (tb > n.beat + Math.min(0.12, n.full * 0.2)) run.samples.push(det.stable); break; }
    const s = run.samples.filter((v) => v != null), good = s.filter((v) => matches(v, n.c)).length;
    const rh = S.rhythm ? rhythmJudge(run.evalIdx, spb) : null;
    if ((good >= 2 || (good >= 1 && run.samples.length <= 3)) && rh) {
      setStatus(run.evalIdx, "time"); run.rhythmBad++; recordMistake(run.evalIdx, null, "ritim", rh.txt);
      flash = { t: now, txt: `Ritim: ${nl(n)} ${rh.txt}` };
    } else if (good >= 2 || (good >= 1 && run.samples.length <= 3)) { setStatus(run.evalIdx, "ok"); run.ok++; }
    else if (s.length >= 2) {
      const got = s.slice().sort((a, b) => a - b)[Math.floor(s.length / 2)];
      setStatus(run.evalIdx, "bad"); recordMistake(run.evalIdx, got);
      flash = { t: now, txt: `Yanlış: ${centsLabel(got)} → ${nl(n)}` };
    } else { setStatus(run.evalIdx, "miss"); recordMistake(run.evalIdx, null, "kaçırıldı"); }
    run.done++; run.samples = []; run.evalIdx++;
  }
  run.idx = Math.min(step.end - 1, Math.max(step.start, run.evalIdx));
}
/** Tempolu modda bir notanın zamanlamasını ve süresini denetler. Sorun yoksa null, varsa {txt} döner. */
function rhythmJudge(i, spb) {
  const n = song.notes[i], lat = S.latency / 1000;
  const tOf = (beat) => run.t0 + lat + (beat - run.beatOffset) * spb;
  const tExp = tOf(n.beat), full = n.full * spb;
  // önceki çalınan notanın başlangıcı (es varsa aradaki boşluk da sayılır)
  let pb = null; for (let k = i - 1; k >= step.start; k--) { const q = song.notes[k]; if (playable(q)) { pb = q.beat; break; } }
  const gapPrev = pb == null ? 0.5 : (n.beat - pb) * spb;
  const pre = Math.min(0.5 * gapPrev, 0.25), post = Math.min(0.5 * full, 0.25);
  const tol = Math.min(S.rtol / 1000, Math.max(0.06, 0.35 * Math.min(full, gapPrev || full)));
  const on = det.onsets;
  const cand = on.filter((t) => t >= tExp - pre && t <= tExp + post);
  const extra = on.filter((t) => t > tExp + post && t < tExp + full - Math.min(0.5 * full, 0.25));
  const ms = (x) => Math.round(x * 1000);
  if (!cand.length) {
    const wide = on.filter((t) => t > tExp - 0.9 * gapPrev && t < tExp + 0.9 * full);
    if (!wide.length) return { txt: "vurulmadı (önceki nota fazla uzun tutuldu ya da vuruş duyulmadı)" };
    const w = wide.reduce((a, b) => (Math.abs(b - tExp) < Math.abs(a - tExp) ? b : a)), d = w - tExp;
    return { txt: d < 0 ? `${ms(-d)} ms erken (önceki nota kısa kaldı)` : `${ms(d)} ms geç (önceki nota uzun kaldı)` };
  }
  const t = cand.reduce((a, b) => (Math.abs(b - tExp) < Math.abs(a - tExp) ? b : a));
  const dt = t - tExp;
  if (dt < -tol) return { txt: `${ms(-dt)} ms erken (önceki nota kısa kaldı)` };
  if (dt > tol) return { txt: `${ms(dt)} ms geç` };
  if (extra.length) return { txt: `süresi bölündü: ${n.full >= 1 ? "uzun nota" : "nota"} boyunca ${extra.length} fazladan vuruş (tutman gerekiyordu)` };
  return null;
}
function finishRun() {
  const total = stepTotal(), acc = total ? Math.round(100 * run.ok / total) : 0;
  const p = prog(), pr = p[step.key] || { passes: 0 }, passed = acc >= S.passAcc;
  if (passed) pr.passes = (pr.passes || 0) + 1;
  pr.best = Math.max(pr.best ?? 0, acc);
  const wasDone = pr.done;
  if (pr.passes >= S.passCount) pr.done = true;
  if (step.key !== "drill") { p[step.key] = pr; setProg(p); }
  const rl = runLog(); rl.unshift({ t: Date.now(), step: step.name, mode: run.kind, acc, bpm: Math.round(bpm()), mistakes: run.mistakes }); LS.set("runs:" + curId, rl.slice(0, 200));
  const res = $("#result"); res.hidden = false; res.className = "result " + (passed ? "pass" : "fail");
  let html = `<b>%${acc} doğruluk</b> · ${run.mistakes} hata${run.kind === "tempo" && S.rhythm ? ` (${run.rhythmBad} ritim/süre)` : ""} · ♩=${Math.round(bpm())} · ${run.kind === "wait" ? "Bekleyen mod (yalnız perde denetlenir; süre için Tempolu modu kullan)" : "Tempolu mod"}<br>`;
  const nx = stepIdx + 1 < plan.length ? plan[stepIdx + 1] : null;
  if (pr.done && !wasDone) html += nx ? `Bu parça tamam! Sıradaki: <b>${esc(nx.name)}</b> <button class="btn primary" id="go-next">Sonraki parçaya geç</button>` : "Tebrikler, parçanın tamamını geçtin! 🎉";
  else if (passed) html += `Güzel. Tamamlanması için ${Math.max(0, S.passCount - pr.passes)} kez daha %${S.passAcc} üstü çal.`;
  else html += `Geçmek için en az %${S.passAcc} gerekli. ${run.kind === "tempo" ? "Hızı biraz düşürmeyi dene." : "Kırmızı notalara dikkat et."}`;
  if (pr.done && wasDone && nx) html += ` <button class="btn" id="go-next">Sonraki parçaya geç</button>`;
  res.innerHTML = html;
  const gn = $("#go-next"); if (gn) gn.onclick = () => selectStep(stepIdx + 1);
  renderPlan(); renderErrors();
  if ($("#loop").checked && !(pr.done && !wasDone)) setTimeout(() => { if (!run.active) startPractice(); }, 1500);
}

/* ======================= Hata defteri ======================= */
function errCounts() { const m = new Map(); errLog().forEach((x) => m.set(x.i, (m.get(x.i) || 0) + 1)); return m; }
function renderErrors() {
  const e = errLog(), by = errCounts();
  const top = [...by.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
  const box = $("#err-summary");
  if (!e.length) box.innerHTML = `<span class="hint">Henüz hata yok. Çaldıkça yanlış bastığın notalar burada toplanır.</span>`;
  else {
    const byPair = new Map();
    e.filter((x) => x.got).forEach((x) => { const k = `${x.exp} yerine ${x.got}`; byPair.set(k, (byPair.get(k) || 0) + 1); });
    const rhy = new Map(); e.filter((x) => x.kind === "ritim").forEach((x) => { const k = `${measureOf(x.i)}. ölçü`; rhy.set(k, (rhy.get(k) || 0) + 1); });
    const pairs = [...byPair.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6);
    box.innerHTML = `<span class="hint">Toplam ${e.length} hata. En çok zorlandığın yerler:</span> ` +
      top.map(([i, c]) => { const n = song.notes[i]; if (!n) return ""; return `<span class="chip">${esc(nl(n))} <small>(${measureOf(i)}. ölçü)</small> <b>${c}</b></span>`; }).join("") +
      (pairs.length ? `<br><span class="hint">Sık karıştırdıkların:</span> ` + pairs.map(([k, c]) => `<span class="chip">${esc(k)} <b>${c}</b></span>`).join("") : "") +
      (rhy.size ? `<br><span class="hint">Ritim/süre hataları (mavi):</span> ` + [...rhy.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6).map(([k, c]) => `<span class="chip" style="border-color:#2b6fd6">${esc(k)} <b>${c}</b></span>`).join("") : "");
  }
  $("#runs").innerHTML = runLog().slice(0, 25).map((r) => `<li>${new Date(r.t).toLocaleString("tr-TR")} — ${esc(r.step)} · ${r.mode === "wait" ? "bekleyen" : "tempolu"} · ♩=${r.bpm} · %${r.acc} (${r.mistakes} hata)</li>`).join("") || "<li>Henüz çalışma yok.</li>";
}
function drill() {
  const by = errCounts();
  if (!by.size) { alert("Henüz hata kaydı yok."); return; }
  const [i] = [...by.entries()].sort((a, b) => b[1] - a[1])[0];
  step = { key: "drill", kind: "Hata", name: `Hatalı yer: ${nl(song.notes[i])} (${measureOf(i)}. ölçü)`, start: Math.max(0, i - 3), end: Math.min(song.notes.length, i + 4) };
  $("#step-name").textContent = step.name + " — en çok hata yapılan notanın 3 öncesi ve 3 sonrası";
  $("#comment").hidden = true; resetRun(); $("#result").hidden = true;
}

/* ======================= Porte yerleşimi ======================= */
let layoutCache = null;
function measures() {
  const tot = song.totalBeats;
  let bs = [0, ...song.bars.filter((b) => b > 1e-6 && b < tot - 1e-6), tot];
  bs = [...new Set(bs.map((b) => +b.toFixed(4)))].sort((a, b) => a - b);
  const ms = []; let i = 0;
  for (let k = 0; k < bs.length - 1; k++) {
    const m = { b0: bs[k], b1: bs[k + 1], start: i };
    while (i < song.notes.length && song.notes[i].beat < bs[k + 1] - 1e-6) i++;
    m.end = i;
    if (m.end > m.start) { m.no = ms.length + 1; ms.push(m); }
  }
  // notada basılı ölçü numaraları (tekrarlar açıldığında 11 12 … 11 12 diye görünür)
  let last = null;
  ms.forEach((m) => { const p = song.printed?.get(+m.b0.toFixed(4)); m.pno = p != null ? p : last != null ? last + 1 : m.no; last = m.pno; });
  ms.forEach((m) => {
    let w = 26;
    for (let j = m.start; j < m.end; j++) {
      const n = song.notes[j];
      const lab = n.c == null ? 0 : nl(n).length * 7.4 + 8, ly = n.lyric ? n.lyric.length * 7 + 8 : 0;
      w += Math.max(24 + 18 * Math.sqrt(Math.min(n.dur, 4)) + (n.vfAcc ? 10 : 0), lab, ly);
    }
    m.w = w;
  });
  return ms;
}
function measureOf(i) {
  const L = layout(canvas.clientWidth || 800);
  const m = L.ms.find((m) => i >= m.start && i < m.end); return m ? m.pno : "?";
}
function layout(W) {
  if (layoutCache && layoutCache.W === W && layoutCache.song === song) return layoutCache;
  const ms = measures(), rows = [], margin = 12;
  let cur = null;
  for (const m of ms) {
    const kw = song.meta.key && song.meta.key.spec ? 10 * song.meta.key.alter.length : 0;
    const pre = (rows.length === 0 && !cur ? (song.usul.ts ? 74 : 50) : 50) + kw;
    if (!cur) cur = { ms: [], used: pre, pre };
    if (cur.ms.length && cur.used + m.w > W - 2 * margin) { rows.push(cur); cur = { ms: [], used: 50 + kw, pre: 50 + kw }; }
    cur.ms.push(m); cur.used += m.w;
  }
  if (cur && cur.ms.length) rows.push(cur);
  rows.forEach((r, ri) => {
    const sum = r.ms.reduce((a, m) => a + m.w, 0), avail = W - 2 * margin - r.pre;
    let k = avail / sum; if (ri === rows.length - 1 && rows.length > 1) k = Math.min(k, 1.5);
    let x = margin;
    r.ms.forEach((m, j) => { m.x = x; m.width = m.w * k + (j === 0 ? r.pre : 0); x += m.width; m.row = ri; });
    r.start = r.ms[0].start; r.end = r.ms.at(-1).end; r.idx = ri;
  });
  layoutCache = { W, song, ms, rows, rowCanvas: new Map() };
  return layoutCache;
}
const rowOfNote = (L, i) => { const r = L.rows.findIndex((r) => i >= r.start && i < r.end); return r < 0 ? 0 : r; };

const ROW_H = 150;
const COL = { ok: "#2f9e57", bad: "#d8402f", fix: "#e0861c", miss: "#9b8f84", time: "#2b6fd6", ink: "#1d2333", fade: "#b9b3aa" };
function vfDuration(d) {
  const trip = Math.abs(d * 3 - Math.round(d * 3)) < 0.02 && Math.abs(d * 4 - Math.round(d * 4)) > 0.02;
  const v = trip ? d * 1.5 : d;
  const T = [[4, "w", 0], [3, "h", 1], [2, "h", 0], [1.5, "q", 1], [1, "q", 0], [0.75, "8", 1], [0.5, "8", 0], [0.375, "16", 1], [0.25, "16", 0], [0.125, "32", 0]];
  let best = T[0]; for (const t of T) if (Math.abs(t[0] - v) < Math.abs(best[0] - v)) best = t;
  return { dur: best[1], dots: best[2], trip };
}
/** bir porte satırını VexFlow ile ekran dışı tuvale çizer; nota konumlarını döndürür */
function renderRow(L, ri, W, dpr) {
  const key = `${ri}|${run.ver}|${step?.key}|${step?.start}|${W}|${dpr}`;
  const cached = L.rowCanvas.get(ri);
  if (cached && cached.key === key) return cached;
  const row = L.rows[ri];
  const cv = cached?.cv || document.createElement("canvas");
  cv.width = Math.round(W * dpr); cv.height = Math.round(ROW_H * dpr);
  const c = cv.getContext("2d"); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, W, ROW_H);
  const xs = new Map();
  let staffTop = 40, staffBot = 80;
  if (!VF) { c.fillStyle = "#900"; c.font = "14px sans-serif"; c.fillText("Nota kütüphanesi yüklenemedi.", 12, 40); return { key, cv, xs, staffTop, staffBot }; }
  const vctx = new VF.CanvasContext(c);
  const ec = errCounts();
  const allNotes = [];
  row.ms.forEach((m, j) => {
    const st = new VF.Stave(m.x, 22, m.width, { space_above_staff_ln: 2, space_below_staff_ln: 3, fill_style: "#444" });
    const K = song.meta.key;
    if (j === 0) {
      st.addClef("treble", "default", "8vb");
      if (K && K.spec && K.spec !== "C") { try { st.addModifier(new VF.KeySignature(K.spec, undefined, K.alter)); } catch { } }
      if (ri === 0 && song.usul.ts) st.addTimeSignature(song.usul.ts);
      st.setMeasure(m.pno);
    }
    const accState = new Map(); // ölçü içinde değişiklik işareti bir kez yazılır
    const keyAcc = (n) => (K && K.spec ? K.map[n.li] || 0 : 0);
    if (m.no === L.ms.length) st.setEndBarType(VF.Barline.type.END);
    st.setContext(vctx).draw();
    staffTop = st.getYForLine(0); staffBot = st.getYForLine(4);
    const vnotes = [], tuplets = []; let trip = [];
    for (let i = m.start; i < m.end; i++) {
      const n = song.notes[i], d = vfDuration(n.dur);
      const rest = n.c == null;
      const sn = new VF.StaveNote({ keys: [rest ? "b/4" : n.key], duration: d.dur + (rest ? "r" : ""), clef: "treble", auto_stem: true, dots: d.dots });
      if (d.dots) VF.Dot.buildAndAttach([sn], { all: true });
      if (!rest && !n.tied && n.li != null) {
        const k = n.li + "/" + n.oct, cur = accState.has(k) ? accState.get(k) : keyAcc(n);
        if (n.accV !== cur) sn.addModifier(new VF.Accidental(n.accV === 0 ? "n" : ACC_VF[n.accV]), 0);
        accState.set(k, n.accV);
      }
      if (!rest && !n.tied) {
        const a = new VF.Annotation(nl(n)).setVerticalJustification(VF.Annotation.VerticalJustify.TOP);
        a.setFont("Arial", 11, "bold"); sn.addModifier(a, 0);
      }
      if (n.lyric) { const ly = new VF.Annotation(n.lyric).setVerticalJustification(VF.Annotation.VerticalJustify.BOTTOM); ly.setFont("Arial", 12, "normal"); sn.addModifier(ly, 0); }
      const inStep = step && i >= step.start && i < step.end;
      const stt = run.statuses[i] || (n.tied ? run.statuses[i - 1] : null);
      const col = stt ? COL[stt] : inStep ? COL.ink : COL.fade;
      sn.setStyle({ fillStyle: col, strokeStyle: col });
      vnotes.push(sn); allNotes.push([i, sn]);
      if (d.trip) { trip.push(sn); if (trip.length === 3) { tuplets.push(new VF.Tuplet(trip)); trip = []; } } else trip = [];
      if (!rest && ec.get(i)) sn._err = ec.get(i);
    }
    const voice = new VF.Voice({ num_beats: 4, beat_value: 4 }).setMode(VF.Voice.Mode.SOFT);
    voice.addTickables(vnotes);
    let beams = [];
    const explicit = song.notes.slice(m.start, m.end).some((n) => n.bOpen);
    if (explicit) { // notadaki kiriş grupları aynen
      let g = null;
      for (let i = m.start; i < m.end; i++) {
        const n = song.notes[i];
        if (n.bOpen) g = [];
        if (g && n.c != null && vfDuration(n.dur).dur.match(/^(8|16|32)$/)) g.push(vnotes[i - m.start]);
        if (n.bClose && g) { if (g.length > 1) try { beams.push(new VF.Beam(g, true)); } catch { } g = null; }
      }
    } else {
      // standart dizgi: 4/4 ve 2/4'te yarım ölçü (senkoplar görünür kalır), 3/4'te vuruş, x/8'de usul gruplaması
      const U = song.usul, grp = U.den === 8 ? [new VF.Fraction(3, 8)] : U.num % 2 === 0 ? [new VF.Fraction(2, 4)] : [new VF.Fraction(1, 4)];
      try { beams = VF.Beam.generateBeams(vnotes, { groups: grp }); } catch { }
    }
    new VF.Formatter().joinVoices([voice]).format([voice], Math.max(20, m.width - (st.getNoteStartX() - m.x) - 14));
    voice.draw(vctx, st);
    beams.forEach((b) => b.setContext(vctx).draw());
    tuplets.forEach((t) => t.setContext(vctx).draw());
  });
  // bağlar (aynı satır içinde)
  for (let k = 0; k < allNotes.length - 1; k++) {
    const [i, a] = allNotes[k], [i2, b] = allNotes[k + 1];
    if (song.notes[i].tie && song.notes[i2]?.tied) { try { new VF.StaveTie({ first_note: a, last_note: b, first_indices: [0], last_indices: [0] }).setContext(vctx).draw(); } catch { } }
  }
  allNotes.forEach(([i, sn]) => {
    const x = (sn.getNoteHeadBeginX() + sn.getNoteHeadEndX()) / 2;
    const ys = sn.getYs ? sn.getYs() : [staffTop + 20];
    xs.set(i, { x, y: ys[0] });
    if (sn._err) { c.fillStyle = COL.bad; c.font = "bold 9px Arial"; c.textAlign = "center"; c.fillText("✕" + sn._err, x, staffBot + 30); }
  });
  const out = { key, cv, xs, staffTop, staffBot };
  L.rowCanvas.set(ri, out);
  return out;
}

/* ======================= Sahne çizimi ======================= */
const canvas = $("#stage"), ctx = canvas.getContext("2d");
const PANEL_H = 276, HEAD_H = 58, FOOT_H = 96;
let stageH = 600, dprNow = 1;
function stageWidth() { return recordW || canvas.clientWidth || 800; }
function fit() {
  const W = stageWidth();
  dprNow = recordW ? 1 : Math.min(2, window.devicePixelRatio || 1);
  stageH = PANEL_H + HEAD_H + 22 + ROW_H + 24 + ROW_H + FOOT_H + 8;
  canvas.width = Math.round(W * dprNow); canvas.height = Math.round(stageH * dprNow);
  canvas.style.height = (recordW ? stageH * (canvas.clientWidth / W) : stageH) + "px";
  ctx.setTransform(dprNow, 0, 0, dprNow, 0, 0);
  layoutCache = null;
}
window.addEventListener("resize", () => { if (!recordW) fit(); });
function rr(c, x, y, w, h, r) { c.beginPath(); if (c.roundRect) c.roundRect(x, y, w, h, r); else c.rect(x, y, w, h); }
const fmtT = (s) => { s = Math.max(0, Math.round(s)); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };

function currentState() {
  const spb = 60 / bpm();
  let curBeat, curIdx = Math.min(run.idx, step.end - 1);
  if (run.active && (run.kind === "listen" || run.kind === "tempo")) {
    curBeat = run.beatOffset + (ac.currentTime - run.t0) / spb;
    curIdx = -1;
    for (let i = step.start; i < step.end; i++) { const n = song.notes[i]; if (curBeat >= n.beat - 1e-6 && curBeat < n.beat + n.dur) { curIdx = i; break; } }
    if (curIdx < 0) curIdx = curBeat < run.beatOffset ? step.start : step.end - 1;
    if (run.kind === "listen") run.idx = curIdx;
  } else curBeat = song.notes[curIdx]?.beat ?? 0;
  // bağ devamıysa baş notayı göster
  let head = curIdx; while (song.notes[head]?.tied && head > 0) head--;
  return { curBeat, curIdx, head, spb };
}

function draw(now) {
  const W = stageWidth(), H = stageH;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#f6f1e7"; ctx.fillRect(0, 0, W, H);
  if (!step || !song.notes.length) { ctx.fillStyle = "#555"; ctx.font = "16px system-ui"; ctx.fillText("Nota yok.", 20, 40); return; }
  const S0 = currentState();
  const n = song.notes[S0.head];
  let nx = null; for (let i = S0.curIdx + 1; i < step.end; i++) if (playable(song.notes[i])) { nx = song.notes[i]; break; }
  const isRest = !n || n.c == null;
  const showMic = run.active && run.kind !== "listen";

  /* --- 1) bağlama paneli --- */
  drawPanel(0, 0, W, PANEL_H, isRest ? null : n, nx, showMic, now);

  /* --- 2) başlık bandı --- */
  let y = PANEL_H;
  ctx.fillStyle = "#1d2b45"; ctx.fillRect(0, y, W, HEAD_H);
  ctx.fillStyle = "#fff"; ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
  ctx.font = `700 ${W < 500 ? 20 : 26}px system-ui, sans-serif`;
  ctx.fillText((song.meta.title || "Adsız parça").toLocaleUpperCase("tr"), 16, y + 30, W * 0.62);
  ctx.font = "13px system-ui, sans-serif"; ctx.fillStyle = "#c9d3e6";
  ctx.fillText([song.meta.artist, "Uzun sap bağlama", duzenObj().name, curAkort() ? curAkort() + " akort" : ""].filter(Boolean).join("  •  "), 16, y + 48, W * 0.62);
  ctx.textAlign = "right"; ctx.fillStyle = "#fff"; ctx.font = `700 ${W < 500 ? 15 : 18}px system-ui, sans-serif`;
  ctx.fillText(`♩ = ${Math.round(bpm())}${song.usul.ts ? "  |  " + song.usul.ts : ""}`, W - 16, y + 30);
  ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = "#c9d3e6";
  const tsrc = song.meta.tempo ? (Number($("#speed").value) !== 100 ? `asıl tempo ${song.meta.tempo} · çalışma %${$("#speed").value}` : "asıl tempo") : "tempo varsayıldı";
  ctx.fillText(tsrc, W - 16, y + 48);
  y += HEAD_H;

  /* --- 3) porte: şu anki satır + sonraki satır --- */
  const L = layout(W);
  const ri = rowOfNote(L, S0.curIdx);
  const meas = L.ms.find((m) => S0.curIdx >= m.start && S0.curIdx < m.end);
  ctx.textAlign = "left"; ctx.fillStyle = "#1d2333"; ctx.font = "700 13px system-ui, sans-serif";
  ctx.fillText(`SATIR ${ri + 1} / ${L.rows.length}   •   ÖLÇÜ ${meas ? meas.pno : "-"}${run.kind === "wait" && run.active ? "   •   BEKLEYEN MOD" : run.kind === "tempo" && run.active ? "   •   TEMPOLU MOD" : ""}`, 16, y + 16);
  y += 22;
  const r1 = renderRow(L, ri, W, dprNow);
  ctx.fillStyle = "#fff"; rr(ctx, 8, y, W - 16, ROW_H, 8); ctx.fill();
  // geçerli nota vurgusu
  const pos = r1.xs.get(S0.curIdx) || r1.xs.get(S0.head);
  if (pos) {
    ctx.fillStyle = "rgba(232,134,42,.16)"; ctx.strokeStyle = "#e8862a"; ctx.lineWidth = 2;
    rr(ctx, pos.x - 15, y + 4, 30, ROW_H - 10, 5); ctx.fill(); ctx.stroke();
    ctx.fillStyle = "#e8862a"; ctx.beginPath(); ctx.moveTo(pos.x - 8, y + 2); ctx.lineTo(pos.x + 8, y + 2); ctx.lineTo(pos.x, y + 11); ctx.fill();
  }
  ctx.drawImage(r1.cv, 0, y, W, ROW_H);
  // mikrofon: duyulan perdeyi geçerli notanın yanında göster
  if (showMic && pos && det.stable != null && n && n.c != null) {
    const d = Math.max(-400, Math.min(400, diffCents(det.stable, n.c)));
    const yy = y + pos.y - d / 100 * 5;
    ctx.fillStyle = matches(det.stable, n.c) ? COL.ok : COL.bad;
    ctx.beginPath(); ctx.moveTo(pos.x + 18, yy); ctx.lineTo(pos.x + 28, yy - 6); ctx.lineTo(pos.x + 28, yy + 6); ctx.fill();
  }
  y += ROW_H + 4;
  ctx.fillStyle = "#6b6358"; ctx.font = "700 12px system-ui, sans-serif"; ctx.fillText("SONRAKİ SATIR", 16, y + 14);
  y += 20;
  if (ri + 1 < L.rows.length) { const r2 = renderRow(L, ri + 1, W, dprNow); ctx.fillStyle = "#fff"; rr(ctx, 8, y, W - 16, ROW_H, 8); ctx.fill(); ctx.globalAlpha = 0.85; ctx.drawImage(r2.cv, 0, y, W, ROW_H); ctx.globalAlpha = 1; }
  else { ctx.fillStyle = "#9b8f84"; ctx.font = "14px system-ui"; ctx.fillText("— parçanın sonu —", 24, y + 40); }
  y += ROW_H + 8;

  /* --- 4) alt kutu: şu anki nota, süre, ilerleme --- */
  ctx.fillStyle = "#fff"; rr(ctx, 8, y, W - 16, FOOT_H - 12, 10); ctx.fill();
  ctx.strokeStyle = "#e3dccf"; ctx.lineWidth = 1; ctx.stroke();
  ctx.textAlign = "left"; ctx.fillStyle = "#6b6358"; ctx.font = "700 11px system-ui"; ctx.fillText("ŞU ANKİ NOTA", 24, y + 20);
  ctx.fillStyle = "#1d2333"; ctx.font = "800 38px system-ui"; ctx.fillText(isRest ? "Es" : nl(n), 24, y + 62);
  const t0b = song.notes[step.start].beat, endN = song.notes[step.end - 1], totB = endN.beat + endN.dur - t0b;
  const el = Math.max(0, Math.min(totB, S0.curBeat - t0b));
  const px = 150, pw = W - px - 32;
  ctx.textAlign = "right"; ctx.fillStyle = "#6b6358"; ctx.font = "13px system-ui";
  let right = `${fmtT(el * S0.spb)} / ${fmtT(totB * S0.spb)}`;
  if (showMic) right = (det.stable != null ? `Duyduğum: ${centsLabel(det.stable)} (${(d => (d > 0 ? "+" : "") + d)(Math.round(n?.c != null ? diffCents(det.stable, n.c) : 0))} sent)   ` : "Duyduğum: —   ") + right;
  ctx.fillText(right, W - 24, y + 22);
  ctx.fillStyle = "#e9e3d8"; rr(ctx, px, y + 44, pw, 10, 5); ctx.fill();
  ctx.fillStyle = "#e8862a"; rr(ctx, px, y + 44, Math.max(10, pw * (totB ? el / totB : 0)), 10, 5); ctx.fill();
  if (n && n.pos && !isRest) {
    ctx.textAlign = "left"; ctx.fillStyle = "#4a4237"; ctx.font = "13px system-ui";
    ctx.fillText(`${strings()[n.pos.s].name} tel (${strings()[n.pos.s].note}) · ${n.pos.fret ? n.pos.fret + ". perde" : "boş tel"} · parmak ${FNAME[n.pos.finger || 0]} · tezene ${n.tez}${n.lyric ? `   “${n.lyric}”` : ""}`, px, y + 74, pw);
  }
  // sayım ve uyarılar
  if (run.active && run.kind !== "wait" && S0.curBeat < run.beatOffset) {
    ctx.fillStyle = "rgba(29,43,69,.85)"; rr(ctx, W / 2 - 50, PANEL_H / 2 - 40, 100, 80, 12); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = "800 54px system-ui"; ctx.textAlign = "center";
    ctx.fillText(String(Math.ceil((run.beatOffset - S0.curBeat) / clickUnit())), W / 2, PANEL_H / 2 + 20);
  }
  if (flash && now - flash.t < 1.8) {
    ctx.globalAlpha = Math.max(0, 1 - (now - flash.t) / 1.8);
    ctx.fillStyle = COL.bad; rr(ctx, W / 2 - 190, PANEL_H - 40, 380, 32, 8); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = "700 16px system-ui"; ctx.textAlign = "center"; ctx.fillText(flash.txt, W / 2, PANEL_H - 18);
    ctx.globalAlpha = 1;
  }
  ctx.textAlign = "left";
}

/* ---------- gerçekçi bağlama çizimi (sabit kısımlar önbellekte) ---------- */
let instCache = null;
function rng(seed) { let x = seed >>> 0 || 1; return () => ((x = (x * 1664525 + 1013904223) >>> 0) / 4294967296); }
/** Bağlama geometrisi: perde konumları gerçek orantılı; tekne armut biçimli. */
function instGeom(Y, W) {
  const top = Y + 112, nh = 54;                 // sap üst kenarı ve genişliği
  const narrow = W < 760;
  const pegL = narrow ? 26 : 30, x0 = narrow ? 92 : 112;   // burgu kutusu başı, üst eşik
  const nm = neckMax();
  // dar ekranda teknenin yalnızca baş kısmı görünür (sap geniş kalsın)
  const bodyW = narrow ? Math.max(70, W * 0.2) : Math.max(170, Math.min(360, W * 0.31));
  const neckEnd = W - (narrow ? 0 : 10) - bodyW;
  const Ls = (neckEnd - 10 - x0) / (1 - Math.pow(2, -nm / 1200));
  const fx = (c) => x0 + Ls * (1 - Math.pow(2, -c / 1200));
  const cy = top + nh / 2, bodyHalf = 90;
  const bx0 = neckEnd - 4, bx1 = narrow ? bx0 + 300 : W - 10;
  const xBridge = bx0 + (bx1 - bx0) * 0.8;
  const sy = (s) => top + 13 + s * ((nh - 26) / 2);
  const tx = narrow ? bx0 + bodyW * 0.55 : bx0 + (bx1 - bx0) * 0.42;
  return { top, nh, pegL, x0, nm, bodyW, neckEnd, Ls, fx, cy, bodyHalf, bx0, bx1, xBridge, sy, tx, narrow };
}
function bodyPath(c, G) {
  const L = G.bx1 - G.bx0, N = 60, pts = [];
  for (let k = 0; k <= N; k++) {
    const t = k / N;
    const w = t < 0.58 ? G.bodyHalf * (0.3 + 0.7 * Math.pow(Math.sin((Math.PI / 2) * (t / 0.58)), 0.8)) : G.bodyHalf * Math.pow(Math.max(0, 1 - Math.pow((t - 0.58) / 0.42, 2.2)), 0.5);
    pts.push([G.bx0 + t * L, w]);
  }
  c.beginPath();
  pts.forEach(([x, w], i) => (i ? c.lineTo(x, G.cy - w) : c.moveTo(x, G.cy - w)));
  for (let i = pts.length - 1; i >= 0; i--) c.lineTo(pts[i][0], G.cy + pts[i][1]);
  c.closePath();
}
function drawInstrument(c, W, G) {
  const R = rng(7 + Math.round(W));
  const { top, nh, pegL, x0, neckEnd, fx, cy, bx0, bx1, xBridge, sy } = G;
  const nTop = (x) => top + 3 + (1 - (x - x0) / (neckEnd - x0)) * 2, nBot = (x) => top + nh - 3 - (1 - (x - x0) / (neckEnd - x0)) * 2;
  // gölge
  c.save(); c.shadowColor = "rgba(40,20,5,.38)"; c.shadowBlur = 18; c.shadowOffsetY = 8;
  c.fillStyle = "#5a3418"; bodyPath(c, G); c.fill();
  c.fillRect(x0, top + 3, neckEnd - x0 + 10, nh - 6); rr(c, pegL, top - 2, x0 - pegL + 4, nh + 4, 10); c.fill();
  c.restore();
  /* --- tekne ve göğüs (ladin) --- */
  c.save(); bodyPath(c, G); c.clip();
  let g = c.createLinearGradient(0, cy - G.bodyHalf, 0, cy + G.bodyHalf);
  g.addColorStop(0, "#c99a55"); g.addColorStop(0.18, "#e6c58a"); g.addColorStop(0.5, "#efd39c"); g.addColorStop(0.82, "#e2bd7f"); g.addColorStop(1, "#b98846");
  c.fillStyle = g; c.fillRect(bx0, cy - G.bodyHalf, bx1 - bx0, G.bodyHalf * 2);
  // damarlar: tellere paralel ince çizgiler
  for (let yy = cy - G.bodyHalf; yy < cy + G.bodyHalf; yy += 1.6 + R() * 2.4) {
    c.strokeStyle = `rgba(${120 + R() * 40 | 0},${75 + R() * 30 | 0},${30 + R() * 20 | 0},${0.06 + R() * 0.16})`; c.lineWidth = 0.5 + R() * 0.9;
    c.beginPath(); const ph = R() * 6, am = 0.3 + R() * 0.8;
    for (let x = bx0; x <= bx1; x += 8) c.lineTo(x, yy + Math.sin(x / 60 + ph) * am);
    c.stroke();
  }
  // kenarlara doğru kararma (kubbeli tekne hissi)
  g = c.createRadialGradient(bx0 + (bx1 - bx0) * 0.55, cy, G.bodyHalf * 0.4, bx0 + (bx1 - bx0) * 0.55, cy, (bx1 - bx0) * 0.62);
  g.addColorStop(0, "rgba(255,240,210,0.10)"); g.addColorStop(0.7, "rgba(90,45,12,0.05)"); g.addColorStop(1, "rgba(70,35,10,0.45)");
  c.fillStyle = g; c.fillRect(bx0, cy - G.bodyHalf, bx1 - bx0, G.bodyHalf * 2);
  // ses delikleri (göğüste küçük delik kümesi)
  const hx = G.narrow ? bx0 + 34 : bx0 + (bx1 - bx0) * 0.2, hy = cy - G.bodyHalf * (G.narrow ? 0.45 : 0.55);
  [[0, 0, 3.4], [-7, -3, 2], [7, -3, 2], [-7, 4, 2], [7, 4, 2], [0, -7, 2], [0, 8, 2]].forEach(([dx, dy, r]) => {
    c.fillStyle = "#2a160a"; c.beginPath(); c.arc(hx + dx, hy + dy, r, 0, Math.PI * 2); c.fill();
    c.strokeStyle = "rgba(255,235,200,.5)"; c.lineWidth = 0.6; c.stroke();
  });
  c.restore();
  // tekne kenarı: koyu dut çıtası + açık fileto
  c.save(); bodyPath(c, G); c.strokeStyle = "#3d200c"; c.lineWidth = 5; c.stroke();
  c.strokeStyle = "#f4e2bd"; c.lineWidth = 1; c.setLineDash([]); c.stroke(); c.restore();
  // tezenelik (koyu ceviz plaka)
  const px0 = G.narrow ? G.tx - 40 : bx0 + (bx1 - bx0) * 0.3, px1 = G.narrow ? G.tx + 60 : bx0 + (bx1 - bx0) * 0.6, ph2 = nh * 0.5;
  c.save(); c.shadowColor = "rgba(0,0,0,.3)"; c.shadowBlur = 3; c.shadowOffsetY = 1;
  g = c.createLinearGradient(0, cy - ph2, 0, cy + ph2); g.addColorStop(0, "#5b3318"); g.addColorStop(0.5, "#3f210d"); g.addColorStop(1, "#2c1607");
  c.fillStyle = g; c.beginPath();
  c.moveTo(px0, cy - ph2 * 0.55); c.quadraticCurveTo(px0 + (px1 - px0) * 0.5, cy - ph2 * 1.05, px1, cy - ph2 * 0.7);
  c.quadraticCurveTo(px1 + 14, cy, px1, cy + ph2 * 0.7); c.quadraticCurveTo(px0 + (px1 - px0) * 0.5, cy + ph2 * 1.05, px0, cy + ph2 * 0.55);
  c.quadraticCurveTo(px0 - 10, cy, px0, cy - ph2 * 0.55); c.fill(); c.restore();
  c.strokeStyle = "rgba(255,220,170,.18)"; c.lineWidth = 1; c.beginPath(); c.moveTo(px0 + 8, cy - ph2 * 0.6); c.quadraticCurveTo(px0 + (px1 - px0) * 0.5, cy - ph2 * 0.92, px1 - 6, cy - ph2 * 0.62); c.stroke();
  /* --- sap (dut) --- */
  c.save(); c.beginPath(); c.moveTo(x0, nTop(x0)); c.lineTo(neckEnd + 12, nTop(neckEnd)); c.lineTo(neckEnd + 12, nBot(neckEnd)); c.lineTo(x0, nBot(x0)); c.closePath(); c.clip();
  g = c.createLinearGradient(0, top, 0, top + nh);
  g.addColorStop(0, "#4b2a14"); g.addColorStop(0.12, "#7c4a27"); g.addColorStop(0.45, "#97603a"); g.addColorStop(0.6, "#8d5631"); g.addColorStop(0.9, "#6a3c1d"); g.addColorStop(1, "#3e2210");
  c.fillStyle = g; c.fillRect(x0, top, neckEnd - x0 + 14, nh);
  for (let yy = top; yy < top + nh; yy += 1.2 + R() * 2.2) {
    c.strokeStyle = `rgba(${40 + R() * 30 | 0},${20 + R() * 15 | 0},${8},${0.08 + R() * 0.2})`; c.lineWidth = 0.4 + R() * 1.1;
    c.beginPath(); const ph = R() * 6, am = 0.2 + R() * 0.6;
    for (let x = x0; x <= neckEnd + 14; x += 10) c.lineTo(x, yy + Math.sin(x / (40 + R() * 60) + ph) * am);
    c.stroke();
  }
  c.restore();
  // sap-gövde birleşimi (topuk)
  c.fillStyle = "#3d200c"; c.beginPath(); c.ellipse(neckEnd + 4, cy, 6, nh / 2 - 1, 0, 0, Math.PI * 2); c.fill();
  /* --- burgu kutusu ve burgular --- */
  g = c.createLinearGradient(0, top - 2, 0, top + nh + 2);
  g.addColorStop(0, "#3a1f0d"); g.addColorStop(0.5, "#7a4824"); g.addColorStop(1, "#33190a");
  c.fillStyle = g; rr(c, pegL, top - 1, x0 - pegL + 4, nh + 2, 10); c.fill();
  c.fillStyle = "rgba(0,0,0,.45)"; rr(c, pegL + 8, top + 10, x0 - pegL - 14, nh - 20, 5); c.fill(); // tel yuvası
  const pegsTop = 4, pegsBot = 3, span = x0 - pegL - 18;
  const peg = (x, up) => {
    const y0 = up ? top - 1 : top + nh + 1, d = up ? -1 : 1;
    c.fillStyle = "#4a2810"; c.fillRect(x - 2.5, Math.min(y0, y0 + d * 9), 5, 9);      // gövde
    c.save(); c.translate(x, y0 + d * 17); c.rotate(up ? -0.18 : 0.18);
    const pg = c.createLinearGradient(-9, 0, 9, 0); pg.addColorStop(0, "#2b1507"); pg.addColorStop(0.45, "#8a5a32"); pg.addColorStop(1, "#2b1507");
    const pr = G.narrow ? 0.8 : 1; c.fillStyle = pg; c.beginPath(); c.ellipse(0, 0, 8.5 * pr, 10 * pr, 0, 0, Math.PI * 2); c.fill();
    c.fillStyle = "rgba(255,230,190,.35)"; c.beginPath(); c.ellipse(-2.5, -2, 2, 5, 0, 0, Math.PI * 2); c.fill();
    c.restore();
  };
  for (let k = 0; k < pegsTop; k++) peg(pegL + 12 + (span * k) / (pegsTop - 1), true);
  for (let k = 0; k < pegsBot; k++) peg(pegL + 18 + (span * (k + 0.5)) / pegsTop, false);
  /* --- bağlı perdeler (misina) --- */
  const nf = neckFrets();
  for (let f = 1; f <= nf; f++) {
    const x = fx(fretCents(f)), t0 = nTop(x) - 1.5, b0 = nBot(x) + 1.5;
    c.strokeStyle = "rgba(0,0,0,.35)"; c.lineWidth = 1.2; c.beginPath(); c.moveTo(x + 2.4, t0 + 1); c.lineTo(x + 2.4, b0 - 1); c.stroke();
    for (const dx of [-1.1, 0, 1.1]) {
      c.strokeStyle = dx ? "rgba(225,212,182,.85)" : "rgba(250,244,228,.95)"; c.lineWidth = 0.9;
      c.beginPath(); c.moveTo(x + dx, t0); c.lineTo(x + dx, b0); c.stroke();
    }
    c.fillStyle = "rgba(230,218,190,.9)"; c.beginPath(); c.arc(x + 1.5, t0 - 0.5, 1.6, 0, Math.PI * 2); c.fill(); // düğüm
  }
  // üst eşik (kemik)
  g = c.createLinearGradient(x0 - 4, 0, x0 + 3, 0); g.addColorStop(0, "#d9cfb8"); g.addColorStop(0.5, "#fbf6ea"); g.addColorStop(1, "#cfc4ab");
  c.fillStyle = g; c.fillRect(x0 - 4, top + 1, 7, nh - 2);
  // köprü (eşik) ve kuyruk
  c.save(); c.shadowColor = "rgba(0,0,0,.45)"; c.shadowBlur = 4; c.shadowOffsetX = 2;
  c.fillStyle = "#4e2c12"; rr(c, xBridge - 4, sy(0) - 12, 9, sy(2) - sy(0) + 24, 3); c.fill(); c.restore();
  c.fillStyle = "#f3ecdc"; c.fillRect(xBridge - 1, sy(0) - 10, 2.5, sy(2) - sy(0) + 20);
  const tailX = bx1 - 10;
  c.fillStyle = "#3a1e0b"; rr(c, tailX - 5, sy(0) - 10, 12, sy(2) - sy(0) + 20, 4); c.fill();
  /* --- teller --- */
  const st = strings();
  st.forEach((_, i) => {
    const course = i === 2 ? [-3.2, 0, 3.2] : [-1.9, 1.9];
    course.forEach((dy, k) => {
      const y = sy(i) + dy, bam = i === 2 && k === 2;
      // tel gölgesi
      c.strokeStyle = "rgba(0,0,0,.28)"; c.lineWidth = bam ? 1.8 : 1.1; c.beginPath(); c.moveTo(x0, y + 1.6); c.lineTo(tailX, y + 1.6); c.stroke();
      c.strokeStyle = bam ? "#a88449" : "#b9bec6"; c.lineWidth = bam ? 1.7 : 1;
      c.beginPath(); c.moveTo(pegL + 16 + k * 6 + i * 14, top + nh / 2 + (y - (top + nh / 2)) * 0.5); c.lineTo(x0, y); c.lineTo(tailX, y); c.stroke();
      c.strokeStyle = bam ? "rgba(255,230,170,.55)" : "rgba(255,255,255,.75)"; c.lineWidth = 0.45;
      c.beginPath(); c.moveTo(x0, y - 0.4); c.lineTo(tailX, y - 0.4); c.stroke();
      if (bam) { c.strokeStyle = "rgba(80,55,20,.5)"; c.lineWidth = 1.7; c.setLineDash([0.6, 1.4]); c.beginPath(); c.moveTo(x0, y); c.lineTo(tailX, y); c.stroke(); c.setLineDash([]); }
    });
  });
  // perde numaraları ve tel adları
  let lastLbl = -99; c.textAlign = "center"; c.fillStyle = "#8f7d66"; c.font = "10px system-ui";
  for (let f = 1; f <= nf; f++) {
    const x = fx(fretCents(f)), mid = (x + fx(fretCents(f - 1))) / 2;
    if (mid - lastLbl >= 14 && mid < neckEnd - 6) { c.fillText(String(f), mid, top + nh + 15); lastLbl = mid; }
  }
  c.textAlign = "right"; c.font = "700 11px system-ui";
  st.forEach((s2, i) => { c.fillStyle = "rgba(0,0,0,.6)"; c.fillText(s2.note, pegL - 1, sy(i) + 5); c.fillStyle = "#fff"; c.fillText(s2.note, pegL - 2, sy(i) + 4); });
}
function drawPanel(X, Y, W, H, n, nx, showMic, now) {
  let g0 = ctx.createLinearGradient(0, Y, 0, Y + H); g0.addColorStop(0, "#fbf7ef"); g0.addColorStop(1, "#efe6d6");
  ctx.fillStyle = g0; ctx.fillRect(X, Y, W, H);
  // başlık şeridi
  ctx.fillStyle = "#1d2b45"; rr(ctx, 8, Y + 6, W - 16, 40, 8); ctx.fill();
  ctx.fillStyle = "#fff"; ctx.font = "700 19px system-ui"; ctx.textAlign = "left";
  if (W >= 620) ctx.fillText("Bağlama üzerinde basış ve tezene", 20, Y + 32);
  // bilgi kutusu
  const bw = W >= 620 ? Math.min(300, W * 0.42) : W - 32, bx = W - bw - 14;
  ctx.fillStyle = "#fff"; rr(ctx, bx, Y + 10, bw, 32, 6); ctx.fill();
  ctx.fillStyle = "#1d2333"; ctx.font = "700 16px system-ui";
  ctx.fillText(n ? `Nota: ${nl(n)}` : "Es / bekle", bx + 10, Y + 26);
  if (n && n.pos) { ctx.font = "11px system-ui"; ctx.fillStyle = "#4a4237"; ctx.fillText(`Parmak ${n.pos.finger || "0"} • ${strings()[n.pos.s].name} tel • ${n.pos.fret ? n.pos.fret + ". perde" : "boş"} • Tezene ${n.tez}`, bx + 10, Y + 38, bw - 16); }

  const G = instGeom(Y, W);
  const { top, nh, x0, nm, neckEnd, fx, xBridge, sy } = G;
  const key = [W, dprNow, S.neck, duzenKey(), Y].join("|");
  if (!instCache || instCache.key !== key) {
    const oc = document.createElement("canvas"); oc.width = Math.round(W * dprNow); oc.height = Math.round(H * dprNow);
    const c2 = oc.getContext("2d"); c2.setTransform(dprNow, 0, 0, dprNow, 0, -Y * dprNow);
    drawInstrument(c2, W, G);
    instCache = { key, oc };
  }
  ctx.drawImage(instCache.oc, X, Y, W, H);
  const bodyW = G.bodyW;
  ctx.textAlign = "center";
  const dotX = (p) => (p.fret === 0 ? x0 - 10 : (fx(fretCents(p.fret)) + fx(fretCents(p.fret - 1))) / 2 + (fx(fretCents(p.fret)) - fx(fretCents(p.fret - 1))) * 0.18);
  // sıradaki nota (soluk)
  if (nx && nx.pos && (!n || nx.c !== n.c)) {
    const x = dotX(nx.pos); ctx.globalAlpha = 0.45; ctx.fillStyle = "#4f86c6"; ctx.beginPath(); ctx.arc(x, sy(nx.pos.s), 10, 0, Math.PI * 2); ctx.fill(); ctx.globalAlpha = 1;
  }
  if (n && n.pos) {
    const p = n.pos, x = dotX(p), yy = sy(p.s);
    // çalınan teli vurgula, tezene noktası
    ctx.strokeStyle = "#e8862a"; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(x, yy); ctx.lineTo(xBridge, yy); ctx.stroke();
    const tx = G.tx;
    ctx.fillStyle = "#f2a23a"; ctx.beginPath(); ctx.arc(tx, yy, 6, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#e8862a"; ctx.lineWidth = 3; ctx.beginPath();
    const up = n.tez === "↑", ay0 = yy + (up ? 14 : -14), ay1 = yy + (up ? -14 : 14);
    ctx.moveTo(tx + 16, ay0); ctx.lineTo(tx + 16, ay1); ctx.stroke();
    ctx.fillStyle = "#e8862a"; ctx.beginPath(); ctx.moveTo(tx + 10, ay1 + (up ? 6 : -6)); ctx.lineTo(tx + 22, ay1 + (up ? 6 : -6)); ctx.lineTo(tx + 16, ay1 + (up ? -2 : 2)); ctx.fill();
    ctx.fillStyle = "#5a3a1e"; ctx.font = "700 11px system-ui"; ctx.fillText("Tezene", Math.min(tx + 16, W - 30), sy(2) + 40);
    // parmak
    const pulse = 1 + 0.08 * Math.sin(now * 8);
    ctx.fillStyle = "#2f6db5"; ctx.beginPath(); ctx.arc(x, yy, 12 * pulse, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = "800 13px system-ui"; ctx.fillText(String(p.finger || 0), x, yy + 5);
    if (p.fret) { ctx.fillStyle = "#2f6db5"; ctx.font = "700 11px system-ui"; ctx.fillText(`${p.fret}. perde`, x, top - 4); }
    // mikrofon: duyulan perde (halka)
    if (showMic && det.stable != null) {
      const relc = p.cents + diffCents(det.stable, n.c);
      const mx = relc <= 0 ? x0 - 10 : fx(Math.min(nm, relc));
      ctx.strokeStyle = matches(det.stable, n.c) ? COL.ok : COL.bad; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(mx, yy, 17, 0, Math.PI * 2); ctx.stroke();
    }
  }
  // lejant
  ctx.textAlign = "left"; ctx.fillStyle = "#6b6358"; ctx.font = "11px system-ui";
  ctx.fillText(W >= 620 ? "Parmak: 0 boş tel • 1 işaret • 2 orta • 3 yüzük • 4 serçe • 5 başparmak (üst tel)   ·   Soluk mavi daire: sıradaki nota" : "0 boş • 1 işaret • 2 orta • 3 yüzük • 4 serçe • 5 başparmak", 14, Y + H - 8, W - 28);
}

function updateReadout() {
  if (!step || !song.notes.length) return;
  const n = song.notes[Math.min(run.idx, step.end - 1)];
  if (det.stable != null && run.active && run.kind !== "listen") {
    $("#r-heard").textContent = centsLabel(det.stable);
    const d = n?.c != null ? Math.round(diffCents(det.stable, n.c)) : 0;
    $("#r-dev").textContent = n?.c != null ? (Math.abs(d) <= S.tol ? "✓ " : "") + (d > 0 ? "+" : "") + d + " sent" : "";
  } else if (!run.active || run.kind === "listen") { $("#r-heard").textContent = "—"; $("#r-dev").textContent = ""; }
  $("#r-acc").textContent = run.done ? `%${Math.round(100 * run.ok / run.done)}` : "—";
  $("#r-count").textContent = `${run.done}/${stepTotal()} nota · ${run.mistakes} hata`;
}

function frame() {
  const now = ac ? ac.currentTime : performance.now() / 1000;
  if (run.active && run.kind !== "listen") {
    analyse(now);
    if (run.kind === "wait") tickWait(now); else tickTempo(now);
    if (run.kind === "tempo" && now > run.endAt) stopAll(true);
  } else if (calib) { analyse(now); calibTick(now); }
  if (run.active && run.kind === "listen" && now > run.endAt) {
    const rec = !!run.recorder; stopAll();
    if ($("#loop").checked && !rec) setTimeout(() => startListen(), 400);
  }
  try { draw(now); } catch (e) { console.error(e); }
  updateReadout();
  requestAnimationFrame(frame);
}

/* ======================= Kalibrasyon ======================= */
let calib = null;
async function startCalib() {
  try { await startMic(); } catch (e) { $("#calib-msg").textContent = "Mikrofon açılamadı: " + e.message; return; }
  calib = { t0: ac.currentTime, vals: [] };
  $("#calib-msg").textContent = "Dinliyorum… alt teli (La) boş olarak birkaç kez çal.";
}
function calibTick(now) {
  if (det.stable != null) calib.vals.push(det.stable);
  if (now - calib.t0 > 4) {
    const v = calib.vals.sort((a, b) => a - b);
    if (v.length < 8) { $("#calib-msg").textContent = "Ses yeterince net duyulmadı. Mikrofona yaklaşıp tekrar dene."; }
    else {
      const med = Math.round(v[Math.floor(v.length / 2)]);
      const hz = (440 * Math.pow(2, med / 1200)).toFixed(1), heard = centsLabel(med);
      const akn = curAkort(), ak = akn ? akortOffset(akn) : null;
      if (ak != null) { // akort biliniyor: ölçüm bu akortun gerçek yüksekliği olarak saklanır
        const d = med - ak, far = Math.abs(d - 1200 * Math.round(d / 1200)) > 60;
        if (!far) LS.set("cal:ak:" + akKey(akn), med);
        $("#calib-msg").textContent = far
          ? `Alt tel ${hz} Hz (${heard}) duyuldu. Bu parça ${akn} akort istiyor (alt tel ${centsLabel(ak)}). Sazını akort edip tekrar kalibre et.`
          : `Alt tel ${hz} Hz (${heard}) duyuldu. ${akn} akortlu tüm parçalar bu yükseklikte çalınacak.`;
      } else {
        S.offset = med; $("#s-offset").value = S.offset; saveSettings();
        $("#calib-msg").textContent = `Alt tel ${hz} Hz (${heard}) duyuldu. Akort kayması ${S.offset} sent olarak kaydedildi.`;
      }
      pluckCache.clear();
    }
    calib = null; if (!run.active) stopMic();
  }
}

/* ======================= Yapay zekâ (Claude API) ======================= */
const FORMAT_DOC = `UYGULAMANIN NOTA BİÇİMİ
- Başlık satırları (her biri ayrı satırda): "Başlık: ...", "Söz-Müzik: ..." (ya da "Sanatçı:"), "Usul: 4/4" (ölçü sayısı), "Tempo: <dörtlük nota için dakikadaki vuruş>", "TempoKaynak: <tempo nereden alındı>", "Kaynak: <kaynak kişi / derleyen / notaya alan>".
- "## Bölüm adı" büyük parçayı başlatır (ör. "## Giriş (saz)", "## 1. kıta", "## Nakarat").
- Bölüm altındaki her nota satırı ayrı çalışılacak küçük bir parçadır: 1 ya da 2 ölçü.
- Nota: Do Re Mi Fa Sol La Si + işaret + oktav + ":" + süre. Örnek: La4:1/2  Sib4:1/2  Do#5:1  Re5:2
  İşaretler: # diyez, b bemol, k koma bemol (bağlamada yarım bemol perdesi, ör. Sik4 = Si koma bemol), + koma diyez (ör. Fa+5).
  Oktav HER notada yazılır. Sol anahtarlı bağlama notasında ikinci aralıktaki nota La4'tür (alt telin boşu), birinci çizgi Mi4, beşinci çizgi Fa5, üçüncü aralık Do5.
  Süre dörtlük nota cinsindendir: dörtlük 1, sekizlik 1/2, onaltılık 1/4, noktalı dörtlük 3/2, ikilik 2, noktalı ikilik 3, birlik 4, sekizlik üçleme 1/3.
- Bağ (aynı notanın uzatılması): ilk notanın sonuna ~ konur: Re5:1~ Re5:1/2
- Es: -:1 (dörtlük es), -:1/2 (sekizlik es).
- Ölçü çizgisi: her ölçünün sonuna | konur.
- Söz: nota satırının hemen altına ">" ile başlayan satıra, satırdaki her nota için bir hece yazılır (eslere hece verilmez, bağın devamına verilmez). Hecesi olmayan nota için _ yazılır. Ör: "> Sa na bir _ gün ol sun"
- Tezeneyi uygulama kurallara göre kendisi hesaplar (vuruş başı ↓, ara zaman ↑, senkop ↓↑↑, üçlüler ↓↑↑, es sonrası ↓). Tezeneyi yalnız notada basılıysa aktar.
- Parmak (notada yazılıysa MUTLAKA aktar): sürenin ardından @ + parmak numarası (+ varsa tezene yönü). d = ↓ (üstten alta), u = ↑ (alttan üste).
  Parmak: 0 boş tel, 1 işaret, 2 orta, 3 yüzük, 4 serçe, 5 başparmak (üst teldeki nota). Ör: Fa5:1/2@4u  Sib4:1/2@5d  La4:1@0d
  Yalnız tezene yazılıysa: Re5:1@d ; bağ varsa ~ en sona: Re5:1@2d~
- Düzen ve akort notada yazılıysa başlık olarak ekle: "Düzen: Kara" (kara/bozuk düzen) ya da "Düzen: Bağlama"; "Akort: Do-Fa-Sib" (alt-orta-üst telin gerçek sesleri; yazı yine alt tel boşu = La4 olacak şekilde).
- Ritmi notada nasıl yazılmışsa öyle yaz: senkopları (es + vuruş dışı başlayan notalar, vuruşu aşan notalar, bağlar) düzeltme, sadeleştirme. Esleri atlama.
- Perdeyi portedeki nota başının yerinden oku; nota üstündeki yazılı ad ile çelişirse porteye ve parmak numarasına güven.
- Kiriş grupları: notada birbirine bağlı (kirişli) sekizlik/onaltılıkları köşeli parantezle yaz: [Fa5:1/2@4u Mi5:1/2@3d Re5:1/2@2u]. Tek başına (bayraklı) notayı paranteze alma.
- Donanım (anahtar yanındaki işaretler) varsa başlık olarak yaz: "Donanım: Sib Mib". Notaları yine gerçek perdeleriyle yaz (Sib4).
- Notada basılı ölçü numarasını satırın başına #numara olarak yaz: "#11 Re5:1 ... |".
- Tekrar işaretleri (|: :|) ve 1./2. dönüşler (volta) açılarak, çalınış sırasıyla yazılır.
- İcra notu: satırın üstüne "// ..." (hangi tel, tezene, süsleme, çarpma).
Çalgı: uzun sap bağlama (alt tel La, melodi çoğunlukla alt telde).`;

async function askClaude(system, content, { search = false, effort = "medium" } = {}) {
  if (!S.apiKey) throw new Error("Önce Ayarlar'dan Claude API anahtarını gir.");
  const messages = [{ role: "user", content }];
  const fb = /^claude-(opus-5|sonnet-5-5|fable-5)/.test(S.model);
  for (let k = 0; k < 6; k++) {
    const body = { model: S.model || DEFAULTS.model, max_tokens: 16000, system, messages, output_config: { effort } };
    if (fb) body.fallbacks = "default";
    if (search) body.tools = [{ type: "web_search_20260318", name: "web_search", max_uses: 6 }];
    const headers = { "content-type": "application/json", "x-api-key": S.apiKey, "anthropic-version": "2023-06-01", "anthropic-dangerous-direct-browser-access": "true" };
    if (fb) headers["anthropic-beta"] = "server-side-fallback-2026-07-01";
    const r = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error?.message || `API hatası (${r.status})`);
    if (j.stop_reason === "refusal") throw new Error("Model bu isteği yanıtlamadı.");
    if (j.stop_reason === "pause_turn") { messages.push({ role: "assistant", content: j.content }); continue; }
    if (j.stop_reason === "max_tokens") throw new Error("Yanıt çok uzun oldu; görseli sayfa sayfa yükle.");
    return (j.content || []).filter((b) => b.type === "text").map((b) => b.text).join("");
  }
  throw new Error("Yanıt tamamlanamadı.");
}
function extractBlock(txt, lang) {
  const m = txt.match(new RegExp("```" + lang + "\\s*\\n([\\s\\S]*?)```")) || txt.match(/```\w*\s*\n([\s\S]*?)```/);
  return m ? m[1].trim() : null;
}
const imgBlocks = (imgs) => imgs.map((d) => ({ type: "image", source: { type: "base64", media_type: "image/jpeg", data: d.split(",")[1] } }));

async function readImages(imgs, msg) {
  const sys = "Sen bağlama öğretmeni ve Türk halk müziği notası okumada uzman bir müzisyensin. Görseldeki porteyi ölçü ölçü, nota nota, eksiksiz ve görsele sadık kalarak uygulamanın biçimine yazıya geçirirsin. Asla nota uydurmazsın; okunamayan yeri // yorumu ile belirtirsin. Yanıtın Türkçe.\n\n" + FORMAT_DOC;
  const task = `Ekteki nota görselini (${imgs.length} sayfa) uygulama biçimine çevir.
ADIMLAR:
1. Başlık, söz-müzik/kaynak kişi/derleyen/notaya alan bilgilerini oku.
2. Ölçü işaretini (usul) ve donanımı (anahtar yanındaki diyez/bemol/koma işaretleri) oku. Donanımı HER notaya açıkça uygula; ölçü içi geçici işaretleri ve natürelleri de hesaba kat.
3. Tempo işaretini oku (♩=, ♪=, M.M., "Tempo", "Ağır/Orta/Yürük" vb.). ♪=N verilmişse ♩=N/2 yaz. Notada tempo YOKSA web'de ara (TRT repertuvar notası, bilinen icralar) ve doğru icra temposunu bul; TempoKaynak satırına nereden bulduğunu yaz.
4. Notaları ölçü ölçü oku: perde (çizgi/aralık konumunu dikkatle say), oktav, süre (kuyruk, çengel, nokta, üçleme), bağlar, esler.
5. Tekrar işaretlerini, 1./2. hane (volta), D.C., D.S., Fine, Coda'yı İCRA SIRASINA göre AÇ: notalar çalınacağı sırayla tekrarlarıyla birlikte yazılsın. Tekrar edilen kısma "// tekrar" notu düş.
6. Sözleri hecelere ayırıp ilgili notaların altına ">" satırıyla hizala. Tekrarda farklı söz varsa o turun sözünü kullan.
7. Parçayı bölümlere (##) ve her bölümü 1-2 ölçülük satırlara böl.
8. Her ölçünün süre toplamının usule uyduğunu kontrol et (ilk ölçü eksik/anacrusis olabilir).
Yanıtında tek bir \`\`\`baglama kod bloğu ver. Ardından en fazla 4 cümleyle emin olamadığın yerleri yaz.`;
  msg("Nota görseli okunuyor… (1-2 dakika sürebilir)");
  const txt = await askClaude(sys, [...imgBlocks(imgs), { type: "text", text: task }], { search: true, effort: "high" });
  let out = extractBlock(txt, "baglama");
  if (!out) throw new Error("Yanıtta nota bloğu yok: " + txt.slice(0, 200));
  let note = txt.replace(/```[\s\S]*?```/g, "").trim();
  if (S.verify) {
    msg("Kontrol turu: okunan nota görselle ölçü ölçü karşılaştırılıyor…");
    const p = parseSong(out);
    const issues = [];
    const tot = p.totalBeats, bs = [0, ...p.bars, tot];
    for (let k = 1; k < bs.length - 2; k++) { const len = +(bs[k + 1] - bs[k]).toFixed(3); if (Math.abs(len - p.usul.bar) > 0.01) issues.push(`${k + 1}. ölçünün süresi ${len} vuruş, usule göre ${p.usul.bar} olmalı`); }
    if (p.errors.length) issues.push(...p.errors);
    const check = await askClaude(sys,
      [...imgBlocks(imgs), { type: "text", text: `Aşağıda bu görselden çıkarılmış nota metni var. Görselle ÖLÇÜ ÖLÇÜ karşılaştır: perdeler, oktavlar, işaretler (donanım dahil), süreler, bağlar, esler, tekrarların açılışı ve söz hizası. Hataları düzelt.${issues.length ? "\nOtomatik denetimin bulduğu sorunlar:\n- " + issues.slice(0, 20).join("\n- ") : ""}\nDüzeltilmiş TAM metni tek bir \`\`\`baglama bloğunda ver, ardından neyi düzelttiğini kısaca maddele (yoksa "Değişiklik yok" yaz).\n\n\`\`\`baglama\n${out}\n\`\`\`` }],
      { effort: "high" });
    const fixed = extractBlock(check, "baglama");
    if (fixed && parseSong(fixed).notes.length >= p.notes.length * 0.6) { out = fixed; note += "\nKontrol turu: " + check.replace(/```[\s\S]*?```/g, "").trim(); }
  }
  return { text: out, note };
}

/* ======================= Ücretsiz nota okuma (Audiveris, GitHub Actions) ======================= */
const OMR_REPO = "serhatarslnx/bilet-radari";
function ghCfg() {
  if (S.ghToken) return { repo: S.ghRepo || OMR_REPO, token: S.ghToken, branch: "main", from: "ayar" };
  try { const r = JSON.parse(localStorage.getItem("radar.cfg")); if (r && r.token && r.repo) return { repo: r.repo, token: r.token, branch: r.branch || "main", from: "radar" }; } catch { }
  return null;
}
function ghState() {
  const c = ghCfg();
  return !c ? "Bağlı değil: aşağıya bir GitHub anahtarı gir." : c.from === "radar" ? `Bilet Radarı'nın bağlantısı kullanılıyor (${c.repo}).` : `Bağlı: ${c.repo}`;
}
/** Audiveris için görseli hazırlar: gri, uzun kenar ~4000 px, en çok 18 MP. PDF olduğu gibi gider. */
async function prepForOmr(file) {
  if (/pdf$/i.test(file.type) || /\.pdf$/i.test(file.name)) return file;
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error(file.name + " açılamadı")); i.src = url; });
    const w = img.naturalWidth, h = img.naturalHeight;
    const k = Math.min(2, 4000 / Math.max(w, h), Math.sqrt(18e6 / (w * h)));
    const c = document.createElement("canvas"); c.width = Math.round(w * k); c.height = Math.round(h * k);
    const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height);
    x.imageSmoothingQuality = "high"; x.drawImage(img, 0, 0, c.width, c.height);
    // renkli el yazısını (kırmızı/mavi kalem) sil, gri tona çevir
    const d = x.getImageData(0, 0, c.width, c.height), p = d.data, W = c.width, H = c.height, rowDark = new Float32Array(H);
    for (let y = 0, o = 0; y < H; y++) {
      let dark = 0;
      for (let xx = 0; xx < W; xx++, o += 4) {
        const r = p[o], g = p[o + 1], b = p[o + 2], mx = Math.max(r, g, b), mn = Math.min(r, g, b);
        let v = mx - mn > 45 ? 255 : 0.299 * r + 0.587 * g + 0.114 * b;
        p[o] = p[o + 1] = p[o + 2] = v; dark += v;
      }
      rowDark[y] = dark / W;
    }
    x.putImageData(d, 0, 0);
    // ekran görüntüsündeki koyu üst/alt çubukları kırp
    let y0 = 0, y1 = H - 1;
    while (y0 < H / 4 && rowDark[y0] < 120) y0++;
    while (y1 > H * 3 / 4 && rowDark[y1] < 120) y1--;
    let out = c;
    if (y0 > 0 || y1 < H - 1) { out = document.createElement("canvas"); out.width = W; out.height = y1 - y0 + 1; out.getContext("2d").drawImage(c, 0, y0, W, out.height, 0, 0, W, out.height); }
    const blob = await new Promise((r) => out.toBlob(r, "image/png"));
    return new File([blob], file.name.replace(/\.\w+$/, "") + ".png", { type: "image/png" });
  } finally { URL.revokeObjectURL(url); }
}
/* ---------- okuma akışı göstergesi ---------- */
const FLOW_STEPS = [
  ["prep", "Görsel hazırlanıyor", "Gri tona çevrilip okumaya uygun boyuta getiriliyor"],
  ["send", "GitHub'a gönderiliyor", "Görsel geçici bir dala yükleniyor"],
  ["queue", "Sunucu bekleniyor", "GitHub ücretsiz bir sunucu ayırıyor (genelde 10-30 sn)"],
  ["read", "Audiveris porteyi okuyor", "Notalar, süreler, kirişler, esler, tekrarlar (yaklaşık 20-60 sn)"],
  ["fetch", "Sonuç indiriliyor", "MusicXML alınıyor, geçici dal siliniyor"],
  ["convert", "Parçaya çevriliyor", "Tekrarlar açılıyor, ölçüler denetleniyor, tezene hesaplanıyor"],
];
const flow = { t0: 0, cur: null, st: {}, det: {}, url: null, timer: null, done: null, err: null, warn: [], idx: -1 };
function flowStart(steps) {
  clearInterval(flow.timer);
  Object.assign(flow, { t0: Date.now(), cur: null, st: {}, det: {}, url: null, done: null, err: null, warn: [], steps, stepT0: Date.now() });
  flow.timer = setInterval(flowRender, 1000);
  flowRender();
  document.querySelectorAll(".omr-flow").forEach((el) => el.scrollIntoView({ block: "nearest", behavior: "smooth" }));
}
function flowSet(step, detail, url) {
  const ids = flow.steps.map((x) => x[0]), k = ids.indexOf(step);
  if (k < 0) return;
  if (flow.cur !== step) { ids.slice(0, k).forEach((id) => { if (flow.st[id] !== "done") { flow.st[id] = "done"; flow.det[id + "_t"] = flow.det[id + "_t"] || ""; } }); if (flow.cur && flow.cur !== step) flow.det[flow.cur + "_t"] = `${Math.round((Date.now() - flow.stepT0) / 1000)} sn`; flow.stepT0 = Date.now(); }
  flow.cur = step; flow.st[step] = "active"; if (detail) flow.det[step] = detail; if (url) flow.url = url;
  flowRender();
}
function flowEnd(ok, info) {
  clearInterval(flow.timer);
  if (flow.cur) { flow.st[flow.cur] = ok ? "done" : "error"; flow.det[flow.cur + "_t"] = `${Math.round((Date.now() - flow.stepT0) / 1000)} sn`; }
  if (ok) { flow.steps.forEach(([id]) => { if (!flow.st[id]) flow.st[id] = "done"; }); flow.done = info; } else flow.err = info;
  flowRender();
}
function flowRender() {
  const total = Math.round((Date.now() - flow.t0) / 1000);
  const run = !flow.done && !flow.err;
  let h = `<div class="of-head"><b>${flow.err ? "⚠️ Okuma durdu" : flow.done ? "✅ Parça hazır" : "⏳ Nota okunuyor"}</b><span class="of-time">${run ? total + " sn" : "toplam " + total + " sn"}</span></div><ol class="of-steps">`;
  for (const [id, name, hint] of flow.steps) {
    const st = flow.st[id] || "wait";
    const ico = st === "done" ? "✓" : st === "active" ? '<span class="of-spin"></span>' : st === "error" ? "✕" : "○";
    const extra = st === "active" ? `${flow.det[id] || hint} · ${Math.round((Date.now() - flow.stepT0) / 1000)} sn` : st === "done" ? (flow.det[id] ? flow.det[id] + (flow.det[id + "_t"] ? " · " + flow.det[id + "_t"] : "") : flow.det[id + "_t"] || "") : st === "error" ? (flow.det[id] || "") : hint;
    h += `<li class="of-${st}"><span class="of-ico">${ico}</span><span><b>${name}</b><small>${esc(extra)}</small></span></li>`;
  }
  h += "</ol>";
  if (flow.url) h += `<p class="hint"><a href="${esc(flow.url)}" target="_blank" rel="noopener">GitHub'da sunucu işini canlı izle ↗</a></p>`;
  if (flow.err) h += `<p class="hint err">${esc(flow.err)}</p>`;
  if (flow.done) {
    h += `<p class="of-sum">${esc(flow.done)}</p>`;
    if (flow.warn.length) h += `<p class="hint"><b>Görselle karşılaştır:</b></p><ul class="of-warn">${flow.warn.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`;
    else h += `<p class="hint">Ölçü süreleri tutarlı, uyarı yok. Yine de perdeleri orijinal görselle bir kez karşılaştır.</p>`;
    h += `<div class="row wrap"><button type="button" class="btn primary of-go">Çalışmaya başla</button><span class="hint">Düzeltme gerekirse aşağıdaki metinde yapıp Kaydet'e bas.</span></div>`;
  }
  document.querySelectorAll(".omr-flow").forEach((el) => {
    el.hidden = false; el.innerHTML = h;
    const go = el.querySelector(".of-go"); if (go) go.onclick = () => { $("#dlg-edit").close(); el.hidden = true; $("#omr-bar").hidden = true; };
  });
  const bar = $("#omr-bar");
  if (bar) { bar.hidden = !($("#dlg-edit").open === false && (run || flow.done || flow.err)); const a = flow.steps.find(([id]) => flow.st[id] === "active"); bar.textContent = run ? `⏳ Nota okunuyor: ${a ? a[1] : ""} · ${total} sn (Parçalar'da ayrıntı)` : flow.done ? "✅ Okunan parça hazır, Parçalar'da kontrol et" : "⚠️ Nota okunamadı, Parçalar'da ayrıntı"; }
}
function addImportedSong(res, imgs, msg, how) {
  const id = "p" + Date.now().toString(36);
  songs.push({ id, text: res.text }); LS.set("songs", songs);
  if (imgs && imgs.length) idb.set(id, imgs).catch(() => { });
  curId = id; $("#song-text").value = res.text; showParse();
  const p = parseSong(res.text);
  flowSet("convert", `${res.measures} ölçü`);
  flow.warn = res.warnings;
  if (res.measures && res.warnings.length >= Math.max(3, res.measures * 0.25))
    flow.warn = [`⚠️ Okuma güvenilir değil (${res.warnings.length} sorunlu ölçü). Eski fotokopi, el yazısı ya da eğik fotoğraflarda Audiveris zorlanır. Notayı Parçalar'daki "Notayı yapay zekâyla hazırla" düğmesiyle hazırla ya da daha düz ve net bir tarama dene.`, ...res.warnings];
  flowEnd(true, `${how}: ${res.measures} ölçü (tekrarlarla ${res.played} ölçü çalınır), ${p.notes.length} nota, ${p.sections.length} bölüm${p.meta.tempo ? `, ♩=${p.meta.tempo}` : ". Notada tempo yok: hız sürgüsünü kullan ya da metne Tempo: satırı ekle"}.`);
  msg("");
  loadSong();
}
async function importFree(files) {
  const msgEl = $("#omr-msg");
  const msg = (t, err) => { msgEl.textContent = t; msgEl.className = "hint" + (err ? " err" : ""); };
  const cfg = ghCfg();
  if (!cfg) { msgEl.className = "hint err"; msgEl.innerHTML = 'Bu tarayıcıda GitHub bağlantısı bulunamadı. <a href="../#/settings" target="_blank">Bilet Radarı → Ayarlar</a>\'da bağlı olduğun bilgilerle bir kez "Bağlan ve kaydet"e bas; sonra buraya dönüp tekrar dene.'; return; }
  msg("");
  flowStart(FLOW_STEPS);
  try {
    flowSet("prep", `${files.length} sayfa: ${files.map((f) => f.name).join(", ")}`);
    const thumbs = [];
    for (const f of files) if (!/pdf/i.test(f.type)) thumbs.push(await fileToJpeg(f));
    showThumbs(thumbs);
    const prepped = [];
    for (const f of files) prepped.push(await prepForOmr(f));
    const { xmls } = await OMR.runOnGithub({ ...cfg, files: prepped, onStatus: (o) => flowSet(o.step, o.detail, o.url) });
    flowSet("convert");
    const res = OMR.fromMusicXml(xmls, { title: files[0].name.replace(/\.\w+$/, "") });
    addImportedSong(res, thumbs, msg, "Audiveris okudu");
  } catch (e) { if (e.url) flow.url = e.url; flowEnd(false, "Nota okunamadı: " + e.message); }
}
async function importMusicXml(files) {
  const msgEl = $("#omr-msg");
  const msg = (t, err) => { msgEl.textContent = t; msgEl.className = "hint" + (err ? " err" : ""); };
  try {
    const xmls = [];
    for (const f of files) xmls.push(await OMR.readMusicXml(await f.arrayBuffer()));
    const res = OMR.fromMusicXml(xmls, { title: files[0].name.replace(/\.\w+$/, "") });
    flowStart([["convert", "Parçaya çevriliyor", "MusicXML okunuyor"]]); flowSet("convert");
    addImportedSong(res, null, msg, "MusicXML alındı");
  } catch (e) { msg("MusicXML okunamadı: " + e.message, true); }
}

async function importFromImages(files) {
  const msgEl = $("#ai-msg");
  const msg = (t, err) => { msgEl.textContent = t; msgEl.className = "hint" + (err ? " err" : ""); };
  if (!S.apiKey) { msg("API anahtarı yok: yukarıdaki \"Notayı yapay zekâyla hazırla\" düğmesini kullan (anahtar gerekmez).", true); return; }
  try {
    msg("Görseller hazırlanıyor…");
    const imgs = [];
    for (const f of files) imgs.push(await fileToJpeg(f));
    showThumbs(imgs);
    const { text, note } = await readImages(imgs, msg);
    const id = "p" + Date.now().toString(36);
    songs.push({ id, text, tempoTried: true }); LS.set("songs", songs);
    await idb.set(id, imgs).catch(() => { });
    curId = id; $("#song-text").value = text; showParse();
    const p = parseSong(text);
    msg(`Okundu: ${p.notes.length} nota, ${p.lines.length} küçük parça${p.meta.tempo ? `, ♩=${p.meta.tempo}` : ""}. Görselle karşılaştırıp gerekirse düzelt, sonra Kaydet'e bas. ${note.slice(0, 600)}`);
    loadSong();
  } catch (e) { msg("Görsel okunamadı: " + e.message, true); }
}
function showThumbs(imgs) {
  const box = $("#thumbs"); box.innerHTML = "";
  (imgs || []).forEach((d) => { const a = document.createElement("a"); a.href = d; a.target = "_blank"; const i = new Image(); i.src = d; a.append(i); box.append(a); });
}
async function showOriginal() {
  const imgs = await idb.get(curId);
  $("#orig").hidden = !(imgs && imgs.length);
  $("#orig-imgs").innerHTML = "";
  (imgs || []).forEach((d) => { const i = new Image(); i.src = d; i.alt = "Orijinal nota"; $("#orig-imgs").append(i); });
}

async function researchTempo(auto = false) {
  const s = curSong(), sg = parseSong(s.text), title = sg.meta.title;
  const msg = (t, err) => { const el = $("#ai-msg"); el.textContent = t; el.className = "hint" + (err ? " err" : ""); if (auto) $("#tempo-tag").textContent = t; };
  if (!title) { msg("Tempo araştırmak için parçaya 'Başlık:' satırı ekle.", true); return; }
  msg("Tempo araştırılıyor… (web araması, 30-60 sn)");
  try {
    const first = sg.notes.slice(0, 24).map((n) => (n.c == null ? "-" : centsLabel(n.c, true)) + ":" + +n.dur.toFixed(3)).join(" ");
    const txt = await askClaude(
      "Sen Türk halk müziği ve uzun sap bağlama icrası konusunda uzman bir müzisyensin. Türkülerin usulünü ve icra temposunu güvenilir kaynaklardan (TRT repertuvar notaları, kaynak kişi kayıtları, bilinen icralar) araştırırsın. Yanıtın Türkçe.",
      `"${title}"${sg.meta.artist ? " (" + sg.meta.artist + ")" : ""} adlı parçanın doğru icra temposunu ve usulünü bul.${sg.meta.usul ? ` Notada usul "${sg.meta.usul}".` : ""}\nUygulamada süreler dörtlük nota cinsinden; ilk notalar: ${first}\nDörtlük nota için dakikadaki vuruşu ver. Web'de ara; TRT notası ya da bilinen kayıtlarla karşılaştır.\nEn sonda yalnızca şu JSON bloğunu yaz:\n\`\`\`json\n{"bpm": 0, "usul": "", "guven": "yüksek|orta|düşük", "kaynak": "kısa kaynak açıklaması"}\n\`\`\``,
      { search: true });
    const j = JSON.parse(extractBlock(txt, "json") || "{}");
    if (!(j.bpm > 0)) throw new Error("Tempo bulunamadı.");
    let text = s.text;
    const set = (key, val) => { const re = new RegExp("^" + key + "\\s*:.*$", "mi"); text = re.test(text) ? text.replace(re, `${key}: ${val}`) : `${key}: ${val}\n` + text; };
    set("TempoKaynak", `${j.kaynak || "yapay zekâ araştırması"} (güven: ${j.guven || "?"})`);
    if (j.usul && !sg.meta.usul) set("Usul", j.usul);
    set("Tempo", Math.round(j.bpm));
    const tl = text.match(/^(başlık|baslik|title)\s*:.*$/mi); if (tl) text = tl[0] + "\n" + text.replace(tl[0] + "\n", "");
    s.text = text; LS.set("songs", songs); $("#song-text").value = text;
    msg(`Tempo ♩=${Math.round(j.bpm)}${j.usul ? ", usul " + j.usul : ""} bulundu (${j.guven || "?"} güven). Kaynak: ${j.kaynak || "-"}`);
    loadSong();
  } catch (e) { msg("Tempo araştırılamadı: " + e.message, true); }
}
async function aiConvert() {
  const src = $("#song-text").value.trim(); if (!src) return;
  const el = $("#ai-msg"); el.className = "hint"; el.textContent = "Yapay zekâ notayı düzenliyor…";
  try {
    const txt = await askClaude(
      "Sen uzun sap bağlama öğretmeni ve Türk halk müziği notasyon uzmanısın. Verilen notayı (her türlü yazım) uygulamanın biçimine eksiksiz ve notalara sadık kalarak çevirirsin. Nota uydurmazsın; emin olmadığın yeri // yorumu ile belirtirsin.\n\n" + FORMAT_DOC,
      `Aşağıdaki notayı uygulama biçimine çevir. Bölümlere ve 1-2 ölçülük satırlara böl, her notaya oktav yaz, ölçü çizgilerini koy. Tempo yazılı değilse web'de araştır ve TempoKaynak yaz. Önemli yerlere kısa icra notları ekle.\nYanıtında tek bir \`\`\`baglama bloğu ver, ardından en fazla 3 cümle açıklama.\n\nNOTA:\n${src}`,
      { search: true });
    const out = extractBlock(txt, "baglama");
    if (!out) throw new Error("Yanıtta nota bloğu yok.");
    $("#song-text").value = out; showParse();
    el.textContent = "Dönüştürüldü. Kontrol edip Kaydet'e bas. " + txt.replace(/```[\s\S]*?```/g, "").trim().slice(0, 400);
  } catch (e) { el.className = "hint err"; el.textContent = "Dönüştürülemedi: " + e.message; }
}
async function coach() {
  const box = $("#coach"); box.hidden = false; box.textContent = "Koç hatalarını inceliyor…";
  try {
    const e = errLog().slice(-400);
    if (!e.length) { box.textContent = "İncelenecek hata yok. Önce biraz çal."; return; }
    const summary = e.map((x) => { const n = song.notes[x.i]; return `${measureOf(x.i)}. ölçü: beklenen ${x.exp}${n?.pos ? ` (${strings()[n.pos.s].name} tel ${n.pos.fret}. perde)` : ""}, ${x.kind === "ritim" ? "perde doğru, ritim hatalı: " + (x.rh || "") : x.got ? "çalınan " + x.got + ` (${x.dc} sent)` : "çalınmadı"}, ${x.mode === "tempo" ? "tempolu" : "bekleyen"}`; }).join("\n");
    const runs = runLog().slice(0, 20).map((r) => `${r.step}: %${r.acc}, ♩=${r.bpm}, ${r.mode}`).join("\n");
    const txt = await askClaude(
      "Sen sabırlı ve somut konuşan bir uzun sap bağlama öğretmenisin. Öğrencinin hata kayıtlarına bakıp en çok işe yarayacak 3-5 öneri verirsin: hangi perdeye dikkat etmeli, hangi parmakla basmalı, tezene, yavaş çalışma, ritim. Kısa ve maddeli yaz, Türkçe.",
      `Parça: ${song.meta.title || "?"} (♩=${song.meta.tempo || "?"}, usul ${song.meta.usul || "?"})\nNota:\n${curSong().text}\n\nSon çalışmalar:\n${runs}\n\nHata kayıtları:\n${summary}`);
    box.textContent = txt.trim();
  } catch (er) { box.textContent = "Koç yanıt veremedi: " + er.message; }
}

/* ======================= Düzenleyici & ayarlar ======================= */
function showParse() {
  const p = parseSong($("#song-text").value), pl = buildPlan(p), el = $("#parse-msg");
  el.className = "hint" + (p.errors.length ? " err" : "");
  el.textContent = `${p.notes.length} nota, ${p.lines.length} küçük parça, ${p.sections.length} bölüm, ${pl.length} adım. ` +
    (p.meta.tempo ? `Tempo ${p.meta.tempo}.` : "Tempo yok (yapay zekâ ile araştırılabilir).") + (p.errors.length ? " Hatalar: " + p.errors.slice(0, 4).join("; ") : "");
}
$("#song-text").addEventListener("input", showParse);
$("#btn-edit").onclick = async () => { $("#song-text").value = curSong().text; $("#ai-msg").textContent = ""; showParse(); showThumbs(await idb.get(curId)); $("#dlg-edit").showModal(); };
$("#btn-save").onclick = () => {
  const s = curSong(), key = (t) => parseSong(t).notes.map((n) => n.c + ":" + n.dur).join();
  const changed = key(s.text) !== key($("#song-text").value);
  s.text = $("#song-text").value; s.tempoTried = false;
  if (changed) { LS.set("prog:" + s.id, {}); LS.set("err:" + s.id, []); }
  LS.set("songs", songs); $("#dlg-edit").close(); loadSong();
};
$("#btn-new").onclick = () => {
  const id = "p" + Date.now().toString(36);
  songs.push({ id, text: "Başlık: Yeni parça\nUsul: 4/4\n## Giriş\nLa4:1 Si4:1 Do5:1 Re5:1 |\n" }); curId = id; LS.set("songs", songs);
  $("#song-text").value = curSong().text; showParse(); showThumbs([]); renderSongList();
};
$("#btn-del").onclick = () => {
  if (!confirm("Bu parça, ilerlemesi, hata defteri ve nota görseliyle birlikte silinsin mi?")) return;
  songs = songs.filter((s) => s.id !== curId);
  ["prog:", "err:", "runs:"].forEach((k) => localStorage.removeItem("bg:" + k + curId)); idb.del(curId);
  if (!songs.length) songs = [{ id: "ornek", text: SAMPLE }];
  LS.set("songs", songs); curId = songs[0].id; $("#dlg-edit").close(); loadSong();
};
$("#omr-in").onchange = (e) => { const f = [...e.target.files]; e.target.value = ""; if (f.length) importFree(f); };
$("#mxl-in").onchange = (e) => { const f = [...e.target.files]; e.target.value = ""; if (f.length) importMusicXml(f); };
$("#img-in").onchange = (e) => { const f = [...e.target.files]; e.target.value = ""; if (f.length) importFromImages(f); };
$("#btn-ai-convert").onclick = aiConvert;
$("#btn-ai-tempo").onclick = () => { const s = curSong(); s.text = $("#song-text").value; LS.set("songs", songs); researchTempo(); };
$("#song").onchange = (e) => { stopAll(); curId = e.target.value; loadSong(); };

function fillSettings() {
  $("#s-offset").value = S.offset; $("#s-octfree").checked = S.octFree; $("#s-tol").value = S.tol; $("#s-gate").value = S.gate;
  $("#s-lat").value = S.latency; $("#s-pass").value = S.passAcc; $("#s-count").value = S.passCount; $("#s-key").value = S.apiKey; $("#s-model").value = S.model;
  $("#s-neck").value = S.neck; $("#s-duzen").value = S.duzen; $("#s-dem").checked = S.dem; $("#s-fill").checked = S.fill; $("#s-verify").checked = S.verify; $("#s-akort").value = S.akort || ""; $("#s-uclu").value = S.uclu; $("#s-tzsheet").checked = S.tzSheet; $("#s-rhythm").checked = S.rhythm; $("#s-rtol").value = S.rtol;
  $("#s-ghrepo").value = S.ghRepo || ""; $("#s-ghtoken").value = S.ghToken || ""; $("#gh-state").textContent = ghState();
}
$("#btn-settings").onclick = () => { fillSettings(); $("#calib-msg").textContent = ""; $("#dlg-settings").showModal(); };
$("#btn-s-save").onclick = () => {
  S.offset = +$("#s-offset").value || 0; S.octFree = $("#s-octfree").checked; S.tol = +$("#s-tol").value || 35; S.gate = +$("#s-gate").value;
  S.latency = +$("#s-lat").value || 0; S.passAcc = +$("#s-pass").value || 90; S.passCount = +$("#s-count").value || 1;
  S.apiKey = $("#s-key").value.trim(); S.model = $("#s-model").value.trim() || DEFAULTS.model;
  S.neck = $("#s-neck").value; S.duzen = $("#s-duzen").value; S.dem = $("#s-dem").checked; S.fill = $("#s-fill").checked; S.verify = $("#s-verify").checked; S.akort = $("#s-akort").value.trim(); S.uclu = $("#s-uclu").value; S.tzSheet = $("#s-tzsheet").checked; S.rhythm = $("#s-rhythm").checked; S.rtol = +$("#s-rtol").value || DEFAULTS.rtol;
  S.ghRepo = $("#s-ghrepo").value.trim().replace(/^https:\/\/github\.com\//, "").replace(/\/$/, ""); S.ghToken = $("#s-ghtoken").value.trim();
  saveSettings(); pluckCache.clear(); $("#dlg-settings").close(); loadSong();
};
$("#btn-calib").onclick = startCalib;
$("#btn-export").onclick = () => {
  const data = {}; for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k.startsWith("bg:") && k !== "bg:settings") data[k] = localStorage.getItem(k); }
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" })); a.download = "baglama-yedek.json"; a.click();
};
$("#imp").onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  try { const data = JSON.parse(await f.text()); Object.entries(data).forEach(([k, v]) => k.startsWith("bg:") && localStorage.setItem(k, v)); songs = LS.get("songs", songs); curId = songs[0].id; loadSong(); alert("Yedek yüklendi."); }
  catch { alert("Dosya okunamadı."); }
};

/* ======================= Kontroller ======================= */
document.querySelectorAll(".seg button").forEach((b) => (b.onclick = () => {
  if (run.active) return;
  mode = b.dataset.mode;
  document.querySelectorAll(".seg button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); });
}));
const speedLbl = () => { $("#speed-v").textContent = `%${$("#speed").value} (♩=${Math.round(bpm())})`; };
$("#speed").value = LS.get("speed", 100);
$("#speed").oninput = () => { speedLbl(); LS.set("speed", $("#speed").value); };
$("#btn-listen").onclick = () => startListen(false);
$("#btn-video").onclick = () => startListen(true);
$("#btn-play").onclick = startPractice;
$("#btn-stop").onclick = () => stopAll(run.kind !== "listen" && run.done > 0);
$("#btn-full").onclick = () => { const el = $(".stage-wrap"); document.fullscreenElement ? document.exitFullscreen() : el.requestFullscreen?.(); };
$("#btn-drill").onclick = drill;
$("#btn-coach").onclick = coach;
$("#btn-clear-err").onclick = () => { if (confirm("Bu parçanın hata defteri ve çalışma geçmişi silinsin mi?")) { LS.set("err:" + curId, []); LS.set("runs:" + curId, []); run.ver++; renderErrors(); } };
document.addEventListener("keydown", (e) => {
  if (e.target.closest && e.target.closest("dialog, input, textarea, select")) return;
  if (e.code === "Space") { e.preventDefault(); run.active ? stopAll(run.kind !== "listen" && run.done > 0) : startPractice(); }
});

/* Nota hazırlayıcıdan (Claude) gelen parça: #ekle=<sıkıştırılmış metin> */
async function importFromHash() {
  const m = location.hash.match(/^#ekle=([zp])([A-Za-z0-9_-]+)$/);
  if (!m) return;
  history.replaceState(null, "", location.pathname + location.search);
  try {
    const bin = atob(m[2].replace(/-/g, "+").replace(/_/g, "/")), u = Uint8Array.from(bin, (ch) => ch.charCodeAt(0));
    const bytes = m[1] === "z" ? new Uint8Array(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer()) : u;
    const text = new TextDecoder().decode(bytes);
    const p = parseSong(text); if (!p.notes.length) throw new Error("nota yok");
    const same = songs.find((x) => parseSong(x.text).meta.title === p.meta.title && p.meta.title);
    if (same && confirm(`"${p.meta.title}" zaten var. Yeni hazırlananla değiştirilsin mi? (İptal: ayrı parça olarak eklenir)`)) {
      same.text = text; same.tempoTried = true; curId = same.id; LS.set("prog:" + curId, {}); LS.set("err:" + curId, []);
    } else { const id = "p" + Date.now().toString(36); songs.push({ id, text, tempoTried: true }); curId = id; }
    LS.set("songs", songs); loadSong();
    setTimeout(() => alert(`"${p.meta.title || "Yeni parça"}" eklendi: ${p.notes.length} nota${p.meta.tempo ? `, ♩=${p.meta.tempo}` : ""}. Doğru icrayı dinleyebilirsin.`), 300);
  } catch (e) { alert("Gelen parça okunamadı: " + e.message); }
}
fit();
loadSong();
importFromHash();
window.addEventListener("hashchange", importFromHash);
speedLbl();
requestAnimationFrame(frame);
$("#omr-bar").onclick = () => $("#btn-edit").click();
$("#dlg-edit").addEventListener("close", () => { if (flow.t0) flowRender(); });
