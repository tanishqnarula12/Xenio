package local.xenio.app;

import android.app.DownloadManager;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import com.k2fsa.sherpa.onnx.LibraryLoader;
import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.security.DigestInputStream;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * XENIO's own voice on this phone, for when your server cannot be reached: fetched once when you ask for it, checked, tried, and only used when this phone is quick enough for it.
 * Kept in "mouth": "" | "get" | "unpack" | "try" | "on" | "slow" | "no". Android's own download service fetches it, so that it goes on when the app is closed or the line breaks.
 */
final class Mouth {
    private static final String FROM = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2", RIGHT = "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653";
    private static final long SIZE = 132_353_410L, ROOM = 330_000_000L, RESTS = 240_000;
    private static final float TALKS = 1.2f, READS = 0.6f;  // seconds of speech in one second of work: enough for a talk, and for a short note that may take its time
    private static final int SHORT = 300;
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();
    private static final Handler LATER = new Handler(Looper.getMainLooper());
    private static final Runnable REST = () -> WORK.execute(Mouth::rest);
    private static volatile boolean working, loads;
    private static Speaker speaker;

    private Mouth() { }

    private static File folder(Context c) { return new File(c.getNoBackupFilesDir(), "voice"); }

    private static File packed(Context c) { File at = c.getExternalFilesDir(null); return at == null ? null : new File(at, "voice.tar.bz2"); }

    private static String is(Context c) { return Keep.text(c, "mouth"); }

    private static void now(Context c, String state, String why) { Keep.at(c).edit().putString("mouth", state).putString("mouth_why", why).commit(); }  // kept before anything goes on: the engine may end the app

    static boolean possible() { return Arrays.asList(Build.SUPPORTED_64_BIT_ABIS).contains("arm64-v8a"); }

    private static float speed(Context c) { return Keep.at(c).getFloat("mouth_speed", 0); }

    /** May it say this? ``quick``: you two are talking, so there may be no gaps. */
    static boolean can(Context c, boolean quick, String text) { return is(c).equals("on") && (speed(c) >= TALKS || !quick && text.length() <= SHORT) && Words.english(text); }

    /** It is slower than it speaks: all of it is made before it begins. */
    static boolean slow(Context c) { return speed(c) < TALKS; }

    /** Makes the sound. Never on the main thread. */
    static boolean make(Context c, String text, File into) {
        try { return WORK.submit(() -> say(c, text, into)).get(); } catch (Exception e) { return false; }
    }

    private static boolean say(Context c, String text, File into) {
        try {
            LATER.removeCallbacks(REST);
            byte[] made = load(c).say(Words.said(text), Keep.at(c).getInt("voice_sid", Speaker.HEART));
            LATER.postDelayed(REST, RESTS);
            if (made.length == 0) return false;
            Files.write(into.toPath(), made);
            return true;
        } catch (Throwable e) {
            Log.w("XENIO", "its own voice did not work: " + e.getClass().getSimpleName());
            now(c, "no", "It did not work on this phone.");
            return false;
        }
    }

    private static Speaker load(Context c) {
        if (speaker != null) return speaker;
        loads = true;
        Keep.at(c).edit().putBoolean("mouth_loads", true).commit();  // stays when the app ends in the middle of this: see look
        try {
            LibraryLoader.setAutoLoadEnabled(false);
            System.loadLibrary("sherpa-onnx-jni");
            return speaker = new Speaker(folder(c).getPath(), Math.max(2, Math.min(4, Runtime.getRuntime().availableProcessors() / 2)));
        } finally {
            Keep.at(c).edit().putBoolean("mouth_loads", false).commit();
            loads = false;
        }
    }

    /** It takes about 300 MB of memory, so it does not stay for long. */
    private static void rest() { if (speaker != null) { speaker.release(); speaker = null; } }

    // ---- getting it ----

    /** You pressed the button. After what is still going on, so that taking it off and fetching it again do not cross. */
    static void get(Context c) {
        try { WORK.submit(() -> fetch(c)).get(); } catch (Exception e) { now(c, "no", "It could not begin."); }
    }

    private static void fetch(Context c) {
        if (is(c).equals("get") || is(c).equals("on")) return;
        if (!possible()) { now(c, "no", "This phone's processor cannot do it."); return; }
        if (new File(folder(c), "whole").exists()) { now(c, "try", ""); look(c); return; }
        File to = packed(c);
        if (to == null || c.getNoBackupFilesDir().getUsableSpace() < ROOM) { now(c, "no", "It needs 330 MB of room while it is unpacked. Make some, then try again."); return; }
        if (to.exists() && !to.delete()) { now(c, "no", "The old file could not be put away."); return; }
        try {
            long id = c.getSystemService(DownloadManager.class).enqueue(new DownloadManager.Request(Uri.parse(FROM)).setTitle("XENIO's voice").setDescription("So that it also sounds like XENIO without the internet")
                    .setDestinationInExternalFilesDir(c, null, to.getName()).setAllowedOverRoaming(false).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE));
            Keep.at(c).edit().putLong("mouth_id", id).commit();
            now(c, "get", "");
        } catch (RuntimeException e) { now(c, "no", "Your phone's download service is switched off."); }
    }

    /** Not any more, or not at all: its files go. */
    static void drop(Context c) {
        if (working) return;
        if (is(c).equals("get")) try { c.getSystemService(DownloadManager.class).remove(Keep.at(c).getLong("mouth_id", -1)); } catch (RuntimeException e) { /* it is gone */ }
        now(c, "", "");
        WORK.execute(() -> { rest(); gone(folder(c)); File p = packed(c); if (p != null) gone(p); });
    }

    private static void gone(File f) {
        File[] all = f.listFiles();
        if (all != null) for (File x : all) gone(x);
        if (f.exists() && !f.delete()) f.deleteOnExit();
    }

    /** Goes on with what was begun: asked when the app opens, and each second while you look at its row in the settings. */
    static void look(Context c) {
        String is = is(c);
        if (Keep.at(c).getBoolean("mouth_loads", false) && !loads) {  // the last time it was loaded, the app ended there
            Keep.at(c).edit().putBoolean("mouth_loads", false).commit();
            now(c, "no", "Your phone has too little memory for it.");
            return;
        }
        if (is.equals("get")) {
            long[] got = got(c);
            if (got[0] == DownloadManager.STATUS_SUCCESSFUL) now(c, is = "unpack", "");
            else if (got[0] == DownloadManager.STATUS_FAILED || got[0] == 0) { now(c, "no", got[0] == 0 ? "The download was stopped." : got[3] == DownloadManager.ERROR_INSUFFICIENT_SPACE ? "There is no room for it on this phone." : "The download broke off. Try it again on a better line."); return; }
        }
        if (working || !is.equals("unpack") && !is.equals("try")) return;
        working = true;
        WORK.execute(() -> {
            try {
                if (is(c).equals("unpack")) unpack(c);
                if (is(c).equals("try")) test(c);
            } catch (IOException e) {
                Log.w("XENIO", "its voice was not unpacked: " + e.getMessage());
                gone(folder(c));
                now(c, "no", "What came was not whole. Try it again.");
            } catch (Throwable e) {
                Log.w("XENIO", "its voice does not run: " + e.getClass().getSimpleName());
                now(c, "no", "It does not run on this phone.");
            } finally { working = false; }
        });
    }

    private static void unpack(Context c) throws IOException {
        File from = packed(c), to = folder(c);
        if (from == null || !from.isFile()) throw new IOException("it is gone");
        gone(to);
        Files.createDirectories(to.toPath());
        MessageDigest sum;
        try { sum = MessageDigest.getInstance("SHA-256"); } catch (GeneralSecurityException e) { throw new IOException(e); }
        try (InputStream in = new DigestInputStream(new BufferedInputStream(new FileInputStream(from), 1 << 16), sum)) {
            Unpack.all(in, to, Speaker::needs);
            byte[] rest = new byte[8192];
            while (in.read(rest) >= 0) { /* to its end: the sum is over all of it */ }
        }
        StringBuilder said = new StringBuilder();
        for (byte b : sum.digest()) said.append(String.format("%02x", b));
        if (!said.toString().equals(RIGHT)) throw new IOException("it is not the right one");
        Files.write(new File(to, "whole").toPath(), new byte[0]);
        gone(from);
        now(c, "try", "");
    }

    private static void test(Context c) {
        float speed = load(c).speed();
        LATER.postDelayed(REST, RESTS);
        Keep.at(c).edit().putFloat("mouth_speed", speed).commit();
        if (speed >= READS) { now(c, "on", ""); return; }
        rest();
        gone(folder(c));  // 150 MB for nothing
        now(c, "slow", "");
    }

    /** {state, bytes that came, all bytes, why}; state 0: Android does not know it any more. */
    private static long[] got(Context c) {
        try (Cursor row = c.getSystemService(DownloadManager.class).query(new DownloadManager.Query().setFilterById(Keep.at(c).getLong("mouth_id", -1)))) {
            if (row == null || !row.moveToFirst()) return new long[4];
            return new long[]{row.getLong(row.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)), row.getLong(row.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)),
                    row.getLong(row.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)), row.getLong(row.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))};
        } catch (RuntimeException e) { return new long[4]; }
    }

    /** For the row in the settings (ui/src/cloud/AppSettings.tsx). */
    static JSONObject state(Context c) throws JSONException {
        look(c);
        String is = is(c);
        JSONObject out = new JSONObject().put("is", is).put("why", Keep.text(c, "mouth_why")).put("size", SIZE).put("speed", speed(c)).put("talks", speed(c) >= TALKS).put("can", possible());
        if (is.equals("get")) { long[] got = got(c); out.put("got", Math.max(0, got[1])).put("waits", got[0] == DownloadManager.STATUS_PAUSED || got[0] == DownloadManager.STATUS_PENDING); }
        return out;
    }
}
