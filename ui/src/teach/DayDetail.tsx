// What one day on the heat map holds (2026-12-14: "if I click on a particular day it must show which lesson and whatever progress was
// completed that day"). Everything comes from the coach's own record for that date: solves, attempts, time, lesson steps, drills,
// interviews, contests, weekly tests and badges. Lesson steps answered before 2026-12-14 have no time, so those days say "opened".
import { BookOpen, CheckCircle2, CircleDashed, Clock, Heart, Medal, Mic, RotateCcw, Swords, Trophy, X, Zap } from "lucide-react";
import type { DsaDay } from "../api/types";
import { ErrorNote } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

const WHEN = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function dayName(day: string): string {
  const d = new Date(`${day}T12:00:00`);
  return Number.isNaN(d.getTime()) ? day : WHEN.format(d);
}

function lessonLine(l: DsaDay["lessons"][number]): string {
  if (l.finished) return `Finished${l.steps_done ? ` · ${l.steps_done} step${l.steps_done === 1 ? "" : "s"} this day` : ""}`;
  if (l.steps_done) return `${l.steps_done} step${l.steps_done === 1 ? "" : "s"} done · ${l.reached} of ${l.steps}`;
  return l.state === "done" ? "Opened this day · finished (the finish date was not recorded then)" : `Opened this day · ${l.reached} of ${l.steps} now`;
}

/** The panel under a heat map, for the day picked. */
export function DayDetail({ day, onClose }: { day: string; onClose: () => void }) {
  const { app } = useApp();
  const res = useResource((s) => app.api.dsaDay(day, s), ["learning"], [day]);
  const d = res.data;
  const again = d?.again ?? [];
  return (
    <section className="dd" aria-label={`What you did on ${dayName(day)}`} key={day}>
      <header className="dd__head">
        <div>
          <h3>{dayName(day)}</h3>
          {d && !d.empty && (
            <p className="meta tabular">
              {d.solved.length || !again.length ? `${d.solved.length} solved` : ""}{d.solved.length && again.length ? " · " : ""}{again.length ? `${again.length} solved again` : ""}{d.minutes ? ` · ${d.minutes} min` : ""}{d.submissions ? ` · ${d.submissions} submission${d.submissions === 1 ? "" : "s"}` : ""}{d.xp ? ` · +${d.xp} XP` : ""}
            </p>
          )}
        </div>
        <button type="button" className="dd__close" onClick={onClose} aria-label="Close the day"><X size={15} aria-hidden="true" /></button>
      </header>
      {d?.lifeline && <p className="dd__life"><Heart size={13} aria-hidden="true" /> Covered by a lifeline{d.lifeline !== day ? `, used on ${new Date(`${d.lifeline}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "long" })}` : ""}</p>}
      {res.error ? <ErrorNote message={res.error} /> : !d ? <p className="meta">Loading…</p> : d.empty ? <p className="meta">{d.lifeline ? "Nothing solved. A lifeline kept your streak." : "Nothing recorded on this day."}</p> : (
        <div className="dd__body">
          {d.solved.length > 0 && <Group icon={<CheckCircle2 size={14} aria-hidden="true" />} title="Solved">
            {d.solved.map((p) => <li key={p.id}><a href={href("practice", String(p.id))}>{p.title}</a>
              <span className={`dd__tag dd__tag--${p.level.toLowerCase()}`}>{p.level}</span>
              {p.mode === "interview" && <span className="dd__tag">interview</span>}
              {p.seen && <span className="dd__tag">after the solution</span>}
              {p.fixes > 0 && <span className="dd__tag">{p.fixes} fix{p.fixes === 1 ? "" : "es"}</span>}
              <span className="dd__xp tabular">+{p.points} XP</span>
              <span className="meta dd__sub">{p.concept}</span></li>)}
          </Group>}
          {again.length > 0 && <Group icon={<RotateCcw size={14} aria-hidden="true" />} title="Solved again">
            {again.map((p) => <li key={p.id}><a href={href("practice", String(p.id))}>{p.title}</a>
              <span className={`dd__tag dd__tag--${p.level.toLowerCase()}`}>{p.level}</span>
              <span className="meta dd__sub">{p.concept} · counts for your streak</span></li>)}
          </Group>}
          {d.lessons.length > 0 && <Group icon={<BookOpen size={14} aria-hidden="true" />} title="Lessons">
            {d.lessons.map((l) => <li key={`${l.stage}/${l.idea}`}><strong>{l.idea}</strong>
              {l.xp > 0 && <span className="dd__xp tabular">+{l.xp} XP</span>}
              <span className="meta dd__sub">{lessonLine(l)}</span></li>)}
          </Group>}
          {d.worked.length > 0 && <Group icon={<CircleDashed size={14} aria-hidden="true" />} title="Worked on">
            {d.worked.map((p) => <li key={p.id}><a href={href("practice", String(p.id))}>{p.title}</a>
              <span className={`dd__tag dd__tag--${p.level.toLowerCase()}`}>{p.level}</span>
              <span className="meta dd__sub">{p.submissions} submission{p.submissions === 1 ? "" : "s"} · {p.before ? "solved before" : p.status === "solved" ? "solved later" : p.status === "revealed" ? "solution seen" : "not solved yet"}</span></li>)}
          </Group>}
          {d.drills.length > 0 && <Group icon={<Zap size={14} aria-hidden="true" />} title="Speed drills">
            {d.drills.map((x) => <li key={x.id}><span className="tabular">{x.correct} of {x.total} right</span><span className="dd__xp tabular">{x.score} pts</span></li>)}
          </Group>}
          {d.interviews.length > 0 && <Group icon={<Mic size={14} aria-hidden="true" />} title="Interview rounds">
            {d.interviews.map((x) => <li key={x.id}><a href={href("practice", `replay-${x.problem_id}-${x.id}`)}>{x.title}</a><span className="meta dd__sub">{x.outcome} · watch the replay</span></li>)}
          </Group>}
          {d.contests.length > 0 && <Group icon={<Swords size={14} aria-hidden="true" />} title="Contests">
            {d.contests.map((x) => <li key={x.id}><span className="tabular">{x.solved} solved · {x.score} pts</span>
              <span className="meta dd__sub tabular">rating {x.rating_before} → {x.rating_after}</span></li>)}
          </Group>}
          {d.tests.length > 0 && <Group icon={<Trophy size={14} aria-hidden="true" />} title="Weekly test">
            {d.tests.map((x) => <li key={x.id}>Finished the test for {x.week}</li>)}
          </Group>}
          {d.awards.length > 0 && <Group icon={<Medal size={14} aria-hidden="true" />} title="Badges earned">
            {d.awards.map((a) => <li key={a}>{a}</li>)}
          </Group>}
          {d.minutes > 0 && !d.solved.length && !again.length && !d.worked.length && <p className="meta"><Clock size={13} aria-hidden="true" /> {d.minutes} min in the editor</p>}
        </div>
      )}
    </section>
  );
}

function Group({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return <div className="dd__group"><h4>{icon} {title}</h4><ul>{children}</ul></div>;
}
