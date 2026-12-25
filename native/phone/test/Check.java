package local.xenio.app;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/** The parts of the app that need no phone, for tests/test_phone_native.py: one question on each line, one answer on each line, both in base64. */
final class Check {
    private static short[] tone(String s) { short[] x = new short[1280]; java.util.Arrays.fill(x, Short.parseShort(s.split("x")[0])); return x; }

    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
        Seal seal = null;
        for (String line; (line = in.readLine()) != null; ) {
            String[] a = line.split(" ", -1);
            String out;
            switch (a[0]) {
                case "key": seal = Seal.fresh(Base64.getDecoder().decode(a[1])); seal = Seal.kept(seal.secret, Seal.b64(seal.point), Seal.b64(seal.auth)); out = Seal.b64(seal.point); break;
                case "open": try { out = new String(seal.open(Base64.getDecoder().decode(a[1])), StandardCharsets.UTF_8); } catch (java.security.GeneralSecurityException e) { out = "REFUSED"; } break;
                case "spoken": out = Words.spoken(text(a[1]), text(a[2])); break;
                case "aloud": out = Words.aloud(text(a[1]), text(a[2]), text(a[3])); break;
                case "pieces": out = String.join("|", Words.pieces(text(a[1]))); break;
                case "together": out = Words.together(java.util.Arrays.asList(text(a[1]).split("\\|"))); break;
                case "mac": out = Words.mac(text(a[1]), text(a[2])); break;
                case "secret": out = "" + Words.secret(text(a[1])); break;
                case "chat": out = Words.chat(text(a[1])); break;
                case "hindi": out = "" + Words.hindi(text(a[1])); break;
                case "said": out = Words.english(text(a[1])) + " " + Words.said(text(a[1])); break;
                case "unpack": try { out = "" + Unpack.all(new java.io.FileInputStream(text(a[1])), new java.io.File(text(a[2])), f -> !f.endsWith(".not")); } catch (java.io.IOException e) { out = "REFUSED"; } break;
                case "home": out = "" + Words.home(text(a[1]), text(a[2])); break;
                case "hush": {  // how loud it was, every 80 ms: when it is over, and whether anybody spoke
                    Words.Hush h = new Words.Hush();
                    h.begin(a.length > 2 ? Words.Hush.CALM : 0);
                    out = "never " + false;
                    String[] all = text(a[1]).split(",");
                    for (int i = 0; i < all.length; i++) if (h.over(Integer.parseInt(all[i]), (i + 1) * 80L)) { out = "" + (i + 1) * 80; break; }
                    if (out.startsWith("never")) out = "never " + h.spoke();
                    break;
                }
                case "dots": {  // a picture in rows: "." nothing, "-" off, "#" lit, "r" red
                    String[] how = text(a[1]).split(",");
                    Dots d = how[0].equals("people") ? Dots.people(Integer.parseInt(how[1]), Integer.parseInt(how[2]), Integer.parseInt(how[3]), 5, 100) : how[0].equals("streak") ? Dots.streak(Integer.parseInt(how[1]), how[2].equals("1"))
                            : how[0].equals("orb") ? Dots.orb(23, Double.parseDouble(how[1])) : how[0].equals("check") ? new Dots(15, 11, Dots.OFF).sign(Dots.CHECK, 3, 2, Dots.ON) : Dots.panel(how[1], Integer.parseInt(how[2]), 11, Dots.ON);
                    StringBuilder rows = new StringBuilder();
                    for (int i = 0; i < d.tone.length; i++) { if (i > 0 && i % d.w == 0) rows.append('\n'); rows.append(how[0].equals("orb") ? (d.tone[i] == 0 ? "0" : "" + d.size[i]) + " " : "" + ".-#r".charAt(d.tone[i])); }
                    out = rows.toString();
                    break;
                }
                case "loud": { StringBuilder said = new StringBuilder(); for (float x : Loud.of(Base64.getDecoder().decode(a[1]))) said.append(x).append(' '); out = said.toString().trim(); break; }
                case "orb": {  // "state,loudness" for a second: the farthest light from the middle, the brightest, and its colour
                    String[] how = text(a[1]).split(",");
                    Shape s = new Shape(1500);
                    s.state(Integer.parseInt(how[0]));
                    if (how.length > 2) s.pulse();
                    for (int i = 0; i < 70; i++) s.step(1 / 60.0, Double.parseDouble(how[1]), false);
                    double far = 0, bright = 0;
                    boolean sane = true;
                    for (int i = 0; i < s.count; i++) { far = Math.max(far, Math.hypot(s.out[i * 5] - 360, s.out[i * 5 + 1] - 360)); bright = Math.max(bright, s.out[i * 5 + 3]); }
                    for (float x : s.out) sane &= !Float.isNaN(x) && !Float.isInfinite(x);
                    out = sane + " " + far + " " + bright + " " + s.rgb[0] + " " + s.rgb[1] + " " + s.rgb[2] + " " + s.glow;
                    break;
                }
                case "gate": {  // "loudness*steps": how many steps the engine had to look at, and how often it could forget
                    Gate g = new Gate();
                    int[] did = new int[2];
                    for (String s : text(a[1]).split(",")) for (int i = Integer.parseInt(s.split("x")[1]); i > 0; i--) g.heard(tone(s), 1280, (x, n) -> { did[0]++; return false; }, () -> did[1]++);
                    out = did[0] + " " + did[1];
                    break;
                }
                case "tape": {  // "loudness*steps" before and after the name: how much of it is kept, when it is over, and whether you spoke
                    String[] two = text(a[1]).split("\\|", -1);
                    Tape t = new Tape();
                    for (String s : two[0].split(",")) for (int i = Integer.parseInt(s.split("x")[1]); i > 0; i--) t.before(tone(s), 1280);
                    int before = t.sound().length;
                    t.begin();
                    boolean over = false;
                    for (String s : two[1].split(",")) for (int i = Integer.parseInt(s.split("x")[1]); i > 0 && !over; i--) over = t.more(tone(s), 1280);
                    out = before + " " + over + " " + t.ms() + " " + t.spoke() + " " + Base64.getEncoder().encodeToString(t.wav());
                    break;
                }
                case "song": {  // "feels" and then, each tenth of a second: how far the sound goes, whether Android says that music plays, whether XENIO speaks
                    String[] all = text(a[1]).split(" ");
                    Song song = new Song(all[0].equals("1"));
                    StringBuilder said = new StringBuilder();
                    for (int i = 1; i < all.length; i++) {
                        String[] one = all[i].split(",");
                        long now = 100_000 + i * 100L;
                        boolean own = one[2].equals("1");
                        song.sound(now, Integer.parseInt(one[0]), own);
                        said.append(song.plays(now, one[1].equals("1"), own) ? 1 : 0);
                    }
                    out = said + " " + (song.feels ? 1 : 0);
                    break;
                }
                case "beat": {  // short looks at a sound, as a phone gives them: one after the other. "seconds between looks,bytes,rate" and the bytes
                    String[] how = text(a[1]).split(",");
                    byte[] all = Base64.getDecoder().decode(a[2]);
                    int n = Integer.parseInt(how[1]);
                    Beat b = new Beat();
                    StringBuilder said = new StringBuilder();
                    for (int i = 0; (i + 1) * n <= all.length; i++) {
                        b.hear(java.util.Arrays.copyOfRange(all, i * n, (i + 1) * n), Integer.parseInt(how[2]), Double.parseDouble(how[0]));
                        double top = 0;
                        for (double x : b.bands) top = Math.max(top, x);
                        said.append(b.beat ? 1 : 0).append(' ').append(b.pump).append(' ').append(top).append(' ').append(b.swing).append(';');
                    }
                    out = said.toString();
                    break;
                }
                case "night": out = "" + Words.night(Integer.parseInt(a[1])); break;
                default: throw new IllegalArgumentException(a[0]);
            }
            System.out.println(Base64.getEncoder().encodeToString(out.getBytes(StandardCharsets.UTF_8)));
        }
    }

    private static String text(String b) { return new String(Base64.getDecoder().decode(b), StandardCharsets.UTF_8); }
}
