package local.xenio.app;

import android.annotation.SuppressLint;
import android.graphics.Color;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

/**
 * Your Mac, inside this app: XENIO as it runs there, with its screen live, its approvals and everything that you can tell it to do. Your Mac knows this app by the key that it
 * got when you allowed it there (app/ui/remote.py), kept in this app's own cookies. The page stays open behind XENIO's own for a while, so that going back and forth takes no time.
 */
final class MacView {
    private static final long GIVES_UP = 14_000, LOOKS = 5_000, KEPT = 10 * 60_000;
    private final MainActivity app;
    private final FrameLayout all, box;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final MacBridge bridge;
    private WebView page;
    private OrbView opening;
    private View trouble;
    private String host = "", place = "";
    private boolean shown, ready;
    /** You look at your Mac's page now: what it asks or answers is on it. */
    static volatile boolean seen;
    boolean root = true;  // nothing is open on it: going back leaves it
    private int turn;

    MacView(MainActivity app, FrameLayout all) {
        this.app = app;
        this.all = all;
        box = new FrameLayout(app);
        box.setBackgroundColor(0xff090a0c);
        box.setClickable(true);  // nothing falls through to the page below
        box.setVisibility(View.GONE);
        all.addView(box, new FrameLayout.LayoutParams(-1, -1));
        bridge = new MacBridge(app, this);
    }

    boolean shown() { return shown; }

    /** ``address`` comes from your server or from a sealed note. Only a device of your own private network is ever opened. */
    void open(String address, String to) {
        String name = Words.mac(address, Keep.host(app));
        if (name.isEmpty()) return;
        Keep.put(app, "mac", "https://" + name + "/");
        main.removeCallbacksAndMessages(null);
        place = to.matches("[a-z]{1,20}") ? to : "";
        boolean same = ready && name.equals(host);
        host = name;
        if (!shown) {
            shown = true;
            box.animate().cancel();
            box.setVisibility(View.VISIBLE);
            box.setAlpha(0);
            box.setTranslationY(app.dp(18));
            box.animate().alpha(1).translationY(0).setDuration(200).withEndAction(null).start();
            app.turned(true);
        }
        if (!same) { load(); return; }
        front();
        go();
    }

    private void go() { if (!place.isEmpty()) bridge.tell("go", "place", place); place = ""; }

    @SuppressLint("AddJavascriptInterface")
    private void load() {
        int mine = ++turn;
        ready = false;
        root = true;
        main.removeCallbacksAndMessages(null);
        clear();
        page = app.dark();
        page.addJavascriptInterface(bridge, "XenioApp");
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                if (Words.home(r.getUrl().toString(), Keep.host(app))) { close(); return true; }  // XENIO's own page is right behind this one
                return app.elsewhere(r, host);
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame() && mine == turn) stuck("Your Mac does not answer. Is it awake, with XENIO open?"); }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
                if (r.isForMainFrame() && mine == turn) stuck(e.getStatusCode() == 403 ? "This phone is signed in to Tailscale as somebody else." : e.getStatusCode() == 502 || e.getStatusCode() == 503 ? "XENIO is not open on your Mac." : "Your Mac answered " + e.getStatusCode() + ".");
            }
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { if (shown) load(); else clear(); return true; }  // Android took its memory back
        });
        page.setWebChromeClient(app.chrome(host));
        page.setDownloadListener((url, agent, how, kind, length) -> { if (url.startsWith("https://") && !Words.home(url, host)) app.leave(new android.content.Intent(android.content.Intent.ACTION_VIEW, Uri.parse(url))); });
        box.addView(page, new FrameLayout.LayoutParams(-1, -1));
        opening = new OrbView(app);
        opening.setBackgroundColor(0xff090a0c);
        opening.letter(true);
        opening.setContentDescription("Opening your Mac");
        box.addView(opening, new FrameLayout.LayoutParams(-1, -1));
        page.loadUrl("https://" + host + "/" + (place.isEmpty() ? "" : "#/" + place));
        place = "";
        main.postDelayed(() -> { if (mine == turn && !ready) stuck("Your Mac does not answer. Is it awake, with XENIO open?"); }, GIVES_UP);
    }

    /** Its page stands. */
    void ready() {
        if (ready || trouble != null) return;
        ready = true;
        seen = true;
        go();
        OrbView was = opening;
        opening = null;
        if (was != null) was.animate().alpha(0).setDuration(240).withEndAction(() -> box.removeView(was)).start();
    }

    private void stuck(String why) {
        if (page == null || trouble != null) return;
        turn++;
        ready = false;
        page.stopLoading();
        page.setVisibility(View.GONE);
        if (opening != null) { opening.letter(false); opening.setAlpha(0.45f); }
        trouble = app.sorry(why + " I keep looking for it.", app.button("Back to XENIO", 0xffe9eaee, 0xff111318, v -> close()), app.button("Open Tailscale", 0xff1d2026, Color.WHITE, v -> app.tailscale()));
        box.addView(trouble, new FrameLayout.LayoutParams(-1, -1));
        look();
    }

    /** It opens by itself, as soon as your Mac is there again. */
    private void look() {
        String at = host;
        main.postDelayed(() -> {
            if (trouble == null || !shown || !MainActivity.front) return;
            Net.WORK.execute(() -> {
                boolean there = Net.there(at);
                main.post(() -> { if (trouble == null || !shown) return; if (there) load(); else look(); });
            });
        }, LOOKS);
    }

    /** It is in front of you again. */
    void front() {
        if (!shown) return;
        if (trouble != null || page == null) { load(); return; }
        page.onResume();
        page.setVisibility(View.VISIBLE);
        seen = ready;
        if (ready) { bridge.tell("info"); bridge.tell("back"); bridge.hearing.back(); }
    }

    /** The app is put away. */
    void away() {
        CookieManager.getInstance().flush();  // the key is on the phone, whatever happens to this app
        seen = false;
        if (page == null) return;
        bridge.hearing.away();
        page.onPause();
    }

    /** Back to XENIO's own page. */
    void close() {
        if (!shown) return;
        shown = false;
        main.removeCallbacksAndMessages(null);
        bridge.tell("away");  // it stops talking
        away();
        box.animate().cancel();
        box.animate().alpha(0).translationY(app.dp(18)).setDuration(160).withEndAction(() -> { box.setVisibility(View.GONE); if (page != null) page.setVisibility(View.INVISIBLE); }).start();
        if (trouble != null || !ready) { turn++; main.postDelayed(this::clear, 200); }
        main.postDelayed(this::clear, KEPT);  // then its memory is worth more than its speed
        app.turned(false);
    }

    /** The phone's own way back. False: your Mac is not in front of you. */
    boolean back() {
        if (!shown) return false;
        if (root || trouble != null || page == null || !page.canGoBack()) close(); else page.goBack();
        return true;
    }

    private void clear() {
        if (page != null) { bridge.hearing.away(); box.removeView(page); page.destroy(); page = null; }
        if (opening != null) { box.removeView(opening); opening = null; }
        if (trouble != null) { box.removeView(trouble); trouble = null; }
        ready = false;
    }

    void end() { main.removeCallbacksAndMessages(null); turn++; clear(); all.removeView(box); }

    void script(String script) { app.runOnUiThread(() -> { if (page != null && !script.isEmpty() && !app.isDestroyed()) page.evaluateJavascript(script, null); }); }
}
