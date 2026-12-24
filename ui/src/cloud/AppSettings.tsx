// The app's own settings: how XENIO tells you things on this phone, and what Android still has to allow.
import { AudioLines, BatteryCharging, BellRing, Building2, Flame, Ear, Headphones, Layers, LayoutDashboard, LockOpen, Maximize, Mic, Moon, PhoneCall, PhoneIncoming, Smartphone, Sunset, Timer, Volume1, Volume2, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { feel } from "../phone/door";
import { app, useAppInfo, type AppInfo, type Every } from "./app";
import { ask } from "./link";
import { OtherApps } from "./Messages";

interface Evening { on: boolean; at: string }
interface Phones { apps: { id: string; name: string }[]; others: number; alone: boolean }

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
      {error && <p className="error-text" role="alert">{error}</p>}</li>
  );
}

const WIDGETS: [string, LucideIcon, string, string][] = [
  ["day", LayoutDashboard, "Your day", "What needs you, what is next with a countdown, and three numbers to touch"], ["next", Timer, "What is next", "Its time in dots, counting down"],
  ["letters", Building2, "Outreach", "Every company is a dot: light was written to, red has answered"], ["streak", Flame, "DSA streak", "The flame is red while today is still open"],
  ["talk", Mic, "Talk to XENIO", "The orb: one touch, and I listen"]];

export function AppSettings() {
  const info = useAppInfo();
  const [phones, setPhones] = useState<Phones | null>(null);
  const [trying, setTrying] = useState<"call" | "note" | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { ask<Phones>("/api/phone").then(setPhones, () => undefined); }, [info?.joined]);
  useEffect(() => { if (!trying) return; const id = window.setTimeout(() => setTrying(null), 6500); return () => window.clearTimeout(id); }, [trying]);
  if (!info) return null;
  const alone = async (yes: boolean) => { setError(null); try { setPhones(await ask<Phones>("/api/phone", { id: info.id, alone: yes })); } catch (e) { setError((e as Error).message); } };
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
      {phones && phones.others > 0 && info.joined && (
        <ul className="ph-rows ph-rows--set"><li><label className="ca-row"><Smartphone size={18} aria-hidden="true" /><span><strong>Only this app tells me things</strong><span className="meta">The XENIO that you added from the browser stays quiet, so nothing comes twice</span></span>
          <input type="checkbox" role="switch" checked={phones.alone} onChange={(e) => { feel(5); void alone(e.target.checked); }} /></label></li></ul>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="meta ca-version">XENIO Mobile {info.version}</p>
    </>
  );
}
