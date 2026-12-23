// Speech, made about ten times smaller before it leaves the phone: Opus in a WebM file. The browser's own encoder (WebCodecs) makes the packets;
// the few bytes around them that make it a file are written here. Six seconds are 19 kB instead of 190, which a weak connection feels at once.

const RATE = 16_000;
const BITS = 24_000; // plenty for a voice
const CLUSTER_MS = 30_000; // a block says when it plays in 16 bits, counted from the start of its cluster
const PATIENCE_MS = 4000;

type Bytes = Uint8Array<ArrayBuffer>;
export interface Packet { at: number; data: Bytes } // at: milliseconds

const join = (parts: Bytes[]): Bytes => {
  const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.length; }
  return all;
};
const text = (s: string): Bytes => Uint8Array.from(s, (c) => c.charCodeAt(0));
const whole = (n: number): Bytes => {
  const out: number[] = [];
  do { out.unshift(n % 256); n = Math.floor(n / 256); } while (n > 0);
  return Uint8Array.from(out);
};
const float = (n: number): Bytes => {
  const b = new Uint8Array(8);
  new DataView(b.buffer).setFloat64(0, n);
  return b;
};
/** One element of the file: its name, its length, what is in it. */
const element = (name: number[], ...inside: Bytes[]): Bytes => {
  const body = join(inside), n = body.length;
  return join([Uint8Array.from(name), Uint8Array.from([0x10 | (n >>> 24), (n >>> 16) & 255, (n >>> 8) & 255, n & 255]), body]);
};

/** What an Opus decoder has to know before the first packet (RFC 7845, 5.1). */
export function opusHead(preSkip = 312): Bytes {
  const b = new Uint8Array(19), v = new DataView(b.buffer);
  b.set(text("OpusHead"));
  b[8] = 1; // version
  b[9] = 1; // one channel
  v.setUint16(10, preSkip, true);
  v.setUint32(12, RATE, true);
  return b;
}

/** Packets of one voice as a WebM file. */
export function webm(packets: Packet[], head: Bytes = opusHead()): Blob {
  const preSkip = new DataView(head.buffer, head.byteOffset).getUint16(10, true);
  const start = element([0x1a, 0x45, 0xdf, 0xa3], element([0x42, 0x86], whole(1)), element([0x42, 0xf7], whole(1)), element([0x42, 0xf2], whole(4)), element([0x42, 0xf3], whole(8)),
    element([0x42, 0x82], text("webm")), element([0x42, 0x87], whole(4)), element([0x42, 0x85], whole(2)));
  const info = element([0x15, 0x49, 0xa9, 0x66], element([0x2a, 0xd7, 0xb1], whole(1_000_000)), element([0x4d, 0x80], text("XENIO")), element([0x57, 0x41], text("XENIO")),
    element([0x44, 0x89], float((packets.at(-1)?.at ?? 0) + 20)));
  const track = element([0x16, 0x54, 0xae, 0x6b], element([0xae], element([0xd7], whole(1)), element([0x73, 0xc5], whole(1)), element([0x83], whole(2)), element([0x86], text("A_OPUS")),
    element([0x56, 0xaa], whole(Math.round((preSkip / 48_000) * 1e9))), element([0x56, 0xbb], whole(80_000_000)), element([0x63, 0xa2], head),
    element([0xe1], element([0xb5], float(48_000)), element([0x9f], whole(1)))));
  const clusters: Bytes[] = [];
  let open: Bytes[] = [], from = 0;
  const close = () => { if (open.length) clusters.push(element([0x1f, 0x43, 0xb6, 0x75], element([0xe7], whole(from)), ...open)); open = []; };
  for (const p of packets) {
    if (!open.length || p.at - from >= CLUSTER_MS) { close(); from = p.at; }
    const at = p.at - from;
    open.push(element([0xa3], Uint8Array.from([0x81, (at >>> 8) & 255, at & 255, 0x80]), p.data));
  }
  close();
  return new Blob([start, element([0x18, 0x53, 0x80, 0x67], info, track, ...clusters)], { type: "audio/webm" });
}

/** The recording (16 kHz, one channel) as WebM, or null where this browser cannot make one: then it goes as it is. */
export async function toWebm(pcm: Int16Array<ArrayBuffer>): Promise<Blob | null> {
  if (typeof AudioEncoder === "undefined" || typeof AudioData === "undefined" || !pcm.length) return null;
  const config: AudioEncoderConfig = { codec: "opus", sampleRate: RATE, numberOfChannels: 1, bitrate: BITS };
  const packets: Packet[] = [];
  let head: Bytes | undefined, encoder: AudioEncoder | undefined, timer = 0;
  try {
    if (!(await AudioEncoder.isConfigSupported(config)).supported) return null;
    const failed = new Promise<never>((_, no) => {
      timer = window.setTimeout(() => no(new Error("too slow")), PATIENCE_MS);
      encoder = new AudioEncoder({
        error: no,
        output: (chunk, more) => {
          const data = new Uint8Array(chunk.byteLength);
          chunk.copyTo(data);
          packets.push({ at: Math.max(0, Math.round(chunk.timestamp / 1000)), data });
          const said = more?.decoderConfig?.description;
          if (said && !head) {
            const b = ArrayBuffer.isView(said) ? new Uint8Array(said.buffer as ArrayBuffer, said.byteOffset, said.byteLength).slice() : new Uint8Array(said as ArrayBuffer).slice();
            if (b.length >= 19 && String.fromCharCode(...b.slice(0, 8)) === "OpusHead") head = b;
          }
        },
      });
    });
    encoder!.configure(config);
    for (let i = 0; i < pcm.length; i += RATE) {
      const part = pcm.slice(i, i + RATE);
      const sound = new AudioData({ format: "s16", sampleRate: RATE, numberOfFrames: part.length, numberOfChannels: 1, timestamp: Math.round((i / RATE) * 1e6), data: part });
      encoder!.encode(sound);
      sound.close();
    }
    await Promise.race([encoder!.flush(), failed]);
    return packets.length ? webm(packets, head) : null;
  } catch {
    return null;
  } finally {
    window.clearTimeout(timer);
    if (encoder && encoder.state !== "closed") encoder.close();
  }
}
