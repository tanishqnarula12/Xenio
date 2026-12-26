package local.xenio.app;

import java.nio.file.Files;
import java.nio.file.Paths;

/** XENIO's own voice as the phone makes it, for tests/test_phone_native.py: the model's folder, where the sound goes, and what is said, and the number of the voice. */
final class Speaks {
    public static void main(String[] a) throws Exception {
        Files.write(Paths.get(a[1]), new Speaker(a[0], 4).say(Words.said(a[2]), Integer.parseInt(a[3])));
        System.exit(0);
    }
}
