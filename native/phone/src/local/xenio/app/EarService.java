package local.xenio.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ServiceInfo;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;
import android.util.Log;

/**
 * "Hey XENIO" everywhere: in other apps, with the screen off, on the locked phone. Off until you switch it on, always or only while it charges.
 * Android shows its notification and the microphone's dot meanwhile, and lets it start only while you look at the app or touch its note: after a restart of the phone one touch is needed.
 */
public final class EarService extends Service {
    static final String OFF = "off", CHARGING = "charging", ALWAYS = "always";
    private static final int SHOWN = 8, NAMED = 10, ASLEEP = 11;
    private static EarService one;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final BroadcastReceiver power = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { charging = Intent.ACTION_POWER_CONNECTED.equals(i.getAction()); settle(); } };
    private Wake wake;
    private PowerManager.WakeLock awake;
    private String says = "";
    private boolean charging;

    static String how(Context c) { String how = Keep.text(c, "every"); return how.isEmpty() ? OFF : how; }

    private static boolean wanted(Context c) { return !how(c).equals(OFF) && Keep.is(c, Keep.WAKE) && Wake.can(); }

    static void set(Context c, String how) { Keep.put(c, "every", how.equals(ALWAYS) || how.equals(CHARGING) ? how : OFF); look(c); }

    /** Something changed: a switch, or what is in front of you. Android lets it start only while the app is in front. */
    static void look(Context c) {
        if (one != null) { if (wanted(c)) one.settle(); else one.stopSelf(); return; }
        if (!wanted(c) || !MainActivity.front || c.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) return;
        try { c.startForegroundService(new Intent(c, EarService.class)); } catch (RuntimeException e) { Log.w("XENIO", "it does not listen everywhere: " + e.getClass().getSimpleName()); }
    }

    // ---- what you say with the name, for the call that it opens ----

    static boolean take(int nobody, boolean calm, Ears.Heard to) { return one != null && one.wake.take(nobody, calm, to); }
    static void enough() { if (one != null) one.wake.enough(); }
    /** True when it was listening to you. */
    static boolean deaf() { return one != null && one.wake.holds() && one.wake.stop(); }

    // ---- itself ----

    @Override public void onCreate() {
        one = this;
        channels(this);
        wake = new Wake(this, true, this::may, this::named);
        awake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "xenio:ears");
        awake.setReferenceCounted(false);
        IntentFilter plug = new IntentFilter(Intent.ACTION_POWER_CONNECTED);
        plug.addAction(Intent.ACTION_POWER_DISCONNECTED);
        registerReceiver(power, plug);
        Intent now = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        charging = now != null && now.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
    }

    @Override public int onStartCommand(Intent intent, int flags, int start) {
        if (intent != null && "off".equals(intent.getAction())) Keep.put(this, "every", OFF);
        try {
            if (Build.VERSION.SDK_INT >= 30) startForeground(SHOWN, note(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE); else startForeground(SHOWN, note());
        } catch (RuntimeException e) {  // Android started it again by itself, and then it may not have the microphone
            if (wanted(this)) asleep(this);
            stopSelf();
            return START_NOT_STICKY;
        }
        getSystemService(NotificationManager.class).cancel(ASLEEP);
        if (!wanted(this)) { stopSelf(); return START_NOT_STICKY; }
        settle();
        return START_STICKY;
    }

    @Override public void onDestroy() {
        one = null;
        unregisterReceiver(power);
        main.removeCallbacksAndMessages(null);
        wake.aside();
        if (awake.isHeld()) awake.release();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    /** The app and the call have ears of their own. */
    private boolean may() { return one == this && wanted(this) && !MainActivity.front && !CallActivity.open && (how(this).equals(ALWAYS) || charging); }

    private void settle() {
        if (one != this) return;
        boolean yes = may();
        if (yes && !awake.isHeld()) awake.acquire(); else if (!yes && awake.isHeld()) awake.release();
        wake.want(yes);
        String now = title();
        if (!now.equals(says)) getSystemService(NotificationManager.class).notify(SHOWN, note());
    }

    private String title() { return how(this).equals(ALWAYS) || charging ? "Say “Hey XENIO”, anywhere" : "I listen for my name while the phone charges"; }

    private Notification note() {
        says = title();
        PendingIntent off = PendingIntent.getService(this, 20, new Intent(this, EarService.class).setAction("off"), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent open = PendingIntent.getActivity(this, 21, new Intent(this, MainActivity.class).setAction("ears").putExtra("place", "app").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder made = new Notification.Builder(this, "ears").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setContentTitle(says).setContentText("Your phone knows the name by itself. Nothing leaves it before that.")
                .setContentIntent(open).setOngoing(true).setShowWhen(false).addAction(new Notification.Action.Builder(null, "Switch off", off).build());
        if (Build.VERSION.SDK_INT >= 31) made.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return made.build();
    }

    /** You called: XENIO's call opens over whatever is there. Without the right to do that, a note does it on the locked phone, and elsewhere you touch the note. */
    private void named() {
        getSystemService(Vibrator.class).vibrate(VibrationEffect.createOneShot(35, VibrationEffect.DEFAULT_AMPLITUDE));
        Intent call = new Intent(this, CallActivity.class).setAction("named").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_USER_ACTION);
        if (Settings.canDrawOverlays(this)) {
            try { startActivity(call); return; } catch (RuntimeException e) { Log.w("XENIO", "it does not open: " + e.getClass().getSimpleName()); }
        }
        PendingIntent open = PendingIntent.getActivity(this, 22, call, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        getSystemService(NotificationManager.class).notify(NAMED, new Notification.Builder(this, "named").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setCategory(Notification.CATEGORY_CALL).setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentTitle("Yes, sir?").setContentText("Touch here and talk").setFullScreenIntent(open, true).setContentIntent(open).setAutoCancel(true).setTimeoutAfter(8_000).build());
    }

    /** The call is there. */
    static void came(Context c) { c.getSystemService(NotificationManager.class).cancel(NAMED); }

    private static void channels(Context c) {
        NotificationManager all = c.getSystemService(NotificationManager.class);
        NotificationChannel quiet = new NotificationChannel("ears", "While XENIO listens for its name", NotificationManager.IMPORTANCE_LOW), named = new NotificationChannel("named", "When you call XENIO", NotificationManager.IMPORTANCE_HIGH);
        quiet.setShowBadge(false);
        named.setShowBadge(false);
        named.setSound(null, null);
        named.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        all.createNotificationChannel(quiet);
        all.createNotificationChannel(named);
    }

    /** Your touch gives it the microphone again. */
    private static void asleep(Context c) {
        channels(c);
        PendingIntent on = PendingIntent.getForegroundService(c, 23, new Intent(c, EarService.class), PendingIntent.FLAG_IMMUTABLE);
        c.getSystemService(NotificationManager.class).notify(ASLEEP, new Notification.Builder(c, "ears").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setContentTitle("Touch once, and I hear “Hey XENIO” again")
                .setContentText("Android switched my ears off").setContentIntent(on).setAutoCancel(true).build());
    }

    /** The phone was switched on, or the app is a new version. */
    public static final class Again extends BroadcastReceiver {
        @Override public void onReceive(Context c, Intent intent) { if (one == null && wanted(c)) asleep(c); }
    }
}
