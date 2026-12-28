// The app's own settings: how XENIO tells you things on this phone, and what Android still has to allow.
import { AudioLines, BatteryCharging, BellRing, Building2, Flame, Ear, Headphones, Layers, LayoutDashboard, LockOpen, Maximize, Mic, Moon, PhoneCall, PhoneIncoming, Smartphone, Sunset, Timer, Volume1, Volume2, Speech, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { feel } from "../phone/door";
import { app, useAppInfo, type AppInfo, type Every, type Mouth } from "./app";
import { ask } from "./link";
import { OtherApps } from "./Messages";

interface Evening { on: boolean; at: string; plan?: boolean; week?: boolean; nudge?: boolean; ticks?: boolean }
const EVENING: ["ticks" | "plan" | "week" | "nudge", string, string][] = [["ticks", "Ask what I got done", "In that call, for what is still open in your plan. You say it, and I tick it off"], ["plan", "Plan tomorrow with me", "In that call. Three evenings without an answer, and I stop asking"], ["week", "Your week on Sundays", "Two minutes about the week, instead of the day"], ["nudge", "A silent note when it is time", "Only for what you gave a time, a few a day"]];

function Switch({ name, icon: Icon, label, what, info, off = false }: { name: "loud" | "earphones" | "night" | "calls" | "louder" | "wake" | "unlocked"; icon: LucideIcon; label: string; what: string; info: AppInfo; off?: boolean }) {
  return (
    <li><label className={`ca-row ${off ? "is-off" : ""}`}><Icon size={18} aria-hidden="true" /><span><strong>{label}</strong><span className="meta">{what}</span></span>
      <input type="checkbox" role="switch" checked={info[name] === true} disabled={off} onChange={(e) => { feel(5); app.set(name, e.target.checked); }} /></label></li>
  );
}
function Allow({ icon: Icon, label, what, press }: { icon: LucideIcon; label: string; what: string; press: () => void }) {
  return <li><Icon size={18} aria-hidden="true" /><span><strong>{label}</strong><span className="meta">{what}</span></span><button type="button" className="ph-pill" aria-label={`Allow: ${label}`} onClick={() => { feel(); press(); }}>Allow</button></li>;
}

const EVERY: [Every, string][] = [["off", "Off"], ["charging", "While charging"], ["always", "Always"]];
/** "Hey XENIO" when the app is not open. */
function Everywhere({ info }: { info: AppInfo }) {
  const off = info.wake !== true;
  return (
    <li className={`ca-every ${off ? "is-off" : ""}`}><AudioLines size={18} aria-hidden="true" />
      <fieldset disabled={off}><legend><strong>Hey XENIO everywhere</strong></legend>
        <span className="meta">In other apps, with the screen off and while locked. Say the name, wait a moment, then talk. Android shows a note and the microphone's dot all the time, and “Always” costs battery</span>
        <span className="ca-pick">{EVERY.map(([how, label]) => <label key={how}><input type="radio" name="every" value={how} checked={info.every === how} onChange={() => { feel(5); app.every(how); }} /><span>{label}</span></label>)}</span>
      </fieldset></li>
  );
}

const mb = (bytes: number) => Math.round(bytes / 1e6);
/** The same voice as on your Mac, kept on the phone: for when your server cannot be reached. */
function OwnVoice({ mouth }: { mouth: Mouth }) {
  const { is } = mouth, busy = is === "get" || is === "unpack" || is === "try", got = mouth.got ?? 0;
  useEffect(() => { if (!busy) return; const id = window.setInterval(() => app.hears(), 1000); return () => window.clearInterval(id); }, [busy]);
  if (!mouth.can) return null;
  const how = is === "get" ? (mouth.waits ? "Waits for the internet. It goes on by itself, also when you close the app" : `${mb(got)} of ${mb(mouth.size)} MB. You can close the app meanwhile`)
    : is === "unpack" ? "It is here. Unpacking it, about half a minute" : is === "try" ? "Trying how fast this phone speaks with it"
    : is === "on" ? (mouth.talks ? "On this phone. I use it whenever your server cannot be reached" : "On this phone, for short notes. In a talk without your server you hear Android's voice: this phone is not quick enough there")
    : is === "slow" ? "This phone is too slow for it, so I took it off again. Without your server you hear Android's voice"
    : is === "no" ? mouth.why : `So I sound the same without your server. A download of ${mb(mouth.size)} MB, once. Wi-Fi is best`;
  return (
    <li className="ca-mouth"><Speech size={18} aria-hidden="true" /><span><strong>My voice on this phone</strong><span className={is === "no" ? "meta error-text" : "meta"} role="status">{how}</span>
      {is === "get" && <progress value={got} max={mouth.size} aria-label="Download of the voice" />}</span>
      {(is === "" || is === "no") && <button type="button" className="ph-pill" aria-label={is ? "Try the voice again" : "Get the voice"} onClick={() => { feel(); app.mouth(true); }}>{is ? "Try again" : "Get it"}</button>}
      {(is === "on" || is === "get") && <button type="button" className="ph-pill" aria-label={is === "on" ? "Remove the voice" : "Stop the download"} onClick={() => { feel(); app.mouth(false); }}>{is === "on" ? "Remove" : "Stop"}</button>}</li>
  );
}

/** Once a day XENIO calls about the day (app/cloud/evening.py). */
function EveningCall({ off }: { off: boolean }) {
  const [now, setNow] = useState<Evening | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { ask<Evening>("/api/evening", {}).then(setNow, () => undefined); }, []);
  if (!now?.at) return null;
  const change = async (to: Partial<Evening>) => {
    const before = now;
    setError(null);
    setNow({ ...now, ...to });
    try { setNow(await ask<Evening>("/api/evening", to)); } catch (e) { setNow(before); setError((e as Error).message); }
  };
  return (
    <li className={`ca-evening ${off ? "is-off" : ""}`}><label className="ca-row"><Sunset size={18} aria-hidden="true" /><span><strong>Evening call</strong><span className="meta">What got done, what is first tomorrow, what still needs you. I can wake you, too</span></span>
      <input type="checkbox" role="switch" checked={now.on} disabled={off} onChange={(e) => { feel(5); void change({ on: e.target.checked }); }} /></label>
      {now.on && !off && <label className="ca-when"><span>Comes at</span><input type="time" min="17:00" max="23:30" value={now.at} onChange={(e) => { if (e.target.value) void change({ at: e.target.value }); }} /></label>}
      {!off && EVENING.map(([key, label, what]) => now[key] !== undefined && (key === "week" || key === "nudge" || now.on) && (
        <label key={key} className="ca-row ca-row--in"><span><strong>{label}</strong><span className="meta">{what}</span></span>
          <input type="checkbox" role="switch" checked={now[key]} onChange={(e) => { feel(5); void change({ [key]: e.target.checked }); }} /></label>))}
      {error && <p className="error-text" role="alert">{error}</p>}</li>
  );
}

const WIDGETS: [string, LucideIcon, string, string][] = [
  ["day", LayoutDashboard, "Your day", "What needs you, what is next with a countdown, and three numbers to touch"], ["next", Timer, "What is next", "Its time in dots, counting down"],
  ["letters", Building2, "Outreach", "Every company is a dot: light was written to, red has answered"], ["streak", Flame, "DSA streak", "The flame is red while today is still open"],
  ["talk", Mic, "Talk to XENIO", "The orb: one touch, and I listen"]];

export function AppSettings() {
  const info = useAppInfo();
  const [trying, setTrying] = useState<"call" | "note" | null>(null);
  useEffect(() => { if (!trying) return; const id = window.setTimeout(() => setTrying(null), 6500); return () => window.clearTimeout(id); }, [trying]);
  if (!info) return null;
  const test = (what: "call" | "note") => { feel(); setTrying(what); app.test(what); };
  const every = info.wake === true && info.every !== undefined && info.every !== "off", hidden = info.over === false && (every || info.ring === "hidden"), deaf = info.wake === true && info.wakes === true && info.hears === false;
  const missing = !info.notes || !info.full || !info.battery || !info.joined || hidden || deaf;
  return (
    <>
      {missing && (
        <section aria-labelledby="ca-need"><h2 className="ca-h" id="ca-need">Still to allow</h2>
          <ul className="ph-rows ph-rows--set">
            {!info.notes && <Allow icon={BellRing} label="Notifications" what="Without them I cannot tell you anything here" press={() => app.ask("notes")} />}
            {!info.full && <Allow icon={Maximize} label="Calls over the whole screen" what="So that I can ring you while the phone is locked" press={() => app.ask("full")} />}
            {hidden && <Allow icon={Layers} label={every ? "Open over other apps" : "Open over the lock screen"} what={every ? "So that I can open when you say “Hey XENIO” in another app" : "My last call did not open on your locked phone. With this I can open it myself"} press={() => app.ask("over")} />}
            {deaf && <Allow icon={Mic} label="Microphone" what="So that I hear “Hey XENIO”, and you" press={() => app.ask("ears")} />}
            {!info.battery && <Allow icon={BatteryCharging} label="Run without battery limits" what="Some phones put apps to sleep, and then I come late" press={() => app.ask("battery")} />}
            {!info.joined && <li><Smartphone size={18} aria-hidden="true" /><span><strong>This phone is not known yet</strong><span className="meta">{info.why || "It asks for its address at Google's push service"}</span></span>
              <button type="button" className="ph-pill" onClick={() => { feel(); app.join(); }}>Try again</button></li>}
          </ul>
        </section>
      )}
      <section aria-labelledby="ca-loud"><h2 className="ca-h" id="ca-loud">How I tell you things</h2>
        <ul className="ph-rows ph-rows--set">
          <Switch name="loud" icon={Volume2} label="Read notifications to me" what="Mail, reminders, your calendar and the briefing at 9, also while locked. Not when the phone is on silent" info={info} />
          {info.louder !== undefined && <Switch name="louder" icon={Volume1} label="Louder" what="While I speak, the volume goes up to three quarters. Then it is as you had it" info={info} off={!info.loud && !info.calls} />}
          {info.mouth && <OwnVoice mouth={info.mouth} />}
          <Switch name="earphones" icon={Headphones} label="Only with earphones in" what="So that nobody else hears it" info={info} off={!info.loud} />
          <Switch name="night" icon={Moon} label="Quiet at night" what="From 11 pm to 7 am only your reminders speak" info={info} off={!info.loud} />
          <Switch name="calls" icon={PhoneIncoming} label="Call me" what="Before your reminders and your calendar, for urgent mail, and when a company is interested" info={info} />
          <EveningCall off={!info.calls} />
          {info.unlocked !== undefined && <Switch name="unlocked" icon={LockOpen} label="Talk without unlocking" what="Pick up and talk, as in any call. Whoever holds your phone then can talk to me too, and say yes for you" info={info} off={!info.calls} />}
          {info.wakes && <Switch name="wake" icon={Ear} label="Hey XENIO" what="Say it while this app is open, and I listen. Your phone knows the name by itself: nothing leaves it before that" info={info} />}
          {info.wakes && info.every !== undefined && <Everywhere info={info} />}
        </ul>
      </section>
      <OtherApps />
      <section aria-labelledby="ca-try"><h2 className="ca-h" id="ca-try">Try it</h2>
        <div className="ca-try"><button type="button" className="btn btn--secondary" disabled={trying !== null} onClick={() => test("note")}><BellRing size={16} aria-hidden="true" /> A notification</button>
          <button type="button" className="btn btn--secondary" disabled={trying !== null} onClick={() => test("call")}><PhoneCall size={16} aria-hidden="true" /> A call</button></div>
        <p className="meta ca-try__say" role="status">{trying ? "In five seconds. Lock your phone now." : "Lock the phone after you press, to see it as it will be."}</p>
        {info.ring === "came" && <p className="meta ca-try__say">My last call opened over your locked screen.</p>}
        {info.ring === "quiet" && <div className="ca-quiet"><p className="meta">Do not disturb was on at my last call, so your phone kept it quiet. Let XENIO Mobile through, if I may ring you then too.</p><button type="button" className="ph-pill" onClick={() => { feel(); app.ask("quiet"); }}>Open its settings</button></div>}
        {info.ring === "hidden" && info.over && <p className="meta ca-try__say">My last call rang, but did not open over your locked screen, although it may.</p>}
      </section>
      {app.pins() && (
        <section aria-labelledby="ca-widgets"><h2 className="ca-h" id="ca-widgets">Widgets for your home screen</h2>
          <ul className="ph-rows ph-rows--set">
            {WIDGETS.map(([which, Icon, label, what]) => (
              <li key={which}><Icon size={18} aria-hidden="true" /><span><strong>{label}</strong><span className="meta">{what}</span></span>
                <button type="button" className="ph-pill" aria-label={`Add: ${label}`} onClick={() => { feel(); app.pin(which); }}>Add</button></li>))}
          </ul>
        </section>
      )}
      <p className="meta ca-version">XENIO Mobile {info.version}</p>
    </>
  );
}
