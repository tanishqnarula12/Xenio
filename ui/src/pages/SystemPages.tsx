import { RefreshCw } from "lucide-react";
import { useState } from "react";
import type { HealthCheck, UiSettings } from "../api/types";
import { Button, Empty, ErrorNote, Loaded, PageHeader, Section, Status, StatusOf, Time } from "../components/ui";
import { useApp, useAppState } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { BackupSection } from "./Backup";
import { CloudSection } from "./CloudSection";
import { PhoneSection } from "./PhoneAccess";
import { VoicePicker } from "./VoicePicker";

const REALTIME_MODELS = [
  ["deepseek-v4-1-flash", "DeepSeek V4.1 Flash (recommended: fastest and most accurate in tests)"],
  ["llama-3-70b-instruct", "Llama 3 70B"],
  ["qwen2-5-vl-72b", "Qwen 2.5 VL 72B: reads screenshots"],
  ["mistral-small-24b", "Mistral Small 24B"],
  ["auto", "Auto: race two models each step"],
] as const;

const INTEGRATIONS: { name: string; checks: string[]; what: string; needs: string }[] = [
  { name: "Hermes Agent", checks: ["Hermes", "Model"], what: "XENIO's reasoning engine and its model", needs: "Hermes installed; a model provider" },
  { name: "Safety guard", checks: ["Safety"], what: "Checks every tool call against XENIO's rules", needs: "python -m app.main --install-guard" },
  { name: "Speech recognition", checks: ["STT"], what: "Turns what you say into text", needs: "xenio setup, in Terminal" },
  { name: "Speech output", checks: ["TTS"], what: "XENIO's voice", needs: "xenio setup, in Terminal" },
  { name: "Google Calendar and Gmail", checks: ["Google"], what: "Your calendar and read-only mail", needs: "python -m app.main --connect-google" },
  { name: "Email", checks: ["Email"], what: "Searching and reading mail", needs: "Google, or a mailbox set up with himalaya" },
  { name: "GitHub", checks: ["GitHub"], what: "Issues, pull requests, CI", needs: "gh signed in, or XENIO_GITHUB_USER" },
  { name: "Web and browser", checks: ["Web"], what: "Search, reading pages, opening pages in your browser", needs: "Nothing extra" },
  { name: "Screen vision", checks: ["Vision"], what: "Looking at your screen when you ask", needs: "Screen & System Audio Recording permission" },
  { name: "Desktop control", checks: ["Desktop"], what: "Opening apps, windows, keyboard and mouse", needs: "Accessibility permission (and Automation for Terminal, Spotify)" },
  { name: "Memory", checks: ["Memory"], what: "What XENIO remembers", needs: "Nothing extra" },
  { name: "Scheduled checks", checks: ["Schedules"], what: "Checks that run on a schedule", needs: "XENIO running, or a Hermes gateway" },
  { name: "Engineering team", checks: ["Engineering", "Engineer"], what: "Specialist agents for your repositories", needs: "git; XENIO_ENGINEERING not switched off" },
];

function worstOf(checks: HealthCheck[]): HealthCheck | undefined {
  return checks.find((c) => c.status === "FAIL") ?? checks.find((c) => c.status === "WARN") ?? checks[0];
}

export function IntegrationsPage() {
  const { app } = useApp();
  const [force, setForce] = useState(0);
  const health = useResource((s) => app.api.health(force > 0, s), ["health"], [force]);
  return (
    <>
      <PageHeader title="Integrations" intro="The services XENIO uses and whether each works right now. No key or token is ever shown here."
        actions={<Button variant="quiet" onClick={() => setForce((f) => f + 1)} disabled={health.refreshing}><RefreshCw size={14} aria-hidden="true" /> Check again</Button>} />
      <Loaded resource={health} what="integrations">
        {(data) => {
          const by = Object.fromEntries(data.checks.map((c) => [c.name, c]));
          return (
            <>
              <p className="meta">Checked <Time iso={data.checked_at} />.</p>
              <ul className="integrations">
                {INTEGRATIONS.map((it) => {
                  const checks = it.checks.map((n) => by[n]).filter((c): c is HealthCheck => Boolean(c));
                  const worst = worstOf(checks);
                  return (
                    <li key={it.name} className="integration">
                      <div className="integration__head">
                        <h2 className="integration__name">{it.name}</h2>
                        {worst ? <StatusOf value={worst.status} /> : <Status tone="neutral">Not checked</Status>}
                      </div>
                      <p>{it.what}</p>
                      {checks.map((c) => <p key={c.name} className="meta">{c.name}: {c.detail}</p>)}
                      {worst && worst.status !== "OK" && <p className="meta">Needs: {it.needs}</p>}
                    </li>
                  );
                })}
              </ul>
            </>
          );
        }}
      </Loaded>
    </>
  );
}

const STAGE_WORDS: Record<string, string> = {
  capture: "Screen capture", perception: "Reading a window", model: "Vision model", action: "Action", verification: "Checking the result",
  task: "Whole request",
};

function seconds(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** What seeing and acting on the desktop really cost: measured, nothing estimated. */
function DesktopEngine() {
  const { app } = useApp();
  const stats = useResource((s) => app.api.desktopStats(s), ["activity"], []);
  return (
    <Section title="Desktop engine" id="sys-desktop">
      <Loaded resource={stats} what="desktop measurements">
        {(data) => Object.keys(data.stages).length === 0
          ? <Empty>Nothing measured yet. This fills in as XENIO reads the screen and acts on it.</Empty>
          : (
            <>
              <table className="table">
                <caption className="sr-only">What each step of seeing and acting really cost</caption>
                <thead><tr><th scope="col">Step</th><th scope="col">Times</th><th scope="col">Median</th><th scope="col">Slowest 10%</th></tr></thead>
                <tbody>
                  {Object.entries(data.stages).map(([stage, s]) => (
                    <tr key={stage}><td>{STAGE_WORDS[stage] ?? stage}</td><td>{s.n}</td><td>{seconds(s.median_ms)}</td><td>{seconds(s.p90_ms)}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="meta">
                {data.answered_without_a_model} of {data.looks} looks needed no model call; {data.vision_answers_reused} vision answers were reused.
                {" "}Actions: {data.actions.total}, of which {data.actions.failed} failed and {data.actions.recovered} recovered.
                {" "}Checks: {data.actions.verified} confirmed, {data.actions.not_as_expected} not as expected, {data.actions.unverified} could not tell.
              </p>
            </>
          )}
      </Loaded>
    </Section>
  );
}

export function SystemPage() {
  const { app } = useApp();
  const [force, setForce] = useState(0);
  const health = useResource((s) => app.api.health(force > 0, s), ["health"], [force]);
  const assistant = useAppState((s) => s.assistant);
  const snapshot = useAppState((s) => s.snapshot);
  const stream = useAppState((s) => s.stream);
  const lastEvent = useAppState((s) => s.lastEventAt);
  return (
    <>
      <PageHeader title="System" intro="XENIO's own checks (the same as python -m app.main --health). Only what XENIO really measures is shown."
        actions={<Button variant="quiet" onClick={() => setForce((f) => f + 1)} disabled={health.refreshing}><RefreshCw size={14} aria-hidden="true" /> Run the checks</Button>} />
      <Section title="Right now" id="sys-now">
        <dl className="facts">
          <dt>Live updates</dt><dd>{stream === "open" ? <Status tone="ok">Connected</Status> : <Status tone="danger">{stream}</Status>}{lastEvent && <> · last event <Time iso={lastEvent} /></>}</dd>
          <dt>Hermes</dt><dd>{assistant?.connection ?? "unknown"}{snapshot?.hermes.name ? ` · ${snapshot.hermes.name} ${snapshot.hermes.version ?? ""}` : ""}</dd>
          <dt>Assistant</dt><dd>{assistant ? assistant.state.toLowerCase().replace(/_/g, " ") : "unknown"}{assistant?.paused ? " (paused)" : ""}</dd>
          <dt>Engineering</dt><dd>{assistant?.background.runs ? `${assistant.background.runs} active run(s), ${assistant.background.agents} agent(s) working` : "nothing running"}</dd>
          <dt>Platform</dt><dd>{{ darwin: "macOS", win32: "Windows", linux: "Linux" }[snapshot?.platform ?? ""] ?? snapshot?.platform ?? "unknown"}</dd>
          <dt>CPU, memory, uptime</dt><dd className="meta">Not measured by XENIO</dd>
        </dl>
      </Section>
      <DesktopEngine />
      <Section title="Checks" id="sys-checks">
        <Loaded resource={health} what="system checks">
          {(data) => data.checks.length ? (
            <table className="table">
              <caption className="sr-only">System checks</caption>
              <thead><tr><th scope="col">Part</th><th scope="col">Status</th><th scope="col">Detail</th></tr></thead>
              <tbody>{data.checks.map((c) => <tr key={c.name}><td>{c.name}</td><td><StatusOf value={c.status} /></td><td>{c.detail}</td></tr>)}</tbody>
            </table>
          ) : <Empty>No checks ran.</Empty>}
        </Loaded>
      </Section>
    </>
  );
}

const SHORTCUTS = [["triple_space", "Press Space three times quickly"], ["ctrl_option_space", "Control-Option-Space"],
  ["off", "Off"]] as const;

function OrbSettings({ settings, save }: { settings: UiSettings; save: (c: Partial<UiSettings>) => Promise<void> }) {
  const { app } = useApp();
  const [showing, setShowing] = useState(false);
  const showCursor = async () => {  // the glow and XENIO's own cursor, drawn only: nothing is clicked, your mouse stays put
    setShowing(true);
    try {
      const { seconds } = await app.api.auraDemo();
      window.setTimeout(() => setShowing(false), seconds * 1000);
    } catch (error) {
      setShowing(false);
      app.store.notify({ tone: "danger", title: "Could not show it", message: error instanceof Error ? error.message : String(error) });
    }
  };
  const overlay = useAppState((s) => s.snapshot?.overlay);
  if (overlay && !overlay.supported) return null;
  const st = overlay?.status ?? {};
  const shortcutLine = st.shortcut_status === "ok" ? `Working: ${st.shortcut === "triple_space" ? "triple-press Space" : "Control-Option-Space"}.`
    : st.shortcut_status === "needs_accessibility" ? "Triple-press Space needs Accessibility for the app XENIO runs from (System Settings > Privacy & Security > Accessibility). Control-Option-Space works meanwhile."
    : st.shortcut_status === "off" ? "Off." : "Not reported yet.";
  const timing = overlay?.timings?.listening_to_orb_ms;
  return (
    <Section title="Floating orb" id="set-orb-overlay">
      <label className="choice"><input type="checkbox" checked={settings.orb_overlay ?? true}
        onChange={(e) => void save({ orb_overlay: e.target.checked })} /> Show XENIO's orb over your apps</label>
      <div className="button-row">
        <Button onClick={() => void showCursor()} disabled={showing}>{showing ? "Watch your screen…" : "Show XENIO's cursor and glow"}</Button>
      </div>
      <p className="meta">XENIO works with its own glowing cursor and a glow round the screen, and the island at the notch says what it
        is doing (Stop is there). This shows them for a few seconds: nothing is clicked, and your mouse stays yours.</p>
      <fieldset className="choices" disabled={!(settings.orb_overlay ?? true)}>
        <legend className="sr-only">When the orb shows</legend>
        <label className="choice"><input type="radio" name="orb-mode" checked={(settings.orb_overlay_mode ?? "active") === "active"}
          onChange={() => void save({ orb_overlay_mode: "active" })} /> Only while XENIO is listening, working or asking</label>
        <label className="choice"><input type="radio" name="orb-mode" checked={settings.orb_overlay_mode === "always"}
          onChange={() => void save({ orb_overlay_mode: "always" })} /> Always, as a small orb</label>
      </fieldset>
      <fieldset className="choices">
        <legend>Summon XENIO from any app</legend>
        {SHORTCUTS.map(([value, label]) => (
          <label key={value} className="choice"><input type="radio" name="summon" checked={(settings.summon_shortcut ?? "triple_space") === value}
            onChange={() => void save({ summon_shortcut: value })} /> {label}</label>
        ))}
      </fieldset>
      <p className="meta">{shortcutLine} With triple-press Space the first Space still types; a quick second one waits up
        to {settings.summon_interval_ms ?? 450} ms to see if a third follows.</p>
      <fieldset className="choices">
        <legend>When summoned</legend>
        {([["choose", "Ask: Chat or Voice"], ["chat", "Open the chat window"], ["talk", "Start listening"]] as const).map(([value, label]) => (
          <label key={value} className="choice"><input type="radio" name="summon-mode" checked={(settings.orb_summon_mode ?? "choose") === value}
            onChange={() => void save({ orb_summon_mode: value })} /> {label}</label>
        ))}
      </fieldset>
      <p className="meta">
        {overlay?.running ? "The orb is running and never appears in screenshots." : `The orb is not running${overlay?.problem ? `: ${overlay.problem}` : "."}`}
        {timing ? ` From "Hey Xenio" to the orb on screen: ${timing.median} ms (median of ${timing.n}).` : ""}
      </p>
    </Section>
  );
}

function LocationSettings({ deviceLocation, save: saveSetting }: { deviceLocation: boolean; save: (c: Partial<UiSettings>) => Promise<void> }) {
  const { app } = useApp();
  const current = useResource((s) => app.api.location(s), []);
  const [label, setLabel] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const value = label ?? current.data?.location?.label ?? "";
  const save = async (next: string) => {
    setStatus(null);
    try {
      const out = await app.api.saveLocation({ label: next });
      setLabel(null);
      current.reload();
      setStatus(out.location ? "Saved." : "Forgotten.");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : String(e));
    }
  };
  const loc = current.data?.location;
  return (
    <Section title="Location" id="set-location">
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void save(value); }}>
        <div className="field">
          <label htmlFor="location-label">Where you are (city or area)</label>
          <input id="location-label" value={value} onChange={(e) => setLabel(e.target.value)} maxLength={120} placeholder="New Delhi, India" />
        </div>
        <Button type="submit" variant="primary">Save</Button>
        {loc && <Button onClick={() => void save("")}>Forget</Button>}
      </form>
      {!document.documentElement.dataset.platform && <label className="choice"><input type="checkbox" checked={deviceLocation} onChange={(e) => void saveSetting({ device_location: e.target.checked })} />
        Use this Mac's location (macOS asks once; Apple's geocoder turns it into a place name)</label>}
      <p className="meta" role="status">
        {status ?? (loc ? `XENIO uses ${loc.label || "your position"} (${loc.source === "device" ? "from this Mac" : "set here"}) for weather, local time and "near me".`
          : "Not set: XENIO asks where you are when a question needs it.")}
      </p>
    </Section>
  );
}

/** Closing the window leaves XENIO listening. On a Mac its menu quits it; elsewhere this does. */
function QuitSection() {
  const { app } = useApp();
  const can = useAppState((s) => s.snapshot?.can_quit ?? false);
  const [state, setState] = useState<"" | "sure" | "going" | string>("");
  if (!can || !app.api.quit) return null;
  const quit = async () => {
    setState("going");
    try {
      await app.api.quit?.();
    } catch (e) {
      setState(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Section title="Quit XENIO" id="set-quit">
      <p className="meta">Closing this window leaves XENIO on, so it still hears you and reminds you. Open it again from your apps.</p>
      <div className="button-row">
        {state === "sure" ? <><Button variant="primary" onClick={() => void quit()}>Yes, quit XENIO</Button><Button onClick={() => setState("")}>Keep it on</Button></>
          : <Button onClick={() => setState("sure")} disabled={state === "going"}>{state === "going" ? "XENIO is closing…" : "Quit XENIO"}</Button>}
      </div>
      {state && state !== "sure" && state !== "going" && <ErrorNote message={state} />}
    </Section>
  );
}

/** ``part``: the section that a link asked for ("cloud"). */
export function SettingsPage({ part }: { part?: string | null } = {}) {
  const { app, store } = useApp();
  const settings = useAppState((s) => s.settings);
  const tts = useAppState((s) => s.snapshot?.voice.tts ?? false);
  const voice = useAppState((s) => s.snapshot?.voice);
  const assistant = useAppState((s) => s.assistant);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const save = async (changes: Partial<UiSettings>) => {
    setError(null);
    setSaved(false);
    try {
      store.set({ settings: await app.api.saveSettings(changes) });
      setSaved(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  if (!settings) return <><PageHeader title="Settings" /><ErrorNote message="Settings could not be loaded from XENIO." /></>;
  return (
    <>
      <PageHeader title="Settings" intro="Saved by XENIO in its data folder on this Mac." />
      {error && <ErrorNote message={error} />}
      <p className="sr-only" role="status">{saved ? "Saved" : ""}</p>
      <Section title="Motion" id="set-motion">
        <fieldset className="choices">
          <legend className="sr-only">Motion</legend>
          {([["system", "Follow macOS (Reduce motion)"], ["full", "Full motion"], ["reduced", "Reduced: fades instead of movement, a still orb"]] as const).map(([value, label]) => (
            <label key={value} className="choice"><input type="radio" name="motion" checked={settings.motion === value}
              onChange={() => void save({ motion: value })} /> {label}</label>
          ))}
        </fieldset>
      </Section>
      <Section title="Voice" id="set-voice">
        <p className="meta set-voice-engine">
          {voice?.engine ? <><StatusOf value="OK" /> XENIO listens and speaks through this Mac's microphone and speaker, like --voice.</>
            : <><StatusOf value="WARN" /> XENIO's microphone is not in use{voice?.problem ? `: ${voice.problem}` : ""}. The page records in the browser instead.</>}
        </p>
        {tts && voice && <VoicePicker settings={settings} voice={voice} save={save} />}
        <label className="choice"><input type="checkbox" checked={settings.wake_word ?? true} disabled={!voice?.engine}
          onChange={(e) => void save({ wake_word: e.target.checked })} /> Listen for “{(voice?.wake_phrase ?? "hey xenio").replace(/\b\w/g, (c) => c.toUpperCase())}”
          {voice?.engine && !voice.wake && settings.wake_word !== false && <span className="meta"> (the wake-word model is not available; use the microphone button)</span>}</label>
        <label className="choice"><input type="checkbox" checked={settings.voice_approvals ?? true} disabled={!voice?.engine}
          onChange={(e) => void save({ voice_approvals: e.target.checked })} /> Ask approvals out loud too (answer "yes", "no" or "yes to all")</label>
        <label className="choice"><input type="checkbox" checked={settings.speak_replies} disabled={!tts}
          onChange={(e) => void save({ speak_replies: e.target.checked })} /> Speak every reply aloud {!tts && <span className="meta">(speech output is not set up)</span>}</label>
        <label className="choice"><input type="checkbox" checked={settings.talk_back ?? false} disabled={!tts}
          onChange={(e) => void save({ talk_back: e.target.checked })} /> Talk back: speak replies to what you say</label>
        <p className="meta">Off, XENIO works quietly: short replies show in the chat and the orb, and only a question it must ask you is said. Say “talk back on” or “talk back off” any time.</p>
      </Section>
      <Section title="Real-time model" id="set-realtime">
        <label className="choice" htmlFor="realtime-model">Reflex (real-time, on your screen) always uses</label>
        <select id="realtime-model" value={settings.realtime_model ?? "deepseek-v4-1-flash"}
          onChange={(e) => void save({ realtime_model: e.target.value })}>
          {REALTIME_MODELS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <p className="meta">Locked for this mode only: the chat’s model picker doesn’t change it. Another model is used only if this one fails outright.</p>
      </Section>
      <QuitSection />
      <PhoneSection />
      <CloudSection here={part === "cloud"} />
      <BackupSection />
      <Section title="Text size" id="set-text">
        <fieldset className="choices">
          <legend className="sr-only">Text size</legend>
          {([["default", "Standard"], ["large", "Larger text across Mission Control"]] as const).map(([value, label]) => (
            <label key={value} className="choice"><input type="radio" name="text-size" checked={(settings.text_size ?? "default") === value}
              onChange={() => void save({ text_size: value })} /> {label}</label>
          ))}
        </fieldset>
      </Section>
      <Section title="Orb" id="set-orb">
        <fieldset className="choices">
          <legend className="sr-only">Orb detail</legend>
          {([["auto", "Automatic detail"], ["low", "Low detail (lighter on the battery)"], ["high", "High detail"]] as const).map(([value, label]) => (
            <label key={value} className="choice"><input type="radio" name="orb" checked={settings.orb_detail === value}
              onChange={() => void save({ orb_detail: value })} /> {label}</label>
          ))}
        </fieldset>
      </Section>
      <Section title="Notifications" id="set-notes">
        <label className="choice"><input type="checkbox" checked={settings.notifications} onChange={(e) => void save({ notifications: e.target.checked })} /> Show milestones and scheduled-check results as they arrive</label>
        <label className="choice"><input type="checkbox" checked={settings.desktop_notifications ?? true}
          onChange={(e) => void save({ desktop_notifications: e.target.checked })} /> Also as Mac notifications (reminders, approvals, the engineering team)</label>
        <label className="choice"><input type="checkbox" checked={settings.speak_notifications ?? true}
          onChange={(e) => void save({ speak_notifications: e.target.checked })} /> Say them out loud on XENIO's voice (reminders, important mail, schedules, the team, Phantom Mode)</label>
        <fieldset className="choices">
          <legend className="meta">Other apps' notifications, read out loud</legend>
          {([["off", "Off"], ["names", "Only who or which app"], ["all", "Who, and what it says"]] as const).map(([value, label]) => (
            <label key={value} className="choice"><input type="radio" name="read-notices" checked={(settings.read_notices ?? "off") === value} onChange={() => void save({ read_notices: value })} /> {label}</label>
          ))}
        </fieldset>
        {(settings.read_notices ?? "off") !== "off" && <>
          <p className="meta">Codes and passwords are never read. I stay quiet in calls, while your Mac is locked, and for whatever Focus holds back.</p>
          {Object.keys(settings.notice_apps ?? {}).length > 0 && <fieldset className="choices">
            <legend className="meta">Read these apps</legend>
            {Object.entries(settings.notice_apps ?? {}).sort(([a], [b]) => a.localeCompare(b)).map(([app, on]) => (
              <label key={app} className="choice"><input type="checkbox" checked={on} onChange={(e) => void save({ notice_apps: { ...settings.notice_apps, [app]: e.target.checked } })} /> {app}</label>
            ))}
          </fieldset>}
        </>}
        {!document.documentElement.dataset.platform && <p className="meta">Mac notifications come from "Script Editor". If none appear, allow them in System Settings &gt; Notifications &gt; Script Editor.</p>}
      </Section>
      <OrbSettings settings={settings} save={save} />
      <LocationSettings deviceLocation={settings.device_location ?? false} save={save} />
      <Section title="Privacy and history" id="set-privacy">
        <label className="field-inline" htmlFor="set-retention">Keep the activity history for
          <select id="set-retention" value={settings.activity_retention_days ?? 90}
            onChange={(e) => void save({ activity_retention_days: Number(e.target.value) as 7 | 30 | 90 | 365 })}>
            <option value={7}>7 days</option>
            <option value={30}>30 days</option>
            <option value={90}>90 days</option>
            <option value={365}>a year</option>
          </select>
        </label>
        <p className="meta">Older entries are deleted from this Mac at once and every time XENIO starts. The history never holds what you
          typed or said. Memory is managed on the <a className="link" href={href("memory")}>Memory</a> page; screen contents are never kept;
          conversations are kept by Hermes in its own session history.</p>
      </Section>
      <Section title="XENIO" id="set-xenio">
        <div className="button-row">
          <Button onClick={() => void app.api.setPaused(!assistant?.paused)}>{assistant?.paused ? "Resume XENIO" : "Pause XENIO"}</Button>
          <Button onClick={() => void app.api.newConversation().then(() => store.notify({ tone: "ok", title: "New conversation", message: "XENIO starts fresh; its memory stays." }),
            (e: Error) => setError(e.message))}>Start a new conversation</Button>
        </div>
        <p className="meta">Privacy: this interface runs only on this Mac (127.0.0.1). What you type or say is not kept in the activity log; keys and tokens never reach this page.</p>
      </Section>
      <Section title="More" id="set-more">
        <ul className="more-links">
          <li><a href={href("approvals")}>Approvals</a><span className="meta">Everything XENIO asked to do. Waiting ones also show in the chat.</span></li>
          <li><a href={href("activity")}>Activity</a><span className="meta">What XENIO did, step by step.</span></li>
          <li><a href={href("orchestration")}>Orchestration</a><span className="meta">Runs and their plans.</span></li>
          <li><a href={href("integrations")}>Integrations</a><span className="meta">Connected apps and services.</span></li>
          <li><a href={href("system")}>System</a><span className="meta">Health checks and the machine.</span></li>
        </ul>
      </Section>
    </>
  );
}
