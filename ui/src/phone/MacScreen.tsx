import { ChevronDown, Loader2, MonitorOff, RotateCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { PendingApprovals } from "../components/Conversation";
import { IconButton } from "../components/ui";
import { useAppState } from "../state/context";
import { feel } from "./door";
import { watchLive, type LiveEvents } from "./live";
import { Steps, Tell } from "./PhoneHome";

/** The phone's own Back (button or swipe) closes what is open instead of leaving the page. */
export function useBack(onClose: () => void): () => void {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    history.pushState({ open: true }, "");
    const back = () => close.current();
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  return useCallback(() => history.back(), []);
}

/** Two fingers to look closer, one to move around, two taps to jump in and out. Written straight to the element. */
function useLens() {
  const box = useRef<HTMLDivElement>(null);
  const at = useRef({ x: 0, y: 0, zoom: 1 });
  const fingers = useRef(new Map<number, { x: number; y: number }>());
  const tapped = useRef({ at: 0, x: 0, y: 0, moved: false });
  const place = (smooth = false) => {
    const el = box.current, inner = el?.firstElementChild as HTMLElement | null;
    if (!el || !inner) return;
    const v = at.current;
    v.zoom = Math.max(1, Math.min(6, v.zoom));
    const spareX = Math.max(0, (inner.offsetWidth * v.zoom - el.clientWidth) / 2), spareY = Math.max(0, (inner.offsetHeight * v.zoom - el.clientHeight) / 2);
    v.x = Math.max(-spareX, Math.min(spareX, v.x));
    v.y = Math.max(-spareY, Math.min(spareY, v.y));
    inner.style.transition = smooth ? "transform 260ms var(--ease-out)" : "none";
    inner.style.transform = `translate(${v.x}px, ${v.y}px) scale(${v.zoom})`;
  };
  const zoomAt = (to: number, x: number, y: number) => { // what is under your fingers stays there
    const r = box.current!.getBoundingClientRect(), v = at.current;
    const px = x - r.left - r.width / 2, py = y - r.top - r.height / 2, by = Math.max(1, Math.min(6, to)) / v.zoom;
    v.x = px - (px - v.x) * by;
    v.y = py - (py - v.y) * by;
    v.zoom *= by;
  };
  const middle = () => { const [a, b] = [...fingers.current.values()]; return a && b ? { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, apart: Math.hypot(a.x - b.x, a.y - b.y) } : null; };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture?.(e.pointerId);
    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    tapped.current.moved = fingers.current.size > 1;
  };
  const move = (e: PointerEvent) => {
    const was = fingers.current.get(e.pointerId);
    if (!was) return;
    const before = middle();
    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = middle();
    if (before && after) {
      at.current.x += after.x - before.x;
      at.current.y += after.y - before.y;
      zoomAt(at.current.zoom * (after.apart / Math.max(1, before.apart)), after.x, after.y);
    } else {
      at.current.x += e.clientX - was.x;
      at.current.y += e.clientY - was.y;
      if (Math.hypot(e.clientX - was.x, e.clientY - was.y) > 3) tapped.current.moved = true;
    }
    place();
  };
  const up = (e: PointerEvent) => {
    if (!fingers.current.delete(e.pointerId) || fingers.current.size || tapped.current.moved) return;
    const t = tapped.current, twice = e.timeStamp - t.at < 320 && Math.hypot(e.clientX - t.x, e.clientY - t.y) < 40;
    tapped.current = { at: twice ? 0 : e.timeStamp, x: e.clientX, y: e.clientY, moved: false };
    if (!twice) return;
    feel(6);
    zoomAt(at.current.zoom > 1.2 ? 1 : 2.8, e.clientX, e.clientY);
    place(true);
  };
  useEffect(() => { const again = () => place(); window.addEventListener("resize", again); return () => window.removeEventListener("resize", again); }, []);
  return { box, hold: { onPointerDown: down, onPointerMove: move, onPointerUp: up, onPointerCancel: up } };
}

/** The Mac's screen, live, and the line to tell it what to do under it. Turn the phone (or press the button) for all of it. */
export function MacScreen({ onClose, act, onAct, watch = watchLive }: { onClose: () => void; act: boolean; onAct: () => void; watch?: (canvas: HTMLCanvasElement, events: LiveEvents) => () => void }) {
  const tools = useAppState((s) => s.tools);
  const asks = useAppState((s) => s.approvals.length);
  const turn = useAppState((s) => Boolean(s.assistant?.turn));
  const canvas = useRef<HTMLCanvasElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const [showing, setShowing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { box, hold } = useLens();
  const close = useBack(onClose);

  useEffect(() => watch(canvas.current!, { onPicture: () => { setShowing(true); setProblem(null); }, onProblem: setProblem }), [watch]);
  useEffect(() => { page.current?.focus({ preventScroll: true }); return () => { if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined); }; }, []);
  const wide = async () => {
    feel();
    if (document.fullscreenElement) { await document.exitFullscreen().catch(() => undefined); return; }
    try {
      await page.current!.requestFullscreen({ navigationUI: "hide" });
      await (screen.orientation as ScreenOrientation & { lock?: (to: string) => Promise<void> }).lock?.("landscape");
    } catch { /* turned by hand then */ }
  };
  return (
    <div className="ph-mac" role="dialog" aria-modal="true" aria-label="Your Mac" ref={page} tabIndex={-1} onKeyDown={(e) => { if (e.key === "Escape") close(); }}>
      <header className="ph-mac__top">
        <IconButton label="Close" icon={ChevronDown} onClick={close} />
        <p>Your Mac{showing && !problem && <span className="ph-live"><i aria-hidden="true" />Live</span>}</p>
        <IconButton label="Turn to the side" icon={RotateCw} onClick={() => void wide()} />
      </header>
      <div className="ph-mac__view" ref={box} {...hold}>
        <canvas ref={canvas} className={showing ? "is-on" : ""} role="img" aria-label="Your Mac's screen, now" />
        {!showing && !problem && <p className="ph-mac__wait" role="status"><Loader2 size={18} className="spin-when-motion" aria-hidden="true" /> Opening your Mac's screen</p>}
        {problem && <p className="ph-mac__wait" role="alert"><MonitorOff size={18} aria-hidden="true" /> {problem}</p>}
      </div>
      <footer className="ph-mac__foot">
        {asks > 0 && <div className="ph-asks"><PendingApprovals compact /></div>}
        {turn && tools.length > 0 && <Steps tools={tools} />}
        <Tell act={act} onAct={onAct} />
      </footer>
    </div>
  );
}
