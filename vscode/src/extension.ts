/**
 * XENIO Code for VS Code. One engine per workspace (`xenio code --stdio`), the chat panel in the sidebar, real diffs for
 * every change, the status bar, and commands: Cmd+Esc opens the chat, Cmd+Shift+Esc asks about your selection.
 */
import * as fs from "fs";
import * as vscode from "vscode";
import { Engine, findLauncher } from "./engine";
import { PROPOSED_SCHEME, ProposedContent } from "./editor";
import { ChatPanel, MODES, openPreview } from "./panel";

let engine: Engine | null = null;

export function activate(ctx: vscode.ExtensionContext): void {
  const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? "";
  const log = vscode.window.createOutputChannel("XENIO Code");
  const proposals = new ProposedContent();
  ctx.subscriptions.push(log, vscode.workspace.registerTextDocumentContentProvider(PROPOSED_SCHEME, proposals));

  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  status.command = "xenio.pickMode";
  ctx.subscriptions.push(status);
  const showStatus = () => {
    const mode = MODES.find((m) => m.id === (engine?.mode ?? vscode.workspace.getConfiguration("xenio").get("mode"))) ?? MODES[0];
    status.text = `$(sparkle) XENIO · ${mode.name}${engine?.working ? " $(loading~spin)" : ""}`;
    status.tooltip = `XENIO Code · ${engine?.model || "model chosen on first message"} · click to change the mode`;
    status.show();
    panel.status();
  };

  const getEngine = (): Engine | null => {
    if (engine) return engine;
    if (!root) {
      void vscode.window.showWarningMessage("XENIO Code works in a folder: open your project first.");
      return null;
    }
    const launcher = findLauncher(vscode.workspace.getConfiguration("xenio").get<string>("command", ""));
    if (!launcher) {
      void vscode.window.showErrorMessage("XENIO Code could not find the `xenio` launcher. Set xenio.command to XENIO's bin/xenio, or link it into ~/.local/bin.",
                                          "Open settings").then((pick) => pick && vscode.commands.executeCommand("workbench.action.openSettings", "xenio.command"));
      return null;
    }
    engine = new Engine(root, launcher, {
      update: (update) => {
        panel.post({ type: "update", update: withPicture(update) });
        if (update?.kind === "preview" && vscode.workspace.getConfiguration("xenio").get<boolean>("livePreview", true)) void openPreview(String(update.url));
      },
      permission: (ask) => panel.permission(ask),
      stopped: (why) => { panel.post({ type: "system", text: why }); showStatus(); },
      session: (id) => void ctx.workspaceState.update("xenio.session", id),
    }, log);
    return engine;
  };

  // What you saw, drawn again: on reopening VS Code (the folder's last session) and on /resume.
  const showHistory = (s: any) => {
    panel.post({ type: "clear" });
    panel.post({ type: "history", items: (s?.shown ?? []).map(withPicture), context: s?.context, window: s?.window });
  };
  let restored = false;
  const restore = async () => {
    if (restored || !root) return;
    restored = true;
    const id = ctx.workspaceState.get<string>("xenio.session");
    const e = id ? getEngine() : null;
    if (!e || e.sessionId) return;
    try {
      showHistory(await e.load(id!));
      showStatus();
    } catch (err: any) {
      log.appendLine(`could not reopen session ${id}: ${err?.message ?? err}`);  // deleted or moved: start fresh
      void ctx.workspaceState.update("xenio.session", undefined);
    }
  };
  const panel = new ChatPanel(ctx, getEngine, root, proposals, () => showStatus(), () => void restore());
  ctx.subscriptions.push(vscode.window.registerWebviewViewProvider("xenio.chat", panel, { webviewOptions: { retainContextWhenHidden: true } }));

  const command = (id: string, fn: () => unknown) => ctx.subscriptions.push(vscode.commands.registerCommand(id, async () => {
    try {
      await fn();
    } catch (err: any) {
      void vscode.window.showErrorMessage(`XENIO Code: ${err?.message ?? err}`);
    }
  }));

  command("xenio.focus", () => vscode.commands.executeCommand("xenio.chat.focus"));
  command("xenio.askSelection", async () => {
    await vscode.commands.executeCommand("xenio.chat.focus");
    panel.post({ type: "focus" });  // the selection goes with your next message
  });
  command("xenio.stop", () => getEngine()?.stop());
  command("xenio.newSession", async () => {
    const e = getEngine();
    if (!e) return;
    await e.newSession(vscode.workspace.getConfiguration("xenio").get("mode") || undefined, vscode.workspace.getConfiguration("xenio").get("model") || undefined);
    panel.post({ type: "clear" });
    showStatus();
  });
  command("xenio.resume", async () => {
    const e = getEngine();
    if (!e) return;
    const sessions = await e.list();
    if (!sessions.length) return void vscode.window.showInformationMessage("No earlier XENIO Code sessions in this folder.");
    const pick = await vscode.window.showQuickPick(sessions.map((s: any) => ({ label: s.title || "(untitled)", description: `${s.messages} messages`,
                                                                            detail: new Date(s.updated * 1000).toLocaleString(), id: s.id })),
                                                   { placeHolder: "Resume a session" });
    if (!pick) return;
    const s = await e.load((pick as any).id);
    showHistory(s);
    panel.post({ type: "system", text: `Resumed “${pick.label}”` });
    showStatus();
  });
  command("xenio.pickMode", async () => {
    const current = engine?.mode ?? "default";
    const pick = await vscode.window.showQuickPick(MODES.map((m) => ({ label: `${m.icon}  ${m.name}`, description: m.id === current ? "✓" : "", detail: m.what, id: m.id })),
                                                   { placeHolder: "Mode (Shift+Tab in the terminal)" });
    if (!pick) return;
    const e = getEngine();
    await e?.setMode((pick as any).id);
    showStatus();
  });
  command("xenio.pickModel", async () => {
    const e = getEngine();
    if (!e) return;
    const models = await e.models();
    const pick = await vscode.window.showQuickPick(models.map((m: any) => ({ label: m.id, description: m.seconds ? `~${m.seconds}s` : "",
                                                                          detail: [m.provider, m.expires ? "free, may expire" : "does not expire", m.note].filter(Boolean).join(" · ") })),
                                                   { placeHolder: "Model: it is checked with a real tool call before switching" });
    if (!pick) return;
    const secs = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: `Checking ${pick.label}…` },
                                                  () => e.setModel(pick.label));
    void vscode.window.showInformationMessage(`XENIO Code now uses ${pick.label}${secs ? ` (a tool call took ${secs}s)` : ""}.`);
    showStatus();
  });
  command("xenio.rewind", async () => {
    const e = getEngine();
    if (!e) return;
    const cps = (await e.checkpoints()).reverse();
    if (!cps.length) return void vscode.window.showInformationMessage("Nothing to go back to yet.");
    const pick = await vscode.window.showQuickPick(cps.map((c: any) => ({ label: c.prompt || "(empty)", description: `${c.files.length} file${c.files.length === 1 ? "" : "s"}`,
                                                                       detail: c.files.join(", "), index: c.index })), { placeHolder: "Go back to before…" });
    if (!pick) return;
    const how = await vscode.window.showQuickPick(["Restore code and conversation", "Restore conversation only", "Restore code only"], { placeHolder: "What should go back?" });
    if (!how) return;
    const r = await e.rewind((pick as any).index, how !== "Restore conversation only", how !== "Restore code only");
    const lines = [...r.restored.map((f: string) => `restored ${f}`), ...r.removed.map((f: string) => `removed ${f}`),
                   ...r.keptYours.map((f: string) => `kept ${f} (you changed it since)`)];
    panel.post({ type: "system", text: `Rewound${lines.length ? ": " + lines.join(", ") : ""}${r.conversation ? ` · conversation back to ${r.messages} messages` : ""}` });
  });
  showStatus();
}

export function deactivate(): void {
  engine?.dispose();
  engine = null;
}

/** A Screenshot's PNG, read here and sent to the panel as data (the panel loads nothing from disk or the network). Only
 *  XENIO Code's own previews folder, and at most 6 MB. */
function withPicture(update: any): any {
  if (update?.kind !== "image_preview" || typeof update.path !== "string" || !update.path.includes("/xenio-code-previews/")) return update;
  try {
    const data = fs.readFileSync(update.path);
    return data.length <= 6 * 1024 * 1024 ? { ...update, data: data.toString("base64") } : update;
  } catch {
    return update;
  }
}
