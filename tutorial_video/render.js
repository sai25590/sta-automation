// node render.js <workdir> [--stills] [--from N --to N]: renders frames of the tutorial.
// workdir holds pass (the passcode), timing.json (from voice.py) and textbook/ (page pictures).
const { chromium } = require("playwright"), http = require("http"), fs = require("fs"), path = require("path");
const [work, ...o] = process.argv.slice(2), opt = n => o.includes(n) ? o[o.indexOf(n) + 1] : null;
const DOCS = path.join(__dirname, "../docs"), FPS = 30;
const segs = JSON.parse(fs.readFileSync(path.join(work, "timing.json")));
const S = Object.fromEntries(segs.map(s => [s.id, s])), total = segs.at(-1).end, N = Math.round(total * FPS);
const stills = o.includes("--stills"), from = +(opt("--from") ?? 0), to = Math.min(N, +(opt("--to") ?? N));
const pass = fs.readFileSync(path.join(work, "pass"), "utf8").trim();
const types = { html: "text/html", js: "text/javascript", css: "text/css", json: "application/json", webp: "image/webp", jpg: "image/jpeg" };
const server = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split("?")[0]);
  const f = u.startsWith("/_stage/") ? path.join(__dirname, u.slice(8)) : path.join(DOCS, u.endsWith("/") ? u + "index.html" : u);
  fs.readFile(f, (e, b) => { r.writeHead(e ? 404 : 200, { "content-type": types[f.split(".").pop()] || "application/octet-stream" }); r.end(b); });
});

// at(segment, words, offset, action): run the action when those words are spoken ("" = start of the
// segment, null = end of its speech), plus an offset in seconds. Actions run in the page with (api, t, arg).
const T = [];
function when(seg, words) {
  const s = S[seg]; if (!s) throw Error(seg);
  if (words === "") return s.start; if (words === null) return s.speechEnd;
  const c = s.captions.find(c => c.line.includes(words)); if (!c) throw Error(`"${words}" isn't in ${seg}`);
  return c.t + (c.end - c.t) * c.line.indexOf(words) / c.line.length;
}
const at = (seg, words, dt, fn, arg) => T.push({ t: when(seg, words) + dt, fn, arg });
at("intro", null, -.1, (a, t) => { a.hide(t, "#intro", .35); a.show(t + .3, "#desk", .5); });
at("unlock", "", 0, (a, t) => { a.show(t, "#cursor"); a.cam(t, 1.35, 640, 360); a.cursor(t, "#pass", .9); });
at("unlock", "type", -.1, (a, t) => a.press(t));
for (let i = 1; i <= 8; i++) at("unlock", "type", .1 + i * .13, (a, t, n) => { el("#pass").value = "•".repeat(n); }, i);
at("unlock", "Leave", 0, (a, t) => a.cursor(t, { sel: ".check", fx: .1 }));
at("unlock", "device", 0, (a, t) => a.cursor(t, "#lockForm button", .6));
at("unlock", null, 0, (a, t) => { el("#pass").value = window.pass; a.press(t, "#lockForm button"); a.cam(t + .2, 1.3, 492, 0); });
at("week", "Choose", -.1, (a, t) => a.cursor(t, '#grades [data-g="g2"]', .7));
at("week", "at the top", 0, (a, t) => a.press(t, '#grades [data-g="g2"]'));
at("week", "It opens", 0, (a, t) => { a.cam(t, 1.3, 492, 200); a.ring(t + .2, ".titleblock"); });
at("week", "To see", 0, (a, t) => { a.ring(t, null); a.cam(t, 1, 640, 360); a.cursor(t, "#next"); });
at("week", "arrows", .1, (a, t) => a.press(t, "#next"));
at("week", "tap", -.2, (a, t) => a.cursor(t, ".chip.next", .6));
at("week", "date", .1, (a, t) => { a.press(t, ".chip.next"); a.cam(t + .3, 1.7, 720, 0); });
at("week", "blue", -.3, (a, t) => { a.ring(t, '#strip [data-i="13"]'); a.cursor(t, { x: 1500, y: 640 }); });
at("week", "red", -.2, (a, t) => a.ring(t, '#strip [data-i="15"]'));
at("check", "", 0, (a, t) => { a.ring(t, null); a.scrollTo(t, "#gradeCard", 150); a.cam(t, 1.5, 430, 382); a.cursor(t, { x: 1500, y: 800 }); });
at("check", "Check", 0, (a, t) => a.ring(t, "#gradeCard"));
at("check", "Teach", -.8, (a, t) => { a.ring(t, null); a.scrollTo(t, "#teachCard", 150, .9); });
at("check", "Teach", .15, (a, t) => { a.ring(t, "#teachCard"); a.cursor(t + .6, "#teachCard li:nth-child(1) input", .7); });
at("check", "Tick", .1, (a, t) => a.press(t, "#teachCard li:nth-child(1) input"));
at("check", "Tick", .6, (a, t) => a.cursor(t, "#teachCard li:nth-child(2) input", .5));
at("check", "Tick", 1.3, (a, t) => a.press(t, "#teachCard li:nth-child(2) input"));
at("assign", "", -.2, (a, t) => { a.ring(t, null); a.scrollTo(t, "#assignCard", 150, .9); });
at("assign", "", .8, (a, t) => { a.ring(t, "#assignCard"); a.cursor(t + .3, "#shareHw", .7); });
at("assign", "Share", .1, (a, t) => { a.press(t, "#shareHw"); a.ring(t, null); a.cam(t, 1.5, 430, 400, .4); });
at("assign", "send", .1, (a, t) => { const m = $("#msg"), b = document.createElement("b"); m.textContent = window.shared; b.textContent = "Message to parents"; m.prepend(b); a.show(t, "#msg"); });
at("assign", "or Copy", -.2, (a, t) => { a.hide(t, "#msg", .35); a.cursor(t, "#copyHw", .4); });
at("assign", "Copy", .1, (a, t) => a.press(t, "#copyHw"));
at("pages", "", -.3, (a, t) => { a.scrollTo(t, "#videoCard", 150, 1); a.cam(t, 1.5, 1010, 382, 1); a.cursor(t, { x: 1640, y: 800 }); });
at("pages", "week's", 0, (a, t) => a.ring(t, "#videoCard"));
at("pages", "Below", 0, (a, t) => a.ring(t, "#bookCard"));
at("pages", "Then come", -.4, (a, t) => { a.ring(t, null); a.scrollTo(t, "#hbCard", 200, .8); });
at("pages", "Then come", .5, (a, t) => { a.ring(t, "#hbCard"); a.cursor(t + .5, "#hbCard .thumb", .7); });
at("pages", "Tap", .2, (a, t) => { a.press(t, "#hbCard .thumb"); a.ring(t, null); a.cam(t, 1, 640, 360, .4); });
at("pages", "Tap", .9, (a, t) => a.cam(t, 1.5, 640, 310, .9));
at("pages", null, .1, (a, t) => { a.cam(t, 1, 640, 360, .5); a.cursor(t, "#vClose", .5); });
at("pages", null, .65, (a, t) => { a.press(t, "#vClose"); a.scrollTo(t, 0, 0, .01); });
at("tests", "", 0, (a, t) => a.cursor(t, '#strip [data-i="13"]', .5));
at("tests", "", .6, (a, t) => a.press(t, '#strip [data-i="13"]'));
at("tests", "", 1, (a, t) => { a.scrollTo(t, "#testCards article", 150, .8); a.cam(t, 1.5, 1010, 382); });
at("tests", "model", 0, (a, t) => a.ring(t, "#testCards article"));
at("tests", "ready", -.2, (a, t) => a.cursor(t, "#testCards .btns a", .6));
at("tests", "print", -.1, (a, t) => a.cursor(t, "#testCards .btns a:nth-child(2)", .4));
at("tests", "The class after", -.2, (a, t) => { a.ring(t, null); a.cam(t, 1, 640, 360, .6); a.cursor(t, '#strip [data-i="16"]', .6); });
at("tests", "The class after", .5, (a, t) => a.press(t, '#strip [data-i="16"]'));
at("tests", "The class after", .9, (a, t) => { a.cam(t, 1.5, 1010, 382); a.cursor(t, { x: 1640, y: 800 }); a.ring(t + .5, "#testCards .makeup"); });
at("search", "", 0, (a, t) => { a.ring(t, null); a.cam(t, 1, 640, 360, .7); a.cursor(t, "#openSearch", .8); });
at("search", "slash", 0, (a, t) => { a.press(t, "#openSearch"); a.cam(t, 1.35, 640, 250); a.cursor(t + .2, { x: 1560, y: 830 }); });
const type = (words, qs) => qs.forEach((q, i) => at("search", words, i * .07 - .1, (a, t, q) => { const w = app.contentWindow, p = el("#pq"); p.value = q; p.dispatchEvent(new w.Event("input")); }, q));
type("week", ["w", "we", "wee", "week", "week 2", "week 20"]); type("month", ["j", "ja", "jan"]); type("page", ["p", "p 5", "p 52"]);
type("animals", [..."animals"].map((_, i, x) => x.slice(0, i + 1).join("")));
at("phone", "", -.2, (a, t) => { a.hide(t, "#desk", .35); a.hide(t, "#cursor", .3); a.show(t + .3, "#phone"); a.show(t + .3, "#phoneText"); });
const swipe = (words, dt) => {
  at("phone", words, dt, (a, t) => window.swipe(t));
  at("phone", words, dt + .5, () => { const w = mob.contentWindow, m = w.document.querySelector("#main");
    const ev = (n, x) => { const q = [new w.Touch({ identifier: 1, target: m, clientX: x, clientY: 400 })]; m.dispatchEvent(new w.TouchEvent(n, { touches: n === "touchstart" ? q : [], changedTouches: q, bubbles: true })); };
    ev("touchstart", 320); ev("touchend", 70); });
};
swipe("swipe", -.2); swipe(null, -.5);
at("end", "", 0, (a, t) => { a.hide(t, "#phone", .4); a.hide(t, "#phoneText", .4); a.show(t + .4, "#end", .6); });
T.sort((a, b) => a.t - b.t);

function caption(t) {
  const s = segs.find(s => t >= s.start - .1 && t < s.end - .1); if (!s) return { step: "", line: "" };
  const line = (s.captions.findLast(c => t >= c.t - .1) || s.captions[0]).line;
  return { step: s.step, line };
}

(async () => {
  await new Promise(r => server.listen(0, r));
  const root = `http://localhost:${server.address().port}`;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, colorScheme: "light", ...(process.env.HTTPS_PROXY ? { proxy: { server: process.env.HTTPS_PROXY, bypass: "localhost" } } : {}) });
  await ctx.route(/catamilacademy\.org\/.*\/files\/(mobile|thumb)\/(\d+)\.jpg/, r => {
    const f = path.join(work, "textbook", r.request().url().match(/files\/(.*)$/)[1].replace("/", "-"));
    return fs.existsSync(f) ? r.fulfill({ path: f, contentType: "image/jpeg" }) : r.abort();
  });
  // Phones and Chrome or Edge on Windows have a share sheet, so the app shows Share there; this browser has none.
  await ctx.addInitScript(() => { navigator.share = async d => { top.shared = d.text; }; });
  const page = await ctx.newPage();
  page.on("pageerror", e => console.error("PAGE", e.message));
  await page.clock.install({ time: new Date("2026-12-28T10:00:00") });
  await page.goto(root + "/_stage/stage.html", { waitUntil: "networkidle" });
  await page.clock.pauseAt(new Date("2026-12-28T11:00:00"));
  const load = async (sel) => {
    await page.evaluate(([s, u]) => new Promise(r => { const f = document.querySelector(s); f.onload = r; f.src = u; }), [sel, root + "/"]);
    for (let n = 0; n < 60; n++) {   // poll from here: the page's own clock is paused
      if (await page.evaluate(s => { const d = document.querySelector(s).contentDocument, q = x => d.querySelector(x); return !q("#lock").hidden || !!q("#wkTitle").textContent; }, sel)) break;
      await page.waitForTimeout(100);
    }
    await page.waitForTimeout(500);
    await page.evaluate(s => tame(document.querySelector(s)), sel);
  };
  await load("#app");
  await page.evaluate(p => { window.pass = p; document.querySelector("#desk").style.opacity = 0;
    window.swipe = t => { const e = document.querySelector("#touch"); tw.push({ t, d: .55, fn: k => { e.style.opacity = k < .9 ? 1 : (1 - k) * 10; e.style.transform = `translate(${1360 - 280 * k}px,560px)`; } }); }; }, pass);
  const settle = async () => {
    await page.waitForTimeout(120);
    await page.waitForLoadState("networkidle", { timeout: 1500 }).catch(() => {});
    await page.evaluate(() => Promise.all([app, mob].flatMap(f => [...(f.contentDocument?.images || [])]).filter(i => i.src && i.getBoundingClientRect().top < 900 && !i.complete).map(i => Promise.race([i.decode().catch(() => {}), 0]))));
  };
  let mobReady = false, j = 0;
  const marks = new Set(stills ? segs.flatMap(s => [.25, .5, .75, .97].map(f => Math.round((s.start + f * (s.speechEnd - s.start)) * FPS))) : []);
  fs.mkdirSync(path.join(work, "frames"), { recursive: true });
  const t0 = Date.now();
  for (let i = 0; i < to; i++) {
    const t = i / FPS; let acted = false;
    if (!mobReady && t > S.search.start) { mobReady = true; await load("#mob"); }
    while (j < T.length && T[j].t <= t) {
      const x = T[j++]; acted = true;
      await page.evaluate(`(${x.fn})(api, ${t}, ${JSON.stringify(x.arg ?? null)})`).catch(e => console.error("ACTION", t.toFixed(2), x.fn.toString().slice(0, 90), e.message.split("\n")[0]));
      await settle();
      if (x.fn.toString().includes("window.pass")) await page.waitForTimeout(2500);
    }
    const shoot = i >= from && (!stills || marks.has(i));
    if (i % 3 === 0) await page.clock.runFor(100);
    // skip most frames that aren't kept; still draw those around actions, which read the current state
    if (!shoot && !acted && i % 10 && (stills || i < from - 30) && !(T[j] && T[j].t <= (i + 1) / FPS)) continue;
    await page.evaluate(([t, c]) => frame(t, c), [t, caption(t)]);
    if (shoot) await page.screenshot({ path: path.join(work, "frames", `${String(i).padStart(5, "0")}.jpg`), type: "jpeg", quality: 96 });
  }
  console.log(`frames ${from}-${to} of ${N} in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  await browser.close(); server.close();
})();
