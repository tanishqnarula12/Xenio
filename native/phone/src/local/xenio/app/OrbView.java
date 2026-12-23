package local.xenio.app;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

/** The app's opening: little lights that gather into XENIO's X. Drawn in a few calls a frame, so it stays smooth. */
public final class OrbView extends View {
    private static final int N = 1100, SHADES = 6;
    // the X of the icon, as three shapes on a 512 grid
    private static final float[][] X = {{84, 30, 248, 76, 428, 482, 264, 436}, {448, 20, 306.9f, 159.5f, 327.5f, 206}, {64, 492, 205.1f, 352.5f, 184.5f, 306}};
    private static final int[] COLORS = {0xff4b6fa8, 0xff6f9be0, 0xff9fd0ff, 0xffb9a8ff, 0xffe4ecff, 0xffffffff};
    private final float[] sx = new float[N], sy = new float[N], sz = new float[N], xx = new float[N], xy = new float[N], far = new float[N], turn = new float[N];
    private final float[][] batch = new float[SHADES][N * 2];
    private final int[] count = new int[SHADES];
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final boolean still = !ValueAnimator.areAnimatorsEnabled();
    private final long born = System.nanoTime();
    private long last;
    /** 0 = scattered, 1 = gathered. 0 = the ball, 1 = the X. How loud it is. */
    private float here, letter, level, toHere = 1, toLetter, toLevel;

    public OrbView(Context c) {
        super(c);
        paint.setStrokeCap(Paint.Cap.ROUND);
        java.util.Random dice = new java.util.Random(7);
        for (int i = 0; i < N; i++) {
            double y = 1 - 2 * (i + 0.5) / N, r = Math.sqrt(1 - y * y), a = i * 2.399963;
            sx[i] = (float) (Math.cos(a) * r); sy[i] = (float) y; sz[i] = (float) (Math.sin(a) * r);
            far[i] = 1.6f + dice.nextFloat() * 1.8f;
            turn[i] = dice.nextFloat() * 6.283f;
            float px, py;
            do { px = dice.nextFloat() * 512; py = dice.nextFloat() * 512; } while (!inX(px, py));
            xx[i] = (px - 256) / 256; xy[i] = (py - 256) / 256;
        }
        if (still) here = 1;
    }

    private static boolean inX(float x, float y) {
        for (float[] s : X) {
            boolean in = false;
            for (int i = 0, j = s.length - 2; i < s.length; j = i, i += 2)
                if (s[i + 1] > y != s[j + 1] > y && x < (s[j] - s[i]) * (y - s[i + 1]) / (s[j + 1] - s[i + 1]) + s[i]) in = !in;
            if (in) return true;
        }
        return false;
    }

    void gather(boolean yes) { toHere = yes ? 1 : 0; if (still) here = toHere; invalidate(); }
    void letter(boolean yes) { toLetter = yes ? 1 : 0; if (still) letter = toLetter; invalidate(); }
    void level(float now) { toLevel = Math.max(0, Math.min(1, now)); invalidate(); }

    @Override protected void onDraw(Canvas canvas) {
        long now = System.nanoTime();
        float dt = last == 0 ? 0.016f : Math.min(0.05f, (now - last) / 1e9f);
        last = now;
        here += (toHere - here) * (1 - (float) Math.exp(-dt * 5.5f));
        letter += (toLetter - letter) * (1 - (float) Math.exp(-dt * 6));
        level += (toLevel - level) * (1 - (float) Math.exp(-dt * (toLevel > level ? 22 : 9)));
        draw(canvas, getWidth(), getHeight(), still ? 2.2f : (now - born) / 1e9f, 0.62f);
        if (!still && isShown()) postInvalidateOnAnimation();
    }

    private void draw(Canvas canvas, int w, int h, float t, float part) {
        float size = Math.min(w, h) * part / 2, cx = w / 2f, cy = h / 2f, cos = (float) Math.cos(t * 0.45f), sin = (float) Math.sin(t * 0.45f), out = 1 - here;
        java.util.Arrays.fill(count, 0);
        for (int i = 0; i < N; i++) {
            float wave = (float) Math.sin(t * 2.1f + turn[i] + sy[i] * 3) * (0.025f + level * 0.16f), r = 0.86f + wave + level * 0.1f;
            float x = (sx[i] * cos - sz[i] * sin) * r, z = sx[i] * sin + sz[i] * cos, y = sy[i] * r;
            if (letter > 0.001f) {
                float f = letter * letter * (3 - 2 * letter), shake = 0.008f * (float) Math.sin(t * 3 + turn[i]);
                x += (xx[i] * 0.78f + shake - x) * f;
                y += (xy[i] * 0.78f - shake - y) * f;
                z += (0.7f - z) * f;
            }
            if (out > 0.001f) {
                float a = turn[i] + out * 1.4f, away = far[i] * out;
                x = x * here + (float) Math.cos(a) * away;
                y = y * here + (float) Math.sin(a) * away;
            }
            int shade = Math.max(0, Math.min(SHADES - 1, (int) ((z + 1) / 2 * (SHADES - 1) + level * 1.2f)));
            float[] b = batch[shade];
            int k = count[shade];
            b[k] = cx + x * size;
            b[k + 1] = cy + y * size;
            count[shade] = k + 2;
        }
        for (int s = 0; s < SHADES; s++) {
            paint.setColor(COLORS[s]);
            paint.setAlpha((int) ((70 + 185f * s / (SHADES - 1)) * Math.max(0.05f, here)));
            paint.setStrokeWidth(size * (0.011f + 0.012f * s / (SHADES - 1)));
            canvas.drawPoints(batch[s], 0, count[s], paint);
        }
    }
}
