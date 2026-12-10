package com.scimeta.app.core.theme;

import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.os.Handler;
import android.os.Looper;

import androidx.appcompat.app.AppCompatActivity;
import androidx.appcompat.app.AppCompatDelegate;

import com.scimeta.app.core.prefs.SettingsStore;

/**
 * Теманы бірден қолдану.
 *
 * AppCompat әдетте Activity-ді өзі қайта құрады. Бірақ кейбір жағдайда
 * (мысалы FOLLOW_SYSTEM → нақты режим, немесе конфигурация кеші) бұл
 * болмай қалады. Сондықтан қысқа кідіріспен тексеріп, қажет болса
 * бір рет қана recreate() жасаймыз — қосарлану жоқ.
 */
public final class ThemeManager {

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final long VERIFY_DELAY_MS = 320L;

    private static boolean verifyScheduled = false;

    private ThemeManager() { }

    /** Баптауды сақтап, теманы дереу қолдану. */
    public static void apply(AppCompatActivity activity, int mode) {
        if (activity == null) return;

        new SettingsStore(activity).setThemeMode(mode);

        int desired = desiredNight(mode);
        int current = currentNight(activity);

        AppCompatDelegate.setDefaultNightMode(mode);

        if (current == desired) return;   // көрініс әжептәуір дұрыс — жыпылықтау қажет емес
        scheduleVerify(activity, desired);
    }

    /** Ағымдағы көрініс қараңғы ма. */
    public static boolean isDark(Context ctx) {
        return currentNight(ctx) == Configuration.UI_MODE_NIGHT_YES;
    }

    // ------------------------------------------------------------------

    private static void scheduleVerify(AppCompatActivity activity, int desired) {
        if (verifyScheduled) return;
        verifyScheduled = true;

        final AppCompatActivity ref = activity;
        MAIN.postDelayed(() -> {
            verifyScheduled = false;
            if (ref.isFinishing() || ref.isDestroyed()) return;   // AppCompat қайта құрды
            if (currentNight(ref) == desired) return;             // бәрі дұрыс қолданылды
            ref.recreate();
            ref.overridePendingTransition(android.R.anim.fade_in, android.R.anim.fade_out);
        }, VERIFY_DELAY_MS);
    }

    private static int currentNight(Context ctx) {
        int flag = ctx.getResources().getConfiguration().uiMode
                & Configuration.UI_MODE_NIGHT_MASK;
        return flag == Configuration.UI_MODE_NIGHT_YES
                ? Configuration.UI_MODE_NIGHT_YES
                : Configuration.UI_MODE_NIGHT_NO;
    }

    private static int desiredNight(int mode) {
        if (mode == AppCompatDelegate.MODE_NIGHT_YES) return Configuration.UI_MODE_NIGHT_YES;
        if (mode == AppCompatDelegate.MODE_NIGHT_NO) return Configuration.UI_MODE_NIGHT_NO;
        // FOLLOW_SYSTEM — құрылғының нақты күйі (app override емес)
        int flag = Resources.getSystem().getConfiguration().uiMode
                & Configuration.UI_MODE_NIGHT_MASK;
        return flag == Configuration.UI_MODE_NIGHT_YES
                ? Configuration.UI_MODE_NIGHT_YES
                : Configuration.UI_MODE_NIGHT_NO;
    }
}