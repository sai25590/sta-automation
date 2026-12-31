/* Tamil class prep: one week per screen, for each grade.
   Data built by video_index/prep_build.py. Everything from the handbook is AES-GCM encrypted
   with a key derived from the teachers' passcode (PBKDF2-SHA256), decrypted here with WebCrypto. */
{
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} },
};
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const toB64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)));

const S = { meta: null, key: null, grades: {}, gid: null, wi: 0, imgs: new Map() };
const TODAY = (d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`)(new Date());

/* ---------------- crypto ---------------- */
async function deriveKey(pass) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pass), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: b64(S.meta.salt), iterations: S.meta.iterations },
    base, { name: "AES-GCM", length: 256 }, true, ["decrypt"]);
}
async function decrypt(buf, key = S.key) {
  const b = new Uint8Array(buf);
  return crypto.subtle.decrypt({ name: "AES-GCM", iv: b.slice(0, 12) }, key, b.slice(12));
}
async function keyWorks(key) {
  try { return new TextDecoder().decode(await decrypt(b64(S.meta.check), key)) === "sta-prep-ok"; }
  catch { return false; }
}
const keySlot = () => "prep:key:" + S.meta.salt;

async function fetchBin(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(path + " " + r.status);
  return decrypt(await r.arrayBuffer());
}
async function loadGrade(gid) {
  if (!S.grades[gid]) S.grades[gid] = JSON.parse(new TextDecoder().decode(await fetchBin(`data/${gid}.bin`)));
  return S.grades[gid];
}
function hbImage(gid, n) {
  const k = gid + ":" + n;
  if (!S.imgs.has(k)) S.imgs.set(k, fetchBin(`data/${gid}/p${n}.bin`)
    .then(buf => URL.createObjectURL(new Blob([buf], { type: "image/webp" }))));
  return S.imgs.get(k);
}

/* ---------------- helpers ---------------- */
const G = () => S.grades[S.gid];
const W = () => G().weeks[S.wi];
const nextIdx = g => g.weeks.findIndex(w => w.iso && w.iso >= TODAY);
function longDate(iso) {
  if (!iso) return "Date not on the school calendar";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" });
}
function ranges(nums) {
  const s = [...new Set(nums)].sort((a, b) => a - b), out = [];
  for (let i = 0; i < s.length; i++) {
    let j = i; while (j + 1 < s.length && s[j + 1] === s[j] + 1) j++;
    out.push(j > i ? `${s[i]}–${s[j]}` : `${s[i]}`); i = j;
  }
  return out.join(", ");
}
// Textbook pages are keys "book:page" (a grade can have several books, e.g. Grade 3 Part 1 and Part 2).
const bkey = (b, p) => `${b}:${p}`;
const unkey = k => k.split(":").map(Number);
const tbUrl = (k, thumb) => { const [b, p] = unkey(k); return `${G().books[b].base}/files/${thumb ? "thumb" : "mobile"}/${p}.jpg`; };
const tocOf = k => { const [b, p] = unkey(k); return G().books[b]?.toc.find(t => t.page === p); };
const printedOf = k => tocOf(k)?.printed || 0;
const partOf = k => G().books.length > 1 ? G().books[unkey(k)[0]].short + " " : "";
const pageLabel = k => `${partOf(k)}p. ${printedOf(k) || "–"}`;
const tbKeys = w => w.tb.map(x => bkey(x.b, x.p));
function pagesLabel(keys) {   // "p. 23–25" or "Part 1 p. 4, Part 2 p. 10"
  const by = new Map();
  keys.forEach(k => { const b = unkey(k)[0], n = printedOf(k); if (n) { if (!by.has(b)) by.set(b, []); by.get(b).push(n); } });
  if (!by.size) return keys.length + " pages";
  return [...by].map(([b, ns]) => `${G().books.length > 1 ? G().books[b].short + " " : ""}p. ${ranges(ns)}`).join(" · ");
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, 2200);
}
function videoParts(title) {   // "Grade2-Animals-Session 3-Vanakkam (Segment 1)"
  const m = title.match(/^[^-]+-(.+?)-Session\s*(\d+)\s*-\s*(.+?)\s*\(Segment\s*(\d+)\)/);
  return m ? { theme: m[1], line: `Session ${m[2]} · Segment ${m[4]} · ${m[3]}` } : { theme: title, line: "" };
}

/* ---------------- routing ---------------- */
function setHash() { history.replaceState(null, "", `#${S.gid}-w${W().week}`); }
function readHash() {
  const m = location.hash.match(/^#(kg|g\d+)(?:-(w|p)(\d+))?$/);
  return m ? { gid: m[1], kind: m[2], n: m[3] && +m[3] } : null;
}

/* ---------------- rendering ---------------- */
function renderGrades() {
  $("#grades").innerHTML = S.meta.grades.map(g =>
    `<button role="tab" data-g="${g.id}" aria-selected="${g.id === S.gid}" ${g.ready ? "" : "disabled title='Coming soon'"}>${esc(g.short)}</button>`).join("");
}

// Monthly tests (Grade 2 and up): t = {n, week, from, project, title, written, oral, total, paper: {pdf, pages}}
// A test shows from t.from to its week, and once more the class after: the only make-up day
// for a student who missed it (with a different paper). The final test has no make-up class.
const testName = t => t.final ? "Final exam" : t.project ? `Test ${t.n} · Project ${t.project}` : `Test ${t.n}`;
const testsFor = w => (G().tests || []).filter(t => w.week >= t.from && w.week <= t.week + (t.final ? 0 : 1));
const isMakeup = (t, w) => w.week === t.week + 1;
function whenText(t, w) {
  const d = t.week - w.week;
  return d < 0 ? "make-up today" : d === 0 ? (t.project ? "due today" : "today") : d === 1 ? "next week" : `in ${d} weeks`;
}
function renderStrip() {
  const g = G(), nx = nextIdx(g);
  $("#strip").innerHTML = g.weeks.map((w, i) => `<button class="chip ${w.online ? "online" : ""} ${w.test ? "test" : ""}
      ${i === S.wi ? "cur" : ""} ${i === nx ? "next" : ""} ${w.iso && w.iso < TODAY ? "past" : ""}" data-i="${i}"
      title="Week ${w.week}${w.date ? " · " + w.date : ""}${w.online ? " · Online" : ""}${w.test ? " · " + (w.test.final ? "Final exam" : "Test " + w.test.n) : ""}">
      <b>${w.week}</b><small>${esc(w.date || "–")}</small><i></i>${w.test ? `<em class="tb">${w.test.final ? "F" : w.test.project ? "P" + w.test.project : "T" + w.test.n}</em>` : ""}</button>`).join("");
  const cur = $("#strip .cur");
  cur?.scrollIntoView({ inline: "center", block: "nearest", behavior: "smooth" });
}

// Conversation topics (Grade 3): the handbook lists sample topics but ties none to a week, so the teacher
// picks one. The pick is kept on this device and goes into the homework message.
const topicSlot = w => `prep:${S.gid}:${w.week}:topic`;
const topicOf = w => (G().topics || [])[store.get(topicSlot(w)) - 1];   // saved as the handbook's number, from 1
const isConversation = it => /^conversation/i.test(it.title);
const topicItem = w => G().topics?.length ? (w.ai?.homework || []).findIndex(isConversation) : -1;
const topicText = t => `<span class="t" lang="ta">${esc(t.ta)}</span><span class="d">${esc(t.en)}</span>`;
function topicPicker(w) {
  const cur = topicOf(w), used = new Map();
  G().weeks.forEach(x => { const t = x !== w && topicItem(x) >= 0 && topicOf(x); if (t) used.set(t, [...(used.get(t) || []), x.week]); });
  return `<div class="topic">${cur ? `<div class="picked"><b>Topic</b>${topicText(cur)}</div>` : ""}
    <details><summary class="btn small">${cur ? "Change topic" : "Choose a topic"}</summary>
      <p class="d">Sample topics from the handbook. Your choice is added to the homework message and saved on this device only.</p>
      <ol>${G().topics.map((t, i) => `<li><button data-topic="${i + 1}" aria-pressed="${t === cur}">
        <span class="n">${i + 1}</span><span><b>${esc(t.en)}</b><span class="t" lang="ta">${esc(t.ta)}</span>${used.has(t) ? `<em>Used in week ${used.get(t).join(", ")}</em>` : ""}</span></button></li>`).join("")}</ol>
    </details>${cur ? `<button class="btn small ghost" data-topic="">Remove</button>` : ""}</div>`;
}

function itemsHtml(list, slot, checks = true, extra = () => "") {
  return `<ul class="items">${list.map((it, i) => {
    const done = checks && store.get(`${slot}:${i}`) === "1";
    return `<li class="${done ? "done" : ""}">
      ${checks ? `<input type="checkbox" data-slot="${slot}:${i}" ${done ? "checked" : ""} aria-label="Done: ${esc(it.title)}">` : `<span class="muted">${i + 1}.</span>`}
      <div><b>${esc(it.title)}</b><span class="d">${esc(it.details)}</span>${it.tamil ? `<span class="t" lang="ta">${esc(it.tamil)}</span>` : ""}${extra(i)}</div></li>`;
  }).join("")}</ul>`;
}
function progressHtml(list, slot) {
  const n = list.filter((_, i) => store.get(`${slot}:${i}`) === "1").length;
  return `<div class="progress" aria-label="${n} of ${list.length} done"><span style="width:${list.length ? 100 * n / list.length : 0}%"></span></div>`;
}
const noAi = `<p class="muted">The checklist for this week isn't ready yet. Open the handbook pages on the right.</p>`;

function renderAssign() {
  const w = W(), nextW = G().weeks[S.wi + 1];
  $("#assignCard").innerHTML = `<div class="hrow"><h2>Assign <span class="muted">${nextW ? `homework for ${nextW.date ? "next class, " + esc(nextW.date) : "next class"}` : "homework"}</span></h2>
      ${w.ai?.homework.length ? `<span class="btns">${CAN_SHARE ? `<button class="btn small primary" id="shareHw">${SHARE_ICON}Share</button>` : ""}<button class="btn small" id="copyHw">Copy${CAN_SHARE ? "" : " message"}</button></span>` : ""}</div>` +
    (!w.ai ? noAi : w.ai.homework.length ? itemsHtml(w.ai.homework, "", false, i => i === topicItem(w) ? topicPicker(w) : "")
      : `<p class="muted">No homework: ${nextW ? "nothing new this week" : "this is the last class of the year"}.</p>`);
}

function render() {
  const g = G(), w = W(), nx = nextIdx(g), prev = g.weeks[S.wi - 1];
  setHash();
  renderGrades(); renderStrip();
  document.title = `Week ${w.week} · ${g.short} · Class prep · Seattle Tamil Academy`;

  $("#wkTitle").textContent = `Week ${w.week}`;
  $("#wkDate").textContent = longDate(w.iso);
  $("#wkTags").innerHTML = [
    S.wi === nx ? `<span class="tag next">Next class</span>` : "",
    w.iso ? (w.online ? `<span class="tag online">Online class</span>` : `<span class="tag inperson">In person</span>`) : "",
    w.test ? `<span class="tag test">${w.test.final ? "Final exam today" : w.test.project ? `Test ${w.test.n} · Project ${w.test.project} due` : `Test ${w.test.n} today`}</span>` : "",
    ...testsFor(w).filter(t => isMakeup(t, w)).map(t => `<span class="tag makeup">${esc(testName(t))} make-up</span>`),
  ].join("");
  $("#prev").disabled = $("#bPrev").disabled = S.wi === 0;
  $("#next").disabled = $("#bNext").disabled = S.wi === g.weeks.length - 1;
  $("#bWeek").textContent = `Week ${w.week}${w.date ? " · " + w.date : ""}`;

  // At a glance
  const facts = [];
  if (w.lessons.length) facts.push(`<span class="fact">Lessons ${ranges(w.lessons)}</span>`);
  if (w.tb.length) facts.push(`<button class="fact" data-open="book">Textbook ${pagesLabel(tbKeys(w))}</button>`);
  const tws = testsFor(w);
  tws.forEach((t, i) => facts.push(`<button class="fact testfact" data-open="paper" data-t="${i}">${esc(testName(t))} ${whenText(t, w)}</button>`));
  if (w.videos.length) facts.push(`<span class="fact">${w.videos.length} video${w.videos.length > 1 ? "s" : ""}</span>`);
  facts.push(`<button class="fact" data-open="hb">Handbook p. ${ranges(w.hb)}</button>`);
  $("#glance").innerHTML = `<p>${esc(w.ai?.summary || "Everything for this week's class: the handbook pages, the textbook pages they mention and the conversation videos.")}</p>
    <div class="facts">${facts.join("")}</div>`;

  // Teach
  const tslot = `prep:${S.gid}:${w.week}:teach`;
  $("#teachCard").innerHTML = `<h2>Teach <span class="muted">this week's classwork</span></h2>` +
    (w.ai ? progressHtml(w.ai.classwork, tslot) + itemsHtml(w.ai.classwork, tslot) : noAi);

  // Grade (last week's homework, due at this class)
  const gslot = `prep:${S.gid}:${w.week}:grade`;
  $("#gradeCard").innerHTML = `<h2>Check <span class="muted">homework due today</span></h2>` + (!prev
    ? `<p class="muted">Week 1: no homework is due yet.</p>`
    : `<p class="sub">From week ${prev.week}${prev.date ? " (" + esc(prev.date) + ")" : ""}.</p>` +
      (prev.ai ? progressHtml(prev.ai.homework, gslot) + itemsHtml(prev.ai.homework, gslot, true,
        i => i === topicItem(prev) && topicOf(prev) ? `<div class="topic"><div class="picked"><b>Topic</b>${topicText(topicOf(prev))}</div></div>` : "") : noAi));

  renderAssign();

  // Tests: the model question paper from two weeks before, and the make-up class after
  $("#testCards").innerHTML = tws.map((t, ti) => {
    const paper = t.paper, d = g.weeks.find(x => x.week === t.week), mk = isMakeup(t, w);
    const marks = t.total ? `${t.total} marks` : t.written ? `Written ${t.written} + oral ${t.oral || 0} marks` : "";
    const when = d?.date ? `${t.project ? "Due" : "On"} ${esc(d.date)} (week ${t.week})` : `Week ${t.week}`;
    return `<article class="card testcard${mk ? " makeup" : ""}"><div class="hrow"><h2>${esc(testName(t))} <span class="muted">${whenText(t, w)}</span></h2>
        ${paper ? `<span class="btns"><a class="btn small" href="${paper.pdf}" download>Download</a><a class="btn small" href="${paper.pdf}" target="_blank" rel="noopener">Print</a></span>` : ""}</div>` +
      (mk ? `<p class="note">Students who missed ${esc(testName(t))} last week (${esc(d?.date || "week " + t.week)}) can take it today, with a different question paper. Today is the only make-up day.</p>`
          : `<p class="sub">${[when, t.title ? esc(t.title) : "", marks].filter(Boolean).join(" · ")}</p>`) +
      (paper ? `<div class="thumbs">${paper.pages.map((u, i) => `<button class="thumb" data-paper="${u}" data-t="${ti}">
          <img loading="lazy" src="${u}" alt="Model paper page ${i + 1}"><span>Page ${i + 1}</span></button>`).join("")}</div>`
        : `<p class="muted">The school hasn't posted the model question paper for the ${t.final ? "final exam" : "Test " + t.n} yet.</p>`) + `</article>`;
  }).join("");

  // Videos
  $("#videoCard").innerHTML = `<h2>Conversation videos</h2>` + (w.videos.length
    ? `<p class="sub">Open on Vimeo. The school's settings stop them playing inside other sites.</p><div class="videos">${w.videos.map(v => {
        if (!v.url) return `<div class="video missing"><span class="play"></span><div><b>Not found in the portal</b><small>${esc(v.ref)}</small></div></div>`;
        const p = videoParts(v.title);
        return `<a class="video" href="${esc(v.url)}" target="_blank" rel="noopener"><span class="play"></span>
          <div><b>${esc(p.theme)}</b><small>${esc(p.line)}</small></div></a>`;
      }).join("")}</div>`
    : `<p class="muted">No conversation video this week.</p>`);

  // Textbook
  const books = g.books || [], keys = tbKeys(w);
  $("#bookCard").innerHTML = `<div class="hrow"><h2>Textbook pages</h2><span class="btns">${books.map((b, i) =>
      `<button class="btn small" data-open="bookall" data-b="${i}">Open ${books.length > 1 ? esc(b.short) : "textbook"}</button>`).join("")}</span></div>` +
    (!books.length ? `<p class="muted">The textbook isn't linked for this grade yet.</p>`
      : keys.length ? `<div class="thumbs">${keys.map(k => `<button class="thumb" data-book="${k}">
            <img loading="lazy" src="${tbUrl(k, true)}" alt="Textbook ${pageLabel(k)}"><span>${pageLabel(k)} · ${esc((tocOf(k)?.title || "").split("(")[0])}</span></button>`).join("")}</div>`
      : `<p class="muted">This week doesn't mention textbook pages.</p>`);

  // Handbook
  const hbAll = [...w.hb, ...w.hbExtras];
  $("#hbCard").innerHTML = `<h2>Handbook pages <span class="muted">the original</span></h2>
    <div class="thumbs">${hbAll.map(n => `<button class="thumb" data-hb="${n}"><div class="ph" data-img="${n}"></div>
      <span>${w.hbExtras.includes(n) ? "Printout · " : ""}p. ${n}</span></button>`).join("")}</div>`;
  hbAll.forEach(n => hbImage(S.gid, n).then(url => {
    const ph = document.querySelector(`#hbCard [data-img="${n}"]`);
    if (ph) ph.outerHTML = `<img src="${url}" alt="Handbook page ${n}">`;
  }).catch(() => {}));

  $("#foot").innerHTML = `Checklists are written by Claude from the handbook. When something looks off, the handbook pages are the source.
    Ticks are saved on this device only. Updated ${esc(S.meta.updated)}.`;
}

function go(i) {
  const g = G(); i = Math.max(0, Math.min(g.weeks.length - 1, i));
  if (i === S.wi) return;
  S.wi = i; render(); window.scrollTo({ top: 0, behavior: "smooth" });
}

async function switchGrade(gid, weekNo) {
  const g = await loadGrade(gid);   // load first: the page keeps showing the current grade meanwhile
  S.gid = gid; store.set("prep:grade", gid);
  let i = weekNo ? g.weeks.findIndex(w => w.week === weekNo) : -1;
  if (i < 0) i = nextIdx(g);
  if (i < 0) i = g.weeks.length - 1;
  S.wi = i; render();
}

/* ---------------- copy homework ---------------- */
function homeworkMessage() {
  const g = G(), w = W(), nextW = g.weeks[S.wi + 1];
  const lines = [`${g.short} Tamil homework, week ${w.week}${nextW?.date ? ` (due ${nextW.date})` : ""}:`, ""];
  w.ai.homework.forEach((h, i) => {
    const t = i === topicItem(w) && topicOf(w);
    lines.push(`${i + 1}. ${h.title}: ${h.details}${h.tamil ? `\n   ${h.tamil}` : ""}${t ? `\n   Topic: ${t.en}\n   ${t.ta.replace(/\n/g, "\n   ")}` : ""}`);
  });
  const vids = w.videos.filter(v => v.url);
  if (vids.length) lines.push("", "Video:", ...vids.map(v => `${v.title}: ${v.url}`));
  return lines.join("\n");
}
// Share opens the system share sheet (WhatsApp, Messages...) with the homework message, wherever the
// browser has one: phones, and Chrome or Edge on Windows. Elsewhere there's only Copy.
const CAN_SHARE = !!navigator.share;
const SHARE_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="18" cy="5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m8.2 10.8 7.6-4.4M8.2 13.2l7.6 4.4"/></svg>`;
async function shareText(text) {
  try { await navigator.share({ text }); }
  catch (e) { if (e.name !== "AbortError") copyText(text); }   // cancelled: nothing to do
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const ta = Object.assign(document.createElement("textarea"), { value: text });
    document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  toast("Copied. Paste it into Google Classroom or WhatsApp.");
}

/* ---------------- viewer ---------------- */
const V = { kind: null, list: [], i: 0, zoom: false };
function openViewer(kind, list, start) {
  Object.assign(V, { kind, list, i: Math.max(0, list.indexOf(start)), zoom: false });
  $("#viewer").hidden = false; document.body.style.overflow = "hidden";
  $("#vJump").hidden = $("#vAll").hidden = kind !== "book";
  showPage(); $("#vClose").focus();
}
function closeViewer() { $("#viewer").hidden = true; document.body.style.overflow = ""; }
async function showPage() {
  const p = V.list[V.i], img = $("#vImg");
  $("#vStage").classList.toggle("zoom", V.zoom);
  $("#vPrev").disabled = V.i === 0; $("#vNext").disabled = V.i === V.list.length - 1;
  if (V.kind === "book") {
    const t = tocOf(p);
    $("#vTitle").textContent = `Textbook ${pageLabel(p)}`;
    $("#vSub").textContent = [t?.title, t?.lessons?.length ? "Lesson " + t.lessons.join(", ") : "",
      t?.exercises?.length ? "Exercise " + t.exercises.join(", ") : "", `${V.i + 1} of ${V.list.length}`].filter(Boolean).join(" · ");
    img.src = tbUrl(p); img.alt = `Textbook ${pageLabel(p)}`;
  } else if (V.kind === "paper") {
    const t = V.test;
    $("#vTitle").textContent = `${t ? testName(t) : "Test"} · ${t?.project ? "project brief" : "model paper"}`;
    $("#vSub").textContent = `Page ${V.i + 1} of ${V.list.length}`;
    img.src = p; img.alt = `Model paper page ${V.i + 1}`;
  } else {
    $("#vTitle").textContent = `Handbook page ${p}`;
    $("#vSub").textContent = `Week ${W().week} · ${V.i + 1} of ${V.list.length}`;
    img.removeAttribute("src"); img.alt = `Handbook page ${p}`;
    const url = await hbImage(S.gid, p); if (V.list[V.i] === p) img.src = url;
  }
  const near = V.list.length > 60 ? V.list.slice(Math.max(0, V.i - 20), V.i + 21) : V.list;
  $("#vThumbs").innerHTML = near.map(q => `<button data-q="${q}" class="${q === p ? "on" : ""}">${V.kind === "book"
      ? `<img loading="lazy" src="${tbUrl(q, true)}" alt="">${printedOf(q) || ""}` : V.kind === "paper" ? `p. ${V.list.indexOf(q) + 1}` : `p. ${q}`}</button>`).join("");
  $("#vThumbs .on")?.scrollIntoView({ inline: "center", block: "nearest" });
}
function step(d) { const i = V.i + d; if (i >= 0 && i < V.list.length) { V.i = i; V.zoom = false; showPage(); } }
function wholeBook(b = 0) { return Array.from({ length: G().books[b].pages }, (_, i) => bkey(b, i + 1)); }
function findPrinted(n, prefer = 0) {   // file page key for printed page n, preferring the given book
  const order = [prefer, ...G().books.map((_, i) => i).filter(i => i !== prefer)];
  for (const b of order) { const t = G().books[b].toc.find(x => x.printed === n); if (t) return bkey(b, t.page); }
  return null;
}

/* ---------------- search ---------------- */
const WEEK_WORD = /^(?:w|we|wee|week|weeks|wk|வ|வா|வார|வாரம்)$/;
function parseQuery(raw) {
  const t = raw.trim().toLowerCase().replace(/#/g, " ").split(/\s+/).filter(Boolean), q = { week: null, page: null, lesson: null, words: [] };
  for (let i = 0; i < t.length; i++) {
    let m;
    const nextNum = /^\d{1,3}$/.test(t[i + 1] || "") ? +t[i + 1] : null;
    if ((m = t[i].match(/^(?:weeks?|wk|w|வாரம்)(\d{1,2})$/))) q.week = +m[1];
    else if (WEEK_WORD.test(t[i]) && nextNum != null) { q.week = nextNum; i++; }
    else if ((m = t[i].match(/^(?:p|pg|page|pages)\.?(\d{1,3})$/))) q.page = +m[1];
    else if (/^(?:p|pg|page|pages)\.?$/.test(t[i]) && nextNum != null) { q.page = nextNum; i++; }
    else if ((m = t[i].match(/^(?:l|lesson|lessons|பாடம்)(\d{1,3})$/))) q.lesson = +m[1];
    else if (/^(?:l|lesson|lessons|பாடம்)$/.test(t[i]) && nextNum != null) { q.lesson = nextNum; i++; }
    else if ((m = t[i].match(/^(?:test|tests|தேர்வு|t)(\d)$/))) q.test = +m[1];
    else if (/^(?:test|tests|தேர்வு)$/.test(t[i]) && nextNum != null) { q.test = nextNum; i++; }
    else if (WEEK_WORD.test(t[i]) || /^(p|pg|page|l|lesson)$/.test(t[i])) continue;
    else if (/^\d{1,3}$/.test(t[i]) && t.length === 1) { q.week = +t[i]; q.page = +t[i]; }
    else q.words.push(t[i]);
  }
  return q;
}
function weekHay(w) {
  const a = w.ai;
  return [w.date, w.online ? "online" : "in person", w.test ? (w.test.final ? "final exam test" : `test ${w.test.n}`) + (w.test.project ? ` project ${w.test.project}` : "") : "",
    ...testsFor(w).filter(t => isMakeup(t, w)).map(t => `make-up test ${t.n}`), ...w.videos.map(v => v.title || v.ref),
    a?.summary, ...(a ? [...a.classwork, ...a.homework].flatMap(x => [x.title, x.details, x.tamil]) : [])].join(" ").toLowerCase();
}
function hl(text, words) {
  if (!words.length) return esc(text);
  const re = new RegExp("(" + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
  return String(text).split(re).map((p, i) => i % 2 ? `<mark>${esc(p)}</mark>` : esc(p)).join("");
}
function search(raw) {
  const g = G(), q = parseQuery(raw), out = [];
  if (!raw.trim()) {   // default: next class and nearby weeks
    const nx = Math.max(0, nextIdx(g));
    g.weeks.slice(Math.max(0, nx - 1), nx + 4).forEach(w => out.push(weekResult(w, [])));
    return out;
  }
  const weeks = g.weeks.filter(w => (q.week == null || w.week === q.week) &&
    (q.lesson == null || w.lessons.includes(q.lesson)) &&
    (q.page == null || q.week != null || w.printed.includes(q.page) || tbKeys(w).some(k => printedOf(k) === q.page)) &&
    (q.test == null || w.test?.n === q.test) &&
    q.words.every(x => weekHay(w).includes(x)));
  const onlyWeekish = q.week != null && q.page != null;   // a bare number: week N and page N
  weeks.slice(0, 8).forEach(w => out.push(weekResult(w, q.words)));
  const pages = (g.books || []).flatMap((bk, b) => bk.toc.map(t => ({ ...t, k: bkey(b, t.page), b })).filter(t =>
      (q.page == null || t.printed === q.page) && (q.lesson == null || t.lessons.includes(q.lesson)) &&
      (q.week == null || onlyWeekish) && q.words.every(x => t.title.toLowerCase().includes(x)) &&
      (q.page != null || q.lesson != null || q.words.length)));
  pages.slice(0, 6).forEach(t => out.push({ ic: `<img src="${tbUrl(t.k, true)}" alt="">`,
    title: `Textbook ${pageLabel(t.k)}`, sub: hl(t.title, q.words) + (t.lessons.length ? ` · Lesson ${t.lessons.join(", ")}` : ""),
    act: () => openViewer("book", wholeBook(t.b), t.k) }));
  if (q.words.length && q.week == null) {
    const seen = new Set();
    g.weeks.forEach(w => w.videos.forEach(v => {
      if (v.url && !seen.has(v.url) && q.words.every(x => v.title.toLowerCase().includes(x))) {
        seen.add(v.url);
        if (seen.size <= 5) out.push({ ic: "▶", title: hl(v.title, q.words), sub: `Week ${w.week} · opens on Vimeo`, act: () => window.open(v.url, "_blank", "noopener") });
      }
    }));
  }
  return out;
}
function weekResult(w, words) {
  const hay = weekHay(w), hit = words.length && w.ai ? [...w.ai.classwork, ...w.ai.homework].find(x =>
    words.some(k => (x.title + " " + x.details + " " + x.tamil).toLowerCase().includes(k))) : null;
  return { ic: String(w.week), title: `Week ${w.week}${w.date ? " · " + esc(w.date) : ""}${w.online ? " · Online" : ""}${w.test ? " · " + (w.test.final ? "Final exam" : "Test " + w.test.n) : ""}`,
    sub: hit ? hl(hit.title + ": " + hit.details, words) : hl(w.ai?.summary || w.videos.map(v => v.title).filter(Boolean).join(", ") || "Handbook pages " + ranges(w.hb), words),
    act: () => go(G().weeks.indexOf(w)), _hay: hay };
}
const P = { res: [], sel: 0 };
function openPalette() { $("#palette").hidden = false; $("#pq").value = ""; runSearch(); $("#pq").focus(); }
function closePalette() { $("#palette").hidden = true; }
function runSearch() {
  P.res = search($("#pq").value); P.sel = 0; drawResults();
}
function drawResults() {
  $("#pres").innerHTML = P.res.length ? P.res.map((r, i) => `<li role="option" data-i="${i}" aria-selected="${i === P.sel}">
      <span class="ic">${r.ic}</span><div><b>${r.title}</b><small>${r.sub}</small></div></li>`).join("")
    : `<li class="none">Nothing found. Try a week number, a month, “p 52”, “lesson 17” or a word like “animals”.</li>`;
  $(`#pres [aria-selected=true]`)?.scrollIntoView({ block: "nearest" });
}
function pick(i) { const r = P.res[i]; if (r) { closePalette(); r.act(); } }

/* ---------------- events ---------------- */
function bind() {
  $("#grades").addEventListener("click", e => { const b = e.target.closest("button[data-g]"); if (b && !b.disabled) switchGrade(b.dataset.g, W()?.week); });
  $("#strip").addEventListener("click", e => { const b = e.target.closest(".chip"); if (b) go(+b.dataset.i); });
  for (const [id, d] of [["#prev", -1], ["#next", 1], ["#bPrev", -1], ["#bNext", 1]]) $(id).addEventListener("click", () => go(S.wi + d));
  for (const id of ["#openSearch", "#bSearch", "#bWeek"]) $(id).addEventListener("click", openPalette);

  $("#main").addEventListener("change", e => {
    const c = e.target.closest("input[data-slot]"); if (!c) return;
    store.set(c.dataset.slot, c.checked ? "1" : null);
    c.closest("li").classList.toggle("done", c.checked);
    const card = c.closest(".card"), boxes = [...card.querySelectorAll("input[data-slot]")];
    const bar = card.querySelector(".progress span"); if (bar) bar.style.width = 100 * boxes.filter(b => b.checked).length / boxes.length + "%";
  });
  $("#main").addEventListener("click", e => {
    const t = e.target.closest("[data-book],[data-hb],[data-paper],[data-open],[data-topic],#copyHw,#shareHw"); if (!t) return;
    const w = W();
    if (t.dataset.topic != null) {
      store.set(topicSlot(w), t.dataset.topic || null); renderAssign();
      $("#assignCard .topic summary")?.focus({ preventScroll: true });
      $("#assignCard .topic")?.scrollIntoView({ block: "nearest" });
      return;
    }
    if (t.dataset.t != null) {   // a test's paper
      V.test = testsFor(w)[+t.dataset.t]; const tp = V.test?.paper;
      if (t.dataset.paper) return openViewer("paper", tp.pages, t.dataset.paper);
      return tp ? openViewer("paper", tp.pages, tp.pages[0]) : $("#testCards").scrollIntoView({ behavior: "smooth" });
    }
    if (t.id === "shareHw") shareText(homeworkMessage());
    else if (t.id === "copyHw") copyText(homeworkMessage());
    else if (t.dataset.book) openViewer("book", tbKeys(w), t.dataset.book);
    else if (t.dataset.hb) openViewer("hb", [...w.hb, ...w.hbExtras], +t.dataset.hb);
    else if (t.dataset.open === "book") openViewer("book", tbKeys(w), tbKeys(w)[0]);
    else if (t.dataset.open === "bookall") {
      const b = +t.dataset.b || 0, first = tbKeys(w).find(k => unkey(k)[0] === b);
      openViewer("book", wholeBook(b), first || bkey(b, 1));
    }
    else if (t.dataset.open === "hb") openViewer("hb", [...w.hb, ...w.hbExtras], w.hb[0]);
  });

  // swipe between weeks on phones
  let sx = 0, sy = 0;
  $("#main").addEventListener("touchstart", e => { sx = e.touches[0].clientX; sy = e.touches[0].clientY; }, { passive: true });
  $("#main").addEventListener("touchend", e => {
    const dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
    if (Math.abs(dx) > 80 && Math.abs(dy) < 50) go(S.wi + (dx < 0 ? 1 : -1));
  }, { passive: true });

  // viewer
  $("#vClose").addEventListener("click", closeViewer);
  $("#vPrev").addEventListener("click", () => step(-1));
  $("#vNext").addEventListener("click", () => step(1));
  $("#vImg").addEventListener("click", () => { V.zoom = !V.zoom; $("#vStage").classList.toggle("zoom", V.zoom); });
  $("#vThumbs").addEventListener("click", e => { const b = e.target.closest("button[data-q]"); if (b) { V.i = V.list.indexOf(V.kind === "hb" ? +b.dataset.q : b.dataset.q); V.zoom = false; showPage(); } });
  $("#vAll").addEventListener("click", () => { const k = V.list[V.i]; V.list = wholeBook(unkey(k)[0]); V.i = V.list.indexOf(k); showPage(); });
  $("#vJump").addEventListener("submit", e => {
    e.preventDefault();
    const n = +$("#vJumpIn").value, b = unkey(V.list[V.i])[0];
    const page = findPrinted(n, b) || (n >= 1 && n <= G().books[b].pages ? bkey(b, n) : null);
    if (!page) return toast(`There's no page ${n}.`);
    if (!V.list.includes(page)) V.list = wholeBook(unkey(page)[0]);
    V.i = V.list.indexOf(page); V.zoom = false; showPage(); $("#vJumpIn").blur();
  });
  let vx = 0;
  $("#vStage").addEventListener("touchstart", e => { vx = e.touches[0].clientX; }, { passive: true });
  $("#vStage").addEventListener("touchend", e => { const dx = e.changedTouches[0].clientX - vx; if (!V.zoom && Math.abs(dx) > 60) step(dx < 0 ? 1 : -1); }, { passive: true });

  // search
  $("#pq").addEventListener("input", runSearch);
  $("#pres").addEventListener("click", e => { const li = e.target.closest("li[data-i]"); if (li) pick(+li.dataset.i); });
  $("#palette").addEventListener("click", e => { if (e.target.id === "palette") closePalette(); });

  document.addEventListener("keydown", e => {
    if (!$("#palette").hidden) {
      if (e.key === "Escape") closePalette();
      else if (e.key === "ArrowDown") { P.sel = Math.min(P.res.length - 1, P.sel + 1); drawResults(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { P.sel = Math.max(0, P.sel - 1); drawResults(); e.preventDefault(); }
      else if (e.key === "Enter") pick(P.sel);
      return;
    }
    if (!$("#viewer").hidden) {
      if (e.target.tagName === "INPUT") return;
      if (e.key === "Escape") closeViewer();
      else if (e.key === "ArrowLeft") step(-1);
      else if (e.key === "ArrowRight") step(1);
      return;
    }
    if ($("#app").hidden || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    if (e.key === "/" || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); openPalette(); }
    else if (e.key === "ArrowLeft") go(S.wi - 1);
    else if (e.key === "ArrowRight") go(S.wi + 1);
  });
  window.addEventListener("hashchange", () => {
    const h = readHash(); if (!h || !S.meta.grades.find(g => g.id === h.gid && g.ready)) return;
    if (h.gid !== S.gid) switchGrade(h.gid, h.kind === "w" ? h.n : null);
    else if (h.kind === "w" && G()) go(G().weeks.findIndex(w => w.week === h.n));
  });
}

/* ---------------- start ---------------- */
async function start() {
  S.meta = await (await fetch("data/meta.json", { cache: "no-cache" })).json();
  const saved = store.get(keySlot());
  if (saved) {
    try {
      const k = await crypto.subtle.importKey("raw", b64(saved), "AES-GCM", true, ["decrypt"]);
      if (await keyWorks(k)) { S.key = k; return open(); }
    } catch {}
    store.set(keySlot(), null);
  }
  $("#lock").hidden = false; $("#pass").focus();
  $("#lockForm").addEventListener("submit", async e => {
    e.preventDefault();
    const btn = e.submitter || $("#lockForm button"); btn.disabled = true; btn.textContent = "Unlocking…";
    const k = await deriveKey($("#pass").value);
    if (await keyWorks(k)) {
      S.key = k;
      if ($("#remember").checked) store.set(keySlot(), toB64(await crypto.subtle.exportKey("raw", k)));
      $("#lock").hidden = true; open();
    } else {
      $("#lockErr").hidden = false; $("#pass").select();
    }
    btn.disabled = false; btn.textContent = "Unlock";
  });
}
function trackTopHeight() {   // the week strip sticks just under the top bar, whatever its height
  const top = $("header.top"), set = () => document.documentElement.style.setProperty("--toph", top.offsetHeight + "px");
  set(); new ResizeObserver(set).observe(top);
}
async function open() {
  $("#app").hidden = false; bind(); trackTopHeight();
  const ready = S.meta.grades.filter(g => g.ready), h = readHash();
  const gid = (h && ready.find(g => g.id === h.gid)?.id) || ready.find(g => g.id === store.get("prep:grade"))?.id || ready[0].id;
  await switchGrade(gid, h?.gid === gid && h.kind === "w" ? h.n : null);
  if (h?.kind === "p" && G().books?.length) {
    const k = findPrinted(h.n);
    if (k) openViewer("book", wholeBook(unkey(k)[0]), k);
  }
}
start().catch(err => { document.body.innerHTML = `<p style="padding:24px">The prep site couldn't load (${esc(err.message)}). Refresh to try again.</p>`; });
}
