package local.xenio.app;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Person;
import android.app.RemoteInput;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.util.Log;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * What the other apps on this phone tell you: WhatsApp, your bank, your college. Android hands it over only after you switched that on in its settings, and you can leave out
 * any app. It goes to your own server and nowhere else, which decides what is worth your time (app/cloud/messages.py). Codes for signing in never leave the phone.
 * An answer that you said yes to goes out through the reply button of that chat's own notification.
 */
public final class Others extends NotificationListenerService {
    private static final long BUNDLE = 1500, AGAIN = 45_000;
    private static final int MOST = 80, REMEMBERS = 400, CHATS = 80;
    /** Your mail and your calendar XENIO reads itself; the rest never has anything for you. */
    private static final Set<String> NEVER = new HashSet<>(Arrays.asList("android", "com.android.systemui", "com.google.android.gm", "com.google.android.calendar", "com.google.android.deskclock", "com.android.vending", "com.google.android.gms",
            "com.google.android.googlequicksearchbox", "com.google.android.apps.wellbeing", "com.tailscale.ipn", "com.android.providers.downloads", "com.android.settings"));
    private static final Set<String> QUIET = new HashSet<>(Arrays.asList(Notification.CATEGORY_TRANSPORT, Notification.CATEGORY_PROGRESS, Notification.CATEGORY_SERVICE, Notification.CATEGORY_SYSTEM, Notification.CATEGORY_STATUS,
            Notification.CATEGORY_ALARM, Notification.CATEGORY_NAVIGATION, Notification.CATEGORY_CALL, Notification.CATEGORY_PROMO, Notification.CATEGORY_RECOMMENDATION, Notification.CATEGORY_ERROR));

    private static final class Door { final PendingIntent to; final RemoteInput[] in; Door(PendingIntent to, RemoteInput[] in) { this.to = to; this.in = in; } }

    private static volatile Others here;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    /** The reply button of each chat. It stays good for a while after its notification is gone. */
    private static final Map<String, Door> doors = new LinkedHashMap<String, Door>() { @Override protected boolean removeEldestEntry(Map.Entry<String, Door> e) { return size() > CHATS; } };
    private static final Map<String, Boolean> known = new LinkedHashMap<String, Boolean>() { @Override protected boolean removeEldestEntry(Map.Entry<String, Boolean> e) { return size() > REMEMBERS; } };
    private static final List<JSONObject> items = new ArrayList<>(), did = new ArrayList<>();
    private static final Set<String> gone = new HashSet<>(), told = new HashSet<>();
    private static boolean sending, more;
    private static Runnable job;
    private static long due;

    // ---- what you allow ----

    static boolean allowed(Context c) { return c.getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(new ComponentName(c, Others.class)); }

    private static Set<String> out(Context c) { return new HashSet<>(Arrays.asList(Keep.text(c, "others_out").split("\n"))); }

    static synchronized void set(Context c, String which, boolean yes) {
        Set<String> out = out(c);
        if (yes) out.remove(which); else out.add(which);
        out.remove("");
        Keep.put(c, "others_out", String.join("\n", out));
    }

    /** The apps that told you something so far, by name. */
    static JSONArray apps(Context c) {
        JSONArray all = new JSONArray();
        Set<String> out = out(c);
        TreeMap<String, String> named = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
        for (String pkg : Keep.text(c, "others_apps").split("\n")) if (!pkg.isEmpty()) named.put(name(c, pkg) + "\n" + pkg, pkg);
        try { for (Map.Entry<String, String> e : named.entrySet()) all.put(new JSONObject().put("id", e.getValue()).put("name", e.getKey().split("\n")[0]).put("on", !out.contains(e.getValue()))); } catch (JSONException e) { /* without them */ }
        return all;
    }

    private static synchronized void met(Context c, String pkg) {
        String all = Keep.text(c, "others_apps");
        if (!("\n" + all + "\n").contains("\n" + pkg + "\n")) Keep.put(c, "others_apps", all.isEmpty() ? pkg : all + "\n" + pkg);
    }

    private static String name(Context c, String pkg) {
        PackageManager all = c.getPackageManager();
        try { return all.getApplicationLabel(all.getApplicationInfo(pkg, 0)).toString(); } catch (PackageManager.NameNotFoundException e) { return pkg.substring(pkg.lastIndexOf('.') + 1); }
    }

    // ---- what comes ----

    @Override public void onListenerConnected() {
        here = this;
        try { for (StatusBarNotification one : getActiveNotifications()) onNotificationPosted(one); } catch (RuntimeException e) { Log.w("XENIO", "what is there already was not read"); }
        soon(this, BUNDLE);
    }

    @Override public void onListenerDisconnected() { here = null; if (allowed(this)) requestRebind(new ComponentName(this, Others.class)); }

    @Override public void onNotificationPosted(StatusBarNotification one) {
        try { look(one); } catch (RuntimeException | JSONException e) { Log.w("XENIO", "a notification was not read: " + e.getClass().getSimpleName()); }  // another app's own things in it may not open here
    }

    private void look(StatusBarNotification one) throws JSONException {
        String pkg = one.getPackageName();
        Notification n = one.getNotification();
        if (pkg.equals(getPackageName()) || NEVER.contains(pkg) || !Keep.is(this, Keep.OTHERS) || n == null || n.extras == null) return;
        if (one.isOngoing() || (n.flags & (Notification.FLAG_FOREGROUND_SERVICE | Notification.FLAG_GROUP_SUMMARY)) != 0 || n.category != null && QUIET.contains(n.category)) return;
        Bundle x = n.extras;
        met(this, pkg);
        if (out(this).contains(pkg)) return;
        String key = one.getKey(), title = words(x, Notification.EXTRA_TITLE), chat = words(x, Notification.EXTRA_CONVERSATION_TITLE);
        Door door = door(n);
        if (door != null) synchronized (doors) { doors.put(key, door); }
        synchronized (gone) { gone.remove(key); }
        Parcelable[] said = x.getParcelableArray(Notification.EXTRA_MESSAGES);
        JSONObject about = new JSONObject().put("pkg", pkg).put("app", name(this, pkg)).put("key", key).put("who", Words.chat(chat.isEmpty() ? title : chat)).put("can", door != null)
                .put("group", !chat.isEmpty() && x.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION, true)).put("chat", said != null || Notification.CATEGORY_MESSAGE.equals(n.category));
        if (said != null && said.length > 0) {
            for (int i = Math.max(0, said.length - 8); i < said.length; i++) {
                if (!(said[i] instanceof Bundle)) continue;
                Bundle m = (Bundle) said[i];
                CharSequence text = m.getCharSequence("text"), from = m.getCharSequence("sender");
                Parcelable who = m.getParcelable("sender_person");
                if (who instanceof Person && ((Person) who).getName() != null) from = ((Person) who).getName();
                add(about, text == null ? "" : text.toString(), from == null ? "" : from.toString(), from == null, m.getLong("time", one.getPostTime()));
            }
        } else {
            String text = words(x, Notification.EXTRA_BIG_TEXT);
            add(about, text.isEmpty() ? words(x, Notification.EXTRA_TEXT) : text, "", false, one.getPostTime());
        }
        soon(this, BUNDLE);
    }

    private static String words(Bundle x, String key) { CharSequence s = x.getCharSequence(key); return s == null ? "" : s.toString().trim(); }

    private static void add(JSONObject about, String text, String from, boolean mine, long at) throws JSONException {
        if (text.isEmpty() || Words.secret(about.optString("who") + " " + text)) return;
        String mark = about.optString("pkg") + about.optString("who") + "/" + at / 1000 + "/" + text.hashCode();
        synchronized (items) {
            if (known.put(mark, true) != null) return;
            JSONObject one = new JSONObject(about.toString()).put("text", text.length() > 1200 ? text.substring(0, 1200) : text).put("from", from).put("mine", mine).put("at", at);
            items.add(one);
            while (items.size() > MOST) items.remove(0);
        }
    }

    /** You opened that chat or wiped the note away: you know, and XENIO need not tell you. */
    @Override public void onNotificationRemoved(StatusBarNotification one, RankingMap order, int why) {
        if (why != REASON_CLICK && why != REASON_CANCEL && why != REASON_CANCEL_ALL && why != REASON_APP_CANCEL && why != REASON_APP_CANCEL_ALL || one.getPackageName().equals(getPackageName())) return;
        String key = one.getKey();
        MAIN.postDelayed(() -> {  // some apps take a note away and put it there anew, with one line more
            try { if (getActiveNotifications(new String[]{key}).length > 0) return; } catch (RuntimeException e) { return; }
            synchronized (gone) { gone.add(key); while (gone.size() > 60) gone.remove(gone.iterator().next()); }
            soon(this, BUNDLE);
        }, 2500);
    }

    // ---- to your server ----

    private static void soon(Context context, long wait) {
        Context c = context.getApplicationContext();
        long at = System.currentTimeMillis() + wait;
        synchronized (items) {
            if (sending) { more = true; return; }  // right after what is on its way
            if (job != null) { if (due <= at) return; MAIN.removeCallbacks(job); }
            due = at;
            MAIN.postDelayed(job = () -> { synchronized (items) { job = null; sending = true; } Net.WORK.execute(() -> send(c)); }, wait);
        }
    }

    private static void send(Context c) {
        List<JSONObject> now, went;
        List<String> seen;
        synchronized (items) { now = new ArrayList<>(items); went = new ArrayList<>(did); }
        synchronized (gone) { seen = new ArrayList<>(gone); }
        boolean again = false;
        try {
            if (!now.isEmpty() || !went.isEmpty() || !seen.isEmpty()) {
                JSONObject back = Net.ask(c, "/api/heard", new JSONObject().put("id", Keep.id(c)).put("items", new JSONArray(now)).put("did", new JSONArray(went)).put("gone", new JSONArray(seen)));
                synchronized (items) { items.removeAll(now); did.removeAll(went); more |= !items.isEmpty() || !did.isEmpty(); }
                synchronized (gone) { gone.removeAll(seen); }
                JSONArray todo = back.optJSONArray("do");
                for (int i = 0; todo != null && i < todo.length(); i++) answer(c, todo.getJSONObject(i));
            }
        } catch (Net.Said e) {  // your server does not know this yet: it is not kept for later
            synchronized (items) { items.removeAll(now); did.removeAll(went); }
        } catch (IOException | JSONException e) {
            again = true;
            synchronized (items) { more = false; }  // no line: a moment later, not at once
        }
        boolean next;
        synchronized (items) { sending = false; next = more; more = false; }
        if (next || again) soon(c, next ? 50 : AGAIN);
    }

    /** An answer that you said yes to, into the chat it is for. Once, and never late. */
    static void answer(Context c, JSONObject order) {
        String id = order.optString("id"), key = order.optString("key"), why;
        synchronized (told) { if (id.isEmpty() || !told.add(id)) return; }
        if (System.currentTimeMillis() > order.optLong("until")) return;  // your server has told you already that it did not go
        Door door;
        synchronized (doors) { door = doors.get(key); }
        Others now = here;
        if (door == null && now != null) {
            try { for (StatusBarNotification one : now.getActiveNotifications(new String[]{key})) door = door(one.getNotification()); } catch (RuntimeException e) { /* it is not there */ }
        }
        if (!allowed(c)) why = "XENIO may not see the notifications on your phone any more";
        else if (door == null) why = "The notification of that chat is gone from your phone";
        else {
            Bundle words = new Bundle();
            for (RemoteInput one : door.in) if (one.getAllowFreeFormInput()) words.putCharSequence(one.getResultKey(), order.optString("text"));
            Intent with = new Intent();
            RemoteInput.addResultsToIntent(door.in, with, words);
            try { door.to.send(c, 0, with); why = ""; } catch (PendingIntent.CanceledException e) { why = "That chat does not take an answer from here any more"; }
        }
        try { synchronized (items) { did.add(new JSONObject().put("id", id).put("ok", why.isEmpty()).put("why", why)); } } catch (JSONException e) { return; }
        soon(c, 50);
    }

    /** The button of a notification that takes your words. */
    private static Door door(Notification n) {
        Door any = null;
        List<Notification.Action> all = new ArrayList<>();
        if (n.actions != null) all.addAll(Arrays.asList(n.actions));
        all.addAll(new Notification.WearableExtender(n).getActions());
        for (Notification.Action a : all) {
            RemoteInput[] in = a.getRemoteInputs();
            if (in == null || a.actionIntent == null) continue;
            for (RemoteInput one : in) {
                if (!one.getAllowFreeFormInput()) continue;
                if (a.getSemanticAction() == Notification.Action.SEMANTIC_ACTION_REPLY) return new Door(a.actionIntent, in);
                if (any == null) any = new Door(a.actionIntent, in);
            }
        }
        return any;
    }
}
