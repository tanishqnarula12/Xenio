package local.xenio.app;

import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Person;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Icon;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.util.Log;
import org.json.JSONException;
import org.json.JSONObject;

/** XENIO rings you like a call when something cannot wait. Which notes are worth that, the server decides (app/cloud/phone.py). */
public final class Calls extends BroadcastReceiver {
    static final int RINGING = 9;
    private static final long RINGS_FOR = 45_000, COMES_WITHIN = 1_800;
    private static volatile long until;

    static boolean ringing() { return System.currentTimeMillis() < until; }

    /** False when it cannot ring now: you are in a call, or notifications are off. Then it is a note like the others. */
    static boolean ring(Context c, JSONObject note) {
        NotificationManager all = c.getSystemService(NotificationManager.class);
        if (!all.areNotificationsEnabled() || c.getSystemService(AudioManager.class).getMode() != AudioManager.MODE_NORMAL || CallActivity.open) return false;
        Notes.channels(c);
        String said = note.toString();
        Intent screen = new Intent(c, CallActivity.class).putExtra("note", said).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_USER_ACTION);
        int flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        PendingIntent full = PendingIntent.getActivity(c, 1, screen, flags), yes = PendingIntent.getActivity(c, 2, new Intent(screen).setAction("answer"), flags);
        PendingIntent no = PendingIntent.getBroadcast(c, 3, new Intent(c, Calls.class).setAction("decline").putExtra("note", said), flags);
        PendingIntent missed = PendingIntent.getBroadcast(c, 4, new Intent(c, Calls.class).setAction("missed").putExtra("note", said), flags);
        Notification.Builder made = new Notification.Builder(c, "calls").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setCategory(Notification.CATEGORY_CALL).setVisibility(Notification.VISIBILITY_PUBLIC).setOngoing(true)
                .setContentTitle("XENIO").setContentText(note.optString("title")).setFullScreenIntent(full, true).setContentIntent(full).setDeleteIntent(missed).setTimeoutAfter(RINGS_FOR);
        if (Build.VERSION.SDK_INT >= 31) {
            Person xenio = new Person.Builder().setName("XENIO").setImportant(true).setIcon(Icon.createWithResource(c, R.mipmap.ic_launcher)).build();
            made.setStyle(Notification.CallStyle.forIncomingCall(xenio, no, yes));
        } else {
            made.addAction(new Notification.Action.Builder(null, "Decline", no).build()).addAction(new Notification.Action.Builder(null, "Answer", yes).build());
        }
        Notification call = made.build();
        call.flags |= Notification.FLAG_INSISTENT;  // it keeps ringing
        until = System.currentTimeMillis() + RINGS_FOR;
        PowerManager power = c.getSystemService(PowerManager.class);
        boolean locked = !power.isInteractive() || c.getSystemService(KeyguardManager.class).isKeyguardLocked();
        int quiet = all.getCurrentInterruptionFilter();
        boolean still = quiet != NotificationManager.INTERRUPTION_FILTER_ALL && quiet != NotificationManager.INTERRUPTION_FILTER_UNKNOWN;
        Keep.at(c).edit().putLong("ring_at", until - RINGS_FOR).putBoolean("ring_locked", locked).putBoolean("ring_quiet", still).putBoolean("ring_came", false).apply();
        all.notify(RINGING, call);
        if (locked && !still) new Handler(Looper.getMainLooper()).postDelayed(() -> insist(c, screen), COMES_WITHIN);
        return true;
    }

    /** Over a locked phone Android opens the call itself. When it did not, the screen goes on, so that you see it ringing, and the call opens if it may. */
    @SuppressWarnings("deprecation")  // nothing else lights a sleeping screen from the background
    private static void insist(Context c, Intent screen) {
        if (!ringing() || CallActivity.open) return;
        try {
            c.getSystemService(PowerManager.class).newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP | PowerManager.ON_AFTER_RELEASE, "xenio:ring").acquire(12_000);
        } catch (RuntimeException e) { Log.w("XENIO", "the screen stays dark: " + e.getClass().getSimpleName()); }
        if (!Settings.canDrawOverlays(c)) return;
        try { c.startActivity(screen); } catch (RuntimeException e) { Log.w("XENIO", "the call does not open: " + e.getClass().getSimpleName()); }
    }

    /** The call is on the screen. */
    static void came(Context c) { if (ringing()) Keep.at(c).edit().putBoolean("ring_came", true).apply(); }

    /** How the last call reached you: "" (none yet, or you were using the phone), "came", "quiet" (do not disturb) or "hidden". */
    static String last(Context c) {
        if (Keep.at(c).getLong("ring_at", 0) == 0 || !Keep.at(c).getBoolean("ring_locked", false)) return "";
        return Keep.at(c).getBoolean("ring_came", false) ? "came" : Keep.at(c).getBoolean("ring_quiet", false) ? "quiet" : "hidden";
    }

    static void quiet(Context c) { until = 0; c.getSystemService(NotificationManager.class).cancel(RINGING); }

    @Override public void onReceive(Context c, Intent intent) {
        quiet(c);
        CallActivity.gone();
        try {
            Missed.add(c, new JSONObject(intent.getStringExtra("note")), !"missed".equals(intent.getAction()));  // what it was about is still there
        } catch (JSONException | NullPointerException e) { /* nothing was kept of it */ }
    }
}
