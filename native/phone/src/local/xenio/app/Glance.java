package local.xenio.app;

import android.animation.ValueAnimator;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.SystemClock;
import android.text.format.DateFormat;
import android.text.format.DateUtils;
import android.view.View;
import android.widget.RemoteViews;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The widgets, drawn in dots and in the colours of your home screen: your day, what is next, your letters to companies, your streak, and XENIO to talk to.
 * They ask the server every half hour, after each notification, when you leave the app and when something that they show has begun.
 */
public final class Glance extends JobService {
    private static final int REGULAR = 1, NOW = 2, BEGINS = 3, FRAMES = 16;
    private static final Class<?>[] TELL = {Day.class, Next.class, Letters.class, Streak.class, Talk.class};

    static void plan(Context c) {
        JobScheduler all = c.getSystemService(JobScheduler.class);
        if (all.getPendingJob(REGULAR) == null)
            all.schedule(new JobInfo.Builder(REGULAR, new ComponentName(c, Glance.class)).setPeriodic(30 * 60_000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    static void soon(Context c) {
        if (!seen(c)) return;  // nobody looks
        c.getSystemService(JobScheduler.class).schedule(new JobInfo.Builder(NOW, new ComponentName(c, Glance.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setOverrideDeadline(3000).build());
    }

    private static boolean seen(Context c) { for (Class<?> w : TELL) if (ids(c, w).length > 0) return true; return false; }

    @Override public boolean onStartJob(JobParameters job) {
        boolean seen = seen(this), old = job.getJobId() == REGULAR && System.currentTimeMillis() - Keep.at(this).getLong("push_at", 0) > 7 * 86400_000L;
        if (!seen && !old) return false;  // nobody looks, and the address is a fresh one
        Net.WORK.execute(() -> {
            if (seen) try { Keep.put(this, "glance", Net.ask(this, "/api/glance", null).toString()); } catch (Exception e) { /* what was known stays */ }
            if (old) Push.join(this, false);
            draw(this);
            jobFinished(job, false);
        });
        return true;
    }

    @Override public boolean onStopJob(JobParameters job) { return false; }

    private static int[] ids(Context c, Class<?> which) { return AppWidgetManager.getInstance(c).getAppWidgetIds(new ComponentName(c, which)); }

    private static PendingIntent open(Context c, String place, int n) {
        return PendingIntent.getActivity(c, n, new Intent(c, MainActivity.class).setAction("widget." + place).putExtra("place", place).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    /** From the app: "put it on my home screen". The phone asks you first. */
    static boolean pin(Context c, String which) {
        for (Class<?> w : TELL) if (w.getSimpleName().equalsIgnoreCase(which)) return AppWidgetManager.getInstance(c).requestPinAppWidget(new ComponentName(c, w), null, null);
        return false;
    }

    // ---- what they show ----

    static synchronized void draw(Context c) {
        JSONObject now;
        try { now = new JSONObject(Keep.text(c, "glance")); } catch (JSONException e) { now = new JSONObject(); }
        List<JSONObject> coming = new ArrayList<>();
        JSONArray all = now.optJSONArray("next");
        for (int i = 0; all != null && i < all.length(); i++) if (all.optJSONObject(i) != null && at(all.optJSONObject(i)) > System.currentTimeMillis()) coming.add(all.optJSONObject(i));
        put(c, Day.class, () -> new RemoteViews(c.getPackageName(), R.layout.day), now, coming, Glance::day);
        put(c, Next.class, () -> new RemoteViews(c.getPackageName(), R.layout.next), now, coming, Glance::next);
        put(c, Letters.class, () -> new RemoteViews(c.getPackageName(), R.layout.pill), now, coming, Glance::letters);
        put(c, Streak.class, () -> new RemoteViews(c.getPackageName(), R.layout.pill), now, coming, Glance::streak);
        put(c, Talk.class, () -> new RemoteViews(c.getPackageName(), R.layout.talk), now, coming, Glance::talk);
        if (!coming.isEmpty() && (ids(c, Day.class).length > 0 || ids(c, Next.class).length > 0)) {  // when it begins, something else is next
            long left = Math.max(1000, at(coming.get(0)) - System.currentTimeMillis() + 2000);
            c.getSystemService(JobScheduler.class).schedule(new JobInfo.Builder(BEGINS, new ComponentName(c, Glance.class)).setMinimumLatency(left).setOverrideDeadline(left + 60_000).build());
        }
    }

    private interface Made { RemoteViews views(); }

    private interface Filled { void in(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming); }

    private static void put(Context c, Class<?> which, Made made, JSONObject now, List<JSONObject> coming, Filled how) {
        int[] ids = ids(c, which);
        if (ids.length == 0) return;
        RemoteViews v = made.views();
        how.in(c, v, now, coming);
        AppWidgetManager.getInstance(c).updateAppWidget(ids, v);
    }

    private static long at(JSONObject x) { return (long) (x.optDouble("at", 0) * 1000); }

    /** "16:00", or "4:00" on a phone that counts to twelve. */
    private static String clock(Context c, long when) {
        Calendar t = Calendar.getInstance();
        t.setTimeInMillis(when);
        int h = t.get(Calendar.HOUR_OF_DAY), m = t.get(Calendar.MINUTE);
        return (DateFormat.is24HourFormat(c) ? (h < 10 ? "0" : "") + h : "" + (h % 12 == 0 ? 12 : h % 12)) + ":" + (m < 10 ? "0" : "") + m;
    }

    private static String day(Context c, long when) {
        if (DateUtils.isToday(when)) return "Today";
        if (DateUtils.isToday(when - DateUtils.DAY_IN_MILLIS)) return "Tomorrow";
        return DateUtils.formatDateTime(c, when, DateUtils.FORMAT_SHOW_WEEKDAY);
    }

    /** How long it still is: the phone counts it down by itself, second by second. Further away than half a day: which day. */
    private static void counts(Context c, RemoteViews v, long when) {
        long left = when - System.currentTimeMillis();
        boolean near = left < 12 * 3600_000L;
        v.setViewVisibility(R.id.count, near ? View.VISIBLE : View.GONE);
        v.setViewVisibility(R.id.when, near ? View.GONE : View.VISIBLE);
        if (near) { v.setChronometerCountDown(R.id.count, true); v.setChronometer(R.id.count, SystemClock.elapsedRealtime() + left, "in %s", true); }
        else { v.setChronometer(R.id.count, SystemClock.elapsedRealtime(), null, false); v.setTextViewText(R.id.when, day(c, when)); }
    }

    private static void day(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming) {
        JSONArray needs = now.optJSONArray("needs");
        JSONObject streak = now.optJSONObject("streak"), out = now.optJSONObject("out");
        int n = now.optInt("n"), letters = now.optInt("letters");
        boolean known = now.has("at"), today = !coming.isEmpty() && at(coming.get(0)) - System.currentTimeMillis() < 24 * 3600_000L, open = streak != null && !streak.optBoolean("done");
        v.setOnClickPendingIntent(R.id.all, open(c, "today", 11));
        v.setOnClickPendingIntent(R.id.mic, open(c, "talk", 12));
        v.removeAllViews(R.id.needs);
        v.setViewVisibility(R.id.count, View.GONE);
        v.setViewVisibility(R.id.when, View.GONE);
        Dots hero;
        if (n > 0) {
            hero = Dots.panel(n > 99 ? "99" : "" + n, 15, 11, Dots.RED);
            for (int i = 0; needs != null && i < needs.length(); i++) line(c, v, needs.optJSONObject(i).optString("title"), needs.optJSONObject(i).optString("detail"));
            for (JSONObject x : coming.subList(0, Math.min(2, coming.size()))) line(c, v, x.optString("title"), day(c, at(x)) + ", " + clock(c, at(x)));
        } else if (today) {
            hero = Dots.panel(clock(c, at(coming.get(0))), 27, 11, Dots.ON);
            line(c, v, coming.get(0).optString("title"), "");
            counts(c, v, at(coming.get(0)));
        } else {
            hero = known && !open ? new Dots(15, 11, Dots.OFF).sign(Dots.CHECK, 3, 2, Dots.ON) : known ? Dots.panel("" + streak.optInt("n"), 15, 11, Dots.ON) : Dots.panel("-", 15, 11, Dots.ON);
            line(c, v, !known ? "Open XENIO once" : open ? "Your streak is still open today" : "Nothing needs you", !known ? "Then your day stands here" : now.optString("line", ""));
        }
        v.setImageViewBitmap(R.id.hero, picture(c, hero, 14));
        v.setContentDescription(R.id.hero, n > 0 ? n + " need you" : today ? "Next at " + clock(c, at(coming.get(0))) : "Your day");
        chip(c, v, R.id.a, R.id.a_n, letters, letters > 0 ? Dots.RED : Dots.ON, known, open(c, "mail", 21));
        chip(c, v, R.id.b, R.id.b_n, out == null ? 0 : out.optInt("sent"), Dots.ON, out != null, open(c, "mail", 22));
        chip(c, v, R.id.c, R.id.c_n, streak == null ? 0 : streak.optInt("n"), open ? Dots.RED : Dots.ON, streak != null, open(c, "today", 23));
    }

    private static void chip(Context c, RemoteViews v, int all, int number, int n, byte tone, boolean known, PendingIntent press) {
        v.setImageViewBitmap(number, picture(c, Dots.plain(known ? "" + Math.min(999, n) : "-", tone), 9));
        v.setContentDescription(number, known ? "" + n : "not known yet");
        v.setOnClickPendingIntent(all, press);
    }

    private static void line(Context c, RemoteViews into, String title, String detail) {
        RemoteViews one = new RemoteViews(c.getPackageName(), R.layout.need);
        one.setTextViewText(R.id.title, title);
        one.setTextViewText(R.id.detail, detail);
        one.setViewVisibility(R.id.detail, detail.isEmpty() ? View.GONE : View.VISIBLE);
        into.addView(R.id.needs, one);
    }

    private static void next(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming) {
        JSONObject x = coming.isEmpty() ? null : coming.get(0);
        v.setTextViewText(R.id.title, x == null ? now.has("at") ? "Nothing ahead" : "Open XENIO once" : x.optString("title"));
        v.setImageViewBitmap(R.id.hero, picture(c, x == null ? Dots.panel("FREE", 27, 11, Dots.ON) : Dots.panel(clock(c, at(x)), 27, 11, Dots.ON), 16));
        v.setContentDescription(R.id.hero, x == null ? "Free" : day(c, at(x)) + " at " + clock(c, at(x)));
        if (x != null) counts(c, v, at(x)); else { v.setViewVisibility(R.id.count, View.GONE); v.setViewVisibility(R.id.when, View.GONE); }
        v.setOnClickPendingIntent(R.id.all, open(c, x != null && x.optString("what").equals("reminder") ? "reminders" : x != null && x.optString("what").equals("plan") ? "plan" : "today", 24));
    }

    private static void letters(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming) {
        JSONObject out = now.optJSONObject("out");
        int all = out == null ? 0 : out.optInt("all"), sent = out == null ? 0 : out.optInt("sent"), answered = out == null ? 0 : out.optInt("answered");
        v.setImageViewBitmap(R.id.hero, picture(c, all == 0 ? Dots.plain("- - -", Dots.OFF) : Dots.people(all, sent, answered, 5, 100), 16));
        v.setContentDescription(R.id.hero, all == 0 ? "No letters to companies are on their way" : sent + " of " + all + " written to, " + answered + " answered");
        v.setOnClickPendingIntent(R.id.all, open(c, "mail", 25));
    }

    private static void streak(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming) {
        JSONObject s = now.optJSONObject("streak");
        v.setImageViewBitmap(R.id.hero, picture(c, Dots.streak(s == null ? 0 : s.optInt("n"), s != null && s.optBoolean("done")), 18));
        v.setContentDescription(R.id.hero, s == null ? "Your streak is not known yet" : s.optInt("n") + " days" + (s.optBoolean("done") ? ", today is done" : ", today is still open"));
        v.setOnClickPendingIntent(R.id.all, open(c, "today", 26));
    }

    private static void talk(Context c, RemoteViews v, JSONObject now, List<JSONObject> coming) {
        v.removeAllViews(R.id.orb);
        int frames = ValueAnimator.areAnimatorsEnabled() ? FRAMES : 1;
        for (int i = 0; i < frames; i++) {
            RemoteViews one = new RemoteViews(c.getPackageName(), R.layout.frame);
            one.setImageViewBitmap(R.id.hero, picture(c, Dots.orb(23, i / (double) FRAMES), 9));
            v.addView(R.id.orb, one);
        }
        int n = now.optInt("n");
        v.setViewVisibility(R.id.badge, n > 0 ? View.VISIBLE : View.GONE);
        v.setTextViewText(R.id.badge, "" + n);
        v.setOnClickPendingIntent(R.id.all, open(c, "talk", 13));
    }

    /** ``each``: pixels from one dot to the next. The launcher fits it into the widget. */
    private static Bitmap picture(Context c, Dots d, int each) {
        Bitmap out = Bitmap.createBitmap(d.w * each, d.h * each, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(out);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        int[] colours = {0, c.getColor(R.color.w_off), c.getColor(R.color.w_ink), c.getColor(R.color.w_red)};
        for (int i = 0; i < d.tone.length; i++) {
            if (d.tone[i] == Dots.NONE) continue;
            paint.setColor(colours[d.tone[i]]);
            canvas.drawCircle((i % d.w + 0.5f) * each, (i / d.w + 0.5f) * each, each * 0.46f * d.size[i], paint);
        }
        return out;
    }

    /** What every one of them does: it is drawn from what is known, and then asks. */
    private static void shown(Context c) { draw(c); plan(c); soon(c); }

    /** Your day: what needs you, or what is next, and three numbers to touch. */
    public static final class Day extends AppWidgetProvider { @Override public void onUpdate(Context c, AppWidgetManager all, int[] which) { shown(c); } }

    /** What comes next, and how long it still is. */
    public static final class Next extends AppWidgetProvider { @Override public void onUpdate(Context c, AppWidgetManager all, int[] which) { shown(c); } }

    /** Your letters to companies: each company is a dot. */
    public static final class Letters extends AppWidgetProvider { @Override public void onUpdate(Context c, AppWidgetManager all, int[] which) { shown(c); } }

    /** Your DSA streak. */
    public static final class Streak extends AppWidgetProvider { @Override public void onUpdate(Context c, AppWidgetManager all, int[] which) { shown(c); } }

    /** XENIO itself: one touch, and it listens. */
    public static final class Talk extends AppWidgetProvider { @Override public void onUpdate(Context c, AppWidgetManager all, int[] which) { shown(c); } }
}
