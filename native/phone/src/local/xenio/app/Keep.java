package local.xenio.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import java.util.UUID;

/** What this app remembers. */
final class Keep {
    static final String LOUD = "loud", EARPHONES = "earphones", NIGHT = "night", CALLS = "calls", LOUDER = "louder", UNLOCKED = "unlocked", WAKE = "wake", OTHERS = "others";

    private Keep() { }

    static SharedPreferences at(Context c) { return c.getApplicationContext().getSharedPreferences("xenio", Context.MODE_PRIVATE); }

    static String text(Context c, String key) { return at(c).getString(key, ""); }

    static void put(Context c, String key, String value) { at(c).edit().putString(key, value).apply(); }

    static boolean is(Context c, String key) { return at(c).getBoolean(key, !key.equals(EARPHONES) && !key.equals(UNLOCKED)); }

    static String host(Context c) { return c.getString(R.string.cloud_host); }

    static synchronized String id(Context c) {
        String id = text(c, "id");
        if (id.isEmpty()) put(c, "id", id = UUID.randomUUID().toString().replace("-", ""));
        return id;
    }

    static String name() { return Build.MODEL.toLowerCase().startsWith(Build.MANUFACTURER.toLowerCase()) ? Build.MODEL : Build.MANUFACTURER + " " + Build.MODEL; }
}
