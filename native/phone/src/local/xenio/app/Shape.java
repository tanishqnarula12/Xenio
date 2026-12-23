package local.xenio.app;

/**
 * XENIO's orb as numbers: where each of its lights is, how large and how bright, moment by moment. The same orb as on your Mac, line by line (ui/src/orb/renderer.ts, where its
 * origin and licence stand: ui/THIRD_PARTY_NOTICES.md): a calm sphere that ripples with your voice while it listens, a knot that turns over while it thinks, orbits while it
 * looks something up, and a sphere that XENIO's own voice swells while it speaks. How loud it is comes from real sound or is nothing. No Android in here, so it can be tried anywhere.
 */
final class Shape {
    static final int IDLE = 0, LISTENING = 1, THINKING = 2, SEARCHING = 3, SPEAKING = 4, DONE = 5, ERROR = 6;
    // form (0 sphere, 1 knot, 2 orbits, 3 speaking, 4 done), red, green, blue, spin, wave, radius, alpha, glow, pace, jitter
    private static final float[][] LOOKS = {
        {0, 169, 200, 255, 0.07f, 3, 1, 0.86f, 0.07f, 0.7f, 0}, {0, 255, 222, 190, 0.09f, 7, 1.02f, 0.95f, 0.09f, 1, 0}, {1, 150, 182, 255, 0.12f, 0, 1, 0.95f, 0.08f, 1, 0},
        {2, 118, 214, 232, 0.1f, 0, 1, 0.95f, 0.08f, 1, 0}, {3, 255, 222, 190, 0.08f, 0, 1, 0.95f, 0.08f, 1, 0}, {4, 87, 199, 143, 0, 0, 1, 0.95f, 0.08f, 1, 0}, {0, 242, 116, 116, 0.03f, 1, 0.9f, 0.9f, 0.09f, 0.7f, 1}};
    private static final int SPIN = 0, WAVE = 1, RADIUS = 2, ALPHA = 3, GLOW = 4, PACE = 5, JITTER = 6;
    private static final double TAU = Math.PI * 2, RIPPLE = 1.4;
    private static final double[][] TILT = {tilt(0.32, 0), tilt(-0.72, 1.02), tilt(1.08, -0.82)};

    /** x, y, size, brightness, spark for each light, in a drawing 720 wide with the orb in its middle. */
    float[] out = new float[0];
    int count;
    /** Its colour, 0..255, and how strongly the light round it shines and how far it goes. */
    final float[] rgb = new float[3];
    float glow, reach;

    private double[] px, py, pz, pa, sa, ca;
    private final double[] now = new double[7], from = new double[7], forms = {1, 0, 0, 0, 0}, formsFrom = new double[5], colour = {169, 200, 255}, colourFrom = new double[3];
    private int state = IDLE;
    private double since = 9, time, clock, env, kick;
    private final double[] rings = new double[12], ripples = new double[12];

    private static double[] tilt(double t, double r) { return new double[]{Math.cos(t + 1), Math.sin(t + 1), Math.cos(r), Math.sin(r)}; }

    Shape(int lights) {
        lights(lights);
        for (int i = 0; i < 7; i++) now[i] = LOOKS[IDLE][4 + i];
        java.util.Arrays.fill(rings, -9);
        java.util.Arrays.fill(ripples, -9);
    }

    /** Fewer of them where a phone is slow. */
    void lights(int n) {
        count = n;
        px = new double[n]; py = new double[n]; pz = new double[n]; pa = new double[n]; sa = new double[n]; ca = new double[n];
        double nudge = n > 1000 ? (1 - 1000.0 / n) * 1.6 / Math.sqrt(n) : 0;  // a dense sphere of this kind shows patterns, so each light gets a small fixed nudge
        for (int i = 0; i < n; i++) {
            double a = i * 2.399963229728653 + (some(i) - 0.5) * nudge * 6, y = Math.max(-1, Math.min(1, 1 - 2 * (i + 0.5) / n + (some(i + 0.37) - 0.5) * nudge)), r = Math.sqrt(1 - y * y);
            px[i] = Math.cos(a) * r; py[i] = y; pz[i] = Math.sin(a) * r; pa[i] = a; sa[i] = Math.sin(a); ca[i] = Math.cos(a);
        }
        out = new float[n * 5];
    }

    private static double some(double n) { double x = Math.sin(n * 12.9898) * 43758.5453; return x - Math.floor(x); }

    void state(int to) {
        if (to == state) return;
        state = to;
        since = 0;
        System.arraycopy(now, 0, from, 0, 7);
        System.arraycopy(forms, 0, formsFrom, 0, 5);
        System.arraycopy(colour, 0, colourFrom, 0, 3);
    }

    /** A ring of light runs out through it: the phone rings, you pick up, you touch it. */
    void pulse() { put(ripples); kick = 1; }

    private void put(double[] all) { int old = 0; for (int i = 1; i < all.length; i++) if (all[i] < all[old]) old = i; all[old] = time; }

    /** ``dt`` seconds later, with a sound this loud (0..1). ``still``: one picture, for those who want no movement. */
    void step(double dt, double loud, boolean still) {
        clock += dt;
        since += dt;
        double p = still ? 1 : Math.min(1, since / 0.7), ease = 1 - Math.pow(1 - p, 3);
        float[] look = LOOKS[state];
        if (since - dt < 0.7 || still) {
            for (int i = 0; i < 7; i++) now[i] = from[i] + (look[4 + i] - from[i]) * ease;
            for (int i = 0; i < 5; i++) forms[i] = formsFrom[i] + ((look[0] == i ? 1 : 0) - formsFrom[i]) * p;
            for (int i = 0; i < 3; i++) colour[i] = colourFrom[i] + (look[1 + i] - colourFrom[i]) * Math.min(1, p * 1.4);
        }
        time += dt * now[PACE];
        double before = env, raw = still ? 0 : Math.max(0, Math.min(1, loud)), frames = dt * 60;
        env += (raw - env) * (1 - Math.pow(raw > env ? 0.45 : 0.82, frames));
        kick *= Math.exp(-dt / 0.16);
        double newest = -9;
        for (double r : rings) newest = Math.max(newest, r);
        if (state == SPEAKING && env - before > 0.06 && time - newest > 0.12) put(rings);  // a syllable: a lit ring goes up through it
        paint(still);
    }

    private void paint(boolean still) {
        double t = still ? 2.2 : time;
        double mean = (colour[0] + colour[1] + colour[2]) / 3, turn = still ? 0 : (16 * Math.sin(time * 0.21) + 9 * Math.sin(time * 0.57) + (colour[0] > colour[2] ? -14 : 55) * env + (colour[0] > colour[2] ? -10 : 30) * kick) * Math.PI / 180;
        double[] c = new double[3];
        for (int i = 0; i < 3; i++) c[i] = Math.max(0, Math.min(255, colour[i] + (colour[i] - mean) * 0.75));
        double cos = Math.cos(turn), sin = Math.sin(turn), k = 1.0 / 3, sq = Math.sqrt(k);  // its colour drifts round its own hue, and further with the sound; the warm one stays warm
        for (int i = 0; i < 3; i++) rgb[i] = (float) Math.max(0, Math.min(255, c[i] * (cos + (1 - cos) * k) + c[(i + 1) % 3] * (k * (1 - cos) - sq * sin) + c[(i + 2) % 3] * (k * (1 - cos) + sq * sin)));
        glow = (float) (now[GLOW] * 1.9 * (1 + 1.1 * env + 0.6 * kick) * (1 + 0.08 * Math.sin(t * 1.25)));
        reach = (float) Math.min(352, 330 + 30 * env + 60 * kick);

        double w0 = forms[0], w1 = forms[1], w2 = forms[2], w3 = forms[3], w4 = forms[4], spin = t * now[SPIN] * TAU, cs = Math.cos(spin), sn = Math.sin(spin), R = 190 * now[RADIUS];
        double fine = Math.max(0.5, Math.pow(1000.0 / count, 0.55)), light = Math.min(1, Math.pow(1000 / (count * fine * fine), 0.35)), pump = 1 + 0.22 * env + 0.12 * kick;
        int ring = (int) Math.round(count * 0.65);
        for (int i = 0; i < count; i++) {
            double vx = 0, vy = 0, vz = 0, lit = 0, y = py[i], a = pa[i], rx = px[i] * cs + pz[i] * sn, rz = pz[i] * cs - px[i] * sn;
            if (w0 > 0.001) {  // a calm surface; it ripples with your voice
                double r = R + Math.sin(y * 11 - t * 3 + a * 0.03) * now[WAVE] * (1 + 3 * env) + Math.sin(a * 0.17 + t * 2) * 2;
                if (now[JITTER] > 0.001) r += Math.sin(i * 7.31 + t * 9.7) * Math.sin(t * 3.3 + y * 5) * 6 * now[JITTER];
                vx += rx * r * w0; vy += y * r * w0; vz += rz * r * w0;
            }
            if (w1 > 0.001) {  // a slow knot turning over
                double u = (double) i / count, theta = u * TAU * 3 + t * 0.57, phi = u * TAU * 8 - t * 0.48, rt = 137 + 41 * Math.cos(phi) + 24 * sa[i];
                double bx = rt * Math.cos(theta), bz = rt * Math.sin(theta), by = 65 * Math.sin(phi) + 17 * y;
                vx += bx * w1; vy += (by * 0.77 - bz * 0.52) * w1; vz += (by * 0.52 + bz * 0.77) * w1;
            }
            if (w2 > 0.001) {  // three orbits
                int band = i % 3;
                double angle = (double) i / count * TAU * 5 + t * (0.7 + band * 0.2), radius = 196 + 11 * sa[i], ox = Math.cos(angle) * radius, oy = Math.sin(angle) * radius;
                double[] how = TILT[band];
                double y2 = oy * how[0];
                vx += (ox * how[2] - y2 * how[3]) * w2; vy += (ox * how[3] + y2 * how[2]) * w2; vz += oy * how[1] * w2;
            }
            if (w3 > 0.001) {  // the voice swells a lobed sphere, and each syllable sends a ring upward
                double lobe = Math.sin(rx * 2.3 + t * 1.4) * Math.sin(y * 2.9 - t * 1.1) * Math.cos(rz * 2.1 + t * 0.8), r = 184 + 16 * env + lobe * (5 + 19 * env) + Math.sin(y * 7 - t * 2.2) * 3 * env, rl = 0;
                for (double o : rings) {
                    double age = time - o;
                    if (age >= 1.2) continue;
                    double d = (y - (-1.15 + age * 2.1)) / 0.15, g = Math.exp(-d * d) * (1 - age / 1.2) * (1 - age / 1.2);
                    r += 7 * g; rl += g;
                }
                vx += rx * r * w3; vy += y * r * w3; vz += rz * r * w3; lit += rl * w3;
            }
            if (w4 > 0.001) {  // a ring and a check
                if (i < ring) { double q = (double) i / ring * TAU, rr = 173 + 9 * sa[i]; vx += Math.cos(q) * rr * w4; vy += Math.sin(q) * rr * w4; vz += 8 * sa[i] * w4; }
                else {
                    double q = (double) (i - ring) / (count - ring), v = q < 0.38 ? q / 0.38 : (q - 0.38) / 0.62;
                    vx += ((q < 0.38 ? -81 + 58 * v : -23 + 116 * v) + 6 * sa[i]) * w4; vy += ((q < 0.38 ? 57 * v : 57 - 133 * v) + 6 * ca[i]) * w4;
                }
            }
            double depth = (vz + 240) / 480, persp = 850 / (850 - vz), sx = 360 + vx * persp * pump, sy = 360 + vy * persp * pump;
            for (double o : ripples) {
                double age = time - o;
                if (still || age >= RIPPLE) continue;
                double dx = sx - 360, dy = sy - 360, d = Math.max(1, Math.sqrt(dx * dx + dy * dy)), at = (d - age * 430) / 38, g = Math.exp(-at * at) * (1 - age / RIPPLE) * (1 - age / RIPPLE);
                sx += dx / d * g * 30; sy += dy / d * g * 30; lit += g * 1.3;
            }
            double glint = Math.sin(a * 13.7 + t * 2.3);
            if (glint > 0.7) lit += Math.pow(glint, 28) * 1.3;  // now and then one of them catches the light
            double alpha = 1.6 * (0.34 + 0.86 * depth) * now[ALPHA] + 0.3 * env * (w3 + (state == LISTENING ? w0 : 0));
            int o = i * 5;
            out[o] = (float) sx;
            out[o + 1] = (float) sy;
            out[o + 2] = (float) (1.3 * (0.95 + depth * 1.45) * (0.75 + 0.25 * Math.sin(a + t * 1.6)) * fine * (1 + 0.5 * Math.min(1, lit)) * 9);
            out[o + 3] = (float) Math.min(1, (alpha + 1.2 * lit) * light);
            out[o + 4] = vz > 75 || lit > 0.25 ? (float) ((Math.max(alpha - 0.5, 0) + lit * 0.8) * 0.75 * light) : 0;
        }
    }
}
