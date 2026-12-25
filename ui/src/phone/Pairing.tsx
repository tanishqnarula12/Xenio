import { Check, Laptop } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Agent } from "../agent/Agent";
import { agentLook } from "../agent/look";
import { useAppInfo } from "../cloud/app";
import type { OrbState } from "../api/types";
import { Glass } from "../components/Glass";
import { XenioMark } from "../components/XenioMark";
import { usePrefersReducedMotion } from "../motion/motion";
import { door as realDoor, feel, phoneName, type Asked, type Door } from "./door";

const KEPT = "xenio.asking";
const css = (c: readonly number[]) => `rgb(${c.join(" ")})`;
type Step = { at: "start" } | { at: "asking"; asked: Asked } | { at: "in" };

function kept(): Asked | null { // the phone may put the page away while you walk to the Mac
  try { return JSON.parse(sessionStorage.getItem(KEPT) ?? "null") as Asked | null; } catch { return null; }
}
const keep = (asked: Asked | null) => { try { if (asked) sessionStorage.setItem(KEPT, JSON.stringify(asked)); else sessionStorage.removeItem(KEPT); } catch { /* private window */ } };

/** The first time on a phone: it shows six digits, you allow it on the Mac, and it is yours. */
export function Pairing({ onIn, door = realDoor }: { onIn: () => void; door?: Pick<Door, "ask" | "check"> }) {
  const [step, setStep] = useState<Step>(() => { const asked = kept(); return asked ? { at: "asking", asked } : { at: "start" }; });
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [taps, setTaps] = useState(0);
  const reduced = usePrefersReducedMotion(); // XENIO's own setting is not known before the phone is in
  const enter = useRef(onIn);
  enter.current = onIn;
  const own = useAppInfo()?.name;
  useEffect(() => { if (own) setName((was) => was || own); else void phoneName().then((n) => setName((was) => was || n)); }, [own]);

  const ask = async () => {
    feel();
    setBusy(true);
    setProblem(null);
    setTaps((n) => n + 1);
    try {
      const asked = await door.ask(name.trim() || "My phone");
      keep(asked);
      setStep({ at: "asking", asked });
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const asked = step.at === "asking" ? step.asked : null;
  useEffect(() => {
    if (!asked) return;
    let on = true, id = 0;
    const look = async () => {
      try {
        const { state } = await door.check(asked);
        if (!on) return;
        if (state !== "waiting") keep(null);
        if (state === "allowed") { feel([14, 50, 14, 50, 30]); setTaps((n) => n + 1); setStep({ at: "in" }); return; }
        if (state !== "waiting") {
          setProblem(state === "refused" ? "Your Mac said no to this phone." : "That code has run out. Press “Add a phone” on your Mac and try again.");
          setStep({ at: "start" });
          return;
        }
      } catch { /* the Mac did not answer this time: asked again */ }
      if (on) id = window.setTimeout(() => void look(), 1500);
    };
    void look();
    return () => { on = false; window.clearTimeout(id); };
  }, [asked, door]);
  useEffect(() => {
    if (step.at !== "in") return;
    const id = window.setTimeout(() => enter.current(), 1500);
    return () => window.clearTimeout(id);
  }, [step.at]);

  const state: OrbState = step.at === "in" ? "COMPLETED" : step.at === "asking" ? "WAITING_APPROVAL" : "IDLE";
  const look = useMemo(() => agentLook(state, {}), [state]);
  return (
    <main className="ph ph-pair" style={{ "--phase": css(look.key), "--phase-rim": css(look.rim), "--phase-spark": css(look.spark) } as CSSProperties}>
      <p className="ph-pair__brand"><XenioMark size={20} /> XENIO</p>
      <div className="ph-stage"><Agent state={state} label={step.at === "in" ? "Connected" : "Hello"} look={look} reducedMotion={reduced} tap={taps} /></div>
      <div className="ph-pair__words" key={step.at}>
        {step.at === "start" && (
          <>
            <h1>Your Mac, in your pocket.</h1>
            <p>On your Mac, open XENIO, then Settings, Phone, and press <strong>Add a phone</strong>.</p>
            {problem && <p className="ph-pair__problem" role="alert">{problem}</p>}
            <label className="ph-pair__name"><span className="sr-only">What to call this phone</span>
              <input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} placeholder="What to call this phone" autoComplete="off" enterKeyHint="go"
                onKeyDown={(e) => { if (e.key === "Enter") void ask(); }} /></label>
            <button type="button" className="glass talk-btn ph-pair__go" disabled={busy} onClick={() => void ask()}><Glass /><span className="talk-btn__ring" aria-hidden="true" />{busy ? "Asking…" : "Connect"}</button>
          </>
        )}
        {asked && (
          <>
            <h1>Does your Mac show this?</h1>
            <p className="ph-code" aria-label={`Code ${asked.code.split("").join(" ")}`}>{asked.code.split("").map((d, i) => <span key={i} style={{ "--i": i } as CSSProperties} aria-hidden="true">{d}</span>)}</p>
            <p className="ph-pair__wait"><Laptop size={16} aria-hidden="true" /> If they match, press Allow there.</p>
            <button type="button" className="ph-pill" onClick={() => { keep(null); setStep({ at: "start" }); }}>Start again</button>
          </>
        )}
        {step.at === "in" && <><h1><Check size={26} aria-hidden="true" /> You're in.</h1><p>Say anything. Your Mac hears it.</p></>}
      </div>
    </main>
  );
}
