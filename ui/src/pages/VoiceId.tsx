// Voice ID in Settings: read three phrases once, then XENIO acts on spoken requests and spoken approvals only in your
// voice. Recording happens on XENIO's own microphone (where requests are heard); the voiceprint stays on this Mac.
import { Check, Fingerprint, Mic, ShieldCheck, ShieldX } from "lucide-react";
import { useEffect, useState } from "react";
import type { VoiceIdOp, VoiceIdStatus } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Button, ErrorNote, Section, Status } from "../components/ui";
import { useApp } from "../state/context";

const pct = (n: number | null | undefined) => (n == null ? "–" : n.toFixed(2));

export function VoiceIdSection({ engine }: { engine: boolean }) {
  const { app } = useApp();
  const [st, setSt] = useState<VoiceIdStatus | null>(null);
  const [busy, setBusy] = useState<VoiceIdOp | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [setup, setSetup] = useState(false);
  const [agree, setAgree] = useState<number[][]>([]);
  const [forgetting, setForgetting] = useState(false);

  useEffect(() => {
    let live = true;
    app.api.voiceId("status").then((s) => { if (live) setSt(s); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app]);

  const run = async (op: VoiceIdOp) => {
    setBusy(op); setError(null);
    try {
      const next = await app.api.voiceId(op);
      setSt(next);
      if (op === "sample") setAgree((a) => [...a, next.agree ?? []]);
      if (op === "restart") setAgree([]);
      if (op === "finish") setSetup(false);
      return next;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally { setBusy(null); }
  };
  const begin = async () => { setSetup(true); setAgree([]); await run("restart"); };

  if (!st) return <Section title="Voice ID" id="set-voiceid">{error ? <ErrorNote message={error} /> : <p className="meta">Loading…</p>}</Section>;
  const done = st.samples;
  const phrase = st.phrases[Math.min(done, st.phrases.length - 1)] ?? "";
  const test = st.test;
  const can = engine && st.configured;
  return (
    <Section title="Voice ID" id="set-voiceid">
      <p className="meta vid-state">
        {st.enabled ? <Status tone="ok" icon={ShieldCheck}>On</Status> : st.enrolled ? <Status tone="neutral">Off</Status> : <Status tone="neutral">Not set up</Status>}
        {" "}{st.enabled ? "XENIO acts on spoken requests and spoken approvals only in your voice. Anyone else is refused, out loud and in Activity."
          : "When on, XENIO acts only on your voice: someone else saying “Hey XENIO” or “yes” is refused."}
      </p>
      {!engine && <p className="meta">Voice ID needs XENIO's own microphone, which is not in use right now.</p>}
      {engine && !st.configured && <p className="meta">Voice ID needs XENIO's Nabh key (the one speech recognition uses).</p>}
      {error && <ErrorNote message={error} />}

      {setup ? (
        <div className="vid-setup" aria-label="Set up Voice ID">
          <ol className="vid-steps">
            {st.phrases.map((p, i) => (
              <li key={p} className={i < done ? "is-done" : i === done ? "is-now" : ""}>
                {i < done ? <Check size={14} aria-label="recorded" /> : <span className="vid-num">{i + 1}</span>}
                <span>{p}</span>
                {i < done && agree[i]?.length ? <span className="meta"> · agrees {agree[i].map(pct).join(", ")}</span> : null}
              </li>
            ))}
          </ol>
          {done < st.needed ? (
            <>
              <p className="vid-read">{busy === "sample" ? "Listening: read it now, at your normal voice" : "Press Record, then read out loud:"}</p>
              <blockquote className="vid-phrase">{phrase}</blockquote>
              <div className="vid-actions">
                <Button variant="primary" disabled={!can || busy !== null} onClick={() => void run("sample")}>
                  <Mic size={15} aria-hidden="true" /> {busy === "sample" ? "Listening…" : `Record phrase ${done + 1} of ${st.needed}`}
                </Button>
                <Button variant="quiet" disabled={busy !== null} onClick={() => { setSetup(false); void run("restart"); }}>Cancel</Button>
              </div>
            </>
          ) : (
            <div className="vid-actions">
              <Button variant="primary" disabled={busy !== null} onClick={() => void run("finish")}><Fingerprint size={15} aria-hidden="true" /> Save my voiceprint</Button>
              <Button variant="quiet" disabled={busy !== null} onClick={() => void begin()}>Start over</Button>
            </div>
          )}
          <p className="meta">Somewhere quiet, as you would talk to XENIO. The voiceprint (192 numbers) is kept only in XENIO's data folder on this Mac.</p>
        </div>
      ) : st.enrolled ? (
        <>
          <label className="choice"><input type="checkbox" checked={st.enabled} disabled={busy !== null}
            onChange={(e) => void run(e.target.checked ? "on" : "off")} /> Act only on my voice</label>
          <div className="vid-actions">
            <Button disabled={!can || busy !== null} onClick={() => void run("test")}>
              <Mic size={15} aria-hidden="true" /> {busy === "test" ? "Listening: say anything…" : "Test my voice"}
            </Button>
            <Button variant="quiet" disabled={!can || busy !== null} onClick={() => void begin()}>Set up again</Button>
            <Button variant="danger" disabled={busy !== null} onClick={() => setForgetting(true)}>Forget my voiceprint</Button>
          </div>
          {test && (
            <p className={`vid-test vid-test--${test.kind}`} role="status">
              {test.kind === "you" ? <><ShieldCheck size={15} aria-hidden="true" /> That's you: match {pct(test.score)} (needs {pct(st.threshold)})</>
                : test.kind === "not_you" ? <><ShieldX size={15} aria-hidden="true" /> Not a match: {pct(test.score)} (needs {pct(st.threshold)}). XENIO would refuse this.</>
                  : test.kind === "unsure" ? <>Too short to tell: say a whole sentence.</>
                    : <>Could not check: {test.why}</>}
            </p>
          )}
          <p className="meta">Spoken approvals: say “yes, go ahead” (a single “yes” is too short to tell whose voice it is, so it goes to the screen).</p>
        </>
      ) : (
        <div className="vid-actions">
          <Button variant="primary" disabled={!can || busy !== null} onClick={() => void begin()}><Fingerprint size={15} aria-hidden="true" /> Set up Voice ID</Button>
        </div>
      )}
      {forgetting && (
        <ConfirmDialog title="Forget your voiceprint?" body="Voice ID turns off and the voiceprint is deleted from this Mac. You can set it up again any time."
          confirmLabel="Forget it" onCancel={() => setForgetting(false)} onConfirm={() => { setForgetting(false); void run("forget"); }} />
      )}
    </Section>
  );
}
