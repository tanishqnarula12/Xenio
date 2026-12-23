package local.xenio.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/** The phone's own voice: it needs no internet. One for the whole app, so that it is awake when it is needed. All on the main thread. */
final class Voice {
    interface Ear {
        default void starts() { }
        default void word(int at) { }
        void ends(boolean said);
    }

    private static Voice one;
    private final Context app;
    private final TextToSpeech speech;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, Ear> ears = new ConcurrentHashMap<>();
    private List<Runnable> waiting = new ArrayList<>();
    private boolean ready, dumb, looked;
    private android.speech.tts.Voice near;
    private int n;

    static Voice of(Context c) {
        if (one == null || one.dumb) one = new Voice(c.getApplicationContext());
        return one;
    }

    static boolean busy() { Voice v = one; return v != null && !v.ears.isEmpty(); }

    private Voice(Context c) {
        app = c;
        speech = new TextToSpeech(c, status -> main.post(() -> {
            ready = status == TextToSpeech.SUCCESS;
            dumb = !ready;
            List<Runnable> all = waiting;
            waiting = new ArrayList<>();
            for (Runnable r : all) r.run();
        }));
        speech.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { main.post(() -> { Ear e = ears.get(id); if (e != null) e.starts(); }); }
            @Override public void onRangeStart(String id, int from, int to, int frame) { main.post(() -> { Ear e = ears.get(id); if (e != null) e.word(from); }); }
            @Override public void onDone(String id) { over(id, true); }
            @Override public void onError(String id) { over(id, false); }
            @Override public void onStop(String id, boolean interrupted) { over(id, false); }
        });
    }

    private void over(String id, boolean said) { main.post(() -> { Ear e = ears.remove(id); if (e != null) e.ends(said); }); }

    private void soon(Runnable r) { if (ready || dumb) r.run(); else waiting.add(r); }

    boolean has(String lang) { return ready && speech.isLanguageAvailable(Locale.forLanguageTag(lang)) >= TextToSpeech.LANG_AVAILABLE; }

    private String begin(String text, String lang, float rate, Ear ear) {
        Locale wanted = Locale.forLanguageTag(lang.isEmpty() ? Words.hindi(text) ? "hi-IN" : "en-US" : lang);
        android.speech.tts.Voice near = wanted.getLanguage().equals("en") ? near() : null;
        if (near == null || speech.setVoice(near) != TextToSpeech.SUCCESS)
            if (speech.setLanguage(wanted) < TextToSpeech.LANG_AVAILABLE) speech.setLanguage(Words.hindi(text) ? new Locale("hi") : Locale.US);
        speech.setSpeechRate(rate);
        String id = "x" + ++n;
        ears.put(id, ear);
        return id;
    }

    /** XENIO's voice is an American woman's: Google's voices that sound most like it, those that need no internet. null: what the phone has. */
    private android.speech.tts.Voice near() {
        if (looked) return near;
        looked = true;
        try {
            for (String name : new String[]{"en-us-x-tpf-local", "en-us-x-sfg-local", "en-us-x-iob-local", "en-us-x-iog-local", "en-us-x-tpc-local"})
                for (android.speech.tts.Voice v : speech.getVoices()) if (near == null && v.getName().equals(name) && !v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED)) near = v;
        } catch (RuntimeException e) { near = null; }  // some phones' voices cannot be listed
        return near;
    }

    /** Android ended the voice's own app meanwhile: a new one is made, and says it. */
    private void lost() {
        dumb = true;
        ready = false;
        List<Ear> all = new ArrayList<>(ears.values());
        ears.clear();
        speech.shutdown();
        for (Ear e : all) e.ends(false);
    }

    /** Says it now, over the speaker or your earphones. */
    void say(String text, String lang, float rate, float volume, Ear ear) { say(text, lang, rate, volume, ear, true); }

    private void say(String text, String lang, float rate, float volume, Ear ear, boolean again) {
        soon(() -> {
            if (dumb) { ear.ends(false); return; }
            String id = begin(text, lang, rate, ear);
            speech.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            Bundle how = new Bundle();
            how.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, volume);
            if (speech.speak(text, TextToSpeech.QUEUE_ADD, how, id) == TextToSpeech.SUCCESS) return;
            ears.remove(id);
            lost();
            if (again) of(app).say(text, lang, rate, volume, ear, false); else ear.ends(false);
        });
    }

    /** Into a file, which this app then plays itself: Android keeps the sound of others quiet while the phone is locked. */
    void write(String text, File into, Ear ear) { write(text, into, ear, true); }

    private void write(String text, File into, Ear ear, boolean again) {
        soon(() -> {
            if (dumb) { ear.ends(false); return; }
            String id = begin(text, "", 1f, ear);
            if (speech.synthesizeToFile(text, new Bundle(), into, id) == TextToSpeech.SUCCESS) return;
            ears.remove(id);
            lost();
            if (again) of(app).write(text, into, ear, false); else ear.ends(false);
        });
    }

    void hush() {
        waiting.clear();
        speech.stop();
        List<Ear> all = new ArrayList<>(ears.values());
        ears.clear();
        for (Ear e : all) e.ends(false);
    }
}
