package local.xenio.app;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** How loud a sound is, twenty times a second, so that the orb moves with the voice that you hear. Your server writes it into the sounds that it makes (app/cloud/voice.py); in a plain WAV it is measured. */
final class Loud {
    static final int EACH = 50;  // milliseconds

    private Loud() { }

    /** 0..1 for each step; empty when it cannot be known. */
    static float[] of(byte[] file) {
        if (file.length > 44 && new String(file, 0, 4, StandardCharsets.US_ASCII).equals("RIFF")) return wav(file);
        String head = new String(file, 0, Math.min(file.length, 6000), StandardCharsets.ISO_8859_1);
        if (!head.contains("loud=")) head = new String(file, Math.max(0, file.length - 6000), Math.min(file.length, 6000), StandardCharsets.ISO_8859_1);  // your Mac writes it at the end
        int at = head.lastIndexOf("loud="), end = at < 0 ? -1 : head.indexOf('.', at);
        if (end < 0) return new float[0];
        float[] out = new float[end - at - 5];
        for (int i = 0; i < out.length; i++) {
            int n = Character.digit(head.charAt(at + 5 + i), 36);
            if (n < 0) return new float[0];
            out[i] = n / 35f;
        }
        return out;
    }

    private static float[] wav(byte[] file) {
        ByteBuffer b = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN);
        int channels = 0, rate = 0, bits = 0;
        for (int at = 12; at + 8 <= file.length; ) {
            String name = new String(file, at, 4, StandardCharsets.US_ASCII);
            int size = b.getInt(at + 4), from = at + 8;
            if (name.equals("fmt ") && from + 16 <= file.length) { channels = b.getShort(from + 2); rate = b.getInt(from + 4); bits = b.getShort(from + 14); }
            if (name.equals("data")) {
                if (bits != 16 || channels < 1 || rate < 4000) return new float[0];
                int step = rate * EACH / 1000 * channels * 2, to = size < 0 || from + (long) size > file.length ? file.length : from + size;
                float[] out = new float[Math.max(0, (to - from) / step)];
                float most = 0.02f;
                for (int i = 0; i < out.length; i++) {
                    double sum = 0;
                    int n = 0;
                    for (int k = from + i * step; k + 1 < from + (i + 1) * step; k += 8, n++) { double x = b.getShort(k) / 32768.0; sum += x * x; }
                    out[i] = (float) Math.sqrt(sum / Math.max(1, n));
                    most = Math.max(most, out[i]);
                }
                for (int i = 0; i < out.length; i++) out[i] /= most;  // as the server does it: its loudest moment is 1
                return out;
            }
            if (size < 0) return new float[0];
            at = from + size + (size & 1);
        }
        return new float[0];
    }
}
