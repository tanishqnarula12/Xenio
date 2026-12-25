package local.xenio.app;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** What is said out loud, and in which language. Nothing of Android in here, so it is tested on the Mac. */
final class Words {
    private static final Pattern SECRET = Pattern.compile("\\b(otp|code|passcode|password|pin|cvv)\\b", Pattern.CASE_INSENSITIVE), DIGITS = Pattern.compile("\\d[\\d -]{2,}\\d");
    private static final Pattern LINK = Pattern.compile("https?://\\S+"), PICTURES = Pattern.compile("[\\x{1F000}-\\x{1FAFF}\\x{2600}-\\x{27BF}\\x{FE0F}\\x{200D}]");

    private static final Pattern CODE = Pattern.compile("\\b(otp|one[- ]?time (?:password|passcode|pin|code)|(?:verification|security|log-?in|sign-?in|access|confirmation|auth(?:entication)?|2fa) code|passcode|code is|(?:code|pin|password)(?= ?[:=-] ?\\w?-?\\d)|is your (?:[\\w-]+ ){0,3}(?:code|pin|password))\\b", Pattern.CASE_INSENSITIVE),
            SIX = Pattern.compile("\\b(?:\\d{4,8}|\\d{3}[ -]\\d{3})\\b"), PAID = Pattern.compile("\\b(debited|credited|spent|withdrawn)\\b", Pattern.CASE_INSENSITIVE);

    private Words() { }

    /** A code for signing in or paying: that stays on this phone. (Your bank writes "never share your OTP" under a payment, too: that is no code.) */
    static boolean secret(String text) { return CODE.matcher(text).find() && SIX.matcher(text).find() && !PAID.matcher(text).find(); }

    /** The name of a chat without what is counted behind it: "Family (3 messages)". */
    static String chat(String title) { return title.replaceAll("\\s*\\(\\d+ (?:new )?(?:messages?|chats?)\\)\\s*$", "").trim(); }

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

    // ---- for its own voice on the phone: the same as app/voice/kokoro.py ----

    /** Signs in words, and no little pictures. */
    static String said(String text) {
        String s = text.replace("\u20b9", " rupees ").replace("\u00a3", " pounds ").replace("\u00a5", " yen ").replace("\u00b0", " degrees ").replace("\u00d7", " times ").replaceAll("[\u2192\u2190\u2022\u00b7]", ", ").replace("\u2026", "...");
        StringBuilder out = new StringBuilder();
        s.codePoints().forEach(c -> { if (latin(c) || Character.isLetterOrDigit(c) || marks(c)) out.appendCodePoint(c); else if (Character.isSpaceChar(c)) out.append(' '); });
        return out.toString().replaceAll("[ \t]{2,}", " ").replaceAll("\\s+([,.!?])", "$1").trim();
    }

    private static boolean marks(int c) { int t = Character.getType(c); return t == Character.NON_SPACING_MARK || t == Character.COMBINING_SPACING_MARK || t == Character.ENCLOSING_MARK || t == Character.LETTER_NUMBER || t == Character.OTHER_NUMBER; }

    private static boolean latin(int c) { return c < 0x80 || c >= 0xa0 && c <= 0x24f || c >= 0x2010 && c <= 0x203a || c == 0x20ac; }

    /** It only speaks English: Hindi in its own letters needs Android's voice. */
    static boolean english(String text) { String s = said(text); return !s.isEmpty() && s.codePoints().allMatch(Words::latin); }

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

    /** When have you finished speaking? From how loud it is, about twelve times a second. What counts as quiet is the lowest of the last seconds: a street is never as quiet as a room, and nobody speaks
     *  without a gap. Who has spoken for a while thinks longer between two sentences, so the pause that ends it grows with it. (2026-12-24: a mark that rose while you spoke cut off every long sentence.) */
    static final class Hush {
        private static final long PAUSE = 1200, LONG = 2400;
        /** For an answer that you think about: in an interview. */
        static final long CALM = 3200;
        private final int[] lows = new int[5];
        private int second, loud;
        private float peak;
        private long first, last, calm;
        private boolean spoke;

        void begin() { begin(0); }

        /** ``calm``: at least so many milliseconds of silence, 0 for the usual. */
        void begin(long calm) { this.calm = calm; second = -1; loud = 0; peak = 0; first = last = 0; spoke = false; Arrays.fill(lows, Integer.MAX_VALUE); }

        /** From now on it waits longer. */
        void calm() { calm = CALM; }

        boolean spoke() { return spoke; }

        /** ``now``: 0 to 32767; ``at``: milliseconds since it began. */
        boolean over(int now, long at) {
            if (now > 0) {
                int s = (int) (at / 1000);
                if (s != second) { second = s; lows[s % lows.length] = now; } else lows[s % lows.length] = Math.min(lows[s % lows.length], now);
                int low = Integer.MAX_VALUE;
                for (int x : lows) low = Math.min(low, x);
                float floor = Math.min(low, at < 2000 ? 500 : 3000);
                peak = Math.max(now, peak * 0.99f);
                float mark = Math.max(550, spoke ? Math.min(floor * 3, Math.max(floor * 1.7f, peak * 0.22f)) : floor * 3);
                if (now > mark) { last = at; if (++loud >= 2 && !spoke) { spoke = true; first = at; } } else loud = 0;
            }
            return spoke && at - last > Math.max(calm, Math.min(LONG, PAUSE + Math.max(0, last - first - 4000) / 5));
        }
    }

    /** Between eleven at night and seven in the morning. */
    static boolean night(int hour) { return hour >= 23 || hour < 7; }

    /** The name of your Mac out of its address, when it is a device of the same private network as your server; else "". */
    static String mac(String url, String host) {
        Matcher m = Pattern.compile("https://([a-z0-9-]{1,63})(\\.[a-z0-9-]{1,63}\\.ts\\.net)/?").matcher(url == null ? "" : url);
        int dot = host.indexOf('.');
        return dot > 0 && m.matches() && m.group(2).equals(host.substring(dot)) && !(m.group(1) + m.group(2)).equals(host) ? m.group(1) + m.group(2) : "";
    }

    /** Is this an address of your own private network, and the very server this app was made for? */
    static boolean home(String url, String host) { return url != null && !host.isEmpty() && (url.equals("https://" + host) || url.startsWith("https://" + host + "/")); }
}
