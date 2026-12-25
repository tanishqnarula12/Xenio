package local.xenio.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;
import android.provider.Settings;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.json.JSONObject;

/** What XENIO tells you, as notifications with its X, and out loud when you want that. */
final class Notes {
    static final int BLUE = 0xff9fd0ff;
    private static final long LATE = 10 * 60;  // seconds: a call that comes later than this is a missed one

    private Notes() { }

    static void channels(Context c) {
        NotificationManager all = c.getSystemService(NotificationManager.class);
        NotificationChannel notes = new NotificationChannel("notes", "What XENIO tells you", NotificationManager.IMPORTANCE_HIGH);
        notes.setSound(Settings.System.DEFAULT_NOTIFICATION_URI, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build());
        notes.setVibrationPattern(new long[]{0, 22, 90, 34});
        notes.setLightColor(BLUE);
        NotificationChannel calls = new NotificationChannel("calls", "When XENIO calls you", NotificationManager.IMPORTANCE_HIGH);
        Uri ring = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE);
        calls.setSound(ring, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).build());
        calls.setVibrationPattern(new long[]{0, 700, 500, 700, 1200});
        calls.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        NotificationChannel quiet = new NotificationChannel("quiet", "Your plan, without a sound", NotificationManager.IMPORTANCE_LOW);
        quiet.setShowBadge(false);
        all.createNotificationChannels(Arrays.asList(notes, calls, quiet));
    }

    /** One that is here twice (the server and the Mac, or sent again) is shown once. */
    private static synchronized boolean fresh(Context c, JSONObject note) {
        String mark = note.optString("tag").equals("brief") ? "brief/" + LocalDate.now()  // the server and the Mac both could: one morning, one briefing
                : note.optInt("n") + "/" + note.optString("tag") + "/" + (note.optString("title") + note.optString("body")).hashCode();
        List<String> seen = new ArrayList<>(Arrays.asList(Keep.text(c, "seen").split("\n")));
        if (seen.contains(mark)) return false;
        seen.add(mark);
        while (seen.size() > 40) seen.remove(0);
        Keep.put(c, "seen", String.join("\n", seen));
        return true;
    }

    static void arrived(Context c, JSONObject note) {
        if (note.has("do")) { Others.answer(c, note); return; }  // nothing to show: an answer of yours that goes out from here
        if (!fresh(c, note)) return;
        if (MacView.seen && !note.optString("mac").isEmpty() && java.util.Arrays.asList("answer", "approval").contains(note.optString("tag"))) return;  // it is on the page that you look at
        channels(c);
        Glance.soon(c);
        if (note.optBoolean("call") && Keep.is(c, Keep.CALLS)) {
            long since = System.currentTimeMillis() / 1000 - note.optLong("at", Long.MAX_VALUE / 2);
            boolean late = since > LATE;  // the phone was off or had no internet
            if (!late && Calls.ring(c, note)) return;
            if (!CallActivity.open && c.getSystemService(NotificationManager.class).areNotificationsEnabled()) { Missed.add(c, note, false); return; }  // you were in another call, say
        }
        show(c, note, false);
        if (!note.optBoolean("quiet") && SpeakService.may(c, note.optString("tag").startsWith("rem-"))) SpeakService.say(c, words(note));
    }

    static String words(JSONObject note) { return Words.aloud(note.optString("say"), note.optString("title"), note.optString("body")); }

    private static Bitmap face;

    /** XENIO's own little ball of light, at the side of its notes. */
    static synchronized Bitmap face(Context c) { return face == null ? face = CallOrb.picture(192) : face; }

    static int id(JSONObject note) { return note.optString("tag").isEmpty() ? 1000 + note.optInt("n") : note.optString("tag").hashCode(); }

    static void show(Context c, JSONObject note, boolean missed) { show(c, note, missed, false, ""); }

    /** ``again``: it is there already and only changes, without a sound. ``how``: one line about what just happened to it. */
    static void show(Context c, JSONObject note, boolean missed, boolean again, String how) {
        String title = note.optString("title"), body = note.optString("body"), tag = note.optString("tag"), draft = note.optString("draft");
        String whole = (how.isEmpty() ? "" : how + "\n\n") + body + (draft.isEmpty() ? "" : "\n\nMy answer:\n" + draft);
        int id = id(note);
        Intent open = new Intent(c, MainActivity.class).setAction("open." + id).putExtra("place", note.optString("page")).putExtra("mac", note.optString("mac"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        Intent hear = new Intent(c, SpeakService.class).setAction("say." + id).putExtra("text", words(note));
        Intent talk = new Intent(c, MainActivity.class).setAction("talk." + id).putExtra("place", "talk").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        Notification.Builder made = new Notification.Builder(c, note.optBoolean("quiet") ? "quiet" : "notes").setSmallIcon(R.drawable.x).setLargeIcon(face(c)).setColor(BLUE).setContentTitle(missed ? "Missed call: " + title : title).setContentText(how.isEmpty() ? body : how)
                .setStyle(new Notification.BigTextStyle().bigText(whole)).setAutoCancel(true).setOnlyAlertOnce(again).setShowWhen(true).setCategory(missed ? Notification.CATEGORY_MISSED_CALL : Notification.CATEGORY_MESSAGE)
                .setContentIntent(PendingIntent.getActivity(c, id, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        if (Missed.round(tag)) made.addAction(Missed.action(c, "Go through them"));
        boolean quiet = note.optBoolean("quiet");
        if (quiet) made.setTimeoutAfter(90 * 60_000);  // it is about right now: an hour and a half later nobody needs it
        if (!Acts.on(c, made, note, id) && !quiet) made.addAction(new Notification.Action.Builder(null, "Say it again", PendingIntent.getForegroundService(c, id, hear, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build());
        made.addAction(new Notification.Action.Builder(null, "Talk to XENIO", PendingIntent.getActivity(c, id, talk, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build());
        c.getSystemService(NotificationManager.class).notify(id, made.build());
    }
}
