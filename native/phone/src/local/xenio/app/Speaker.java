package local.xenio.app;

import com.k2fsa.sherpa.onnx.GeneratedAudio;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** XENIO's own voice, made on this phone: the same Kokoro model and the same voice as on your Mac and your server (app/voice/kokoro.py). Nothing of Android in here. */
final class Speaker {
    static final int HEART = 3;  // "af_heart"
    private static final String TRY = "Good morning. It is a quarter past nine, your calendar is clear until noon, and the first thing for today is your assignment.";
    private static final double LOUD = 0.25;
    private final OfflineTts model;

    /** What it needs of the archive. The rest is for other languages. */
    static boolean needs(String file) {
        return file.matches("model\\.int8\\.onnx|voices\\.bin|tokens\\.txt|lexicon-us-en\\.txt|LICENSE|espeak-ng-data/(en_dict|phon[a-z]*|intonations|lang/gmw/[A-Za-z-]+|voices/.*)");
    }

    Speaker(String folder, int threads) {
        OfflineTtsKokoroModelConfig voice = OfflineTtsKokoroModelConfig.builder().setModel(folder + "/model.int8.onnx").setVoices(folder + "/voices.bin").setTokens(folder + "/tokens.txt").setDataDir(folder + "/espeak-ng-data")
                .setLexicon(folder + "/lexicon-us-en.txt").setLang("en-us").build();
        model = new OfflineTts(OfflineTtsConfig.builder().setModel(OfflineTtsModelConfig.builder().setKokoro(voice).setNumThreads(threads).setDebug(false).build()).build());
    }

    /** As a WAV. Empty when nothing came. */
    byte[] say(String text, int voice) {
        GeneratedAudio made = model.generate(text, voice >= 0 && voice < model.getNumSpeakers() ? voice : HEART, 1f);
        float[] all = made == null ? null : made.getSamples();
        return all == null || all.length == 0 ? new byte[0] : wav(louder(all), made.getSampleRate());
    }

    /** Seconds of speech in one second of work: above 1 it can talk without gaps. The first words are slower, so they do not count. */
    float speed() {
        say("Hello.", HEART);
        long began = System.nanoTime();
        byte[] made = say(TRY, HEART);
        double took = (System.nanoTime() - began) / 1e9;
        return made.length == 0 ? 0 : (float) (seconds(made) / Math.max(0.01, took));
    }

    void release() { model.release(); }

    static double seconds(byte[] wav) { return wav.length < 44 ? 0 : (wav.length - 44) / 2.0 / ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN).getInt(24); }

    /** As loud as your server makes it (louder in app/cloud/voice.py): the pauses do not count, and the few peaks that would not fit are bent softly. */
    static float[] louder(float[] x) {
        int n = x.length / 480;
        if (n == 0) return x;
        double[] parts = new double[n];
        double most = 0, sum = 0;
        for (int i = 0; i < n; i++) {
            double all = 0;
            for (int k = i * 480; k < (i + 1) * 480; k++) all += x[k] * x[k];
            parts[i] = all / 480;
            most = Math.max(most, Math.sqrt(parts[i]));
        }
        int speaks = 0;
        for (double p : parts) if (Math.sqrt(p) > Math.max(0.005, most * 0.15)) { sum += p; speaks++; }
        if (speaks == 0) return x;
        double by = Math.min(8, LOUD / Math.sqrt(sum / speaks)), bend = 0.6;
        float[] out = new float[x.length];
        for (int i = 0; i < x.length; i++) {
            double v = x[i] * by, size = Math.abs(v);
            out[i] = (float) (size > bend ? Math.signum(v) * (bend + (1 - bend) * Math.tanh((size - bend) / (1 - bend))) : v);
        }
        return out;
    }

    private static byte[] wav(float[] all, int rate) {
        ByteBuffer out = ByteBuffer.allocate(44 + all.length * 2).order(ByteOrder.LITTLE_ENDIAN);
        out.put("RIFF".getBytes(StandardCharsets.US_ASCII)).putInt(36 + all.length * 2).put("WAVEfmt ".getBytes(StandardCharsets.US_ASCII)).putInt(16).putShort((short) 1).putShort((short) 1).putInt(rate).putInt(rate * 2).putShort((short) 2).putShort((short) 16)
                .put("data".getBytes(StandardCharsets.US_ASCII)).putInt(all.length * 2);
        for (float x : all) out.putShort((short) Math.round(Math.max(-1f, Math.min(1f, x)) * 32767));
        return out.array();
    }
}
