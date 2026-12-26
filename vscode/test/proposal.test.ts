import { describe, expect, it, vi } from "vitest";
import { lineCounts, proposed, symbolColumn } from "../src/proposal";

vi.mock("vscode", () => ({}));

describe("the diff you approve is the change that will be made", () => {
  const file = "def add(a, b):\n    return a - b\n";
  it("Edit replaces exact text once, as the engine does", () => {
    expect(proposed("Edit", { old_string: "a - b", new_string: "a + b" }, file)).toBe("def add(a, b):\n    return a + b\n");
    expect(proposed("Edit", { old_string: "nope", new_string: "x" }, file)).toBeInstanceOf(Error);
    expect((proposed("Edit", { old_string: "a", new_string: "x" }, file) as Error).message).toMatch(/appears \d+ times/);
    expect(proposed("Edit", { old_string: "a", new_string: "x", replace_all: true }, "a a")).toBe("x x");
    expect(proposed("Edit", { old_string: "a - b", new_string: "$& and $1" }, file)).toContain("$& and $1");  // no regex surprises
  });
  it("MultiEdit applies in order; Write replaces; a missing file can only be written", () => {
    expect(proposed("MultiEdit", { edits: [{ old_string: "add", new_string: "plus" }, { old_string: "-", new_string: "+" }] }, file)).toBe("def plus(a, b):\n    return a + b\n");
    expect(proposed("Write", { content: "new" }, null)).toBe("new");
    expect(proposed("Edit", { old_string: "a", new_string: "b" }, null)).toBeInstanceOf(Error);
  });
  it("counts lines added and removed, and finds a symbol on its line", () => {
    expect(lineCounts(file, "def add(a, b):\n    return a + b\n")).toEqual({ added: 1, removed: 1 });
    expect(symbolColumn("    total = add_numbers(a, b)", "add_numbers")).toBe(17);  // starts at 12, 11 long: its middle
    expect(symbolColumn("nothing here", "add")).toBe(-1);
  });
});

describe("finding the launcher", () => {
  it("uses the setting, then PATH, then ~/.local/bin", async () => {
    const fs = await import("fs");
    const os = await import("os");
    const path = await import("path");
    const { findLauncher } = await import("../src/engine");
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "xl-"));
    const bin = path.join(dir, "xenio");
    fs.writeFileSync(bin, "#!/bin/sh\n", { mode: 0o755 });
    expect(findLauncher(bin, "", dir)).toBe(bin);
    expect(findLauncher("/nope/xenio", dir, dir)).toBeNull();
    expect(findLauncher("", dir, "/nowhere")).toBe(bin);
    fs.mkdirSync(path.join(dir, ".local", "bin"), { recursive: true });
    fs.copyFileSync(bin, path.join(dir, ".local", "bin", "xenio"));
    fs.chmodSync(path.join(dir, ".local", "bin", "xenio"), 0o755);
    expect(findLauncher("", "", dir)).toBe(path.join(dir, ".local", "bin", "xenio"));
  });

  it("starts XENIO's Python itself on Windows, where Node starts no .cmd", async () => {
    const fs = await import("fs");
    const os = await import("os");
    const path = await import("path");
    const { engineCommand, findLauncher } = await import("../src/engine");
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "xw-"));
    const bin = path.join(home, "bin");
    fs.mkdirSync(bin);
    fs.writeFileSync(path.join(bin, "xenio"), "#!/bin/sh\n", { mode: 0o755 });
    fs.writeFileSync(path.join(bin, "xenio.cmd"), "@echo off\r\n", { mode: 0o755 });
    const found = findLauncher("", bin, "/nowhere", true);
    expect(found).toBe(path.join(bin, "xenio.cmd"));
    const { file, args, env } = engineCommand(found!, "/project");
    expect(file).toBe(path.join(home, ".venv", "Scripts", "python.exe"));
    expect(args).toEqual(["-P", path.join(bin, "words.py"), "code", "--stdio", "--cwd", "/project"]);
    expect(env.PYTHONPATH).toBe(home);
    expect(engineCommand("/x/xenio", "/project")).toEqual({ file: "/x/xenio", args: ["code", "--stdio", "--cwd", "/project"], env: {} });
  });
});
