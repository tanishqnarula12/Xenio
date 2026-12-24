package local.xenio.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.Context;
import android.content.pm.PackageManager;
import android.media.AudioFocusRequest;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import com.k2fsa.sherpa.onnx.LibraryLoader;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;
import java.util.function.BooleanSupplier;

/**
 * "Hey XENIO": while the app is in front of you and XENIO has nothing to do, or everywhere (EarService), the phone listens for the name, by itself. Nothing is kept and nothing leaves the phone before it was said.
 * Then the same microphone goes on, so what you say in one breath with the name is there too. Everything here is asked for on the main thread.
 */
final class Wake {
    private static final int STEP = Tape.RATE * 80 / 1000, LONGEST = 300_000;
    private static final long CLAIMED = 4_000;
    private static final Object ONE = new Object();  // the engine is there once, and only one may use it
    private static final Names[] NAMES = new Names[2];
    private static volatile boolean broken, waits;
    private final Context app;
    private final Runnable called;
    private final BooleanSupplier may;
    private final boolean strict;
    private final Handler main = new Handler(Looper.getMainLooper());
    private Thread at;
    private boolean want;
    private int nobody;
    private volatile boolean stopped, holds, enough, calm;
    private volatile Ears.Heard to;

    /** ``may``: is it the turn of this one? ``strict``: it listens all day, and would rather miss a call than wake for nothing. */
    Wake(Context c, boolean strict, BooleanSupplier may, Runnable called) { this.strict = strict; app = c.getApplicationContext(); this.may = may; this.called = called; }

    /** The microphone is open only for the name: you two are not talking. */
    static boolean waits() { return waits; }

    /** This phone can do it. */
    static boolean can() { return !broken && Arrays.asList(Build.SUPPORTED_64_BIT_ABIS).contains("arm64-v8a"); }

    /** The page has nothing to do, or it has again. */
    void want(boolean yes) { want = yes; if (yes) go(); else if (!holds) stopped = true; }

    void go() {
        if (at != null || !want || !can() || !may.getAsBoolean() || !Keep.is(app, Keep.WAKE) || app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return;
        stopped = holds = enough = calm = false;
        to = null;
        at = new Thread(() -> {
            boolean good = false;
            try { synchronized (ONE) { good = stopped || listen(); } } catch (Throwable e) {  // also a library that this phone cannot load: then you touch the button, as before
                broken |= e instanceof LinkageError || e instanceof IllegalArgumentException || e instanceof IOException;
                Log.w("XENIO", "no wake word: " + e.getClass().getSimpleName());
            }
            holds = false;
            boolean soon = good;
            main.post(() -> { at = null; main.postDelayed(this::go, soon ? 0 : 3000); });  // somebody else has the microphone: a little later
        }, "xenio-name");
        at.start();
    }

    /** It heard its name, and what you say is on its tape already. False: it did not, and the usual recorder does it. */
    boolean take(int nobody, boolean calm, Ears.Heard to) {
        if (!holds || stopped || this.to != null) return false;
        this.nobody = nobody;
        this.calm = calm;
        this.to = to;
        return true;
    }

    /** Somebody else needs the microphone now. */
    void aside() { want = false; stopped = true; }

    boolean holds() { return holds; }

    /** You touched "done": what was said until now counts. */
    void enough() { enough = true; }

    /** True when it was listening to you. */
    boolean stop() { boolean was = to != null; to = null; stopped = true; return was; }

    @SuppressLint("MissingPermission")  // go() looked
    private boolean listen() throws IOException {
        Names mine = names(app, strict);
        int room = Math.max(AudioRecord.getMinBufferSize(Tape.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), Tape.RATE);
        AudioRecord mic = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, Tape.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, room * 2);
        try {
            if (mic.getState() != AudioRecord.STATE_INITIALIZED) return false;
            mine.forget();
            mic.startRecording();
            short[] now = new short[STEP];
            Tape tape = new Tape();
            Gate gate = new Gate();
            int deaf = 0;
            waits = true;
            while (!stopped) {
                int n = mic.read(now, 0, STEP);
                if (n <= 0) return false;
                if (Sound.busy() || Voice.busy() || Calls.ringing()) { if (deaf == 0) { mine.forget(); tape.forget(); gate.forget(); } deaf = 5; continue; }  // it says its own name too
                if (deaf > 0) { deaf--; continue; }
                tape.before(now, n);
                if (gate.heard(now, n, mine::heard, mine::forget)) { hold(mic, now, tape); return true; }
            }
            return true;
        } finally { waits = false; mic.release(); }  // before the other one may begin
    }

    private void hold(AudioRecord mic, short[] now, Tape tape) throws IOException {
        waits = false;
        tape.begin();
        holds = true;
        AudioFocusRequest quiet = Ears.quiet(app);  // music waits
        main.post(called);
        boolean over = false;
        Ears.Heard h = null;
        try {
            while (!stopped) {
                int n = mic.read(now, 0, STEP);
                if (n <= 0) break;
                if (calm) tape.calm();
                over = over || tape.more(now, n);
                h = to;
                if (h == null) { if (tape.ms() > CLAIMED) return; else continue; }
                Ears.Heard who = h;
                float level = tape.level();
                main.post(() -> { if (to == who) who.level(level); });
                if (enough || over || tape.ms() > LONGEST || !tape.spoke() && tape.ms() > nobody) break;
            }
        } finally { app.getSystemService(AudioManager.class).abandonAudioFocusRequest(quiet); }
        if (h == null || stopped) return;
        mic.stop();
        File kept = enough || tape.spoke() ? keep(tape) : null;
        Ears.Heard who = h;
        main.post(() -> { if (to == who) { to = null; who.done(kept); } });
    }

    // ---- its sound, small ----

    private File keep(Tape tape) throws IOException {
        File out = new File(app.getCacheDir(), "named");
        try { press(tape.sound(), out); } catch (IOException | RuntimeException e) {
            Log.w("XENIO", "sent as it is: " + e.getClass().getSimpleName());
            Files.write(out.toPath(), tape.wav());
        }
        return out;
    }

    /** AAC, a tenth of the size: you may be on mobile data. */
    private static void press(short[] sound, File out) throws IOException {
        MediaFormat how = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, Tape.RATE, 1);
        how.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC);
        how.setInteger(MediaFormat.KEY_BIT_RATE, 32_000);
        MediaCodec codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
        MediaMuxer box = null;
        try {
            codec.configure(how, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            codec.start();
            box = new MediaMuxer(out.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            MediaCodec.BufferInfo piece = new MediaCodec.BufferInfo();
            int at = 0, track = -1;
            boolean told = false;
            long until = System.currentTimeMillis() + 5_000;
            while (System.currentTimeMillis() < until) {
                int in = told ? -1 : codec.dequeueInputBuffer(5_000);
                if (in >= 0) {
                    ByteBuffer to = codec.getInputBuffer(in);
                    int n = Math.min(sound.length - at, to.remaining() / 2);
                    to.order(java.nio.ByteOrder.nativeOrder()).asShortBuffer().put(sound, at, n);
                    codec.queueInputBuffer(in, 0, n * 2, at * 1_000_000L / Tape.RATE, n == 0 ? MediaCodec.BUFFER_FLAG_END_OF_STREAM : 0);
                    at += n;
                    told = n == 0;
                }
                int got = codec.dequeueOutputBuffer(piece, 5_000);
                if (got == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) { track = box.addTrack(codec.getOutputFormat()); box.start(); }
                if (got < 0) continue;
                if (piece.size > 0 && track >= 0 && (piece.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) box.writeSampleData(track, codec.getOutputBuffer(got), piece);
                codec.releaseOutputBuffer(got, false);
                if ((piece.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) { box.stop(); return; }
            }
            throw new IOException("too slow");
        } finally {
            codec.release();
            if (box != null) box.release();
        }
    }

    // ---- its model ----

    /** Read once, and kept for as long as the app lives. The engine reads files, not what is packed in an app: so they are laid down once for each version. */
    private static synchronized Names names(Context c, boolean strict) throws IOException {
        int which = strict ? 1 : 0;
        if (NAMES[which] != null) return NAMES[which];
        File folder = new File(c.getNoBackupFilesDir(), "names");
        String version = "";
        try { version = c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName; } catch (PackageManager.NameNotFoundException e) { /* it is this app */ }
        if (!version.equals(Keep.text(c, "names"))) {
            Files.createDirectories(folder.toPath());
            for (String file : Names.FILES) try (InputStream in = c.getAssets().open("names/" + file)) { Files.copy(in, new File(folder, file).toPath(), StandardCopyOption.REPLACE_EXISTING); }
            Keep.put(c, "names", version);
        }
        LibraryLoader.setAutoLoadEnabled(false);
        System.loadLibrary("sherpa-onnx-jni");
        return NAMES[which] = new Names(folder.getPath(), strict);
    }
}
