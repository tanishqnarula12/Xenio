package local.xenio.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import java.io.File;

/** Listens until you have said something and stopped. Small sound (3 KB a second), because you may be on mobile data. All on the main thread. */
final class Ears {
    interface Heard {
        void level(float how);
        /** null: nothing was said. */
        void done(File sound);
    }

    private static final int STEP = 80, LONGEST = 300_000;
    static final int NOBODY = 9000;
    private final Context app;
    private final Handler main = new Handler(Looper.getMainLooper());
    private MediaRecorder tape;
    private File file;
    private Heard to;
    private AudioFocusRequest hold;
    private final Words.Hush hush = new Words.Hush();

    Ears(Context c) { app = c.getApplicationContext(); }

    /** Everything else on the phone is silent until this is given back. */
    static AudioFocusRequest quiet(Context c) {
        AudioFocusRequest hold = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE).setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).build();
        c.getSystemService(AudioManager.class).requestAudioFocus(hold);
        return hold;
    }

    /** False when the microphone cannot be had. ``nobody``: milliseconds without a word after which it gives up. ``calm``: you think about this answer, so it waits longer when you pause. Music waits meanwhile: a singer's words are not yours. */
    boolean listen(int nobody, boolean calm, Heard to) {
        stop();
        file = new File(app.getCacheDir(), "heard.m4a");
        hold = quiet(app);
        try {
            tape = Build.VERSION.SDK_INT >= 31 ? new MediaRecorder(app) : new MediaRecorder();
            tape.setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION);
            tape.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            tape.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            tape.setAudioChannels(1);
            tape.setAudioSamplingRate(16000);
            tape.setAudioEncodingBitRate(24000);
            tape.setOutputFile(file.getPath());
            tape.prepare();
            tape.start();
        } catch (Exception e) {
            Log.w("XENIO", "cannot listen: " + e.getClass().getSimpleName());
            free();
            return false;
        }
        this.to = to;
        hush.begin(calm ? Words.Hush.CALM : 0);
        long from = SystemClock.elapsedRealtime();
        main.postDelayed(new Runnable() {
            @Override public void run() {
                if (tape == null) return;
                int loud;
                try { loud = tape.getMaxAmplitude(); } catch (RuntimeException e) { end(false); return; }
                long at = SystemClock.elapsedRealtime() - from;
                boolean over = hush.over(loud, at);
                to.level(Math.min(1f, loud / 9000f));
                if (over || at > LONGEST) end(true);
                else if (!hush.spoke() && at > nobody) end(false);
                else main.postDelayed(this, STEP);
            }
        }, STEP);
        return true;
    }

    /** You touched "done": what was said until now counts. */
    void enough() { if (tape != null) end(true); }

    private void end(boolean said) {
        Heard h = to;
        boolean kept = close();
        if (h != null) h.done(said && kept ? file : null);
    }

    private boolean close() {
        main.removeCallbacksAndMessages(null);
        to = null;
        boolean kept = tape != null;
        try { if (tape != null) tape.stop(); } catch (RuntimeException e) { kept = false; }  // not one full sound yet
        free();
        return kept;
    }

    /** True when it was listening. */
    boolean stop() { boolean was = tape != null; close(); return was; }

    private void free() {
        if (tape != null) { tape.release(); tape = null; }
        if (hold != null) { app.getSystemService(AudioManager.class).abandonAudioFocusRequest(hold); hold = null; }
    }
}
