// XENIO Code's chat panel. Messages from the extension draw the timeline; the composer sends yours back.
// No framework, no network: everything here comes from the extension (Content-Security-Policy: no remote anything).
(function () {
  const vscode = acquireVsCodeApi();
  const log = document.getElementById("log");
  const composer = document.getElementById("composer");
  const state = { working: false, mode: "default", model: "", modes: [], context: 0, window: 100000, started: 0, current: null, cards: {},
                  commands: null, images: [], slash: null, out: 0, live: 0, base: null, completion: 0 };
  // ---- the working line: "✻ Thinking… (12s · ↓ 1.2k tokens)", as in Claude Code ------------------------------------------
  const busy = document.createElement("div"); busy.id = "busy"; busy.hidden = true;
  composer.parentNode.insertBefore(busy, composer);
  const SPIN = "✻✼✽✾✿❀✿✾✽✼";
  const fmt = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n));
  function drawBusy() {
    busy.hidden = !state.working;
    if (!state.working) return;
    const secs = Math.floor((Date.now() - state.started) / 1000);
    const tokens = state.out + Math.floor(state.live / 4);
    busy.textContent = `${SPIN[Math.floor(Date.now() / 125) % 10]} ${state.live && !state.current ? "Thinking" : "Working"}… (${secs}s${tokens ? ` · ↓ ${fmt(tokens)} tokens` : ""} · esc to stop)`;
  }
  setInterval(drawBusy, 125);
  const VERB = { Edit: "Update", MultiEdit: "Update", Grep: "Search", Glob: "Find", TodoWrite: "Update Todos", BashOutput: "Output", KillShell: "Stop" };

  // ---- small helpers ---------------------------------------------------------------------------------------------------
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function md(text) {  // markdown-it, raw HTML off (src/webview/markdown.ts); plain text if it failed to load
    return window.xenioMarkdown ? window.xenioMarkdown(text) : `<p>${esc(text)}</p>`;
  }
  const scroll = () => { const near = log.scrollHeight - log.scrollTop - log.clientHeight < 160; if (near) log.scrollTop = log.scrollHeight; };
  const basename = (p) => String(p || "").split("/").pop();

  // ---- the timeline ----------------------------------------------------------------------------------------------------
  function step(kind) {  // one row of the timeline: a dot, then content
    const row = el("div", `step step--${kind}`);
    row.appendChild(el("span", "dot"));
    const body = el("div", "body");
    row.appendChild(body);
    log.appendChild(row);
    return { row, body };
  }
  function textStep() {
    if (state.current && state.current.kind === "text") return state.current;
    const s = step("text");
    s.kind = "text";
    s.buf = "";
    state.current = s;
    return s;
  }
  function title(tool, args, target) {
    const a = args || {};
    let what = a.path || a.pattern || a.query || a.url || a.id || "";
    if (tool === "Bash") what = (a.command || target || "").replace(/\s+/g, " ");
    return { verb: VERB[tool] || tool, what: tool === "Bash" ? what : basename(what) || what, full: a.path || "" };
  }
  function preview(box, p) {
    if (!p || !p.text) return;
    const pre = el("pre", `preview preview--${p.kind}`);
    if (p.kind === "diff") {
      for (const line of p.text.split("\n")) pre.appendChild(el("div", /^(\+\+\+|---|diff |index |@@)/.test(line) ? "ctx" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "ctx", line));
    } else pre.textContent = p.text;
    if (p.more) pre.appendChild(el("div", "more", `… ${p.more} more line${p.more === 1 ? "" : "s"}`));
    box.appendChild(pre);
  }

  function onUpdate(u) {
    if (u.kind === "thinking") { state.live += u.chars || 0; return; }
    if (u.kind === "text") state.live += (u.text || "").length;
    if (u.kind === "text") {
      const s = textStep();
      s.buf += u.text;
      s.body.innerHTML = md(s.buf);
      scroll();
      return;
    }
    state.current = null;
    if (u.kind === "thought") {
      const s = step("thought");
      s.body.appendChild(el("span", "muted", `Thought for ${Math.max(1, Math.round(u.seconds || 0))}s` + (u.tokens ? ` · ${fmt(u.tokens)} tokens` : "")));
    } else if (u.kind === "tool_start") {
      if (u.agent) {
        const parent = state.cards["task:" + u.agent];
        if (parent) parent.sub.appendChild(el("div", "sub", `↳ ${title(u.tool, u.args, u.target).verb} ${title(u.tool, u.args, u.target).what}`));
        return;
      }
      const s = step("tool");
      s.row.classList.add("running");
      state.cards[u.id] = s;
      if (u.tool === "Bash") { bashCard(s, u.args || {}, u.target); return; }
      const t = title(u.tool, u.args, u.target);
      const head = el("div", "head");
      head.appendChild(el("strong", "", t.verb + " "));
      const link = el("a", "file", t.what);
      link.title = t.full || t.what;
      if (t.full) link.onclick = () => vscode.postMessage({ type: "open", path: t.full });
      head.appendChild(link);
      s.body.appendChild(head);
    } else if (u.kind === "tool_end") {
      if (u.agent) return;
      let s = state.cards[u.id];
      if (!s) {  // refused before it ran
        s = step("tool");
        if (u.tool === "Bash") bashCard(s, { command: u.target }, u.target);
        else {
          const t = title(u.tool, u.args, u.target);
          s.body.appendChild(el("div", "head", `${t.verb} ${t.what || u.target || ""}`));
        }
      }
      s.row.classList.remove("running");
      s.row.classList.add(u.ok ? "ok" : "fail");
      if (u.tool === "Bash" && s.out) { bashOut(s, u); scroll(); return; }
      s.body.appendChild(el("div", "sum", (u.display || u.summary || "").replace(/^Error: |^Not done: /, "")));
      if (u.ok) preview(s.body, u.preview);
    } else if (u.kind === "task_start") {
      const s = step("tool");
      const head = el("div", "head");
      head.appendChild(el("strong", "", "Task "));
      head.appendChild(el("span", "", u.description || u.agent));
      s.body.appendChild(head);
      s.sub = el("div", "subs");
      s.body.appendChild(s.sub);
      s.row.classList.add("running");
      state.cards["task:" + u.agent] = s;
    } else if (u.kind === "task_end") {
      const s = state.cards["task:" + u.agent];
      if (s) { s.row.classList.remove("running"); s.row.classList.add(u.ok ? "ok" : "fail");
               s.body.appendChild(el("div", "sum", `${u.ok ? "Done" : u.reason} · ${u.steps} steps · ${u.seconds}s`)); }
    } else if (u.kind === "todos") {
      const s = step("tool");
      s.row.classList.add("ok");
      s.body.appendChild(el("div", "head", "Update Todos"));
      const ul = el("ul", "todos");
      for (const t of u.todos) ul.appendChild(el("li", `todo todo--${t.status}`, (t.status === "completed" ? "☒ " : t.status === "in_progress" ? "◐ " : "☐ ") + t.content));
      s.body.appendChild(ul);
    } else if (u.kind === "team_start") {
      const s = step("tool");
      s.row.classList.add("running");
      const head = el("div", "head");
      head.appendChild(el("strong", "", "War Room "));
      head.appendChild(el("span", "", u.request));
      s.body.appendChild(head);
      s.sub = el("div", "subs");
      s.body.appendChild(s.sub);
      state.cards.team = s;
    } else if (u.kind === "team_event") {
      const s = state.cards.team;
      if (s) s.sub.appendChild(el("div", "sub", "↳ " + u.text)); else { const n = step("note"); n.body.appendChild(el("div", "muted", u.text)); }
    } else if (u.kind === "team_end") {
      const s = state.cards.team || step("tool");
      s.row.classList.remove("running");
      s.row.classList.add(u.status === "done" ? "ok" : "fail");
      s.body.appendChild(el("div", "sum", u.outcome || u.status));
      if (u.answer) { const a = el("div"); a.innerHTML = md(u.answer); s.body.appendChild(a); }
      if (u.diff) preview(s.body, { kind: "diff", text: u.diff.split("\n").slice(0, 120).join("\n"), more: Math.max(0, u.diff.split("\n").length - 120) });
      state.cards.team = null;
    } else if (u.kind === "team_applied") {
      const s = step("tool");
      s.row.classList.add("ok");
      s.body.appendChild(el("div", "head", `Applied ${(u.files || []).length} file(s) from the War Room (not committed)`));
    } else if (u.kind === "image_reading") {
      const s = step("tool");
      s.row.classList.add("running");
      const head = el("div", "head");
      head.appendChild(el("strong", "", "Look "));
      head.appendChild(el("span", "", u.name));
      s.body.appendChild(head);
      state.cards["image:" + u.name] = s;
    } else if (u.kind === "preview") {  // a live preview, opened beside the editor by the extension
      const s = step("tool");
      s.row.classList.add("ok");
      const head = el("div", "head");
      head.appendChild(el("b", "", "Live preview "));
      const link = el("a", "file", u.target || u.url);
      link.title = `${u.url} · reloads by itself after every change · click to open it again`;
      link.onclick = () => vscode.postMessage({ type: "openPreview", url: u.url });
      head.appendChild(link);
      s.body.appendChild(head);
    } else if (u.kind === "image_preview") {  // a Screenshot XENIO took of a page it built
      const s = step("tool");
      s.row.classList.add("ok");
      const head = el("div", "head");
      head.appendChild(el("b", "", "Screenshot "));
      head.appendChild(el("span", "muted", `${u.target || ""} · ${u.width}×${u.height}`));
      s.body.appendChild(head);
      if (u.data) {
        const img = el("img", "shot");
        img.src = "data:image/png;base64," + u.data;
        img.alt = `Screenshot of ${u.target || "the page"}`;
        img.title = "Click to open it full size";
        img.onclick = () => vscode.postMessage({ type: "openImage", path: u.path });
        s.body.appendChild(img);
      } else s.body.appendChild(el("div", "muted", u.path || ""));
    } else if (u.kind === "image_read") {
      const s = state.cards["image:" + u.name];
      if (s) { s.row.classList.remove("running"); s.row.classList.add("ok"); s.body.appendChild(el("div", "sum", `Read the image · ${Math.round(u.seconds || 0)}s`)); }
    } else if (u.kind === "usage") {
      const done = (u.usage && u.usage.completion_tokens) || 0;
      if (state.base === null) state.base = state.completion;  // what was written before this turn
      state.completion = done; state.out = Math.max(0, done - state.base); state.live = 0;
      state.context = u.context || state.context;
      state.window = u.window || state.window;
      drawComposer();
    } else if (["error", "notice", "model_switched", "compacted"].includes(u.kind)) {
      const s = step(u.kind === "error" ? "error" : "note");
      const k = (n) => `${Math.round(n / 1000)}k`;
      s.body.appendChild(el("div", "muted", u.text || (u.kind === "model_switched" ? `Switched to ${u.model}`
        : u.after_tokens != null ? `Conversation summarised · ${k(u.before_tokens || 0)} → ${k(u.after_tokens)} tokens` : `Conversation summarised`)));
      if (u.kind === "compacted" && u.after_tokens != null) { state.context = u.after_tokens; drawComposer(); } // the ring empties to match
    }
    scroll();
  }

  // ---- Bash: IN / OUT, as in Claude Code ------------------------------------------------------------------------------------
  function clamp(pre, lines) {  // long text folds to a few lines; a click shows it all
    pre.classList.add("clamped");
    pre.style.setProperty("--lines", lines);
    pre.title = "Click to show all";
    pre.onclick = () => pre.classList.toggle("open");
  }
  function bashCard(s, args, target) {
    const command = String(args.command || target || "").trim();
    const head = el("div", "head");
    head.appendChild(el("strong", "", "Bash "));
    if (args.description) head.appendChild(el("span", "muted", args.description));
    if (args.run_in_background) head.appendChild(el("span", "tag", "background"));
    s.body.appendChild(head);
    const io = el("div", "io");
    const inRow = el("div", "io__row");
    inRow.appendChild(el("span", "io__label", "IN"));
    const cmd = el("pre", "io__text", command);
    clamp(cmd, 4);
    inRow.appendChild(cmd);
    io.appendChild(inRow);
    s.body.appendChild(io);
    s.io = io;
    s.out = true;
  }
  function bashOut(s, u) {
    const text = String(u.output || u.summary || "");
    const lines = text.split("\n");
    let status = "", body = text;
    const m = /^(exit code (-?\d+)|timed out) \(([\d.]+)s\)(?:, no output)?$/.exec(lines[0] || "");
    if (m) { status = m[1] === "timed out" ? `timed out · ${m[3]}s` : `exit ${m[2]} · ${m[3]}s`; body = lines.slice(1).join("\n").trim(); }
    else if (!u.ok) body = text.replace(/^Error: |^Not done: /, "");
    const row = el("div", "io__row" + (u.ok ? "" : " io__row--fail"));
    row.appendChild(el("span", "io__label", "OUT"));
    const out = el("pre", "io__text", body || (u.ok ? "(no output)" : "failed"));
    clamp(out, 8);
    row.appendChild(out);
    s.io.appendChild(row);
    if (status) s.io.appendChild(el("div", "io__status", status));
  }

  // ---- questions ---------------------------------------------------------------------------------------------------------
  function permission(m) {
    state.current = null;
    const s = step("ask");
    s.row.id = m.id;
    const card = el("div", "ask");
    const edit = ["Edit", "MultiEdit", "Write"].includes(m.tool);
    const head = el("div", "head");
    if (m.tool === "ExitPlanMode") head.appendChild(el("strong", "", "Ready to code?"));
    else if (m.tool === "Team") head.appendChild(el("strong", "", "The War Room's plan"));
    else if (m.tool === "TeamApply") head.appendChild(el("strong", "", "Apply the War Room's changes?"));
    else if (edit) {
      head.appendChild(el("strong", "", (m.tool === "Write" ? "Create " : "Edit ")));
      head.appendChild(el("a", "file", basename(m.target)));
      if (m.counts) { head.appendChild(el("span", "plus", ` +${m.counts.added}`)); head.appendChild(el("span", "minus", ` −${m.counts.removed}`)); }
    } else head.appendChild(el("strong", "", m.tool === "Bash" ? "Run a command" : m.tool === "WebFetch" ? "Read a web page" : m.tool));
    card.appendChild(head);
    if (m.tool === "Team") { const plan = el("div", "plan"); plan.innerHTML = md(m.summary); card.appendChild(plan); }
    else if (m.tool === "TeamApply") card.appendChild(el("div", "muted", `${m.summary} · XENIO asks you to confirm on the orb too`));
    else if (m.tool === "ExitPlanMode") { const plan = el("div", "plan"); plan.innerHTML = md(m.summary); card.appendChild(plan); }
    else if (!edit) card.appendChild(el("pre", "preview preview--output", m.target.replace(/^domain:/, "")));
    else card.appendChild(el("div", "muted", m.error ? `This change cannot apply: ${m.error}` : "The diff is open in the editor."));
    const opts = m.tool === "Team" ? [["allow_once", "Go ahead"], ["deny", "Cancel the run"]]
      : m.tool === "TeamApply" ? [["allow_once", "Apply to my files"], ["deny", "Leave it in the War Room"]]
      : m.tool === "ExitPlanMode" ? [["allow_always", "Yes, auto-accept edits"], ["allow_once", "Yes, approve edits manually"], ["deny", "Keep planning"]]
      : edit ? [["allow_once", "Accept"], ["accept_all", "Accept all edits this session"], ["deny", "Reject"]]
      : [["allow_once", "Yes"], ["allow_always", m.tool === "WebFetch" ? "Yes, for this site" : "Yes, always this session"], ["deny", "No"]];
    const row = el("div", "buttons");
    const buttons = opts.map(([outcome, label], i) => {
      const b = el("button", i === 0 ? "primary" : outcome === "deny" ? "danger" : "", label);
      b.disabled = true;  // a moment before they work: a click meant for something else never answers this
      b.onclick = () => vscode.postMessage({ type: "answer", id: m.id, outcome });
      row.appendChild(b);
      return b;
    });
    setTimeout(() => buttons.forEach((b) => (b.disabled = false)), 350);
    card.appendChild(row);
    s.body.appendChild(card);
    scroll();
  }
  function permissionDone(m) {
    const row = document.getElementById(m.id);
    if (!row) return;
    row.querySelectorAll("button").forEach((b) => (b.disabled = true));
    row.classList.add(m.outcome === "deny" ? "fail" : "ok");
    const said = { allow_once: "Accepted", allow_always: "Accepted (always this session)", deny: "Rejected" }[m.outcome] || m.outcome;
    row.querySelector(".buttons").replaceWith(el("div", "sum", said));
  }

  // ---- the composer ------------------------------------------------------------------------------------------------------
  let input;
  function drawComposer() {
    const keep = input ? input.value : "";
    const focused = input && document.activeElement === input;
    composer.innerHTML = "";
    const box = el("div", "box");
    input = el("textarea", "input");
    input.rows = 2;
    input.placeholder = state.working ? "XENIO is working… (Esc to stop)" : "Ask XENIO Code… (@ to attach, / for commands)";
    input.value = keep;
    input.onkeydown = (e) => {
      if (state.slash && slashKey(e)) return;
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
      if (e.key === "Escape" && state.working) vscode.postMessage({ type: "stop" });
      if (e.key === "Backspace" && !input.value && state.images.length) { state.images.pop(); drawComposer(); input.focus(); }
    };
    input.oninput = () => { input.style.height = "auto"; input.style.height = Math.min(220, input.scrollHeight) + "px"; slashUpdate(); };
    input.onpaste = (e) => {
      const files = [...(e.clipboardData?.items || [])].filter((i) => i.kind === "file" && i.type.startsWith("image/")).map((i) => i.getAsFile());
      if (files.length) { e.preventDefault(); files.forEach(addImage); }
    };
    if (state.images.length) {
      const chips = el("div", "images");
      state.images.forEach((img, i) => {
        const chip = el("span", "imgchip");
        const pic = el("img"); pic.src = `data:${img.mime};base64,${img.data}`; pic.alt = img.name;
        chip.appendChild(pic);
        chip.appendChild(el("span", "imgchip__name", img.name));
        const x = el("button", "imgchip__x", "×"); x.title = "Remove";
        x.onclick = (e) => { e.stopPropagation(); state.images.splice(i, 1); drawComposer(); };
        chip.appendChild(x);
        chips.appendChild(chip);
      });
      box.appendChild(chips);
    }
    box.appendChild(input);
    const bar = el("div", "bar");
    const plus = el("button", "icon", "+"); plus.title = "Attach a file or an image (or paste / drop an image)"; plus.onclick = () => vscode.postMessage({ type: "attach" });
    const slash = el("button", "icon", "/"); slash.title = "Commands";
    slash.onclick = (e) => { e.stopPropagation(); input.value = "/"; input.focus(); slashUpdate(); };
    const used = Math.min(1, (state.context || 0) / (state.window || 100000));
    const ring = el("button", "ring"); ring.title = `~${Math.round(used * 100)}% of the context used · click to summarise (/compact)`;
    ring.onclick = () => vscode.postMessage({ type: "send", text: "/compact", images: [] });
    ring.style.setProperty("--p", `${Math.round(used * 360)}deg`);
    const model = el("button", "chip", (state.model || "model").replace(/^(nabh|openrouter):/, "")); model.title = "Choose the model";
    model.onclick = () => vscode.postMessage({ type: "command", command: "xenio.pickModel" });
    const mode = state.modes.find((x) => x.id === state.mode) || { name: "Manual", icon: "✋" };
    const modeBtn = el("button", "chip mode", `${mode.icon} ${mode.name}`); modeBtn.title = "Mode (Shift+Tab)";
    modeBtn.onclick = (e) => { e.stopPropagation(); toggleModes(); };
    const go = el("button", state.working ? "send stop" : "send", state.working ? "■" : "↑");
    go.title = state.working ? "Stop (Esc)" : "Send (Enter)";
    go.onclick = () => (state.working ? vscode.postMessage({ type: "stop" }) : send());
    for (const b of [plus, slash, ring, model]) bar.appendChild(b);
    bar.appendChild(el("span", "grow"));
    bar.appendChild(modeBtn);
    bar.appendChild(go);
    box.appendChild(bar);
    composer.appendChild(box);
    if (state.slash) drawSlash();
    if (focused) input.focus();
  }
  function toggleModes() {
    const open = document.querySelector(".modes");
    if (open) { open.remove(); return; }
    const menu = el("div", "modes");
    menu.appendChild(el("div", "modes__head", "Mode"));
    for (const m of state.modes) {
      const item = el("button", "modes__item" + (m.id === state.mode ? " on" : ""));
      item.appendChild(el("span", "modes__icon", m.icon));
      const words = el("span", "modes__words");
      words.appendChild(el("strong", "", m.name));
      words.appendChild(el("span", "", m.what));
      item.appendChild(words);
      if (m.id === state.mode) item.appendChild(el("span", "modes__check", "✓"));
      item.onclick = () => { menu.remove(); vscode.postMessage({ type: "mode", mode: m.id }); };
      menu.appendChild(item);
    }
    composer.appendChild(menu);
  }
  document.addEventListener("click", (e) => {
    const open = document.querySelector(".modes");
    if (open) open.remove();
    if (state.slash && !e.target.closest(".slash") && e.target !== input) slashClose();
    const a = e.target.closest && e.target.closest("a[href]");
    if (a) { e.preventDefault(); vscode.postMessage({ type: "link", href: a.getAttribute("href") }); }
  });
  function send() {
    const text = input.value.trim();
    const anytime = /^\/(compact|cost|context)\b/.test(text);  // these work while XENIO works (/compact: before its next step)
    if ((!text && !state.images.length) || (state.working && !anytime)) return;
    const images = state.images.map(({ name, mime, data }) => ({ name, mime, data }));
    input.value = "";
    input.style.height = "auto";
    state.images = [];
    slashClose();
    vscode.postMessage({ type: "send", text, images });
    if (images.length) drawComposer();
  }

  // ---- images: paste, drop, or + ----------------------------------------------------------------------------------------
  const MAX_IMAGE = 12 * 1024 * 1024;
  function addImage(file) {
    if (!file || !/^image\/(png|jpeg|gif|webp)$/.test(file.type)) return;
    if (file.size > MAX_IMAGE) { const s = step("error"); s.body.appendChild(el("div", "muted", `${file.name || "The image"} is over 12 MB`)); return; }
    const r = new FileReader();
    r.onload = () => {
      const data = String(r.result).split(",")[1] || "";
      const n = state.images.length + 1;
      state.images.push({ name: file.name && file.name !== "image.png" ? file.name : `Image #${n}.${file.type.split("/")[1].replace("jpeg", "jpg")}`, mime: file.type, data });
      drawComposer();
      input.focus();
    };
    r.readAsDataURL(file);
  }
  document.addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dropping"); });
  document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("dropping"); });
  document.addEventListener("drop", (e) => {
    e.preventDefault();
    document.body.classList.remove("dropping");
    [...(e.dataTransfer?.files || [])].forEach(addImage);
  });

  // ---- the / menu, as in Claude Code: filtered as you type, arrows and Enter ---------------------------------------------
  function slashUpdate() {
    const v = input.value;
    const m = /^\/(\S*)$/.exec(v);
    if (!m) return slashClose();
    if (state.commands === null) { state.commands = []; vscode.postMessage({ type: "commands" }); }
    const q = m[1].toLowerCase();
    const items = (state.commands || []).filter((c) => c.name.slice(1).toLowerCase().includes(q))
      .sort((a, b) => (b.name.slice(1).toLowerCase().startsWith(q) ? 1 : 0) - (a.name.slice(1).toLowerCase().startsWith(q) ? 1 : 0));
    state.slash = { items, at: Math.min(state.slash ? state.slash.at : 0, Math.max(0, items.length - 1)) };
    drawSlash();
  }
  function drawSlash() {
    let menu = document.querySelector(".slash");
    if (!menu) { menu = el("div", "slash"); composer.appendChild(menu); }
    menu.innerHTML = "";
    const sl = state.slash;
    if (!sl.items.length) { menu.appendChild(el("div", "slash__empty", state.commands && state.commands.length ? "No matching command" : "Loading commands…")); return; }
    sl.items.forEach((c, i) => {
      const item = el("div", "slash__item" + (i === sl.at ? " on" : ""));
      item.appendChild(el("span", "slash__name", c.name + (c.hint ? " " + c.hint : "")));
      item.appendChild(el("span", "slash__what", c.description || ""));
      if (c.source && c.source !== "built in") item.appendChild(el("span", "slash__src", c.source));
      item.onmousedown = (e) => { e.preventDefault(); slashPick(c); };
      item.onmouseenter = () => { sl.at = i; menu.querySelectorAll(".slash__item").forEach((x, j) => x.classList.toggle("on", j === i)); };
      menu.appendChild(item);
    });
    const on = menu.querySelector(".on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }
  function slashKey(e) {
    const sl = state.slash;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (sl.items.length) sl.at = (sl.at + (e.key === "ArrowDown" ? 1 : -1) + sl.items.length) % sl.items.length;
      drawSlash();
      return true;
    }
    if ((e.key === "Enter" || e.key === "Tab") && !e.shiftKey && sl.items.length) { e.preventDefault(); slashPick(sl.items[sl.at], e.key === "Tab"); return true; }
    if (e.key === "Escape") { e.preventDefault(); slashClose(); return true; }
    return false;
  }
  function slashPick(c, onlyFill) {
    slashClose();
    if (c.hint || onlyFill) { input.value = c.name + " "; input.focus(); return; }  // it takes an argument: type it, then Enter
    input.value = c.name;
    send();
  }
  function slashClose() {
    state.slash = null;
    const menu = document.querySelector(".slash");
    if (menu) menu.remove();
  }

  function userMessage(m) {
    state.current = null;
    const u = el("div", "user");
    u.appendChild(el("div", "", m.text));
    if (m.images && m.images.length) u.appendChild(el("div", "context", "🖼 " + m.images.join(", ")));
    if (m.context) u.appendChild(el("div", "context", m.context));
    log.appendChild(u);
    log.scrollTop = log.scrollHeight;
  }

  // ---- from the extension ------------------------------------------------------------------------------------------------
  window.addEventListener("message", (event) => {
    const m = event.data;
    if (m.type === "update") onUpdate(m.update);
    else if (m.type === "user") userMessage(m);
    else if (m.type === "history") {  // a session reopened: every message and step as it was shown
      for (const item of m.items || []) {
        if (item.kind === "user_msg") userMessage(item);
        else onUpdate(item);
      }
      state.live = 0;
      for (const id in state.cards) state.cards[id].row.classList.remove("running");  // nothing from then is still running
      state.current = null;
      if (m.context != null) { state.context = m.context; state.window = m.window || state.window; drawComposer(); }
      log.scrollTop = log.scrollHeight;
    } else if (m.type === "permission") permission(m);
    else if (m.type === "permissionDone") permissionDone(m);
    else if (m.type === "status") {
      if (m.working && !state.working) Object.assign(state, { started: Date.now(), out: 0, live: 0, base: null });
      Object.assign(state, { working: m.working, mode: m.mode || state.mode, model: m.model, modes: m.modes || state.modes });
      drawBusy(); drawComposer();
    }
    else if (m.type === "done") { state.current = null; if (m.stopReason === "cancelled") { const s = step("error"); s.body.appendChild(el("div", "muted", "Interrupted · tell XENIO what to do instead")); } }
    else if (m.type === "error") { const s = step("error"); s.body.appendChild(el("div", "muted", m.text)); }
    else if (m.type === "system") {
      state.current = null;
      const s = step("note");
      if (m.title) s.body.appendChild(el("div", "head", m.title));
      if (m.markdown) { const d = el("div", "sum"); d.innerHTML = md(m.text); s.body.appendChild(d); } else s.body.appendChild(el("div", "muted", m.text));
    }
    else if (m.type === "commands") { state.commands = m.commands || []; if (state.slash) slashUpdate(); }
    else if (m.type === "image") { state.images.push({ name: m.name, mime: m.mime, data: m.data }); drawComposer(); input.focus(); }
    else if (m.type === "clear") { log.innerHTML = ""; state.cards = {}; state.current = null; state.context = 0; drawComposer(); }
    else if (m.type === "insert") { input.value += m.text; input.focus(); }
    else if (m.type === "focus") input.focus();
    scroll();
  });
  drawComposer();
  vscode.postMessage({ type: "ready" });
})();
