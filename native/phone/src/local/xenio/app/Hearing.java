package local.xenio.app;

import android.util.Base64;
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.function.BooleanSupplier;

/** Your voice, for a page: the phone's own recorder loses nothing while the page is busy drawing, and holds no speaker open. And its name, "Hey XENIO", while it has nothing to do. */
final class Hearing {
    interface Page { void tell(String what, Object... more); }

    private final MainActivity app;
    private final Page page;
    private final Ears ears;
    private final Wake wake;
    private String which = "";  // which recording it is

    /** ``mine``: is this page the one that you look at? */
    Hearing(MainActivity app, Page page, BooleanSupplier mine) { this.app = app; this.page = page; ears = new Ears(app); wake = new Wake(app, false, mine, () -> page.tell("wake")); }

    /** ``calm``: you think about this answer. */
    void listen(String id, int nobody, boolean calm) {
        app.runOnUiThread(() -> app.microphone(yes -> {
            which = id;
            if (!yes) { page.tell("ear", "id", id, "is", "denied"); return; }
            int patience = Math.max(2000, Math.min(20_000, nobody));
            Ears.Heard to = new Ears.Heard() {
                @Override public void level(float how) { page.tell("ear", "id", id, "is", "level", "at", Math.round(how * 100) / 100.0); }
                @Override public void done(File said) {
                    if (said == null) { page.tell("ear", "id", id, "is", "silent"); return; }
                    Net.WORK.execute(() -> {
                        try { page.tell("ear", "id", id, "is", "done", "sound", Base64.encodeToString(Files.readAllBytes(said.toPath()), Base64.NO_WRAP)); } catch (IOException e) { page.tell("ear", "id", id, "is", "failed"); }
                    });
                }
            };
            boolean on = wake.take(patience, calm, to);
            if (!on) { wake.aside(); on = ears.listen(patience, calm, to); }
            page.tell("ear", "id", id, "is", on ? "on" : "failed");
        }));
    }

    /** You touched the button: what was said until now counts. */
    void enough(String id) { app.runOnUiThread(() -> { if (which.equals(id)) { ears.enough(); wake.enough(); } }); }

    /** Thrown away. */
    void deaf(String id) { app.runOnUiThread(() -> { if (which.equals(id)) { ears.stop(); wake.stop(); } }); }

    /** The page is put away: nobody listens behind your back. */
    void away() { if (ears.stop() | wake.stop()) page.tell("ear", "id", which, "is", "silent"); }

    /** It is in front again. */
    void back() { wake.go(); }

    /** XENIO has nothing to do: it listens for its name, if you want that. */
    void name(boolean on) { app.runOnUiThread(() -> wake.want(on)); }
}
