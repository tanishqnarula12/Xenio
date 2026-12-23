package local.xenio.app;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** What is said out loud, and in which language. Nothing of Android in here, so it is tested on the Mac. */
final class Words {
    private static final Pattern SECRET = Pattern.compile("\\b(otp|code|passcode|password|pin|cvv)\\b", Pattern.CASE_INSENSITIVE), DIGITS = Pattern.compile("\\d[\\d -]{2,}\\d");
    private static final Pattern LINK = Pattern.compile("https?://\\S+"), PICTURES = Pattern.compile("[\\x{1F000}-\\x{1FAFF}\\x{2600}-\\x{27BF}\\x{FE0F}\\x{200D}]");

    private Words() { }

    /** What XENIO worded for your ears; the note itself when it did not, or when that would say a code out loud. */
    static String aloud(String say, String title, String body) {
        String s = clean(say);
        return s.isEmpty() || SECRET.matcher(s).find() && DIGITS.matcher(s).find() ? spoken(title, body) : s;
    }

    /** The note as somebody next to you would hear it: no links, no little pictures, and never a code. */
    static String spoken(String title, String body) {
        String t = clean(title), b = clean(body);
        if (SECRET.matcher(t + " " + b).find() && DIGITS.matcher(t + " " + b).find()) { t = DIGITS.matcher(t).replaceAll("").trim(); b = ""; }
        String all = (t.isEmpty() || t.matches(".*[.!?\u0964:]$") ? t : t + ".") + (b.isEmpty() ? "" : " " + b);
        if (all.length() <= 320) return all.trim();
        int stop = Math.max(Math.max(all.lastIndexOf(". ", 320), all.lastIndexOf("? ", 320)), Math.max(all.lastIndexOf("! ", 320), all.lastIndexOf("\u0964 ", 320)));
        return (stop > 80 ? all.substring(0, stop + 1) : all.substring(0, Math.max(1, all.lastIndexOf(' ', 320)))).trim();
    }

    private static String clean(String text) {
        return PICTURES.matcher(LINK.matcher(text == null ? "" : text).replaceAll("")).replaceAll("").replace("\u2026", ".").replaceAll("\\s+", " ").trim();
    }

    /** Calls that you did not take, on one line: "Acme is interested, Water the plants and 2 more". */
    static String together(List<String> titles) {
        int n = titles.size(), shown = n > 4 ? 3 : n;
        List<String> all = new ArrayList<>(titles.subList(0, shown));
        if (n > shown) all.add((n - shown) + " more");
        return all.size() < 2 ? String.join("", all) : String.join(", ", all.subList(0, all.size() - 1)) + " and " + all.get(all.size() - 1);
    }

    static boolean hindi(String text) {
        int n = 0;
        for (int i = 0; i < text.length(); i++) if (text.charAt(i) >= 0x0900 && text.charAt(i) <= 0x097f) n++;
        return n > text.length() / 4;
    }

    /** A long sentence, cut where one breathes: at a comma. */
    private static List<String> breaths(String text) {
        List<String> out = new ArrayList<>();
        while (text.length() > 90) {
            String near = text.substring(0, 90);
            int cut = Math.max(near.lastIndexOf(", "), Math.max(near.lastIndexOf("; "), near.lastIndexOf(": ")));
            if (cut < 30) break;
            out.add(text.substring(0, cut + 2));
            text = text.substring(cut + 2);
        }
        out.add(text);
        return out;
    }

    /** Short pieces: some voices stop in the middle of a long one. The first two are small, so that the sound is there soon and goes on without a gap. The server cuts the same way (app/mail/aloud.py). */
    static List<String> pieces(String text) {
        List<String> out = new ArrayList<>();
        Matcher m = Pattern.compile("[^.!?\u0964\\n]+[.!?\u0964]*[\"\u201d\u2019)]*\\s*").matcher(text);
        while (m.find()) {
            for (String part : breaths(m.group())) {
                int last = out.size() - 1;
                if (part.trim().isEmpty()) continue;
                if (last >= 0 && out.get(last).length() + part.length() < (last == 0 ? 70 : last == 1 ? 90 : 160)) out.set(last, out.get(last) + part); else out.add(part);
            }
        }
        for (int i = 0; i < out.size(); i++) out.set(i, out.get(i).trim());
        return out;
    }

    /** When have you finished speaking? From how loud it is, about twelve times a second. A noisy street raises the mark, a quiet room lowers it. */
    static final class Hush {
        private static final long PAUSE = 1200;
        private float floor;
        private int loud;
        private long last;
        private boolean spoke;

        void begin() { floor = 0; loud = 0; last = 0; spoke = false; }

        boolean spoke() { return spoke; }

        /** ``now``: 0 to 32767; ``at``: milliseconds since it began. */
        boolean over(int now, long at) {
            if (now <= 0) return spoke && at - last > PAUSE;
            if (floor == 0) floor = Math.min(now, 500);
            else floor = Math.min(3000, now < floor ? (floor + now) / 2 : floor * (spoke ? 1.003f : 1.02f));
            if (now > Math.max(550, floor * 3)) { last = at; if (++loud >= 2) spoke = true; } else loud = 0;
            return spoke && at - last > PAUSE;
        }
    }

    /** Between eleven at night and seven in the morning. */
    static boolean night(int hour) { return hour >= 23 || hour < 7; }

    /** Is this an address of your own private network, and the very server this app was made for? */
    static boolean home(String url, String host) { return url != null && !host.isEmpty() && (url.equals("https://" + host) || url.startsWith("https://" + host + "/")); }
}
