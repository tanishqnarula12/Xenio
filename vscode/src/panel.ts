/**
 * The XENIO Code chat panel (a webview in the sidebar), inspired by Claude Code's: your message in a box, a timeline of
 * what XENIO does (a dot per step, the tool and its file, a one-line summary, a preview), questions as cards with
 * buttons, and an input box with attach, commands, the context ring, the model and the mode.
 */
import * as crypto from "crypto";
import * as path from "path";
import * as vscode from "vscode";
import { Engine, PermissionAsk } from "./engine";
import { editorContext, ProposedContent, showProposal } from "./editor";
import { lineCounts, proposed } from "./proposal";

export const MODES: { id: string; name: string; what: string; icon: string }[] = [
  { id: "default", name: "Manual", what: "Asks before edits and most commands", icon: "✋" },
  { id: "accept_edits", name: "Accept edits", what: "Edits project files without asking", icon: "</>" },
  { id: "plan", name: "Plan", what: "Explores and presents a plan before editing", icon: "▤" },
  { id: "auto", name: "Auto", what: "Runs what it judges lower-risk, blocks the rest, rarely asks", icon: "ϟ" },
];

export class ChatPanel implements vscode.WebviewViewProvider {
  view?: vscode.WebviewView;
  private answers = new Map<string, (outcome: string) => void>();
  private queue: any[] = [];
  private asked = 0;

  constructor(private ctx: vscode.ExtensionContext, private engine: () => Engine | null, private root: string, private proposals: ProposedContent,
              private onStatus: () => void, private onReady: () => void = () => undefined) {}

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    const media = vscode.Uri.joinPath(this.ctx.extensionUri, "media");
    view.webview.options = { enableScripts: true, localResourceRoots: [media] };
    const nonce = crypto.randomBytes(16).toString("base64");
    const css = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "panel.css"));
    const js = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "panel.js"));
    const mdjs = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "markdown.js"));
    view.webview.html = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src ${view.webview.cspSource}; script-src 'nonce-${nonce}';">
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="${css}"></head>
<body><main id="log" aria-live="polite"></main><div id="composer"></div><script nonce="${nonce}" src="${mdjs}"></script><script nonce="${nonce}" src="${js}"></script></body></html>`;
    view.webview.onDidReceiveMessage((m) => this.onMessage(m));
  }

  post(msg: any): void {
    if (this.view) void this.view.webview.postMessage(msg);
    else this.queue.push(msg);
  }

  status(): void {
    const e = this.engine();
    this.post({ type: "status", working: !!e?.working, mode: e?.mode ?? vscode.workspace.getConfiguration("xenio").get("mode"),
                model: e?.model || vscode.workspace.getConfiguration("xenio").get("model") || "", modes: MODES });
  }

  // ---- what XENIO asks: shown as a card (and the diff, for a change); answered by your click ---------------------------

  async permission(ask: PermissionAsk): Promise<string> {
    const id = `q${++this.asked}`;
    let counts: { added: number; removed: number } | null = null;
    let error = "";
    if (["Edit", "MultiEdit", "Write"].includes(ask.tool)) {
      const shown = await showProposal(this.proposals, ask.tool, ask.args ?? {}, this.root, id);
      if (shown?.error) error = shown.error;
      try {
        const file = vscode.Uri.file(path.isAbsolute(ask.args?.path ?? "") ? ask.args.path : path.join(this.root, ask.args?.path ?? ""));
        const before = Buffer.from(await vscode.workspace.fs.readFile(file)).toString("utf8");
        const after = proposed(ask.tool, ask.args ?? {}, before);
        if (!(after instanceof Error)) counts = lineCounts(before, after);
      } catch {
        if (ask.tool === "Write") counts = { added: String(ask.args?.content ?? "").split("\n").length, removed: 0 };
      }
    }
    this.post({ type: "permission", id, tool: ask.tool, target: ask.target, summary: ask.summary, args: ask.args, counts, error });
    if (!this.view?.visible) {  // the panel is hidden: ask where you are too
      const pick = await vscode.window.showInformationMessage(`XENIO wants to ${ask.tool === "Bash" ? "run: " + ask.target : ask.tool + " " + ask.target}`, "Allow", "Deny");
      if (pick && this.answers.has(id)) {
        this.answers.get(id)!(pick === "Allow" ? "allow_once" : "deny");
      } else if (pick) {
        return pick === "Allow" ? "allow_once" : "deny";
      }
    }
    const outcome = await new Promise<string>((resolve) => this.answers.set(id, resolve));
    this.answers.delete(id);
    this.post({ type: "permissionDone", id, outcome });
    return outcome;
  }

  // ---- what the panel sends -----------------------------------------------------------------------------------------

  private async onMessage(m: any): Promise<void> {
    const e = this.engine();
    switch (m.type) {
      case "ready":
        for (const q of this.queue.splice(0)) this.post(q);
        this.status();
        this.onReady();  // the last session in this folder, drawn again
        return;
      case "send":
        return this.send(String(m.text ?? ""), Array.isArray(m.images) ? m.images : []);
      case "commands":
        try {
          this.post({ type: "commands", commands: e ? await e.commands() : [] });
        } catch (err: any) {
          this.post({ type: "commands", commands: [], error: String(err?.message ?? err) });
        }
        return;
      case "stop":
        await e?.stop();
        return;
      case "answer": {
        const done = this.answers.get(m.id);
        if (!done) return;
        if (m.outcome === "accept_all") {
          await e?.setMode("accept_edits");
          this.onStatus();
          done("allow_once");
        } else done(m.outcome);
        return;
      }
      case "mode":
        await e?.setMode(m.mode);
        this.onStatus();
        return;
      case "command":
        await vscode.commands.executeCommand(m.command);
        return;
      case "link":
        if (/^https?:\/\//.test(String(m.href))) await vscode.env.openExternal(vscode.Uri.parse(m.href));
        return;
      case "openPreview":
        return openPreview(String(m.url ?? ""));
      case "openImage":  // a Screenshot, full size in VS Code's image viewer
        if (typeof m.path === "string" && m.path.includes("/xenio-code-previews/") && m.path.endsWith(".png"))
          await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(m.path), { preview: true });
        return;
      case "open":
        if (m.path) await vscode.window.showTextDocument(vscode.Uri.file(path.isAbsolute(m.path) ? m.path : path.join(this.root, m.path)), { preview: true });
        return;
      case "attach": {
        const how = await vscode.window.showQuickPick(["$(file) A file from this project (@)", "$(file-media) An image"], { placeHolder: "Attach" });
        if (!how) return;
        if (how.includes("image")) {
          const picked = await vscode.window.showOpenDialog({ canSelectMany: true, filters: { Images: ["png", "jpg", "jpeg", "gif", "webp"] } });
          for (const f of picked ?? []) {
            const data = Buffer.from(await vscode.workspace.fs.readFile(f)).toString("base64");
            const ext = path.extname(f.fsPath).slice(1).toLowerCase();
            this.post({ type: "image", name: path.basename(f.fsPath), mime: `image/${ext === "jpg" ? "jpeg" : ext}`, data });
          }
          return;
        }
        const files = await vscode.workspace.findFiles("**/*", "**/{node_modules,.git,.venv,dist,build}/**", 4000);
        const pick = await vscode.window.showQuickPick(files.map((f) => vscode.workspace.asRelativePath(f)).sort(), { placeHolder: "Attach a file (@)" });
        if (pick) this.post({ type: "insert", text: `@${pick} ` });
        return;
      }
    }
  }

  /** /team [plan|review|explain|test] <job>: XENIO's War Room does it in its own copy; one diff comes back. */
  async team(arg: string): Promise<void> {
    const e = this.engine();
    if (!e) return;
    const first = arg.split(/\s+/)[0];
    const mode = ["plan", "review", "explain", "test"].includes(first) ? first : "";
    const job = mode ? arg.slice(first.length).trim() : arg;
    if (!job) return void this.post({ type: "system", text: "/team <the job> · /team plan|review|explain|test <the job>" });
    this.post({ type: "user", text: `/team ${arg}`, context: "" });
    const running = e.team(job, mode); // marks the engine working at once, so the status below shows the Stop button
    this.onStatus();
    void vscode.commands.executeCommand("setContext", "xenio.working", true);
    try {
      const done = await running;
      this.post({ type: "done", stopReason: done?.status === "cancelled" ? "cancelled" : "end_turn" });
    } catch (err: any) {
      this.post({ type: "error", text: String(err?.message ?? err) });
    } finally {
      void vscode.commands.executeCommand("setContext", "xenio.working", false);
      this.onStatus();
    }
  }

  async send(text: string, images: { name: string; mime: string; data: string }[] = []): Promise<void> {
    const e = this.engine();
    if (!e || (!text.trim() && !images.length)) return;
    const shown = text.trim();
    if (text.trim().startsWith("/") && !images.length) {
      const cmd = text.trim().split(/\s+/)[0];
      const map: Record<string, string> = { "/model": "xenio.pickModel", "/mode": "xenio.pickMode", "/clear": "xenio.newSession",
                                           "/resume": "xenio.resume", "/rewind": "xenio.rewind" };
      if (map[cmd]) return void vscode.commands.executeCommand(map[cmd]);
      if (cmd === "/team") return this.team(text.trim().slice(5).trim());
      try {
        const r = await e.command(text.trim());
        if (r.reply !== undefined) return void this.post({ type: "system", text: r.reply, title: cmd, markdown: true });
        if (r.prompt) text = r.prompt;
      } catch (err: any) {
        return void this.post({ type: "error", text: String(err?.message ?? err) });
      }
    }
    if (!text.trim()) text = "Look at the attached image.";
    const include = vscode.workspace.getConfiguration("xenio").get<boolean>("includeSelection", true);
    const context = include ? editorContext(this.root) : null;
    this.post({ type: "user", text: shown || text, context: context?.label ?? "", images: images.map((i) => i.name) });
    const running = e.prompt(text + (context?.text ?? ""), images); // marks the engine working at once, so the status below shows the Stop button
    this.onStatus();
    void vscode.commands.executeCommand("setContext", "xenio.working", true);
    try {
      const done = await running;
      this.post({ type: "done", stopReason: done?.stopReason, usage: done?.usage });
    } catch (err: any) {
      this.post({ type: "error", text: String(err?.message ?? err) });
    } finally {
      void vscode.commands.executeCommand("setContext", "xenio.working", false);
      this.onStatus();
    }
  }
}

/** A live preview beside your code, in VS Code's own browser (Simple Browser). Only an address on this Mac. */
export async function openPreview(url: string): Promise<void> {
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/|$)/.test(url)) return;
  try {
    await vscode.commands.executeCommand("simpleBrowser.api.open", vscode.Uri.parse(url), { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true });
  } catch {
    await vscode.env.openExternal(vscode.Uri.parse(url));  // an editor without Simple Browser: your own browser
  }
}
