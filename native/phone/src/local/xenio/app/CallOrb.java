package local.xenio.app;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.opengl.GLES20;
import android.opengl.GLSurfaceView;
import android.view.MotionEvent;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.concurrent.atomic.AtomicInteger;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/** XENIO's orb on a call, drawn by the phone's graphics chip over the dark of the screen (what it looks like: Shape). It moves with your voice, and with XENIO's. */
public final class CallOrb extends GLSurfaceView implements GLSurfaceView.Renderer {
    private static final float MIDDLE = 0.55f;
    // each light, as on the Mac: a small bright core with a faint disc round it, and a white spark
    private static final String DOT = "attribute vec2 p;attribute vec3 d;uniform vec2 res;uniform vec3 at;varying float a;varying float s;void main(){float px=d.x*at.z;float size=max(px,2.0);float k=min(1.0,px*px/(size*size));"
            + "a=d.y*k;s=d.z*k;vec2 q=at.xy+(p-360.0)*at.z;gl_Position=vec4(q.x/res.x*2.0-1.0,1.0-q.y/res.y*2.0,0.0,1.0);gl_PointSize=size;}";
    private static final String LIT = "precision mediump float;uniform vec3 col;varying float a;varying float s;void main(){float r=length(gl_PointCoord-.5)*2.0;if(r>1.0)discard;"
            + "float core=mix(1.0,.06,smoothstep(.16,.24,r))*(1.0-smoothstep(.88,1.0,r));float spark=mix(1.0,.06,smoothstep(.07,.12,r))*(1.0-smoothstep(.16,.2,r));gl_FragColor=vec4(col*core*a+vec3(spark*s),1.0);}";
    // the dark of the call, with the orb's own light in it. The grain keeps a phone's screen from showing steps in so soft a light
    private static final String ALL = "attribute vec2 p;void main(){gl_Position=vec4(p,0.0,1.0);}";
    private static final String ROOM = "precision highp float;uniform vec2 res;uniform vec3 at;uniform vec3 col;uniform vec2 glow;void main(){vec2 q=vec2(gl_FragCoord.x,res.y-gl_FragCoord.y);"
            + "vec3 dark=mix(vec3(.0627,.0745,.1059),vec3(.0353,.0392,.0471),smoothstep(0.0,.5,q.y/res.y));float r=length(q-at.xy)/at.z/glow.y;float g=glow.x;vec3 pale=mix(col,vec3(1.0),.55);"
            + "vec4 c=r<.16?mix(vec4(pale,min(1.0,g*1.6)),vec4(col,min(1.0,g*1.2)),r/.16):r<.42?vec4(col,mix(g*1.2,g*.6,(r-.16)/.26)):r<.72?vec4(col,mix(g*.6,g*.18,(r-.42)/.3)):vec4(col,max(0.0,mix(g*.18,0.0,(r-.72)/.28)));"
            + "float n=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);gl_FragColor=vec4(mix(dark,c.rgb,c.a)+(n-.5)/200.0,1.0);}";

    private final Shape shape = new Shape(4200);
    private final boolean still = !ValueAnimator.areAnimatorsEnabled();
    private final FloatBuffer corners = floats(8);
    private final AtomicInteger pulses = new AtomicInteger();
    private volatile int state = Shape.IDLE;
    private volatile float level;
    private FloatBuffer lights = floats(4200 * 5);
    private int dot, room, slow, w = 1, h = 1;
    private long last;

    public CallOrb(Context c) {
        super(c);
        corners.put(new float[]{-1, -1, 1, -1, -1, 1, 1, 1}).position(0);
        setEGLContextClientVersion(2);
        setPreserveEGLContextOnPause(true);
        setRenderer(this);
        setRenderMode(still ? RENDERMODE_WHEN_DIRTY : RENDERMODE_CONTINUOUSLY);
    }

    void state(int to) { state = to; if (still) requestRender(); }
    void level(float now) { level = now; }
    void pulse() { if (!still) pulses.incrementAndGet(); }

    @Override public boolean onTouchEvent(MotionEvent e) { if (e.getActionMasked() == MotionEvent.ACTION_DOWN) pulse(); return false; }

    @Override public void onSurfaceCreated(GL10 gl, EGLConfig how) { dot = program(DOT, LIT); room = program(ALL, ROOM); last = 0; }

    @Override public void onSurfaceChanged(GL10 gl, int width, int height) { w = width; h = height; GLES20.glViewport(0, 0, width, height); }

    @Override public void onDrawFrame(GL10 gl) {
        long now = System.nanoTime();
        double dt = last == 0 ? 0.016 : Math.min(0.05, (now - last) / 1e9);
        last = now;
        shape.state(state);
        for (int n = pulses.getAndSet(0); n > 0; n--) shape.pulse();
        shape.step(dt, level, still);
        slow = System.nanoTime() - now > 9_000_000 ? slow + 1 : Math.max(0, slow - 1);
        if (slow > 40 && shape.count > 1500) { shape.lights(shape.count * 3 / 5); slow = 0; return; }  // this phone counts slowly: fewer lights, and it stays smooth
        float unit = Math.min(w * 1.25f, h * 0.62f) / 720;

        GLES20.glDisable(GLES20.GL_BLEND);
        GLES20.glUseProgram(room);
        set(room, unit);
        GLES20.glUniform2f(GLES20.glGetUniformLocation(room, "glow"), shape.glow, shape.reach);
        int p = GLES20.glGetAttribLocation(room, "p");
        GLES20.glEnableVertexAttribArray(p);
        GLES20.glVertexAttribPointer(p, 2, GLES20.GL_FLOAT, false, 0, corners);
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4);
        GLES20.glDisableVertexAttribArray(p);

        GLES20.glEnable(GLES20.GL_BLEND);
        GLES20.glBlendFunc(GLES20.GL_ONE, GLES20.GL_ONE);
        GLES20.glUseProgram(dot);
        set(dot, unit);
        int n = shape.count, at = GLES20.glGetAttribLocation(dot, "p"), d = GLES20.glGetAttribLocation(dot, "d");
        lights.clear();
        lights.put(shape.out, 0, n * 5);
        GLES20.glEnableVertexAttribArray(at);
        GLES20.glEnableVertexAttribArray(d);
        lights.position(0);
        GLES20.glVertexAttribPointer(at, 2, GLES20.GL_FLOAT, false, 20, lights);
        lights.position(2);
        GLES20.glVertexAttribPointer(d, 3, GLES20.GL_FLOAT, false, 20, lights);
        GLES20.glDrawArrays(GLES20.GL_POINTS, 0, n);
        GLES20.glDisableVertexAttribArray(at);
        GLES20.glDisableVertexAttribArray(d);
    }

    private void set(int program, float unit) {
        GLES20.glUniform2f(GLES20.glGetUniformLocation(program, "res"), w, h);
        GLES20.glUniform3f(GLES20.glGetUniformLocation(program, "at"), w / 2f, h * MIDDLE, unit);
        GLES20.glUniform3f(GLES20.glGetUniformLocation(program, "col"), shape.rgb[0] / 255, shape.rgb[1] / 255, shape.rgb[2] / 255);
    }

    private static int program(String corner, String dot) {
        int p = GLES20.glCreateProgram();
        GLES20.glAttachShader(p, shader(GLES20.GL_VERTEX_SHADER, corner));
        GLES20.glAttachShader(p, shader(GLES20.GL_FRAGMENT_SHADER, dot));
        GLES20.glLinkProgram(p);
        return p;
    }

    private static int shader(int kind, String source) {
        int s = GLES20.glCreateShader(kind);
        GLES20.glShaderSource(s, source);
        GLES20.glCompileShader(s);
        return s;
    }

    private static FloatBuffer floats(int n) { return ByteBuffer.allocateDirect(n * 4).order(ByteOrder.nativeOrder()).asFloatBuffer(); }

    /** One picture of the orb, for a widget and for a notification. */
    static Bitmap picture(int size) {
        Shape s = new Shape(1700);
        s.step(0.016, 0, true);
        Bitmap out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(out);
        float unit = size / 430f, half = size / 2f;  // the orb fills it
        int col = 0xff000000 | (int) s.rgb[0] << 16 | (int) s.rgb[1] << 8 | (int) s.rgb[2];
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setShader(new RadialGradient(half, half, half, new int[]{col & 0x44ffffff, col & 0x22ffffff, col & 0xffffff}, new float[]{0, 0.5f, 1}, Shader.TileMode.CLAMP));
        canvas.drawCircle(half, half, half, paint);
        paint.setShader(null);
        for (int i = 0; i < s.count; i++) {
            float x = half + (s.out[i * 5] - 360) * unit, y = half + (s.out[i * 5 + 1] - 360) * unit, r = Math.max(0.7f, s.out[i * 5 + 2] * unit * 0.11f);
            paint.setColor(col);
            paint.setAlpha((int) (255 * Math.min(1, s.out[i * 5 + 3])));
            canvas.drawCircle(x, y, r, paint);
            if (s.out[i * 5 + 4] <= 0) continue;
            paint.setColor(0xffffffff);
            paint.setAlpha((int) (255 * Math.min(1, s.out[i * 5 + 4])));
            canvas.drawCircle(x, y, r * 0.5f, paint);
        }
        return out;
    }
}
