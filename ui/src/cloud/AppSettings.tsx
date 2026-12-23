// The app's own settings: how XENIO tells you things on this phone, and what Android still has to allow.
import { BatteryCharging, BellRing, Building2, Flame, Headphones, LayoutDashboard, Maximize, Mic, Moon, PhoneCall, PhoneIncoming, Smartphone, Timer, Volume1, Volume2, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { feel } from "../phone/door";
import { app, useAppInfo, type AppInfo } from "./app";
import { ask } from "./link";

interface Phones { apps: { id: string; name: string }[]; others: number; alone: boolean }

function Switch({ name, icon: Icon, label, what, info, off = false }: { name: "loud" | "earphones" | "night" | "calls" | "louder"; icon: LucideIcon; label: string; what: string; info: AppInfo; off?: boolean }) {
  return (
    <li><label className={`ca-row ${off ? "is-off" : ""}`}><Icon size={18} aria-hidden="true" /><span><strong>{label}</strong><span className="meta">{what}</span></span>
      <input type="checkbox" role="switch" checked={info[name] === true} disabled={off} onChange={(e) => { feel(5); app.set(name, e.target.checked); }} /></label></li>
  );
}
function Allow({ icon: Icon, label, what, press }: { icon: LucideIcon; label: string; what: string; press: () => void }) {
  return <li><Icon size={18} aria-hidden="true" /><span><strong>{label}</strong><span className="meta">{what}</span></span><button type="button" className="ph-pill" aria-label={`Allow: ${label}`} onClick={() => { feel(); press(); }}>Allow</button></li>;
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
  const missing = !info.notes || !info.full || !info.battery || !info.joined;
  return (
    <>
      {missing && (
        <section aria-labelledby="ca-need"><h2 className="ca-h" id="ca-need">Still to allow</h2>
          <ul className="ph-rows ph-rows--set">
            {!info.notes && <Allow icon={BellRing} label="Notifications" what="Without them I cannot tell you anything here" press={() => app.ask("notes")} />}
            {!info.full && <Allow icon={Maximize} label="Calls over the whole screen" what="So that I can ring you while the phone is locked" press={() => app.ask("full")} />}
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
        </ul>
      </section>
      <section aria-labelledby="ca-try"><h2 className="ca-h" id="ca-try">Try it</h2>
        <div className="ca-try"><button type="button" className="btn btn--secondary" disabled={trying !== null} onClick={() => test("note")}><BellRing size={16} aria-hidden="true" /> A notification</button>
          <button type="button" className="btn btn--secondary" disabled={trying !== null} onClick={() => test("call")}><PhoneCall size={16} aria-hidden="true" /> A call</button></div>
        <p className="meta ca-try__say" role="status">{trying ? "In five seconds. Lock your phone now." : "Lock the phone after you press, to see it as it will be."}</p>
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
