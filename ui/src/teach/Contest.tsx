// Contest mode (2026-12-11): 3 problems in 90 minutes under the strict interview rules, scored like Codeforces (points fall with
// time, -50 a wrong submission) with an Elo rating. Only the questions, the editor, Run and Submit; leaving full screen, this window or
// this page ends the contest at once, scored on what was solved. Esc and Back do nothing: End contest is the one way out.
import { ArrowLeft, Check, Flag, ShieldAlert, Swords, Timer, TrendingDown, TrendingUp, Trophy } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { DsaContest, DsaContests } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { ContestProblem } from "./Practice";

type Reason = "window" | "fullscreen" | "page" | "ended";
const LEFT = "xenio-contest-left";
const clock = (s: number) => `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

export function ContestPage() {
  const { app } = useApp();
  const [data, setData] = useState<DsaContests | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rules, setRules] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [result, setResult] = useState<DsaContest | null>(null);
  const [at, setAt] = useState(0);
  const [ending, setEnding] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [base, setBase] = useState<{ left: number; at: number } | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const live = useRef(false);  // the contest is on (a ref: the listeners and the unmount see it at once)
  const quiet = useRef(0);  // full screen animating in or out: not leaving

  const call = useCallback(async (body: Record<string, unknown>) => app.api.changeLearning(body) as unknown as Promise<DsaContests>, [app]);
  const take = useCallback((d: DsaContests) => {
    setData(d);
    if (d.live) { const t = Date.now(); setBase({ left: d.live.seconds_left, at: t }); setNow(t); }
    if (live.current && !d.live) {  // over on XENIO's side: all solved, or the time ran out
      live.current = false;
      if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
      setResult(d.history[0] ?? null);
    }
  }, []);

  /** the contest is over, by leaving or by End contest: told to XENIO first, then shown. Once only. */
  const terminate = useCallback((reason: Reason, wait = true) => {
    if (!live.current) return;
    live.current = false;
    const out = call({ action: "dsa_contest_end", reason });
    if (!wait) {
      try { sessionStorage.setItem(LEFT, "1"); } catch { /* storage off: XENIO still has the record */ }
      void out.catch(() => undefined);
      return;
    }
    if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
    out.then((d) => { setData(d); setResult(d.history[0] ?? null); }, (e: Error) => setError(e.message));
  }, [call]);

  // first look: a contest still on when this page opened was left (a reload, Back, another page): it ends here
  useEffect(() => {
    let left = false;
    try { left = sessionStorage.getItem(LEFT) === "1"; sessionStorage.removeItem(LEFT); } catch { /* storage off */ }
    call({ action: "dsa_contests" }).then((d) => {
      setData(d);
      if (d.live) { live.current = true; terminate("page"); } else if (left && d.history[0]) setResult(d.history[0]);
    }, (e: Error) => setError(e.message));
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps -- once
  useEffect(() => () => terminate("page", false), [terminate]);

  const running = Boolean(data?.live) && live.current;
  // the clock, and XENIO's view of the scores every few seconds (a submission changes them)
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    const poll = setInterval(() => { void call({ action: "dsa_contests" }).then(take, () => undefined); }, 4000);
    return () => { clearInterval(t); clearInterval(poll); };
  }, [running, call, take]);

  // the strict rules while it runs: the same as an interview round
  useEffect(() => {
    if (!running) return;
    const keys = (e: KeyboardEvent) => {
      const k = e.key;
      const mod = e.metaKey || e.ctrlKey;
      if (k === "Escape" || k === "F5" || k === "BrowserBack" || (e.altKey && (k === "ArrowLeft" || k === "ArrowRight")) || (mod && ["[", "]", "r", "R", "l", "L"].includes(k))) {
        e.preventDefault(); e.stopPropagation();
      }
    };
    window.addEventListener("keydown", keys, true);
    const kb = (navigator as Navigator & { keyboard?: { lock?: (k: string[]) => Promise<void>; unlock?: () => void } }).keyboard;
    void kb?.lock?.(["Escape"]).catch(() => undefined);
    history.pushState({ xenioContest: true }, "", window.location.href);
    const stay = () => history.pushState({ xenioContest: true }, "", window.location.href);
    window.addEventListener("popstate", stay);
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    const gone = () => terminate("page", false);
    window.addEventListener("beforeunload", warn);
    window.addEventListener("pagehide", gone);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onVisible = () => { if (document.visibilityState === "hidden" && Date.now() >= quiet.current) terminate("window"); };
    const onBlur = () => { clearTimeout(timer); timer = setTimeout(() => { if (!document.hasFocus() && Date.now() >= quiet.current) terminate("window"); }, 1500); };
    const onFocus = () => clearTimeout(timer);
    const onFull = () => {
      const ours = Date.now() < quiet.current;
      quiet.current = Date.now() + 2500;
      if (!document.fullscreenElement && !ours) terminate("fullscreen");
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    document.addEventListener("fullscreenchange", onFull);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", keys, true); window.removeEventListener("popstate", stay);
      window.removeEventListener("beforeunload", warn); window.removeEventListener("pagehide", gone);
      document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("blur", onBlur); window.removeEventListener("focus", onFocus);
      document.removeEventListener("fullscreenchange", onFull);
      kb?.unlock?.();
    };
  }, [running, terminate]);

  const start = async () => {
    setRules(false); setError(null); setResult(null);
    const el = root.current;
    // REAL full screen first, or no contest: asked for while the click still counts as the learner's own
    if (!document.fullscreenElement) {
      quiet.current = Date.now() + 2500;
      const ok = el && typeof el.requestFullscreen === "function" && document.fullscreenEnabled !== false
        ? await el.requestFullscreen().then(() => true, () => false) : false;
      if (!ok || !document.fullscreenElement) {
        setError("A contest runs in full screen only, and full screen could not be turned on here. In the XENIO app, restart it after this "
          + "update; in a browser, allow full screen for this page. Then start again.");
        return;
      }
    }
    setPreparing(true);
    try {
      const d = await call({ action: "dsa_contest_start" });
      quiet.current = Date.now() + 1500;
      live.current = true; setAt(0); take(d);
    } catch (e) {
      setError((e as Error).message);
      if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
    } finally { setPreparing(false); }
  };

  const c = running ? data!.live! : null;
  const left = c && base ? Math.max(0, base.left - Math.floor(Math.max(0, now - base.at) / 1000)) : 0;
  return (
    <div ref={root} className={`cx ${c ? "cx--live" : ""}`}>
      {c ? (
        <>
          <div className="cx-bar" role="status">
            <ShieldAlert size={14} aria-hidden="true" />
            <span className="cx-bar__rules">Contest · only the questions, your code, Run and Submit · leaving full screen, this window or this page ends it</span>
            <span className="cx-bar__gap" />
            <span className="cx-score tabular"><Trophy size={14} aria-hidden="true" /> {c.score}</span>
            <span className={`cx-clock tabular ${left < 600 ? "is-low" : ""}`} role="timer" aria-label="Contest time left"><Timer size={14} aria-hidden="true" /> {clock(left)}</span>
            <button type="button" className="px-iv-bar__btn" onClick={() => setEnding(true)}><Flag size={12} aria-hidden="true" /> End contest</button>
          </div>
          <div className="cx-tabs" role="tablist" aria-label="Contest problems">
            {c.problems.map((p, i) => (
              <button key={p.id} type="button" role="tab" aria-selected={i === at} className={`cx-tab ${i === at ? "is-on" : ""} ${p.solved_s !== null ? "is-solved" : ""}`} onClick={() => setAt(i)}>
                <b>{String.fromCharCode(65 + i)}</b> <span>{p.title}</span> <span className="meta">{p.level} · {p.points}</span>
                {p.solved_s !== null ? <span className="cx-tab__ok"><Check size={13} aria-label="solved" /> {p.score}</span> : p.wrong ? <span className="cx-tab__wrong">−{p.wrong}</span> : null}
              </button>
            ))}
          </div>
          <div className="cx-ws"><ContestProblem key={c.problems[at]!.id} id={c.problems[at]!.id} /></div>
        </>
      ) : (
        <div className="cx-home">
          <a className="px-ws__back" href={href("practice")}><ArrowLeft size={15} aria-hidden="true" /> Problems</a>
          <header className="cx-head">
            <div>
              <h1 className="page-title"><Swords size={22} aria-hidden="true" /> Contest</h1>
              <p className="meta">3 problems (Easy, Medium, and Medium or Hard by your rating) in {data?.minutes ?? 90} minutes, in full screen, with no help.
                Points fall as time passes and each wrong submission costs 50. Your rating moves on what you solve.</p>
            </div>
            {data && <div className="cx-rating"><span className="meta">Rating</span><b className="tabular">{data.rating}</b></div>}
          </header>
          {error && <ErrorNote message={error} />}
          {!data ? <Loading what="your contests" /> : (
            <>
              <button type="button" className="btn btn--primary cx-start" disabled={preparing} onClick={() => setRules(true)}>
                <Swords size={16} aria-hidden="true" /> {preparing ? "Getting the problems ready…" : "Start a contest"}</button>
              {preparing && <p className="meta">A missing level is written now (up to a minute each); the clock starts once all three are ready.</p>}
              <h2 className="cx-sub">Past contests</h2>
              {data.history.length === 0 ? <p className="meta">None yet.</p> : (
                <table className="cx-hist">
                  <thead><tr><th>When</th><th>Solved</th><th>Score</th><th>Rating</th><th>How it ended</th></tr></thead>
                  <tbody>{data.history.map((h) => (
                    <tr key={h.id}>
                      <td>{new Date(h.started).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</td>
                      <td className="tabular">{h.solved} / {h.problems.length}</td>
                      <td className="tabular">{h.score}</td>
                      <td className="tabular">{h.rating_after} <span className={h.change >= 0 ? "cx-up" : "cx-down"}>{h.change >= 0 ? `+${h.change}` : h.change}</span></td>
                      <td className="meta">{h.why}</td>
                    </tr>
                  ))}</tbody>
                </table>
              )}
            </>
          )}
        </div>
      )}

      {rules && (
        <div className="scrim" onClick={() => setRules(false)}>
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="cx-rules-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="cx-rules-h" className="dialog__title"><Swords size={18} aria-hidden="true" /> Contest rules</h2>
            <ul className="px-iv-rules">
              <li><Timer size={14} aria-hidden="true" /> {data?.minutes ?? 90} minutes for 3 problems, in full screen.</li>
              <li><ShieldAlert size={14} aria-hidden="true" /> No hints, no solution, no Ask XENIO, no fixes, no visualizer.</li>
              <li><Flag size={14} aria-hidden="true" /> Leaving full screen, this window or this page ends it at once, scored on what you solved. Esc and Back do nothing.</li>
            </ul>
            <div className="dialog__actions">
              <button type="button" className="btn btn--secondary" onClick={() => setRules(false)}>Not now</button>
              <button type="button" className="btn btn--primary" autoFocus onClick={() => void start()}>Start the contest</button>
            </div>
          </div>
        </div>
      )}
      {ending && <ConfirmDialog title="End the contest?" body="It is scored on what you have solved so far, and your rating moves."
        confirmLabel="End it" onCancel={() => setEnding(false)} onConfirm={() => { setEnding(false); terminate("ended"); }} />}
      {result && (
        <div className="scrim" onClick={() => setResult(null)}>
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="cx-res-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="cx-res-h" className="dialog__title"><Trophy size={18} aria-hidden="true" /> Contest over</h2>
            <p>{result.why[0]?.toUpperCase()}{result.why.slice(1)}. Solved {result.solved} of {result.problems.length} · score {result.score}.</p>
            <ul className="px-iv-rules">
              {result.problems.map((p, i) => <li key={p.id}><b>{String.fromCharCode(65 + i)}</b> {p.title}: {p.solved_s !== null ? `solved at ${mmss(p.solved_s)}, ${p.score} points${p.wrong ? ` (${p.wrong} wrong)` : ""}` : "not solved"}</li>)}
            </ul>
            <p className="cx-change">{result.change >= 0 ? <TrendingUp size={16} aria-hidden="true" /> : <TrendingDown size={16} aria-hidden="true" />} Rating {result.rating_before} → <b>{result.rating_after}</b> ({result.change >= 0 ? "+" : ""}{result.change})</p>
            <div className="dialog__actions"><button type="button" className="btn btn--primary" autoFocus onClick={() => setResult(null)}>OK</button></div>
          </div>
        </div>
      )}
    </div>
  );
}
