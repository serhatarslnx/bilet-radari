/* Ücretsiz nota okuma: Audiveris (GitHub Actions'ta) + MusicXML içe aktarma.
   Yapay zekâ kullanmaz, Claude kredisi harcamaz. */
(function () {
  "use strict";
  const STEP_TR = { C: "Do", D: "Re", E: "Mi", F: "Fa", G: "Sol", A: "La", B: "Si" };
  const TYPE_Q = { maxima: 32, long: 16, breve: 8, whole: 4, half: 2, quarter: 1, eighth: 0.5, "16th": 0.25, "32nd": 0.125, "64th": 0.0625 };
  const SHARPS = ["Fa", "Do", "Sol", "Re", "La", "Mi", "Si"], FLATS = ["Si", "Mi", "La", "Re", "Sol", "Do", "Fa"];

  /* ---------- süre → metin (1/2, 3/2, 1/3 …) ---------- */
  const gcd = (a, b) => (b ? gcd(b, a % b) : a);
  function fmtDur(q) {
    for (let d = 1; d <= 96; d++) {
      const n = Math.round(q * d);
      if (n > 0 && Math.abs(n / d - q) < 1e-6) { const g = gcd(n, d); return d / g === 1 ? String(n / g) : `${n / g}/${d / g}`; }
    }
    return String(+q.toFixed(4));
  }

  /* ---------- .mxl (zip) açma ---------- */
  async function inflate(bytes) {
    const s = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    return new Uint8Array(await new Response(s).arrayBuffer());
  }
  async function unzip(buf) {
    const u = new Uint8Array(buf), dv = new DataView(u.buffer, u.byteOffset, u.byteLength), out = {};
    let e = -1;
    for (let i = u.length - 22; i >= Math.max(0, u.length - 65557); i--) if (dv.getUint32(i, true) === 0x06054b50) { e = i; break; }
    if (e < 0) throw new Error("zip dosyası okunamadı");
    let p = dv.getUint32(e + 16, true);
    const n = dv.getUint16(e + 10, true), td = new TextDecoder();
    for (let k = 0; k < n; k++) {
      if (dv.getUint32(p, true) !== 0x02014b50) break;
      const method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true);
      const nl = dv.getUint16(p + 28, true), xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), lo = dv.getUint32(p + 42, true);
      const name = td.decode(u.subarray(p + 46, p + 46 + nl));
      const start = lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true), data = u.subarray(start, start + csize);
      if (!name.endsWith("/")) out[name] = method === 0 ? data : method === 8 ? await inflate(data) : null;
      p += 46 + nl + xl + cl;
    }
    return out;
  }
  /** .mxl / .musicxml / .xml baytlarından MusicXML metnini çıkarır. */
  async function readMusicXml(buf) {
    const u = new Uint8Array(buf);
    if (u[0] === 0x50 && u[1] === 0x4b) {
      const files = await unzip(buf), td = new TextDecoder();
      let root = null;
      if (files["META-INF/container.xml"]) { const m = td.decode(files["META-INF/container.xml"]).match(/full-path="([^"]+)"/); if (m) root = m[1]; }
      if (!root || !files[root]) root = Object.keys(files).find((f) => !f.startsWith("META-INF") && /\.(xml|musicxml)$/i.test(f));
      if (!root) throw new Error("zip içinde MusicXML bulunamadı");
      return td.decode(files[root]);
    }
    return new TextDecoder().decode(u);
  }

  /* ---------- MusicXML → ölçü listesi ---------- */
  const kid = (el, name) => (el ? [...el.children].find((c) => c.localName === name) : null);
  const kids = (el, name) => (el ? [...el.children].filter((c) => c.localName === name) : []);
  const txt = (el, name) => { const c = kid(el, name); return c ? c.textContent.trim() : ""; };

  function scoreMeasures(xml, st) {
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    if (doc.querySelector("parsererror")) throw new Error("MusicXML çözümlenemedi");
    const root = doc.documentElement;
    if (root.localName === "score-timewise") throw new Error("score-timewise biçimi desteklenmiyor");
    const meta = {
      baslik: doc.querySelector("work > work-title")?.textContent.trim() || doc.querySelector("movement-title")?.textContent.trim() || "",
      sozMuzik: [...doc.querySelectorAll("identification > creator")].map((c) => c.textContent.trim()).filter(Boolean).join(", "),
    };
    const part = kid(root, "part");
    if (!part) throw new Error("MusicXML'de parti yok");
    const M = [];
    let ending = null;
    for (const me of kids(part, "measure")) {
      const m = { no: me.getAttribute("number") || String(M.length + 1), implicit: me.getAttribute("implicit") === "yes", toks: [], soz: [], soz2: [], basTekrar: false, sonTekrar: false, volta: null, bolum: null, cizgi: false };
      // önce ölçünün sesini seç: 1. dizek, ilk perdeli notanın sesi
      let voice = null;
      for (const n of kids(me, "note")) {
        if (kid(n, "grace") || kid(n, "cue")) continue;
        const sf = txt(n, "staff") || "1"; if (sf !== "1") continue;
        voice = txt(n, "voice") || "1"; if (kid(n, "pitch")) break;
      }
      let prevTie = false, lastBeamOpen = false;
      for (const el of me.children) {
        const tag = el.localName;
        if (tag === "attributes") {
          const d = txt(el, "divisions"); if (d) st.div = +d;
          const key = kid(el, "key"); if (key && txt(key, "fifths") !== "") st.fifths = +txt(key, "fifths");
          const time = kid(el, "time"); if (time && txt(time, "beats")) { st.beats = txt(time, "beats"); st.beatType = +txt(time, "beat-type"); }
        } else if (tag === "direction") {
          const snd = kid(el, "sound"); if (snd && snd.getAttribute("tempo") && !st.tempo) st.tempo = Math.round(+snd.getAttribute("tempo"));
          for (const dt of kids(el, "direction-type")) {
            const reh = kid(dt, "rehearsal"); if (reh && reh.textContent.trim()) m.bolum = reh.textContent.trim();
            const met = kid(dt, "metronome");
            if (met && !st.tempo) { const pm = +txt(met, "per-minute"); const bu = TYPE_Q[txt(met, "beat-unit")] || 1; if (pm) st.tempo = Math.round(pm * bu * (kid(met, "beat-unit-dot") ? 1.5 : 1)); }
          }
        } else if (tag === "sound" && el.getAttribute("tempo") && !st.tempo) {
          st.tempo = Math.round(+el.getAttribute("tempo"));
        } else if (tag === "barline") {
          const loc = el.getAttribute("location") || "right", rep = kid(el, "repeat"), end = kid(el, "ending");
          if (rep && rep.getAttribute("direction") === "forward") m.basTekrar = true;
          if (rep && rep.getAttribute("direction") === "backward") m.sonTekrar = true;
          if (end) {
            const num = parseInt(end.getAttribute("number"), 10) || 1, type = end.getAttribute("type");
            if (type === "start") { ending = num; m.volta = num; }
            else if (ending) { m.volta = ending; ending = null; }
          }
          const style = txt(el, "bar-style");
          if (loc === "right" && /light-light|light-heavy/.test(style)) m.cizgi = true;
        } else if (tag === "note") {
          if (kid(el, "grace") || kid(el, "cue")) continue;
          if (kid(el, "chord")) { if ((txt(el, "staff") || "1") === "1") m.akor = true; continue; }
          if ((txt(el, "staff") || "1") !== "1" || (txt(el, "voice") || "1") !== voice) continue;
          const tm = kid(el, "time-modification"), type = txt(el, "type"), rest = kid(el, "rest");
          let q, t0q = null;
          if (type && TYPE_Q[type] && !(rest && rest.getAttribute("measure") === "yes")) {
            q = TYPE_Q[type]; let add = q / 2;
            for (let k = 0; k < kids(el, "dot").length; k++) { q += add; add /= 2; }
            if (tm) { t0q = q; q = q * (+txt(tm, "normal-notes") || 1) / (+txt(tm, "actual-notes") || 1); }
          } else if (rest) q = null; // ölçü esi: sonradan ölçü boyu
          else q = (+txt(el, "duration") || 0) / (st.div || 1);
          const beams = kids(el, "beam").filter((b) => (b.getAttribute("number") || "1") === "1").map((b) => b.textContent.trim());
          const open = beams.includes("begin"), close = beams.includes("end");
          let t;
          if (rest) {
            t = { rest: true, q };
            prevTie = false;
          } else {
            const p = kid(el, "pitch"); if (!p) continue;
            const alt = +txt(p, "alter") || 0;
            const acc = alt >= 1 ? "#" : alt <= -1 ? "b" : alt < 0 ? "k" : alt > 0 ? "+" : "";
            const tie = kids(el, "tie").some((x) => x.getAttribute("type") === "start") || [...el.querySelectorAll("notations > tied")].some((x) => x.getAttribute("type") === "start");
            const fing = el.querySelector("notations > technical > fingering")?.textContent.trim();
            t = { name: STEP_TR[txt(p, "step")] + acc + txt(p, "octave"), q, tie, fing: /^[0-5]$/.test(fing || "") ? fing : "" };
            if (!prevTie) {
              const lyr = (num) => {
                const l = kids(el, "lyric").find((x) => (x.getAttribute("number") || "1") === num);
                if (!l) return "_";
                // OCR gürültüsünü ayıkla: harf dışı işaretler, tek başına l/T/I gibi parmak/ok kalıntıları
                let s = kids(l, "text").map((x) => x.textContent).join("").trim().replace(/[^\p{L}'’\s-]/gu, "").replace(/\s+/g, "·");
                if (s.length < 2 && !/^[aeıioöuüAEIİOÖUÜ]$/.test(s)) s = "";
                const syl = txt(l, "syllabic");
                return s ? s + (syl === "begin" || syl === "middle" ? "-" : "") : "_";
              };
              m.soz.push(lyr("1")); m.soz2.push(lyr("2"));
            }
            prevTie = tie;
          }
          t.q0 = t0q; t.open = open && !lastBeamOpen; t.close = close;
          if (open) lastBeamOpen = true; if (close) lastBeamOpen = false;
          m.toks.push(t);
        }
      }
      m.barLen = (+st.beats.split("+").reduce((a, b) => a + +b, 0) || 4) * 4 / (st.beatType || 4);
      m.toks.forEach((t) => { if (t.q == null) t.q = m.barLen; });
      m.usul = `${st.beats.includes("+") ? st.beats.split("+").reduce((a, b) => a + +b, 0) : st.beats}/${st.beatType}`;
      if (st.beats.includes("+")) m.usulGrup = st.beats;
      M.push(m);
    }
    return { meta, M };
  }

  function tokText(t) {
    if (t.rest) return `-:${fmtDur(t.q)}`;
    return `${t.name}:${fmtDur(t.q)}${t.fing ? "@" + t.fing : ""}${t.tie ? "~" : ""}`;
  }
  function measureText(m) {
    const out = []; let open = false;
    m.toks.forEach((t) => {
      let s = tokText(t);
      if (t.open && !open) { s = "[" + s; open = true; }
      if (t.close && open) { s += "]"; open = false; }
      out.push(s);
    });
    if (open) out[out.length - 1] += "]";
    return out.join(" ");
  }

  /* ---------- tekrarları açma (|: :|, 1./2. dönüş) ---------- */
  function unroll(M) {
    const out = []; let i = 0, start = 0, second = false, guard = 0;
    while (i < M.length && guard++ < 4000) {
      const m = M[i];
      if (m.basTekrar && !(second && i === start)) { start = i; second = false; }
      if (second && m.volta === 1) { i++; continue; }
      if (!second && m.volta >= 2) { i++; continue; }
      out.push({ ...m, tur: second ? 2 : 1 });
      if (m.sonTekrar && !second) { second = true; i = start; continue; }
      if (second && (m.sonTekrar || (m.volta >= 2 && !(M[i + 1]?.volta >= 2)))) second = false;
      i++;
    }
    return out;
  }

  /** Bir ya da daha çok MusicXML metnini (sayfa sırasıyla) uygulamanın parça metnine çevirir. */
  function fromMusicXml(xmls, opts = {}) {
    if (!Array.isArray(xmls)) xmls = [xmls];
    const st = { div: 1, fifths: 0, beats: "4", beatType: 4, tempo: null };
    let meta = null, M = [];
    xmls.forEach((x, k) => {
      const r = scoreMeasures(x, st);
      if (!meta) meta = r.meta;
      const off = M.length ? Math.max(0, ...M.map((m) => parseInt(m.no, 10) || 0)) : 0;
      r.M.forEach((m) => { if (k > 0 && parseInt(m.no, 10)) m.no = String(parseInt(m.no, 10) + off); });
      M = M.concat(r.M);
    });
    // boş ölçüleri at (Audiveris bazen boş ölçü üretir)
    M = M.filter((m) => m.toks.length);
    if (!M.length) throw new Error("Notada okunabilen ölçü yok");
    // bölümler: tekrar başları, çift çizgi sonrası, tekrar bitişi sonrası
    let secNo = 0;
    M.forEach((m, i) => {
      const prev = M[i - 1];
      const brk = i === 0 || m.basTekrar || (prev && prev.cizgi) || (prev && prev.sonTekrar && !m.volta);
      if (m.bolum) { secNo++; return; }
      if (brk && !(m.volta && prev && prev.volta)) m.bolum = `${++secNo}. bölüm`;
    });
    const warnings = [];
    M.forEach((m, i) => {
      let sum = m.toks.reduce((a, t) => a + t.q, 0);
      // Audiveris bazen kirişli sekizlikleri yanlışlıkla üçleme sanar: üçlemesiz süre ölçüyü tam dolduruyorsa onu kullan
      if (Math.abs(sum - m.barLen) > 0.01 && m.toks.some((t) => t.q0)) {
        const alt = m.toks.reduce((a, t) => a + (t.q0 || t.q), 0);
        if (Math.abs(alt - m.barLen) < 0.01) { m.toks.forEach((t) => { if (t.q0) t.q = t.q0; }); sum = alt; warnings.push(`${m.no}. ölçü: üçleme işareti yok sayıldı (ölçü süresi ancak böyle tutuyor), kontrol et`); }
      }
      if (m.akor) warnings.push(`${m.no}. ölçü: üst üste iki nota (akor) okundu; çoğunlukla yanlış okunmuş bir değişiklik işaretidir (♭/♯), perdeleri kontrol et`);
      if (Math.abs(sum - m.barLen) > 0.01 && !(m.implicit || (i === 0 && sum < m.barLen) || (i === M.length - 1 && sum < m.barLen)))
        warnings.push(`${m.no}. ölçü: süre toplamı ${+sum.toFixed(3)} vuruş, ${m.barLen} olmalı`);
    });
    const U = unroll(M);
    const head = [`Başlık: ${meta.baslik || opts.title || "Okunan nota"}`];
    if (meta.sozMuzik) head.push(`Söz-Müzik: ${meta.sozMuzik}`);
    head.push(`Kaynak: Audiveris ile nota görselinden okundu`);
    head.push(`Usul: ${M[0].usul}${M[0].usulGrup ? ` (${M[0].usulGrup})` : ""}`);
    if (st.fifths) head.push(`Donanım: ${(st.fifths > 0 ? SHARPS.slice(0, st.fifths).map((n) => n + "#") : FLATS.slice(0, -st.fifths).map((n) => n + "b")).join(" ")}`);
    if (st.tempo) head.push(`Tempo: ${st.tempo}`, `TempoKaynak: Notada yazılı`);
    const body = []; let line = [], lyr = [], lyr2 = [], secOpen = false;
    const flush = () => {
      if (!line.length) return;
      body.push(line.join(" "));
      if (lyr.some((x) => x !== "_")) body.push("> " + lyr.join(" "));
      line = []; lyr = [];
    };
    let usulNow = M[0].usul;
    U.forEach((m) => {
      const name = m.bolum ? m.bolum + (m.tur === 2 ? " (tekrar)" : "") : null;
      if (name || !secOpen) { flush(); body.push("", "## " + (name || "Parça")); secOpen = true; }
      if (m.usul !== usulNow) { flush(); body.push(`// Usul değişiyor: ${m.usul}`); usulNow = m.usul; }
      if (line.length >= 2) flush();
      line.push((line.length === 0 ? `#${m.no} ` : "") + measureText(m) + " |");
      const syl = m.tur === 2 && m.soz2.some((x) => x !== "_") ? m.soz2 : m.soz;
      lyr.push(...syl);
    });
    flush();
    void lyr2;
    return { text: head.join("\n") + "\n" + body.join("\n") + "\n", warnings, measures: M.length, played: U.length, tempo: st.tempo };
  }

  /* ---------- GitHub Actions'ta Audiveris ---------- */
  function b64(bytes) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  /**
   * Görselleri depoya geçici bir dalda (omr/…) gönderir; Actions'taki Audiveris okur ve
   * sonucu aynı dala yazar; .mxl dosyaları indirilir ve dal silinir.
   */
  async function runOnGithub({ repo, token, branch = "main", files, onStatus = () => { } }) {
    const api = async (path, opt = {}) => {
      const r = await fetch(`https://api.github.com/repos/${repo}${path}`, {
        ...opt,
        headers: { Authorization: `Bearer ${token}`, "X-GitHub-Api-Version": "2022-11-28", Accept: "application/vnd.github+json", ...(opt.body ? { "Content-Type": "application/json" } : {}), ...(opt.headers || {}) },
      });
      if (!r.ok && !opt.allow404) {
        let m = ""; try { m = (await r.json()).message; } catch { }
        throw new Error(`GitHub ${r.status}: ${m || r.statusText}${r.status === 401 ? " (anahtar geçersiz)" : r.status === 403 || r.status === 404 ? " (anahtarın bu depoda Contents yazma izni olmalı)" : ""}`);
      }
      return r;
    };
    const json = async (p, o) => (await api(p, o)).json();
    const mb = files.reduce((a, f) => a + f.size, 0) / 1048576;
    onStatus({ step: "send", detail: `${files.length} dosya, ${mb.toFixed(1)} MB` });
    const head = await json(`/git/ref/heads/${branch}`);
    const base = await json(`/git/commits/${head.object.sha}`);
    const tree = [];
    for (let i = 0; i < files.length; i++) {
      const f = files[i], bytes = new Uint8Array(await f.arrayBuffer());
      const ext = (f.name.match(/\.(png|jpe?g|tiff?|pdf|bmp|gif)$/i)?.[1] || (f.type.split("/")[1] || "png")).toLowerCase().replace("jpeg", "jpg");
      const blob = await json(`/git/blobs`, { method: "POST", body: JSON.stringify({ content: b64(bytes), encoding: "base64" }) });
      tree.push({ path: `omr-in/${String(i + 1).padStart(2, "0")}.${ext}`, mode: "100644", type: "blob", sha: blob.sha });
    }
    const t = await json(`/git/trees`, { method: "POST", body: JSON.stringify({ base_tree: base.tree.sha, tree }) });
    const c = await json(`/git/commits`, { method: "POST", body: JSON.stringify({ message: "Nota okuma isteği (Audiveris)", tree: t.sha, parents: [head.object.sha] }) });
    const name = `omr/${Date.now().toString(36)}`;
    await json(`/git/refs`, { method: "POST", body: JSON.stringify({ ref: `refs/heads/${name}`, sha: c.sha }) });
    const del = () => api(`/git/refs/heads/${name}`, { method: "DELETE", allow404: true }).catch(() => { });
    try {
      const t0 = Date.now();
      let status = null;
      while (Date.now() - t0 < 20 * 60 * 1000) {
        await sleep(6000);
        const sec = Math.round((Date.now() - t0) / 1000);
        const r = await api(`/contents/omr-out/status.json?ref=${encodeURIComponent(name)}`, { allow404: true, headers: { Accept: "application/vnd.github.raw" } });
        if (r.ok) { status = await r.json(); break; }
        const rr = await api(`/actions/runs?branch=${encodeURIComponent(name)}&per_page=1`, { allow404: true }).catch(() => null);
        let w = null;
        if (rr && rr.ok) w = (await rr.json()).workflow_runs?.[0] || null;
        if (w && w.status === "completed" && w.conclusion !== "success") {
          await sleep(4000);
          const r2 = await api(`/contents/omr-out/status.json?ref=${encodeURIComponent(name)}`, { allow404: true, headers: { Accept: "application/vnd.github.raw" } });
          if (r2.ok) { status = await r2.json(); break; }
          const e = new Error(`Sunucudaki okuma işi başarısız oldu (${w.conclusion}).`); e.url = w.html_url; throw e;
        }
        if (!w || w.status === "queued" || w.status === "waiting" || w.status === "requested" || w.status === "pending")
          onStatus({ step: "queue", detail: w ? "GitHub boş bir sunucu ayırıyor" : "iş oluşturuluyor", url: w?.html_url, sec });
        else onStatus({ step: "read", detail: "sunucuda çalışıyor", url: w.html_url, sec });
      }
      if (!status) throw new Error("Zaman aşımı: okuma 20 dakikada bitmedi");
      const outs = [];
      onStatus({ step: "fetch", detail: `${(status.outputs || []).length} MusicXML dosyası` });
      for (const o of status.outputs || []) {
        const r = await api(`/contents/omr-out/${encodeURIComponent(o)}?ref=${encodeURIComponent(name)}`, { headers: { Accept: "application/vnd.github.raw" } });
        outs.push(await readMusicXml(await r.arrayBuffer()));
      }
      if (!outs.length) throw new Error("Audiveris notayı okuyamadı. " + (status.log || "").slice(-400));
      return { xmls: outs, status };
    } finally { await del(); }
  }

  window.OMR = { fromMusicXml, readMusicXml, runOnGithub, unzip, fmtDur };
})();
