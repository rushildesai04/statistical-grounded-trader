// The Desk page's script. sgt.ops.desk.render puts it into desk.html at build time (one file per concern; owner
// 2026-12-25). It writes text only: every value from the data reaches the page through textContent or a canvas.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const clear = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };
const CALM = matchMedia("(prefers-reduced-motion: reduce)").matches;
const STAGE_NAME = { heard: "Heard", rules: "Rules", quote: "Quote", traded: "Traded", result: "Result" };
const STAGE_HELP = { heard: "alerts arrived", rules: "stopped by a rule", quote: "no usable quote", traded: "paper short opened", result: "booked by the settle" };
const state = { day: null, stage: null, reason: null, pick: null };
const COHORT = { hf: "shares on offer, high fee", lf: "shares on offer, low fee", none: "no shares on offer", unknown: "no fact recorded" };

const pct = (v, d) => v == null ? "" : (v > 0 ? "+" : "") + (v * 100).toFixed(d == null ? 1 : d) + "%";
const px = (v) => v == null ? "" : (v >= 10 ? v.toFixed(2) : v.toFixed(4).replace(/0{1,2}$/, ""));
const etFmt = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const et = (iso) => { const t = Date.parse(iso || ""); return isFinite(t) ? etFmt.format(new Date(t)) : ""; };
const shortDay = (s) => s.slice(5);
const won = (a) => a.stage === "result" && a.net > 0;
const kind = (a) => a.stage === "rules" ? "rules" : a.stage === "quote" ? "quote" : a.stage === "traded" ? "traded" : won(a) ? "win" : "loss";
const kindText = { rules: "refused", quote: "no quote", traded: "open", win: "won", loss: "lost" };
// one reason for many prices: "price 0.78 outside $1-50" and "price 0.95 outside $1-50" are the same rule
const reasonKey = (a) => (a.reason || "no reason recorded").replace(/price [0-9.]+ /, "price ");
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
let COL = {};
const readColours = () => { COL = { win: css("--up"), loss: css("--down"), traded: css("--accent-2"), quote: css("--alert"), rules: css("--muted"), accent: css("--accent"), ink: css("--ink"), rule: css("--rule"),
  violet: css("--violet"), panel: css("--panel"), bg: css("--bg-2"), mono: css("--mono") || "monospace" }; curves(); };

const inDay = (a) => state.day == null || a.session === state.day;
const scoped = () => DATA.alerts.filter(inDay);
const listed = () => scoped().filter((a) => (state.stage == null || state.stage === "heard" || a.stage === state.stage || (state.stage === "traded" && a.stage === "result"))
  && (state.reason == null || reasonKey(a) === state.reason));

function feed() {
  const f = DATA.feed || {}, box = $("feed"), silent = f.silent || [];
  const last = DATA.sessions[DATA.sessions.length - 1], recent = silent.filter((s) => DATA.sessions.indexOf(s) >= DATA.sessions.length - 3);
  const bad = recent.length > 0 || f.catchup_ok === false;
  box.classList.toggle("bad", bad);
  const lastAlert = Date.parse(f.last_alert || ""), age = sgtAge(f.last_alert);
  $("feed-title").textContent = bad ? (f.catchup_ok === false ? "Alert channel: the last catch-up failed" : "No alerts arrived on " + recent.map(shortDay).join(", "))
    : "Alert channel: alerts arriving";
  const parts = [];
  if (isFinite(lastAlert)) parts.push("last alert " + (age ? age.text : "") + " (" + new Date(lastAlert).toLocaleString("en-US", { timeZone: "America/New_York", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) + " ET)");
  const hb = sgtAge(f.heartbeat); if (hb) parts.push("listener last seen " + hb.text);
  if (f.catchup_ok != null) parts.push("hourly catch-up " + (f.catchup_ok ? "ok" : "FAILED"));
  if (bad && f.catchup_ok !== false) parts.push("the listener was running, so either the channel posted nothing or it is no longer readable: check the channel itself");
  if (silent.length && !bad) parts.push("silent earlier: " + silent.map(shortDay).join(", "));
  $("feed-text").textContent = parts.join(" · ") + (last ? "" : " no session on record");
}

function strip() {
  const box = $("strip"); clear(box);
  const top = Math.max(1, ...DATA.days.map((d) => d.heard));
  DATA.days.forEach((d, i) => {
    const b = el("button", "day" + (d.heard === 0 ? " silent" : "")); b.type = "button";
    b.setAttribute("aria-pressed", String(state.day === d.session));
    b.title = d.session + ": " + d.heard + " heard, " + d.rules + " refused, " + d.quote + " no quote, " + d.traded + " traded" + (d.heard === 0 ? " (no alert arrived)" : "");
    const col = el("span", "col");
    [["t", d.traded], ["q", d.quote], ["r", d.rules]].forEach(([c, n]) => { if (!n) return; const seg = el("i", c); seg.style.height = (n / top * 100) + "%"; seg.style.animationDelay = (i * 25) + "ms"; col.appendChild(seg); });
    b.appendChild(col); b.appendChild(el("span", "d", shortDay(d.session)));
    const p = el("span", "p " + (d.book_pct > 0 ? "up" : d.book_pct < 0 ? "down" : ""), d.heard === 0 ? "none" : d.result ? pct(d.book_pct, 2) : "·");
    b.appendChild(p);
    b.addEventListener("click", () => { state.day = state.day === d.session ? null : d.session; state.stage = state.reason = null; draw(); });
    box.appendChild(b);
  });
  box.scrollLeft = box.scrollWidth;
}

function pipe() {
  const box = $("pipe"), canvas = $("flow"); clear(box); box.appendChild(canvas);
  const rows = scoped(), n = { heard: rows.length, rules: 0, quote: 0, traded: 0, result: 0 };
  let wins = 0, sum = 0;
  rows.forEach((a) => { if (a.stage === "rules") n.rules++; else if (a.stage === "quote") n.quote++; else { n.traded++; if (a.stage === "result") { n.result++; wins += a.net > 0; sum += a.net * (a.weight || 0); } } });
  const sub = { heard: [n.heard ? "into the rules" : "nothing arrived", ""], rules: ["refused here", n.heard ? Math.round(n.rules / n.heard * 100) + "% of heard" : ""],
    quote: ["skipped here", "no print within 5 min"], traded: ["paper shorts", n.traded - n.result ? (n.traded - n.result) + " not booked yet" : "all booked"],
    result: [n.result ? wins + " won, " + (n.result - wins) + " lost" : "nothing booked", n.result ? pct(sum, 2) + " of the book" : ""] };
  DATA.stages.forEach((s) => {
    const b = el("button", "step" + (s === "result" && n.result ? (sum > 0 ? " good" : " bad") : "")); b.type = "button";
    b.setAttribute("aria-pressed", String(state.stage === s)); b.title = STAGE_HELP[s];
    b.appendChild(el("span", "k", STAGE_NAME[s])); b.appendChild(el("span", "n", String(n[s])));
    const line = el("span", "s"); line.appendChild(el("b", null, sub[s][0])); if (sub[s][1]) line.appendChild(document.createTextNode(" · " + sub[s][1]));
    b.appendChild(line);
    b.addEventListener("click", () => { state.stage = state.stage === s ? null : s; state.reason = null; draw(); });
    box.appendChild(b);
  });
  $("scope").textContent = (state.day || (DATA.sessions.length + " sessions, " + (DATA.sessions[0] || "") + " to " + (DATA.sessions[DATA.sessions.length - 1] || ""))) + " · click a step to list its alerts";
  flowReset(rows);
}

// --- the flow: each moving dot is one alert of the selection, leaving the line at the step where it stopped ---
let flowDots = [];
function flowReset(rows) {
  const pool = rows.length ? rows : [];
  flowDots = pool.slice(-90).map((a, i) => ({ k: kind(a), stop: { rules: 1, quote: 2, traded: 3, result: 4 }[a.stage], t: -i * 0.035, y: (i * 37 % 100) / 100 }));
}
function flowFrame(dt) {
  const c = $("flow"), box = $("pipe"); if (!c.offsetParent) return;
  const w = box.clientWidth, h = box.clientHeight, r = devicePixelRatio || 1;
  if (c.width !== Math.round(w * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
  const g = c.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h);
  flowDots.forEach((d) => {
    d.t += dt * 0.16; if (d.t > 1.25) d.t = -0.1 - Math.random() * 0.3;
    if (d.t < 0) return;
    const reach = (d.stop + 0.5) / 5, x = Math.min(d.t, reach) * w, past = Math.max(0, d.t - reach);
    const y = 4 + d.y * 13 + past * 300, a = Math.max(0, 1 - past * 4);
    if (a <= 0) return;
    g.globalAlpha = a; g.fillStyle = COL[d.k]; g.shadowColor = COL[d.k]; g.shadowBlur = d.k === "rules" ? 0 : 8;
    g.beginPath(); g.arc(x, y, d.k === "rules" ? 2 : 3.4, 0, 6.3); g.fill(); g.shadowBlur = 0;
  });
  g.globalAlpha = 1;
}

// --- the trade field: every alert of the selection is a block on a floor. Columns are sessions (oldest first), rows
// are a session's alerts in arrival order; one session alone is laid out row by row in time order. A refused alert
// is a flat grey tile, no quote a flat amber one, a booked trade a tower whose height is the size of its result.
const field = { yaw: 0.62, pitch: 0.66, cells: [], silent: [], labels: [], geo: null, drag: null, hover: null, sway: !CALM, t: 0, view: [] };
function fieldBuild() {
  const rows = scoped(), one = state.day != null, X = 1, Z = one ? 0.7 : 0.8;
  let nx, nz, place; field.silent = []; field.labels = [];
  if (one) {
    nx = Math.max(1, Math.ceil(Math.sqrt(rows.length * 1.6))); nz = Math.max(1, Math.ceil(rows.length / nx));
    place = rows.map((a, i) => [i % nx, Math.floor(i / nx)]);
  } else {
    const ses = DATA.sessions, at = new Map(ses.map((s, i) => [s, i])), seen = new Map();
    nx = Math.max(1, ses.length);
    place = rows.map((a) => { const k = seen.get(a.session) || 0; seen.set(a.session, k + 1); return [at.get(a.session), k]; });
    nz = Math.max(1, ...seen.values());
    ((DATA.feed || {}).silent || []).forEach((s) => { if (at.has(s)) field.silent.push(at.get(s)); });
    field.labels = ses.map((s, i) => [i, shortDay(s)]);
  }
  const cw = 2 * X / nx, cd = 2 * Z / nz;
  field.geo = { nx, nz, cw, cd, X, Z, one };
  field.cells = [];
  rows.forEach((a, i) => {
    const at = place[i]; if (at[0] == null) return;
    const h = a.stage === "result" ? 0.05 + Math.min(0.5, Math.abs(a.net || 0)) * 1.15 : a.stage === "traded" ? 0.05 : 0.006;
    field.cells.push({ a, k: kind(a), x: -X + (at[0] + 0.5) * cw, z: -Z + (at[1] + 0.5) * cd, h, hx: cw * 0.4, hz: cd * 0.4, grow: CALM ? 1 : -i * 0.0025 });
  });
}
function fieldFrame(dt, now) {
  const c = $("field"), w = c.clientWidth, h = c.clientHeight, r = devicePixelRatio || 1, G = field.geo; if (!w || !G) return;
  if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
  field.t += dt;
  const yaw = field.yaw + (field.sway && !field.drag ? Math.sin(field.t * 0.35) * 0.2 : 0);
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(field.pitch), sp = Math.sin(field.pitch), S = Math.min(w / 3.1, h / 1.75), ox = w / 2, oy = h * 0.6;
  const P = (x, y, z) => { const x1 = x * cy + z * sy, z1 = -x * sy + z * cy, f = 3.6 / (3.6 - z1 * cp - y * sp); return [ox + x1 * S * f, oy + (z1 * sp - y * cp) * S * f, z1]; };
  const g = c.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h);
  const quad = (p, fill, alpha) => { g.globalAlpha = alpha; g.fillStyle = fill; g.beginPath(); g.moveTo(p[0][0], p[0][1]); for (let i = 1; i < p.length; i++) g.lineTo(p[i][0], p[i][1]); g.closePath(); g.fill(); };
  const rect = (x, y, z, hx, hz) => [P(x - hx, y, z - hz), P(x + hx, y, z - hz), P(x + hx, y, z + hz), P(x - hx, y, z + hz)];
  // the floor, the session lanes, and a red lane for every session in which no alert arrived
  const floor = rect(0, 0, 0, G.X + 0.06, G.Z + 0.06); quad(floor, COL.accent, 0.06);
  g.globalAlpha = 0.7; g.strokeStyle = COL.rule; g.lineWidth = 1; g.beginPath(); floor.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.stroke();
  if (!G.one && G.nx <= 40) { g.globalAlpha = 0.35; g.beginPath(); for (let i = 1; i < G.nx; i++) { const a = P(-G.X + i * G.cw, 0, -G.Z), b = P(-G.X + i * G.cw, 0, G.Z); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); } g.stroke(); }
  field.silent.forEach((i) => quad(rect(-G.X + (i + 0.5) * G.cw, 0.002, 0, G.cw * 0.46, G.Z), COL.loss, 0.2 + (CALM ? 0 : Math.sin(now / 600) * 0.06)));
  const front = cy >= 0 ? 1 : -1, every = Math.max(1, Math.ceil(G.nx / (w < 600 ? 5 : 10)));
  g.font = "500 10px " + COL.mono; g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = COL.rules; g.globalAlpha = 0.95;
  field.labels.forEach(([i, text]) => { if ((G.nx - 1 - i) % every) return; const p = P(-G.X + (i + 0.5) * G.cw, 0, front * (G.Z + 0.17)); g.fillText(text, p[0], p[1]); });
  // blocks, far ones first
  const sideX = sy > 0 ? -1 : 1, sideZ = cy >= 0 ? 1 : -1, view = [];
  field.cells.forEach((q) => { q.d = -q.x * sy + q.z * cy; });
  field.cells.slice().sort((a, b) => a.d - b.d).forEach((q) => {
    if (q.grow < 1) q.grow = Math.min(1, q.grow + dt * 1.6);
    const e = Math.max(0, q.grow), hh = q.h * (1 - (1 - e) ** 3), a = q.a, sel = state.pick === a.id, hot = field.hover === a.id;
    const dim = (state.stage && state.stage !== "heard" && !(a.stage === state.stage || (state.stage === "traded" && a.stage === "result"))) || (state.reason && reasonKey(a) !== state.reason);
    const base = dim ? 0.1 : q.k === "rules" ? 0.5 : q.k === "quote" ? 0.85 : 1, col = COL[q.k], top = rect(q.x, hh, q.z, q.hx, q.hz);
    if (a.cohort === "hf" && !dim) { const ring = rect(q.x, 0.001, q.z, q.hx * 1.3, q.hz * 1.3); g.globalAlpha = 0.95; g.strokeStyle = COL.violet; g.lineWidth = 1.4; g.beginPath(); ring.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.stroke(); }
    if (q.h > 0.01) {
      const xs = q.x + sideX * q.hx, zs = q.z + sideZ * q.hz;
      const fx = [P(xs, 0, q.z - q.hz), P(xs, 0, q.z + q.hz), P(xs, hh, q.z + q.hz), P(xs, hh, q.z - q.hz)];
      const fz = [P(q.x - q.hx, 0, zs), P(q.x + q.hx, 0, zs), P(q.x + q.hx, hh, zs), P(q.x - q.hx, hh, zs)];
      quad(fx, col, base); quad(fx, "#000", base * 0.42); quad(fz, col, base); quad(fz, "#000", base * 0.2);
    }
    quad(top, col, base);
    if (sel || hot) { g.globalAlpha = 1; g.strokeStyle = COL.ink; g.lineWidth = 1.6; g.beginPath(); top.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.stroke(); }
    const t = P(q.x, hh, q.z), b = P(q.x, 0, q.z);
    view.push({ q, tx: t[0], ty: t[1], bx: b[0], by: b[1], rad: Math.max(5, Math.abs(top[1][0] - top[3][0]) / 2, Math.abs(top[0][0] - top[2][0]) / 2), top });
  });
  field.view = view;
  const pick = view.find((v) => v.q.a.id === state.pick); if (pick) marker(g, pick, w, now);
  g.globalAlpha = 1;
}
// the desk's owl: it hovers over the selected alert, lights it, and says what happened to it
function marker(g, v, w, now) {
  const a = v.q.a, col = COL[v.q.k], bob = CALM ? 0 : Math.sin(now / 420) * 4, x = v.tx, y = Math.max(34, v.ty - 62 + bob), flap = CALM ? 0.3 : Math.sin(now / 150) * 0.35;
  const beam = g.createLinearGradient(x, y, x, v.ty); beam.addColorStop(0, col); beam.addColorStop(1, "transparent");
  g.globalAlpha = 0.42; g.fillStyle = beam; g.beginPath(); g.moveTo(x - 3, y + 10); g.lineTo(x + 3, y + 10); g.lineTo(v.tx + v.rad + 5, v.ty); g.lineTo(v.tx - v.rad - 5, v.ty); g.closePath(); g.fill();
  g.globalAlpha = 1; g.lineWidth = 1.5; g.strokeStyle = COL.ink; g.fillStyle = COL.panel;
  [-1, 1].forEach((s) => { g.save(); g.translate(x + s * 10, y + 1); g.rotate(s * (0.5 + flap)); g.beginPath(); g.ellipse(s * 5, 0, 8, 4, 0, 0, 6.3); g.fill(); g.stroke(); g.restore(); });   // wings
  g.beginPath(); g.ellipse(x, y, 11, 13, 0, 0, 6.3); g.fill(); g.stroke();                                                                                   // body
  [-1, 1].forEach((s) => { g.beginPath(); g.moveTo(x + s * 9, y - 9); g.lineTo(x + s * 10, y - 18); g.lineTo(x + s * 3, y - 12); g.closePath(); g.fill(); g.stroke(); });   // ear tufts
  const blink = !CALM && now % 4200 < 130 ? 0.15 : 1;
  [-1, 1].forEach((s) => { g.fillStyle = COL.bg; g.beginPath(); g.ellipse(x + s * 4.6, y - 3, 4.2, 4.2 * blink, 0, 0, 6.3); g.fill(); g.stroke();
    g.fillStyle = col; g.beginPath(); g.ellipse(x + s * 4.6, y - 2.4, 1.9, 1.9 * blink, 0, 0, 6.3); g.fill(); });                                          // eyes take the colour of the outcome
  g.fillStyle = COL.quote; g.beginPath(); g.moveTo(x - 2.4, y + 2); g.lineTo(x + 2.4, y + 2); g.lineTo(x, y + 6.5); g.closePath(); g.fill();                // beak
  const text = a.symbol + " · " + kindText[v.q.k] + (a.stage === "result" ? " " + pct(a.net) : "");
  g.font = "600 11px " + COL.mono; g.textAlign = "left"; g.textBaseline = "middle";
  const tw = g.measureText(text).width + 14, lx = x + 24 + tw > w - 4 ? x - 24 - tw : x + 24;
  g.globalAlpha = 0.94; g.fillStyle = COL.panel; g.strokeStyle = col; g.beginPath(); g.rect(lx, y - 11, tw, 22); g.fill(); g.stroke();
  g.globalAlpha = 1; g.fillStyle = COL.ink; g.fillText(text, lx + 7, y + 0.5);
}
function fieldAt(ev) {
  const b = $("field").getBoundingClientRect(), x = ev.clientX - b.left, y = ev.clientY - b.top; let best = null, bd = Infinity;
  for (let i = field.view.length - 1; i >= 0; i--) {                       // nearest block first: a tower hides what is behind it
    const v = field.view[i], dx = v.tx - v.bx, dy = v.ty - v.by, len = dx * dx + dy * dy;
    const t = len ? Math.max(0, Math.min(1, ((x - v.bx) * dx + (y - v.by) * dy) / len)) : 0, d = Math.hypot(x - v.bx - t * dx, y - v.by - t * dy);
    if (d <= v.rad && len > 9) return { v, x, y };
    if (d < bd) { bd = d; best = v; }
  }
  return best && bd <= Math.max(9, best.rad) ? { v: best, x, y } : null;
}
function fieldWire() {
  const c = $("field"), tip = $("tip");
  c.addEventListener("pointerdown", (e) => { field.drag = { x: e.clientX, y: e.clientY, moved: 0 }; try { c.setPointerCapture(e.pointerId); } catch (err) { /* a pointer that is already gone: the drag simply ends */ } });
  c.addEventListener("pointermove", (e) => {
    if (field.drag) { const dx = e.clientX - field.drag.x, dy = e.clientY - field.drag.y; field.drag.moved += Math.abs(dx) + Math.abs(dy);
      if (field.drag.moved > 5) field.sway = false;
      field.yaw += dx * 0.008; field.pitch = Math.max(0.3, Math.min(1.3, field.pitch + dy * 0.006)); field.drag.x = e.clientX; field.drag.y = e.clientY; tip.hidden = true; return; }
    const hit = fieldAt(e); field.hover = hit ? hit.v.q.a.id : null;
    if (!hit) { tip.hidden = true; return; }
    const a = hit.v.q.a; tip.hidden = false;
    tip.textContent = a.symbol + " · " + shortDay(a.session) + " " + et(a.posted_at) + " · " + kindText[kind(a)] + (a.stage === "result" ? " " + pct(a.net) : "") + (a.reason ? " · " + a.reason : "");
    tip.style.left = Math.max(4, Math.min(hit.x + 14, c.clientWidth - 250)) + "px"; tip.style.top = (hit.y + 14) + "px";
  });
  c.addEventListener("pointerup", (e) => { const d = field.drag; field.drag = null; if (d && d.moved < 5) { const hit = fieldAt(e); if (hit) { state.pick = hit.v.q.a.id; detail(); log(); } } });
  c.addEventListener("pointercancel", () => { field.drag = null; });
  c.addEventListener("pointerleave", () => { field.hover = null; tip.hidden = true; });
}

function bars(box, rows, onClick) {
  clear(box);
  if (!rows.length) { box.appendChild(el("p", "small", "Nothing in this selection.")); return; }
  const top = Math.max(...rows.map((r) => Math.abs(r.size))) || 1;
  rows.forEach((r, i) => {
    const b = el(onClick ? "button" : "div", "bar " + (r.cls || "")); if (onClick) { b.type = "button"; b.addEventListener("click", () => onClick(r)); }
    b.appendChild(el("span", "l", r.label)); b.appendChild(el("span", "v " + (r.vcls || ""), r.value));
    const m = el("span", "m"), fill = el("i"); fill.style.width = Math.max(2, Math.abs(r.size) / top * 100) + "%"; fill.style.animationDelay = (i * 40) + "ms"; m.appendChild(fill); b.appendChild(m);
    box.appendChild(b);
  });
}
function reasons() {
  const by = new Map();
  scoped().filter((a) => a.stage === "rules" || a.stage === "quote").forEach((a) => { const k = reasonKey(a); by.set(k, (by.get(k) || 0) + 1); });
  const rows = [...by.entries()].sort((a, b) => b[1] - a[1]).map(([k, n]) => ({ label: k, value: String(n), size: n, key: k, cls: state.reason === k ? "" : "dim" }));
  bars($("reasons"), rows, (r) => { state.reason = state.reason === r.key ? null : r.key; state.stage = null; draw(); });
}
function exits() {
  const by = new Map();
  scoped().filter((a) => a.stage === "result").forEach((a) => { const k = (a.reason || "no exit reason recorded").replace(/ \(.*\)$/, ""); const e = by.get(k) || { n: 0, w: 0, sum: 0 }; e.n++; e.w += a.net > 0; e.sum += a.net * (a.weight || 0); by.set(k, e); });
  const rows = [...by.entries()].sort((a, b) => a[1].sum - b[1].sum).map(([k, e]) => ({ label: "exit: " + k + " · " + e.n + " trades, " + e.w + " won", value: pct(e.sum, 2), size: e.sum, cls: e.sum >= 0 ? "pos" : "neg", vcls: e.sum >= 0 ? "up" : "down" }));
  bars($("exits"), rows, null);
}
function books() {
  const rows = (DATA.books || []).map((b) => ({ label: b.name + " · " + b.sessions + " sessions", value: pct(b.ret, 2), size: b.ret, cls: b.ret >= 0 ? "pos" : "neg", vcls: b.ret >= 0 ? "up" : "down" }));
  bars($("books"), rows, null);
}

function detail() {
  const box = $("detail"), a = DATA.alerts.find((x) => x.id === state.pick); clear(box);
  if (!a) { box.appendChild(el("p", "small", "Pick a block or a row.")); return; }
  const head = el("div", "head"); head.appendChild(el("span", "sym", a.symbol)); head.appendChild(el("span", "badge " + kind(a), kindText[kind(a)] + (a.stage === "result" ? " " + pct(a.net) : "")));
  head.appendChild(el("span", "badge " + a.cohort, "borrow: " + COHORT[a.cohort || "unknown"]));
  head.appendChild(el("span", "small", a.session + " " + et(a.posted_at) + " ET · " + (a.alert_type || "").replace(/_/g, " "))); box.appendChild(head);
  const order = DATA.stages, at = order.indexOf(a.stage), track = el("div", "track");
  order.forEach((s, i) => track.appendChild(el("span", i < at ? "on" : i === at ? (a.stage === "result" ? (a.net > 0 ? "on" : "stop") : a.stage === "traded" ? "on" : "stop") : "", STAGE_NAME[s]))); box.appendChild(track);
  mathStrip(box, a); ladder(box, a);
  const facts = el("dl", "facts"), add = (k, v) => { if (v == null || v === "") return; const d = el("div"); d.appendChild(el("dt", null, k)); d.appendChild(el("dd", null, String(v))); facts.appendChild(d); };
  add(a.stage === "rules" ? "Rule that refused it" : a.stage === "quote" ? "Why no trade" : "Exit reason", a.reason);
  add("Borrow recorded at the alert", a.ib_avail == null ? "no fact recorded" : a.ib_avail <= 0 ? "no shares on offer" : Math.round(a.ib_avail).toLocaleString("en-US") + " shares on offer" + (a.ib_fee != null ? ", fee " + a.ib_fee.toFixed(1) + "% a year" : ", fee not published"));
  add("Size, share of book", a.weight != null && a.stage !== "rules" ? (a.weight * 100).toFixed(2) + "%" : null);
  add("Quote at entry look", a.est_entry != null ? px(a.est_entry) + " at " + et(a.est_entry_at) : null);
  add("Quote at exit look", a.est_exit != null ? px(a.est_exit) + " at " + et(a.est_exit_at) : null);
  add("Booked entry", a.entry != null ? px(a.entry) + (a.entry_ts ? " at " + et(a.entry_ts) : "") : null);
  add("Booked cover", a.cover != null ? px(a.cover) : null);
  add("Before costs", a.gross != null ? pct(a.gross, 2) : null);
  add("Cost, round trip", a.cost_rt != null ? (a.cost_rt * 100).toFixed(2) + "%" : null);
  add("After costs", a.net != null ? pct(a.net, 2) : null);
  add("Effect on the book", a.net != null && a.weight != null ? pct(a.net * a.weight, 3) : null);
  add("Booked by the settle", a.settled_at ? a.settled_at.slice(0, 16).replace("T", " ") + " UTC" : a.stage === "traded" ? "not yet" : null);
  add("Alert edited after posting", a.edited ? "yes" : null);
  box.appendChild(facts);
  box.appendChild(el("p", "small", "Prices are the books' paper record from quotes: none is a broker fill."));
}

function pills() {
  const box = $("pills"); clear(box);
  [[null, "all"], ["rules", "refused"], ["quote", "no quote"], ["traded", "traded"], ["result", "booked"]].forEach(([s, label]) => {
    const b = el("button", "pill", label); b.type = "button"; b.setAttribute("aria-pressed", String(state.stage === s || (s == null && (state.stage == null || state.stage === "heard"))));
    b.addEventListener("click", () => { state.stage = s; state.reason = null; draw(); }); box.appendChild(b);
  });
}
function log() {
  const body = $("log"), rows = listed().slice().reverse(), cap = 400; clear(body);
  $("log-note").textContent = rows.length + " alerts" + (state.day ? " on " + state.day : "") + (state.reason ? " · reason: " + state.reason : "") + (rows.length > cap ? " · newest " + cap + " shown" : "") + " · newest first · click a row";
  rows.slice(0, cap).forEach((a) => {
    const tr = el("tr", state.pick === a.id ? "sel" : ""), k = kind(a);
    tr.appendChild(el("td", null, shortDay(a.session) + " " + et(a.posted_at))); tr.appendChild(el("td", null, a.symbol));
    tr.appendChild(el("td", null, (a.alert_type || "").replace(/_/g, " ")));
    const st = el("td"); st.appendChild(el("span", "badge " + k, kindText[k])); tr.appendChild(st);
    tr.appendChild(el("td", null, a.reason || "")); tr.appendChild(el("td", "r", px(a.entry != null ? a.entry : a.est_entry)));
    tr.appendChild(el("td", "r", px(a.cover != null ? a.cover : a.est_exit)));
    tr.appendChild(el("td", "r " + (a.net > 0 ? "up" : a.net != null ? "down" : ""), a.net != null ? pct(a.net) : ""));
    tr.addEventListener("click", () => { state.pick = a.id; detail(); log(); });
    body.appendChild(tr);
  });
}

// --- the money line: the alert shorts' booked result over the selection, every book's curve, and the numbers ---
function hero() {
  const rows = scoped().filter((a) => a.stage === "result"), eff = rows.map((a) => a.net * (a.weight || 0)), n = rows.length;
  const sum = eff.reduce((x, y) => x + y, 0), m = $("money");
  m.textContent = n ? pct(sum, 2) : "no booked trade"; m.className = "v " + (sum > 0 ? "up" : sum < 0 ? "down" : "");
  $("money-note").textContent = (n ? "of the book, from " + n + " booked paper shorts" : "nothing was booked") + (state.day ? " on " + state.day : " over " + DATA.sessions.length + " sessions")
    + " · simulated from quotes, not an account";
  const box = $("stats"); clear(box);
  $("stats-scope").textContent = "alert shorts · " + (state.day || DATA.sessions.length + " sessions");
  const add = (k, v, cls) => { const d = el("div"); d.appendChild(el("dt", null, k)); d.appendChild(el("dd", cls || "", v)); box.appendChild(d); };
  if (!n) { add("Booked trades", "0"); curves(); return; }
  const wins = rows.filter((a) => a.net > 0), losses = rows.filter((a) => !(a.net > 0));
  const gain = eff.filter((v) => v > 0).reduce((x, y) => x + y, 0), lost = eff.filter((v) => v < 0).reduce((x, y) => x + y, 0);
  let cum = 0, peak = 0, drop = 0; eff.forEach((v) => { cum += v; peak = Math.max(peak, cum); drop = Math.min(drop, cum - peak); });
  const mean = (list) => list.reduce((x, a) => x + a.net, 0) / list.length, best = rows.reduce((x, a) => a.net > x.net ? a : x), worst = rows.reduce((x, a) => a.net < x.net ? a : x);
  add("Booked trades", String(n));
  add("Won, " + wins.length + " of " + n, Math.round(wins.length / n * 100) + "%");
  add("Gained on winners, % of book", pct(gain, 2), "up");
  add("Lost on losers, % of book", pct(lost, 2), "down");
  add("Gained for each 1 lost", lost < 0 ? (gain / -lost).toFixed(2) : "no loss", lost < 0 && gain / -lost >= 1 ? "up" : lost < 0 ? "down" : "");
  add("Deepest fall, high to low, % of book", pct(drop, 2), drop < 0 ? "down" : "");
  add("Average winner / loser, per trade", (wins.length ? pct(mean(wins)) : "none") + " / " + (losses.length ? pct(mean(losses)) : "none"));
  add("Best / worst trade", best.symbol + " " + pct(best.net) + " / " + worst.symbol + " " + pct(worst.net));
  curves();
}
function curves() {
  const c = $("curves"); if (!c) return;
  const w = c.clientWidth, h = c.clientHeight, r = devicePixelRatio || 1; if (!w) return;
  c.width = Math.round(w * r); c.height = Math.round(h * r);
  const g = c.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h);
  const ses = DATA.sessions, at = new Map(ses.map((s, i) => [s, i])), books = (DATA.books || []).filter((b) => (b.curve || []).length);
  if (!books.length || !ses.length) return;
  let lo = 0, hi = 0; books.forEach((b) => b.curve.forEach((p) => { lo = Math.min(lo, p[1]); hi = Math.max(hi, p[1]); }));
  if (hi - lo < 1e-9) { hi = 0.01; lo = -0.01; }
  const narrow = w < 520, padL = 46, padR = narrow ? 112 : 176, padT = 10, padB = 20;
  const X = (i) => padL + (ses.length > 1 ? i / (ses.length - 1) : 0.5) * (w - padL - padR), Y = (v) => padT + (hi - v) / (hi - lo) * (h - padT - padB);
  g.font = "500 10px " + COL.mono; g.textBaseline = "middle"; g.textAlign = "right"; g.fillStyle = COL.rules; g.strokeStyle = COL.rule; g.lineWidth = 1;
  [hi, 0, lo].forEach((v) => { g.globalAlpha = v === 0 ? 1 : 0.5; g.beginPath(); g.moveTo(padL, Y(v)); g.lineTo(w - padR, Y(v)); g.stroke(); g.globalAlpha = 1; g.fillText(pct(v, 1) || "0%", padL - 6, Y(v)); });
  g.textAlign = "center"; g.fillText(shortDay(ses[0]), X(0), h - 8); if (ses.length > 1) g.fillText(shortDay(ses[ses.length - 1]), X(ses.length - 1), h - 8);
  if (state.day != null && at.has(state.day)) { g.strokeStyle = COL.accent; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(at.get(state.day)), padT); g.lineTo(X(at.get(state.day)), h - padB); g.stroke(); g.setLineDash([]); }
  const line = (b, colour, width, alpha) => { g.globalAlpha = alpha; g.strokeStyle = colour; g.lineWidth = width; g.lineJoin = "round"; g.beginPath();
    b.curve.forEach((p, i) => { const x = X(at.has(p[0]) ? at.get(p[0]) : 0), y = Y(p[1]); if (i) g.lineTo(x, y); else g.moveTo(x, y); }); g.stroke(); g.globalAlpha = 1; };
  const fade = books.find((b) => b.key === "fade");
  books.forEach((b) => { if (b !== fade) line(b, COL.rules, 1.2, 0.6); });
  if (fade) { g.shadowColor = COL.traded; g.shadowBlur = 10; line(fade, COL.traded, 2.6, 1); g.shadowBlur = 0; }
  // labels at the right end, pushed apart so none covers another; on a narrow screen only the shorts, the best and the worst
  let tags = books.map((b) => ({ b, y: Y(b.curve[b.curve.length - 1][1]) })).sort((p, q) => p.y - q.y);
  if (narrow) tags = tags.filter((t, i) => t.b === fade || i === 0 || i === tags.length - 1);
  for (let i = 1; i < tags.length; i++) tags[i].y = Math.max(tags[i].y, tags[i - 1].y + 12);
  const over = tags.length ? tags[tags.length - 1].y - (h - 8) : 0; if (over > 0) for (let i = tags.length - 1; i >= 0; i--) tags[i].y = Math.min(tags[i].y, h - 8 - (tags.length - 1 - i) * 12);
  g.textAlign = "left"; const room = Math.floor((padR - 12) / 6.1) - 7;
  tags.forEach((t) => { const mine = t.b === fade; g.font = (mine ? "700" : "500") + " 10px " + COL.mono; g.fillStyle = mine ? COL.traded : COL.rules;
    g.fillText((t.b.name.length > room ? t.b.name.slice(0, room - 1) + "…" : t.b.name) + " " + pct(t.b.ret, 1), w - padR + 8, t.y); });
}

// --- one trade's arithmetic, in the order it happened, and its prices on a ladder ---
function mathStrip(box, a) {
  if (a.stage !== "result" || a.net == null) return;
  const m = el("div", "math"); let i = 0;
  const t = (label, value, cls) => { const d = el("div", "t " + (cls || "")); d.style.animationDelay = (i++ * 70) + "ms"; d.appendChild(el("small", null, label)); d.appendChild(el("b", null, value)); m.appendChild(d); };
  const op = (s) => m.appendChild(el("span", "op", s)), tone = (v) => v > 0 ? "up" : "down";
  if (a.entry != null && a.cover != null) { t("short at", px(a.entry)); op("→"); t("covered at", px(a.cover)); op("="); }
  if (a.gross != null) {
    t("before costs", pct(a.gross, 2), tone(a.gross));
    if (a.cost_rt != null) { op("−"); t("costs, both ways", (a.cost_rt * 100).toFixed(2) + "%");
      const other = a.gross - a.cost_rt - a.net; if (Math.abs(other) > 5e-5) { op("−"); t(Math.abs(other - 0.005) < 1e-4 ? "assumed borrow charge" : "other recorded charge", (other * 100).toFixed(2) + "%"); } }
    op("=");
  }
  t("after costs", pct(a.net, 2), "end " + tone(a.net));
  if (a.weight != null) { op("×"); t("size, share of book", (a.weight * 100).toFixed(2) + "%"); op("="); t("effect on the book", pct(a.net * a.weight, 3), "end " + tone(a.net)); }
  box.appendChild(m);
}
function ladder(box, a) {
  if (!(a.entry > 0) || (a.stage !== "result" && a.stage !== "traded")) return;
  const lv = [["entry", a.entry, "short " + px(a.entry)]];
  if (DATA.stop > 0) lv.push(["stop", a.entry * (1 + DATA.stop), "stop " + px(a.entry * (1 + DATA.stop)) + " (+" + Math.round(DATA.stop * 100) + "%)"]);
  if (a.cover != null) lv.push(["exit " + (a.cover < a.entry ? "up" : "down"), a.cover, "cover " + px(a.cover) + " (" + pct(a.cover / a.entry - 1) + ")"]);
  const hi = Math.max(...lv.map((l) => l[1])), lo = Math.min(...lv.map((l) => l[1])), span = (hi - lo) || 1, y = (v) => 12 + (hi - v) / span * 76;
  const L = el("div", "ladder");
  if (a.cover != null) { const bar = el("i", "move " + (a.cover < a.entry ? "up" : "down")), y0 = y(Math.max(a.entry, a.cover)), y1 = y(Math.min(a.entry, a.cover));
    bar.style.top = y0 + "%"; bar.style.height = Math.max(1, y1 - y0) + "%"; L.appendChild(bar); }
  lv.forEach((l) => { const d = el("div", "lv " + l[0]); d.style.top = y(l[1]) + "%"; d.appendChild(el("span", null, l[2])); L.appendChild(d); });
  box.appendChild(L);
  box.appendChild(el("p", "small", "A short gains when the price falls: a green bar is a cover below the entry, a red bar a cover above it."));
}

// --- booked trades by what the lender's list said at the alert ---
function borrow() {
  const hold = DATA.hold_after || "", by = new Map(); let later = 0, laterHf = 0;
  scoped().forEach((a) => {
    if (hold && a.session > hold) { later++; laterHf += a.cohort === "hf"; return; }
    if (a.stage !== "result") return;
    const e = by.get(a.cohort) || { n: 0, w: 0, sum: 0 }; e.n++; e.w += a.net > 0; e.sum += a.net; by.set(a.cohort, e);
  });
  const rows = ["hf", "lf", "none", "unknown"].filter((k) => by.has(k)).map((k) => { const e = by.get(k), m = e.sum / e.n;
    return { label: COHORT[k] + " · " + e.n + " trades, " + e.w + " won", value: pct(m, 2), size: m, cls: m >= 0 ? "pos" : "neg", vcls: m >= 0 ? "up" : "down" }; });
  bars($("borrow"), rows, null);
  $("borrow-note").textContent = "High fee = " + DATA.hf_fee + "% a year or more. Sessions to " + hold + " only: the sample this split was found in, so an observation, not a confirmation. "
    + (later ? later + " alerts since (" + laterHf + " high fee) are counted here and their results held for the registered read at 60 high-fee alerts." : "No alert has arrived since, so the registered test has not started counting.");
}

function repick() {                         // the marker always stands on an alert of the selection
  const rows = scoped(); if (rows.some((a) => a.id === state.pick)) return;
  const booked = rows.filter((a) => a.stage === "result"), last = booked[booked.length - 1] || rows[rows.length - 1];
  state.pick = last ? last.id : null;
}
function draw() { repick(); strip(); pipe(); hero(); fieldBuild(); reasons(); exits(); borrow(); pills(); log(); detail(); }
function boot() {
  sgtTheme(); readColours();
  new MutationObserver(readColours).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  sgtStamp($("generated"), "built ", new Date(Date.parse(DATA.generated)).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", hour: "numeric", minute: "2-digit" }) + " ET", DATA.generated);
  const base = /\/desk\/?$/.test(location.pathname) ? location.pathname.replace(/\/desk\/?$/, "") : null;
  if (base != null) { $("nav-tape").href = base + "/"; $("nav-books").href = base + "/books"; $("nav-lab").href = base + "/lab"; }
  else { ["nav-tape", "nav-books", "nav-lab"].forEach((id) => { $(id).hidden = true; }); }
  if ((DATA.errors || []).length) { $("problems").hidden = false; DATA.errors.forEach((e) => $("problem-list").appendChild(el("li", null, e))); }
  $("all-days").addEventListener("click", (e) => { e.preventDefault(); state.day = state.stage = state.reason = null; draw(); });
  feed(); books(); fieldWire(); draw();
  addEventListener("resize", curves);
  let last = performance.now();
  const tick = (now) => { const dt = Math.min(0.05, (now - last) / 1000); last = now; if (!document.hidden) { if (!CALM) flowFrame(dt); fieldFrame(dt, now); } requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}
boot();
