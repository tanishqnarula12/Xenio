package local.xenio.app;

import android.Manifest;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.media.audiofx.Visualizer;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Log;
import java.util.Locale;

/**
 * Music on this phone: while XENIO's page is in front it is told that a song plays, whichever app plays it, and feels its beats. Android hands over short looks at the sound that
 * comes out (not the microphone); they are measured here, 50 times a second, and only those numbers go to the page. Nothing is kept or sent. Where a phone does not
 * allow it, the figure only sways.
 */
final class Tune {
    private static final int EACH = 20, TOLD = 31;
    private final MainActivity app;
    private final AudioManager sound;
    private final HandlerThread thread = new HandlerThread("tune");
    private final Handler own;
    private boolean front, wanted, playing, deaf;  // all on the thread of its own. deaf: this phone does not let it listen
    private final Song song;
    private Visualizer look;
    private Beat beat;
    private byte[] wave;
    private long before, since, told;
    private int most;

    Tune(MainActivity app) {
        this.app = app;
        sound = app.getSystemService(AudioManager.class);
        song = new Song(!Keep.text(app, "feels").isEmpty());
        thread.start();
        own = new Handler(thread.getLooper());
    }

    /** The page is in front, or not any more: then it neither looks nor listens. In front again it is told anew: a song may have ended meanwhile, and the page would go on dancing. */
    void front(boolean yes) { own.post(() -> { front = yes; deaf = false; own.removeCallbacks(watch); if (!yes) { playing = false; song.forget(); still(); } else { app.tell("music", "on", playing); watch(); } }); }

    /** The page's figure shows the music now, or something else. */
    void feel(boolean yes) { own.post(() -> { wanted = yes; }); }

    /** Once more, for a page that has just opened. */
    void again() { own.post(() -> app.tell("music", "on", playing)); }

    void end() { own.post(this::still); thread.quitSafely(); }

    private final Runnable watch = this::watch;

    private void watch() {
        boolean voice = voice(), active = sound.isMusicActive(), now = song.plays(SystemClock.uptimeMillis(), active, voice);
        if (now != playing) { playing = now; app.tell("music", "on", now); }
        boolean on = front && !deaf && (voice ? !song.feels : active) && app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        if (on && look == null) listen(); else if (!on) still();
        own.postDelayed(watch, 500);
    }

    /** XENIO's own voice is no song. */
    private static boolean voice() { return Sound.busy() || Voice.busy(); }

    private void listen() {
        try {
            look = new Visualizer(0);  // everything that this phone plays
            look.setCaptureSize(Math.min(1024, Visualizer.getCaptureSizeRange()[1]));
            look.setScalingMode(Visualizer.SCALING_MODE_AS_PLAYED);
            look.setEnabled(true);
            wave = new byte[look.getCaptureSize()];
        } catch (RuntimeException e) {
            Log.w("XENIO", "the music is not felt here: " + e.getClass().getSimpleName());
            still();
            deaf = true;  // until the app is in front again
            return;
        }
        beat = new Beat();
        before = since = SystemClock.uptimeMillis();
        most = 0;
        own.post(step);
    }

    private final Runnable step = this::step;

    private void step() {
        if (look == null) return;
        long now = SystemClock.uptimeMillis();
        try {
            if (look.getWaveForm(wave) == Visualizer.SUCCESS) {
                beat.hear(wave, look.getSamplingRate() / 1000, Math.max(0.005, Math.min(0.2, (now - before) / 1000.0)));
                before = now;
                most = Math.max(most, beat.swing);
                boolean knew = song.feels;
                song.sound(now, beat.swing, voice());
                if (!knew && song.feels) Keep.put(app, "feels", "1");
                if (now - since > 1500) {  // the volume is so low that hardly anything is left of the sound: Android can make it larger
                    if (most < 10 && look.getScalingMode() == Visualizer.SCALING_MODE_AS_PLAYED) look.setScalingMode(Visualizer.SCALING_MODE_NORMALIZED);
                    since = now;
                    most = 0;
                }
                if (wanted && playing && beat.swing > 1 && (beat.beat || now - told > TOLD)) { told = now; app.script(line()); }  // silence, or a phone that keeps the sound to itself: the page then lets the figure sway
            }
        } catch (IllegalStateException e) { still(); return; }
        own.postDelayed(step, Math.max(5, (wanted && playing ? EACH : 150) - (SystemClock.uptimeMillis() - now)));
    }

    private String line() {
        StringBuilder out = new StringBuilder("window.xenioMusic&&window.xenioMusic(").append(String.format(Locale.ROOT, "%.2f", beat.pump)).append(',').append(beat.beat).append(",[");
        for (int i = 0; i < Beat.BANDS; i++) out.append(i > 0 ? "," : "").append(Math.round(beat.bands[i] * 100) / 100.0);
        return out.append("])").toString();
    }

    private void still() {
        own.removeCallbacks(step);
        if (look != null) { try { look.setEnabled(false); } catch (IllegalStateException e) { /* it was gone already */ } look.release(); look = null; }
    }
}
