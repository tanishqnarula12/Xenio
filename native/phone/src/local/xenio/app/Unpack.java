package local.xenio.app;

import java.io.EOFException;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.function.Predicate;

/** Opens a .tar.bz2, which Android cannot by itself. Only what is wanted is written, and never outside its folder. Nothing of Android in here, so it is tested on the Mac. */
final class Unpack extends InputStream {
    private static final long BLOCK = 0x314159265359L, END = 0x177245385090L;
    private static final int[] CRC = new int[256];
    static {
        for (int i = 0; i < 256; i++) {
            int c = i << 24;
            for (int k = 0; k < 8; k++) c = c < 0 ? c << 1 ^ 0x04c11db7 : c << 1;
            CRC[i] = c;
        }
    }

    private final InputStream in;
    private final byte[] raw = new byte[1 << 16], one = new byte[1];
    private int at, end, bits;
    private long held;
    private int[] next = new int[0];  // the block, each entry: a byte, and above it where the one after it is
    private int left, spot, last = -1, same, again, crc, wanted;
    private boolean started, over;

    private Unpack(InputStream in) throws IOException {
        this.in = in;
        begin();
    }

    // ---- the archive ----

    /** ``wants``: the path inside the first folder of the archive. Back: how many files were written. */
    static int all(InputStream packed, File into, Predicate<String> wants) throws IOException {
        Unpack from = new Unpack(packed);
        byte[] head = new byte[512], some = new byte[1 << 16];
        String root = into.getCanonicalPath() + File.separator, longer = "";
        int n = 0;
        while (from.whole(head, 512)) {
            if (head[0] == 0) break;  // the end of a tar is zeros
            long size = size(head);
            char kind = (char) head[156];
            String name = !longer.isEmpty() ? longer : text(head, 345, 155).isEmpty() || !text(head, 257, 5).equals("ustar") ? text(head, 0, 100) : text(head, 345, 155) + "/" + text(head, 0, 100);
            longer = "";
            long rest = (size + 511) / 512 * 512;
            if (kind == 'L' && size < 4096) {  // GNU's way to write a long name: it stands before the file
                byte[] more = new byte[(int) rest];
                if (!from.whole(more, more.length)) throw new EOFException();
                longer = text(more, 0, (int) size);
                continue;
            }
            String inside = name.substring(name.replaceFirst("^\\./", "").indexOf('/') + 1 + (name.startsWith("./") ? 2 : 0));
            boolean keep = (kind == '0' || kind == 0) && !inside.isEmpty() && wants.test(inside);
            OutputStream out = null;
            if (keep) {
                File file = new File(into, inside);
                if (!file.getCanonicalPath().startsWith(root)) throw new IOException("a file that wants out of its folder");
                File folder = file.getParentFile();
                if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("no room for a folder");
                out = new FileOutputStream(file);
                n++;
            }
            try {
                for (long i = 0; i < rest; ) {
                    int got = from.read(some, 0, (int) Math.min(some.length, rest - i));
                    if (got < 0) throw new EOFException();
                    if (out != null && i < size) out.write(some, 0, (int) Math.min(got, size - i));
                    i += got;
                }
            } finally { if (out != null) out.close(); }
        }
        while (from.read(some, 0, some.length) >= 0) { /* to its very end, so that its checksum is known */ }
        return n;
    }

    private static String text(byte[] b, int from, int most) {
        int n = 0;
        while (n < most && b[from + n] != 0) n++;
        return new String(b, from, n, StandardCharsets.UTF_8);
    }

    private static long size(byte[] head) throws IOException {
        long out = 0;
        for (int i = 124; i < 136; i++) {
            if (head[i] >= '0' && head[i] <= '7') out = out * 8 + head[i] - '0';
            else if (head[i] != 0 && head[i] != ' ') throw new IOException("not a tar");
        }
        return out;
    }

    private boolean whole(byte[] into, int n) throws IOException {
        for (int i = 0; i < n; ) {
            int got = read(into, i, n - i);
            if (got < 0) { if (i == 0) return false; throw new EOFException(); }
            i += got;
        }
        return true;
    }

    // ---- bzip2 ----

    @Override public int read() throws IOException { return read(one, 0, 1) < 0 ? -1 : one[0] & 255; }

    @Override public int read(byte[] to, int from, int n) throws IOException {
        int i = 0;
        while (i < n) {
            if (again > 0) { to[from + i++] = (byte) last; crc = crc << 8 ^ CRC[crc >>> 24 ^ last]; again--; continue; }
            if (left == 0) {
                if (over || !block()) return i == 0 ? -1 : i;
                continue;
            }
            int x = next[spot], b = x & 255;
            spot = x >>> 8;
            left--;
            if (same == 4) {  // four alike, and then how many more of them
                again = b;
                same = 0;
                continue;
            }
            same = b == last ? same + 1 : 1;
            last = b;
            to[from + i++] = (byte) b;
            crc = crc << 8 ^ CRC[crc >>> 24 ^ b];
        }
        return i;
    }

    private void check() throws IOException { if (~crc != wanted) throw new IOException("it is broken"); }

    private void begin() throws IOException {
        if (bits(8) != 'B' || bits(8) != 'Z' || bits(8) != 'h') throw new IOException("not a bzip2");
        int level = bits(8) - '0';
        if (level < 1 || level > 9) throw new IOException("not a bzip2");
        if (next.length < level * 100_000) next = new int[level * 100_000];
    }

    private int bits(int n) throws IOException {
        while (bits < n) {
            if (at == end) { end = in.read(raw); at = 0; if (end <= 0) { end = 0; throw new EOFException(); } }
            held = held << 8 | raw[at++] & 255;
            bits += 8;
        }
        bits -= n;
        return (int) (held >>> bits) & (n == 32 ? -1 : (1 << n) - 1);
    }

    private boolean more() throws IOException {
        if (bits > 0) return true;
        if (at < end) return true;
        end = in.read(raw);
        at = 0;
        if (end <= 0) { end = 0; return false; }
        return true;
    }

    private boolean block() throws IOException {
        if (started) check();
        long mark = (long) bits(24) << 24 | bits(24);
        if (mark == END) {
            bits(32);
            bits -= bits % 8;
            started = false;
            if (!more()) { over = true; return false; }
            begin();
            return block();
        }
        if (mark != BLOCK) throw new IOException("it is broken");
        wanted = bits(16) << 16 | bits(16);
        if (bits(1) != 0) throw new IOException("too old");
        int first = bits(24), used = bits(16), n = 0;
        byte[] symbols = new byte[256];
        for (int i = 0; i < 16; i++) {
            if ((used & 0x8000 >> i) == 0) continue;
            int some = bits(16);
            for (int k = 0; k < 16; k++) if ((some & 0x8000 >> k) != 0) symbols[n++] = (byte) (i * 16 + k);
        }
        int size = n + 2, groups = bits(3), picks = bits(15);
        if (n == 0 || groups < 2 || groups > 6 || picks < 1) throw new IOException("it is broken");
        byte[] pick = new byte[picks], order = {0, 1, 2, 3, 4, 5};
        for (int i = 0; i < picks; i++) {
            int k = 0;
            while (bits(1) == 1) if (++k >= groups) throw new IOException("it is broken");
            byte g = order[k];
            System.arraycopy(order, 0, order, 1, k);
            order[0] = pick[i] = g;
        }
        int[][] limit = new int[groups][22], base = new int[groups][22], sorted = new int[groups][size];
        int[] shortest = new int[groups];
        for (int g = 0; g < groups; g++) {
            int[] length = new int[size];
            int now = bits(5);
            for (int i = 0; i < size; i++) {
                while (bits(1) == 1) now += bits(1) == 0 ? 1 : -1;
                if (now < 1 || now > 20) throw new IOException("it is broken");
                length[i] = now;
            }
            int low = 20, high = 1, k = 0, code = 0;
            for (int l : length) { low = Math.min(low, l); high = Math.max(high, l); }
            for (int l = low; l <= high; l++) {
                int from = k;
                for (int i = 0; i < size; i++) if (length[i] == l) sorted[g][k++] = i;
                base[g][l] = from - code;
                code += k - from;
                limit[g][l] = code - 1;
                code <<= 1;
            }
            for (int l = high + 1; l < 22; l++) limit[g][l] = Integer.MAX_VALUE;
            for (int l = 0; l < low; l++) limit[g][l] = -1;
            shortest[g] = low;
        }
        int[] count = new int[256], next = this.next;
        int all = 0, run = 0, step = 1, g = -1, inGroup = 0;
        for (; ; ) {
            if (inGroup == 0) { if (++g >= picks) throw new IOException("it is broken"); inGroup = 50; }
            inGroup--;
            int t = pick[g], l = shortest[t], code = bits(l);
            while (code > limit[t][l]) { if (++l > 20) throw new IOException("it is broken"); code = code << 1 | bits(1); }
            int where = code + base[t][l];
            if (where < 0 || where >= size) throw new IOException("it is broken");
            int symbol = sorted[t][where];
            if (symbol < 2) {  // how often the front one comes, in a way of counting that has only ones and twos
                run += step << symbol;
                step <<= 1;
                if (run > next.length) throw new IOException("it is broken");
                continue;
            }
            if (run > 0) {
                int b = symbols[0] & 255;
                if (all + run > next.length) throw new IOException("it is broken");
                count[b] += run;
                while (run > 0) { next[all++] = b; run--; }
                step = 1;
            }
            if (symbol == n + 1) break;
            byte b = symbols[symbol - 1];
            System.arraycopy(symbols, 0, symbols, 1, symbol - 1);
            symbols[0] = b;
            if (all >= next.length) throw new IOException("it is broken");
            count[b & 255]++;
            next[all++] = b & 255;
        }
        if (first >= all) throw new IOException("it is broken");
        for (int i = 0, sum = 0; i < 256; i++) { int c = count[i]; count[i] = sum; sum += c; }
        for (int i = 0; i < all; i++) { int b = next[i] & 255; next[count[b]++] |= i << 8; }
        spot = next[first] >>> 8;
        left = all;
        crc = -1;
        last = -1;
        same = again = 0;
        started = true;
        return true;
    }
}
