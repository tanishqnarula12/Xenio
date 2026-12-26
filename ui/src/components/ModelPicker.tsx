/** XENIO's brain, chosen in the chat: which model, and how hard it thinks. A small button in the message box opens a glass panel with the Effort slider
 *  on top, and the models under it: the measured ones with their real times, then today's free ones. */
import { Check, ChevronDown } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import type { Effort, ModelCatalog, ModelOption } from "../api/types";
import { EFFORTS, EffortSlider } from "../effort/EffortSlider";
import { useReducedMotion } from "../motion/motion";
import { useApp, useAppState } from "../state/context";

const nameOf = (m: ModelOption) => m.label.replace(/\s*\(free\)$/i, "");
const WIDTH = 316, TALL = 470, GAP = 10, EDGE = 10;

/** What a model that does not think longer by itself does with an effort; nothing to say when it does. */
function aside(m: ModelOption): string {
  if (m.thinks === "own") return `${nameOf(m)} decides itself how long to think. Effort changes how carefully it works.`;
  if (m.thinks === "switch") return `On Low, ${nameOf(m)} answers without thinking first. Above that it decides itself how long to think.`;
  if (m.thinks === "none") return `${nameOf(m)} answers without thinking first. Effort changes how carefully it works.`;
  return "";
}

export function ModelPicker({ onEffort }: { onEffort?: (effort: Effort) => void }) {
  const { app } = useApp();
  const still = useReducedMotion();
  const [cat, setCat] = useState<ModelCatalog | null>(null);
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [spot, setSpot] = useState<CSSProperties>({});
  const [picking, setPicking] = useState("");
  const [effort, setEffort] = useState<Effort>("medium");
  const [wave, setWave] = useState(0); // counts up each time Ultra is reached
  const changed = useAppState((s) => s.modelChanged);
  const chip = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const sending = useRef(0);

  const take = useCallback((next: ModelCatalog) => {
    setCat(next);
    const model = [...next.measured, ...next.more].find((m) => m.id === (next.in_use || next.current));
    if (!sending.current) setEffort(model?.effort ?? "medium"); // your own move is newer than an answer that was on its way
  }, []);
  const load = useCallback(() => void app.api.models().then(take).catch(() => {}), [app, take]);
  useEffect(() => { load(); }, [load, changed]);
  useEffect(() => onEffort?.(effort), [effort, onEffort]);

  const close = useCallback((back = true) => {
    if (back) chip.current?.focus();
    if (still) { setOpen(false); return; }
    setLeaving(true);
    window.setTimeout(() => { setOpen(false); setLeaving(false); }, 150);
  }, [still]);

  // it grows out of the button: above it when there is room, below it when not, and never past the window's edge
  useLayoutEffect(() => {
    if (!open) return;
    const put = () => {
      const b = chip.current?.getBoundingClientRect();
      if (!b) return;
      const width = Math.min(WIDTH, window.innerWidth - 2 * EDGE), left = Math.min(Math.max(EDGE, b.left - 6), window.innerWidth - width - EDGE);
      const above = b.top - GAP - EDGE, below = window.innerHeight - b.bottom - GAP - EDGE, up = above >= below || above > 420;
      const from = `${Math.round(b.left + b.width / 2 - left)}px ${up ? "calc(100% + 14px)" : "-14px"}`;
      setSpot({ width, left, maxHeight: Math.min(TALL, Math.max(180, up ? above : below)), transformOrigin: from, ...(up ? { bottom: window.innerHeight - b.top + GAP } : { top: b.bottom + GAP }) });
    };
    put();
    window.addEventListener("resize", put);
    return () => window.removeEventListener("resize", put);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>('[role="slider"]')?.focus({ preventScroll: true });
    const outside = (e: PointerEvent) => { if (!panel.current?.contains(e.target as Node) && !chip.current?.contains(e.target as Node)) close(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", esc, true);
    return () => { document.removeEventListener("pointerdown", outside, true); document.removeEventListener("keydown", esc, true); };
  }, [open, close]);

  if (!cat) return null;
  const all = [...cat.measured, ...cat.more], inUse = cat.in_use || cat.current, now = all.find((m) => m.id === inUse);
  const name = now ? nameOf(now) : inUse.split(/[:/]/).filter((p) => p && p !== "free").pop() || "Model";
  const word = EFFORTS.find((e) => e.id === effort)!.name;
  const failed = (title: string) => (error: unknown) => app.store.notify({ tone: "danger", title, message: error instanceof Error ? error.message : String(error) });
  const pick = async (id: string) => {
    if (id === inUse || picking) return;
    setPicking(id);
    try { take(await app.api.chooseModel(id)); } catch (error) { failed("Model")(error); } finally { setPicking(""); }
  };
  const move = async (next: Effort) => {
    const was = effort, mine = ++sending.current;
    setEffort(next);
    try {
      const answer = await app.api.chooseEffort(next);
      if (mine === sending.current) { sending.current = 0; take(answer); }
    } catch (error) {
      if (mine === sending.current) { sending.current = 0; setEffort(was); failed("Effort")(error); }
    }
  };
  const row = (m: ModelOption) => (
    <li key={m.id}>
      <button type="button" className="model-row" role="radio" aria-checked={m.id === inUse} disabled={Boolean(picking)} data-busy={picking === m.id ? "" : undefined} onClick={() => void pick(m.id)} title={[m.provider, m.note].filter(Boolean).join(": ")}>
        <span className="model-row__name"><span>{nameOf(m)}</span><small>{m.free ? "Free" : m.provider}</small></span>
        {m.seconds ? <span className="model-row__time">~{m.seconds} s</span> : null}
        <Check size={15} aria-hidden="true" className="model-row__tick" />
      </button>
    </li>
  );
  return (
    <>
      <button ref={chip} type="button" className="model-chip" data-effort={effort} aria-haspopup="dialog" aria-expanded={open && !leaving} aria-label={`Model and effort: ${name}, ${word}`}
        title="Which model XENIO thinks with, and how hard" onClick={() => (open ? close() : setOpen(true))}>
        <span className="model-chip__name">{name}</span><span className="model-chip__effort">{word}</span><ChevronDown size={13} aria-hidden="true" />
      </button>
      {open && createPortal(
        <div ref={panel} className="model-panel" role="dialog" aria-label="Model and effort" style={spot} data-leaving={leaving ? "" : undefined} data-effort={effort}>
          <span className="model-panel__glass" aria-hidden="true" />
          <EffortSlider effort={effort} onChange={(e) => void move(e)} onUltra={() => setWave(Date.now())} />
          {now && aside(now) && <p className="model-panel__aside">{aside(now)}</p>}
          <div className="model-panel__models" role="radiogroup" aria-label="Model">
            <ul>{cat.measured.map(row)}</ul>
            {cat.more.length > 0 && (
              <details open={cat.more.some((m) => m.id === inUse) || undefined}>
                <summary>More free models <small>not measured here</small><ChevronDown size={13} aria-hidden="true" /></summary>
                <ul>{cat.more.map(row)}</ul>
              </details>
            )}
          </div>
        </div>, document.body)}
      {wave > 0 && createPortal(<span key={wave} className="ultra-edge" aria-hidden="true" onAnimationEnd={(e) => { if (e.target === e.currentTarget) setWave(0); }} />, document.body)}
    </>
  );
}
