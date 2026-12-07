import { Check, Copy as Layers, Download, ImageOff, Maximize2, Pencil, RefreshCw, RotateCcw, Square, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import type { ImageJob } from "../api/types";
import { useApp, useAppState } from "../state/context";
import { GenerationMark } from "./GenerationMark";

const ACTIVE = new Set(["preparing", "sending", "generating", "receiving"]);
const WORDS: Record<string, string> = { preparing: "Preparing the prompt", sending: "Sending the request", generating: "Generating", receiving: "Receiving the image", complete: "Complete", failed: "Failed", cancelled: "Cancelled" };
const POLL_MS = 1500; // a safety net: XENIO reports each change as it happens

function ratio(size: string): string {
  const [w, h] = size.split("x").map(Number);
  return w && h ? `${w} / ${h}` : "1 / 1";
}

/** Never taller than most of a window, whatever its shape: the whole picture stays in view. */
function maxWidth(size: string): string {
  const [w, h] = size.split("x").map(Number);
  return w && h ? `calc(var(--picture-h, 42vh) * ${(w / h).toFixed(4)})` : "var(--picture-h, 42vh)";
}

function useJob(id: string): ImageJob | null {
  const { app } = useApp();
  const pushed = useAppState((s) => s.images[id]);
  const [fetched, setFetched] = useState<ImageJob | null>(null);
  const job = pushed ?? fetched;
  const active = !job || ACTIVE.has(job.state);
  useEffect(() => {
    if (!active && job) return;
    let live = true;
    const read = () => app.api.image(id).then((j) => { if (live) setFetched(j); }, () => undefined);
    void read();
    const t = setInterval(() => void read(), POLL_MS);
    return () => { live = false; clearInterval(t); };
  }, [app, id, active]); // eslint-disable-line react-hooks/exhaustive-deps
  return pushed && fetched && (fetched.updated ?? 0) > (pushed.updated ?? 0) ? fetched : job;
}

function usePicture(id: string, ready: boolean): string | null {
  const { app } = useApp();
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!ready) return;
    const control = new AbortController();
    let made: string | null = null;
    app.api.imageFile(id, control.signal).then((buffer) => {
      made = URL.createObjectURL(new Blob([buffer]));
      setUrl(made);
    }, () => undefined);
    return () => { control.abort(); if (made) URL.revokeObjectURL(made); };
  }, [app, id, ready]);
  return url;
}

/** At the page's root: an overlay inside the chat's faded scroll area would be clipped to it (2026-12-07). */
export function Lightbox({ url, alt, onClose, className = "" }: { url: string; alt: string; onClose: () => void; className?: string }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div className={`lightbox ${className}`} role="dialog" aria-modal="true" aria-label="The picture, larger" onClick={onClose}>
      <button ref={close} type="button" className="lightbox__close" aria-label="Close" onClick={onClose}><X size={20} aria-hidden="true" /></button>
      <img src={url} alt={alt} onClick={(e) => e.stopPropagation()} />
    </div>,
    document.body,
  );
}

/** Seconds since the job began, ticking while it runs: real time, never a guess at how much is left. */
function useElapsed(created: number | undefined, running: boolean): number {
  const [shown] = useState(() => Date.now());
  const since = created && created > 1e9 ? created * 1000 : shown;  // the job's own start, once it is known
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [running]);
  return Math.max(0, Math.floor((now - since) / 1000));
}

function shortModel(model?: string): string {
  if (!model) return "";
  const name = model.split(/[/:]/).pop() ?? model;
  return name.length > 28 ? `${name.slice(0, 27)}…` : name;
}

/** A picture in the conversation: its real state while it is made, then the picture and what can be done with it. */
export function ImageCard({ id }: { id: string }) {
  const { app } = useApp();
  const job = useJob(id);
  const url = usePicture(id, job?.state === "complete");
  const [big, setBig] = useState(false);
  const [refining, setRefining] = useState(false);
  const [change, setChange] = useState("");
  const [more, setMore] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const active = !!job && ACTIVE.has(job.state);
  const elapsed = useElapsed(job?.created, active);
  const watched = useRef(false);  // seen being made here: it gets the reveal; one opened from history just shows
  if (active) watched.current = true;
  const [shown, setShown] = useState<"waiting" | "revealing" | "done">("waiting");
  const revealing = watched.current && !!url && shown !== "done";
  useEffect(() => {
    if (shown !== "revealing") return;
    const t = setTimeout(() => setShown("done"), 380);  // the dots fade away over the picture, then leave
    return () => clearTimeout(t);
  }, [shown]);

  const act = async (action: string, extra: Record<string, unknown> = {}) => {
    if (busy) return; // a second click makes no second picture
    setBusy(true); setError(null);
    try {
      const out = await app.api.changeImage(id, { action, ...extra });
      if (out.jobs) setMore((m) => [...m, ...out.jobs!.map((j) => j.id)]);
      else if (action === "save") setSaved(out.saved ?? "");
      else if (action !== "cancel" && out.id && out.id !== id) setMore((m) => [...m, out.id]);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const refine = async (e: FormEvent) => {
    e.preventDefault();
    if (!change.trim()) return;
    await act("refine", { change: change.trim() });
    setChange(""); setRefining(false);
  };
  if (!job) return <div className="image-card image-card--loading"><div className="image-frame image-frame--making" style={{ aspectRatio: "1 / 1", maxWidth: maxWidth("1x1") }}><GenerationMark state="preparing" /></div><p className="meta">Looking for the picture…</p></div>;
  const done = job.state === "complete";
  const ended = job.state === "failed" || job.state === "cancelled";
  const facts = [job.size.replace("x", " × "), shortModel(job.model)].filter(Boolean).join(" · ");
  return (
    <div className="image-card">
      <div className={`image-frame ${active ? "image-frame--making" : ""} ${done && url ? "image-frame--done" : ""} ${ended ? "image-frame--ended" : ""}`} style={{ aspectRatio: ratio(job.size), maxWidth: maxWidth(job.size) }}>
        {done && url && (
          <>
            <button type="button" className={`image-open ${watched.current ? (shown === "waiting" ? "image-open--hidden" : "image-open--in") : ""}`} aria-label="See the picture larger" onClick={() => setBig(true)}><img src={url} alt={job.prompt} /></button>
            <div className="image-tools">
              <button type="button" className="image-glass image-glass--icon" aria-label="Larger" title="Larger" onClick={() => setBig(true)}><Maximize2 size={15} aria-hidden="true" /></button>
              <button type="button" className="image-glass image-glass--icon" aria-label={saved !== null ? "Saved" : "Save to Downloads"} title={saved !== null ? "Saved" : "Save to Downloads"} disabled={busy || saved !== null} onClick={() => void act("save")}>{saved !== null ? <Check size={15} aria-hidden="true" /> : <Download size={15} aria-hidden="true" />}</button>
            </div>
          </>
        )}
        {(active || (done && watched.current && !url) || revealing) && (
          <div className={`image-field ${shown === "revealing" ? "image-field--leaving" : ""}`}>
            <GenerationMark state={done ? "receiving" : job.state} reveal={done && url ? url : null} onRevealed={() => setShown((v) => (v === "waiting" ? "revealing" : v))} />
          </div>
        )}
        {active && (
          <>
            <span className="image-badge" aria-hidden="true">{job.size.replace("x", " × ")}</span>
            <div className="image-hud">
              <p className={`image-state image-state--${job.state}`} role="status" aria-live="polite"><span className="image-hud__dot" aria-hidden="true" />{job.note || `${WORDS[job.state]}…`}</p>
              <span className="image-hud__time" aria-label={`${elapsed} seconds so far`}>{elapsed} s</span>
            </div>
            <button type="button" className="image-glass image-cancel" disabled={busy} onClick={() => void act("cancel")}><Square size={11} aria-hidden="true" /> Cancel</button>
          </>
        )}
        {done && !url && !watched.current && <p className="meta image-frame__note">Opening the picture…</p>}
        {ended && <div className="image-frame__note"><ImageOff size={22} aria-hidden="true" /><p>{job.state === "cancelled" ? "Cancelled." : job.error?.message ?? "The picture could not be made."}</p></div>}
      </div>
      <div className="image-card__foot">
        <p className="image-card__prompt" title={job.prompt}>{job.prompt}</p>
        {!active && (
          <p className={`image-state image-state--${job.state}`} role="status" aria-live="polite">
            {done ? <>{job.refined ? "Refined" : "Made"}{job.ms ? ` in ${(job.ms / 1000).toFixed(0)} s` : ""}{facts ? <span className="image-card__facts"> · {facts}</span> : null}</> : WORDS[job.state]}
          </p>
        )}
        <div className="image-actions">
          {ended && job.error?.kind !== "config" && <button type="button" className="image-chip image-chip--strong" disabled={busy} onClick={() => void act("retry")}><RotateCcw size={13} aria-hidden="true" /> Try again</button>}
          {done && (
            <>
              <button type="button" className="image-chip" disabled={busy} onClick={() => void act("regenerate")}><RefreshCw size={13} aria-hidden="true" /> Regenerate</button>
              <button type="button" className="image-chip" disabled={busy} onClick={() => void act("variation", { count: 1 })}><Layers size={13} aria-hidden="true" /> Variation</button>
              <button type="button" className="image-chip" aria-expanded={refining} onClick={() => setRefining((r) => !r)}><Pencil size={13} aria-hidden="true" /> Refine</button>
            </>
          )}
        </div>
        {refining && (
          <form className="image-refine" onSubmit={refine}>
            <label className="sr-only" htmlFor={`refine-${id}`}>What should change?</label>
            <input id={`refine-${id}`} value={change} autoFocus maxLength={400} placeholder="What should change? The original stays." onChange={(e) => setChange(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setRefining(false); }} />
            <button type="submit" className="btn btn--primary" disabled={busy || !change.trim()}>Make it</button>
          </form>
        )}
        {job.cropped_from && <p className="meta">{job.size.replace("x", " × ")}, cut from the {job.cropped_from.replace("x", " × ")} picture the model makes. The whole picture is kept.</p>}
        {saved && <p className="meta" role="status">Saved to {saved}</p>}
        {error && <p className="voice-error" role="alert">{error}</p>}
      </div>
      {big && url && <Lightbox url={url} alt={job.prompt} onClose={() => setBig(false)} />}
      {more.map((other) => <ImageCard key={other} id={other} />)}
    </div>
  );
}
