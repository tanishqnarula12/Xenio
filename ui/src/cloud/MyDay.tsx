// Your day on the phone: loads it, keeps it fresh while you look, and hands your presses to the server.
import { Loader2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { feel } from "../phone/door";
import { DayPlan } from "../plan/DayPlan";
import type { PlanAct, PlanState } from "../plan/types";
import { ask } from "./link";

export function MyDay() {
  const [state, setState] = useState<PlanState | null>(null);
  const [away, setAway] = useState<string | null>(null);
  const load = useCallback(() => ask<PlanState>("/api/plan").then((s) => { setState(s); setAway(null); }, (e: Error) => setAway(e.message)), []);
  useEffect(() => {
    void load();
    const again = () => { if (document.visibilityState === "visible") void load(); };
    const id = window.setInterval(again, 20_000);
    document.addEventListener("visibilitychange", again);
    return () => { window.clearInterval(id); document.removeEventListener("visibilitychange", again); };
  }, [load]);
  const act = useCallback<PlanAct>(async (op, more) => {
    feel(op === "done" || op === "todo_done" ? 14 : 6);
    const after = await ask<PlanState>("/api/plan", { op, ...more });
    setState(after);
    return after;
  }, []);
  if (!state) return away ? <p className="error-text" role="alert">{away}</p> : <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>;
  return <>{away && <p className="error-text" role="alert">{away}</p>}<DayPlan state={state} act={act} /></>;
}
