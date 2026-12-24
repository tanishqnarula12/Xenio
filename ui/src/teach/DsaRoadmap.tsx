import { Bell, Check, ChevronDown, Code2, Flag, Languages, Shuffle, Target } from "lucide-react";
import { useState } from "react";
import type { DsaStatus } from "../api/types";
import { Sheets } from "./Dsa";

/** The roadmap and the coach's settings, on their own tab of the DSA page (2026-12-08 redesign: cards, room to breathe). */

const STATE: Record<string, [string, string]> = {
  not_tried: ["Not tried", "idle"], needs_practice: ["Needs practice", "bad"], practising: ["Getting there", "mid"], demonstrated: ["Mastered", "ok"],
};

function Setting({ icon: Icon, label, hint, children }: { icon: typeof Bell; label: string; hint: string; children: React.ReactNode }) {
  return (
    <div className="rm-setting">
      <span className="rm-setting__icon" aria-hidden="true"><Icon size={16} /></span>
      <div className="rm-setting__text"><strong>{label}</strong><span className="meta">{hint}</span></div>
      <div className="rm-setting__control">{children}</div>
    </div>
  );
}

export function DsaRoadmap({ data, busy, change }: { data: DsaStatus; busy: boolean; change: (p: Record<string, unknown>) => Promise<void> }) {
  const [open, setOpen] = useState<string | null>(data.stages.find((s) => s.current)?.key ?? null);
  const s = data.settings;
  // the time shown while the reminder is off, so switching it on has a real time to use (WebKit shows a time even when empty)
  const [at, setAt] = useState(s.remind || "21:00");
  const remindOn = Boolean(s.remind);
  const done = data.stages.filter((x) => x.done).length;
  return (
    <div className="rm">
      <section className="rm-card" aria-labelledby="rm-set-h">
        <h3 id="rm-set-h" className="rm-h">Coach settings</h3>
        <div className="rm-settings">
          <Setting icon={Languages} label="Language" hint="The editor starts in it">
            <select aria-label="Language" value={s.language} disabled={busy} onChange={(e) => void change({ action: "dsa_settings", language: e.target.value })}>
              {Object.entries(s.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Setting>
          <Setting icon={Target} label="Daily goal" hint="Solves that keep the streak">
            <select aria-label="Daily goal" value={s.goal} disabled={busy} onChange={(e) => void change({ action: "dsa_settings", goal: Number(e.target.value) })}>
              {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} problem{n > 1 ? "s" : ""} a day</option>)}
            </select>
          </Setting>
          <Setting icon={Shuffle} label="Problem mix" hint="What today's problem is drawn from">
            <select aria-label="Problems" value={s.mix} disabled={busy} onChange={(e) => void change({ action: "dsa_settings", mix: e.target.value })}>
              <option value="both">Classics + XENIO's own</option><option value="interview">Interview classics only</option><option value="original">XENIO's own only</option>
            </select>
          </Setting>
          <Setting icon={Bell} label="Reminder" hint={remindOn ? "Every day, plus a last call at 23:00 if your streak would end" : "Off: no daily nudge"}>
            <label className="switch">
              <input type="checkbox" role="switch" checked={remindOn} disabled={busy} aria-label={`Daily reminder: ${remindOn ? "on" : "off"}`}
                onChange={() => void change(remindOn ? { action: "dsa_settings", remind: "" } : { action: "dsa_settings", remind: at, start: true })} />
              <span className="switch__track" aria-hidden="true" />
            </label>
            <input type="time" aria-label="Remind me at" value={remindOn ? s.remind : at} disabled={busy} className={remindOn ? "" : "is-off"}
              onChange={(e) => { if (!e.target.value) return; setAt(e.target.value); if (remindOn) void change({ action: "dsa_settings", remind: e.target.value, start: true }); }} />
          </Setting>
        </div>
      </section>

      <section className="rm-card" aria-labelledby="rm-road-h">
        <div className="rm-head">
          <h3 id="rm-road-h" className="rm-h">Roadmap</h3>
          <span className="meta tabular">{done} of {data.stages.length} stages mastered</span>
          {s.stage && <button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={() => void change({ action: "dsa_settings", stage: "" })}>Follow the roadmap again</button>}
        </div>
        {data.focus && !s.stage && <p className="rm-focus"><strong>{data.focus.who}, {data.focus.when}.</strong> Until then your problems come from what they ask for: {data.focus.names.join(", ")}.</p>}
        <ol className="rm-steps">
          {data.stages.map((st, i) => {
            const isOpen = open === st.key;
            const share = st.total ? st.mastered / st.total : 0;
            return (
              <li key={st.key} className={`rm-step ${st.done ? "is-done" : ""} ${st.current ? "is-current" : ""}`}>
                <span className="rm-step__dot" aria-hidden="true">{st.done ? <Check size={14} /> : i + 1}</span>
                <div className="rm-step__body">
                  <button type="button" className="rm-step__head" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : st.key)}>
                    <span className="rm-step__name">{st.name}{st.current && <span className="rm-now">now</span>}</span>
                    <span className="rm-step__bar" aria-hidden="true"><span style={{ width: `${share * 100}%` }} /></span>
                    <span className="meta tabular">{st.mastered}/{st.total}</span>
                    <ChevronDown size={16} className="rm-step__chev" aria-hidden="true" />
                  </button>
                  {isOpen && (
                    <div className="rm-step__more">
                      {st.ideas.length > 0 && (
                        <ul className="rm-ideas">
                          {st.ideas.map((idea) => {
                            const [word, tone] = idea.is_due ? ["Due for review", "due"] : STATE[idea.state] ?? [idea.state, "idle"];
                            return <li key={idea.name} className={`rm-idea rm-idea--${tone}`}><span>{idea.name}</span><span className="rm-idea__state">{word}</span></li>;
                          })}
                        </ul>
                      )}
                      {st.classics.length > 0 && (
                        <ul className="rm-classics" aria-label={`Classic interview problems: ${st.name}`}>
                          {st.classics.map((c) => (
                            <li key={c.number}>
                              {c.status === "solved" ? <Check size={14} className="px-st--solved" aria-label="Solved" /> : <span className="px-st" aria-hidden="true" />}
                              <span className="rm-classics__title">{c.title}</span>
                              <span className="meta tabular">#{c.number}</span>
                              <span className={`px-level px-level--${c.level.toLowerCase()}`}>{c.level}</span>
                              {c.status !== "solved" && (
                                <button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={() => void change({ action: "dsa_practice", number: c.number })}>
                                  <Code2 size={13} aria-hidden="true" /> {c.status === "open" ? "Continue" : "Practice"}
                                </button>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                      {!st.current && (
                        <button type="button" className="btn btn--secondary btn--small" disabled={busy} onClick={() => void change({ action: "dsa_settings", stage: st.key })}>
                          <Flag size={13} aria-hidden="true" /> Work on this stage
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </section>

      <section className="rm-card"><Sheets data={data} busy={busy} change={change} /></section>
    </div>
  );
}
