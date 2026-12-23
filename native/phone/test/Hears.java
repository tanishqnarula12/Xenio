package local.xenio.app;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Paths;

/** What the phone does with its microphone, with a recording instead: for each file "no", or the second of the name, whether you spoke on, and how long the sound is that goes out. */
final class Hears {
    public static void main(String[] args) throws Exception {
        Names names = new Names(args[0], args[1].equals("strict"));
        for (int f = 2; f < args.length; f++) {
            byte[] raw = Files.readAllBytes(Paths.get(args[f]));  // 16,000 samples a second, nothing else
            short[] all = new short[raw.length / 2], now = new short[1280];
            ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(all);
            Tape tape = new Tape();
            Gate gate = new Gate();
            int busy = 0, steps = 0;
            names.forget();
            String said = "no";
            boolean on = false;
            for (int at = 0; at + now.length <= all.length; at += now.length) {
                System.arraycopy(all, at, now, 0, now.length);
                if (on) { if (tape.more(now, now.length)) break; continue; }
                tape.before(now, now.length);
                steps++;
                boolean heard = gate.heard(now, now.length, names::heard, names::forget);
                if (gate.open()) busy++;
                if (heard) { on = true; tape.begin(); said = String.format("%.2f", at / 16000.0); }
            }
            System.out.println(on ? said + " " + tape.spoke() + " " + String.format("%.2f", (tape.wav().length - 44) / 32000.0) : said + " " + 100 * busy / Math.max(1, steps));
        }
        System.exit(0);
    }
}
