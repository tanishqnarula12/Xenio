import { useEffect, useState } from "react";
import { ApiError, HttpApi } from "../api/client";
import { app as native, appRecorder, inApp, keepFiles, meetMac } from "../cloud/app";
import { XenioMark } from "../components/XenioMark";
import { AppProvider } from "../state/context";
import { AppController } from "../state/controller";
import { Store } from "../state/store";
import { useAppState } from "../state/context";
import { door, type PhoneMe } from "./door";
import { Pairing } from "./Pairing";
import { PhoneApp } from "./PhoneApp";

/** Removed on the Mac while it was open: straight to the first screen, not a dead page. */
function Guarded({ me, onOut }: { me: PhoneMe; onOut: () => void }) {
  const out = useAppState((s) => s.stream === "unauthorized");
  useEffect(() => { if (out) onOut(); }, [out, onOut]);
  return <PhoneApp first={me} />;
}

function Signed({ me, onOut }: { me: PhoneMe; onOut: () => void }) {
  const [made] = useState(() => {
    const store = new Store();
    const app = new AppController(new HttpApi(null), store);
    app.phone = true;
    const recorder = appRecorder(); // in the app the phone's own recorder listens
    if (recorder) app.recorder = recorder;
    return { store, app };
  });
  useEffect(() => { void made.app.init(); return () => made.app.dispose(); }, [made]);
  return <AppProvider store={made.store} app={made.app}><Guarded me={me} onOut={onOut} /></AppProvider>;
}

/** XENIO opened from its private address: in if this phone was allowed, otherwise the first screen. */
export function PhoneStart() {
  const [me, setMe] = useState<PhoneMe | null | undefined>(undefined);
  const [problem, setProblem] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    document.documentElement.classList.add("phone");
    if (inApp()) { // the app has its own notifications
      const nothing = () => undefined; // until the page itself is there (PhoneApp)
      meetMac({ go: (page) => { location.hash = `#/${page}`; }, back: nothing, away: nothing, named: nothing });
      keepFiles();
      native.root(true);
      native.ready();
    }
    else void navigator.serviceWorker?.register("/sw.js").catch(() => undefined);
  }, []);
  useEffect(() => {
    let id = 0;
    door.me().then((m) => { setProblem(null); setMe(m); }, (e: Error) => {
      if (e instanceof ApiError && e.status === 401) { setMe(null); return; }
      setProblem(e.message);
      id = window.setTimeout(() => setTries((n) => n + 1), 3000);
    });
    return () => window.clearTimeout(id);
  }, [tries]);
  if (me) return <Signed me={me} onOut={() => setMe(null)} />;
  if (me === null) return <Pairing onIn={() => setTries((n) => n + 1)} />;
  return <main className="ph ph-wait"><XenioMark size={44} />{problem && <p role="status">{problem}</p>}</main>;
}
