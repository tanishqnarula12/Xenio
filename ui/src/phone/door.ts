// The phone's own few questions to XENIO (app/ui/remote.py): being added, notifications, seeing the Mac's screen. The phone
// shows who it is with a cookie no script can read, so no key ever passes through this page.

import { ApiError } from "../api/client";

export interface PhoneMe { name: string; notes: boolean; push_key: string; screen: boolean }
export interface Asked { id: string; secret: string; code: string; seconds: number }
export type AskState = "waiting" | "allowed" | "refused" | "expired";

async function call(method: "GET" | "POST", path: string, body?: unknown, timeout = 15_000): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/phone/${path}`, { method, credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(timeout),
      ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
  } catch {
    throw new ApiError("Your Mac did not answer. Is it awake, with XENIO open?", 0);
  }
  if (response.ok) return response;
  const data = (await response.json().catch(() => ({}))) as { error?: string };
  throw new ApiError(data.error ?? `XENIO answered ${response.status}`, response.status);
}

export const door = {
  me: async () => (await call("GET", "me")).json() as Promise<PhoneMe>,
  hello: async () => (await call("GET", "hello")).json() as Promise<{ adding: boolean }>,
  ask: async (name: string) => (await call("POST", "ask", { name })).json() as Promise<Asked>,
  check: async (asked: Pick<Asked, "id" | "secret">) => (await call("POST", "check", asked)).json() as Promise<{ state: AskState }>,
  slower: async () => { await call("POST", "live", {}); },
  screen: async () => (await call("GET", "screen", undefined, 20_000)).blob(),
  hear: async (pcm: Int16Array<ArrayBuffer>, fresh: boolean): Promise<{ wake: boolean }> => {
    const answer = await fetch(`/api/v1/phone/hear${fresh ? "?fresh=1" : ""}`, { method: "POST", credentials: "same-origin", cache: "no-store",
      signal: AbortSignal.timeout(5000), headers: { "Content-Type": "application/octet-stream" }, body: pcm });
    if (!answer.ok) throw new ApiError(`XENIO answered ${answer.status}`, answer.status);
    return answer.json() as Promise<{ wake: boolean }>;
  },
  subscribe: async (subscription: PushSubscriptionJSON | null) =>
    (await call("POST", "push", subscription ? { subscription } : { off: true })).json() as Promise<{ notes: boolean }>,
  leave: async () => { await call("POST", "leave", {}); },
};
export type Door = typeof door;

/** This page came from XENIO's private address, not from the Mac itself. */
export const onPhone = (host = location.hostname): boolean => !["127.0.0.1", "localhost", "[::1]", "::1"].includes(host);

/** What to call this phone on the Mac: "Pixel 9", or what kind of thing it is. */
export async function phoneName(nav: Navigator = navigator): Promise<string> {
  const data = (nav as Navigator & { userAgentData?: { getHighEntropyValues?: (hints: string[]) => Promise<{ model?: string }> } }).userAgentData;
  const model = await data?.getHighEntropyValues?.(["model"]).then((v) => v.model?.trim() ?? "", () => "");
  if (model) return model;
  const agent = nav.userAgent;
  return /iPhone/.test(agent) ? "iPhone" : /iPad/.test(agent) ? "iPad" : /Android/.test(agent) ? "Android phone" : "My device";
}

/** A short tap you can feel, where the phone has one. */
export const feel = (pattern: number | number[] = 8): void => { try { navigator.vibrate?.(pattern); } catch { /* none */ } };

// ---- notifications ------------------------------------------------------------------------------------------------------------

export const notesPossible = (): boolean => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

const bytes = (key: string): Uint8Array<ArrayBuffer> => {
  const text = atob(key.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(key.length / 4) * 4, "="));
  return Uint8Array.from(text, (c) => c.charCodeAt(0));
};

/** Must run inside a tap: the phone asks you. */
export async function notesOn(key: string, to: Pick<Door, "subscribe"> = door): Promise<boolean> {
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Your phone has notifications for XENIO switched off. Allow them in its settings, then try again.");
  const worker = await navigator.serviceWorker.ready;
  const had = await worker.pushManager.getSubscription();
  const same = had?.options.applicationServerKey && String(new Uint8Array(had.options.applicationServerKey)) === String(bytes(key));
  if (had && !same) await had.unsubscribe(); // made for an earlier XENIO key: it would never ring
  const subscription = had && same ? had : await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
  return (await to.subscribe(subscription.toJSON())).notes;
}

export async function notesOff(): Promise<void> {
  await door.subscribe(null);
  const worker = await navigator.serviceWorker.getRegistration();
  await (await worker?.pushManager.getSubscription())?.unsubscribe();
}

// ---- installing ------------------------------------------------------------------------------------------------------------------

interface InstallEvent extends Event { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> }
let offered: InstallEvent | null = null;
const watchers = new Set<() => void>();
const tell = () => watchers.forEach((w) => w());

export function watchInstall(): void {
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); offered = e as InstallEvent; tell(); });
  window.addEventListener("appinstalled", () => { offered = null; tell(); });
}
export const install = {
  subscribe: (w: () => void) => { watchers.add(w); return () => { watchers.delete(w); }; },
  ready: () => offered !== null,
  /** opened from its icon already */
  done: () => window.matchMedia?.("(display-mode: standalone)").matches === true,
  ask: async () => {
    const event = offered;
    if (!event) return;
    await event.prompt();
    await event.userChoice;
    offered = null; // a prompt can be used once
    tell();
  },
};
