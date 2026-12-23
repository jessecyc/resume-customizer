/* The Résumé Tailor's page: Make (a job in, its résumé out), Made before (every résumé with its audit), Settings. Under
   every résumé: say what should change, and a new version of it is made and audited like the first.

   One front end in two places: page.html shows it alone, a host app as a tab of its own page. So it lives in ONE root
   element, looks everything up inside it, keeps no ids, and takes every address from where this file came from. The
   root may be taken out of the page and put back (a host may draw its pages anew): what was typed and a résumé being
   made stay. */
const BASE = new URL("./", import.meta.url);
const VIEWS = ["make", "made", "settings"];
const NO_KEY = `No Claude key yet. <button type="button" class="rt-link" data-rt-go="settings">Add it in Settings</button>`;

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fold = s => String(s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const address = (m, name) => new URL(`made/${encodeURIComponent(m.folder)}/${encodeURIComponent(name)}`, BASE).href;
const heading = m => esc(m.company || m.title ? [m.company, m.title].filter(Boolean).join(" — ") : "Résumé");
const result = m => !m.approved ? `<span class="rt-bad">not approved</span>`
  : `<span class="rt-ok">${m.checks ? `${m.passed} of ${m.checks} checks` : "approved"}</span>`;
function when(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}

async function api(path, body) {
  try {
    const r = await fetch(new URL(path, BASE), body === undefined ? {} : { method: "POST",
      headers: { "Content-Type": "application/json", "X-Resume-Tailor": "1" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({ error: "No answer from the program" }));
    if (!r.ok && !d.error) d.error = "Error " + r.status;
    return d;
  } catch { return { error: "The program is not running. Start it again.", offline: true }; }
}

const PAGE = `
  <div class="rt-note rt-narrow" data-rt="note" hidden></div>
  <div data-rt-view="make">
    <div data-rt="now" aria-live="polite"></div>
    <form class="rt-card rt-narrow" data-rt="form">
      <div class="rt-two"><label>Company<input data-rt="company" autocomplete="off"></label>
        <label>Role<input data-rt="title" autocomplete="off"></label></div>
      <label>Job description<textarea data-rt="job" required placeholder="Paste the whole posting"></textarea></label>
      <div class="rt-l">Résumé folder</div>
      <div class="rt-line"><input data-rt="storage" aria-label="Résumé folder" required spellcheck="false">
        <button type="button" data-rt-choose="storage">Choose…</button></div>
      <button class="rt-main rt-wide">Make the résumé</button>
      <div class="rt-small rt-muted" data-rt="found" aria-live="polite"></div>
    </form>
  </div>
  <div data-rt-view="made" hidden>
    <div data-rt="opened"></div>
    <section class="rt-card" data-rt="list">
      <input type="search" class="rt-search" data-rt="q" placeholder="Search" aria-label="Search" autocomplete="off" hidden>
      <ul class="rt-rows" data-rt="rows"></ul></section>
  </div>
  <div data-rt-view="settings" class="rt-narrow" hidden>
    <section class="rt-card"><h2>Claude API key</h2>
      <form class="rt-line" data-rt="keyform">
        <input data-rt="key" type="password" autocomplete="off" spellcheck="false" aria-label="Claude API key">
        <button class="rt-main" data-rt="keysave">Save</button>
        <button type="button" data-rt="keydrop" hidden>Remove</button></form>
      <div class="rt-small" data-rt="keysaid" aria-live="polite"></div>
      <div class="rt-small rt-muted">Create one at <a href="https://platform.claude.com/keys/api-keys" target="_blank"
        rel="noopener">platform.claude.com/keys/api-keys</a>. The account needs credits.</div></section>
    <section class="rt-card"><h2>Model</h2><div data-rt="models"></div></section>
    <section class="rt-card"><h2>Résumé folder</h2>
      <div class="rt-line"><input data-rt="folder" spellcheck="false" aria-label="Résumé folder">
        <button type="button" data-rt-choose="folder">Choose…</button>
        <button type="button" data-rt="foldersave">Save</button></div>
      <div class="rt-small" data-rt="foldersaid" aria-live="polite"></div>
      <div class="rt-small rt-muted" data-rt="held"></div>
      <div class="rt-small rt-muted" data-rt="foldernote" hidden></div></section>
    <section class="rt-card"><h2>Keep in mind for every résumé</h2>
      <textarea class="rt-short" data-rt="wishes" aria-label="Keep in mind for every résumé"
        placeholder="One wish per line, for example: always show the research project"></textarea>
      <div class="rt-line"><button type="button" data-rt="wishsave">Save</button></div>
      <div class="rt-small" data-rt="wishsaid" aria-live="polite"></div></section>
    <section class="rt-card"><h2>Your résumés are kept in</h2>
      <div class="rt-line"><input data-rt="out" readonly aria-label="Results folder">
        <button type="button" data-rt-open="">Open folder</button></div></section>
  </div>`;

/* root: an empty element · go(view): the host shows that view (its address, its tabs; it then calls show) · theme():
   "dark" | "light" · ask({title, ok}) -> true / false, before something is removed · onstate(state): what the program
   said about itself (page.html shows the way back to the app it lives in) */
export function mount(root, { go, theme = () => document.documentElement.dataset.theme || "dark",
  ask = async q => confirm(q.title), onstate = () => {} } = {}) {
  root.classList.add("rt");
  root.innerHTML = PAGE;
  const $ = name => root.querySelector(`[data-rt="${name}"]`);
  const S = { view: "", made: [], rows: "", key: null, error: "" };
  const say = (name, text, bad) => {
    $(name).className = `rt-small ${bad ? "rt-bad" : "rt-ok"}`; $(name).textContent = text;
  };
  // a box follows what the program says until somebody types in it
  const follow = (box, value) => { if (box.value === (box.dataset.was || "")) box.value = box.dataset.was = value; };

  // ---- one résumé: its audit first, the PDF beside it
  function auditFrame(m, height = "") {
    const f = document.createElement("iframe");
    f.title = "Audit"; f.className = "rt-audit"; f.dataset.folder = m.folder; f.style.height = height;
    f.src = `${address(m, "report.html")}?theme=${theme()}&embed=1`;
    f.onload = () => {                              // as high as its content: the page scrolls, never the frame
      const page = f.contentDocument?.documentElement, body = f.contentDocument?.body;
      if (!body) return;
      page.style.overflowY = "hidden";
      page.style.minHeight = body.style.minHeight = "0";   // (as high as the frame = a frame that grows for ever)
      body.querySelectorAll("a[href]:not([href^='#'])").forEach(a => { a.target = "_blank"; a.rel = "noopener"; });
      const fit = () => {
        const h = Math.ceil(Math.max(page.getBoundingClientRect().height, body.scrollHeight));
        if (f.clientHeight && Math.abs(h - f.clientHeight) > 1) f.style.height = `${h}px`;
      };
      new f.contentWindow.ResizeObserver(fit).observe(body);
      fit();
    };
    return f;
  }
  function pdfFrame(m) {
    const f = document.createElement("iframe");
    f.title = "The résumé"; f.className = "rt-pdf"; f.src = `${address(m, m.file)}#view=FitH`;
    return f;
  }
  const answers = list => list.length ? `<ul class="rt-answers">${list.map(a => `<li class="${a.done ? "rt-done" : ""}">
    <b>${esc(a.asked)}</b><br>${esc(a.answer)}</li>`).join("")}</ul>` : "";
  // one task of the program, followed to its end. -> {folder, error, answers, changed}
  async function follow_task(id, step) {
    for (let lost = 0, shown = 0; ; await new Promise(r => setTimeout(r, 700))) {
      const t = await api("api/task/" + id);
      if (t.offline && ++lost < 15) continue;                  // (a moment without an answer is not the end)
      if (t.error === "unknown") return { error: "The program was started again meanwhile. Make it once more." };
      if (t.done || t.error) return t;
      t.steps.slice(shown).forEach(step);
      shown = t.steps.length; lost = 0;
    }
  }
  function stepper(ol) {
    return s => {
      ol.querySelector(".rt-now")?.classList.remove("rt-now");
      ol.insertAdjacentHTML("beforeend", `<li class="rt-now">${esc(s)}</li>`);
    };
  }
  // what should change on this résumé -> a new version, opened in the same place
  function feedback(box, m, again) {
    const f = box.querySelector(".rt-feedback"), said = f.querySelector("textarea"), out = f.querySelector(".rt-said");
    f.onsubmit = async e => {
      e.preventDefault();
      if (said.value.trim().length < 3) return said.focus();
      const parts = [...f.querySelectorAll("textarea, .rt-line")];
      parts.forEach(p => { p.hidden = true; });
      out.innerHTML = `<ol class="rt-steps"></ol>`;
      const step = stepper(out.querySelector("ol"));
      step("Starting");
      const d = await api("api/feedback", { folder: m.folder, said: said.value, always: f.querySelector("[type=checkbox]").checked });
      const t = d.error ? d : await follow_task(d.task, step);
      await load();
      const next = !t.error && t.changed && S.made.find(x => x.folder === t.folder);
      if (next) return again(next, t.answers);
      parts.forEach(p => { p.hidden = false; });
      if (!t.error) said.value = "";
      out.innerHTML = t.error ? `<div class="rt-note rt-err">${esc(t.error)} This version stays as it is.</div>` : answers(t.answers);
    };
  }
  function open(box, m, back, close, told = []) {
    const kin = S.made.filter(x => x.family === m.family).sort((a, b) => a.made_at < b.made_at ? -1 : 1);
    const again = (x, a) => { open(box, x, back, close, a); if (S.view && root.isConnected) scrollTo(0, 0); };
    box.innerHTML = `<button type="button" class="rt-link rt-back">‹ ${back}</button>
      ${m.approved ? "" : `<div class="rt-note rt-err"><b>Not approved.</b> ${esc(m.problem)}</div>`}
      <div class="rt-head">
        <div><h2>${heading(m)}</h2><div class="rt-small rt-muted">${result(m)} · ${when(m.made_at)}</div>
          ${m.full && m.full < 90 ? `<div class="rt-small">This page is ${m.full} % full. More lines in your stored résumés would fill it.</div>` : ""}</div>
        <div class="rt-line">${m.approved
          ? `<a class="rt-btn" href="${address(m, m.file)}" download="${esc(m.file)}">Download</a>` : ""}
          <button type="button" data-rt-open="${esc(m.folder)}">Open folder</button></div></div>
      ${answers(told)}
      ${kin.length > 1 ? `<div class="rt-line rt-versions"><div class="rt-seg" role="group" aria-label="Versions">${kin.map((x, i) =>
        `<button type="button" data-version="${i}" aria-selected="${x === m}">Version ${i + 1}</button>`).join("")}</div>
        ${m.current ? `<span class="rt-small rt-muted">This version is used.</span>`
          : m.approved ? `<button type="button" data-rt-use>Use this version</button>` : ""}</div>` : ""}
      ${m.can_change ? `<form class="rt-card rt-feedback"><label>What should change?
        <textarea class="rt-short" placeholder="For example: leave out the brokerage job, and lead with the research project"></textarea></label>
        <div class="rt-line"><button class="rt-main">Improve it</button>
          <label class="rt-check"><input type="checkbox"> Keep it in mind for every later résumé</label></div>
        <div class="rt-said" aria-live="polite"></div></form>` : ""}
      <div class="rt-seg" role="tablist" aria-label="Show">
        <button type="button" role="tab" data-tab="audit">Audit</button>
        <button type="button" role="tab" data-tab="pdf">PDF</button></div>`;
    const frames = {}, tabs = [...box.querySelectorAll("[data-tab]")];
    const pick = k => {
      if (!frames[k]) {
        frames[k] = document.createElement("div");
        frames[k].setAttribute("role", "tabpanel");
        frames[k].append(k === "audit" ? auditFrame(m) : pdfFrame(m));
        box.append(frames[k]);
      }
      for (const x in frames) frames[x].hidden = x !== k;
      for (const t of tabs) {
        t.setAttribute("aria-selected", t.dataset.tab === k); t.tabIndex = t.dataset.tab === k ? 0 : -1;
      }
    };
    tabs.forEach((t, i) => {
      t.onclick = () => pick(t.dataset.tab);
      t.onkeydown = e => { if (/^Arrow(Left|Right)$/.test(e.key)) { tabs[1 - i].click(); tabs[1 - i].focus(); } };
    });
    box.querySelector(".rt-back").onclick = close;
    if (m.can_change) feedback(box, m, again);
    box.querySelectorAll("[data-version]").forEach(b => { b.onclick = () => again(kin[+b.dataset.version]); });
    const use = box.querySelector("[data-rt-use]");
    if (use) use.onclick = async () => {
      const d = await api("api/use", { folder: m.folder });
      if (d.error) { use.replaceWith(Object.assign(document.createElement("span"), { className: "rt-small rt-bad", textContent: d.error })); return; }
      await load();
      again(S.made.find(x => x.folder === m.folder) || m);
    };
    pick("audit");
  }
  // the host's light / dark switch: a report is a page of its own, so it is asked for again in the new look
  new MutationObserver(() => root.querySelectorAll(".rt-audit").forEach(f =>
    f.replaceWith(auditFrame({ folder: f.dataset.folder }, f.style.height))))
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  // ---- made before
  function rows() {
    const words = fold($("q").value).split(/\s+/).filter(Boolean);
    const counts = S.made.filter(m => m.current);            // (of several versions: the one that is used)
    const got = counts.filter(m => words.every(w => fold(`${m.company} ${m.title}`).includes(w)));
    $("q").hidden = counts.length <= 8;
    const html = got.map(m => `<li data-rt-show="${esc(m.folder)}"><div>
        <b>${esc(m.company || "Employer")}</b> ${esc(m.title)}
        <div class="rt-small rt-muted">${when(m.made_at)} · ${result(m)}</div></div>
      <button type="button" aria-label="Show ${heading(m)}">Show</button></li>`).join("")
      || `<li class="rt-none">${S.made.length ? "Nothing found." : "Nothing yet."}</li>`;
    if (html !== S.rows) $("rows").innerHTML = S.rows = html;           // (the same list: a button in focus keeps it)
  }
  function list() { $("opened").innerHTML = ""; $("list").hidden = false; }
  function showMade(folder) {
    const m = S.made.find(x => x.folder === folder);
    if (!m) return;
    open($("opened"), m, "Made before", () => {
      list(); $("rows").querySelector(`[data-rt-show="${CSS.escape(folder)}"] button`)?.focus();
    });
    $("list").hidden = true;
    $("opened").querySelector(".rt-back").focus({ preventScroll: true });
    scrollTo(0, 0);
  }

  // ---- what the program says about itself
  function note() {
    $("note").innerHTML = S.error ? esc(S.error) : NO_KEY;
    $("note").hidden = !S.error && (S.key !== false || S.view !== "make");
  }
  async function load() {
    const d = await api("api/state");
    S.error = d.error || "";
    if (d.error) return note();
    S.made = d.made; S.key = d.key; note(); rows(); onstate(d);
    $("foldernote").hidden = !d.note; $("foldernote").textContent = d.note || "";
    const before = $("storage").value;
    follow($("storage"), d.storage); follow($("folder"), d.storage);
    if ($("storage").value !== before) look();
    $("out").value = d.out;
    follow($("wishes"), (d.wishes || []).join("\n"));
    $("key").placeholder = d.key_saved ? `Saved, ends in ${d.key_end}` : "sk-ant-…";
    $("keydrop").hidden = !d.key_saved;
    if (d.key && !d.key_saved && !$("keysaid").textContent) say("keysaid", "This computer already has a key.");
    $("models").innerHTML = d.models.map(m => `<label class="rt-pick">
      <input type="radio" name="rt-model" value="${esc(m.id)}" ${m.id === d.model ? "checked" : ""}>
      <span>${esc(m.name)} <span class="rt-muted rt-small">${esc(m.note)}</span></span>
      <span class="rt-muted rt-small">${esc(m.about)} per résumé</span></label>`).join("");
  }
  // what the résumé folder holds, and in the format of which files a page can be made — said under the button: above it, the
  // answer moved the button from under the press that had just left the folder's box, and the press did nothing
  async function look() {
    const path = $("storage").value.trim(), box = $("found");
    const inSettings = () => {                            // (the same folder there: the same answer)
      if ($("folder").value.trim() === path) { $("held").className = box.className; $("held").innerHTML = box.innerHTML; }
    };
    box.className = "rt-small rt-muted"; box.textContent = path && "Reading…";
    inSettings();
    if (!path) return;
    let d = null;
    (async () => {                                        // (each stored résumé's format is tried: which one, meanwhile)
      while (await new Promise(r => setTimeout(r, 700)), !d) {
        const { now } = await api("api/storage");
        if (!d && now?.[path] && $("storage").value.trim() === path) { box.textContent = now[path]; inSettings(); }
      }
    })();
    d = await api("api/storage", { path });
    if ($("storage").value.trim() !== path) return;
    if (d.error) say("found", d.error, true);
    else box.innerHTML = d.formats.map(f => `<div>${f.ok ? `<span class="rt-ok">✓</span>` : `<span class="rt-bad">!</span>`} ${esc(f.file)}`
        + (f.said ? `<br><span class="rt-bad">${esc(f.said)}</span>${d.ready ? " Its lines are used all the same." : ""}` : "")
        + f.notes.map(n => `<br>${esc(n)}`).join("") + "</div>").join("")
      + `${d.entries} entries, ${d.lines} lines to choose from`
      + d.skipped.map(([n, w]) => `<br>Not used: ${esc(n)} (${esc(w)})`).join("")
      + d.conflicts.map(x => `<br><span class="rt-bad">${esc(x)}</span>`).join("");
    inSettings();
  }

  // ---- make one: the form, then its steps, then the résumé — in the same place, wherever you look meanwhile
  function form(error = "") {
    $("now").innerHTML = error && `<div class="rt-note rt-err rt-narrow">${esc(error)}</div>`;
    $("form").hidden = false;
  }
  async function make() {
    const job = { company: $("company").value.trim(), title: $("title").value.trim() };
    $("form").hidden = true;
    $("now").innerHTML = `<section class="rt-card rt-narrow"><h2>${heading(job)}</h2>
      <ol class="rt-steps"></ol></section>`;
    const step = stepper($("now").querySelector("ol"));
    const fail = why => { form(why); if (S.view === "make" && root.isConnected) scrollTo(0, 0); };
    const another = () => { for (const k of ["company", "title", "job"]) $(k).value = ""; form(); $("company").focus(); };
    step("Starting");
    const d = await api("api/tailor", { ...job, description: $("job").value, storage: $("storage").value.trim() });
    if (d.error) return fail(d.error);
    const t = await follow_task(d.task, step);
    await load();
    const m = t.folder && S.made.find(x => x.folder === t.folder);
    return m ? open($("now"), m, "Make another", another) : fail(t.error || "It was not kept");
  }

  // ---- what is pressed
  $("form").onsubmit = e => { e.preventDefault(); make(); };
  $("storage").onchange = look;
  $("q").oninput = rows;
  root.addEventListener("click", async e => {
    const b = e.target.closest("[data-rt-show],[data-rt-open],[data-rt-choose],[data-rt-go]"), k = b?.dataset;
    if (!b || !root.contains(b)) return;
    if (k.rtShow !== undefined) showMade(k.rtShow);
    else if (k.rtOpen !== undefined) api("api/open", { folder: k.rtOpen });
    else if (k.rtGo) go(k.rtGo);
    else {
      b.disabled = true; const d = await api("api/choose", {}); b.disabled = false;
      if (d.path) { $(k.rtChoose).value = d.path; if (k.rtChoose === "storage") look(); else $("foldersave").click(); }
    }
  });
  // a press on the tab you are on (outside this element: the host's) = back to its start
  document.addEventListener("click", e => {
    const a = e.target.closest?.("a[href]");
    if (a?.hash && a.hash === location.hash && a.origin === location.origin && root.isConnected && !root.contains(a)) {
      if (S.view === "made") list(); else if (S.view === "make") $("now").querySelector(".rt-back")?.click();
    }
  });
  $("keyform").onsubmit = async e => {
    e.preventDefault();
    const key = $("key").value.trim(); if (!key) return say("keysaid", "Paste the key first.", true);
    $("keysave").disabled = true; say("keysaid", "Checking…");
    const d = await api("api/key", { key });
    $("keysave").disabled = false;
    if (!d.error) $("key").value = "";
    say("keysaid", d.error || d.message, !!d.error); load();
  };
  $("keydrop").onclick = async () => {
    if (!await ask({ title: "Remove the Claude key from this computer?", ok: "Remove" })) return;
    const d = await api("api/key", { key: "" }); say("keysaid", d.error || d.message, !!d.error); load();
  };
  $("models").onchange = async e => {
    if ((await api("api/settings", { model: e.target.value })).error) load();   // (not taken: the one that counts)
  };
  $("wishsave").onclick = async () => {
    const d = await api("api/wishes", { wishes: $("wishes").value.split("\n") });
    say("wishsaid", d.error || "Saved", !!d.error);
    if (!d.error) $("wishes").value = $("wishes").dataset.was = d.wishes.join("\n");
  };
  $("foldersave").onclick = async () => {
    const d = await api("api/settings", { storage: $("folder").value.trim() });
    say("foldersaid", d.error || "Saved", !!d.error);
    if (d.error) return;
    for (const box of [$("folder"), $("storage")]) box.dataset.was = box.value;      // (Make takes the new one too)
    load();
  };

  return {
    show(view) {
      if (!VIEWS.includes(view)) view = "make";
      if (view !== S.view && view === "made") list();          // (from another view: the list, not the last one)
      S.view = view;
      root.querySelectorAll("[data-rt-view]").forEach(p => { p.hidden = p.dataset.rtView !== view; });
      note(); rows(); return load();
    },
  };
}
