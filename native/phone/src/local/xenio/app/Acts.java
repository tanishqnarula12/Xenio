package local.xenio.app;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Your yes right on a notification: "Send it", or in your words what should be different. Android asks for your finger or your code first when the phone is locked. */
public final class Acts extends BroadcastReceiver {
    private static final class Done extends IOException { }

    private static final List<String> KNOWN = Arrays.asList("send", "stop", "rewrite", "date_in", "date_out", "heard", "plan_done", "plan_later");

    /** The buttons of a note. False when it has none, or when this Android cannot make sure that it is you: then you open the note. */
    static boolean on(Context c, Notification.Builder made, JSONObject note, int id) {
        JSONArray all = note.optJSONArray("acts");
        if (all == null || all.length() == 0 || Build.VERSION.SDK_INT < 31) return false;
        for (int i = 0; i < Math.min(2, all.length()); i++) {
            JSONObject a = all.optJSONObject(i);
            if (a == null || !KNOWN.contains(a.optString("op")) || a.optString("id").isEmpty()) continue;
            boolean asks = !a.optString("ask").isEmpty();
            Intent does = new Intent(c, Acts.class).setAction("act." + id + "." + i).putExtra("note", note.toString()).putExtra("act", a.toString()).putExtra("shown", id);
            Notification.Action.Builder b = new Notification.Action.Builder(null, a.optString("label"),
                    PendingIntent.getBroadcast(c, id * 31 + i, does, PendingIntent.FLAG_UPDATE_CURRENT | (asks ? PendingIntent.FLAG_MUTABLE : PendingIntent.FLAG_IMMUTABLE))).setAuthenticationRequired(!a.optString("op").startsWith("plan_"));  // your own plan needs no finger
            if (asks) b.addRemoteInput(new RemoteInput.Builder("how").setLabel(a.optString("ask")).build());
            made.addAction(b.build());
        }
        return true;
    }

    @Override public void onReceive(Context context, Intent intent) {
        Context c = context.getApplicationContext();
        JSONObject note, act;
        try {
            note = new JSONObject(intent.getStringExtra("note"));
            act = new JSONObject(intent.getStringExtra("act"));
        } catch (JSONException | NullPointerException e) { return; }
        String op = act.optString("op");
        Bundle said = RemoteInput.getResultsFromIntent(intent);
        String how = said == null || said.getCharSequence("how") == null ? "" : said.getCharSequence("how").toString().trim();
        String words = how.isEmpty() ? act.optString("text") : how;  // for somebody else's chat: yours, or those that XENIO showed you
        if (!KNOWN.contains(op) || op.equals("rewrite") && how.isEmpty() || op.equals("heard") && words.isEmpty()) { Notes.show(c, note, false, true, ""); return; }
        int shown = intent.getIntExtra("shown", 0);
        if (shown == Missed.ID) {  // it was a call that you did not take: from here on it is a note like the others
            Missed.clear(c);
            shown = Notes.id(note);
        }
        int at = shown;
        plain(c, at, note.optString("title"), op.equals("send") || op.equals("heard") ? "Sending it" : op.equals("rewrite") ? "Writing it again" : "One moment", 0);
        PendingResult until = goAsync();
        Net.WORK.execute(() -> {
            String problem = "";
            String[] told = {""};
            try {
                if (op.startsWith("plan_")) {  // something in your plan for the day
                    told[0] = Net.ask(c, "/api/plan", new JSONObject().put("op", op.substring(5)).put("id", act.optString("id"))).optString("said");
                    throw new Done();
                }
                if (op.equals("heard")) { Net.ask(c, "/api/heard", new JSONObject().put("op", "send").put("chat", act.optString("id")).put("text", words)); throw new Done(); }
                JSONObject state = Net.ask(c, "/api/mail", new JSONObject().put("op", op).put("id", act.optString("id")).put("how", how));
                if (op.equals("rewrite")) note.put("draft", draft(state, act.optString("id"), note.optString("draft")));
            } catch (Done e) { /* sent */ } catch (Net.Said e) { problem = e.getMessage(); } catch (IOException | JSONException e) { problem = "Your server did not answer. Look in the app whether it was done."; }
            String no = problem;
            new Handler(Looper.getMainLooper()).post(() -> {
                if (!no.isEmpty()) Notes.show(c, note, false, true, no);
                else if (op.equals("rewrite")) Notes.show(c, note, false, true, "Written again");
                else if (op.startsWith("plan_")) plain(c, at, note.optString("title").replaceFirst("^Now: ", ""), told[0].isEmpty() ? "Done." : told[0], 30_000);
                else plain(c, at, note.optString("title"), op.equals("send") || op.equals("heard") ? "Sent." : op.equals("stop") ? "Stopped. It waits in your mail." : op.equals("date_in") ? "It is in your calendar." : "Left out.", 60_000);
                Glance.soon(c);
                until.finish();
            });
        });
    }

    private static String draft(JSONObject state, String id, String before) {
        JSONArray all = state.optJSONArray("waiting");
        for (int i = 0; all != null && i < all.length(); i++) if (id.equals(all.optJSONObject(i).optString("id"))) return all.optJSONObject(i).optString("body");
        return before;
    }

    /** The same note, with only how far it is. ``gone``: milliseconds after which it leaves by itself, 0: it stays. */
    private static void plain(Context c, int id, String title, String text, long gone) {
        Notification.Builder b = new Notification.Builder(c, "notes").setSmallIcon(R.drawable.x).setColor(Notes.BLUE).setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setOnlyAlertOnce(true).setAutoCancel(true);
        if (gone > 0) b.setTimeoutAfter(gone); else b.setProgress(0, 0, true);
        c.getSystemService(NotificationManager.class).notify(id, b.build());
    }
}
