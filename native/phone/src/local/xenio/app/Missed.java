package local.xenio.app;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.service.notification.StatusBarNotification;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Calls that you did not take: one notification for all of them, and "Call back" on it. XENIO then goes through them, and through everything else that needs you. */
final class Missed {
    static final int ID = 12;
    private static final int MOST = 12;

    private Missed() { }

    private static JSONArray all(Context c) {
        try { return new JSONArray(Keep.text(c, "missed")); } catch (JSONException e) { return new JSONArray(); }
    }

    /** Their numbers, for the server. */
    static JSONArray numbers(Context c) {
        JSONArray all = all(c), out = new JSONArray();
        for (int i = 0; i < all.length(); i++) out.put(all.optJSONObject(i).optInt("n"));
        return out;
    }

    /** What they were about, when your server cannot be reached. */
    static String words(Context c) {
        JSONArray all = all(c);
        List<String> out = new ArrayList<>();
        for (int i = 0; i < Math.min(4, all.length()); i++) out.add(Notes.words(all.optJSONObject(i)));
        return String.join(" ", out);
    }

    static void clear(Context c) {
        Keep.put(c, "missed", "");
        c.getSystemService(NotificationManager.class).cancel(ID);
    }

    private static boolean shown(Context c) {
        for (StatusBarNotification s : c.getSystemService(NotificationManager.class).getActiveNotifications()) if (s.getId() == ID) return true;
        return false;
    }

    /** A note about more than one thing: you two go through them. */
    static boolean round(String tag) { return tag.equals("roundup") || tag.equals("evening") || tag.equals("mail-waits"); }

    /** The call about everything. */
    static Intent back(Context c) { return new Intent(c, CallActivity.class).setAction("round").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_USER_ACTION); }

    static Notification.Action action(Context c, String label) {
        return new Notification.Action.Builder(null, label, PendingIntent.getActivity(c, 5, back(c), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build();
    }

    /** ``declined``: you saw it and had no time. */
    static synchronized void add(Context c, JSONObject note, boolean declined) {
        if (note.optInt("n") == 0) { Notes.show(c, note, !declined); return; }  // a try, on this phone alone
        JSONArray before = shown(c) ? all(c) : new JSONArray(), now = new JSONArray();  // you put the last ones away: they are done with
        for (int i = Math.max(0, before.length() - MOST + 1); i < before.length(); i++) {
            JSONObject one = before.optJSONObject(i);
            if (one != null && !one.optString("tag").equals(note.optString("tag"))) now.put(one);  // the same thing twice is one
        }
        now.put(note);
        Keep.put(c, "missed", now.toString());
        Notes.channels(c);
        int n = now.length(), flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        List<String> titles = new ArrayList<>();
        for (int i = n - 1; i >= 0; i--) titles.add(now.optJSONObject(i).optString("title"));
        String title = n > 1 ? n + " missed calls" : (declined ? "" : "Missed call: ") + note.optString("title");
        String line = n > 1 ? Words.together(titles) : note.optString("body");
        Intent open = new Intent(c, MainActivity.class).setAction("open." + ID).putExtra("place", n > 1 ? "today" : note.optString("page")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        Notification.Builder made = new Notification.Builder(c, "notes").setSmallIcon(R.drawable.x).setLargeIcon(Notes.face(c)).setColor(Notes.BLUE).setContentTitle(title).setContentText(line).setAutoCancel(true).setShowWhen(true).setNumber(n)
                .setCategory(Notification.CATEGORY_MISSED_CALL).setContentIntent(PendingIntent.getActivity(c, ID, open, flags)).addAction(action(c, "Call back"));
        if (n > 1) {
            Notification.InboxStyle list = new Notification.InboxStyle();
            for (int i = n - 1; i >= Math.max(0, n - 6); i--) { JSONObject one = now.optJSONObject(i); list.addLine(one.optString("title") + "  " + one.optString("body")); }
            made.setStyle(list);
        } else {
            String draft = note.optString("draft");
            made.setStyle(new Notification.BigTextStyle().bigText(line + (draft.isEmpty() ? "" : "\n\nMy answer:\n" + draft)));
        }
        if (n > 1 || !Acts.on(c, made, note, ID)) {
            Intent hear = new Intent(c, SpeakService.class).setAction("say." + ID).putExtra("text", words(c));
            made.addAction(new Notification.Action.Builder(null, "Say it", PendingIntent.getForegroundService(c, ID, hear, flags)).build());
        }
        c.getSystemService(NotificationManager.class).notify(ID, made.build());
    }
}
