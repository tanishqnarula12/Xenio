/**
 * JSON-RPC 2.0, one JSON object per line: the same wire as XENIO Code's engine (app/code/protocol.py).
 * Both sides make requests: we ask the engine (session/prompt…); it asks us (session/request_permission,
 * workspace/applyEdit, editor/diagnostics…). Every request has an id; a notification has none and gets no answer.
 */

export type Handler = (method: string, params: any) => Promise<any> | any;

export class RpcError extends Error {
  constructor(public code: number, message: string, public data?: unknown) {
    super(message);
  }
}

export class Rpc {
  private nextId = 0;
  private waiting = new Map<string | number, { resolve: (v: any) => void; reject: (e: Error) => void; timer?: ReturnType<typeof setTimeout> }>();
  private buffer = "";
  private closed = false;

  /** `write` sends one line; `onRequest` answers the engine's requests; `onNotify` receives its notifications. */
  constructor(private write: (line: string) => void, private onRequest: Handler, private onNotify: (method: string, params: any) => void) {}

  /** Feed bytes from the engine's stdout (they may arrive in any pieces). */
  feed(chunk: string): void {
    this.buffer += chunk;
    let nl: number;
    while ((nl = this.buffer.indexOf("\n")) >= 0) {
      const line = this.buffer.slice(0, nl).trim();
      this.buffer = this.buffer.slice(nl + 1);
      if (line) this.dispatch(line);
    }
  }

  request<T = any>(method: string, params: object, timeoutMs?: number): Promise<T> {
    if (this.closed) return Promise.reject(new RpcError(-32000, "XENIO Code's engine is not running"));
    const id = ++this.nextId;
    return new Promise<T>((resolve, reject) => {
      const entry: { resolve: (v: any) => void; reject: (e: Error) => void; timer?: ReturnType<typeof setTimeout> } = { resolve, reject };
      if (timeoutMs) entry.timer = setTimeout(() => { this.waiting.delete(id); reject(new RpcError(-32001, `${method} took too long`)); }, timeoutMs);
      this.waiting.set(id, entry);
      this.send({ id, method, params });
    });
  }

  /** Cancel one of our requests: the engine answers it with -32800 and stops what it started. */
  cancel(id: number): void {
    this.send({ method: "$/cancel", params: { id } });
  }

  get lastId(): number {
    return this.nextId;
  }

  notify(method: string, params: object): void {
    this.send({ method, params });
  }

  /** The engine stopped: every waiting request fails at once, never hangs. */
  close(why = "XENIO Code's engine stopped"): void {
    this.closed = true;
    for (const [, w] of this.waiting) {
      if (w.timer) clearTimeout(w.timer);
      w.reject(new RpcError(-32000, why));
    }
    this.waiting.clear();
  }

  private send(msg: object): void {
    this.write(JSON.stringify({ jsonrpc: "2.0", ...msg }) + "\n");
  }

  private dispatch(line: string): void {
    let msg: any;
    try {
      msg = JSON.parse(line);
    } catch {
      return; // not ours to answer: the engine never sends half a line
    }
    if (!msg || msg.jsonrpc !== "2.0") return;
    if (typeof msg.method === "string") {
      if (msg.id === undefined || msg.id === null) {
        this.onNotify(msg.method, msg.params);
        return;
      }
      Promise.resolve()
        .then(() => this.onRequest(msg.method, msg.params))
        .then((result) => this.send({ id: msg.id, result: result ?? null }))
        .catch((err: any) => this.send({ id: msg.id, error: { code: err?.code ?? -32603, message: String(err?.message ?? err) } }));
      return;
    }
    const w = this.waiting.get(msg.id);
    if (!w) return;
    this.waiting.delete(msg.id);
    if (w.timer) clearTimeout(w.timer);
    if (msg.error) w.reject(new RpcError(msg.error.code ?? -32603, msg.error.message ?? "error", msg.error.data));
    else w.resolve(msg.result);
  }
}
