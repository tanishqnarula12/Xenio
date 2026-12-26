// XENIO on your phone, in the Mac's Settings (app/ui/remote.py). Off until you switch it on; a phone comes in only by your yes
// here, and Remove ends it at once. You sign in to Tailscale on Tailscale's own page: XENIO never sees a password.
import { Check, ExternalLink, Loader2, Plus, Smartphone, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { RemoteOp, RemoteStatus } from "../api/types";
import { Button, ErrorNote, Section, Status, Time } from "../components/ui";
import { useApp } from "../state/context";
import { useResource } from "../state/useResource";

/** The address as a QR code, for the phone's camera. Drawn here: the address goes to no website. */
function Code({ text }: { text: string }) {
  const [path, setPath] = useState<{ d: string; size: number } | null>(null);
  useEffect(() => {
    let on = true;
    void import("qrcode-generator").then(({ default: qrcode }) => {
      const qr = qrcode(0, "M");
      qr.addData(text);
      qr.make();
      const size = qr.getModuleCount();
      let d = "";
      for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (qr.isDark(y, x)) d += `M${x} ${y}h1v1h-1z`;
      if (on) setPath({ d, size });
    });
    return () => { on = false; };
  }, [text]);
  return <div className="pa-qr">{path && <svg viewBox={`-2 -2 ${path.size + 4} ${path.size + 4}`} role="img" aria-label={`QR code for ${text}`} shapeRendering="crispEdges"><path d={path.d} fill="currentColor" /></svg>}</div>;
}

const ANDROID = "https://play.google.com/store/apps/details?id=com.tailscale.ipn";

export function PhoneSection() {
  const { app } = useApp();
  const [st, setSt] = useState<RemoteStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const live = useResource(() => app.api.remote("status"), ["remote"]);
  useEffect(() => { if (live.data) setSt(live.data); }, [live.data]);
  const adding = (st?.adding ?? 0) > 0;
  useEffect(() => { // the ten minutes run out by themselves
    if (!adding) return;
    const id = window.setInterval(() => void app.api.remote("status").then(setSt, () => undefined), 5000);
    return () => window.clearInterval(id);
  }, [adding, app]);

  const act = async (op: RemoteOp, extra?: { id?: string; on?: boolean }, said = "") => {
    setBusy(op + (extra?.id ?? ""));
    setError(null);
    setNote("");
    try { setSt(await app.api.remote(op, extra)); setNote(said); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  if (!st) return <Section title="Phone" id="set-phone">{live.error ? <ErrorNote message={live.error} /> : <p className="meta">Loading…</p>}</Section>;
  const ready = st.on && st.state === "ready" && Boolean(st.address);
  return (
    <Section title="Phone" id="set-phone">
      <label className="choice"><input type="checkbox" checked={st.on} disabled={busy === "on" || busy === "off"} onChange={(e) => void act(e.target.checked ? "on" : "off")} /> Use XENIO from my phone</label>
      <p className="meta">Talk to XENIO and give your Mac work from anywhere. The phone reaches this Mac over your own private Tailscale network, never the public internet, and only phones you allow here get in.</p>
      {error && <ErrorNote message={error} />}
      <p className="sr-only" role="status">{note}</p>
      {st.on && (
        <div className="pa" aria-live="polite">
          {st.state === "missing" && <p><Status tone="attention">Tailscale is not installed</Status> <span className="meta">{document.documentElement.dataset.platform === "linux"
            ? <>Get it from <a href="https://tailscale.com/download/linux" target="_blank" rel="noreferrer">tailscale.com</a>; XENIO finds it by itself.</>
            : <>Run <code>brew install tailscale</code> in Terminal; XENIO finds it by itself.</>}</span></p>}
          {(st.state === "starting" || st.state === "off") && <p className="meta"><Loader2 size={14} className="spin-when-motion pa-inline" aria-hidden="true" /> Opening your private network…</p>}
          {st.state === "problem" && <ErrorNote message={st.why ?? "Tailscale has a problem."} />}
          {st.state === "sign_in" && (
            <div className="pa-step"><p><strong>Sign in to Tailscale</strong></p><p className="meta">It is free. Its own page opens in your browser; use the same account on your phone. This Mac joins your network as “xenio”.</p>
              <Button variant="primary" onClick={() => void act("link")}>Sign in <ExternalLink size={14} aria-hidden="true" /></Button></div>
          )}
          {st.state === "https" && (
            <div className="pa-step"><p><strong>One switch on Tailscale's page</strong></p><p className="meta">Allow HTTPS for your network, so the phone gets a proper secure address. The name of this machine (“xenio” and your network's name) then appears in the public list of certificates; nothing else does.</p>
              <Button variant="primary" onClick={() => void act("link")}>Open the page <ExternalLink size={14} aria-hidden="true" /></Button></div>
          )}
          {st.asking.map((a) => (
            <div key={a.id} className="pa-ask" role="alertdialog" aria-label={`${a.name} wants to use XENIO`}>
              <Smartphone size={20} aria-hidden="true" />
              <div><p><strong>{a.name}</strong> wants to use XENIO</p><p className="pa-ask__code" aria-label={`Code ${a.code.split("").join(" ")}`}>{a.code.slice(0, 3)} {a.code.slice(3)}</p><p className="meta">Allow it only if your phone shows these numbers.</p></div>
              <div className="button-row"><Button variant="primary" disabled={busy !== null} onClick={() => void act("allow", { id: a.id }, `${a.name} can use XENIO now`)}><Check size={15} aria-hidden="true" /> Allow</Button>
                <Button disabled={busy !== null} onClick={() => void act("refuse", { id: a.id })}><X size={15} aria-hidden="true" /> Refuse</Button></div>
            </div>
          ))}
          {ready && adding && !st.asking.length && (
            <div className="pa-add">
              <Code text={st.address!} />
              <ol>
                <li>On your phone, install <a href={ANDROID} target="_blank" rel="noreferrer">Tailscale</a>, sign in with the same account and switch it on.</li>
                <li>Open XENIO Mobile and touch My Mac. Without the app, point the camera at this code, or open <code>{st.address!.replace(/^https:\/\/|\/$/g, "")}</code> in Chrome.</li>
                <li>Press Connect there, then allow it here.</li>
              </ol>
              <Button variant="quiet" onClick={() => void act("done")}>Stop adding</Button>
            </div>
          )}
          {ready && !adding && <p><Status tone="ok">Ready</Status> <span className="meta">{st.address}</span></p>}
          {ready && !adding && <Button variant={st.devices.length ? "secondary" : "primary"} disabled={busy !== null} onClick={() => void act("add")}><Plus size={15} aria-hidden="true" /> Add a phone</Button>}
          {st.devices.length > 0 && (
            <ul className="rows pa-devices" aria-label="Phones that can use XENIO">
              {st.devices.map((d) => (
                <li key={d.id} className="row"><Smartphone size={16} aria-hidden="true" /><span className="row-main">{d.name} <span className="meta">{d.seen ? <>used <Time iso={d.seen} /></> : "not used yet"}{d.notes ? " · gets notifications" : ""}</span></span>
                  {removing === d.id ? <span className="button-row"><Button variant="danger" onClick={() => { setRemoving(null); void act("remove", { id: d.id }, `${d.name} was removed`); }}>Remove</Button><Button variant="quiet" onClick={() => setRemoving(null)}>Keep</Button></span>
                    : <Button variant="quiet" aria-label={`Remove ${d.name}`} onClick={() => setRemoving(d.id)}>Remove</Button>}</li>
              ))}
            </ul>
          )}
          {st.devices.some((d) => d.notes) && <Button variant="quiet" disabled={busy !== null} onClick={() => void act("test", undefined, "Sent")}>{note === "Sent" ? "Sent: look at your phone" : "Send a test notification"}</Button>}
          <label className="choice"><input type="checkbox" checked={st.screen} onChange={(e) => void act("screen", { on: e.target.checked })} /> My phones may look at this Mac's screen</label>
          <label className="choice"><input type="checkbox" checked={st.awake} onChange={(e) => void act("awake", { on: e.target.checked })} /> Keep this Mac awake while it is charging, so the phone can always reach it (leave the lid open)</label>
          <p className="meta">High-risk actions still need your yes on this Mac. Your phone cannot change XENIO's settings, open this Mac's microphone or add other phones.</p>
        </div>
      )}
    </Section>
  );
}
