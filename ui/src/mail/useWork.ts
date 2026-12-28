import { useEffect, useRef, useState } from "react";
import type { Doing, Work } from "./types";

const ASK = 2500, SHOWN = 1900; // ms between two questions, and for which a step is shown that was over before the page heard of it

/** What the mailroom does now. ``ask`` is only called while somebody looks. Steps that began and ended between two questions are shown one after the other, for a moment each. */
export function useWork(first: Work | null | undefined, ask?: () => Promise<Work | null>): { now: Doing[]; last: Doing | null } {
  const [now, setNow] = useState<Doing[]>([]);
  const [last, setLast] = useState<Doing | null>(null);
  const seen = useRef<Set<number> | null>(null), line = useRef<Doing[]>([]), timer = useRef(0), running = useRef<Doing[]>([]), asking = useRef(ask);
  asking.current = ask;
  const take = useRef((work: Work | null | undefined) => {
    if (!work) return;
    const known = seen.current ??= new Set(work.ended.map((x) => x.n)); // what was over before you came is not played again
    running.current = work.now;
    for (const x of work.now) known.add(x.n);
    line.current.push(...work.ended.filter((x) => !known.has(x.n)));
    for (const x of work.ended) known.add(x.n);
    line.current = line.current.slice(-6);
    setLast(work.ended.filter((x) => x.step !== "gmail").at(-1) ?? null);
    if (!timer.current) play();
  });
  const play = () => {
    const next = line.current.shift();
    setNow(running.current.length ? running.current : next ? [next] : []);
    timer.current = next ? window.setTimeout(play, SHOWN) : 0;
  };
  useEffect(() => { take.current(first); }, [first]);
  useEffect(() => {
    if (!ask) return;
    let here = true, busy = false;
    const id = window.setInterval(() => {
      if (busy || document.visibilityState !== "visible") return;
      busy = true;
      asking.current!().then((work) => { if (here) take.current(work); }).catch(() => undefined).finally(() => { busy = false; }); // a weak line: the next one
    }, ASK);
    return () => { here = false; window.clearInterval(id); };
  }, [Boolean(ask)]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return { now, last };
}
