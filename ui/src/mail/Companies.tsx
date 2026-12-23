// Who to write to: your sheet, with what XENIO understood of its columns for you to check, or a list you type.
import { FileSpreadsheet, FileUp, Link2, Loader2, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Button } from "../components/ui";
import { count, lines, upload } from "./bits";
import type { Kind, MailAct, MailState, Sheet } from "./types";

const KINDS: [Kind, string][] = [["company", "Company"], ["person", "Contact name"], ["title", "Their job title"], ["address", "Email"], ["role", "Role you want"], ["site", "Website"], ["note", "Note"]];
const SAMPLE = "xenio-companies.xlsx";
const SHEETS = ".xlsx,.csv,.tsv,.txt,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv,text/comma-separated-values,text/tab-separated-values,text/plain";

export interface Given { sheet: Sheet | null; typed: string }
export const NOTHING: Given = { sheet: null, typed: "" };

const finds = (sheet: Sheet) => sheet.columns.some((c) => c.kind === "company" || c.kind === "address" || c.kind === "site");
export const hasCompanies = (g: Given) => Boolean(g.sheet ? finds(g.sheet) : g.typed.trim());

/** As a campaign takes it: only the columns you use. */
export function asGiven({ sheet, typed }: Given): Record<string, unknown> {
  if (!sheet) return { companies: typed };
  const used = sheet.columns.flatMap((c, i) => (c.kind ? [i] : []));
  const link = sheet.url ? { link: { url: sheet.url, gid: sheet.gid, name: sheet.name, tab: sheet.tab, kinds: Object.fromEntries(sheet.columns.map((c, i) => [c.title || String(i), c.kind])) } } : {};
  return { companies: typed, ...link, sheet: { kinds: used.map((i) => sheet.columns[i]!.kind), rows: sheet.rows.map((row) => used.map((i) => row[i] ?? "")) } };
}

const SHEET_LINK = /docs\.google\.com\/spreadsheets\/\S*d\/[\w-]{20,}/i;

/** What went wrong, with the page to open when there is one. */
export function Words({ children }: { children: string }) {
  return <>{children.split(/(https:\/\/\S+)/).map((x, i) => (i % 2 ? <a key={i} href={x} target="_blank" rel="noreferrer">this page</a> : x))}</>;
}

/** Google asks you, on its own page, whether XENIO may look at your sheets. Only the Mac's window can open that. */
export function AllowSheets({ act, mail }: { act: MailAct; mail: MailState }) {
  const [error, setError] = useState<string | null>(null);
  if (!mail.server) return <p className="meta">Open Mail on your Mac and allow it there. Or share the sheet so that anyone with the link can view it.</p>;
  return (
    <div className="or-allow">
      <Button variant="primary" disabled={mail.allowing} onClick={() => { setError(null); act("allow").catch((e: Error) => setError(e.message)); }}>{mail.allowing ? <><Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> Waiting for Google</> : "Allow it with Google"}</Button>
      <p className="meta">Google asks once in your browser. Tick every box: XENIO can then look at sheets, never change one.</p>
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}

/** XENIO's own sheet to fill in. The Mac's window cannot download, so there XENIO puts it in Downloads and opens it. */
export function SampleSheet({ act, mac }: { act: MailAct; mac: boolean }) {
  const [said, setSaid] = useState<[ok: boolean, words: string] | null>(null);
  const [busy, setBusy] = useState(false);
  if (!mac) return <a className="btn btn--quiet" href={`/${SAMPLE}`} download={SAMPLE}><FileSpreadsheet size={15} aria-hidden="true" /> Get the sample sheet</a>;
  const get = async () => {
    setBusy(true);
    try { setSaid([true, `${(await act("sample")).saved ?? SAMPLE} is in your Downloads and open. Fill it in, save it, and choose it here.`]); } catch (e) { setSaid([false, (e as Error).message]); } finally { setBusy(false); }
  };
  return (
    <>
      <Button variant="quiet" disabled={busy} onClick={() => void get()}><FileSpreadsheet size={15} aria-hidden="true" /> Get the sample sheet</Button>
      {said && <p className={said[0] ? "or-sample" : "or-sample error-text"} role={said[0] ? "status" : "alert"}>{said[1]}</p>}
    </>
  );
}

function Columns({ sheet, onSheet }: { sheet: Sheet; onSheet: (sheet: Sheet | null) => void }) {
  const [all, setAll] = useState(!finds(sheet));
  const at = sheet.columns.findIndex((c) => c.kind === "address");
  const written = at < 0 ? 0 : sheet.rows.filter((row) => row[at]?.includes("@")).length, missing = sheet.rows.length - written;
  const example = (i: number) => [...new Set(sheet.rows.map((row) => row[i]?.trim()).filter(Boolean))].slice(0, 3).join(", ");
  const unused = sheet.columns.filter((c) => !c.kind).length;
  const left = [sheet.tab && `From the tab “${sheet.tab}”.`, sheet.examples && `The ${count(sheet.examples, "example row is", "example rows are")} left out.`, sheet.left_out && `Only the first ${sheet.rows.length} are taken: ${sheet.left_out} more did not fit.`].filter(Boolean).join(" ");
  return (
    <div className="or-sheet">
      <div className="or-sheet__top">
        <FileSpreadsheet size={20} aria-hidden="true" />
        <p><strong>{sheet.name}</strong>
          <span className="meta">{count(sheet.rows.length, "row")}{at < 0 ? ". XENIO looks for their addresses on the web." : missing ? `, ${written} with an address. XENIO looks for the ${missing === 1 ? "missing one" : `other ${missing}`} on the web.` : ", all with an address."} {left}</span></p>
        <Button variant="quiet" aria-label={`Remove ${sheet.name}`} onClick={() => onSheet(null)}><X size={15} aria-hidden="true" /></Button>
      </div>
      {sheet.url && <p className="or-sheet__on"><Link2 size={15} aria-hidden="true" /> XENIO looks into it every 10 minutes and takes the new companies too.</p>}
      <ul className="or-cols" aria-label="What each column holds">
        {sheet.columns.map((c, i) => (c.kind || all) && (
          <li key={i} className={c.kind ? "" : "is-off"}>
            <span><b>{c.title || `Column ${i + 1}`}</b><span className="meta">{example(i) || "empty"}</span></span>
            <select aria-label={`${c.title || `Column ${i + 1}`} is`} value={c.kind} onChange={(e) => { setAll(true); onSheet({ ...sheet, columns: sheet.columns.map((x, k) => (k === i ? { ...x, kind: e.target.value as Kind | "" } : x)) }); }}>
              {KINDS.map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}<option value="">Not used</option></select>
          </li>
        ))}
      </ul>
      {unused > 0 && !all && <button type="button" className="link-button" onClick={() => setAll(true)}>{count(unused, "more column is", "more columns are")} not used. Show {unused === 1 ? "it" : "them"}</button>}
      {!finds(sheet) && <p className="error-text" role="alert">Say which column holds the companies or the email addresses.</p>}
    </div>
  );
}

export function Companies({ act, mail, given, onGiven }: { act: MailAct; mail: MailState; given: Given; onGiven: (given: Given) => void }) {
  const mac = Boolean(mail.server), may = Boolean(mail.can_sheets);
  const [link, setLink] = useState("");
  const [locked, setLocked] = useState(false);
  const id = useId();
  const [typing, setTyping] = useState(Boolean(given.typed));
  const [reading, setReading] = useState("");
  const [over, setOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const take = async (name: string, what: () => Promise<Record<string, unknown>>) => {
    setReading(name);
    setError(null);
    setLocked(false);
    try {
      const sheet = (await act("sheet", await what())).sheet;
      if (sheet) onGiven({ ...given, sheet });
      return "";
    } catch (e) { setError((e as Error).message); return (e as Error).message; } finally { setReading(""); }
  };
  const read = async (file: File | undefined) => { if (file) await take(file.name, async () => ({ ...(await upload(file)) })); };
  const follow = async (url: string) => {
    if (!SHEET_LINK.test(url)) { setError("That is not the link of a Google Sheet. Open the sheet and copy the address at the top."); return; }
    const why = await take("your Google Sheet", async () => ({ url: url.trim() }));
    setLocked(why.includes("may not open"));
  };
  useEffect(() => { if (may && locked) void follow(link); }, [may]); // eslint-disable-line react-hooks/exhaustive-deps -- once, when Google said yes
  const onPick = (e: ChangeEvent<HTMLInputElement>) => { const file = e.target.files?.[0]; e.target.value = ""; void read(file); };
  const onDrop = (e: DragEvent<HTMLDivElement>) => { e.preventDefault(); setOver(false); void read(e.dataTransfer.files[0]); };
  const n = lines(given.typed);
  return (
    <div className="or-form__field" role="group" aria-labelledby={`${id}-h`}>
      <p className="or-form__label" id={`${id}-h`}>Who should XENIO write to?</p>
      {given.sheet ? <Columns key={given.sheet.name} sheet={given.sheet} onSheet={(sheet) => onGiven({ ...given, sheet })} /> : (
        <div className={`or-drop ${over ? "is-over" : ""}`} onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
          <p><strong>Your sheet of companies</strong><span className="meta">Excel or CSV, with any headings. The company is enough. Names, emails and roles make the letters better.</span></p>
          <div className="or-drop__do">
            <Button disabled={Boolean(reading)} onClick={() => picker.current?.click()}>{reading ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <FileUp size={15} aria-hidden="true" />} {reading ? `Reading ${reading}` : "Upload your sheet"}</Button>
            <SampleSheet act={act} mac={mac} />
          </div>
          <div className="or-link">
            <label htmlFor={`${id}-link`}><strong>Or a Google Sheet</strong><span className="meta">Paste its link. When new companies are added there, XENIO writes to them too.</span></label>
            <div className="or-link__row"><input id={`${id}-link`} inputMode="url" autoComplete="off" spellCheck={false} placeholder="https://docs.google.com/spreadsheets/…" value={link} disabled={Boolean(reading)} onChange={(e) => setLink(e.target.value)}
              onPaste={(e) => { const text = e.clipboardData.getData("text"); if (SHEET_LINK.test(text)) { e.preventDefault(); setLink(text.trim()); void follow(text); } }}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void follow(link); } }} />
              <Button disabled={Boolean(reading) || !link.trim()} onClick={() => void follow(link)}>Read it</Button></div>
          </div>
        </div>
      )}
      <input ref={picker} type="file" hidden accept={SHEETS} aria-label="Your sheet of companies" onChange={onPick} />
      {error && <p className="error-text" role="alert"><Words>{error}</Words></p>}
      {locked && !may && <AllowSheets act={act} mail={mail} />}
      {typing ? (
        <label><span>{given.sheet ? "And these, one on each line" : "Or type them, one on each line"}</span>
          <textarea rows={5} value={given.typed} onChange={(e) => onGiven({ ...given, typed: e.target.value })} aria-describedby={`${id}-list`} spellCheck={false} placeholder={"Acme\nbolt.io\nCedar, hr@cedar.com, Priya"} />
          <span className="meta" id={`${id}-list`}>{n ? count(n, "line") : "A name is enough. A website or an address makes it surer."}</span></label>
      ) : <button type="button" className="link-button" onClick={() => setTyping(true)}>{given.sheet ? "Add a few more by hand" : "Or type them in"}</button>}
    </div>
  );
}
