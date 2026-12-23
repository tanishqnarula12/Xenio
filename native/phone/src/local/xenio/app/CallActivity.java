package local.xenio.app;

import android.Manifest;
import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.media.AudioManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.io.IOException;
import java.lang.ref.WeakReference;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The call itself, also over a locked phone. You hear what it is about; then you two talk until one of you hangs up: XENIO listens, does it, answers and listens again.
 * To answer it you unlock the phone, so nobody else can give it orders.
 */
public final class CallActivity extends Activity {
    private static final DecelerateInterpolator OUT = new DecelerateInterpolator(2.2f);
    private static final Pattern LOOKS = Pattern.compile("^(look_|find_|read_|search_|weather|outreach)");
    static boolean open;
    private static WeakReference<CallActivity> shown = new WeakReference<>(null);
    private final Handler main = new Handler(Looper.getMainLooper());
    private JSONObject note = new JSONObject();
    private CallOrb orb;
    private TextView state, words;
    private LinearLayout keys;
    private boolean picked, over, leaves;
    private JSONObject ask;
    private Sound voice;
    private Ears ears;
    private int turn, missed;

    static void gone() { CallActivity a = shown.get(); if (a != null && !a.picked) a.finish(); }

    @Override protected void onCreate(Bundle kept) {
        super.onCreate(kept);
        voice = new Sound(this, true, false);
        ears = new Ears(this);
        setShowWhenLocked(true);
        setTurnScreenOn(true);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setVolumeControlStream(android.media.AudioManager.STREAM_RING);
        open = true;
        shown = new WeakReference<>(this);
        FrameLayout all = new FrameLayout(this);
        all.setBackgroundColor(0xff090a0c);
        orb = new CallOrb(this);
        orb.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        all.addView(orb, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.VERTICAL);
        top.setGravity(Gravity.CENTER_HORIZONTAL);
        top.setPadding(dp(28), dp(56), dp(28), 0);
        state = text(15, 0xff9fd0ff);
        state.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        TextView name = text(34, Color.WHITE);
        name.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        name.setText("XENIO");
        words = text(18, 0xffc9ccd4);
        words.setMaxLines(6);
        words.setPadding(0, dp(12), 0, 0);
        top.addView(state);
        top.addView(name);
        top.addView(words);
        all.addView(top, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
        keys = new LinearLayout(this);
        keys.setGravity(Gravity.CENTER);
        keys.setPadding(dp(24), 0, dp(24), dp(56));
        all.addView(keys, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        setContentView(all);
        arrive(top, -14, 0);
        begin(getIntent());
        arrive(keys, 22, 70);
    }

    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); begin(intent); }

    private void begin(Intent intent) {
        if (picked && !"answer".equals(intent.getAction())) return;
        try { note = new JSONObject(String.valueOf(intent.getStringExtra("note"))); } catch (JSONException e) { finish(); return; }
        if ("answer".equals(intent.getAction())) { answer(); return; }
        state.setText("is calling you");
        words.setText(note.optString("title"));
        breathe();
        row(key(R.drawable.hang, 0xffe5484d, "Decline", v -> decline()), key(R.drawable.call, 0xff30a46c, "Answer", v -> answer()));
        main.postDelayed(() -> { if (!picked) finish(); }, 46_000);  // the ringing has ended, and the note says that you missed it
    }

    /** Comes in once, as one movement with the lights that gather. Its buttons work from the first moment. */
    private void arrive(View v, float from, long after) {
        if (!ValueAnimator.areAnimatorsEnabled()) return;
        v.setAlpha(0);
        v.setTranslationY(dp(from));
        v.animate().alpha(1).translationY(0).setStartDelay(after).setDuration(340).setInterpolator(OUT).start();
    }

    /** Other words in the same place: the old ones are gone at once, the new ones come up softly. */
    private void says(String text) {
        words.setText(text);
        words.setAlpha(0);
        words.animate().alpha(1).setDuration(180).setInterpolator(OUT).start();
    }

    /** The figure moves with the ringing. */
    private void breathe() {
        if (picked || over) return;
        orb.pulse();
        main.postDelayed(() -> { if (!picked) orb.pulse(); }, 260);
        main.postDelayed(this::breathe, 1700);
    }

    private void decline() { sendBroadcast(new Intent(this, Calls.class).setAction("decline").putExtra("note", note.toString())); finish(); }

    private void answer() {
        if (picked) return;
        picked = true;
        Calls.quiet(this);
        setVolumeControlStream(Sound.how(getSystemService(AudioManager.class), true).getVolumeControlStream());  // the keys at the side change what you hear
        orb.pulse();
        orb.state(Shape.THINKING);
        state.setText("One moment");
        row(key(R.drawable.hang, 0xffe5484d, "Hang up", v -> finish()));
        int mine = ++turn, n = note.optInt("n");
        String own = "Hi sir, it's XENIO. " + Notes.words(note);
        if (n == 0) { speak(Notes.words(note)); return; }  // a try, on this phone alone
        main.postDelayed(() -> { if (mine == turn && !over) speak(own); }, 5000);  // nobody waits longer for a slow line
        Net.WORK.execute(() -> {
            JSONObject last = null;
            try { last = last(Net.ask(this, "/api/talk/call", new JSONObject().put("n", n))); } catch (Exception e) { /* without the server you still hear what it is about */ }
            JSONObject said = last;
            main.post(() -> { if (mine == turn && !over) if (said == null) speak(own); else hear(said, false); });
        });
    }

    /** What XENIO said last, or null. */
    private static JSONObject last(JSONObject state) {
        JSONArray all = state.optJSONArray("messages");
        JSONObject m = all == null || all.length() == 0 ? null : all.optJSONObject(all.length() - 1);
        return m != null && "xenio".equals(m.optString("who")) && !m.optString("text").isEmpty() ? m : null;
    }

    /** XENIO's answer, and the question in it when there is one: you say yes, or touch it. */
    private void hear(JSONObject said, boolean bye) {
        ask = said.optJSONObject("ask");
        leaves = bye;
        missed = 0;
        speak(said.optString("text"));
    }

    private void speak(String text) {
        int mine = ++turn;
        ears.stop();
        state.setText("One moment");
        orb.level(0);
        says(text);
        keys(key(R.drawable.mic, 0xff2b2f38, "Answer now", v -> talk()));
        voice.say(text, 9_000, new Voice.Ear() {
            @Override public void starts() { if (mine != turn) return; state.setText("Speaking"); orb.state(Shape.SPEAKING); follow(mine); }
            @Override public void ends(boolean said) {
                if (mine != turn || over) return;
                orb.level(0);
                orb.state(Shape.IDLE);
                if (leaves) { orb.state(Shape.DONE); state.setText("Hanging up"); main.postDelayed(() -> { if (mine == turn) finish(); }, 700); return; }
                if (!said) state.setText("This phone has no voice: read it here");
                main.postDelayed(() -> { if (mine == turn && !over) talk(); }, said ? 120 : 3500);  // its last word is not taken for yours
            }
        });
    }

    /** The orb moves with XENIO's own voice, as you hear it. */
    private void follow(int mine) {
        if (mine != turn || over) return;
        orb.level(voice.level());
        main.postDelayed(() -> follow(mine), 25);
    }

    /** Hang up on the left, always. Then what you can do now, and a yes and a no when XENIO asked for one. */
    private void keys(View... now) {
        List<View> all = new ArrayList<>();
        all.add(key(R.drawable.hang, 0xffe5484d, "Hang up", v -> finish()));
        all.addAll(Arrays.asList(now));
        if (ask != null) all.add(key(R.drawable.yes, 0xff30a46c, ask.optString("yes", "Yes"), v -> yes()));
        row(all.toArray(new View[0]));
    }

    /** Your turn. Before the phone knows that it is you, XENIO takes no orders: whoever picks it up could give them. */
    private void talk() {
        turn++;
        voice.stop();
        orb.level(0);
        orb.state(Shape.IDLE);
        KeyguardManager lock = getSystemService(KeyguardManager.class);
        if (!lock.isKeyguardLocked()) { listen(); return; }
        state.setText("Unlock to answer me");
        keys(key(R.drawable.mic, 0xff30a46c, "Unlock and talk", v -> talk()));
        rest(25_000);  // XENIO said what it had to say: a phone in your pocket does not stay on the line
        lock.requestDismissKeyguard(this, new KeyguardManager.KeyguardDismissCallback() { @Override public void onDismissSucceeded() { listen(); } });
    }

    private void listen() {
        if (over) return;
        int mine = ++turn;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            state.setText("Allow the microphone, so that I hear you");
            keys(key(R.drawable.mic, 0xff30a46c, "Allow", v -> listen()));
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 7);
            return;
        }
        boolean on = ears.listen(new Ears.Heard() {
            @Override public void level(float how) { if (mine == turn) orb.level(how); }
            @Override public void done(File sound) { if (mine != turn || over) return; orb.level(0); if (sound == null) quiet(); else think(sound); }
        });
        if (!on) { waits("The microphone is busy"); return; }
        state.setText("Listening");
        orb.state(Shape.LISTENING);
        orb.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
        keys(key(R.drawable.mic, 0xff3b82c4, "Done", v -> ears.enough()));
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] got) {
        if (code != 7 || over) return;
        if (got.length > 0 && got[0] == PackageManager.PERMISSION_GRANTED) listen(); else waits("Without the microphone I cannot hear you");
    }

    /** You said nothing: XENIO asks whether it may hang up, and when there is still no word it says goodbye and does. */
    private void quiet() {
        int mine = ++turn;
        state.setText("One moment");
        orb.state(Shape.THINKING);
        keys();
        Net.WORK.execute(() -> {
            JSONObject got = null;
            try { got = Net.ask(this, "/api/talk/quiet", new JSONObject()); } catch (IOException e) { /* then it waits for you, and ends by itself */ }
            JSONObject all = got, said = got == null ? null : last(got);
            main.post(() -> { if (mine != turn || over) return; if (said == null) waits("Touch the microphone to talk"); else hear(said, all.optBoolean("bye")); });
        });
    }

    /** Nobody speaks: the call stays a minute, then it is over. */
    private void waits(String why) {
        turn++;
        orb.level(0);
        orb.state(Shape.IDLE);
        state.setText(why);
        keys(key(R.drawable.mic, 0xff30a46c, "Talk", v -> talk()));
        rest();
    }

    private void rest() { rest(60_000); }

    private void rest(long after) { int mine = turn; main.postDelayed(() -> { if (mine == turn) finish(); }, after); }

    private void think(File sound) {
        int mine = ++turn;
        state.setText("One moment");
        orb.state(Shape.THINKING);
        keys();
        String key = UUID.randomUUID().toString().replace("-", "").substring(0, 24);
        Net.WORK.execute(() -> {
            JSONObject end = null;
            String why = "";
            try {
                end = Net.talk(this, Files.readAllBytes(sound.toPath()), key, what -> main.post(() -> {
                    if (mine != turn || over) return;
                    if (!what.optString("heard").isEmpty()) says("“" + what.optString("heard") + "”");
                    if (!what.optString("doing").isEmpty()) { state.setText(what.optString("doing")); orb.state(LOOKS.matcher(what.optString("tool")).find() ? Shape.SEARCHING : Shape.THINKING); }
                }));
            } catch (Net.Said e) { why = e.getMessage(); } catch (IOException e) { why = "I cannot reach your server. Try again"; }
            JSONObject got = end;
            String no = why;
            main.post(() -> {
                if (mine != turn || over) return;
                if (got == null) { waits(no); return; }
                JSONObject said = last(got);
                if (got.optString("unheard").startsWith("I heard nothing")) { quiet(); return; }
                if (got.optString("unheard").startsWith("I could not hear") && ++missed <= 2) { speak("Sorry sir, I missed that. Say it once more."); return; }  // said, and it listens again: nobody reads with the phone at the ear
                if (!got.optString("unheard").isEmpty() || said == null) waits(got.optString("unheard", "Say it once more")); else hear(said, got.optBoolean("bye"));
            });
        });
    }

    /** Your touch on what XENIO asked, instead of saying yes. */
    private void yes() {
        KeyguardManager lock = getSystemService(KeyguardManager.class);
        if (lock.isKeyguardLocked()) {
            lock.requestDismissKeyguard(this, new KeyguardManager.KeyguardDismissCallback() { @Override public void onDismissSucceeded() { yes(); } });
            return;
        }
        if (ask == null || over) return;
        String id = ask.optString("id");
        ask = null;
        int mine = ++turn;
        voice.stop();
        ears.stop();
        orb.level(0);
        orb.state(Shape.DONE);
        state.setText("One moment");
        keys();
        Net.WORK.execute(() -> {
            JSONObject last = null;
            String why = "I cannot reach your server. Look in the app whether it was done";
            try { last = last(Net.ask(this, "/api/talk/answer", new JSONObject().put("id", id).put("yes", true).put("call", true))); } catch (Net.Said e) { why = e.getMessage(); } catch (IOException | JSONException e) { /* said below */ }
            JSONObject said = last;
            String no = why;
            main.post(() -> { if (mine != turn || over) return; if (said == null) waits(no); else hear(said, false); });
        });
    }

    @Override protected void onResume() { super.onResume(); orb.onResume(); }
    @Override protected void onPause() { super.onPause(); orb.onPause(); }

    @Override protected void onStop() {
        super.onStop();
        if (ears.stop()) waits("Touch the microphone to talk");  // you left: nobody listens behind your back
    }

    @Override public void onBackPressed() { if (picked) finish(); /* a call is declined with its button, not by accident */ }

    @Override protected void onDestroy() {
        super.onDestroy();
        over = true;
        open = false;
        main.removeCallbacksAndMessages(null);
        voice.stop();
        ears.stop();
    }

    // ---- small things ----

    private int dp(float n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private TextView text(int size, int color) {
        TextView v = new TextView(this);
        v.setTextSize(size);
        v.setTextColor(color);
        v.setGravity(Gravity.CENTER);
        return v;
    }

    private void row(View... all) {
        keys.removeAllViews();
        for (View v : all) {
            keys.addView(v, new LinearLayout.LayoutParams(0, -2, 1));
            v.setAlpha(0);
            v.animate().alpha(1).setDuration(160).setInterpolator(OUT).start();
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    private View key(int icon, int color, String label, View.OnClickListener does) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER_HORIZONTAL);
        ImageButton b = new ImageButton(this);
        GradientDrawable round = new GradientDrawable();
        round.setShape(GradientDrawable.OVAL);
        round.setColor(color);
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x40ffffff), round, null));
        b.setImageResource(icon);
        b.setContentDescription(label);
        b.setOnClickListener(does);
        b.setOnTouchListener((v, e) -> {  // it answers when your finger lands, not when it leaves
            int what = e.getActionMasked();
            if (what == MotionEvent.ACTION_DOWN) {
                v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
                v.animate().scaleX(0.93f).scaleY(0.93f).setDuration(90).setInterpolator(OUT).start();
            } else if (what == MotionEvent.ACTION_UP || what == MotionEvent.ACTION_CANCEL) v.animate().scaleX(1).scaleY(1).setDuration(200).setInterpolator(OUT).start();
            return false;
        });
        box.addView(b, new LinearLayout.LayoutParams(dp(74), dp(74)));
        TextView t = text(14, 0xffc9ccd4);
        t.setText(label);
        t.setPadding(0, dp(10), 0, 0);
        t.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        box.addView(t);
        return box;
    }
}
