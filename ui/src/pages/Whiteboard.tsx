/** Phase 7: the meeting's whiteboard. You and XENIO on one board; every version kept; live in Google Meet through Miro. */
import { ExternalLink, Link2, Minus, Plus, RotateCcw, StickyNote, Trash2, Unlink } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "../components/ui";
import { useApp } from "../state/context";

export interface BoardItem {
  id: string; kind: "board"; status: string; type: "sticky" | "shape" | "frame" | "connector" | "text"; version: number;
  text?: string; color?: string; x?: number; y?: number; w?: number; h?: number; start?: string; end?: string; frame?: string;
  by?: string; edited_by?: string; link?: string; evidence: string[];
}
export interface BoardState {
  meeting: string; items: BoardItem[]; version: number;
  history: { seq: number; at: number; op: string; actor: string; id: string; text: string }[];
  miro: { connected: boolean; linked: boolean; url: string; name: string; error: string; sent: number; failed: number };
}

const FILL: Record<string, string> = {
  light_yellow: "#fff6a8", yellow: "#ffe066", orange: "#ffc57a", light_green: "#c9f2c7", green: "#8fd98a", light_blue: "#c6e2ff",
  blue: "#8fbfff", light_pink: "#ffd0e4", pink: "#ff9fc8", violet: "#d6c6ff", gray: "#d9d9de",
};
const COLORS = ["light_yellow", "orange", "light_green", "light_blue", "light_pink", "violet", "gray"];

function center(i: BoardItem) { return { x: (i.x ?? 0) + (i.w ?? 200) / 2, y: (i.y ?? 0) + (i.h ?? 200) / 2 }; }

export function Whiteboard({ meetingId, touched }: { meetingId: string; touched: string }) {
  const { app } = useApp();
  const [board, setBoard] = useState<BoardState | null>(null);
  const [zoom, setZoom] = useState(0.5);
  const [picked, setPicked] = useState("");
  const [editing, setEditing] = useState("");
  const [draft, setDraft] = useState("");
  const [drag, setDrag] = useState<{ id: string; dx: number; dy: number; x: number; y: number } | null>(null);
  const [token, setToken] = useState("");
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const area = useRef<HTMLDivElement>(null);

  const fail = useCallback((error: unknown) => app.store.notify({ tone: "danger", title: "Whiteboard", message: error instanceof Error ? error.message : String(error) }), [app]);
  const load = useCallback(() => app.api.meetingBoard(meetingId).then(setBoard).catch(() => {}), [app, meetingId]);
  useEffect(() => { void load(); }, [load, touched]);

  const items = board?.items ?? [];
  const byId = useMemo(() => Object.fromEntries(items.map((i) => [i.id, i])), [items]);
  const bounds = useMemo(() => {
    const xs = items.filter((i) => i.type !== "connector");
    const minX = Math.min(0, ...xs.map((i) => i.x ?? 0)) - 100, minY = Math.min(0, ...xs.map((i) => i.y ?? 0)) - 100;
    const maxX = Math.max(1200, ...xs.map((i) => (i.x ?? 0) + (i.w ?? 200))) + 100, maxY = Math.max(900, ...xs.map((i) => (i.y ?? 0) + (i.h ?? 200))) + 100;
    return { minX, minY, w: maxX - minX, h: maxY - minY };
  }, [items]);

  const op = async (kind: "add" | "update" | "remove", item: Partial<BoardItem>, base?: number) => {
    try { await app.api.meetingBoardOp(meetingId, kind, item, base); }
    catch (error) { fail(error); }
    await load();
  };
  const addSticky = () => void op("add", { type: "sticky", text: "New idea", color: "light_yellow", x: bounds.minX + 140, y: bounds.minY + 140, w: 200, h: 200 });

  const down = (e: React.PointerEvent, i: BoardItem) => {
    if (editing || i.type === "frame") return;
    e.stopPropagation();
    setPicked(i.id);
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
    setDrag({ id: i.id, dx: e.clientX / zoom - (i.x ?? 0), dy: e.clientY / zoom - (i.y ?? 0), x: i.x ?? 0, y: i.y ?? 0 });
  };
  const move = (e: React.PointerEvent) => { if (drag) setDrag({ ...drag, x: Math.round(e.clientX / zoom - drag.dx), y: Math.round(e.clientY / zoom - drag.dy) }); };
  const up = () => {
    if (!drag) return;
    const i = byId[drag.id];
    setDrag(null);
    if (i && (Math.abs((i.x ?? 0) - drag.x) > 2 || Math.abs((i.y ?? 0) - drag.y) > 2)) void op("update", { id: i.id, x: drag.x, y: drag.y }, i.version);
  };
  const pos = (i: BoardItem) => (drag?.id === i.id ? { x: drag.x, y: drag.y } : { x: i.x ?? 0, y: i.y ?? 0 });
  const sel = picked ? byId[picked] : undefined;

  const miro = async (body: Record<string, unknown>) => {
    setBusy(true);
    try { setBoard(await app.api.meetingBoardMiro(meetingId, body)); setToken(""); }
    catch (error) { fail(error); } finally { setBusy(false); }
  };

  return (
    <div className="wb">
      <div className="wb-bar" role="toolbar" aria-label="Whiteboard">
        <Button onClick={addSticky}><StickyNote size={14} aria-hidden="true" /> Sticky</Button>
        {sel && sel.type !== "connector" && <>
          <span className="wb-colors" role="group" aria-label="Colour">{COLORS.map((c) => (
            <button key={c} type="button" className={`wb-swatch ${sel.color === c ? "is-on" : ""}`} style={{ background: FILL[c] }} aria-label={c.replace("_", " ")}
              onClick={() => void op("update", { id: sel.id, color: c }, sel.version)} />))}</span>
          <Button onClick={() => { void op("remove", { id: sel.id }, sel.version); setPicked(""); }} aria-label="Remove from the board"><Trash2 size={14} aria-hidden="true" /></Button>
        </>}
        <span className="wb-bar__gap" />
        <Button onClick={() => setZoom((z) => Math.max(0.2, z - 0.1))} aria-label="Zoom out"><Minus size={14} /></Button>
        <span className="meta">{Math.round(zoom * 100)}%</span>
        <Button onClick={() => setZoom((z) => Math.min(1.5, z + 0.1))} aria-label="Zoom in"><Plus size={14} /></Button>
        {board && board.history.length > 0 && (
          <select className="wb-versions" aria-label="Go back to a version" value="" onChange={(e) => {
            const seq = Number(e.target.value);
            if (seq) void app.api.meetingBoardRestore(meetingId, seq).then(load).catch(fail);
          }}>
            <option value="">Versions ({board.history.length})</option>
            {board.history.slice().reverse().slice(0, 60).map((h) => (
              <option key={h.seq} value={h.seq}>{new Date(h.at * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" })} · {h.actor === "xenio" ? "XENIO" : h.actor === "miro" ? "in Meet" : "you"} {h.op} {h.text}</option>
            ))}
          </select>
        )}
      </div>

      <div className="wb-area" ref={area} onPointerMove={move} onPointerUp={up} onPointerDown={() => setPicked("")}>
        <div className="wb-canvas" style={{ width: bounds.w * zoom, height: bounds.h * zoom }}>
          <div className="wb-world" style={{ transform: `scale(${zoom}) translate(${-bounds.minX}px, ${-bounds.minY}px)` }}>
            <svg className="wb-lines" style={{ left: bounds.minX, top: bounds.minY }} width={bounds.w} height={bounds.h} aria-hidden="true">
              {items.filter((i) => i.type === "connector").map((c) => {
                const from = byId[c.start ?? ""], to = byId[c.end ?? ""];
                if (!from || !to) return null;
                const a = center({ ...from, ...pos(from) }), b = center({ ...to, ...pos(to) });
                return <line key={c.id} x1={a.x - bounds.minX} y1={a.y - bounds.minY} x2={b.x - bounds.minX} y2={b.y - bounds.minY} />;
              })}
            </svg>
            {items.filter((i) => i.type !== "connector").sort((a, b) => (a.type === "frame" ? -1 : 0) - (b.type === "frame" ? -1 : 0)).map((i) => {
              const p = pos(i);
              return (
                <div key={i.id} className={`wb-item wb-item--${i.type} ${picked === i.id ? "is-picked" : ""} ${i.edited_by === "user" ? "is-yours" : ""}`}
                  style={{ left: p.x, top: p.y, width: i.w ?? 200, height: i.type === "text" ? undefined : i.h ?? 200, background: i.type === "frame" || i.type === "text" ? undefined : FILL[i.color ?? "light_yellow"] }}
                  onPointerDown={(e) => down(e, i)} onDoubleClick={() => { if (i.type !== "frame") { setEditing(i.id); setDraft(i.text ?? ""); } }}
                  role={i.type === "frame" ? "group" : "note"} aria-label={i.type === "frame" ? i.text : `${i.text ?? ""}${i.edited_by === "user" ? " (yours)" : " (XENIO)"}`}>
                  {editing === i.id ? (
                    <textarea className="wb-edit" value={draft} autoFocus aria-label="Sticky text" onChange={(e) => setDraft(e.target.value)}
                      onBlur={() => { setEditing(""); if (draft !== i.text) void op("update", { id: i.id, text: draft }, i.version); }}
                      onKeyDown={(e) => { if (e.key === "Escape") setEditing(""); if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) (e.target as HTMLTextAreaElement).blur(); }} />
                  ) : <span className="wb-item__text">{i.text}</span>}
                  {i.type !== "frame" && <span className="wb-item__by">{i.by === "miro" ? "Meet" : i.edited_by === "user" ? "You" : "XENIO"}</span>}
                </div>
              );
            })}
          </div>
        </div>
        {!items.length && <p className="meta wb-empty">The board fills in as the meeting goes: decisions, tasks and questions in their columns. Add a sticky, or type “create a mind map” below.</p>}
      </div>

      <div className="wb-meet">
        {board?.miro.connected ? (
          <p><Link2 size={14} aria-hidden="true" /> <strong>Live in Google Meet</strong> through Miro{board.miro.name ? ` · ${board.miro.name}` : ""}.{" "}
            {board.miro.url && <a href={board.miro.url} target="_blank" rel="noreferrer">Open the board <ExternalLink size={12} aria-hidden="true" /></a>}
            <span className="meta"> · {board.miro.sent} changes sent{board.miro.failed ? ` · ${board.miro.failed} failed` : ""}</span>
            {board.miro.error && <span className="mt-error"> · {board.miro.error}</span>}
            {" "}<Button onClick={() => void miro({ action: "disconnect" })} disabled={busy}><Unlink size={13} aria-hidden="true" /> Unlink</Button></p>
        ) : (
          <details open={!board?.miro.linked}>
            <summary><strong>Put this board in Google Meet</strong> <span className="meta">(Meet's whiteboard is Miro: Activities → Whiteboarding → Miro)</span></summary>
            <form className="wb-link" onSubmit={(e) => { e.preventDefault(); void miro({ action: "connect", token: token || undefined, board: link }); }}>
              <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off"
                placeholder={board?.miro.linked ? "Miro token (kept in your Keychain)" : "Miro access token (boards:read, boards:write)"} aria-label="Miro token" />
              <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="The board's link: https://miro.com/app/board/…" aria-label="Miro board link" />
              <Button variant="primary" type="submit" disabled={busy || !link.trim()}>Link this board</Button>
              <Button onClick={() => void miro({ action: "connect", token: token || undefined, create: true })} disabled={busy}>Make a new board</Button>
            </form>
            <p className="meta">
              The token goes to your Mac's Keychain, never to a file, a log or this page. Then, in the call: Activities → Whiteboarding →
              Miro, and open the same board. Everyone in the meeting sees XENIO's stickies appear, and what they change comes back here as theirs.
            </p>
          </details>
        )}
      </div>
      <p className="meta"><RotateCcw size={11} aria-hidden="true" /> Drag to move · double-click to write · what you change is yours: XENIO builds around it, never over it.</p>
    </div>
  );
}
