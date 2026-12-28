import { Cloud, ExternalLink, Loader2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, ErrorNote, Loaded, PageHeader } from "../components/ui";
import { MailDesk } from "../mail/MailDesk";
import type { MailAct, MailState } from "../mail/types";
import { rememberCloud } from "../phone/away";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

/** ``param``: the letter or the campaign that a link asks for, as in #/mail/L1a2b. */
export function MailPage({ param = null }: { param?: string | null }) {
  const { app } = useApp();
  const live = useResource((s) => app.api.mail(s), ["mail"]);
  const [latest, setLatest] = useState<MailState | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (live.data) setLatest(live.data); }, [live.data]);
  const mail = latest ?? live.data;
  const open = useMemo(() => (param ? { id: param } : null), [param]);
  useEffect(() => { if (app.phone && mail) rememberCloud(mail.cloud?.address ?? ""); }, [app, mail]);
  const act = useCallback<MailAct>(async (op, extra) => { const next = await app.api.mailOp(op, extra); setLatest(next); return next; }, [app]);
  const watch = useCallback(async () => (await app.api.mailWork()).work, [app]);
  return (
    <>
      <PageHeader title="Mail" intro="XENIO reads what comes in and writes the answers. Nothing that needs you goes out without your yes." />
      {error && <ErrorNote message={error} />}
      <Loaded resource={{ ...live, data: mail }} what="your mail">
        {(m) => (
          <MailDesk mail={m} act={act} open={open} first={app.phone ? "inbox" : "flow"} watch={watch} extra={
            <>
              {m.on && !m.can_send && (
                <div className="ml-ask">
                  <p><strong>One more yes, from you to Google</strong></p>
                  <p>XENIO can read your mail but not send it. {app.phone ? "On your Mac, open Mail and press Allow sending." : "Google asks you in your browser. XENIO can then send the letters you approve; it still cannot delete or change any email."}</p>
                  {!app.phone && <Button variant="primary" disabled={m.allowing} onClick={() => void act("allow").catch((e: Error) => setError(e.message))}>
                    {m.allowing ? <><Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> Waiting for Google</> : <>Allow sending <ExternalLink size={14} aria-hidden="true" /></>}</Button>}
                </div>
              )}
              {m.on && (m.where === "cloud" ? <p className="ml-where"><Cloud size={15} aria-hidden="true" /> On XENIO Cloud, also while your Mac is off</p>
                : !app.phone && <p className="ml-where">Only while XENIO is open on this Mac. <a href={href("settings", "cloud")}>Set up XENIO Cloud</a></p>)}
            </>
          } />
        )}
      </Loaded>
    </>
  );
}
