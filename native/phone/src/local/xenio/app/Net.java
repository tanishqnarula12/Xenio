package local.xenio.app;

import android.content.Context;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONException;
import org.json.JSONObject;

/** Questions to your own server, over your private network. Never on the main thread. */
final class Net {
    static final ExecutorService WORK = Executors.newCachedThreadPool();

    private Net() { }

    static JSONObject ask(Context c, String path, JSONObject body) throws IOException {
        IOException last = null;
        for (int i = 0; i < 2; i++) {  // the first question after a while wakes Tailscale up
            try { return once(c, path, body); } catch (Said e) { throw e; } catch (IOException e) { last = e; }
        }
        throw last;
    }

    /** The server answered, and it was a no. */
    static final class Said extends IOException { Said(String why) { super(why); } }

    private static volatile long mute;

    /** May the server be asked for its voice while you two talk? Not again for a while after it said that it has none. */
    static boolean live() { return System.currentTimeMillis() > mute; }

    /** Does this device of yours answer? */
    static boolean there(String host) {
        HttpURLConnection line = null;
        try {
            line = (HttpURLConnection) new URL("https://" + host + "/favicon.svg").openConnection();
            line.setConnectTimeout(5000);
            line.setReadTimeout(5000);
            line.setInstanceFollowRedirects(false);
            return line.getResponseCode() == 200;
        } catch (IOException e) { return false; } finally { if (line != null) line.disconnect(); }
    }

    static final int GOT = 1, LATER = 0, NEVER = -1;

    /** XENIO's own voice saying ``text``, into a file. LATER: not this time, so ask again. NEVER: it cannot say this, the phone's voice has to. */
    static int sound(Context c, String text, boolean live, File into) {
        for (int i = 0; i < (live ? 1 : 2); i++) {  // a line that broke is tried once more: a sentence in the middle is worth it
            HttpURLConnection line = null;
            boolean whole = false;
            try {
                JSONObject body = new JSONObject().put("text", text);
                if (live) body.put("live", true);
                line = post(c, "/api/voice", "application/json", body.toString().getBytes(StandardCharsets.UTF_8), live ? 20000 : 45000);
                int status = line.getResponseCode();
                if (status == 422 || status == 503) {
                    if (live && status == 503) mute = System.currentTimeMillis() + 15_000;
                    return NEVER;
                }
                if (status != 200) return LATER;
                int voice = line.getHeaderFieldInt("X-Voice", -1);  // the one that you chose: this phone's own mouth speaks with it too
                if (voice >= 0 && voice != Keep.at(c).getInt("voice_sid", Speaker.HEART)) Keep.at(c).edit().putInt("voice_sid", voice).apply();
                int all = 0;
                try (InputStream in = line.getInputStream(); FileOutputStream out = new FileOutputStream(into)) {
                    byte[] some = new byte[8192];
                    for (int n; (n = in.read(some)) > 0; all += n) out.write(some, 0, n);
                }
                whole = true;
                return all > 100 ? GOT : LATER;
            } catch (JSONException e) {
                return NEVER;
            } catch (IOException e) { /* once more */ } finally {
                if (line != null && !whole) line.disconnect();  // the next piece comes over the same line, without a new greeting
            }
        }
        return LATER;
    }

    interface Step { void is(JSONObject what); }

    /** What you said, as sound. ``step`` hears what XENIO is doing, off the main thread; back comes the end: its answer. The same ``key`` is the same question. */
    static JSONObject talk(Context c, byte[] heard, String key, Step step) throws IOException {
        IOException last = null;
        for (int i = 0; i < 2; i++) {
            HttpURLConnection line = null;
            try {
                line = post(c, "/api/talk?call=1&key=" + key, "audio/mp4", heard, 60000);
                if (line.getResponseCode() != 200) throw new Said(new JSONObject(read(line.getErrorStream())).optString("error", "That did not work"));
                BufferedReader in = new BufferedReader(new InputStreamReader(line.getInputStream(), StandardCharsets.UTF_8));
                for (String one; (one = in.readLine()) != null; ) {
                    if (one.isEmpty()) continue;
                    JSONObject what = new JSONObject(one);
                    if (what.optBoolean("over")) return what;
                    step.is(what);
                }
                last = new IOException("the line broke");
            } catch (Said e) { throw e; } catch (JSONException e) { throw new Said("That was not XENIO"); } catch (IOException e) { last = e; } finally { if (line != null) line.disconnect(); }
        }
        throw last;
    }

    private static HttpURLConnection post(Context c, String path, String kind, byte[] data, int patience) throws IOException {
        String home = "https://" + Keep.host(c);
        HttpURLConnection line = (HttpURLConnection) new URL(home + path).openConnection();
        line.setConnectTimeout(8000);
        line.setReadTimeout(patience);
        line.setInstanceFollowRedirects(false);
        line.setDoOutput(true);
        line.setRequestProperty("Origin", home);
        line.setRequestProperty("Content-Type", kind);
        line.setFixedLengthStreamingMode(data.length);
        try { line.getOutputStream().write(data); } catch (IOException e) { line.disconnect(); throw e; }
        return line;
    }

    private static JSONObject once(Context c, String path, JSONObject body) throws IOException {
        String home = "https://" + Keep.host(c);
        HttpURLConnection line = (HttpURLConnection) new URL(home + path).openConnection();
        try {
            line.setConnectTimeout(8000);
            line.setReadTimeout(20000);
            line.setInstanceFollowRedirects(false);
            if (body != null) {
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                line.setDoOutput(true);
                line.setRequestProperty("Origin", home);
                line.setRequestProperty("Content-Type", "application/json");
                line.setFixedLengthStreamingMode(data.length);
                line.getOutputStream().write(data);
            }
            int status = line.getResponseCode();
            JSONObject said = new JSONObject(read(status == 200 ? line.getInputStream() : line.getErrorStream()));
            if (status != 200) throw new Said(said.optString("error", "Your server answered " + status));
            return said;
        } catch (JSONException e) {
            throw new Said("That was not XENIO");
        } finally {
            line.disconnect();
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "{}";
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] some = new byte[8192];
        for (int n; (n = in.read(some)) > 0; ) { out.write(some, 0, n); if (out.size() > 4_000_000) throw new IOException("too much"); }
        return out.toString("UTF-8");
    }
}
