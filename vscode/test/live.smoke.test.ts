import { spawn } from "child_process";
import * as os from "os";
import { expect, it, vi } from "vitest";
import { Rpc } from "../src/rpc";

vi.mock("vscode", () => ({}));

it.runIf(process.env.XENIO_SMOKE === "1")("the real engine starts from ~/.local/bin/xenio and talks to the extension's client", async () => {
  const { findLauncher } = await import("../src/engine");
  const launcher = findLauncher("", "", os.homedir());
  expect(launcher).toBeTruthy();
  const cwd = process.env.SMOKE_DIR!;
  const proc = spawn(launcher!, ["code", "--stdio", "--cwd", cwd], { cwd });
  const rpc = new Rpc((l) => proc.stdin.write(l), async () => ({}), () => undefined);
  proc.stdout.setEncoding("utf8");
  proc.stdout.on("data", (d: string) => rpc.feed(d));
  const init = await rpc.request("initialize", { protocolVersion: 1, capabilities: { permissions: true, applyEdit: true, editorTools: true } }, 30000);
  expect(init.capabilities.tools).toContain("Diagnostics");
  const s = await rpc.request("session/new", { cwd, mode: "plan" }, 30000);
  expect(s.mode).toBe("plan");
  const models = await rpc.request("models/list", {}, 15000);
  console.log("SMOKE engine", JSON.stringify(init.serverInfo), "session", s.sessionId, s.model, "models", models.models.length);
  proc.kill();
}, 60000);
