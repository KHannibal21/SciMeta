package com.scimeta.app.ui.main;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.os.Bundle;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.widget.PopupMenu;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.fragment.app.Fragment;
import androidx.fragment.app.FragmentManager;
import androidx.navigation.NavController;
import androidx.navigation.NavDestination;
import androidx.navigation.NavGraph;
import androidx.navigation.NavOptions;
import androidx.navigation.fragment.NavHostFragment;

import com.scimeta.app.R;
import com.scimeta.app.core.auth.AuthSession;
import com.scimeta.app.core.theme.ThemeManager;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.core.util.NetworkMonitor;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.databinding.ActivityMainBinding;
import com.scimeta.app.ui.auth.LoginActivity;

import java.util.ArrayList;
import java.util.List;

/**
 * Негізгі хост.
 *
 * Тіл механикасы:
 *   • NavigationUI қолданылмайды — өз тыңдаушымыз бір рет тіркеледі
 *   • мәзір тақырыптары ОРНЫНДА жаңарады (clear/inflate ЖОҚ) →
 *     батырмалар қозғалмайды, қайта жасалмайды
 *   • тыңдаушылар шешіліп, таңдау қалпына келеді → екі рет басу жоқ
 *   • ағымдағы фрагмент detach/attach БӨЛЕК транзакцияларда жаңарады
 *   • ensure() әр навигация алдында — стектен қалпына келген
 *     фрагменттер onFragmentPreCreated-тен өтпейді
 */
public class MainActivity extends AppCompatActivity {

    private ActivityMainBinding binding;
    private NavController navController;
    private WindowInsetsCompat lastInsets;
    private AuthSession session;

    private boolean suppressSelection;
    private int currentDestinationId;

    private static boolean localeGuardInstalled;

    @Override
    protected void attachBaseContext(Context newBase) {
        super.attachBaseContext(LanguageManager.wrap(newBase));
    }

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");

        session = AuthSession.get(this);
        if (!session.hasSession()) {
            goToLogin();
            return;
        }

        LanguageManager.ensure(this);
        installLocaleGuard();

        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        binding = ActivityMainBinding.inflate(getLayoutInflater());
        setContentView(binding.getRoot());

        NavHostFragment host = (NavHostFragment) getSupportFragmentManager()
                .findFragmentById(R.id.nav_host);
        navController = host.getNavController();
        installFragmentLocaleGuard(host);

        attachBottomNavListeners();
        navController.addOnDestinationChangedListener(
                (controller, destination, arguments) -> {
                    currentDestinationId = destination.getId();
                    syncBottomNavSelection(destination.getId());
                });

        setupInsets();
        binding.mesh.setDark(ThemeManager.isDark(this));

        session.loggedOutEvent().observe(this, loggedOut -> {
            if (Boolean.TRUE.equals(loggedOut)) {
                session.consumeLogout();
                handleSignOut();
            }
        });

        if (savedInstanceState == null) {
            if (!NetworkMonitor.isOnline(this)) {
                Util.snack(findViewById(R.id.root), findViewById(R.id.bottom_nav),
                        getString(R.string.offline_mode_banner)).show();
            } else if (!session.isAuthenticated()) {
                Util.snack(findViewById(R.id.root), findViewById(R.id.bottom_nav),
                        getString(R.string.session_restore_pending)).show();
            }
        }
    }

    // ==================================================================
    // Төменгі навигация
    // ==================================================================

    private void attachBottomNavListeners() {
        binding.bottomNav.setOnItemSelectedListener(item -> {
            if (suppressSelection) return true;
            return navigateToTab(item.getItemId());
        });
        binding.bottomNav.setOnItemReselectedListener(item -> { });
    }

    private void detachBottomNavListeners() {
        binding.bottomNav.setOnItemSelectedListener(null);
        binding.bottomNav.setOnItemReselectedListener(null);
    }

    private boolean isTab(int destinationId) {
        Menu menu = binding.bottomNav.getMenu();
        for (int i = 0; i < menu.size(); i++) {
            if (menu.getItem(i).getItemId() == destinationId) return true;
        }
        return false;
    }

    private void syncBottomNavSelection(int destinationId) {
        if (binding == null || !isTab(destinationId)) return;
        if (binding.bottomNav.getSelectedItemId() == destinationId) return;
        suppressSelection = true;
        binding.bottomNav.setSelectedItemId(destinationId);
        suppressSelection = false;
    }

    /**
     * Тақырыптарды ОРНЫНДА жаңартады.
     *
     * clear() + inflateMenu() барлық батырманы жойып, бір-бірлеп қосады —
     * Material әр қосуда ені қайта бөлінеді, пункттер секіреді.
     * Мұнда тек setTitle() → құрылым өзгермейді, ені сол күйінде.
     *
     * @return false, егер ID/саны сәйкес келмесе (онда толық қайта құру керек)
     */
    private boolean refreshBottomNavTitles() {
        Menu live = binding.bottomNav.getMenu();
        Menu fresh = new PopupMenu(this, binding.bottomNav).getMenu();
        getMenuInflater().inflate(R.menu.bottom_nav_menu, fresh);

        if (live.size() != fresh.size()) return false;
        for (int i = 0; i < live.size(); i++) {
            MenuItem item = live.getItem(i);
            MenuItem source = fresh.findItem(item.getItemId());
            if (source == null) return false;
            CharSequence title = source.getTitle();
            if (title != null) item.setTitle(title);
        }
        return true;
    }

    private boolean navigateToTab(int destinationId) {
        if (navController == null) return false;
        NavDestination current = navController.getCurrentDestination();
        if (current != null && current.getId() == destinationId) return true;
        LanguageManager.ensure(this);
        try {
            int startId = NavGraph.findStartDestination(navController.getGraph()).getId();
            NavOptions options = new NavOptions.Builder()
                    .setLaunchSingleTop(true)
                    .setRestoreState(true)
                    .setPopUpTo(startId, false, true)
                    .build();
            navController.navigate(destinationId, null, options);
            return true;
        } catch (IllegalArgumentException | IllegalStateException exc) {
            LifecycleLogger.log(this, "tab navigate skipped: " + destinationId);
            return false;
        }
    }

    public void navigateTo(int destinationId) {
        if (navController == null || binding == null) return;
        NavDestination current = navController.getCurrentDestination();
        if (current != null && current.getId() == destinationId) return;
        if (isTab(destinationId)) {
            navigateToTab(destinationId);
            return;
        }
        LanguageManager.ensure(this);
        try {
            navController.navigate(destinationId);
        } catch (IllegalArgumentException | IllegalStateException exc) {
            LifecycleLogger.log(this, "navigate skipped: " + destinationId);
        }
    }

    // ==================================================================
    // Тіл ауысқанда
    // ==================================================================

    public void onLanguageChanged() {
        if (binding == null || navController == null) return;

        LanguageManager.ensure(this);

        int keep = currentDestinationId != 0
                ? currentDestinationId
                : binding.bottomNav.getSelectedItemId();

        suppressSelection = true;
        detachBottomNavListeners();

        if (!refreshBottomNavTitles()) {
            binding.bottomNav.getMenu().clear();
            binding.bottomNav.inflateMenu(R.menu.bottom_nav_menu);
        }
        if (keep != 0 && isTab(keep)
                && binding.bottomNav.getSelectedItemId() != keep) {
            binding.bottomNav.setSelectedItemId(keep);
        }

        attachBottomNavListeners();
        suppressSelection = false;

        refreshCurrentFragment();

        binding.mesh.setDark(ThemeManager.isDark(this));
        applyInsets();
    }

    /**
     * Ағымдағы фрагменттің вьюхін қайта инфляциялайды.
     * detach пен attach БӨЛЕК транзакцияларда — әйтпесе net-өзгеріс
     * нөл болып, вьюх қайта жасалмайды.
     */
    private void refreshCurrentFragment() {
        Fragment host = getSupportFragmentManager().findFragmentById(R.id.nav_host);
        if (!(host instanceof NavHostFragment)) return;
        FragmentManager fm = ((NavHostFragment) host).getChildFragmentManager();

        List<Fragment> targets = new ArrayList<>();
        Fragment primary = fm.getPrimaryNavigationFragment();
        if (primary != null && primary.isAdded()) {
            targets.add(primary);
        } else {
            for (Fragment f : fm.getFragments()) {
                if (f != null && f.isAdded() && f.getView() != null) targets.add(f);
            }
        }
        if (targets.isEmpty()) return;

        for (Fragment f : targets) {
            try {
                fm.beginTransaction().detach(f).commitNowAllowingStateLoss();
                fm.beginTransaction().attach(f).commitNowAllowingStateLoss();
            } catch (IllegalStateException exc) {
                LifecycleLogger.log(this, "fragment refresh skipped");
            }
        }
    }

    // ==================================================================
    // Тіл guard-тары
    // ==================================================================

    private void installLocaleGuard() {
        if (localeGuardInstalled) return;
        localeGuardInstalled = true;
        getApplication().registerActivityLifecycleCallbacks(
                new Application.ActivityLifecycleCallbacks() {
                    @Override
                    public void onActivityPreCreated(@NonNull Activity activity,
                                                     @Nullable Bundle savedInstanceState) {
                        LanguageManager.ensure(activity);
                    }

                    @Override
                    public void onActivityCreated(@NonNull Activity activity,
                                                  @Nullable Bundle savedInstanceState) {
                        LanguageManager.ensure(activity);
                    }

                    @Override
                    public void onActivityResumed(@NonNull Activity activity) {
                        LanguageManager.ensure(activity);
                    }

                    @Override public void onActivityStarted(@NonNull Activity a) { }
                    @Override public void onActivityPaused(@NonNull Activity a) { }
                    @Override public void onActivityStopped(@NonNull Activity a) { }
                    @Override public void onActivitySaveInstanceState(@NonNull Activity a,
                                                                      @NonNull Bundle b) { }
                    @Override public void onActivityDestroyed(@NonNull Activity a) { }
                });
    }

    private void installFragmentLocaleGuard(NavHostFragment host) {
        host.getChildFragmentManager().registerFragmentLifecycleCallbacks(
                new FragmentManager.FragmentLifecycleCallbacks() {
                    @Override
                    public void onFragmentPreAttached(@NonNull FragmentManager fm,
                                                      @NonNull Fragment f,
                                                      @NonNull Context context) {
                        LanguageManager.ensure(context);
                    }

                    @Override
                    public void onFragmentPreCreated(@NonNull FragmentManager fm,
                                                     @NonNull Fragment f,
                                                     @Nullable Bundle savedInstanceState) {
                        LanguageManager.ensure(MainActivity.this);
                    }

                    @Override
                    public void onFragmentResumed(@NonNull FragmentManager fm,
                                                  @NonNull Fragment f) {
                        LanguageManager.ensure(MainActivity.this);
                    }
                }, false);
    }

    // ==================================================================
    // Сессия
    // ==================================================================

    private void handleSignOut() {
        LifecycleLogger.log(this, "sign-out");
        PublicationRepository repo = PublicationRepository.get(this);
        AppExecutors.io(repo::clear);
        goToLogin();
    }

    private void goToLogin() {
        Intent intent = new Intent(this, LoginActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(intent);
        overridePendingTransition(R.anim.scimeta_fade_in, R.anim.scimeta_fade_out);
        finish();
    }

    // ==================================================================
    // Insets
    // ==================================================================

    private void setupInsets() {
        ViewCompat.setOnApplyWindowInsetsListener(binding.getRoot(), (v, insets) -> {
            lastInsets = insets;
            applyInsets();
            return insets;
        });
        binding.bottomNav.addOnLayoutChangeListener(
                (v, l, t, r, bottom, ol, ot, or, ob) -> {
                    if ((bottom - t) != (ob - ot)) applyInsets();
                });
        ViewCompat.requestApplyInsets(binding.getRoot());
    }

    private void applyInsets() {
        if (binding == null || lastInsets == null) return;
        androidx.core.graphics.Insets bars = lastInsets.getInsets(
                WindowInsetsCompat.Type.systemBars()
                        | WindowInsetsCompat.Type.displayCutout());
        androidx.core.graphics.Insets ime =
                lastInsets.getInsets(WindowInsetsCompat.Type.ime());
        boolean keyboard = lastInsets.isVisible(WindowInsetsCompat.Type.ime());

        setPaddingIfChanged(binding.bottomNav, bars.left, 0, bars.right, bars.bottom);
        binding.bottomNav.setVisibility(keyboard ? View.GONE : View.VISIBLE);
        setPaddingIfChanged(binding.navHost, bars.left, bars.top, bars.right, 0);

        int navHeight = binding.bottomNav.getHeight();
        if (navHeight == 0) {
            navHeight = getResources().getDimensionPixelSize(R.dimen.bottom_nav_h) + bars.bottom;
        }
        setBottomMargin(binding.navHost,
                keyboard ? Math.max(ime.bottom, bars.bottom) : navHeight);
    }

    private static void setPaddingIfChanged(View v, int l, int t, int r, int b) {
        if (v.getPaddingLeft() == l && v.getPaddingTop() == t
                && v.getPaddingRight() == r && v.getPaddingBottom() == b) return;
        v.setPadding(l, t, r, b);
    }

    private static void setBottomMargin(View v, int px) {
        ViewGroup.LayoutParams raw = v.getLayoutParams();
        if (!(raw instanceof ViewGroup.MarginLayoutParams)) return;
        ViewGroup.MarginLayoutParams lp = (ViewGroup.MarginLayoutParams) raw;
        if (lp.bottomMargin == px) return;
        lp.bottomMargin = px;
        v.setLayoutParams(lp);
    }

    @Override
    protected void onResume() {
        super.onResume();
        LanguageManager.ensure(this);
        if (binding != null) binding.mesh.setDark(ThemeManager.isDark(this));
    }

    @Override
    public void onConfigurationChanged(@NonNull Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        LanguageManager.ensure(this);
        if (binding != null) {
            binding.mesh.setDark(ThemeManager.isDark(this));
            ViewCompat.requestApplyInsets(binding.getRoot());
        }
    }

    @Override
    protected void onDestroy() {
        LifecycleLogger.log(this, "onDestroy");
        binding = null;
        super.onDestroy();
    }
}