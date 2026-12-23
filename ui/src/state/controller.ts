// The page's side of a conversation: sending, stopping, the microphone and XENIO's voice. Everything that decides
// anything happens in XENIO. When XENIO's talk engine runs (the Mac's own microphone and speaker, "Hey XENIO"), the
// microphone button asks it to listen and XENIO speaks for itself; otherwise the page records and plays the audio.

import { ApiError, HttpApi, type XenioApi } from "../api/client";
import type { XenioEvent } from "../api/types";
import { Speaker, startRecording, unlockAudio, VoiceError, type Mic, type Recording } from "../voice/audio";
import { Store } from "./store";

const SEND_RETRY_MS = 15_000;  // a message sent while XENIO restarts goes once it is back

export class AppController {
  readonly speaker = new Speaker();
  /** how the microphone is recorded (replaceable in tests) */
  recorder: typeof startRecording = startRecording;
  private recording: Recording | null = null;
  private unsubscribe: (() => void) | null = null;
  private voiceTurns = new Set<string>();
  private quietTurns = new Set<string>();
  private speakAbort: AbortController | null = null;
  private loading: Promise<void> | null = null;
  private engineLevelValue = 0;
  private written = { at: 0, size: 0 }; // the newest words of an answer: the orb swells with them
  /** the floating orb's page: never plays audio itself (the main page or XENIO's engine does) */
  silent = false;
  /** XENIO on your phone: it records and plays by itself, and says out loud only what was asked out loud here */
  phone = false;
  /** the phone's microphone, when "Hey XENIO" has it open already */
  openMic: (() => Mic | null) | null = null;
  set act(on: boolean) { if (this.api instanceof HttpApi) this.api.act = on; }
  private levelTimer: ReturnType<typeof setTimeout> | null = null;
  private levelAbort: AbortController | null = null;

  constructor(readonly api: XenioApi, readonly store: Store) {}

  async init(): Promise<void> {
    await this.loadSnapshot();
    this.unsubscribe = this.api.subscribe(this.store.get().snapshot?.seq ?? 0, (e) => this.onEvent(e),
      (stream) => {
        const wasDown = this.store.get().stream === "retrying";
        this.store.set({ stream });
        if (stream === "open" && wasDown) void this.loadSnapshot(); // after an outage: re-read, never assume
      });
    try {
      this.store.set({ settings: await this.api.settings() });
    } catch {
      /* defaults stay; the Settings page shows the error */
    }
    if (!this.silent && !this.phone) void this.api.briefOp("opened").catch(() => undefined); // first open after 6 AM: XENIO reads the brief
  }

  dispose(): void {
    this.unsubscribe?.();
    this.recording?.cancel();
    this.speaker.stop();
    this.speakAbort?.abort();
    this.stopLevelPolling();
  }

  /** XENIO's talk engine is running: the microphone button and spoken replies go through it. */
  get engine(): boolean {
    return this.store.get().snapshot?.voice.engine === true;
  }

  private loadSnapshot(): Promise<void> {
    this.loading ??= (async () => {
      try {
        this.store.loadSnapshot(await this.api.snapshot());
      } catch (error) {
        this.store.set({ loadError: error instanceof Error ? error.message : "XENIO could not be reached" });
      } finally {
        this.loading = null;
      }
    })();
    return this.loading;
  }

  private onEvent(event: XenioEvent): void {
    if (event.type === "stream.reset") {
      void this.loadSnapshot();
      return;
    }
    if (event.type === "chat.chunk") this.written = { at: performance.now(), size: String((event.data as { text?: unknown }).text ?? "").length };
    this.store.apply(event);
    if (event.type === "chat.user" && (event.data as { quiet?: boolean }).quiet) this.quietTurns.add(String(event.data.turn));
    if (event.type === "chat.done") void this.maybeSpeak(event.data as { turn: string; text: string; ok?: boolean });
    if (event.type === "assistant.state") this.syncLevelPolling();
  }

  // ---- text ---------------------------------------------------------------------------------------------------

  /** quiet: typed in the quick chat - the reply stays on screen, never read aloud */
  async send(text: string, via: "text" | "voice" = "text", quiet = false, files: string[] = []): Promise<boolean> {
    const clean = text.trim();
    if (!clean && !files.length) {
      this.store.notify({ tone: "attention", title: "Nothing to send", message: "Type or say something first." });
      return false;
    }
    void unlockAudio(); // inside the click: lets the reply be spoken later
    const started = Date.now();
    for (let attempt = 0; ; attempt += 1) {
      try {
        const { turn } = files.length ? await this.api.chat(clean, via, quiet, files) : await this.api.chat(clean, via, quiet);
        if (via === "voice") this.voiceTurns.add(turn);
        return true;
      } catch (error) {
        // Unreachable (XENIO restarting) or "still starting": the message surely never began, so it is safe to send it
        // again. Never after a timeout: that one may be running already, and must not run twice.
        const status = error instanceof ApiError ? error.status : -1;
        if ((status === 0 || status === 503) && Date.now() - started < SEND_RETRY_MS) {
          await new Promise((done) => setTimeout(done, Math.min(2000, 400 * 2 ** attempt)));
          continue;
        }
        this.store.notify({ tone: "danger", title: "Not sent", message: error instanceof Error ? error.message : String(error) });
        return false;
      }
    }
  }

  async cancel(): Promise<void> {
    this.stopSpeaking();
    try {
      await this.api.cancel();
    } catch (error) {
      this.store.notify({ tone: "danger", title: "Could not stop", message: (error as Error).message });
    }
  }

  // ---- microphone ---------------------------------------------------------------------------------------------

  micLevel = (): number => this.recording?.level() ?? 0;

  /** the talk engine's level (its microphone while listening, XENIO's voice while speaking), polled while it is in use */
  engineLevel = (): number => this.engineLevelValue;

  /** a soft swell with each piece of the answer as it arrives, fading in a fraction of a second, so the orb moves with the words */
  writingLevel = (): number => {
    const since = performance.now() - this.written.at;
    if (since > 900) return 0;
    return Math.min(0.85, 0.3 + this.written.size / 90) * Math.exp(-since / 260);
  };

  get listening(): boolean {
    return this.recording !== null;
  }

  /** ``before``: "Hey XENIO" was said to the phone, with this sound. Then silence is no mistake worth a message. */
  async toggleListening(before?: Float32Array[]): Promise<void> {
    if (this.recording) {
      this.recording.stop();
      return;
    }
    if (this.engine) {
      await this.engineListen();
      return;
    }
    void unlockAudio(); // inside the click: Safari plays the spoken reply later only if audio started from a gesture
    this.stopSpeaking();
    this.store.set({ voiceError: null });
    let recording: Recording;
    try {
      const mic = this.openMic?.() ?? undefined;
      const small = this.phone ? { small: true } : {};
      recording = await (before && mic ? this.recorder({ mic, before, noSpeechSeconds: 6, ...small }) : mic ? this.recorder({ mic, ...small }) : this.recorder(small));
    } catch (error) {
      this.voiceFailed(error);
      return;
    }
    this.recording = recording;
    this.setVoice({ listening: true });
    let wav: Blob | null = null;
    try {
      wav = await recording.done;
    } catch (error) {
      if (!before) this.voiceFailed(error);
    } finally {
      this.recording = null;
      this.setVoice({ listening: false });
    }
    if (!wav) return;
    this.setVoice({ transcribing: true });
    try {
      const { text } = await this.api.transcribe(wav);
      if (!text) {
        if (before) return;
        this.voiceFailed(new VoiceError("silent", "Nothing understandable was heard. Try again, or type it."));
        return;
      }
      if (this.phone && this.store.get().assistant?.turn && /^(stop|cancel|abort)( it| that| xenio)?[.!]*$/i.test(text.trim())) {
        await this.cancel(); // not a word of guidance: stop
        return;
      }
      await this.send(text, "voice");
    } catch (error) {
      this.voiceFailed(error);
    } finally {
      this.setVoice({ transcribing: false });
    }
  }

  cancelListening(): void {
    this.recording?.cancel();
  }

  /** The hands button (Skydive-style): XENIO listens all the time and does what it hears on the Mac, in text. */
  async toggleHands(): Promise<void> {
    const on = !this.store.get().assistant?.hands;
    this.store.set({ voiceError: null });
    try {
      await this.api.voiceHands(on);
    } catch (error) {
      this.voiceFailed(error);
    }
  }

  private async engineListen(): Promise<void> {
    this.store.set({ voiceError: null });
    try {
      if (this.store.get().assistant?.voice === "listening") await this.api.voiceFinish();
      else await this.api.voiceListen();
    } catch (error) {
      this.voiceFailed(error);
    }
  }

  private syncLevelPolling(): void {
    if (this.phone) return; // the Mac's microphone is not this one
    const phase = this.store.get().assistant?.voice;
    if (phase === "listening" || phase === "speaking") {
      if (!this.levelTimer && !this.levelAbort) this.pollLevel();
    } else {
      this.stopLevelPolling();
    }
  }

  private pollLevel(): void {
    this.levelTimer = null;
    const abort = new AbortController();
    this.levelAbort = abort;
    this.api.voiceLevel(abort.signal).then((r) => { this.engineLevelValue = r.level; }, () => { this.engineLevelValue = 0; })
      .finally(() => {
        if (this.levelAbort !== abort) return;
        this.levelAbort = null;
        const phase = this.store.get().assistant?.voice;
        if (phase === "listening" || phase === "speaking") this.levelTimer = setTimeout(() => this.pollLevel(), this.silent ? 100 : 40);
        else this.engineLevelValue = 0;
      });
  }

  private stopLevelPolling(): void {
    if (this.levelTimer) clearTimeout(this.levelTimer);
    this.levelTimer = null;
    this.levelAbort?.abort();
    this.levelAbort = null;
    this.engineLevelValue = 0;
  }

  // ---- XENIO's voice ------------------------------------------------------------------------------------------

  private async maybeSpeak(done: { turn: string; text: string; ok?: boolean }): Promise<void> {
    if (this.phone) { // the Mac's own conversations are not read out here
      if (!this.voiceTurns.has(done.turn)) return;
    } else if (this.quietTurns.delete(done.turn)) return; // typed in the quick chat: on screen only
    if (this.engine || this.silent) return; // XENIO speaks through the Mac's speaker itself, sentence by sentence
    const wanted = this.voiceTurns.delete(done.turn) || this.store.get().settings?.speak_replies === true;
    const voiceReady = this.store.get().snapshot?.voice.tts;
    if (!wanted || !voiceReady || !done.text?.trim()) return;
    this.speakAbort?.abort();
    const abort = new AbortController();
    this.speakAbort = abort;
    try {
      const wav = await this.api.speak(done.text, abort.signal);
      if (abort.signal.aborted) return;
      await this.speaker.play(wav, {
        onStart: () => this.setVoice({ speaking: true }),
        onEnd: () => this.setVoice({ speaking: false }),
      });
    } catch (error) {
      if (abort.signal.aborted) return;
      this.setVoice({ speaking: false });
      this.store.set({ voiceError: error instanceof Error ? error.message : "XENIO's voice failed; the answer is shown as text." });
    }
  }

  stopSpeaking(): void {
    this.speakAbort?.abort();
    this.speaker.stop();
    this.setVoice({ speaking: false });
    if (this.store.get().assistant?.voice === "speaking") void this.api.cancel().catch(() => undefined); // XENIO's own voice
  }

  private setVoice(patch: Partial<{ listening: boolean; transcribing: boolean; speaking: boolean }>): void {
    this.store.set((s) => ({ voice: { ...s.voice, ...patch } }));
  }

  private voiceFailed(error: unknown): void {
    const message = error instanceof VoiceError || error instanceof ApiError || error instanceof Error
      ? error.message : "Voice input failed. Type your request instead.";
    this.store.set({ voiceError: message });
  }
}
