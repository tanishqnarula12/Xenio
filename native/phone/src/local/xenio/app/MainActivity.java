package local.xenio.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.function.Consumer;
import org.json.JSONException;
import org.json.JSONObject;

/** The page of XENIO on your own server, full screen, with the phone's voice, microphone and notifications. */
public final class MainActivity extends Activity {
    private static final int DARK = 0xff090a0c, MIC = 1, FIRST = 2, FILE = 3, EARS = 4;
    private static final long GIVES_UP = 14_000;
    static volatile boolean front;
    private final Handler main = new Handler(Looper.getMainLooper());
    private FrameLayout all;
    private WebView page;
    private OrbView opening;
    private View trouble;
    private PermissionRequest asking;
    private ValueCallback<Uri[]> picking;
    private String place = "";
    private boolean ready, failed;
    private long born;
    private Tune tune;
    private Bridge bridge;
    private MacView mac;
    private Consumer<Boolean> mayHear;

    @Override protected void onCreate(Bundle kept) {
        super.onCreate(kept);
        Notes.channels(this);
        Voice.of(this);
        if (!Sound.busy()) Sound.down(this);
        tune = new Tune(this);
        all = new FrameLayout(this);
        all.setBackgroundColor(DARK);
        setContentView(all);
        mac = new MacView(this, all);
        came(getIntent());
        load();
        Context c = getApplicationContext();
        Net.WORK.execute(() -> Push.join(c, false));
        Glance.plan(this);
        Net.WORK.execute(() -> Mouth.look(c));
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        came(intent);
        if (ready) go(); else if (failed) load();
    }

    private static final Set<String> HERE = new LinkedHashSet<>(Arrays.asList("talk", "menu", "today", "reminders", "plan", "mail", "interviews", "messages", "said", "chats", "app"));

    /** From a notification, a widget or a shortcut: where to. What only your Mac has opens on its own page, here in the app. */
    private void came(Intent intent) {
        String to = intent.getStringExtra("place"), at = intent.getStringExtra("mac");
        place = to == null ? "" : to;
        intent.removeExtra("place");
        if (place.isEmpty()) return;
        if (HERE.contains(place)) { mac.close(); return; }
        mac(at == null || at.isEmpty() ? Keep.text(this, "mac") : at, place);
        place = "";
    }

    void mac(String address, String to) { mac.open(address, to.equals("mac") ? "" : to.equals("inbox") ? "approvals" : to); }

    boolean onMac() { return mac != null && mac.shown(); }

    /** You are on your Mac's page now, or back on XENIO's own: only one of the two listens, speaks and draws. */
    void turned(boolean toMac) {
        if (page == null || bridge == null) return;
        if (toMac) { bridge.away(); bridge.hush(); page.onPause(); page.setVisibility(View.INVISIBLE); return; }
        if (!failed) page.setVisibility(View.VISIBLE);
        if (!front) return;
        page.onResume();
        tell("back");
        bridge.back();
    }

    private void go() { if (!place.isEmpty()) tell("go", "place", place); place = ""; }

    // ---- the page ----

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    private void load() {
        ready = failed = false;
        born = SystemClock.uptimeMillis();
        if (page != null) { all.removeView(page); page.destroy(); }
        if (trouble != null) { all.removeView(trouble); trouble = null; }
        if (opening != null) all.removeView(opening);
        page = dark();
        if (bridge != null) bridge.away();
        bridge = new Bridge(this);
        page.addJavascriptInterface(bridge, "XenioApp");
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return elsewhere(r, Keep.host(MainActivity.this)); }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) stuck("Your server cannot be reached. Is Tailscale on, on this phone?"); }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) { if (r.isForMainFrame()) stuck(e.getStatusCode() == 403 ? "This phone is signed in to Tailscale as somebody else." : "Your server answered " + e.getStatusCode() + "."); }
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { load(); return true; }  // Android took its memory back
        });
        page.setWebChromeClient(chrome(Keep.host(this)));
        page.setDownloadListener((url, agent, how, kind, length) -> leave(new Intent(Intent.ACTION_VIEW, Uri.parse(url))));
        all.addView(page, 0, new FrameLayout.LayoutParams(-1, -1));  // your Mac's page, when it is open, stays above it
        if (onMac()) { page.onPause(); page.setVisibility(View.INVISIBLE); }
        opening = new OrbView(this);
        opening.setBackgroundColor(DARK);
        opening.letter(true);
        opening.setContentDescription("XENIO is opening");
        all.addView(opening, 1, new FrameLayout.LayoutParams(-1, -1));
        page.loadUrl("https://" + Keep.host(this) + "/");
        main.removeCallbacksAndMessages(null);
        main.postDelayed(() -> { if (!ready) stuck("Your server does not answer. Is Tailscale on, on this phone?"); }, GIVES_UP);
    }

    /** An empty page, set up as both of them need it: yours only, nothing of this phone's files, sound without a touch. */
    @SuppressLint("SetJavaScriptEnabled")
    WebView dark() {
        WebView v = new WebView(this);
        v.setBackgroundColor(DARK);
        v.setOverScrollMode(View.OVER_SCROLL_NEVER);
        v.setVerticalScrollBarEnabled(false);
        WebSettings s = v.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setTextZoom(Math.round(100 * Math.max(0.9f, Math.min(1.3f, getResources().getConfiguration().fontScale))));  // your phone's own text size
        return v;
    }

    /** A page stays on its own address. A link that you touch opens in the browser. */
    boolean elsewhere(WebResourceRequest r, String host) {
        if (Words.home(r.getUrl().toString(), host)) return false;
        if (r.isForMainFrame() && r.hasGesture() && Arrays.asList("https", "mailto", "tel").contains(String.valueOf(r.getUrl().getScheme()))) leave(new Intent(Intent.ACTION_VIEW, r.getUrl()));
        return true;
    }

    /** What a page may ask the phone for: a file that you pick, and the microphone. */
    WebChromeClient chrome(String host) {
        return new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> to, FileChooserParams how) {
                if (picking != null) picking.onReceiveValue(null);
                picking = to;
                Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                String[] kinds = kinds(how.getAcceptTypes());
                if (kinds.length > 0) pick.putExtra(Intent.EXTRA_MIME_TYPES, kinds);
                try { startActivityForResult(pick, FILE); return true; } catch (ActivityNotFoundException e) { picking = null; return false; }
            }
            @Override public void onPermissionRequest(PermissionRequest r) {
                boolean mine = Words.home(r.getOrigin().toString(), host) && r.getResources().length == 1 && r.getResources()[0].equals(PermissionRequest.RESOURCE_AUDIO_CAPTURE);
                if (!mine) { r.deny(); return; }
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) { r.grant(r.getResources()); return; }
                asking = r;
                requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, MIC);
            }
        };
    }

    void ready() {
        if (ready || failed) return;
        ready = true;
        long show = Keep.at(this).getBoolean("met", false) ? 250 : 1100;  // the whole show once; after that you want to get in
        long wait = Math.max(0, show - (SystemClock.uptimeMillis() - born));
        if (!place.isEmpty()) wait = 0;  // you came for something: no show first
        OrbView was = opening;
        main.postDelayed(() -> {
            go();
            if (was == null) return;
            was.letter(false);
            was.animate().alpha(0).setStartDelay(120).setDuration(380).withEndAction(() -> { all.removeView(was); if (opening == was) opening = null; firstTime(); }).start();
        }, wait);
    }

    private void firstTime() {
        if (Keep.at(this).getBoolean("met", false)) return;
        Keep.at(this).edit().putBoolean("met", true).apply();
        tell("go", "place", "app");  // what it would like to be allowed, and why. The microphone is asked for when you first talk
    }

    /** ".pdf,application/pdf" as Android wants to hear it. */
    private static String[] kinds(String[] accept) {
        Set<String> out = new LinkedHashSet<>();
        for (String some : accept) for (String one : some.split(",")) {
            one = one.trim().toLowerCase();
            String kind = one.startsWith(".") ? MimeTypeMap.getSingleton().getMimeTypeFromExtension(one.substring(1)) : one;
            if (kind != null && kind.contains("/")) out.add(kind);
            if (one.equals(".csv")) { out.add("text/csv"); out.add("text/comma-separated-values"); }
        }
        return out.toArray(new String[0]);
    }

    @Override protected void onActivityResult(int code, int how, Intent said) {
        super.onActivityResult(code, how, said);
        if (code != FILE || picking == null) return;
        picking.onReceiveValue(how == RESULT_OK && said != null && said.getData() != null ? new Uri[]{said.getData()} : null);
        picking = null;
    }

    /** Whether it may hear you. Android asks you the first time. */
    void microphone(Consumer<Boolean> then) {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) { then.accept(true); return; }
        mayHear = then;
        requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, EARS);
    }

    void permissions(String... which) { Keep.at(this).edit().putBoolean("asked", true).apply(); requestPermissions(which, FIRST); }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] said) {
        if (code == MIC && asking != null) {
            if (said.length > 0 && said[0] == PackageManager.PERMISSION_GRANTED) asking.grant(asking.getResources()); else asking.deny();
            asking = null;
        }
        if (code == EARS && mayHear != null) {
            Consumer<Boolean> then = mayHear;
            mayHear = null;
            then.accept(said.length > 0 && said[0] == PackageManager.PERMISSION_GRANTED);
        }
        tell("info");
        if (onMac()) mac.front(); else if (bridge != null) bridge.back();
        EarService.look(this);
    }

    /** To the page: what happened, as {"t": what, ...}. */
    void tell(String what, Object... more) { script(said(what, more)); }

    static String said(String what, Object... more) {
        JSONObject said = new JSONObject();
        try {
            said.put("t", what);
            for (int i = 0; i + 1 < more.length; i += 2) said.put((String) more[i], more[i + 1]);
        } catch (JSONException e) { return ""; }
        return "window.xenioApp&&window.xenioApp(" + said.toString().replace("\u2028", "").replace("\u2029", "") + ")";
    }

    void script(String script) { runOnUiThread(() -> { if (page != null && !isDestroyed()) page.evaluateJavascript(script, null); }); }

    Tune tune() { return tune; }

    void trySoon(boolean call) {
        Context c = getApplicationContext();
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            try {
                String hello = "Hello sir! ";
                JSONObject note = new JSONObject().put("title", call ? "This is how I call you" : "This is how I tell you something").put("say", hello + (call ? "It's XENIO. When something cannot wait, I ring like this. You pick up, I say what it is, and we talk. Try it: ask me how your day looks."
                                : "It's XENIO. Your mail, your reminders, and your briefing at nine every morning: I tell you, also while your phone is locked.")).put("tag", "test").put("page", "today").put("n", 0)
                        .put("body", call ? "When something cannot wait, I ring like this. You pick up, I say what it is, and you answer me." : "You hear me also while your phone is locked.");
                if (call && Calls.ring(c, note)) return;
                Notes.show(c, note, false);
                if (SpeakService.may(c, true)) SpeakService.say(c, Notes.words(note));
            } catch (JSONException e) { /* cannot be */ }
        }, 5000);
    }

    void leave(Intent to) {
        try { startActivity(to.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (ActivityNotFoundException | SecurityException e) { /* this phone has no such page */ }
    }

    // ---- when it cannot be reached ----

    private void stuck(String why) {
        if (failed) return;
        failed = true;
        ready = false;
        page.stopLoading();
        page.setVisibility(View.GONE);
        if (opening != null) { opening.letter(false); opening.level(0); opening.setAlpha(0.5f); }
        trouble = sorry(why, button("Open Tailscale", 0xffe9eaee, 0xff111318, v -> tailscale()), button("Try again", 0xff1d2026, Color.WHITE, v -> load()));
        all.addView(trouble, all.indexOfChild(page) + 1, new FrameLayout.LayoutParams(-1, -1));
    }

    void tailscale() {
        Intent t = getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
        leave(t != null ? t : new Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn")));
    }

    /** Why it does not work, and what you can do about it. */
    LinearLayout sorry(String why, Button... does) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER_HORIZONTAL | Gravity.BOTTOM);
        box.setPadding(dp(28), 0, dp(28), dp(48));
        TextView words = new TextView(this);
        words.setText(why);
        words.setTextSize(18);
        words.setTextColor(0xffe4e6eb);
        words.setGravity(Gravity.CENTER);
        words.setPadding(0, 0, 0, dp(24));
        box.addView(words);
        for (Button b : does) box.addView(b);
        return box;
    }

    Button button(String label, int back, int ink, View.OnClickListener does) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTextColor(ink);
        b.setStateListAnimator(null);
        GradientDrawable round = new GradientDrawable();
        round.setCornerRadius(dp(16));
        round.setColor(back);
        b.setBackground(round);
        b.setOnClickListener(does);
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52));
        at.topMargin = dp(10);
        b.setLayoutParams(at);
        return b;
    }

    int dp(float n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    // ---- coming and going ----

    @Override protected void onStart() {
        super.onStart();
        front = true;
        tune.front(true);
        if (failed) load();  // you may have switched Tailscale on meanwhile
        else tell("info");
        if (onMac()) mac.front(); else { page.onResume(); if (!failed) { tell("back"); bridge.back(); } }
        EarService.look(this);
    }

    @Override protected void onStop() {
        super.onStop();
        if (bridge != null) bridge.away();
        front = false;
        tune.front(false);
        Voice.of(this).hush();
        page.onPause();
        mac.away();
        EarService.look(this);
        Glance.soon(this);
    }

    @Override public void onBackPressed() { if (mac.back()) return; if (!failed && page.canGoBack()) page.goBack(); else moveTaskToBack(true); }

    @Override protected void onDestroy() {
        super.onDestroy();
        main.removeCallbacksAndMessages(null);
        tune.end();
        mac.end();
        page.destroy();
    }
}
