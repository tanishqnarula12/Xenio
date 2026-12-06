import { describe, expect, it } from "vitest";
import { Rpc, RpcError } from "../src/rpc";

describe("the wire to XENIO Code's engine", () => {
  it("matches answers to requests even when lines arrive in pieces", async () => {
    const sent: any[] = [];
    const rpc = new Rpc((l) => sent.push(JSON.parse(l)), () => null, () => undefined);
    const p = rpc.request("session/new", { cwd: "/p" });
    expect(sent[0]).toEqual({ jsonrpc: "2.0", id: 1, method: "session/new", params: { cwd: "/p" } });
    rpc.feed('{"jsonrpc":"2.0","id":1,"res');
    rpc.feed('ult":{"sessionId":"xc-1"}}\n');
    await expect(p).resolves.toEqual({ sessionId: "xc-1" });
  });

  it("answers the engine's requests (a permission question) and passes on its notifications", async () => {
    const sent: any[] = [];
    const notes: any[] = [];
    const rpc = new Rpc((l) => sent.push(JSON.parse(l)), async (m, p) => ({ outcome: m === "session/request_permission" && p.tool === "Edit" ? "allow_once" : "deny" }),
                        (m, p) => notes.push([m, p]));
    rpc.feed('{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"s","update":{"kind":"text","text":"hi"}}}\n');
    rpc.feed('{"jsonrpc":"2.0","id":"x1","method":"session/request_permission","params":{"tool":"Edit"}}\n');
    await new Promise((r) => setTimeout(r, 0));
    expect(notes).toEqual([["session/update", { sessionId: "s", update: { kind: "text", text: "hi" } }]]);
    expect(sent).toEqual([{ jsonrpc: "2.0", id: "x1", result: { outcome: "allow_once" } }]);
  });

  it("turns engine errors into errors, and a stopped engine fails every wait at once", async () => {
    const rpc = new Rpc(() => undefined, () => null, () => undefined);
    const p = rpc.request("session/prompt", {});
    rpc.feed('{"jsonrpc":"2.0","id":1,"error":{"code":-32001,"message":"this session is already working"}}\n');
    await expect(p).rejects.toMatchObject({ code: -32001 });
    const q = rpc.request("session/prompt", {});
    rpc.close();
    await expect(q).rejects.toBeInstanceOf(RpcError);
    await expect(rpc.request("x", {})).rejects.toThrow("not running");
  });

  it("an unknown method from the engine gets an error answer, never silence", async () => {
    const sent: any[] = [];
    const rpc = new Rpc((l) => sent.push(JSON.parse(l)), () => { throw Object.assign(new Error("no such method"), { code: -32601 }); }, () => undefined);
    rpc.feed('{"jsonrpc":"2.0","id":7,"method":"nope","params":{}}\n');
    await new Promise((r) => setTimeout(r, 0));
    expect(sent[0].error).toEqual({ code: -32601, message: "no such method" });
  });
});
