// Who you are, once for every campaign: your resume and links, and the facts your letters may use. XENIO reads them, you have the last word.
import { AlertTriangle, Check, FileText, Loader2, Plus, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Button } from "../components/ui";
import { count, lines, upload } from "./bits";
import type { MailAct, MailState, Me, MeRead, Upload } from "./types";

export const NOBODY: Me = { about: "", links: { site: "", github: "", linkedin: "" }, resume: "", read: null, reads_pdf: true };
const PLACES = [["github", "GitHub", "github.com/yourname"], ["site", "Your own site", "yourname.dev"], ["linkedin", "LinkedIn", "linkedin.com/in/yourname"]] as const;

/** ``first``: a new campaign begins, so it is open while nothing is known about you. */
export function You({ mail, act, first = false }: { mail: MailState; act: MailAct; first?: boolean }) {
  const me = mail.me ?? NOBODY;
  const [open, setOpen] = useState(first && !me.about);
  const [about, setAbout] = useState(me.about);
  const [links, setLinks] = useState(me.links);
  const [resume, setResume] = useState<Upload | null | undefined>(undefined); // undefined: as it was
  const [profile, setProfile] = useState<Upload | null>(null); // the PDF that LinkedIn makes
  const [said, setSaid] = useState<MeRead["sources"] | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"read" | "keep" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const resumeFile = useRef<HTMLInputElement>(null), profileFile = useRef<HTMLInputElement>(null);
  const { site, github, linkedin } = me.links;
  useEffect(() => { setAbout(me.about); }, [me.about]);
  useEffect(() => { setLinks({ site, github, linkedin }); }, [site, github, linkedin]);

  const pdf = resume === undefined ? me.resume : resume?.name ?? "";
  const facts = lines(me.about);
  const changed = about.trim() !== me.about || resume !== undefined || PLACES.some(([place]) => links[place].trim() !== me.links[place]);
  const readable = pdf || profile || links.github.trim() || links.site.trim();
  const pick = (keep: (file: Upload) => void) => async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    try { keep(await upload(file, "pdf")); } catch (err) { setError((err as Error).message); }
  };
  const go = async (what: "read" | "keep") => {
    setBusy(what);
    setError(null);
    setNote("");
    const mine = { links, ...(resume !== undefined ? { resume } : {}) };
    try {
      if (what === "keep") {
        await act("me", { ...mine, about });
        setOpen(false);
      } else {
        const read = (await act("me_read", { ...mine, ...(profile ? { linkedin_pdf: profile } : {}) })).me_read;
        if (read) { setSaid(read.sources); setAbout(read.about); setNote(me.about ? "Found these. Keep them, or go back to the old ones." : "Read and kept. Take out what you do not want in your letters."); }
        setProfile(null);
      }
      setResume(undefined);
    } catch (err) { setError((err as Error).message); } finally { setBusy(null); }
  };

  const from = [me.resume, github && "GitHub", site && "your site", linkedin && "LinkedIn"].filter(Boolean).join(", ");
  if (!open) {
    return (
      <section className="or-you or-you--shut" aria-label="About you">
        <p><strong>About you</strong> <span className="meta">{facts ? `${count(facts, "fact")} for your letters${from ? `, with ${from}` : ""}` : "Your letters need your resume, or a few facts"}</span></p>
        <Button variant={facts ? "quiet" : "secondary"} onClick={() => setOpen(true)}>{facts ? "Change" : "Add"}</Button>
      </section>
    );
  }
  return (
    <section className="or-you" aria-label="About you">
      <div><h3>About you</h3><p className="meta">Once for all campaigns. XENIO reads this and picks what fits each company and role.</p></div>
      <div className="or-form__row">
        <span>{pdf ? <><FileText size={15} aria-hidden="true" /> {pdf}</> : <><b>Your resume</b> <span className="meta">as a PDF</span></>}</span>
        <span className="or-you__pdf">
          <Button onClick={() => resumeFile.current?.click()}>{pdf ? "Another one" : <><Plus size={15} aria-hidden="true" /> Add your resume</>}</Button>
          {pdf && <Button variant="quiet" aria-label={`Remove ${pdf}`} onClick={() => setResume(me.resume ? null : undefined)}><X size={15} aria-hidden="true" /></Button>}
        </span>
        <input ref={resumeFile} type="file" hidden accept=".pdf,application/pdf" aria-label="Your resume" onChange={(e) => void pick(setResume)(e)} />
      </div>
      <div className="or-you__links">{PLACES.map(([place, name, example]) => (
        <label key={place}><span>{name}</span>
          <input value={links[place]} placeholder={example} inputMode="url" autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={200} onChange={(e) => setLinks((l) => ({ ...l, [place]: e.target.value }))} /></label>
      ))}</div>
      {(links.linkedin.trim() || profile) && (
        <p className="meta">LinkedIn lets no program read a profile, so its link only stands under your name. For what is in it: on your profile press More, then Save to PDF.{" "}
          {profile ? <span className="or-you__got"><Check size={13} aria-hidden="true" /> {profile.name}</span> : <button type="button" className="link-button" onClick={() => profileFile.current?.click()}>Add that PDF</button>}
          <input ref={profileFile} type="file" hidden accept=".pdf,application/pdf" aria-label="Your LinkedIn profile" onChange={(e) => void pick(setProfile)(e)} /></p>
      )}
      {!me.reads_pdf && <p className="meta">PDFs are read on your Mac: open Mail there for that. Your links can be read here.</p>}
      <div className="or-you__read">
        <Button variant={facts ? "secondary" : "primary"} disabled={busy !== null || !readable} onClick={() => void go("read")}>
          {busy === "read" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Sparkles size={15} aria-hidden="true" />} {facts ? "Read them again" : "Read them"}</Button>
        <p className="meta" role="status">{busy === "read" ? "Reading, a few seconds" : note}</p>
      </div>
      {said && <ul className="or-you__said">{said.map((s) => (
        <li key={s.what} className={s.ok ? "" : "is-off"}>{s.ok ? <Check size={14} aria-hidden="true" /> : <AlertTriangle size={14} aria-hidden="true" />} <span><b>{s.what}</b> {s.say}</span></li>
      ))}</ul>}
      <label className="or-you__facts"><span>What your letters may say about you</span>
        <textarea rows={5} maxLength={4000} value={about} onChange={(e) => setAbout(e.target.value)} placeholder={"Third-year computer science student at …\nBuilt a voice assistant in Python that …"} />
        <span className="meta">One fact on each line. Letters say nothing about you that does not stand here.</span></label>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do">
        {me.about && about.trim() !== me.about ? <Button variant="quiet" onClick={() => setAbout(me.about)}>Back to the old facts</Button> : <Button variant="quiet" onClick={() => setOpen(false)}>Close</Button>}
        <Button variant={facts ? "primary" : "secondary"} disabled={busy !== null || !changed} onClick={() => void go("keep")}>{busy === "keep" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Keep it</Button>
      </div>
    </section>
  );
}
