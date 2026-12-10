package com.scimeta.app.ui.onboarding;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;

import androidx.activity.OnBackPressedCallback;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.view.WindowCompat;
import androidx.viewpager2.widget.ViewPager2;

import com.scimeta.app.R;
import com.scimeta.app.core.auth.AuthSession;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.theme.ThemeManager;
import com.scimeta.app.core.util.Insets;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.databinding.ActivityOnboardingBinding;
import com.scimeta.app.ui.auth.LoginActivity;
import com.scimeta.app.ui.main.MainActivity;

/**
 * Таныстыру — АУТЕНТИФИКАЦИЯҒА ДЕЙІН міндетті қадам.
 * Аяқталғанда: токен бар → MainActivity, жоқ → LoginActivity.
 * Артқа қайту да флагты қояды (қайта көрсетілмейді).
 */
public class OnboardingActivity extends AppCompatActivity {

    private ActivityOnboardingBinding b;
    private SettingsStore settings;
    private int current = 0;
    private int last = 0;
    private boolean finished;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivityOnboardingBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());
        Insets.apply(b.getRoot(), Insets.ALL);

        settings = new SettingsStore(this);
        last = OnboardingPageFragment.pageCount() - 1;
        b.mesh.setDark(ThemeManager.isDark(this));

        b.pager.setAdapter(new OnboardingPagerAdapter(this));
        b.pager.setOffscreenPageLimit(1);
        b.pager.setPageTransformer((page, position) -> {
            float abs = Math.min(1f, Math.abs(position));
            page.setAlpha(1f - 0.55f * abs);
            float scale = 0.92f + 0.08f * (1f - abs);
            page.setScaleX(scale);
            page.setScaleY(scale);
        });

        b.indicator.setCount(last + 1);
        b.indicator.setActive(0, false);

        b.pager.registerOnPageChangeCallback(new ViewPager2.OnPageChangeCallback() {
            @Override
            public void onPageSelected(int position) {
                current = position;
                updateControls();
            }
        });

        b.btnNext.setOnClickListener(v -> {
            if (current < last) b.pager.setCurrentItem(current + 1, true);
            else complete();
        });
        b.btnBack.setOnClickListener(v -> {
            if (current > 0) b.pager.setCurrentItem(current - 1, true);
        });
        b.btnSkip.setOnClickListener(v -> complete());

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (current > 0) b.pager.setCurrentItem(current - 1, true);
                else complete();
            }
        });

        updateControls();
    }

    private void updateControls() {
        if (b == null) return;
        b.indicator.setAccent(ContextCompat.getColor(
                this, OnboardingPageFragment.accentColorRes(current)));
        b.indicator.setActive(current, true);
        b.btnBack.setVisibility(current > 0 ? View.VISIBLE : View.INVISIBLE);
        b.btnSkip.setVisibility(current < last ? View.VISIBLE : View.INVISIBLE);
        b.btnNext.setText(current == last ? R.string.onb_start : R.string.onb_next);
        b.btnNext.setIconResource(current == last ? R.drawable.ic_check : R.drawable.ic_chevron);
    }

    /** Флагты қойып, келесі қадамға өту (аутентификация немесе библиотека). */
    private void complete() {
        if (finished) return;
        finished = true;
        settings.setOnboardingDone(true);

        boolean authenticated = AuthSession.get(this).isAuthenticated();
        Class<?> target = authenticated ? MainActivity.class : LoginActivity.class;
        LifecycleLogger.log(this, "onboarding done → " + target.getSimpleName());

        Intent intent = new Intent(this, target);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(intent);
        overridePendingTransition(R.anim.scimeta_fade_in, R.anim.scimeta_fade_out);
        finish();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (b != null) b.mesh.setDark(ThemeManager.isDark(this));
    }

    @Override
    protected void onDestroy() {
        LifecycleLogger.log(this, "onDestroy");
        b = null;
        super.onDestroy();
    }

    @Override
    protected void attachBaseContext(android.content.Context newBase) {
        super.attachBaseContext(LanguageManager.wrap(newBase));
    }
}