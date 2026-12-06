import { describe, expect, it, vi } from "vitest";

vi.mock("vscode", () => ({ workspace: { getConfiguration: () => ({ get: () => undefined }) } }));

import { Engine } from "../src/engine";

/** The panel reads `working` right after it calls prompt()/team() to draw the Stop button (2026-12-06: it was
 * set too late, so the panel never showed Stop and Esc did nothing). */
describe("the engine says it is working as soon as a turn starts", () => {
  const engine = (session: string) => {
    const e = new Engine("/p", "xenio", { update() {}, permission: async () => "deny", stopped() {} }, { append() {} } as any);
    const asked: string[] = [];
    let finish: (v: any) => void = () => undefined;
    (e as any).rpc = { request: (method: string) => { asked.push(method); return new Promise((r) => { finish = r; }); } };
    (e as any).start = async () => undefined; // no real engine process in a test
    e.sessionId = session;
    return { e, asked, done: (v: any) => finish(v) };
  };

  for (const [name, start] of [["a prompt", (e: Engine) => e.prompt("hi")], ["a /team job", (e: Engine) => e.team("job")]] as const) {
    for (const session of ["xc-1", ""]) {
      it(`${name}${session ? "" : ", before the session exists"}`, async () => {
        const { e, asked, done } = engine(session);
        const running = start(e);
        expect(e.working).toBe(true); // before anything is awaited
        const tick = () => new Promise((r) => setTimeout(r, 0));
        await tick();
        if (!session) { expect(asked).toEqual(["session/new"]); done({ sessionId: "xc-2" }); await tick(); }
        expect(e.working).toBe(true);
        done({ stopReason: "end_turn" });
        await running;
        expect(e.working).toBe(false);
      });
    }
  }
});
