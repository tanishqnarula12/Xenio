import { useCallback, useEffect, useRef, useState } from "react";
import { app as native, inApp, useAppInfo, wakes } from "../cloud/app";
import { useApp, useAppState } from "../state/context";
import type { AppState } from "../state/store";
import { audioReady, ping, unlockAudio, VoiceError } from "../voice/audio";
import { Ears } from "../voice/ears";
import { door, feel } from "./door";

/** ask: the phone has not been asked for its microphone yet. tap: the browser wants one touch before any sound. */
export type EarState = "off" | "ask" | "tap" | "on" | "blocked" | "failed";
export interface PhoneEars { state: EarState; turnOn: () => void; turnOff: () => void }

const busyNow = (s: AppState): boolean => s.voice.listening || s.voice.transcribing || s.voice.speaking || s.assistant?.paused === true || s.assistant?.connection !== "connected" || s.snapshot?.voice.stt !== true;
const KEPT = "xenio.hey";
const kept = () => { try { return localStorage.getItem(KEPT); } catch { return null; } };
const keep = (value: "on" | "off") => { try { localStorage.setItem(KEPT, value); } catch { /* asked again next time */ } };
const allowed = async (): Promise<boolean> => {
  try { return (await navigator.permissions.query({ name: "microphone" as PermissionName })).state === "granted"; } catch { return false; }
};

/** In XENIO Mobile the phone knows the name by itself: no sound travels to the Mac for it. */
function useAppEars(): PhoneEars {
  const { app } = useApp();
  const info = useAppInfo();
  const idle = !useAppState(busyNow);
  const on = wakes(info);
  useEffect(() => { native.wake(on && idle); }, [on, idle]);
  useEffect(() => {
    const named = () => { feel([14, 50, 14]); void app.toggleListening([]); };
    window.addEventListener("xenio:named", named);
    return () => { window.removeEventListener("xenio:named", named); native.wake(false); };
  }, [app]);
  const turnOn = useCallback(() => native.set("wake", true), []), turnOff = useCallback(() => native.set("wake", false), []);
  return { state: on ? "on" : !info?.wake || !info.wakes ? "off" : "ask", turnOn, turnOff };
}

/** Which of the two never changes while the page is open. */
export const useEars = (): PhoneEars => (inApp() ? useAppEars : usePageEars)();

/** "Hey XENIO" on this phone, while XENIO is on its screen. A page is given no microphone in the background or when locked. */
function usePageEars(): PhoneEars {
  const { app } = useApp();
  const [state, setState] = useState<EarState>(() => (kept() === "off" || !navigator.mediaDevices?.getUserMedia ? "off" : "ask"));
  const busy = useAppState(busyNow);
  const ears = useRef<Ears | null>(null);
  const on = useRef(false);

  const begin = useCallback(async () => {
    const own = ears.current;
    if (!own || !on.current || document.hidden) return;
    const slow = window.setTimeout(() => { if (!audioReady()) setState("tap"); }, 1200); // sound waits for a first touch
    try {
      await own.start();
      if (on.current && own.mic) setState("on");
    } catch (error) {
      setState(error instanceof VoiceError && error.kind === "denied" ? "blocked" : "failed");
    } finally {
      window.clearTimeout(slow);
    }
  }, []);

  useEffect(() => {
    const own = new Ears((pcm, fresh) => door.hear(pcm, fresh), (before) => {
      feel([14, 50, 14]);
      ping();
      void app.toggleListening(before);
    });
    ears.current = own;
    app.openMic = () => (own.mic?.live() ? own.mic : null);
    let gone = false;
    const look = async () => { // allowed before: it listens by itself, from the moment XENIO opens
      if (kept() === "off" || on.current || !(await allowed()) || gone || kept() === "off") return;
      on.current = true;
      void begin();
    };
    const seen = () => { if (document.hidden) own.stop(); else if (on.current) void begin(); else void look(); };
    const touch = () => { if (on.current) void unlockAudio(); };
    const check = window.setInterval(() => { // a call or another app took the microphone; or Talk was just allowed it
      if (document.hidden) return;
      if (!on.current) void look(); else if (own.mic && !own.mic.live()) void begin();
    }, 4000);
    document.addEventListener("visibilitychange", seen);
    window.addEventListener("pointerup", touch);
    void look();
    return () => {
      gone = true; on.current = false;
      window.clearInterval(check);
      document.removeEventListener("visibilitychange", seen);
      window.removeEventListener("pointerup", touch);
      own.stop();
      app.openMic = null;
      ears.current = null;
    };
  }, [app, begin]);
  useEffect(() => { ears.current?.pause(busy); }, [busy]);

  const turnOn = useCallback(() => { keep("on"); on.current = true; void begin(); }, [begin]);
  const turnOff = useCallback(() => { keep("off"); on.current = false; ears.current?.stop(); setState("off"); }, []);
  return { state, turnOn, turnOff };
}
