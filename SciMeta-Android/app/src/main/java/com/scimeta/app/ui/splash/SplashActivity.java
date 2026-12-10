package com.scimeta.app.ui.splash;

import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;

import com.scimeta.app.R;
import com.scimeta.app.core.auth.AuthSession;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.theme.ThemeManager;
import com.scimeta.app.core.util.Insets;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.databinding.ActivitySplashBinding;
import com.scimeta.app.ui.auth.LoginActivity;
import com.scimeta.app.ui.main.MainActivity;
import com.scimeta.app.ui.onboarding.OnboardingActivity;

/**
 * Маршрутизатор іске қосу.
 *   онбординг жоқ → OnboardingActivity
 *   токен жоқ     → LoginActivity
 *   барлығы бар   → MainActivity
 * Өзі стекте қалмайды (finish).
 */
public class SplashActivity extends AppCompatActivity {

    private static final long BRAND_DELAY_MS = 700L;

    private ActivitySplashBinding b;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean routed;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivitySplashBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());
        Insets.apply(b.splashRoot, Insets.ALL);
        b.mesh.setDark(ThemeManager.isDark(this));

        handler.postDelayed(this::route, BRAND_DELAY_MS);
    }

    private void route() {
        if (routed || isFinishing()) return;
        routed = true;

        SettingsStore settings = new SettingsStore(this);
        AuthSession session = AuthSession.get(this);
        boolean introDone = settings.isOnboardingDone();
        boolean hasSession = session.hasSession();

        android.util.Log.i("SciMetaRoute",
                "onboarding_done=" + introDone + " hasSession=" + hasSession
                        + " tokenReady=" + session.isAuthenticated());

        Class<?> target;
        String reason;
        if (!introDone) {
            target = OnboardingActivity.class;
            reason = "onboarding not completed";
        } else if (!hasSession) {
            target = LoginActivity.class;
            reason = "no stored session";
        } else {
            // Токен уақытша оқылмаса да кіреміз — жергілікті кітапхана жұмыс істейді
            target = MainActivity.class;
            reason = session.isAuthenticated() ? "session ok" : "session stored, offline";
        }

        android.util.Log.i("SciMetaRoute", "→ " + target.getSimpleName() + " (" + reason + ")");
        LifecycleLogger.log(this, "route → " + target.getSimpleName());

        Intent intent = new Intent(this, target);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(intent);
        overridePendingTransition(R.anim.scimeta_fade_in, R.anim.scimeta_fade_out);
        finish();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        b = null;
        super.onDestroy();
    }

    @Override
    protected void attachBaseContext(android.content.Context newBase) {
        super.attachBaseContext(LanguageManager.wrap(newBase));
    }
}