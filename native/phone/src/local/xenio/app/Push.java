package local.xenio.app;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.RemoteException;
import android.util.Log;
import java.security.SecureRandom;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/**
 * An address at Google's push service for this phone, made the way a browser makes one: no account, no key of Google's, and Google cannot read the notes.
 * How the phone's own Google service is asked was learned from UnifiedPush's embedded FCM distributor (Apache License 2.0).
 */
final class Push {
    static final int SEND = 1, GOT_IT = 2, DONE = 3;
    private static final long WEEK = 7 * 86400_000L;

    private Push() { }

    /** Once a week, and whenever XENIO's key is another one. Says why it did not work, or "". */
    static synchronized String join(Context c, boolean anyway) {
        try {
            String id = Keep.id(c);
            JSONObject there = Net.ask(c, "/api/phone", null);
            Keep.put(c, "name", there.optString("name"));
            String key = there.optString("key");
            if (key.isEmpty()) return trouble(c, "Open XENIO on your Mac once: it has not made its key for notifications yet");
            boolean known = there.optJSONArray("apps") != null && there.getJSONArray("apps").toString().contains("\"" + id + "\"");
            if (!anyway && known && Keep.at(c).getBoolean("push_late", false) && key.equals(Keep.text(c, "push_key")) && System.currentTimeMillis() - Keep.at(c).getLong("push_at", 0) < WEEK) return trouble(c, "");
            Bundle ask = new Bundle();
            for (String name : new String[]{"sender", "subscription", "X-subscription"}) ask.putString(name, key);
            for (String name : new String[]{"subtype", "X-subtype"}) ask.putString(name, "wp:" + id);
            ask.putString("scope", "GCM");
            ask.putString("kid", "0:" + id);
            Bundle back = google(c, SEND, false, ask), data = back == null ? null : back.getBundle("data");
            String said = data == null ? null : data.getString("registration_id");
            if (said == null) return trouble(c, "Google's push service on this phone did not answer. Is Google Play services on?");
            tell(c, key, said);
            return trouble(c, "");
        } catch (Exception e) {
            Log.w("XENIO", "no address for notes: " + e.getClass().getSimpleName());
            return trouble(c, e instanceof Net.Said ? e.getMessage() : "Your server did not answer. Is Tailscale on?");
        }
    }

    private static String trouble(Context c, String why) { Keep.put(c, "push_why", why); return why; }

    /** "0:<id>:<token>", from the answer or from a later message of Google's: this is where XENIO sends to from now on. */
    static void tell(Context c, String key, String registration) throws Exception {
        String[] parts = registration.split(":", 3);
        if (parts.length != 3 || parts[2].equals(c.getPackageName())) throw new IllegalStateException("no token");
        Seal seal = seal(c);
        JSONObject keys = new JSONObject().put("p256dh", Seal.b64(seal.point)).put("auth", Seal.b64(seal.auth));
        JSONObject address = new JSONObject().put("endpoint", "https://fcm.googleapis.com/fcm/send/" + parts[2]).put("keys", keys);
        Net.ask(c, "/api/phone", new JSONObject().put("id", Keep.id(c)).put("name", Keep.name()).put("late", true).put("subscription", address));
        Keep.at(c).edit().putString("push_key", key).putLong("push_at", System.currentTimeMillis()).putBoolean("push_late", true).apply();
    }

    static synchronized Seal seal(Context c) throws Exception {
        String secret = Keep.text(c, "seal_secret");
        if (!secret.isEmpty()) return Seal.kept(secret, Keep.text(c, "seal_point"), Keep.text(c, "seal_auth"));
        byte[] auth = new byte[16];
        new SecureRandom().nextBytes(auth);
        Seal made = Seal.fresh(auth);
        Keep.at(c).edit().putString("seal_secret", made.secret).putString("seal_point", Seal.b64(made.point)).putString("seal_auth", Seal.b64(auth)).commit();
        return made;
    }

    /** One question to the phone's Google service, or null. Never on the main thread: the answer comes there. */
    static Bundle google(Context context, int what, boolean oneWay, Bundle data) {
        Context c = context.getApplicationContext();
        for (int attempt = 0; attempt < (oneWay ? 1 : 2); attempt++) {
            CompletableFuture<Bundle> answer = new CompletableFuture<>();
            Messenger back = new Messenger(new Handler(Looper.getMainLooper()) {
                @Override public void handleMessage(Message m) { answer.complete(m.getData().getBoolean("unsupported") ? null : new Bundle(m.getData())); }
            });
            ServiceConnection line = new ServiceConnection() {
                @Override public void onServiceConnected(ComponentName name, IBinder binder) {
                    try {
                        if (!"android.os.IMessenger".equals(binder.getInterfaceDescriptor())) throw new RemoteException("another service");
                        Bundle all = new Bundle();
                        all.putBoolean("oneWay", oneWay);
                        all.putString("pkg", c.getPackageName());
                        all.putBundle("data", data);
                        Message m = Message.obtain();
                        m.what = what;
                        m.arg1 = 1;
                        m.replyTo = back;
                        m.setData(all);
                        new Messenger(binder).send(m);
                    } catch (RemoteException e) { answer.complete(null); }
                }
                @Override public void onServiceDisconnected(ComponentName name) { answer.complete(null); }
                @Override public void onNullBinding(ComponentName name) { answer.complete(null); }
                @Override public void onBindingDied(ComponentName name) { answer.complete(null); }
            };
            boolean bound = false;
            try {
                bound = c.bindService(new Intent("com.google.android.c2dm.intent.REGISTER").setPackage("com.google.android.gms"), line, Context.BIND_AUTO_CREATE);
                Bundle got = bound ? answer.get(oneWay ? 3 : 10, TimeUnit.SECONDS) : null;
                if (got != null) return got;
            } catch (Exception e) {
                Log.w("XENIO", "Google's service: " + e.getClass().getSimpleName());
            } finally {
                try { c.unbindService(line); } catch (IllegalArgumentException e) { /* it never was */ }
            }
        }
        return null;
    }
}
