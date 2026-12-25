package local.xenio.app;

import android.Manifest;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import java.util.Arrays;
import org.json.JSONException;
import org.json.JSONObject;

/** What XENIO's page may ask of the phone (ui/src/cloud/app.ts). Only the page of your own server is ever opened in here. */
final class Bridge {
    private final MainActivity app;

    private final Sound sound;
    private final Hearing hearing;
    private long read;  // when the phone's own voice last said something

    Bridge(MainActivity app) { this.app = app; sound = new Sound(app, true, true); hearing = new Hearing(app, app::tell, () -> MainActivity.front && !app.onMac()); }

    // ---- your voice ----

    @JavascriptInterface public void listen(String id, int nobody) { hearing.listen(id, nobody, false); }

    @JavascriptInterface public void listen(String id, int nobody, boolean calm) { hearing.listen(id, nobody, calm); }

    @JavascriptInterface public void enough(String id) { hearing.enough(id); }

    @JavascriptInterface public void deaf(String id) { hearing.deaf(id); }

    @JavascriptInterface public void wake(boolean on) { hearing.name(on); }

    void away() { hearing.away(); }

    void back() { hearing.back(); }

    /** Your Mac's own page, inside this app. ``place``: where to on it, or "". */
    @JavascriptInterface public void mac(String address, String place) { app.runOnUiThread(() -> app.mac(address, place)); }

    /** The page stands: the opening may end. */
    @JavascriptInterface public void ready() { app.runOnUiThread(app::ready); app.tune().again(); }

    /** Its figure moves with the music now, or not any more. */
    @JavascriptInterface public void tune(boolean on) { app.tune().feel(on); }

    @JavascriptInterface public String voices() {
        Voice v = Voice.of(app);
        StringBuilder out = new StringBuilder();
        for (String lang : new String[]{"en-IN", "en-US", "hi-IN", "de-DE"}) if (v.has(lang)) out.append(out.length() > 0 ? "," : "").append(lang);
        return out.toString();
    }

    @JavascriptInterface public void say(String id, String text, String lang, float rate, float volume) {
        app.runOnUiThread(() -> {
            if (lang.startsWith("de") || !Net.live() && !Mouth.can(app, true, text) || System.currentTimeMillis() - read < 2000) {  // one answer, one voice
                phone(id, text, lang, rate, volume); return; }
            sound.say(text, 14_000, new Voice.Ear() {  // XENIO's own; the phone's only when your server has none
                private boolean began;
                @Override public void starts() { began = true; app.tell("say", "id", id, "is", "start"); }
                @Override public void ends(boolean said) { if (said || began) app.tell("say", "id", id, "is", "end"); else phone(id, text, lang, rate, volume); }
            });
        });
    }

    private void phone(String id, String text, String lang, float rate, float volume) {
        Voice.of(app).say(text, lang, rate, volume, new Voice.Ear() {
            @Override public void starts() { app.tell("say", "id", id, "is", "start"); }
            @Override public void word(int at) { app.tell("say", "id", id, "is", "word", "at", at); }
            @Override public void ends(boolean said) { read = System.currentTimeMillis(); app.tell("say", "id", id, "is", said ? "end" : "error"); }
        });
    }

    @JavascriptInterface public void hush() { app.runOnUiThread(() -> { sound.stop(); Voice.of(app).hush(); }); }

    @JavascriptInterface public String info() {
        NotificationManager all = app.getSystemService(NotificationManager.class);
        JSONObject out = new JSONObject();
        try {
            for (String key : new String[]{Keep.LOUD, Keep.EARPHONES, Keep.NIGHT, Keep.CALLS, Keep.LOUDER, Keep.UNLOCKED, Keep.WAKE, Keep.OTHERS}) out.put(key, Keep.is(app, key));
            out.put("version", app.getPackageManager().getPackageInfo(app.getPackageName(), 0).versionName).put("id", Keep.id(app));
            out.put("notes", all.areNotificationsEnabled()).put("full", Build.VERSION.SDK_INT < 34 || all.canUseFullScreenIntent());
            out.put("battery", app.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(app.getPackageName()));
            out.put("joined", !Keep.text(app, "push_key").isEmpty()).put("why", Keep.text(app, "push_why"));
            out.put("ring", Calls.last(app)).put("over", Settings.canDrawOverlays(app));
            out.put("sees", Others.allowed(app)).put("apps", Others.apps(app));
            out.put("mouth", Mouth.state(app));
            out.put("wakes", Wake.can()).put("every", EarService.how(app)).put("hears", app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED);
        } catch (JSONException | PackageManager.NameNotFoundException e) { /* said without it */ }
        return out.toString();
    }

    @JavascriptInterface public void set(String key, boolean yes) {
        if (Arrays.asList(Keep.LOUD, Keep.EARPHONES, Keep.NIGHT, Keep.CALLS, Keep.LOUDER, Keep.UNLOCKED, Keep.WAKE, Keep.OTHERS).contains(key)) Keep.at(app).edit().putBoolean(key, yes).apply();
        app.tell("info");
        app.runOnUiThread(() -> EarService.look(app));
    }

    /** "Hey XENIO" also when this app is not open: "off", "charging" or "always". */
    @JavascriptInterface public void every(String how) { app.runOnUiThread(() -> { EarService.set(app, how); app.tell("info"); }); }

    /** May XENIO look at the notifications of this app? */
    @JavascriptInterface public void see(String which, boolean yes) { Others.set(app, which, yes); app.tell("info"); }

    /** XENIO's own voice on this phone: true fetches it (132 MB) and tries it, false takes it off again. */
    @JavascriptInterface public void mouth(boolean yes) { if (yes) Mouth.get(app); else Mouth.drop(app); app.tell("info"); }

    /** How far that is; the page asks again while it goes on. */
    @JavascriptInterface public String mouth() { try { return Mouth.state(app).toString(); } catch (JSONException e) { return "{}"; } }

    /** Opens the phone's own page for something that only you can allow. */
    @JavascriptInterface public void ask(String what) {
        Uri me = Uri.parse("package:" + app.getPackageName());
        if (what.equals("ears")) {
            app.runOnUiThread(() -> app.microphone(yes -> { if (!yes && !app.shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) app.leave(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, me)); }));
            return;
        }
        Intent page = new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, app.getPackageName());
        if (what.equals("notes") && Build.VERSION.SDK_INT >= 33 && app.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && (app.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS) || !Keep.at(app).getBoolean("asked", false))) {
            app.runOnUiThread(() -> app.permissions(Manifest.permission.POST_NOTIFICATIONS));
            return;
        }
        if (what.equals("full") && Build.VERSION.SDK_INT >= 34) page = new Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, me);
        if (what.equals("over")) page = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, me);
        if (what.equals("quiet")) page = new Intent(Settings.ACTION_ZEN_MODE_PRIORITY_SETTINGS);
        if (what.equals("battery")) page = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, me);
        if (what.equals("others")) page = Build.VERSION.SDK_INT >= 30 ? new Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS).putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, new ComponentName(app, Others.class).flattenToString())
                : new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS);
        if (what.equals("about")) page = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, me);
        if (what.equals("voice")) page = new Intent("com.android.settings.TTS_SETTINGS");
        app.leave(page);
    }

    /** A try on this phone alone, in a few seconds, so that you can lock it first. Nothing goes to the server. */
    @JavascriptInterface public void test(String what) {
        app.trySoon(what.equals("call"));
    }

    /** One of the widgets onto the home screen: the phone asks you first. */
    @JavascriptInterface public void pin(String which) { app.runOnUiThread(() -> Glance.pin(app, which)); }

    /** You call XENIO: it goes through everything that needs you. */
    @JavascriptInterface public void call() { app.runOnUiThread(() -> app.leave(Missed.back(app))); }

    @JavascriptInterface public void join() { Net.WORK.execute(() -> { Push.join(app.getApplicationContext(), true); app.tell("info"); }); }
}
