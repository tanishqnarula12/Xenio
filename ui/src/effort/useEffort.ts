import { useEffect, useState } from "react";
import type { Effort } from "../api/types";
import { useApp, useAppState } from "../state/context";

/** How hard the model in use thinks now, for pages without the slider; it follows the slider wherever that is moved. */
export function useEffort(): Effort | null {
  const { app } = useApp();
  const changed = useAppState((s) => s.modelChanged);
  const [effort, setEffort] = useState<Effort | null>(null);
  useEffect(() => {
    let here = true;
    app.api.models().then((cat) => {
      if (here) setEffort([...cat.measured, ...cat.more].find((m) => m.id === (cat.in_use || cat.current))?.effort ?? null);
    }).catch(() => {}); // not known: the usual look
    return () => { here = false; };
  }, [app, changed]);
  return effort;
}
