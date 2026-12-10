package com.scimeta.app.core.util;

import android.content.Context;
import android.content.res.Configuration;

import com.scimeta.app.R;

/**
 * Экран пішімін анықтау (талап 8, 12).
 * two_pane ресурсы values/ мен values-sw600dp/ ішінде анықталған.
 */
public final class DeviceProfile {

    private DeviceProfile() { }

    /** Планшет: тізім мен деталь бір уақытта көрсетіледі. */
    public static boolean isTwoPane(Context ctx) {
        return ctx.getResources().getBoolean(R.bool.two_pane);
    }

    public static boolean isLandscape(Context ctx) {
        return ctx.getResources().getConfiguration().orientation
                == Configuration.ORIENTATION_LANDSCAPE;
    }

    public static int screenWidthDp(Context ctx) {
        return ctx.getResources().getConfiguration().screenWidthDp;
    }
}