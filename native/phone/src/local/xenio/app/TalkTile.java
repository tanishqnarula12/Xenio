package local.xenio.app;

import android.app.PendingIntent;
import android.content.Intent;
import android.os.Build;
import android.service.quicksettings.TileService;

/** "Talk to XENIO" among the quick settings. */
public final class TalkTile extends TileService {
    @Override public void onClick() {
        unlockAndRun(() -> {
            Intent talk = new Intent(this, MainActivity.class).setAction("tile").putExtra("place", "talk").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            if (Build.VERSION.SDK_INT >= 34) startActivityAndCollapse(PendingIntent.getActivity(this, 14, talk, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)); else startActivityAndCollapse(talk);
        });
    }
}
