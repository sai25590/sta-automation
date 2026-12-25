// Plays the tutorial one frame at a time: frame(t) draws the stage at t seconds. render.js calls it.
const $ = s => document.querySelector(s), app = $("#app"), mob = $("#mob");
const DX = 192, DY = 28, K = 1536 / 1280;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = x => { x = clamp(x); return x < .5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2; };
const mix = (a, b, x) => a + (b - a) * x;
const el = s => app.contentDocument?.querySelector(s);

// Smooth scrolling and focus() run on real time or move the page: replace them with values frame() controls.
const glide = new Map();
function tame(f) {
  const w = f.contentWindow;
  w.scrollTo = () => {};
  w.HTMLElement.prototype.focus = (o => function () { o.call(this, { preventScroll: true }); })(w.HTMLElement.prototype.focus);
  w.Element.prototype.scrollIntoView = function () {
    const box = this.closest(".strip,.vthumbs"); if (!box) return;
    const r = this.getBoundingClientRect(), b = box.getBoundingClientRect();
    box.style.scrollSnapType = "none";
    const to = box.scrollLeft + r.left + r.width / 2 - b.left - b.width / 2;
    glide.set(box, { x: box.scrollLeft, to: Math.max(0, Math.min(box.scrollWidth - box.clientWidth, to)) });
  };
  w.navigator.clipboard.writeText = async t => { window.copied = t; };
}

// State the timeline moves between: camera (zoom z at page point x,y), page scroll, cursor target, ring target
const st = { cam: { z: 1, x: 640, y: 360 }, scroll: 0, cur: { x: 1500, y: 800 }, ring: null };
let tw = [];
const tween = (t, d, fn) => tw.push({ t, d, fn });
const api = {
  cam(t, z, x, y, d = .9) { const a = { ...st.cam }; tween(t, d, k => { st.cam = { z: mix(a.z, z, k), x: mix(a.x, x, k), y: mix(a.y, y, k) }; }); },
  scrollTo(t, sel, off = 130, d = 1) {
    const w = app.contentWindow, a = w.scrollY, r = typeof sel === "number" ? sel : el(sel).getBoundingClientRect().top + a - off;
    tween(t, d, k => w.scroll({ top: mix(a, r, k), behavior: "instant" }));
  },
  cursor(t, sel, d = .7) { const a = pos(st.cur); const to = typeof sel === "string" ? { sel } : sel;
    tween(t, d, k => { const b = pos(to); st.cur = k >= 1 ? to : { x: mix(a.x, b.x, k), y: mix(a.y, b.y, k) }; }); },
  ring(t, sel) { st.ring = sel && { sel, t }; },
  show(t, sel, d = .5) { tween(t, d, k => { $(sel).style.opacity = k; }); },
  hide(t, sel, d = .5) { tween(t, d, k => { $(sel).style.opacity = 1 - k; }); },
  press(t, sel) { st.click = t; if (sel) el(sel).click(); },
};
function toStage(x, y) {
  const c = view(); return { x: DX + (x * c.z + c.tx) * K, y: DY + (y * c.z + c.ty) * K };
}
function view() {   // keep the zoomed page inside the frame
  const { z, x, y } = st.cam;
  return { z, tx: clamp(640 - x * z, 1280 - 1280 * z, 0), ty: clamp(360 - y * z, 720 - 720 * z, 0) };
}
function pos(c) {
  if (!c.sel) return c;
  const r = el(c.sel)?.getBoundingClientRect();
  if (!r?.width) return pos.last || { x: 960, y: 500 };   // gone or hidden: stay put
  return pos.last = toStage(r.left + r.width * (c.fx ?? .5), r.top + r.height * (c.fy ?? .55));
}
const seen = new WeakMap();
function animations(doc, t) {
  for (const a of doc?.getAnimations?.() || []) {
    if (!seen.has(a)) { seen.set(a, t); a.pause(); }
    const ms = (t - seen.get(a)) * 1000, end = a.effect.getComputedTiming().endTime;
    if (ms >= end) a.finish(); else a.currentTime = ms;
  }
}
let last = 0;
function frame(t, cap) {
  const run = tw; tw = [];
  for (const x of run) { x.fn(ease((t - x.t) / x.d)); if (t < x.t + x.d) tw.push(x); }
  const dt = t - last; last = t;
  for (const [b, g] of glide) {   // exponential easing, the same whatever the frame spacing
    g.x = g.to + (g.x - g.to) * Math.exp(-7 * dt); if (Math.abs(g.to - g.x) < .5) { g.x = g.to; glide.delete(b); }
    b.scrollLeft = g.x;
  }
  const c = view();
  $("#cam").style.transform = `scale(${K}) translate(${c.tx}px,${c.ty}px) scale(${c.z})`;
  const p = pos(st.cur), k = (t - (st.click ?? -9)) / .45;
  $("#cursor").style.transform = `translate(${p.x - 7}px,${p.y - 4}px) scale(${k > 0 && k < .5 ? .85 : 1})`;
  $("#ripple").style.transform = `translate(${p.x - 40}px,${p.y - 40}px) scale(${.3 + clamp(k)})`;
  $("#ripple").style.opacity = k >= 0 && k < 1 ? 1 - k : 0;
  const ring = $("#ring"), e = st.ring && el(st.ring.sel);
  if (e) {
    const r = e.getBoundingClientRect(), a = toStage(r.left - 5, r.top - 5), b = toStage(r.right + 5, r.bottom + 5);
    const L = DX + 4, T = DY + 4, R = DX + 1532, B = DY + 860;
    const x0 = clamp(a.x, L, R), y0 = clamp(a.y, T, B), x1 = clamp(b.x, L, R), y1 = clamp(b.y, T, B);
    Object.assign(ring.style, { left: x0 + "px", top: y0 + "px", width: x1 - x0 + "px", height: y1 - y0 + "px", opacity: ease((t - st.ring.t) / .35) });
  } else ring.style.opacity = 0;
  $("#step").textContent = cap.step; $("#line").textContent = cap.line;
  for (const d of [document, app.contentDocument, mob.contentDocument]) animations(d, t);
}
