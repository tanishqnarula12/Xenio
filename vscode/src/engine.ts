/**
 * XENIO Code's engine for this workspace: `xenio code --stdio`, one process, spoken to over JSON-RPC (src/rpc.ts).
 * It tells the engine this editor can answer questions (permissions), apply changes itself (applyEdit: undoable
 * here) and answer editor questions (editorTools: Problems, definitions, references).
 */
import { ChildProcess, spawn } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";
import { applyEdit, diagnostics, locate } from "./editor";
import { Rpc } from "./rpc";

export const PROTOCOL_VERSION = 1;

export interface PermissionAsk {
  sessionId: string;
  tool: string;
  target: string;
  summary: string;
  args: any;
  options: string[];
}

export interface EngineEvents {
  update(update: any): void;
  permission(ask: PermissionAsk): Promise<string>;
  stopped(why: string): void;
  /** the session in use changed (new or loaded): remembered for this folder, so reopening shows it again */
  session?(id: string): void;
}

/** The launcher: the setting, else `xenio` on PATH, else where the installer puts it (~/.local/bin, on Windows XENIO's own folder). Null when none is found. */
export function findLauncher(setting: string, envPath = process.env.PATH ?? "", home = os.homedir(), windows = process.platform === "win32"): string | null {
  const exists = (p: string) => { try { fs.accessSync(p, fs.constants.X_OK); return true; } catch { return false; } };
  if (setting) return exists(setting) ? setting : null;
  for (const dir of envPath.split(path.delimiter)) {
    if (dir && exists(path.join(dir, windows ? "xenio.cmd" : "xenio"))) return path.join(dir, windows ? "xenio.cmd" : "xenio");
  }
  if (windows) {  // an editor that was open during the install does not have the new PATH yet
    const own = path.join(process.env.LOCALAPPDATA ?? path.join(home, "AppData", "Local"), "xenio-app", "bin", "xenio.cmd");
    return exists(own) ? own : null;
  }
  const local = path.join(home, ".local", "bin", "xenio");
  return exists(local) ? local : null;
}

/** What to start for `xenio code --stdio`. Node starts no .cmd file by itself, so on Windows it is what xenio.cmd would start: XENIO's Python with bin/words.py. */
export function engineCommand(launcher: string, root: string): { file: string; args: string[]; env: Record<string, string> } {
  const args = ["code", "--stdio", "--cwd", root];
  if (!launcher.toLowerCase().endsWith(".cmd")) return { file: launcher, args, env: {} };
  const bin = path.dirname(launcher);
  const home = path.dirname(bin);
  return { file: path.join(home, ".venv", "Scripts", "python.exe"), args: ["-P", path.join(bin, "words.py"), ...args], env: { PYTHONPATH: home, PYTHONUTF8: "1" } };
}

export class Engine {
  private proc: ChildProcess | null = null;
  private rpc: Rpc | null = null;
  private stderr = "";
  sessionId = "";
  model = "";
  mode = "default";
  working = false;

  constructor(private root: string, private launcher: string, private events: EngineEvents, private log: vscode.OutputChannel) {}

  get running(): boolean {
    return this.proc !== null && this.proc.exitCode === null;
  }

  async start(): Promise<void> {
    if (this.running) return;
    this.stderr = "";
    const { file, args, env } = engineCommand(this.launcher, this.root);
    const proc = spawn(file, args, { cwd: this.root, env: { ...process.env, ...env }, windowsHide: true });
    this.proc = proc;
    const rpc = new Rpc((line) => proc.stdin?.write(line), (m, p) => this.onRequest(m, p), (m, p) => this.onNotify(m, p));
    this.rpc = rpc;
    proc.stdout?.setEncoding("utf8");
    proc.stdout?.on("data", (d: string) => rpc.feed(d));
    proc.stderr?.setEncoding("utf8");
    proc.stderr?.on("data", (d: string) => { this.stderr = (this.stderr + d).slice(-4000); this.log.append(d); });
    proc.on("exit", (code) => {
      rpc.close();
      this.proc = null;
      this.sessionId = "";
      this.working = false;
      this.events.stopped(code === 0 ? "XENIO Code's engine stopped" : `XENIO Code's engine stopped (exit ${code}). ${this.stderr.trim().split("\n").slice(-2).join(" ")}`);
    });
    proc.on("error", (err) => this.events.stopped(`XENIO Code could not start: ${err.message}`));
    const init = await rpc.request("initialize", {
      protocolVersion: PROTOCOL_VERSION, clientInfo: { name: "xenio-vscode", version: "0.1.0" },
      capabilities: { permissions: true, applyEdit: true, editorTools: true },
    }, 30000);
    this.log.appendLine(`engine: ${init?.serverInfo?.name} ${init?.serverInfo?.version}, tools ${init?.capabilities?.tools?.join(", ")}`);
  }

  async newSession(mode?: string, model?: string): Promise<void> {
    await this.start();
    const params: any = { cwd: this.root };
    if (mode) params.mode = mode;
    if (model) params.model = model;
    const s = await this.rpc!.request("session/new", params, 30000);
    this.sessionId = s.sessionId;
    this.events.session?.(s.sessionId);
    this.model = s.model;
    this.mode = s.mode;
  }

  async load(sessionId: string): Promise<any> {
    await this.start();
    const s = await this.rpc!.request("session/load", { sessionId }, 30000);
    this.sessionId = s.sessionId;
    this.events.session?.(s.sessionId);
    this.model = s.model;
    this.mode = s.mode;
    return s;
  }

  async list(): Promise<any[]> {
    await this.start();
    return (await this.rpc!.request("session/list", { cwd: this.root }, 15000)).sessions ?? [];
  }

  async prompt(text: string, images: { name: string; mime: string; data: string }[] = []): Promise<any> {
    this.working = true; // before anything is awaited: the panel reads it right after calling this
    try {
      if (!this.sessionId) await this.newSession(vscode.workspace.getConfiguration("xenio").get("mode") || undefined,
                                                vscode.workspace.getConfiguration("xenio").get("model") || undefined);
      const params: any = { sessionId: this.sessionId, text };
      if (images.length) params.images = images;
      return await this.rpc!.request("session/prompt", params);
    } finally {
      this.working = false;
    }
  }

  /** Milestone 7: the job goes to XENIO's War Room; its progress arrives as session/update events. */
  async team(request: string, mode = ""): Promise<any> {
    this.working = true; // before anything is awaited: the panel reads it right after calling this
    try {
      if (!this.sessionId) await this.newSession(vscode.workspace.getConfiguration("xenio").get("mode") || undefined,
                                                vscode.workspace.getConfiguration("xenio").get("model") || undefined);
      const params: any = { sessionId: this.sessionId, request };
      if (mode) params.mode = mode;
      return await this.rpc!.request("session/team", params);
    } finally {
      this.working = false;
    }
  }

  async stop(): Promise<void> {
    if (this.sessionId && this.rpc) await this.rpc.request("session/cancel", { sessionId: this.sessionId }, 10000).catch(() => undefined);
  }

  async setMode(mode: string): Promise<void> {
    if (!this.sessionId) await this.newSession(mode);
    else await this.rpc!.request("session/set_mode", { sessionId: this.sessionId, mode }, 10000);
    this.mode = mode;
  }

  async setModel(model: string): Promise<number | null> {
    if (!this.sessionId) await this.newSession(undefined, model);
    const r = await this.rpc!.request("session/set_model", { sessionId: this.sessionId, model }, 90000);
    this.model = model;
    return r?.probeSeconds ?? null;
  }

  async models(): Promise<any[]> {
    await this.start();
    return (await this.rpc!.request("models/list", {}, 15000)).models ?? [];
  }

  /** Every slash command: the built-in ones and this project's / your own (.xenio/commands). */
  async commands(): Promise<{ name: string; description: string; hint?: string; source: string }[]> {
    await this.start();
    return (await this.rpc!.request("commands/list", { cwd: this.root }, 15000)).commands ?? [];
  }

  /** Runs a slash command: {reply} to show, or {prompt} to send as your message. */
  async command(text: string): Promise<{ reply?: string; prompt?: string }> {
    if (!this.sessionId) await this.newSession(vscode.workspace.getConfiguration("xenio").get("mode") || undefined,
                                              vscode.workspace.getConfiguration("xenio").get("model") || undefined);
    return this.rpc!.request("session/command", { sessionId: this.sessionId, text }, 120000);
  }

  async checkpoints(): Promise<any[]> {
    if (!this.sessionId) return [];
    return (await this.rpc!.request("session/checkpoints", { sessionId: this.sessionId }, 10000)).checkpoints ?? [];
  }

  async rewind(index: number, code: boolean, conversation: boolean): Promise<any> {
    return this.rpc!.request("session/rewind", { sessionId: this.sessionId, index, code, conversation }, 30000);
  }

  dispose(): void {
    this.rpc?.close();
    this.proc?.kill();
    this.proc = null;
  }

  private async onRequest(method: string, params: any): Promise<any> {
    switch (method) {
      case "session/request_permission":
        return { outcome: await this.events.permission(params as PermissionAsk) };
      case "workspace/applyEdit":
        return applyEdit(params);
      case "editor/diagnostics":
        return diagnostics(params);
      case "editor/definition":
        return locate("definition", params);
      case "editor/references":
        return locate("references", params);
      default:
        throw Object.assign(new Error(`no such method: ${method}`), { code: -32601 });
    }
  }

  private onNotify(method: string, params: any): void {
    if (method === "session/update" && params?.sessionId === this.sessionId) this.events.update(params.update);
  }
}
