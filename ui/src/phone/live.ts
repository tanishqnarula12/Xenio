// The Mac's screen as live video (app/ui/live.py): records of [1 byte kind][4 bytes length][data]. Kinds: 0 settings, 1 a whole
// picture, 2 a change to the one before, 3 nothing new. A picture starts with 4 bytes: when it was taken, in milliseconds.
// Played by the phone's own video chip (WebCodecs), picture by picture as they come: a video player would hold some back.

import { ApiError } from "../api/client";
import { door } from "./door";

export type LiveRecord = { kind: number; data: Uint8Array<ArrayBuffer> };

/** Cuts what arrives into records, however the network sliced it. */
export function records(on: (r: LiveRecord) => void): (chunk: Uint8Array) => void {
  let held = new Uint8Array(0);
  return (chunk) => {
    const all = new Uint8Array(held.length + chunk.length);
    all.set(held);
    all.set(chunk, held.length);
    let at = 0;
    while (all.length - at >= 5) {
      const size = new DataView(all.buffer, at + 1, 4).getUint32(0);
      if (all.length - at - 5 < size) break;
      on({ kind: all[at]!, data: all.slice(at + 5, at + 5 + size) });
      at += 5 + size;
    }
    held = all.slice(at);
  };
}

/** Says when pictures keep arriving later and later: the least delay seen so far is what this road takes. */
export function lateness(late = 600, every = 3000): (taken: number, now: number) => boolean {
  let least = Infinity, count = 0, told = -Infinity;
  return (taken, now) => {
    const delay = now - taken;
    least = Math.min(least + 0.5, delay); // forgets slowly: the road may have become longer
    count = delay - least > late ? count + 1 : 0;
    if (count < 4 || now - told < every) return false;
    told = now;
    count = 0;
    return true;
  };
}

export interface LiveEvents { onPicture: (how: "video" | "pictures") => void; onProblem: (message: string) => void }

const canPlay = () => typeof VideoDecoder !== "undefined" && typeof EncodedVideoChunk !== "undefined";
const rest = (ms: number, signal: AbortSignal) => new Promise<void>((done) => { const id = window.setTimeout(done, ms); signal.addEventListener("abort", () => { window.clearTimeout(id); done(); }, { once: true }); });

async function playVideo(canvas: HTMLCanvasElement, events: LiveEvents, signal: AbortSignal): Promise<void> {
  const response = await fetch("/api/v1/phone/live", { credentials: "same-origin", cache: "no-store", signal });
  if (!response.ok || !response.body) {
    const data = (await response.json().catch(() => ({}))) as { error?: string };
    throw new ApiError(data.error ?? "Your Mac could not show its screen.", response.status);
  }
  const pen = canvas.getContext("2d", { alpha: false, desynchronized: true })!;
  let broken: Error | null = null, started = false;
  const decoder = new VideoDecoder({
    output: (frame) => {
      if (canvas.width !== frame.displayWidth || canvas.height !== frame.displayHeight) { canvas.width = frame.displayWidth; canvas.height = frame.displayHeight; }
      pen.drawImage(frame, 0, 0);
      frame.close();
      events.onPicture("video");
    },
    error: (e) => { broken = e; },
  });
  const isLate = lateness();
  const read = records(({ kind, data }) => {
    if (kind === 0) {
      const head = JSON.parse(new TextDecoder().decode(data)) as { codec: string; width: number; height: number; avcc: string };
      decoder.configure({ codec: head.codec, codedWidth: head.width, codedHeight: head.height, optimizeForLatency: true,
        description: Uint8Array.from(atob(head.avcc), (c) => c.charCodeAt(0)) });
      return;
    }
    if ((kind !== 1 && kind !== 2) || decoder.state !== "configured" || (!started && kind !== 1)) return;
    started = true;
    const taken = new DataView(data.buffer).getUint32(0);
    decoder.decode(new EncodedVideoChunk({ type: kind === 1 ? "key" : "delta", timestamp: taken * 1000, data: data.subarray(4) }));
    if (isLate(taken, performance.now())) void door.slower().catch(() => undefined);
  });
  const reader = response.body.getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done || signal.aborted) return;
      read(value);
      if (broken) throw broken as Error;
    }
  } finally {
    void reader.cancel().catch(() => undefined);
    if (decoder.state !== "closed") decoder.close();
  }
}

/** A phone that cannot play the video gets pictures, the next asked for as soon as one is there. */
async function playPictures(canvas: HTMLCanvasElement, events: LiveEvents, signal: AbortSignal): Promise<void> {
  const pen = canvas.getContext("2d", { alpha: false })!;
  while (!signal.aborted) {
    const picture = await createImageBitmap(await door.screen());
    if (signal.aborted) return picture.close();
    canvas.width = picture.width;
    canvas.height = picture.height;
    pen.drawImage(picture, 0, 0);
    picture.close();
    events.onPicture("pictures");
    await rest(60, signal);
  }
}

/** Shows the Mac's screen on the canvas until stopped. It comes back by itself after a break, and rests while the page is put away. */
export function watchLive(canvas: HTMLCanvasElement, events: LiveEvents): () => void {
  const all = new AbortController();
  let now: AbortController | null = null, video = canPlay();
  const run = async () => {
    while (!all.signal.aborted) {
      if (document.visibilityState !== "visible") { await rest(300, all.signal); continue; }
      now = new AbortController();
      try {
        await (video ? playVideo : playPictures)(canvas, events, now.signal);
      } catch (error) {
        if (all.signal.aborted) return;
        if (!now.signal.aborted) {
          const status = error instanceof ApiError ? error.status : 0;
          if (video && (status === 503 || !(error instanceof ApiError || error instanceof TypeError))) { video = false; continue; } // it cannot be made or played: pictures
          events.onProblem(error instanceof ApiError ? error.message : "Your Mac did not answer. Trying again…");
        }
      }
      await rest(1000, all.signal);
    }
  };
  const away = () => { if (document.visibilityState !== "visible") now?.abort(); };
  document.addEventListener("visibilitychange", away);
  void run();
  return () => { document.removeEventListener("visibilitychange", away); all.abort(); now?.abort(); };
}
