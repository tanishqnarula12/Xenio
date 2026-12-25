package local.xenio.app;

import android.Manifest;
import android.content.ContentValues;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.widget.Toast;
import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import org.json.JSONException;
import org.json.JSONObject;

/** What your Mac's page may ask of the phone (ui/src/cloud/app.ts): the microphone, its name, the way back and a place for a file. Much less than XENIO's own page. */
final class MacBridge {
    final Hearing hearing;
    private final MainActivity app;
    private final MacView mac;

    MacBridge(MainActivity app, MacView mac) { this.app = app; this.mac = mac; hearing = new Hearing(app, this::tell, () -> MainActivity.front && mac.shown()); }

    void tell(String what, Object... more) { mac.script(MainActivity.said(what, more)); }

    @JavascriptInterface public void ready() { app.runOnUiThread(mac::ready); }

    /** Back to XENIO's own page. */
    @JavascriptInterface public void home() { app.runOnUiThread(mac::close); }

    /** Nothing is open on the page: the phone's way back leaves it. */
    @JavascriptInterface public void root(boolean yes) { app.runOnUiThread(() -> mac.root = yes); }

    @JavascriptInterface public void listen(String id, int nobody) { hearing.listen(id, nobody, false); }

    @JavascriptInterface public void listen(String id, int nobody, boolean calm) { hearing.listen(id, nobody, calm); }

    @JavascriptInterface public void enough(String id) { hearing.enough(id); }

    @JavascriptInterface public void deaf(String id) { hearing.deaf(id); }

    @JavascriptInterface public void wake(boolean on) { hearing.name(on); }

    @JavascriptInterface public String info() {
        JSONObject out = new JSONObject();
        try {
            out.put("mac", true).put("name", Keep.name()).put(Keep.WAKE, Keep.is(app, Keep.WAKE)).put("wakes", Wake.can());
            out.put("hears", app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED);
        } catch (JSONException e) { /* said without it */ }
        return out.toString();
    }

    /** "Hey XENIO", on or off. Nothing else of this app is changed from here. */
    @JavascriptInterface public void set(String key, boolean yes) {
        if (key.equals(Keep.WAKE)) Keep.at(app).edit().putBoolean(key, yes).apply();
        app.runOnUiThread(() -> { if (yes) app.microphone(may -> tell("info")); tell("info"); EarService.look(app); });
    }

    /** A file from your Mac, into the phone's downloads. */
    @JavascriptInterface public void save(String name, String kind, String data) {
        String clean = name.replaceAll("[\\\\/:*?\"<>|\\x00-\\x1f]", " ").trim(), file = clean.isEmpty() || clean.startsWith(".") ? "XENIO" + clean : clean;
        Net.WORK.execute(() -> {
            boolean good = false;
            try {
                if (data.length() < 4) throw new IOException("nothing came");
                keep(file, kind.matches("[\\w.+-]+/[\\w.+-]+") ? kind : "application/octet-stream", Base64.decode(data, Base64.DEFAULT));
                good = true;
            } catch (IOException | RuntimeException e) { /* said below */ }
            String said = good ? "Saved in Downloads: " + file : "The phone could not save it";
            app.runOnUiThread(() -> Toast.makeText(app, said, Toast.LENGTH_LONG).show());
        });
    }

    private void keep(String name, String kind, byte[] data) throws IOException {
        if (Build.VERSION.SDK_INT < 29) { Files.write(new File(app.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), name).toPath(), data); return; }
        ContentValues what = new ContentValues();
        what.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        what.put(MediaStore.MediaColumns.MIME_TYPE, kind);
        Uri to = app.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, what);
        if (to == null) throw new IOException("no place");
        try (OutputStream out = app.getContentResolver().openOutputStream(to)) {
            if (out == null) throw new IOException("no place");
            out.write(data);
        }
    }
}
