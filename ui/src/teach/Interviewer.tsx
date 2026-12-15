// The talking mock interviewer (2026-12-11), inside a strict interview round: XENIO says its lines out loud (its own voice), you answer
// by voice (recorded here, turned into words by XENIO's speech recognition), and it answers in a sentence or two: questions and
// nudges, never the solution. A failing or passing submission gets a line too. When the round ends, a scorecard.
// 2026-12-12: run the way real rounds are at the problem's level (a phone screen for Easy, an onsite round for Medium, a bar raiser for
// Hard: app/teacher/dsa.py MOCK_STYLE), with time checks and a prompt when the candidate goes blank.
import { Mic, MicOff, Square, UserRound } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { DsaMockScore } from "../api/types";
import { useApp } from "../state/context";
import { Speaker, startRecording, type Recording } from "../voice/audio";

type Phase = "idle" | "speaking" | "listening" | "thinking";
interface Turn { who: "interviewer" | "you"; text: string }

/** Asks for the microphone before the round starts (a permission prompt during the round could count as leaving the window). */
export async function microphoneReady(): Promise<string | null> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
    return null;
  } catch {
    return "The microphone is not allowed for this page, so the interviewer cannot hear you. Allow it, or start without the interviewer.";
  }
}

/** the round as a real one runs at this level (2026-12-12): its name, and how long a silence lasts before the interviewer speaks up */
interface Opened { say: string; style?: string; level?: string; quiet?: number }
const QUIET_MAX = 3;  // "you've gone quiet" at most this many times a round

export function Interviewer({ problemId, code, verdict, judgedAt, left = null, limit = 0 }: {
  problemId: number; code: string; verdict: string | null; judgedAt: number; left?: number | null; limit?: number;
}) {
  const { app } = useApp();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const speaker = useRef(new Speaker());
  const rec = useRef<Recording | null>(null);
  const codeNow = useRef(code);
  codeNow.current = code;
  const [style, setStyle] = useState<{ name: string; level: string } | null>(null);
  const quietAfter = useRef(0);
  const lastActive = useRef(Date.now());
  const quietSaid = useRef(0);
  const leftNow = useRef(left);
  leftNow.current = left;
  const phaseNow = useRef<Phase>("idle");
  phaseNow.current = phase;
  // a round already past halfway (a reload) does not announce it again
  const half = useRef(left !== null && limit > 0 && left <= limit / 2);
  const late = useRef(left !== null && limit > 0 && left <= limit * 0.15);
  useEffect(() => { lastActive.current = Date.now(); }, [code]);  // typing is not a silence
  const call = useCallback((body: Record<string, unknown>) => app.api.changeLearning({ action: "dsa_interviewer", id: problemId, ...body }) as unknown as Promise<{ say: string }>, [app, problemId]);

  const say = useCallback(async (text: string) => {
    if (!text) return;
    setTurns((t) => [...t, { who: "interviewer", text }]);
    try {
      const wav = await app.api.speak(text);
      await speaker.current.play(wav, { onStart: () => setPhase("speaking"), onEnd: () => { setPhase("idle"); lastActive.current = Date.now(); } });
    } catch {
      setPhase("idle");  // no voice output here: the words are on screen
    }
    lastActive.current = Date.now();
  }, [app]);

  // the first words, once
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    (call({ op: "open" }) as Promise<Opened>).then((r) => {
      if (r.style) setStyle({ name: r.style, level: r.level ?? "" });
      quietAfter.current = r.quiet ?? 0;
      void say(r.say);
    }, (e: Error) => setError(e.message));
  }, [call, say]);
  // as in a real round: a time check at halfway and near the end, and a prompt when the candidate has gone quiet (no words, no typing)
  useEffect(() => {
    const tick = setInterval(() => {
      if (phaseNow.current !== "idle" || !opened.current) return;
      const l = leftNow.current;
      let event = "";
      if (l !== null && limit > 0 && !late.current && l <= limit * 0.15) { late.current = true; half.current = true; event = "late"; }
      else if (l !== null && limit > 0 && !half.current && l <= limit / 2) { half.current = true; event = "half"; }
      else if (quietAfter.current && quietSaid.current < QUIET_MAX && Date.now() - lastActive.current > quietAfter.current * 1000) { quietSaid.current += 1; event = "quiet"; }
      if (!event) return;
      lastActive.current = Date.now();
      call({ op: "event", verdict: event, code: codeNow.current }).then((r) => say(r.say), () => undefined);
    }, 5000);
    return () => clearInterval(tick);
  }, [call, say, limit]);
  // a submission's verdict gets a line (each judging once)
  const lastJudged = useRef(judgedAt);
  useEffect(() => {
    if (!verdict || judgedAt === lastJudged.current) return;
    lastJudged.current = judgedAt;
    call({ op: "event", verdict, code: codeNow.current }).then((r) => say(r.say), () => undefined);
  }, [verdict, judgedAt, call, say]);
  // the code as it grows, every 30 s when it changed, for the replay afterwards (app/teacher/replay.py)
  const snapped = useRef("");
  useEffect(() => {
    const tick = setInterval(() => {
      const code = codeNow.current;
      if (!opened.current || !code || code === snapped.current) return;
      snapped.current = code;
      call({ op: "snap", code }).catch(() => undefined);
    }, 30000);
    return () => clearInterval(tick);
  }, [call]);
  useEffect(() => () => { speaker.current.stop(); rec.current?.cancel(); }, []);

  const answer = async () => {
    if (phase === "listening") { rec.current?.stop(); return; }
    speaker.current.stop();
    setError(null);
    try {
      const r = await startRecording({ maxSeconds: 60, silenceSeconds: 1.8, noSpeechSeconds: 10 });
      rec.current = r;
      setPhase("listening");
      const wav = await r.done;
      rec.current = null;
      if (!wav) { setPhase("idle"); return; }
      setPhase("thinking");
      const { text } = await app.api.transcribe(wav);
      if (!text.trim()) { setPhase("idle"); setError("Nothing was heard: try again, a little louder."); return; }
      setTurns((t) => [...t, { who: "you", text }]);
      lastActive.current = Date.now();
      const out = await call({ op: "turn", text, code: codeNow.current });
      setPhase("idle");
      await say(out.say);
    } catch (e) {
      rec.current = null;
      setPhase("idle");
      setError((e as Error).message);
    }
  };

  const last = [...turns].reverse().find((t) => t.who === "interviewer");
  return (
    <div className={`mi mi--${phase}`} role="region" aria-label="Mock interviewer">
      <span className="mi-who"><UserRound size={15} aria-hidden="true" /> Interviewer{style && <span className="mi-style"> · {style.name}{style.level ? `, ${style.level}` : ""}</span>}</span>
      <p className="mi-line" aria-live="polite">{phase === "thinking" ? "…" : last?.text ?? "…"}</p>
      <button type="button" className={`mi-talk ${phase === "listening" ? "is-on" : ""}`} disabled={phase === "thinking"} onClick={() => void answer()}
        aria-label={phase === "listening" ? "Done answering" : "Answer out loud"}>
        {phase === "listening" ? <><Square size={13} aria-hidden="true" /> Done</> : phase === "thinking" ? <><MicOff size={13} aria-hidden="true" /> Thinking</> : <><Mic size={13} aria-hidden="true" /> Answer</>}
      </button>
      {turns.length > 1 && <button type="button" className="mi-more" onClick={() => setShowAll((v) => !v)}>{showAll ? "Hide" : "Transcript"}</button>}
      {error && <p className="mi-error" role="alert">{error}</p>}
      {showAll && (
        <ol className="mi-log">{turns.map((t, i) => <li key={i} className={`mi-log__${t.who}`}><b>{t.who === "you" ? "You" : "Interviewer"}</b> {t.text}</li>)}</ol>
      )}
    </div>
  );
}

const GRADES = ["", "Weak", "Mixed", "Good", "Strong"];

/** The scorecard, once the round is over (asked for once; kept by XENIO). */
export function MockScorecard({ problemId }: { problemId: number }) {
  const { app } = useApp();
  const [score, setScore] = useState<DsaMockScore | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    (app.api.changeLearning({ action: "dsa_interviewer", id: problemId, op: "score" }) as unknown as Promise<{ score: DsaMockScore }>)
      .then((r) => { if (live) setScore(r.score); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app, problemId]);
  if (error) return <p className="meta">{error}</p>;
  if (!score) return <p className="meta">The interviewer is writing your scorecard…</p>;
  return (
    <div className="mi-card" aria-label="Interviewer's scorecard">
      <p className={`mi-hire mi-hire--${score.hire.replace(/\s+/g, "-").toLowerCase()}`}><b>{score.hire}</b></p>
      <dl className="mi-grades">
        {([["Communication", score.communication], ["Problem solving", score.problem_solving], ["Coding", score.coding], ["Testing", score.testing]] as const).map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd><span className="mi-dots" aria-label={`${v} of 4`}>{[1, 2, 3, 4].map((n) => <i key={n} className={n <= v ? "is-on" : ""} />)}</span> {GRADES[v]}</dd></div>
        ))}
      </dl>
      {score.best && <p><b>Best:</b> {score.best}</p>}
      {score.improve && <p><b>Work on:</b> {score.improve}</p>}
      {score.notes.length > 0 && <ul className="meta">{score.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </div>
  );
}
