// The interview replay (2026-12-12): a round with the talking interviewer on one timeline (what was said, the code as it grew, every
// Run and Submit), the moments the candidate went quiet marked, and for the longest ones what a strong candidate might have said out loud
// then (app/teacher/replay.py). Scrub or play it back; the code shown is the code at that moment.
import { ArrowLeft, Lightbulb, MessageSquare, Pause, Play, UserRound, VolumeX } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { highlight } from "./code";

interface Ev { t: number; kind: "you" | "interviewer" | "code" | "submit"; text?: string; event?: string; hint?: boolean; snap?: number; lines?: number; verdict?: string; passed?: number; total?: number }
interface Quiet { from: number; to: number; seconds: number; said_before: string; asked: string; snap: number | null; advise: boolean; say?: string; why?: string }
interface ReplayData {
  id: number; problem_id: number; title: string; level: string; style: string; started: string; length: number; limit: number; language?: string;
  events: Ev[]; snaps: string[]; quiet: Quiet[]; quiet_after: number; score: { hire?: string } | null; talked: number; advice_ready: boolean;
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const SPEED = 10;  // playback: ten seconds of the round a second

export function ReplayPage({ problemId, mockId }: { problemId: number; mockId: number | null }) {
  const { app } = useApp();
  const [data, setData] = useState<ReplayData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    let live = true;
    (app.api.changeLearning({ action: "dsa_interviewer", id: problemId, op: "replay", text: mockId ? String(mockId) : "" }) as unknown as Promise<{ replay: ReplayData }>)
      .then((r) => { if (live) setData(r.replay); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app, problemId, mockId]);

  useEffect(() => {
    if (!playing || !data) return;
    const tick = setInterval(() => setT((x) => {
      const next = Math.min(data.length, x + SPEED / 4);
      if (next >= data.length) setPlaying(false);
      return next;
    }), 250);
    return () => clearInterval(tick);
  }, [playing, data]);

  const shown = useMemo(() => (data ? data.events.filter((e) => e.t <= t && (e.kind === "you" || e.kind === "interviewer" || e.kind === "submit")) : []), [data, t]);
  const code = useMemo(() => {
    if (!data) return "";
    const last = [...data.events].reverse().find((e) => e.kind === "code" && e.t <= t);
    return last?.snap !== undefined ? data.snaps[last.snap] ?? "" : "";
  }, [data, t]);
  const inQuiet = data?.quiet.find((q) => t >= q.from && t < q.to);
  const jump = useCallback((to: number) => { setPlaying(false); setT(to); }, []);

  if (error) return <div className="ir"><a className="px-ws__back" href={href("practice", String(problemId))}><ArrowLeft size={14} aria-hidden="true" /> Back</a><ErrorNote message={error} /></div>;
  if (!data) return <div className="ir"><Loading what="the replay" /></div>;
  const pct = (s: number) => `${data.length ? (100 * s) / data.length : 0}%`;
  const quietTotal = data.quiet.reduce((n, q) => n + q.seconds, 0);
  return (
    <div className="ir">
      <a className="px-ws__back" href={href("practice", String(problemId))}><ArrowLeft size={14} aria-hidden="true" /> {data.title}</a>
      <header className="ir-head">
        <h1>Interview replay</h1>
        <p className="meta">{data.style}, {data.level} · {mmss(data.length)} of {mmss(data.limit)} · you spoke {data.talked} time{data.talked === 1 ? "" : "s"} ·
          {" "}{data.quiet.length ? `${data.quiet.length} quiet moment${data.quiet.length === 1 ? "" : "s"} (${mmss(quietTotal)} in all)` : "no long silences"}
          {data.score?.hire ? ` · ${data.score.hire}` : ""}</p>
      </header>

      <div className="ir-controls">
        <button type="button" className="px-icon st-play" onClick={() => { if (t >= data.length) setT(0); setPlaying((p) => !p); }} aria-label={playing ? "Pause" : "Play"}>
          {playing ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}</button>
        <div className="ir-track" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); jump(Math.round(((e.clientX - r.left) / r.width) * data.length)); }}>
          {data.quiet.map((q) => <span key={q.from} className={`ir-quiet ${q.advise ? "is-long" : ""}`} style={{ left: pct(q.from), width: pct(q.seconds) }} title={`Quiet ${mmss(q.from)}–${mmss(q.to)}`} />)}
          {data.events.map((e, i) => (
            <span key={i} className={`ir-mark ir-mark--${e.kind} ${e.hint ? "is-hint" : ""} ${e.kind === "submit" ? (e.verdict === "accepted" ? "is-ok" : "is-no") : ""}`} style={{ left: pct(e.t) }} />
          ))}
          <span className="ir-head-line" style={{ left: pct(t) }} />
        </div>
        <span className="meta tabular">{mmss(t)}</span>
      </div>
      <label className="sr-only" htmlFor="ir-scrub">Time in the round</label>
      <input id="ir-scrub" type="range" className="st-slider ir-scrub" min={0} max={data.length} value={t} onChange={(e) => jump(Number(e.target.value))} />
      <p className="ir-legend meta"><i className="ir-dot ir-dot--you" /> you <i className="ir-dot ir-dot--interviewer" /> interviewer <i className="ir-dot ir-dot--hint" /> hint
        <i className="ir-dot ir-dot--code" /> code changed <i className="ir-dot ir-dot--submit" /> run / submit <i className="ir-band" /> quiet</p>

      {inQuiet && (
        <div className="ir-now-quiet" role="status"><VolumeX size={15} aria-hidden="true" /> You went quiet here for {mmss(inQuiet.seconds)}.
          {inQuiet.say && <> A strong candidate might have said: <q>{inQuiet.say}</q></>}</div>
      )}
      <div className="ir-body">
        <ol className="ir-talk" aria-label="What was said, up to this moment">
          {shown.length === 0 && <li className="meta">Nothing yet.</li>}
          {shown.map((e, i) => e.kind === "submit" ? (
            <li key={i} className={`ir-sub ${e.verdict === "accepted" ? "is-ok" : "is-no"}`}><span className="tabular meta">{mmss(e.t)}</span> Submitted: {e.verdict} {e.passed}/{e.total}</li>
          ) : (
            <li key={i} className={`ir-line ir-line--${e.kind}`}>
              <span className="tabular meta">{mmss(e.t)}</span>
              <b>{e.kind === "you" ? <><MessageSquare size={12} aria-hidden="true" /> You</> : <><UserRound size={12} aria-hidden="true" /> Interviewer</>}</b>
              {e.hint && <span className="ir-hint"><Lightbulb size={11} aria-hidden="true" /> hint</span>} {e.text}
            </li>
          ))}
        </ol>
        <pre className="ir-code" aria-label="Your code at this moment"><code>{code ? highlight(code, data.language || "python") : <span className="meta">No code yet.</span>}</code></pre>
      </div>

      <section className="ir-moments" aria-label="Quiet moments">
        <h2>When you went quiet</h2>
        {data.quiet.length === 0 ? <p className="meta">No silence longer than {mmss(data.quiet_after)}: you kept talking or typing the whole round. That's what interviewers want.</p> : (
          <ol>{data.quiet.map((q) => (
            <li key={q.from} className={q.advise ? "is-long" : ""}>
              <p><button type="button" className="ir-jump tabular" onClick={() => jump(q.from)}>{mmss(q.from)}–{mmss(q.to)}</button> <b>{mmss(q.seconds)}</b> without a word or a keystroke</p>
              {q.said_before && <p className="meta">Before it, you'd said: “{q.said_before}”</p>}
              {q.asked && <p className="meta">The interviewer had said: “{q.asked}”</p>}
              {q.say ? (
                <div className="ir-advice"><p><Lightbulb size={14} aria-hidden="true" /> A strong candidate might have said:</p><q>{q.say}</q>{q.why && <p className="meta">{q.why}</p>}</div>
              ) : q.advise && !data.advice_ready ? <p className="meta">XENIO couldn't write the advice this time: open the replay again later.</p> : null}
            </li>
          ))}</ol>
        )}
      </section>
    </div>
  );
}
