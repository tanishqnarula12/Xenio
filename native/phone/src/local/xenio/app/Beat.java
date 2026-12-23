package local.xenio.app;

/**
 * The beats and sixteen bands of a song, from short looks at its sound (the same idea as BeatEar in native/orb/MusicTap.swift). A beat is a kick that rises out of the bass that
 * was there: a song mastered loud has as much bass between the beats as on them, so the rise counts, not the loudness. Nothing of the sound is kept.
 */
final class Beat {
    static final int BANDS = 16;
    /** All 0..1. ``pump``: the bass now, against the song's own loudest. */
    double pump;
    boolean beat;
    final double[] bands = new double[BANDS];
    /** How far the sound went to either side in the last look, 0..128: near nothing means that there is nothing to feel. */
    int swing;

    private final double[] tops = new double[BANDS];
    private double peak, slow, clock, last = -1;
    private boolean armed = true;
    private double[] re = new double[0], im, window;

    /** ``wave``: unsigned bytes with 128 as silence, a power of two of them. ``rate``: samples a second. ``dt``: seconds since the look before. */
    void hear(byte[] wave, int rate, double dt) {
        int n = wave.length;
        if (re.length != n) {
            re = new double[n]; im = new double[n]; window = new double[n];
            for (int i = 0; i < n; i++) window[i] = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / n);
        }
        clock += dt;
        beat = false;
        double sum = 0;
        for (byte b : wave) sum += (b & 255) - 128;
        double middle = sum / n, power = 0;
        swing = 0;
        for (int i = 0; i < n; i++) {
            int raw = (wave[i] & 255) - 128;
            swing = Math.max(swing, Math.abs(raw));
            double x = (raw - middle) / 128;
            power += x * x;
            re[i] = x * window[i];
            im[i] = 0;
        }
        fft(re, im);
        double loud = Math.sqrt(power / n), each = (double) rate / n;
        double bass = tone(45 / each, 130 / each, n);
        peak = Math.max(Math.max(bass, peak * Math.exp(-dt / 5)), 0.012);
        pump = Math.min(1, bass / peak);
        double rise = pump - slow;
        slow += rise * (1 - Math.exp(-dt / (rise > 0 ? 0.16 : 0.09)));
        if (rise < 0.06) armed = true;
        if (armed && rise > 0.2 && bass > 0.01 && clock - last > 0.2) { armed = false; last = clock; beat = true; }
        for (int i = 0; i < BANDS; i++) {
            double hz = 55 * Math.pow(200, i / (BANDS - 1.0)), now = tone(hz / 1.19 / each, hz * 1.19 / each, n);
            tops[i] = Math.max(Math.max(now, tops[i] * Math.exp(-dt / 4)), Math.max(loud * 0.02, 0.004));
            bands[i] = Math.pow(Math.min(1, now / tops[i]), 1.4);
        }
    }

    /** How strong the sound is between two places of the spectrum. Low notes lie closer together than its steps: then what is between two of them counts. */
    private double tone(double from, double to, int n) {
        int a = (int) Math.ceil(from), b = Math.min(n / 2 - 1, (int) Math.floor(to));
        if (a > b) { double at = Math.min(n / 2 - 2.0, (from + to) / 2); int k = (int) at; return size(k, n) * (1 - at + k) + size(k + 1, n) * (at - k); }
        double all = 0;
        for (int k = a; k <= b; k++) { double s = size(k, n); all += s * s; }
        return Math.sqrt(all);
    }

    private double size(int k, int n) { return Math.hypot(re[k], im[k]) * 4 / n; }

    private static void fft(double[] re, double[] im) {
        int n = re.length;
        for (int i = 1, j = 0; i < n; i++) {
            int bit = n >> 1;
            for (; (j & bit) != 0; bit >>= 1) j ^= bit;
            j ^= bit;
            if (i < j) { double t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
        }
        for (int len = 2; len <= n; len <<= 1) {
            double cos = Math.cos(-2 * Math.PI / len), sin = Math.sin(-2 * Math.PI / len);
            for (int i = 0; i < n; i += len) {
                double wr = 1, wi = 0;
                for (int k = i, h = len / 2; k < i + h; k++) {
                    double xr = re[k + h] * wr - im[k + h] * wi, xi = re[k + h] * wi + im[k + h] * wr;
                    re[k + h] = re[k] - xr; im[k + h] = im[k] - xi;
                    re[k] += xr; im[k] += xi;
                    double t = wr * cos - wi * sin; wi = wr * sin + wi * cos; wr = t;
                }
            }
        }
    }
}
