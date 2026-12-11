// Backups to Google Drive in Settings. Everything is sealed on this Mac with your passphrase before it leaves; Google sees
// only XENIO's own "XENIO Backups" folder (drive.file), never the rest of your Drive. The passphrase is sent here once, to
// be kept in the Keychain, and never comes back.
import { Cloud, CloudUpload, KeyRound, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { BackupStatus } from "../api/types";
import { Button, ErrorNote, Section, Status } from "../components/ui";
import { useApp } from "../state/context";

const mb = (n: number) => `${(n / 1e6).toFixed(1)} MB`;
const when = (iso: string) => (iso ? new Date(iso.endsWith("Z") ? iso : iso.replace(" ", "T")).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");

export function BackupSection() {
  const { app } = useApp();
  const [st, setSt] = useState<BackupStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pass, setPass] = useState("");
  const [again, setAgain] = useState("");
  const [changing, setChanging] = useState(false);

  const load = () => app.api.backup("status").then(setSt, (e: Error) => setError(e.message));
  useEffect(() => { void load(); }, [app]);  // eslint-disable-line react-hooks/exhaustive-deps
  // while a backup runs or Google's page is open, look again every 2 s
  useEffect(() => {
    if (!st?.running && !st?.connecting) return;
    const t = setInterval(() => { void load(); }, 2000);
    return () => clearInterval(t);
  }, [st?.running, st?.connecting]);  // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (op: "connect" | "now" | "daily" | "passphrase", extra?: { passphrase?: string; on?: boolean }) => {
    setError(null);
    try { setSt(await app.api.backup(op, extra)); return true; } catch (e) { setError((e as Error).message); return false; }
  };
  const savePass = async () => {
    if (pass !== again) { setError("the two passphrases are not the same"); return; }
    if (await act("passphrase", { passphrase: pass })) { setPass(""); setAgain(""); setChanging(false); }
  };

  if (!st) return <Section title="Backup to Google Drive" id="set-backup">{error ? <ErrorNote message={error} /> : <p className="meta">Loading…</p>}</Section>;
  const ready = st.drive && st.passphrase;
  return (
    <Section title="Backup to Google Drive" id="set-backup">
      <p className="meta">
        Your solves, re-solves, mistakes, lessons, chats, reminders, meetings and Voice ID, sealed on this Mac with your passphrase (AES-256) and
        kept in a “XENIO Backups” folder in your Drive: the newest {st.keep}. Sign-ins and the vault are never included. XENIO can see only the
        files it makes there, nothing else in your Drive.
      </p>
      {error && <ErrorNote message={error} />}

      <div className="bk-row">
        <span className="bk-step">1</span>
        <div>
          {st.drive ? <p><Status tone="ok" icon={Cloud}>Drive connected</Status> <span className="meta">{st.account}</span></p>
            : <p><Status tone="attention">Drive not connected</Status> <span className="meta">{st.drive_problem}.</span></p>}
          {!st.drive && (
            <>
              <Button variant="primary" disabled={st.connecting} onClick={() => void act("connect")}>
                {st.connecting ? <><Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> Waiting for Google…</> : <><Cloud size={15} aria-hidden="true" /> Connect Google Drive</>}
              </Button>
              <p className="meta">Google's page opens in your browser: sign in, and tick “See, edit, create and delete only the specific Google Drive files you use with this app”. If Google says the Drive API is off, enable it in your Google Cloud project first.</p>
            </>
          )}
        </div>
      </div>

      <div className="bk-row">
        <span className="bk-step">2</span>
        <div>
          {st.passphrase && !changing ? (
            <p><Status tone="ok" icon={KeyRound}>Passphrase set</Status> <span className="meta">kept in your Keychain</span>{" "}
              <Button variant="quiet" onClick={() => setChanging(true)}>Change</Button></p>
          ) : (
            <form className="bk-pass" onSubmit={(e) => { e.preventDefault(); void savePass(); }}>
              <label>Backup passphrase<input type="password" autoComplete="new-password" value={pass} onChange={(e) => setPass(e.target.value)} minLength={10} /></label>
              <label>Again<input type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></label>
              <Button variant="primary" type="submit" disabled={pass.length < 10 || !again}>Save passphrase</Button>
              <p className="meta">At least 10 characters. Write it down somewhere safe: without it a backup cannot be opened, by anyone (XENIO included){st.passphrase ? ". Changing it affects new backups only: older ones keep the old passphrase" : ""}.</p>
            </form>
          )}
        </div>
      </div>

      <div className="bk-row">
        <span className="bk-step">3</span>
        <div>
          <div className="bk-actions">
            <Button variant="primary" disabled={!ready || st.running} onClick={() => void act("now")}>
              {st.running ? <><Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> Backing up…</> : <><CloudUpload size={15} aria-hidden="true" /> Back up now</>}
            </Button>
            <label className="choice"><input type="checkbox" checked={st.daily} onChange={(e) => void act("daily", { on: e.target.checked })} /> Every day, by itself</label>
          </div>
          <p className="meta" role="status">
            {st.last_ok ? `Last backup ${when(st.last_ok)} · ${mb(st.last_size)}` : "No backup yet."}
            {st.last_error && st.last_try !== st.last_ok ? ` Last try failed: ${st.last_error}.` : ""}
          </p>
          {st.backups.length > 0 && (
            <details className="bk-list"><summary>{st.backups.length} in Drive</summary>
              <ul>{st.backups.map((b) => <li key={b.name}><span>{b.name}</span><span className="meta">{mb(b.size)}</span></li>)}</ul>
              <p className="meta">To put one back: stop XENIO, then run <code>python -m app.main --restore-backup</code>. Today's files are moved aside first.</p>
            </details>
          )}
        </div>
      </div>
    </Section>
  );
}
