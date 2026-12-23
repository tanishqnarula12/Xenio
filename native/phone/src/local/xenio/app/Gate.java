package local.xenio.app;

/** Saves the battery: while the room is quiet nobody has to look for the name. What came just before a sound is looked at too, so the first letter is not missing. */
final class Gate {
    private static final int KEEPS = 10, STAYS = 15;  // pieces of 80 ms: nearly a second before, and more than a second after
    private final short[][] before = new short[KEEPS][];
    private int n, open;
    private float floor;

    interface Look { boolean at(short[] now, int count); }

    /** ``look`` says whether the name was in it; ``shut``: it may forget, because it is quiet now. */
    boolean heard(short[] now, int count, Look look, Runnable shut) {
        int loud = 0;
        for (int i = 0; i < count; i++) loud = Math.max(loud, Math.abs(now[i]));
        floor = floor == 0 ? Math.min(loud, 300) : loud < floor ? (floor + loud) / 2 : Math.min(2500, floor * 1.01f + 0.5f);
        if (loud > Math.max(180, floor * 1.8f)) {
            if (open == 0) {
                for (int i = Math.max(0, n - KEEPS); i < n; i++) look.at(before[i % KEEPS], before[i % KEEPS].length);
                n = 0;
            }
            open = STAYS;
        }
        if (open > 0) {
            if (look.at(now, count)) { open = n = 0; return true; }
            if (--open == 0) shut.run();
            return false;
        }
        before[n++ % KEEPS] = java.util.Arrays.copyOf(now, count);
        return false;
    }

    boolean open() { return open > 0; }

    void forget() { open = n = 0; }
}
