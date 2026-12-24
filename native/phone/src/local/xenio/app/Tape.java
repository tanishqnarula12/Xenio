package local.xenio.app;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** What you say after XENIO's name, from the name itself on: whoever speaks on without a pause loses no word. */
final class Tape {
    static final int RATE = 16_000;
    private static final int BEFORE = RATE * 11 / 10, TAIL = 240;  // the name with the moment it takes to know it; and its last sound, which is not yet what you want
    private short[] all = new short[RATE * 8];
    private int n;
    private long after;
    private final Words.Hush hush = new Words.Hush();
    private float level;

    /** Nobody called yet: only the last second is kept, and only here. */
    void before(short[] now, int count) {
        add(now, count);
        if (n > BEFORE) { System.arraycopy(all, n - BEFORE, all, 0, BEFORE); n = BEFORE; }
    }

    void forget() { n = 0; }

    void begin() { after = 0; level = 0; hush.begin(); }

    /** You think about this answer: it waits longer (Words.Hush). */
    void calm() { hush.calm(); }

    /** True when you have said something and stopped. */
    boolean more(short[] now, int count) {
        add(now, count);
        after += count;
        int loud = 0;
        for (int i = 0; i < count; i++) loud = Math.max(loud, Math.abs(now[i]));
        level = Math.min(1f, loud / 9000f);
        return ms() > TAIL && hush.over(loud, ms());
    }

    private void add(short[] now, int count) {
        if (n + count > all.length) all = Arrays.copyOf(all, Math.max(n + count, all.length * 2));
        System.arraycopy(now, 0, all, n, count);
        n += count;
    }

    /** Since the name. */
    long ms() { return after * 1000 / RATE; }

    boolean spoke() { return hush.spoke(); }

    float level() { return level; }

    short[] sound() { return Arrays.copyOf(all, n); }

    byte[] wav() {
        ByteBuffer out = ByteBuffer.allocate(44 + n * 2).order(ByteOrder.LITTLE_ENDIAN);
        out.put("RIFF".getBytes(StandardCharsets.US_ASCII)).putInt(36 + n * 2).put("WAVEfmt ".getBytes(StandardCharsets.US_ASCII)).putInt(16).putShort((short) 1).putShort((short) 1)
                .putInt(RATE).putInt(RATE * 2).putShort((short) 2).putShort((short) 16).put("data".getBytes(StandardCharsets.US_ASCII)).putInt(n * 2);
        for (int i = 0; i < n; i++) out.putShort(all[i]);
        return out.array();
    }
}
