package local.xenio.app;

/** Pictures made of dots, for the widgets: numbers, small signs, an orb, one dot for each company. Only numbers in here and nothing of Android, so it is tried on the Mac. */
final class Dots {
    static final byte NONE = 0, OFF = 1, ON = 2, RED = 3;
    private static final String KEYS = "0123456789:-FREOKWT", GLYPHS =
            "01110100011000110001100011000101110" + "00100011000010000100001000010001110" + "01110100010000100010001000100011111" + "11111000100010000010000011000101110" + "00010001100101010010111110001000010"
            + "11111100001111000001000011000101110" + "00110010001000011110100011000101110" + "11111000010001000100010000100001000" + "01110100011000101110100011000101110" + "01110100011000101111000010001001100"
            + "00000001000010000000001000010000000" + "00000000000000011111000000000000000" + "11111100001000011110100001000010000" + "11110100011000111110101001001010001" + "11111100001000011110100001000011111"
            + "01110100011000110001100011000101110" + "10001100101010011000101001001010001" + "10001100011000110101101011010101010" + "11111001000010000100001000010000100";
    /** One row after the other. "r" is red. */
    static final String[] FLAME = {"...r...", "...rr..", ".r.rrr.", "rr.rrrr", "rrrrrrr", "rrr.rrr", "rr...rr", ".rr.rr."}, CHECK = {"........#", ".......##", "......##.", "#....##..", "##..##...", ".####....", "..##....."};

    final int w, h;
    final byte[] tone;
    /** 0..1: how large each dot is. */
    final float[] size;

    Dots(int w, int h, byte all) {
        this.w = w;
        this.h = h;
        tone = new byte[w * h];
        size = new float[w * h];
        java.util.Arrays.fill(tone, all);
        java.util.Arrays.fill(size, 1);
    }

    void put(int x, int y, byte what) { if (x >= 0 && y >= 0 && x < w && y < h) tone[y * w + x] = what; }

    private static int wide(char c) { return c == ' ' ? 2 : c == ':' ? 1 : 5; }

    static int wide(String text) { int n = -1; for (char c : text.toCharArray()) n += wide(c) + 1; return Math.max(0, n); }

    /** Seven dots high. */
    Dots write(String text, int x, int y, byte what) {
        for (char c : text.toCharArray()) {
            int k = KEYS.indexOf(c);
            for (int i = 0; k >= 0 && i < 35; i++) if (GLYPHS.charAt(k * 35 + i) == '1') put(x + i % 5 - (c == ':' ? 2 : 0), y + i / 5, what);
            x += wide(c) + 1;
        }
        return this;
    }

    Dots sign(String[] rows, int x, int y, byte plain) {
        for (int j = 0; j < rows.length; j++) for (int i = 0; i < rows[j].length(); i++) { char c = rows[j].charAt(i); if (c != '.') put(x + i, y + j, c == 'r' ? RED : plain); }
        return this;
    }

    /** A number or a time in a field of dots that are off: the panel of a small machine. */
    static Dots panel(String text, int w, int h, byte what) { return new Dots(w, h, OFF).write(text, (w - wide(text)) / 2, (h - 7) / 2, what); }

    /** Only the lit ones. */
    static Dots plain(String text, byte what) { return new Dots(Math.max(1, wide(text)), 7, NONE).write(text, 0, 0, what); }

    /** The days of your streak behind a flame; red while today is still open. */
    static Dots streak(int days, boolean done) {
        String n = "" + days;
        Dots d = new Dots(7 + 3 + wide(n), 8, NONE).sign(FLAME, 0, 0, ON).write(n, 10, 1, ON);
        if (done) for (int i = 0; i < d.tone.length; i++) if (d.tone[i] == RED) d.tone[i] = ON;
        return d;
    }

    /** Every company is one dot: red answered, light was written to, dark still waits. More than ``most`` of them: a dot is several. */
    static Dots people(int all, int sent, int answered, double shape, int most) {
        double each = Math.max(1, all / (double) most);
        int n = (int) Math.ceil(all / each), h = Math.max(3, (int) Math.ceil(Math.sqrt(n / shape))), w = Math.max(1, (n + h - 1) / h);
        int red = answered > 0 ? Math.max(1, (int) Math.round(answered / each)) : 0, lit = sent > 0 ? Math.max(Math.max(1, red), (int) Math.round(sent / each)) : red;
        Dots d = new Dots(w, h, NONE);
        for (int i = 0; i < n; i++) d.put(i / h, i % h, i < red ? RED : i < lit ? ON : OFF);  // column by column, as a bar fills
        return d;
    }

    /** XENIO's orb in dots: a lit ball, a light that goes round it and a ring that runs out through it. ``phase`` 0..1, and 1 is 0 again. */
    static Dots orb(int n, double phase) {
        Dots d = new Dots(n, n, NONE);
        double turn = phase * Math.PI * 2, lx = Math.cos(turn) * 0.55, ly = -0.5 + Math.sin(turn) * 0.25, lz = Math.sqrt(Math.max(0, 1 - lx * lx - ly * ly)), mid = (n - 1) / 2.0, edge = mid + 0.35;
        for (int y = 0; y < n; y++) for (int x = 0; x < n; x++) {
            double u = (x - mid) / edge, v = (y - mid) / edge, r = Math.sqrt(u * u + v * v);
            if (r > 1.0) continue;
            double z = Math.sqrt(1 - r * r), light = Math.max(0, u * lx + v * ly + z * lz), wave = 0.5 + 0.5 * Math.cos((r * 1.6 - phase) * Math.PI * 2);
            d.put(x, y, ON);
            d.size[y * n + x] = (float) Math.min(1, 0.16 + 0.62 * light * light + 0.3 * wave * wave * wave * (1 - r * 0.6));
        }
        return d;
    }
}
