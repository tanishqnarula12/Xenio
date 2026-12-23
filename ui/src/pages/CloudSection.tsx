// XENIO Cloud, in the Mac's Settings (app/cloud/setup.py). You make the server in your own Azure account with one paste; XENIO does the rest.
import { Check, ClipboardCopy, ExternalLink, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Section, Status, Time } from "../components/ui";
import { useApp } from "../state/context";
import { useResource } from "../state/useResource";

const SHELL = "https://shell.azure.com/bash";

/** ``here``: a link led to this section, so it comes into view with its steps open. */
export function CloudSection({ here = false }: { here?: boolean }) {
  const { app } = useApp();
  const live = useResource((s) => app.api.mail(s), ["mail", "remote"]);
  const [line, setLine] = useState("");
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(here);
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const c = live.data?.server, loaded = live.data !== null;
  useEffect(() => { if (here && loaded) document.getElementById("set-cloud-h")?.scrollIntoView?.({ block: "start" }); }, [here, loaded]);
  const act = async (op: "begin" | "update" | "leave", extra: { line?: string; anyway?: boolean } = {}) => {
    setBusy(true);
    setError(null);
    try { await app.api.cloud(op, extra); live.reload(); setLeaving(false); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const copy = async () => {
    setError(null);
    try { await navigator.clipboard.writeText((await app.api.cloudScript()).script); setCopied(true); } catch (e) { setError((e as Error).message); }
  };
  return (
    <Section title="XENIO Cloud" id="set-cloud">
      <p className="meta">A small server of your own that keeps working while your Mac is off. Open it on your phone and talk to XENIO as usual: your mail and its answers, your calendar, reminders, your list, the web and the morning brief. It is reached only over your private Tailscale network.</p>
      <p className="meta">For that it holds your Google sign-in, your model key, your mail queue, your reminders and list, your town, and the short notes that XENIO keeps about you.</p>
      {!c ? live.error ? <ErrorNote message={live.error} /> : <p className="meta">Loading…</p> : (
        <div className="pa" aria-live="polite">
          {(error || c.error) && <ErrorNote message={error ?? c.error} />}
          {c.busy ? (
            <div className="pa-step"><p><Loader2 size={15} className="spin-when-motion pa-inline" aria-hidden="true" /> <strong>{c.step || "Starting"}</strong></p>
              {c.link && <><p className="meta">Use the same account as on this Mac. The server joins as “xenio-cloud”. Then, on Tailscale's page of machines, choose “Disable key expiry” for it, or it drops out after half a year.</p>
                <a className="btn btn--primary" href={c.link} target="_blank" rel="noreferrer">Sign the server in <ExternalLink size={14} aria-hidden="true" /></a></>}</div>
          ) : c.linked ? (
            <>
              <p>{c.problem ? <Status tone="attention">{c.problem}</Status> : <Status tone="ok">Running</Status>} <span className="meta">{c.address}{c.heard ? <> · answered <Time iso={new Date(c.heard * 1000).toISOString()} /></> : null}</span></p>
              {c.update && <div className="pa-step"><p>This Mac has newer code than the server.</p><Button variant="primary" disabled={busy} onClick={() => void act("update")}>Update the server</Button></div>}
              {leaving ? (
                <div className="pa-step"><p>Your mail queue comes back to this Mac. The server stays in Azure until you delete its group “xenio-cloud” there.</p>
                  <div className="button-row"><Button variant="danger" disabled={busy} onClick={() => void act("leave")}>Stop using it</Button>
                    {error && <Button variant="danger" disabled={busy} onClick={() => void act("leave", { anyway: true })}>It is gone: stop without it</Button>}
                    <Button variant="quiet" onClick={() => setLeaving(false)}>Keep it</Button></div></div>
              ) : <Button variant="quiet" onClick={() => setLeaving(true)}>Stop using XENIO Cloud</Button>}
            </>
          ) : !c.phone_on ? <p><Status tone="attention">Switch on “Use XENIO from my phone” above first</Status> <span className="meta">The server joins the same private network.</span></p>
            : !open ? <Button variant="primary" onClick={() => setOpen(true)}>Set it up</Button> : (
              <ol className="cl-steps">
                <li><p><strong>Copy the command.</strong> It makes one small server in your Azure account, in a size that Azure gives free for 750 hours a month. Its public address costs a few dollars a month from your student credit.</p>
                  <Button onClick={() => void copy()}>{copied ? <Check size={15} aria-hidden="true" /> : <ClipboardCopy size={15} aria-hidden="true" />} {copied ? "Copied" : "Copy the command"}</Button></li>
                <li><p><strong>Paste it in Azure Cloud Shell</strong> and press Return. The first time, Azure asks about storage: choose “No storage account required” and your student subscription. It takes about five minutes. If it says that Cloud Shell disconnected, press Connect and paste the command again: it goes on from where it was.</p>
                  <a className="btn btn--secondary" href={SHELL} target="_blank" rel="noreferrer">Open Azure Cloud Shell <ExternalLink size={14} aria-hidden="true" /></a></li>
                <li><p><strong>Paste the line it ends with here.</strong> It starts with XENIO.</p>
                  <form className="cl-line" onSubmit={(e) => { e.preventDefault(); void act("begin", { line }); }}>
                    <input aria-label="The line from Azure" value={line} onChange={(e) => setLine(e.target.value)} placeholder="XENIO 20.… ssh-ed25519 …" spellCheck={false} />
                    <Button type="submit" variant="primary" disabled={busy || !line.trim()}>Set up</Button></form></li>
              </ol>
            )}
        </div>
      )}
    </Section>
  );
}
