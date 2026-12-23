package local.xenio.app;

/**
 * Is that a song? Android also says "music plays" for an app that only holds the speaker open, and for XENIO's own voice. So it counts once it was really heard, for two seconds,
 * and until it was silent for a while. On a phone that lets no app feel its sound, Android's word has to do.
 */
final class Song {
    static final long LONG_ENOUGH = 2000, GAP = 1500, QUIET = 6000, AFTER_VOICE = 1500;
    /** This phone lets its sound be felt: known from the first time that anything was, also XENIO's own voice. */
    boolean feels;
    private boolean on;
    private long first = -1, last = -1, voice = -AFTER_VOICE;

    Song(boolean feels) { this.feels = feels; }

    void forget() { on = false; first = last = -1; }

    /** ``swing``: how far the sound went just now, 0..128. ``own``: XENIO is speaking. */
    void sound(long now, int swing, boolean own) {
        if (swing <= 1) return;
        feels = true;
        if (own || now - voice < AFTER_VOICE) return;
        if (last < 0 || now - last > GAP && !on) first = now;
        last = now;
    }

    /** ``active``: Android says that music plays. */
    boolean plays(long now, boolean active, boolean own) {
        if (own) voice = now;
        if (!active || own) { forget(); return false; }
        if (!feels) return now - voice >= AFTER_VOICE;
        on = last >= 0 && now - last < QUIET && (on || last - first >= LONG_ENOUGH);
        return on;
    }
}
