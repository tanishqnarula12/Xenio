package local.xenio.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioDeviceInfo;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.media.audiofx.LoudnessEnhancer;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Says something in XENIO's own voice: your server makes the sound, piece by piece, and this app plays it. What began in XENIO's voice ends in it: a piece that is late is waited
 * for and asked for again. When your server cannot be reached or has no voice, the same voice is made on this phone (Mouth), if you have it there; else the phone's own speaks. All on the main thread; the app plays every sound itself, so it is also heard while the phone is locked.
 */
final class Sound {
    private static int number;
    private static volatile Sound talking;
    private final Context app;
    private final boolean call, live;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<Integer, File> here = new HashMap<>();
    private List<String> parts;
    private Voice.Ear ear;
    private MediaPlayer player;
    private LoudnessEnhancer more;
    private File playing;
    private AudioFocusRequest focus;
    private static final int TRIES = 4;
    private static final long PATIENCE = 20_000;  // in the middle of an answer
    private int turn, at, waitsFor = -1;
    private float[] loud = new float[0];  // of what is playing
    private boolean mouth;  // XENIO's voice is made here, on the phone
    private boolean own, started;  // own: the phone's own voice reads from here on

    /** ``call``: you two are on the phone. ``live``: in the app's talk, where the server is quick or not asked, and the caller has the phone's voice itself. */
    Sound(Context c, boolean call, boolean live) { app = c.getApplicationContext(); this.call = call; this.live = live; }

    static boolean earphones(AudioManager sound) {
        for (AudioDeviceInfo d : sound.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
            int t = d.getType();
            if (t == AudioDeviceInfo.TYPE_WIRED_HEADPHONES || t == AudioDeviceInfo.TYPE_WIRED_HEADSET || t == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || t == AudioDeviceInfo.TYPE_USB_HEADSET
                    || t == AudioDeviceInfo.TYPE_HEARING_AID || t == 26 /* TYPE_BLE_HEADSET */) return true;
        }
        return false;
    }

    /** Which of the phone's volumes it follows: that of notifications or that of music, whichever is louder now. With earphones in, only there. In a call with the phone on silent: like music. */
    static AudioAttributes how(AudioManager sound, boolean call) {
        boolean quiet = sound.getRingerMode() != AudioManager.RINGER_MODE_NORMAL || sound.getStreamVolume(AudioManager.STREAM_NOTIFICATION) == 0;
        int usage = earphones(sound) ? AudioAttributes.USAGE_ASSISTANT : quiet ? call ? AudioAttributes.USAGE_MEDIA : AudioAttributes.USAGE_NOTIFICATION_EVENT
                : share(sound, AudioManager.STREAM_MUSIC) > share(sound, AudioManager.STREAM_NOTIFICATION) ? AudioAttributes.USAGE_MEDIA : AudioAttributes.USAGE_NOTIFICATION_EVENT;
        return new AudioAttributes.Builder().setUsage(usage).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
    }

    static boolean busy() { return talking != null; }

    private static float share(AudioManager sound, int stream) { return sound.getStreamVolume(stream) / (float) Math.max(1, sound.getStreamMaxVolume(stream)); }

    /** "Louder": while XENIO speaks over the speaker, that volume is at least at three quarters. Afterwards it is as you had it, unless you touched it meanwhile. */
    private static void up(Context app, AudioManager sound, int stream) {
        down(app);
        if (!Keep.is(app, Keep.LOUDER) || earphones(sound) || stream < 0) return;
        int was = sound.getStreamVolume(stream), now = Math.round(sound.getStreamMaxVolume(stream) * 0.75f);
        if (was <= 0 || was >= now) return;
        try {
            Keep.put(app, "raised", stream + " " + was + " " + now);  // also when this app is ended in the middle of a word: put back the next time
            sound.setStreamVolume(stream, now, 0);
        } catch (RuntimeException e) { Keep.put(app, "raised", ""); }  // the phone is set to be quiet
    }

    static void down(Context app) {
        String[] it = Keep.text(app, "raised").split(" ");
        if (it.length != 3) return;
        Keep.put(app, "raised", "");
        AudioManager sound = app.getSystemService(AudioManager.class);
        int stream = Integer.parseInt(it[0]);
        try { if (sound.getStreamVolume(stream) == Integer.parseInt(it[2])) sound.setStreamVolume(stream, Integer.parseInt(it[1]), 0); } catch (RuntimeException e) { /* the phone is set to be quiet */ }
    }

    /** The phone's own voice is quieter than XENIO's, and a small speaker can take more than an ear. */
    private void stronger(AudioManager sound) {
        try {
            more = new LoudnessEnhancer(player.getAudioSessionId());
            more.setTargetGain((own ? 600 : 0) + (earphones(sound) ? 0 : 400));  // hundredths of a decibel; it keeps the peaks in
            more.setEnabled(true);
        } catch (RuntimeException e) { more = null; }  // some phones have no such thing
    }

    /** ``patience``: milliseconds to wait for XENIO's voice before the phone's own begins. */
    void say(String text, long patience, Voice.Ear ear) {
        stop();
        int mine = ++turn;
        parts = Words.pieces(text);
        this.ear = ear;
        at = 0;
        waitsFor = 0;
        started = own = mouth = false;
        if (parts.isEmpty()) { over(true); return; }
        talking = this;
        if (Keep.host(app).isEmpty() || live && !Net.live()) { alone(); return; }
        fetch(0, mine, 1);
        main.postDelayed(() -> { if (mine == turn && !started && !own && !mouth) alone(); }, patience);
    }

    /** Your server has no voice for the rest of it: XENIO's own from this phone, which nobody hears a difference in, or else the phone's. */
    private void alone() {
        if (mouth || !Mouth.can(app, call || live, String.join(" ", parts.subList(Math.min(at, parts.size()), parts.size())))) { read(); return; }
        mouth = true;
        for (File f : here.values()) drop(f);
        here.clear();
        waitsFor = at;
        int mine = turn, from = at;
        fetch(at, mine, 1);
        main.postDelayed(() -> { if (mine == turn && waitsFor == from && !own) read(); }, 45_000);
    }

    void stop() {
        turn++;
        main.removeCallbacksAndMessages(null);
        if (own && parts != null) Voice.of(app).hush();
        free();
        for (File f : here.values()) drop(f);
        here.clear();
        parts = null;
        ear = null;
        if (talking == this) talking = null;
        if (focus != null) { app.getSystemService(AudioManager.class).abandonAudioFocusRequest(focus); focus = null; down(app); }
    }

    private void over(boolean said) {
        Voice.Ear e = ear;
        own = false;
        stop();
        if (e != null) e.ends(said);
    }

    /** One after the other: your small server makes one sound at a time. */
    private void fetch(int i, int mine, int tries) {
        if (i >= parts.size()) return;
        String part = parts.get(i);
        File into = new File(app.getCacheDir(), "x" + ++number % 40 + ".sound");
        boolean here_ = mouth;
        Net.WORK.execute(() -> {
            int came = here_ ? Mouth.make(app, part, into) ? Net.GOT : Net.NEVER : Net.sound(app, part, live, into);
            main.post(() -> {
                if (mine != turn || own || here_ != mouth) { drop(into); return; }
                boolean got = came == Net.GOT;
                if (came == Net.LATER && tries < TRIES) {  // the line broke for a moment: XENIO goes on in its own voice
                    drop(into);
                    main.postDelayed(() -> { if (mine == turn && !own) fetch(i, mine, tries + 1); }, 400L * tries);
                    return;
                }
                if (!got) { drop(into); if (waitsFor == i) alone(); else { here.put(i, null); if (i == 1 && waitsFor == 0 && here.get(0) != null) play(0, here.get(0)); } return; }
                here.put(i, into);
                fetch(i + 1, mine, 1);
                if (here_ && Mouth.slow(app)) { if (i == parts.size() - 1 && waitsFor >= 0) play(waitsFor, here.get(waitsFor)); return; }
                if (waitsFor == i && (call || live || started || i > 0 || parts.size() == 1)) play(i, into);
                else if (i == 1 && waitsFor == 0) play(0, here.get(0));  // a note begins when its second piece is here too: nobody waits for a note, but a gap in it is heard
            });
        });
    }

    private void next() {
        int mine = turn, i = ++at;
        if (i >= parts.size()) { over(true); return; }
        waitsFor = i;
        if (here.containsKey(i)) { File f = here.get(i); if (f == null) alone(); else play(i, f); return; }
        main.postDelayed(() -> { if (mine == turn && waitsFor == i && !own) alone(); }, PATIENCE);
    }

    private void play(int i, File file) {
        waitsFor = -1;
        here.remove(i);
        out(file, () -> { drop(file); next(); }, () -> { drop(file); read(); });
    }

    /** The phone's own voice says what is left. */
    private void read() {
        if (live) { over(false); return; }
        own = true;
        waitsFor = -1;
        int mine = turn;
        String rest = String.join(" ", parts.subList(Math.min(at, parts.size()), parts.size()));
        if (rest.isEmpty()) { over(true); return; }
        File into = new File(app.getCacheDir(), "x" + ++number % 40 + ".sound");
        Runnable late = () -> { if (mine == turn) { Log.w("XENIO", "the voice took too long"); over(false); } };
        main.postDelayed(late, 20_000);
        Voice.of(app).write(rest, into, said -> {
            main.removeCallbacks(late);
            if (mine != turn) { drop(into); return; }
            if (!said) { drop(into); over(false); return; }
            out(into, () -> { drop(into); over(true); }, () -> { drop(into); over(false); });
        });
    }

    private void out(File file, Runnable done, Runnable broken) {
        AudioManager sound = app.getSystemService(AudioManager.class);
        AudioAttributes how = how(sound, call);
        int mine = turn;
        loud = new float[0];
        Net.WORK.execute(() -> {
            float[] found = new float[0];
            try { found = Loud.of(Files.readAllBytes(file.toPath())); } catch (IOException e) { /* the orb stays calm */ }
            float[] all = found;
            main.post(() -> { if (mine == turn && file.equals(playing)) loud = all; });
        });
        playing = file;
        try {
            if (focus == null) {
                focus = new AudioFocusRequest.Builder(call ? AudioManager.AUDIOFOCUS_GAIN_TRANSIENT : AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(how).build();
                sound.requestAudioFocus(focus);
                up(app, sound, how.getVolumeControlStream());
            }
            free();
            player = new MediaPlayer();
            player.setAudioAttributes(how);
            player.setDataSource(file.getPath());
            player.setOnCompletionListener(p -> { if (mine == turn) done.run(); });
            player.setOnErrorListener((p, a, b) -> { if (mine == turn) broken.run(); return true; });
            player.setOnPreparedListener(p -> {
                if (mine != turn) return;
                stronger(sound);
                p.start();
                if (!started) { started = true; if (ear != null) ear.starts(); }
            });
            player.prepareAsync();
        } catch (Exception e) {
            Log.w("XENIO", "not heard: " + e.getClass().getSimpleName());
            main.post(() -> { if (mine == turn) broken.run(); });
        }
    }

    /** How loud XENIO is right now, 0..1: what the orb moves with. */
    float level() {
        if (player == null || loud.length == 0) return 0;
        try {
            if (!player.isPlaying()) return 0;
            float at = player.getCurrentPosition() / (float) Loud.EACH;
            int i = (int) at;
            return i + 1 >= loud.length ? 0 : loud[i] + (loud[i + 1] - loud[i]) * (at - i);
        } catch (IllegalStateException e) { return 0; }
    }

    private void free() {
        if (more != null) { more.release(); more = null; }
        if (player != null) { player.release(); player = null; }
    }

    private static void drop(File f) { if (f != null && !f.delete()) f.deleteOnExit(); }
}
