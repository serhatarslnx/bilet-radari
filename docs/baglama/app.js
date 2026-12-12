/* Bağlama Çalıştırıcı
 * - Notayı metinden okur, küçük parça → büyük parça → tamamı planı çıkarır
 * - Doğru icrayı sentezlenmiş bağlama sesiyle çalar (nota şeridi + sap animasyonu)
 * - Mikrofondan perde algılar (YIN), hataları kaydeder
 * - İsteğe bağlı Claude API: tempo araştırma (web araması), nota dönüştürme, koçluk
 */
"use strict";
const $ = (s) => document.querySelector(s);
const LS = {
  get(k, d) { try { const v = JSON.parse(localStorage.getItem("bg:" + k)); return v ?? d; } catch { return d; } },
  set(k, v) { localStorage.setItem("bg:" + k, JSON.stringify(v)); },
};

/* ---------------- Ayarlar ---------------- */
const DEFAULTS = { apiKey: "", model: "claude-opus-5-5", offset: -1200, tol: 35, octFree: true, gate: 0.01,
  latency: 80, passAcc: 90, passCount: 2, neck: "uzun" };
let S = { ...DEFAULTS, ...LS.get("settings", {}) };
const saveSettings = () => LS.set("settings", S);

/* ---------------- Nota yazımı ---------------- */
const BASE = { do: -9, re: -7, mi: -5, fa: -4, sol: -2, la: 0, si: 2, c: -9, d: -7, e: -5, f: -4, g: -2, a: 0, b: 2 };
const TRNAME = { "-9": "Do", "-7": "Re", "-5": "Mi", "-4": "Fa", "-2": "Sol", "0": "La", "2": "Si" };
const ACC = { "#": 100, "♯": 100, b: -100, "♭": -100, k: -50, "+": 50 };
const ACC_TXT = { 100: "♯", "-100": "♭", "-50": "½♭", 50: "½♯", 0: "" };
const TOKEN = /^(do|re|mi|fa|sol|la|si|[a-g])(#|♯|b|♭|k|\+)?(\d)?(?::(\d*\.?\d+(?:\/\d+)?))?$/i;
const REST = /^(-|sus)(?::(\d*\.?\d+(?:\/\d+)?))?$/i;

function parseDur(s) {
  if (!s) return 1;
  if (s.includes("/")) { const [a, b] = s.split("/").map(Number); return a / b; }
  return Number(s);
}
/** yazılan perde (La4 = 0 sent) → okunur ad */
function centsLabel(c, withOct = false) {
  if (c == null) return "es";
  const st = Math.round(c / 50) * 50; // en yakın çeyrek ses
  const oct = Math.floor((st + 900) / 1200) + 4; // Do4 = -900
  let rel = st - (oct - 4) * 1200; // -900..300
  // en yakın doğal sese göre ad + işaret
  let best = null;
  for (const [k, v] of Object.entries(TRNAME)) {
    const d = rel - Number(k) * 100;
    if ([0, -50, 50, -100, 100].includes(d)) {
      // Do, Fa, Sol için diyez (Fa♯), diğerleri için bemol (Si♭, Mi♭) tercih edilir
      const score = Math.abs(d) + (d > 0 ? (["Do", "Fa", "Sol"].includes(v) ? 0 : 2) : 1);
      if (!best || score < best.score) best = { name: v, d, score };
    }
  }
  if (!best) return "?";
  return best.name + ACC_TXT[best.d] + (withOct ? oct : "");
}

const nl = (n) => n.label || centsLabel(n.c);
function parseSong(text) {
  const meta = { title: "", tempo: null, usul: "", tempoSource: "" };
  const notes = [], lines = [], sections = [], bars = [], errors = [];
  let beat = 0, prev = 0, pendingComment = "";
  let sec = null;
  const ensureSec = () => { if (!sec) { sec = { name: "Bölüm 1", lines: [] }; sections.push(sec); } };
  text.split(/\r?\n/).forEach((raw, ln) => {
    const line = raw.trim();
    if (!line) return;
    if (line.startsWith("//")) { pendingComment = (pendingComment ? pendingComment + " " : "") + line.slice(2).trim(); return; }
    const h = line.match(/^#{1,3}\s*(.+)$/);
    if (h) { sec = { name: h[1].trim(), lines: [] }; sections.push(sec); return; }
    const m = line.match(/^(başlık|baslik|title|tempo|usul|ölçü|olcu|tempokaynak|kaynak)\s*:\s*(.*)$/i);
    if (m) {
      const k = m[1].toLowerCase().replace("ı", "i");
      if (k.startsWith("ba") || k === "title") meta.title = m[2];
      else if (k === "tempo") { const n = parseFloat(m[2]); if (n > 0) meta.tempo = n; }
      else if (k.startsWith("tempok") || k === "kaynak") meta.tempoSource = m[2];
      else meta.usul = m[2];
      return;
    }
    ensureSec();
    const L = { name: "", sec: sections.length - 1, start: notes.length, end: 0, comment: pendingComment, srcLine: ln + 1 };
    pendingComment = "";
    for (let tok of line.split(/[\s,]+/)) {
      if (!tok) continue;
      if (tok === "|" || /^\|+$/.test(tok)) { bars.push(beat); continue; }
      tok = tok.replace(/\|/g, "");
      let r;
      if ((r = tok.match(REST))) { const dur = parseDur(r[2]); notes.push({ c: null, dur, beat, line: lines.length }); beat += dur; continue; }
      if ((r = tok.match(TOKEN))) {
        const st = BASE[r[1].toLowerCase()] * 100 + (r[2] ? ACC[r[2]] ?? ACC[r[2].toLowerCase()] : 0);
        let c;
        if (r[3]) c = st + (Number(r[3]) - 4) * 1200;
        else { // oktav yazılmamışsa bir önceki notaya en yakın oktavı seç
          c = st; let bestD = Infinity;
          for (let o = -2; o <= 2; o++) { const cc = st + o * 1200; const d = Math.abs(cc - prev); if (d < bestD) { bestD = d; c = cc; } }
        }
        prev = c;
        const dur = parseDur(r[4]);
        if (!(dur > 0)) { errors.push(`Satır ${ln + 1}: "${tok}" süresi okunamadı`); continue; }
        const accV = r[2] ? ACC[r[2]] ?? ACC[r[2].toLowerCase()] : 0;
        const label = TRNAME[String(BASE[r[1].toLowerCase()])] + ACC_TXT[accV];
        notes.push({ c, dur, beat, line: lines.length, label });
        beat += dur;
        continue;
      }
      errors.push(`Satır ${ln + 1}: "${tok}" anlaşılamadı`);
    }
    L.end = notes.length;
    if (L.end > L.start) { sec.lines.push(lines.length); lines.push(L); }
  });
  const secs = sections.filter((s) => s.lines.length);
  secs.forEach((s, si) => s.lines.forEach((li, k) => { lines[li].name = `${s.name} · ${k + 1}. satır`; lines[li].sec = si; }));
  return { meta, notes, lines, sections: secs, bars, errors, totalBeats: beat };
}

/* Çalışma planı: küçük parçalar → büyük parçalar → tamamı */
function buildPlan(song) {
  const steps = [];
  song.lines.forEach((l, i) => steps.push({ key: "k" + i, kind: "Küçük", name: l.name, start: l.start, end: l.end, comment: l.comment }));
  let bigs = song.sections.map((s, i) => ({ name: s.name, start: song.lines[s.lines[0]].start, end: song.lines[s.lines.at(-1)].end, key: "b" + i }));
  if (bigs.length <= 1 && song.lines.length > 2) { // bölüm yoksa satırları ikişer birleştir
    bigs = [];
    for (let i = 0; i < song.lines.length; i += 2) {
      const a = song.lines[i], b = song.lines[Math.min(i + 1, song.lines.length - 1)];
      bigs.push({ name: `${i + 1}–${Math.min(i + 2, song.lines.length)}. satırlar`, start: a.start, end: b.end, key: "b" + i });
    }
  }
  if (bigs.length > 1) bigs.forEach((b) => steps.push({ ...b, kind: "Büyük" }));
  if (song.notes.length) steps.push({ key: "all", kind: "Tamamı", name: "Parçanın tamamı", start: 0, end: song.notes.length });
  return steps;
}

/* ---------------- Bağlama sapı ---------------- */
// Bir oktavdaki 17 perde (yaklaşık sent değerleri, bağlama perde düzeni)
const FRETS = [0, 90, 150, 204, 294, 350, 408, 498, 588, 650, 702, 792, 850, 906, 996, 1050, 1110];
const STRINGS = [ // bağlama düzeni (uzun sap): üst Re, orta Sol, alt La (yazılış)
  { name: "Üst (Re)", c: -700 },
  { name: "Orta (Sol)", c: -200 },
  { name: "Alt (La)", c: 0 },
];
// sapta gösterilen aralık (sent): uzun sapta alt telde yaklaşık iki oktav, kısa sapta bir buçuk oktav
let NECK_MAX = S.neck === "kisa" ? 1900 : 2400;
function fretPos(c) { // nota → {s, fret, cents}
  let s = c >= 0 ? 2 : c >= -200 ? 1 : 0;
  if (c < -700) { s = 0; }
  let rel = c - STRINGS[s].c;
  while (rel < 0) rel += 1200; // tel aralığının altındaysa oktav yukarıda göster
  while (rel > NECK_MAX) rel -= 1200;
  const oct = Math.floor(rel / 1200), w = rel - oct * 1200;
  let bi = 0, bd = Infinity;
  FRETS.forEach((f, i) => { const d = Math.abs(f - w); if (d < bd) { bd = d; bi = i; } });
  if (Math.abs(1200 - w) < bd) return { s, fret: (oct + 1) * 17, cents: (oct + 1) * 1200 };
  return { s, fret: oct * 17 + bi, cents: oct * 1200 + FRETS[bi] };
}
const fretCents = (n) => Math.floor(n / 17) * 1200 + FRETS[n % 17];

/* ---------------- Ses ---------------- */
let ac = null, master = null, recDest = null;
function audio() {
  if (!ac) {
    ac = new (window.AudioContext || window.webkitAudioContext)();
    master = ac.createGain(); master.gain.value = 0.9; master.connect(ac.destination);
  }
  if (ac.state === "suspended") ac.resume();
  return ac;
}
const pluckCache = new Map();
/** Karplus–Strong tel sesi; bağlamanın çift teli için hafif kaydırılmış ikinci tel eklenir */
function pluckBuffer(freq) {
  const sr = ac.sampleRate;
  const key = Math.round(freq * 10);
  if (pluckCache.has(key)) return pluckCache.get(key);
  const len = Math.floor(sr * 2.4);
  const buf = ac.createBuffer(1, len, sr);
  const out = buf.getChannelData(0);
  const N = Math.max(4, Math.floor(sr / freq));
  for (const [det, amp] of [[0, 0.55], [0.0035, 0.45]]) {
    const n = Math.max(4, Math.round(N * (1 - det)));
    const ring = new Float32Array(n);
    for (let i = 0; i < n; i++) ring[i] = Math.random() * 2 - 1;
    for (let i = 1; i < n; i++) ring[i] = 0.6 * ring[i] + 0.4 * ring[i - 1]; // tezene yumuşaklığı
    let idx = 0;
    const decay = 0.4985 + Math.min(0.0012, 60 / freq * 0.0006);
    for (let i = 0; i < len; i++) {
      const nx = (idx + 1) % n;
      const v = ring[idx];
      out[i] += v * amp;
      ring[idx] = decay * (v + ring[nx]);
      idx = nx;
    }
  }
  const res = { buf, rate: freq * N / sr };
  pluckCache.set(key, res);
  return res;
}
const writtenToHz = (c) => 440 * Math.pow(2, (c + S.offset) / 1200);
function playNote(c, t, dur, gain = 0.8, dest = master) {
  const f = writtenToHz(c);
  const { buf, rate } = pluckBuffer(f);
  const src = ac.createBufferSource(); src.buffer = buf; src.playbackRate.value = rate;
  const g = ac.createGain();
  g.gain.setValueAtTime(gain, t);
  g.gain.setValueAtTime(gain, t + Math.max(0.05, dur - 0.03));
  g.gain.exponentialRampToValueAtTime(0.001, t + dur + 0.25);
  src.connect(g).connect(dest);
  src.start(t); src.stop(t + dur + 0.3);
  return src;
}
function click(t, accent, dest = master) {
  const o = ac.createOscillator(), g = ac.createGain();
  o.frequency.value = accent ? 1600 : 1050;
  g.gain.setValueAtTime(accent ? 0.35 : 0.2, t);
  g.gain.exponentialRampToValueAtTime(0.001, t + 0.04);
  o.connect(g).connect(dest); o.start(t); o.stop(t + 0.05);
  return o;
}

/* ---------------- Perde algılama (YIN) ---------------- */
let mic = null, analyser = null, tbuf = null, yinBuf = null;
async function startMic() {
  audio();
  if (mic) return;
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  const src = ac.createMediaStreamSource(stream);
  analyser = ac.createAnalyser(); analyser.fftSize = 2048;
  src.connect(analyser);
  tbuf = new Float32Array(analyser.fftSize);
  yinBuf = new Float32Array(1024);
  mic = { stream, src };
}
function stopMic() {
  if (!mic) return;
  mic.stream.getTracks().forEach((t) => t.stop());
  mic.src.disconnect(); mic = null; analyser = null;
}
function yin(x, sr) {
  const W = 1024, tauMax = Math.min(1000, Math.floor(sr / 60)), tauMin = Math.floor(sr / 1400);
  const d = yinBuf; d[0] = 1;
  let run = 0;
  for (let tau = 1; tau < tauMax; tau++) {
    let s = 0;
    for (let j = 0; j < W; j++) { const df = x[j] - x[j + tau]; s += df * df; }
    run += s;
    d[tau] = run ? s * tau / run : 1;
  }
  let tau = -1;
  for (let t = tauMin; t < tauMax - 1; t++) {
    if (d[t] < 0.15) { while (t + 1 < tauMax && d[t + 1] < d[t]) t++; tau = t; break; }
  }
  if (tau < 0) return null;
  const a = d[tau - 1], b = d[tau], c = d[tau + 1];
  const shift = (a - 2 * b + c) ? (a - c) / (2 * (a - 2 * b + c)) : 0;
  return { f: sr / (tau + shift), clarity: 1 - b };
}

const det = { rms: 0, slow: 0, lastOnset: 0, hist: [], stable: null, lastStable: null, event: 0 };
function analyse(now) {
  if (!analyser) return;
  analyser.getFloatTimeDomainData(tbuf);
  let s = 0; for (let i = 0; i < tbuf.length; i++) s += tbuf[i] * tbuf[i];
  const rms = Math.sqrt(s / tbuf.length);
  det.rms = rms;
  if (rms > det.slow * 1.6 && rms > S.gate * 1.5 && now - det.lastOnset > 0.09) { det.lastOnset = now; det.event++; }
  det.slow = det.slow * 0.93 + rms * 0.07;
  let c = null;
  if (rms > S.gate) {
    const p = yin(tbuf, ac.sampleRate);
    if (p && p.clarity > 0.8) c = 1200 * Math.log2(p.f / 440) - S.offset;
  }
  det.hist.push(c); if (det.hist.length > 6) det.hist.shift();
  const last = det.hist.slice(-3);
  if (last.every((v) => v != null) && Math.max(...last) - Math.min(...last) < 40) {
    const st = last.slice().sort((a, b) => a - b)[1];
    if (det.lastStable != null && Math.abs(((st - det.lastStable) % 1200 + 1800) % 1200 - 600) > 70) { det.event++; } // oktav sıçraması sayılmaz // çekme/hammer-on yeni nota sayılır
    det.stable = st; det.lastStable = st;
  } else det.stable = null;
  if (c == null && rms < S.gate) det.lastStable = null;
}
function diffCents(got, exp) {
  let d = got - exp;
  if (S.octFree) { d = ((d % 1200) + 1800) % 1200 - 600; }
  return d;
}
const matches = (got, exp) => exp != null && got != null && Math.abs(diffCents(got, exp)) <= S.tol;

/* ---------------- Durum ---------------- */
let songs = LS.get("songs", null);
const SAMPLE = `Başlık: Alıştırma – Hüseyni dizisi
Tempo: 72
Usul: 4/4
// Alt telde. Tezene: aşağı-yukarı, düzenli.
## Çıkış
La Sik Do Re | Mi:2 Re Do
Sik Do Re Mi | La4:4
## İniş
Mi5 Fa# Sol La | Sol Fa# Mi:2
Re Do Sik La | La:4
`;
if (!songs || !songs.length) { songs = [{ id: "ornek", text: SAMPLE }]; LS.set("songs", songs); }
let curId = LS.get("cur", songs[0].id);
let song, plan, stepIdx = 0, step = null;
let mode = "wait";
const run = { active: false, kind: null, t0: 0, statuses: [], idx: 0, sources: [], prevC: null, lastEvent: 0, wrongEvent: -1,
  evalIdx: 0, samples: [], mistakes: 0, done: 0, ok: 0, loopN: 0, beatOffset: 0, endBeat: 0, viewBeat: 0, recorder: null };

const prog = () => LS.get("prog:" + curId, {});
const setProg = (p) => LS.set("prog:" + curId, p);
const errLog = () => LS.get("err:" + curId, []);
const runLog = () => LS.get("runs:" + curId, []);

function curSong() { return songs.find((s) => s.id === curId) || songs[0]; }
function bpm() { return (song.meta.tempo || 80) * Number($("#speed").value) / 100; }

function loadSong() {
  const s = curSong(); curId = s.id; LS.set("cur", curId);
  song = parseSong(s.text);
  plan = buildPlan(song);
  const p = prog();
  const k = plan.findIndex((st) => !(p[st.key]?.done));
  stepIdx = k < 0 ? Math.max(0, plan.length - 1) : k;
  renderSongList(); renderPlan(); selectStep(stepIdx); renderErrors();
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
    ? `♩ = ${song.meta.tempo}${song.meta.usul ? " · " + song.meta.usul : ""}${song.meta.tempoSource ? ` · <span title="${esc(song.meta.tempoSource)}">kaynak: ${esc(song.meta.tempoSource.slice(0, 60))}</span>` : ""}`
    : `<span class="warn">Tempo yazılmamış, 80 varsayıldı.</span> ${S.apiKey ? "Araştırılıyor…" : "Ayarlar'a API anahtarı girersen yapay zekâ doğru tempoyu araştırır."}`;
  const ol = $("#steps"); ol.innerHTML = "";
  const p = prog(); let lastKind = "";
  plan.forEach((st, i) => {
    if (st.kind !== lastKind) { const li = document.createElement("li"); li.className = "sep"; li.textContent = st.kind === "Küçük" ? "Küçük parçalar" : st.kind === "Büyük" ? "Büyük parçalar" : "Final"; ol.append(li); lastKind = st.kind; }
    const li = document.createElement("li"); const b = document.createElement("button");
    const pr = p[st.key] || {};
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
  if (!step) { $("#step-name").textContent = "Parçada nota yok. Parça ekle / düzenle ile nota yaz."; return; }
  $("#step-name").textContent = `${step.kind === "Tamamı" ? "" : step.kind + " parça: "}${step.name}`;
  const cm = step.comment || (step.kind !== "Küçük" ? "" : "");
  $("#comment").hidden = !cm; $("#comment").textContent = cm ? "İcra notu: " + cm : "";
  resetRun();
  renderPlan();
  $("#result").hidden = true;
}
function resetRun() {
  run.statuses = new Array(song.notes.length).fill(null);
  run.idx = nextPlayable(step ? step.start : 0);
  run.viewBeat = step ? song.notes[step.start]?.beat ?? 0 : 0;
  run.mistakes = 0; run.ok = 0; run.done = 0;
  updateReadout();
}
function nextPlayable(i) { while (i < (step?.end ?? 0) && song.notes[i].c == null) i++; return i; }

/* ---------------- Dinleme (doğru icra) ---------------- */
function scheduleRange(dest, { guide = true, withClicks = true, countIn = 0 }) {
  const spb = 60 / bpm();
  const n0 = song.notes[step.start];
  const startBeat = n0.beat;
  const t0 = ac.currentTime + 0.15 + countIn * spb;
  const endBeat = song.notes[step.end - 1].beat + song.notes[step.end - 1].dur;
  if (withClicks && $("#metro").checked) {
    const bpb = beatsPerBar();
    for (let b = -countIn; b < endBeat - startBeat; b++) run.sources.push(click(t0 + b * spb, ((b % bpb) + bpb) % bpb === 0, dest));
  }
  if (guide) for (let i = step.start; i < step.end; i++) {
    const n = song.notes[i]; if (n.c == null) continue;
    run.sources.push(playNote(n.c, t0 + (n.beat - startBeat) * spb, n.dur * spb, 0.8, dest));
  }
  run.t0 = t0; run.beatOffset = startBeat; run.endBeat = endBeat;
  return { t0, dur: (endBeat - startBeat) * spb };
}
function beatsPerBar() { const m = (song.meta.usul || "").match(/(\d+)\s*\/\s*(\d+)/); if (!m) return 4; const n = +m[1], d = +m[2]; return d === 8 && n > 4 ? n / 2 : n; }

function startListen(record = false) {
  if (!step) return;
  audio(); stopAll();
  let dest = master;
  if (record) {
    recDest = ac.createMediaStreamDestination();
    const mix = ac.createGain(); mix.connect(master); mix.connect(recDest); dest = mix;
    const cs = canvas.captureStream(30);
    const stream = new MediaStream([...cs.getVideoTracks(), ...recDest.stream.getAudioTracks()]);
    const type = ["video/webm;codecs=vp9,opus", "video/webm", "video/mp4"].find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
    if (!type) { alert("Bu tarayıcı video kaydını desteklemiyor."); return; }
    const chunks = []; const rec = new MediaRecorder(stream, { mimeType: type });
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(chunks, { type })); a.download = `${(song.meta.title || "baglama").replace(/[^\wçğıöşüÇĞİÖŞÜ -]/g, "")} - ${step.name}.${type.includes("mp4") ? "mp4" : "webm"}`; a.click(); };
    rec.start(); run.recorder = rec;
  }
  resetRun();
  run.active = true; run.kind = "listen";
  const { dur } = scheduleRange(dest, { guide: true, countIn: record ? 1 : 0 });
  run.endAt = run.t0 + dur + 0.6;
  setButtons();
}

/* ---------------- Çalışma (mikrofon) ---------------- */
async function startPractice() {
  if (!step) return;
  try { await startMic(); } catch (e) { alert("Mikrofona erişilemedi: " + e.message + "\nTarayıcı izinlerini kontrol et."); return; }
  stopAll(); resetRun();
  run.active = true; run.kind = mode;
  run.prevC = null; run.lastWrong = null; run.lastEvent = det.event; run.wrongEvent = -1; run.eventAtAdvance = det.event;
  if (mode === "tempo") {
    const { dur } = scheduleRange(master, { guide: false, countIn: beatsPerBar() });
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
  $("#btn-play").disabled = run.active; $("#btn-listen").disabled = run.active; $("#btn-video").disabled = run.active;
}

function recordMistake(i, got, kind = "yanlış") {
  const n = song.notes[i];
  const e = errLog();
  e.push({ t: Date.now(), i, step: step.key, exp: nl(n), got: got == null ? null : centsLabel(got), dc: got == null ? null : Math.round(diffCents(got, n.c)), kind, mode: run.kind });
  if (e.length > 3000) e.splice(0, e.length - 3000);
  LS.set("err:" + curId, e);
  run.mistakes++;
}

function tickWait(now) {
  const i = run.idx;
  if (i >= step.end) return;
  const n = song.notes[i];
  const st = det.stable;
  if (st == null) return;
  const newEvent = det.event !== run.eventAtAdvance;
  const sameAsPrev = run.prevC != null && Math.abs(n.c - run.prevC) < 1;
  if (matches(st, n.c) && (newEvent || !sameAsPrev)) {
    run.statuses[i] = run.statuses[i] === "bad" ? "fix" : "ok";
    if (run.statuses[i] === "ok") run.ok++;
    run.done++;
    run.prevC = n.c; run.eventAtAdvance = det.event; run.lastWrong = null;
    run.idx = nextPlayable(i + 1);
    if (run.idx >= step.end) setTimeout(() => stopAll(true), 250);
    return;
  }
  if (newEvent && run.wrongEvent !== det.event && !(run.prevC != null && matches(st, run.prevC)) && !matches(st, n.c)) {
    // aynı yanlış perdenin kararlı olduğundan emin ol (atak geçişlerini sayma)
    const h = det.hist.slice(-5);
    const sameWrong = run.lastWrong != null && Math.abs(((st - run.lastWrong) % 1200 + 1800) % 1200 - 600) < 45;
    if (h.every((v) => v != null) && Math.max(...h) - Math.min(...h) < 45 && !sameWrong) {
      run.wrongEvent = det.event; run.lastWrong = st;
      if (run.statuses[i] !== "bad") run.statuses[i] = "bad";
      recordMistake(i, st);
      flash = { t: now, txt: `Yanlış: ${centsLabel(st)} çaldın, ${nl(n)} olacaktı` };
    }
  }
}

function tickTempo(now) {
  const spb = 60 / bpm();
  const tb = (now - run.t0 - S.latency / 1000) / spb + run.beatOffset; // mikrofon gecikmesi düşülmüş vuruş
  // şu anki notaya örnek topla
  while (run.evalIdx < step.end) {
    const n = song.notes[run.evalIdx];
    if (tb < n.beat) break;
    if (tb < n.beat + n.dur) {
      if (n.c != null && tb > n.beat + Math.min(0.12, n.dur * 0.2)) run.samples.push(det.stable);
      break;
    }
    // nota bitti → değerlendir
    if (n.c != null) {
      const s = run.samples.filter((v) => v != null);
      const good = s.filter((v) => matches(v, n.c)).length;
      if (good >= 2 || (good >= 1 && run.samples.length <= 3)) { run.statuses[run.evalIdx] = "ok"; run.ok++; }
      else if (s.length >= 2) {
        // en sık duyulan yanlış perde
        const got = s.slice().sort((a, b) => a - b)[Math.floor(s.length / 2)];
        run.statuses[run.evalIdx] = "bad"; recordMistake(run.evalIdx, got);
        flash = { t: now, txt: `Yanlış: ${centsLabel(got)} → ${nl(n)}` };
      } else { run.statuses[run.evalIdx] = "miss"; recordMistake(run.evalIdx, null, "kaçırıldı"); }
      run.done++;
    }
    run.samples = []; run.evalIdx++;
  }
  run.idx = Math.min(step.end - 1, Math.max(step.start, run.evalIdx));
}

function finishRun() {
  const total = song.notes.slice(step.start, step.end).filter((n) => n.c != null).length;
  const acc = total ? Math.round(100 * run.ok / total) : 0;
  const p = prog(); const pr = p[step.key] || { passes: 0 };
  const passed = acc >= S.passAcc;
  if (passed) pr.passes = (pr.passes || 0) + 1;
  pr.best = Math.max(pr.best ?? 0, acc);
  const wasDone = pr.done;
  if (pr.passes >= S.passCount) pr.done = true;
  p[step.key] = pr; setProg(p);
  const rl = runLog(); rl.unshift({ t: Date.now(), step: step.name, mode: run.kind, acc, bpm: Math.round(bpm()), mistakes: run.mistakes }); LS.set("runs:" + curId, rl.slice(0, 200));
  const res = $("#result"); res.hidden = false;
  res.className = "result " + (passed ? "pass" : "fail");
  let html = `<b>%${acc} doğruluk</b> · ${run.mistakes} hata · ${Math.round(bpm())} vuruş/dk · ${run.kind === "wait" ? "Bekleyen mod" : "Tempolu mod"}<br>`;
  if (pr.done && !wasDone) {
    const nx = stepIdx + 1 < plan.length ? plan[stepIdx + 1] : null;
    html += nx ? `Bu parça tamam! Sıradaki: <b>${esc(nx.name)}</b> <button class="btn primary" id="go-next">Sonraki parçaya geç</button>` : "Tebrikler, parçanın tamamını geçtin! 🎉";
  } else if (passed) html += `Güzel. Parçanın tamamlanması için ${S.passCount - pr.passes} kez daha %${S.passAcc} üstü çal.`;
  else html += `Geçmek için en az %${S.passAcc} gerekli. ${mode === "tempo" ? "Hızı biraz düşürmeyi dene." : "Kırmızı notalara dikkat et."}`;
  if (pr.done && wasDone && stepIdx + 1 < plan.length) html += ` <button class="btn" id="go-next">Sonraki parçaya geç</button>`;
  res.innerHTML = html;
  const gn = $("#go-next"); if (gn) gn.onclick = () => selectStep(stepIdx + 1);
  renderPlan(); renderErrors();
  if ($("#loop").checked && !(pr.done && !wasDone)) setTimeout(() => { if (!run.active) startPractice(); }, 1500);
}

/* ---------------- Hata defteri ---------------- */
function renderErrors() {
  const e = errLog();
  const by = new Map();
  e.forEach((x) => { const k = x.i; by.set(k, (by.get(k) || 0) + 1); });
  const top = [...by.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
  const box = $("#err-summary");
  if (!e.length) { box.innerHTML = `<span class="hint">Henüz hata yok. Çaldıkça yanlış bastığın notalar burada toplanır.</span>`; }
  else {
    const byPair = new Map();
    e.filter((x) => x.got).forEach((x) => { const k = `${x.exp} yerine ${x.got}`; byPair.set(k, (byPair.get(k) || 0) + 1); });
    const pairs = [...byPair.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6);
    box.innerHTML = `<span class="hint">Toplam ${e.length} hata. En çok zorlandığın yerler:</span> ` +
      top.map(([i, c]) => { const n = song.notes[i]; if (!n) return ""; const l = song.lines[n.line]; return `<span class="chip">${nl(n)} <small>(${esc(l?.name || "")}, ${i - (l?.start ?? 0) + 1}. nota)</small> <b>${c}</b></span>`; }).join("") +
      (pairs.length ? `<br><span class="hint">Sık karıştırdıkların:</span> ` + pairs.map(([k, c]) => `<span class="chip">${k} <b>${c}</b></span>`).join("") : "");
  }
  $("#runs").innerHTML = runLog().slice(0, 25).map((r) => `<li>${new Date(r.t).toLocaleString("tr-TR")} — ${esc(r.step)} · ${r.mode === "wait" ? "bekleyen" : "tempolu"} · ${r.bpm} vuruş/dk · %${r.acc} (${r.mistakes} hata)</li>`).join("") || "<li>Henüz çalışma yok.</li>";
}
function errCounts() { const m = new Map(); errLog().forEach((x) => m.set(x.i, (m.get(x.i) || 0) + 1)); return m; }

function drill() {
  const by = errCounts();
  if (!by.size) { alert("Henüz hata kaydı yok."); return; }
  const [i] = [...by.entries()].sort((a, b) => b[1] - a[1])[0];
  let s = Math.max(0, i - 3), e = Math.min(song.notes.length, i + 4);
  step = { key: "drill", kind: "Hata", name: `Hatalı yer: ${nl(song.notes[i])} çevresi`, start: s, end: e };
  $("#step-name").textContent = step.name + " (en çok hata yapılan notanın 3 öncesi ve 3 sonrası)";
  $("#comment").hidden = true;
  resetRun(); $("#result").hidden = true;
}

/* ---------------- Çizim ---------------- */
const canvas = $("#stage"); const ctx = canvas.getContext("2d");
let flash = null;
function fit() {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const r = canvas.getBoundingClientRect();
  canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
window.addEventListener("resize", fit);

const COL = { ok: "#6cc788", bad: "#ef6a5a", fix: "#f0a84a", miss: "#7a6a5c", up: "#7fb2e5", now: "#ffd75e" };
function rr(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h); }

function draw(now) {
  const W = canvas.clientWidth, H = canvas.clientHeight;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#120d0a"; ctx.fillRect(0, 0, W, H);
  if (!step || !song.notes.length) return;
  const laneH = Math.round(H * 0.55);
  // ---- mevcut vuruş ----
  let curBeat;
  const spb = 60 / bpm();
  if (run.active && (run.kind === "listen" || run.kind === "tempo")) curBeat = run.beatOffset + (ac.currentTime - run.t0) / spb;
  else {
    const target = song.notes[Math.min(run.idx, step.end - 1)]?.beat ?? 0;
    run.viewBeat += (target - run.viewBeat) * 0.15; curBeat = run.viewBeat;
  }
  // çalınan nota (dinleme/tempolu modda zamana göre)
  let curIdx = Math.min(run.idx, step.end - 1);
  if (run.active && (run.kind === "listen" || run.kind === "tempo")) {
    curIdx = -1;
    for (let i = step.start; i < step.end; i++) { const n = song.notes[i]; if (curBeat >= n.beat && curBeat < n.beat + n.dur) { curIdx = i; break; } }
    if (run.kind === "listen") { if (curIdx >= 0) run.idx = curIdx; }
  }
  // ---- nota şeridi ----
  const notes = song.notes.slice(step.start, step.end).filter((n) => n.c != null);
  if (!notes.length) return;
  let lo = Math.min(...notes.map((n) => n.c)), hi = Math.max(...notes.map((n) => n.c));
  if (hi - lo < 700) { const m = (hi + lo) / 2; lo = m - 350; hi = m + 350; }
  const pad = 26, y = (c) => pad + (hi - c) / (hi - lo) * (laneH - pad * 2 - 10);
  const pxb = Math.max(46, Math.min(110, W / 9));
  const cx = W * 0.28;
  const xb = (b) => cx + (b - curBeat) * pxb;
  // ölçü çizgileri
  ctx.strokeStyle = "#3a2d24"; ctx.lineWidth = 1;
  song.bars.forEach((b) => { const x = xb(b); if (x > 0 && x < W) { ctx.beginPath(); ctx.moveTo(x, 6); ctx.lineTo(x, laneH - 6); ctx.stroke(); } });
  const ec = errCounts();
  ctx.font = "600 14px system-ui, sans-serif"; ctx.textBaseline = "middle"; ctx.textAlign = "left";
  for (let i = step.start; i < step.end; i++) {
    const n = song.notes[i]; if (n.c == null) continue;
    const x = xb(n.beat), w = Math.max(18, n.dur * pxb - 4);
    if (x + w < 0 || x > W) continue;
    const st = run.statuses[i];
    let col = st ? COL[st] : COL.up;
    if (i === curIdx && !st) col = COL.now;
    const yy = y(n.c) - 13;
    ctx.globalAlpha = st || i === curIdx ? 1 : 0.85;
    ctx.fillStyle = col; rr(x, yy, w, 26, 6); ctx.fill();
    if (i === curIdx) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke(); }
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#1b1410"; ctx.fillText(nl(n), x + 5, yy + 13, w - 6);
    const e = ec.get(i); if (e) { ctx.fillStyle = COL.bad; ctx.font = "600 11px system-ui"; ctx.fillText("✕" + e, x + 2, yy - 8); ctx.font = "600 14px system-ui, sans-serif"; }
  }
  // oynatma çizgisi
  ctx.strokeStyle = "rgba(255,215,94,.8)"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cx, 4); ctx.lineTo(cx, laneH - 4); ctx.stroke();
  // duyulan perde
  if (det.stable != null && run.active && run.kind !== "listen") {
    const n = song.notes[Math.max(0, Math.min(curIdx, step.end - 1))];
    let c = det.stable; if (S.octFree && n?.c != null) c = n.c + diffCents(c, n.c);
    const yy = Math.max(8, Math.min(laneH - 8, y(c)));
    ctx.fillStyle = matches(det.stable, n?.c) ? COL.ok : COL.bad;
    ctx.beginPath(); ctx.arc(cx, yy, 7, 0, Math.PI * 2); ctx.fill();
  }
  // sayım
  if (run.active && run.kind !== "wait" && curBeat < run.beatOffset) {
    ctx.fillStyle = "#fff"; ctx.font = "700 48px system-ui"; ctx.textAlign = "center";
    ctx.fillText(String(Math.ceil(run.beatOffset - curBeat)), W / 2, laneH / 2); ctx.textAlign = "left";
  }
  // uyarı yazısı
  if (flash && now - flash.t < 1.6) {
    ctx.globalAlpha = 1 - (now - flash.t) / 1.6; ctx.fillStyle = COL.bad; ctx.font = "700 18px system-ui"; ctx.textAlign = "center";
    ctx.fillText(flash.txt, W / 2, 16); ctx.globalAlpha = 1; ctx.textAlign = "left";
  }
  // başlık (video için)
  ctx.fillStyle = "#bfae99"; ctx.font = "13px system-ui"; ctx.textAlign = "right";
  ctx.fillText(`${song.meta.title || ""} · ${step.name} · ♩=${Math.round(bpm())}`, W - 8, laneH - 10); ctx.textAlign = "left";

  // ---- sap ----
  drawNeck(laneH + 6, H - laneH - 10, W, curIdx);
}

function drawNeck(top, h, W, curIdx) {
  const x0 = 54, x1 = W - 14;
  const Lp = (x1 - x0) / (1 - Math.pow(2, -NECK_MAX / 1200));
  const fx = (c) => x0 + Lp * (1 - Math.pow(2, -c / 1200));
  // gövde
  const g = ctx.createLinearGradient(0, top, 0, top + h);
  g.addColorStop(0, "#5a3a22"); g.addColorStop(1, "#3c2614");
  ctx.fillStyle = g; rr(x0 - 6, top + 6, x1 - x0 + 12, h - 24, 6); ctx.fill();
  ctx.fillStyle = "#e8dcc8"; ctx.fillRect(x0 - 6, top + 6, 5, h - 24); // eşik
  // perdeler
  const nFrets = [];
  for (let n = 1; fretCents(n) <= NECK_MAX; n++) nFrets.push(n);
  ctx.strokeStyle = "#c9b48f"; ctx.lineWidth = 1.5;
  ctx.fillStyle = "#8f7d66"; ctx.font = "10px system-ui"; ctx.textAlign = "center";
  let lastLbl = -99;
  nFrets.forEach((n) => {
    const x = fx(fretCents(n)), mid = (x + fx(fretCents(n - 1))) / 2;
    ctx.beginPath(); ctx.moveTo(x, top + 8); ctx.lineTo(x, top + h - 20); ctx.stroke();
    if (mid - lastLbl >= 13) { ctx.fillText(String(n), mid, top + h - 8); lastLbl = mid; }
  });
  // teller
  const sy = (s) => top + 18 + s * ((h - 44) / 2);
  STRINGS.forEach((s, i) => {
    ctx.strokeStyle = "#ddd2bf"; ctx.lineWidth = 1 + (2 - i) * 0.4;
    ctx.beginPath(); ctx.moveTo(x0, sy(i)); ctx.lineTo(x1, sy(i)); ctx.stroke();
    ctx.fillStyle = "#bfae99"; ctx.font = "11px system-ui"; ctx.textAlign = "right"; ctx.fillText(s.name.split(" ")[1].replace(/[()]/g, ""), x0 - 10, sy(i));
  });
  ctx.textAlign = "center";
  const dot = (n, col, alpha, label) => {
    if (!n || n.c == null) return;
    const p = fretPos(n.c);
    const x = p.fret === 0 ? x0 - 18 : (fx(fretCents(p.fret)) + fx(fretCents(p.fret - 1))) / 2;
    ctx.globalAlpha = alpha; ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(x, sy(p.s), 11, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#1b1410"; ctx.font = "700 10px system-ui"; ctx.fillText(label ?? String(p.fret), x, sy(p.s) + 1);
    ctx.globalAlpha = 1;
    return p;
  };
  const cur = song.notes[curIdx];
  let nx = null; for (let i = curIdx + 1; i < step.end; i++) if (song.notes[i].c != null) { nx = song.notes[i]; break; }
  if (nx && (!cur || nx.c !== cur.c)) dot(nx, COL.up, 0.5);
  const p = dot(cur, COL.now, 1);
  // duyulan perde sapta (aynı tel üzerinde)
  if (p && det.stable != null && run.active && run.kind !== "listen") {
    // duyulan perdeyi, beklenen notanın sapta gösterildiği yere göre yerleştir
    const relc = p.cents + diffCents(det.stable, cur.c);
    const x = relc <= 0 ? x0 - 18 : fx(Math.min(NECK_MAX, relc));
    ctx.strokeStyle = matches(det.stable, cur.c) ? COL.ok : COL.bad; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(x, sy(p.s), 15, 0, Math.PI * 2); ctx.stroke();
  }
  ctx.textAlign = "left";
}

function updateReadout() {
  if (!step || !song.notes.length) return;
  const i = Math.min(run.idx, step.end - 1);
  const n = song.notes[i];
  $("#r-now").textContent = n ? nl(n) : "—";
  const p = n && n.c != null ? fretPos(n.c) : null;
  $("#r-pos").textContent = p ? `${STRINGS[p.s].name} tel, ${p.fret === 0 ? "boş" : p.fret + ". perde"}` : "";
  const nexts = []; for (let k = i + 1; k < step.end && nexts.length < 3; k++) if (song.notes[k].c != null) nexts.push(nl(song.notes[k]));
  $("#r-next").textContent = nexts.join(" ") || "—";
  if (det.stable != null && run.active && run.kind !== "listen") {
    $("#r-heard").textContent = centsLabel(det.stable);
    const d = n?.c != null ? Math.round(diffCents(det.stable, n.c)) : 0;
    $("#r-dev").textContent = n?.c != null ? (Math.abs(d) <= S.tol ? "✓ " : "") + (d > 0 ? "+" : "") + d + " sent" : "";
  } else if (!run.active || run.kind === "listen") { $("#r-heard").textContent = "—"; $("#r-dev").textContent = ""; }
  const tot = song.notes.slice(step.start, step.end).filter((x) => x.c != null).length;
  $("#r-acc").textContent = run.done ? `%${Math.round(100 * run.ok / run.done)}` : "—";
  $("#r-count").textContent = `${run.done}/${tot} nota · ${run.mistakes} hata`;
}

function frame() {
  const now = ac ? ac.currentTime : performance.now() / 1000;
  if (run.active && run.kind !== "listen") {
    analyse(now);
    if (run.kind === "wait") tickWait(now); else tickTempo(now);
    if (run.kind === "tempo" && now > run.endAt) stopAll(true);
  } else if (calib) { analyse(now); calibTick(now); }
  if (run.active && run.kind === "listen" && now > run.endAt) {
    stopAll();
    if ($("#loop").checked && !run.recorder) setTimeout(() => startListen(), 400);
  }
  draw(now);
  updateReadout();
  requestAnimationFrame(frame);
}

/* ---------------- Kalibrasyon ---------------- */
let calib = null;
async function startCalib() {
  try { await startMic(); } catch (e) { $("#calib-msg").textContent = "Mikrofon açılamadı: " + e.message; return; }
  const old = S.offset; S.offset = 0; // ham ölçüm
  calib = { t0: ac.currentTime, vals: [], old };
  $("#calib-msg").textContent = "Dinliyorum… alt teli (La) boş olarak birkaç kez çal.";
}
function calibTick(now) {
  if (det.stable != null) calib.vals.push(det.stable);
  if (now - calib.t0 > 4) {
    const v = calib.vals.sort((a, b) => a - b);
    if (v.length < 8) { S.offset = calib.old; $("#calib-msg").textContent = "Ses yeterince net duyulmadı. Mikrofona yaklaşıp tekrar dene."; }
    else {
      const med = v[Math.floor(v.length / 2)];
      S.offset = Math.round(med); // yazılan La4 = 0 → ölçülen sapma
      $("#s-offset").value = S.offset; saveSettings();
      const hz = (440 * Math.pow(2, med / 1200)).toFixed(1);
      $("#calib-msg").textContent = `Alt tel ${hz} Hz duyuldu. Akort kayması ${S.offset} sent olarak kaydedildi.`;
    }
    calib = null; if (!run.active) stopMic();
  }
}

/* ---------------- Yapay zekâ (Claude API) ---------------- */
const FORMAT_DOC = `Uygulamanın nota biçimi:
- Başlık satırları: "Başlık: ...", "Tempo: <dakikadaki vuruş sayısı>", "Usul: <ör. 4/4, 2/4, 7/8 aksak>", "TempoKaynak: <tempo nereden bulundu, kısa>".
- "## Bölüm adı" büyük parçayı (bölümü) başlatır: giriş, nakarat, ara saz, meyan gibi.
- Bölüm altındaki her satır, ayrı çalışılacak küçük bir parçadır (1-2 ölçülük bir cümle, 4-12 nota).
- Çalgı uzun sap bağlama, bağlama düzeni (alt tel La, orta tel Sol, üst tel Re). Alt telde yaklaşık iki oktav çalınabilir.
- Notalar boşlukla ayrılır: Do Re Mi Fa Sol La Si. İşaretler: # diyez, b bemol, k koma bemol (bağlamada yarım bemol perdesi, ör. Sik = Si yarım bemol, Mik), + koma diyez (ör. Fa+).
- Oktav: isteğe bağlı rakam. La4 bağlamada alt telin boşudur (Hüseyni La), La5 bir oktav üstü. Rakam yazılmazsa bir önceki notaya en yakın oktav seçilir.
- Süre: ":" sonrasında vuruş cinsinden (Tempo satırındaki bir vuruş = 1). Ör. Re:2, Mi:0.5, Mi:1/2. Yazılmazsa 1.
- Es: -:1   Ölçü çizgisi: |   İcra notu (tezene, süsleme, hangi tel): satırın üstüne "// ..." yorum satırı.`;

async function askClaude(system, user, { search = false } = {}) {
  if (!S.apiKey) throw new Error("Önce Ayarlar'dan Claude API anahtarını gir.");
  const messages = [{ role: "user", content: user }];
  const fb = /^claude-(opus-5|sonnet-5-5|fable-5)/.test(S.model);
  for (let k = 0; k < 5; k++) {
    const body = { model: S.model || "claude-opus-5-5", max_tokens: 16000, system, messages, output_config: { effort: "medium" } };
    if (fb) body.fallbacks = "default";
    if (search) body.tools = [{ type: "web_search_20260318", name: "web_search", max_uses: 6 }];
    const headers = { "content-type": "application/json", "x-api-key": S.apiKey, "anthropic-version": "2023-06-01", "anthropic-dangerous-direct-browser-access": "true" };
    if (fb) headers["anthropic-beta"] = "server-side-fallback-2026-07-01";
    const r = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error?.message || `API hatası (${r.status})`);
    if (j.stop_reason === "refusal") throw new Error("Model bu isteği yanıtlamadı.");
    if (j.stop_reason === "pause_turn") { messages.push({ role: "assistant", content: j.content }); continue; }
    return (j.content || []).filter((b) => b.type === "text").map((b) => b.text).join("");
  }
  throw new Error("Yanıt tamamlanamadı.");
}
function extractBlock(txt, lang) {
  const m = txt.match(new RegExp("```" + (lang || "\\w*") + "\\s*\\n([\\s\\S]*?)```")) || txt.match(/```\w*\s*\n([\s\S]*?)```/);
  return m ? m[1].trim() : null;
}

async function researchTempo(auto = false) {
  const s = curSong(); const sg = parseSong(s.text);
  const title = sg.meta.title;
  const msg = (t, err) => { const el = $("#ai-msg"); el.textContent = t; el.className = "hint" + (err ? " err" : ""); if (auto) $("#tempo-tag").textContent = t; };
  if (!title) { msg("Tempo araştırmak için parçaya 'Başlık:' satırı ekle.", true); return; }
  msg("Tempo araştırılıyor… (web araması yapılıyor, 30-60 sn sürebilir)");
  try {
    const firstNotes = sg.notes.slice(0, 24).map((n) => centsLabel(n.c, true) + ":" + n.dur).join(" ");
    const txt = await askClaude(
      "Sen Türk halk müziği ve uzun sap bağlama icrası konusunda uzman bir müzisyensin. Türkülerin usulünü ve icra temposunu güvenilir kaynaklardan (TRT repertuvarı notaları, bilinen icralar) araştırırsın. Yanıtın Türkçe olsun.",
      `"${title}" adlı parçanın doğru icra temposunu ve usulünü bul.${sg.meta.usul ? ` Metinde usul "${sg.meta.usul}" yazıyor.` : ""}\nUygulamada süreler vuruş cinsinden; ilk notalar: ${firstNotes}\nBu notalardaki 1 vuruşa karşılık gelen tempoyu (dakikada vuruş) ver. Web'de ara; TRT notası ya da bilinen kayıtlardaki temposu ile karşılaştır.\nEn sonda yalnızca şu biçimde bir JSON bloğu yaz:\n\`\`\`json\n{"bpm": 0, "usul": "", "guven": "yüksek|orta|düşük", "kaynak": "kısa kaynak açıklaması"}\n\`\`\``,
      { search: true });
    const j = JSON.parse(extractBlock(txt, "json") || "{}");
    if (!(j.bpm > 0)) throw new Error("Tempo bulunamadı.");
    let text = s.text;
    const set = (key, val) => { const re = new RegExp("^" + key + "\\s*:.*$", "mi"); text = re.test(text) ? text.replace(re, `${key}: ${val}`) : `${key}: ${val}\n` + text; };
    set("TempoKaynak", `${j.kaynak || "yapay zekâ araştırması"} (güven: ${j.guven || "?"})`);
    if (j.usul && !sg.meta.usul) set("Usul", j.usul);
    set("Tempo", Math.round(j.bpm));
    // Başlık satırı en üstte kalsın
    const tl = text.match(/^(başlık|baslik|title)\s*:.*$/mi); if (tl) text = tl[0] + "\n" + text.replace(tl[0] + "\n", "").replace(tl[0], "");
    s.text = text; LS.set("songs", songs);
    $("#song-text").value = text;
    msg(`Tempo ♩=${Math.round(j.bpm)}${j.usul ? ", usul " + j.usul : ""} bulundu (${j.guven || "?"} güven). Kaynak: ${j.kaynak || "-"}`);
    loadSong();
  } catch (e) { msg("Tempo araştırılamadı: " + e.message, true); }
}

async function aiConvert() {
  const src = $("#song-text").value.trim();
  if (!src) return;
  const el = $("#ai-msg"); el.className = "hint"; el.textContent = "Yapay zekâ notayı düzenliyor… (gerekirse tempo için web araması yapar)";
  try {
    const txt = await askClaude(
      "Sen uzun sap bağlama öğretmeni ve Türk halk müziği notasyon uzmanısın. Öğrenci uzun sap bağlama (bağlama düzeni) çalıyor. Verilen notayı (her türlü yazım: Türkçe nota adları, harf notası, ABC, tablatür, düz metin) uygulamanın biçimine eksiksiz ve notalara sadık kalarak çevirirsin. Nota uydurmazsın. Emin olmadığın bir yeri yorum satırıyla belirtirsin.\n\n" + FORMAT_DOC,
      `Aşağıdaki notayı uygulama biçimine çevir.\n- Parçayı mantıklı bölümlere (## başlık) ve her bölümü 1-2 ölçülük küçük cümlelere (satırlara) böl.\n- Tempo yazılı değilse parçanın adına göre web'de ara ve doğru icra temposunu bul. TempoKaynak satırına nereden bulduğunu yaz.\n- Doğru icra için önemli yerlere kısa "// " icra notları ekle (tezene yönü, hangi telde çalınacağı, süslemeler).\nYanıtında tek bir \`\`\`baglama kod bloğu ver, ardından en fazla 3 cümlelik açıklama yaz.\n\nNOTA:\n${src}`,
      { search: true });
    const out = extractBlock(txt, "baglama");
    if (!out) throw new Error("Yanıtta nota bloğu yok.");
    const p = parseSong(out);
    $("#song-text").value = out;
    el.textContent = "Dönüştürüldü. Kontrol edip Kaydet'e bas. " + txt.replace(/```[\s\S]*?```/g, "").trim().slice(0, 400) + (p.errors.length ? " Uyarı: " + p.errors.slice(0, 3).join("; ") : "");
    showParse();
  } catch (e) { el.className = "hint err"; el.textContent = "Dönüştürülemedi: " + e.message; }
}

async function coach() {
  const box = $("#coach"); box.hidden = false; box.textContent = "Koç hatalarını inceliyor…";
  try {
    const e = errLog().slice(-400);
    if (!e.length) { box.textContent = "İncelenecek hata yok. Önce biraz çal."; return; }
    const summary = e.map((x) => { const n = song.notes[x.i]; const l = song.lines[n?.line]; return `${l?.name || "?"} #${x.i - (l?.start ?? 0) + 1}: beklenen ${x.exp}, ${x.got ? "çalınan " + x.got + ` (${x.dc} sent)` : "çalınmadı"}, ${x.mode === "tempo" ? "tempolu" : "bekleyen"}`; }).join("\n");
    const runs = runLog().slice(0, 20).map((r) => `${r.step}: %${r.acc}, ${r.bpm} bpm, ${r.mode}`).join("\n");
    const txt = await askClaude(
      "Sen sabırlı ve somut konuşan bir uzun sap bağlama öğretmenisin. Öğrencinin hata kayıtlarına bakıp en çok işe yarayacak 3-5 öneri verirsin: hangi perdeye dikkat etmeli, hangi parmakla basmalı, tezene, yavaş çalışma, ritim. Kısa ve maddeli yaz, Türkçe.",
      `Parça: ${song.meta.title || "?"} (♩=${song.meta.tempo || "?"}, usul ${song.meta.usul || "?"})\nNota:\n${curSong().text}\n\nSon çalışmalar:\n${runs}\n\nHata kayıtları:\n${summary}`);
    box.textContent = txt.trim();
  } catch (er) { box.textContent = "Koç yanıt veremedi: " + er.message; }
}

/* ---------------- Düzenleyici & ayarlar ---------------- */
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function showParse() {
  const p = parseSong($("#song-text").value);
  const pl = buildPlan(p);
  const el = $("#parse-msg");
  el.className = "hint" + (p.errors.length ? " err" : "");
  el.textContent = `${p.notes.length} nota, ${p.lines.length} küçük parça, ${p.sections.length} bölüm, ${pl.length} adım. ` +
    (p.meta.tempo ? `Tempo ${p.meta.tempo}.` : "Tempo yok (yapay zekâ ile araştırılabilir).") + (p.errors.length ? " Hatalar: " + p.errors.slice(0, 4).join("; ") : "");
}
$("#song-text").addEventListener("input", showParse);
$("#btn-edit").onclick = () => { $("#song-text").value = curSong().text; $("#ai-msg").textContent = ""; showParse(); $("#dlg-edit").showModal(); };
$("#btn-save").onclick = () => {
  const s = curSong(); const changedNotes = parseSong(s.text).notes.map((n) => n.c + ":" + n.dur).join() !== parseSong($("#song-text").value).notes.map((n) => n.c + ":" + n.dur).join();
  s.text = $("#song-text").value; s.tempoTried = false;
  if (changedNotes) { LS.set("prog:" + s.id, {}); LS.set("err:" + s.id, []); } // notalar değişince ilerleme sıfırlanır
  LS.set("songs", songs); $("#dlg-edit").close(); loadSong();
};
$("#btn-new").onclick = () => {
  const id = "p" + Date.now().toString(36);
  songs.push({ id, text: "Başlık: Yeni parça\nUsul: 4/4\n## Giriş\nLa Si Do Re\n" }); curId = id; LS.set("songs", songs);
  $("#song-text").value = curSong().text; showParse(); renderSongList();
};
$("#btn-del").onclick = () => {
  if (!confirm("Bu parça, ilerlemesi ve hata defteriyle birlikte silinsin mi?")) return;
  songs = songs.filter((s) => s.id !== curId);
  ["prog:", "err:", "runs:"].forEach((k) => localStorage.removeItem("bg:" + k + curId));
  if (!songs.length) songs = [{ id: "ornek", text: SAMPLE }];
  LS.set("songs", songs); curId = songs[0].id; $("#dlg-edit").close(); loadSong();
};
$("#btn-ai-convert").onclick = aiConvert;
$("#btn-ai-tempo").onclick = () => { const s = curSong(); s.text = $("#song-text").value; LS.set("songs", songs); researchTempo(); };
$("#song").onchange = (e) => { stopAll(); curId = e.target.value; loadSong(); };

function fillSettings() {
  $("#s-offset").value = S.offset; $("#s-octfree").checked = S.octFree; $("#s-tol").value = S.tol; $("#s-gate").value = S.gate;
  $("#s-lat").value = S.latency; $("#s-pass").value = S.passAcc; $("#s-count").value = S.passCount; $("#s-key").value = S.apiKey; $("#s-model").value = S.model; $("#s-neck").value = S.neck;
}
$("#btn-settings").onclick = () => { fillSettings(); $("#calib-msg").textContent = ""; $("#dlg-settings").showModal(); };
$("#btn-s-save").onclick = () => {
  S.offset = +$("#s-offset").value || 0; S.octFree = $("#s-octfree").checked; S.tol = +$("#s-tol").value || 35; S.gate = +$("#s-gate").value;
  S.latency = +$("#s-lat").value || 0; S.passAcc = +$("#s-pass").value || 90; S.passCount = +$("#s-count").value || 1;
  S.neck = $("#s-neck").value; NECK_MAX = S.neck === "kisa" ? 1900 : 2400;
  S.apiKey = $("#s-key").value.trim(); S.model = $("#s-model").value.trim() || DEFAULTS.model;
  saveSettings(); pluckCache.clear(); $("#dlg-settings").close(); renderPlan();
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

/* ---------------- Kontroller ---------------- */
document.querySelectorAll(".seg button").forEach((b) => b.onclick = () => {
  if (run.active) return;
  mode = b.dataset.mode;
  document.querySelectorAll(".seg button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); });
});
const speedLbl = () => { $("#speed-v").textContent = `%${$("#speed").value} (♩=${Math.round(bpm())})`; };
$("#speed").oninput = () => { speedLbl(); LS.set("speed", $("#speed").value); };
$("#speed").value = LS.get("speed", 70);
$("#btn-listen").onclick = () => startListen(false);
$("#btn-video").onclick = () => startListen(true);
$("#btn-play").onclick = startPractice;
$("#btn-stop").onclick = () => stopAll(run.kind !== "listen" && run.done > 0);
$("#btn-drill").onclick = drill;
$("#btn-coach").onclick = coach;
$("#btn-clear-err").onclick = () => { if (confirm("Bu parçanın hata defteri ve çalışma geçmişi silinsin mi?")) { LS.set("err:" + curId, []); LS.set("runs:" + curId, []); renderErrors(); } };
document.addEventListener("keydown", (e) => {
  if (e.target.closest("dialog, input, textarea, select")) return;
  if (e.code === "Space") { e.preventDefault(); run.active ? stopAll(run.kind !== "listen" && run.done > 0) : startPractice(); }
});

fit();
loadSong();
speedLbl();
requestAnimationFrame(frame);
