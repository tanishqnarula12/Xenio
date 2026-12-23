package local.xenio.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.util.Log;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

/** A sealed note is here (only Google's service on this phone may knock: see the manifest). */
public final class PushReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        Context c = context.getApplicationContext();
        Bundle all = intent.getExtras();
        if (all == null) return;
        PendingResult until = goAsync();
        if ("com.google.android.c2dm.intent.REGISTRATION".equals(intent.getAction())) {
            String said = intent.getStringExtra("registration_id"), key = Keep.text(c, "push_key");
            Net.WORK.execute(() -> {
                try { if (said != null && !key.isEmpty()) Push.tell(c, key, said); } catch (Exception e) { Log.w("XENIO", "a new address was not told"); } finally { until.finish(); }
            });
            return;
        }
        byte[] sealed = intent.getByteArrayExtra("rawData");
        boolean mine = ("wp:" + Keep.id(c)).equals(intent.getStringExtra("subtype"));
        Net.WORK.execute(() -> {
            try {
                if (mine && sealed != null) Notes.arrived(c, new JSONObject(new String(Push.seal(c).open(sealed), StandardCharsets.UTF_8)));
            } catch (Exception e) {
                Log.w("XENIO", "a note could not be read: " + e.getClass().getSimpleName());
            }
            try { thank(c, all); } finally { until.finish(); }
        });
    }

    /** Google sends it again unless it hears that it arrived. */
    private static void thank(Context c, Bundle all) {
        Bundle which = new Bundle();
        if (all.getString("google.message_id") != null) which.putString("google.message_id", all.getString("google.message_id"));
        if (all.containsKey("google.product_id")) which.putInt("google.product_id", all.getInt("google.product_id"));
        Bundle first = new Bundle(which);
        first.putBoolean("supports_message_handled", true);
        Push.google(c, Push.GOT_IT, true, first);
        try {
            if (c.getPackageManager().getPackageInfo("com.google.android.gms", 0).getLongVersionCode() >= 233700000L) Push.google(c, Push.DONE, true, which);
        } catch (Exception e) { /* an old one does not ask for it */ }
    }
}
