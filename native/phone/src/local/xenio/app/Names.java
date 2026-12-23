package local.xenio.app;

import com.k2fsa.sherpa.onnx.KeywordSpotter;
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig;
import com.k2fsa.sherpa.onnx.OnlineModelConfig;
import com.k2fsa.sherpa.onnx.OnlineStream;
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig;

/** Knows its own name when it hears it: the same small model as on your Mac (sherpa-onnx, Apache License 2.0). It runs on the phone, without the internet. */
final class Names {
    static final String[] FILES = {"tokens.txt", "encoder.onnx", "decoder.onnx", "joiner.onnx", "names.txt"};
    private final KeywordSpotter model;
    private final OnlineStream sound;

    /**
     * ``folder``: where FILES are. Tuned with Indian, British and American voices. Generous, for the open app: 24 of 30 were heard, also who speaks on in one breath, and in 50 minutes
     * of talk that was not for XENIO it was wrong four times. ``strict``, for all day: 21 of 30, and never wrong in the same 50 minutes.
     */
    Names(String folder, boolean strict) {
        OnlineTransducerModelConfig parts = OnlineTransducerModelConfig.builder().setEncoder(folder + "/encoder.onnx").setDecoder(folder + "/decoder.onnx").setJoiner(folder + "/joiner.onnx").build();
        OnlineModelConfig how = OnlineModelConfig.builder().setTransducer(parts).setTokens(folder + "/tokens.txt").setNumThreads(1).setDebug(false).build();
        model = new KeywordSpotter(KeywordSpotterConfig.builder().setOnlineModelConfig(how).setKeywordsFile(folder + "/names.txt").setKeywordsThreshold(strict ? 0.15f : 0.05f).setKeywordsScore(strict ? 2f : 3f).setNumTrailingBlanks(1).build());
        sound = model.createStream();
    }

    /** 16,000 samples a second. True once, when the name was just said. */
    boolean heard(short[] now, int n) {
        float[] part = new float[n];
        for (int i = 0; i < n; i++) part[i] = now[i] / 32768f;
        sound.acceptWaveform(part, Tape.RATE);
        while (model.isReady(sound)) {
            model.decode(sound);
            if (!model.getResult(sound).getKeyword().isEmpty()) { forget(); return true; }
        }
        return false;
    }

    void forget() { model.reset(sound); }
}
