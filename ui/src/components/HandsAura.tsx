import { useApp, useAppState } from "../state/context";
import { friendlyTool } from "../orb/machine";
import { computerOf } from "../state/words";

/** Reflex (hands mode inside: say it, XENIO does it on your Mac, at once) in the top-right corner of every page (Skydive-style): a small pill with a turning aura. Off, the aura
 *  is faint; on, it glows and the pill says what XENIO hears or is doing. Same switch as the chat's hands button. */
export function HandsAura() {
  const { app } = useApp();
  const assistant = useAppState((s) => s.assistant);
  const engine = useAppState((s) => s.snapshot?.voice?.engine === true);
  const elsewhere = useAppState((s) => computerOf(s.snapshot?.platform ?? "darwin") !== "");  // it needs the Mac's accessibility tree and the orb's helper
  if (!engine || elsewhere) return null;
  const on = assistant?.hands === true;
  const connected = assistant?.connection === "connected";
  const listening = assistant?.voice === "listening";
  const working = Boolean(assistant?.turn);
  const step = working && assistant?.tool ? friendlyTool(assistant.tool) : "";
  const label = !on ? "Reflex" : listening ? "Listening" : working ? (step || "Working") : "Ready";
  return (
    <button type="button" className={`hands-aura ${on ? "hands-aura--on" : ""} ${working ? "hands-aura--working" : ""}`}
      onClick={() => void app.toggleHands()} aria-pressed={on} disabled={!connected && !on}
      aria-label={on ? "Reflex is on, turn it off" : "Turn on Reflex"}
      title={on ? "Reflex is on: just say it. Click to turn off" : "Reflex: say it and XENIO does it on your Mac, right away"}>
      <span className="hands-aura__ring" aria-hidden="true" />
      <span className="hands-aura__dot" aria-hidden="true" />
      <span className="hands-aura__label">{label.length > 22 ? `${label.slice(0, 21)}…` : label}</span>
    </button>
  );
}
