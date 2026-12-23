package local.xenio.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;
import java.util.ArrayDeque;
import java.util.Calendar;

/** Reads a note out loud, also while the phone is locked in your pocket. Only XENIO's own: it cannot see those of other apps. */
public final class SpeakService extends Service {
    private static final int SHOWN = 7;
    private final ArrayDeque<String> next = new ArrayDeque<>();
    private PowerManager.WakeLock awake;
    private Sound sound;
    private boolean busy;
    private int last;

    /** May it be heard now? ``asked``: a reminder, which you set for this very minute. Not when the phone is silent, not at night, not in a call, and only in your ears if you want that. */
    static boolean may(Context c, boolean asked) {
        if (!Keep.is(c, Keep.LOUD)) return false;
        AudioManager sound = c.getSystemService(AudioManager.class);
        boolean ears = Sound.earphones(sound);
        if (Keep.is(c, Keep.EARPHONES) && !ears) return false;
        if (!asked && Keep.is(c, Keep.NIGHT) && Words.night(Calendar.getInstance().get(Calendar.HOUR_OF_DAY))) return false;
        if (CallActivity.open || Calls.ringing()) return false;  // XENIO is on the phone with you: it is on the screen
        if (MainActivity.front && (Voice.busy() || Sound.busy() || !Wake.waits() && !sound.getActiveRecordingConfigurations().isEmpty())) return false;  // you two are talking: it is on the screen
        if (sound.getMode() != AudioManager.MODE_NORMAL || !ears && sound.getRingerMode() != AudioManager.RINGER_MODE_NORMAL) return false;
        int quiet = c.getSystemService(NotificationManager.class).getCurrentInterruptionFilter();
        return quiet == NotificationManager.INTERRUPTION_FILTER_ALL || quiet == NotificationManager.INTERRUPTION_FILTER_UNKNOWN;
    }

    static void say(Context c, String text) {
        if (text.isEmpty()) return;
        try {
            c.startForegroundService(new Intent(c, SpeakService.class).putExtra("text", text));
        } catch (RuntimeException e) {  // Android did not allow it right now: the note itself is there
            Log.w("XENIO", "not said: " + e.getClass().getSimpleName());
        }
    }

    @Override public void onCreate() {
        NotificationManager all = getSystemService(NotificationManager.class);
        NotificationChannel quiet = new NotificationChannel("speaking", "While XENIO speaks", NotificationManager.IMPORTANCE_LOW);
        quiet.setShowBadge(false);
        all.createNotificationChannel(quiet);
        awake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "xenio:speak");
        awake.setReferenceCounted(false);
        sound = new Sound(this, false, false);
    }

    @Override public int onStartCommand(Intent intent, int flags, int start) {
        last = start;
        PendingIntent stop = PendingIntent.getService(this, 0, new Intent(this, SpeakService.class).setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
        Notification shown = new Notification.Builder(this, "speaking").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setContentTitle("XENIO is speaking")
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build()).setOngoing(true).build();
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(SHOWN, shown, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK); else startForeground(SHOWN, shown);
        } catch (RuntimeException e) {
            stopSelf(start);
            return START_NOT_STICKY;
        }
        if (intent == null || "stop".equals(intent.getAction())) { next.clear(); end(); return START_NOT_STICKY; }
        awake.acquire(240_000);  // a morning briefing takes a minute or two
        String text = intent.getStringExtra("text");
        if (text != null && next.size() < 4) next.add(text);
        if (!busy) more();
        return START_NOT_STICKY;
    }

    private void more() {
        String text = next.poll();
        if (text == null) { end(); return; }
        busy = true;
        sound.say(text, 40_000, said -> more());
    }

    private void end() {
        busy = false;
        sound.stop();
        if (awake.isHeld()) awake.release();
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf(last);  // not when another note came in this very moment
    }

    @Override public void onDestroy() { sound.stop(); if (awake.isHeld()) awake.release(); }

    @Override public IBinder onBind(Intent intent) { return null; }
}
