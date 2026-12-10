package com.scimeta.app.core.prefs;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.appcompat.app.AppCompatDelegate;

import com.scimeta.app.BuildConfig;

/**
 * Қосымша баптаулары.
 *
 * ЕКІ ФАЙЛ:
 *   scimeta.settings — бэкапталатын баптаулар (тема, тіл, сұрыптау, endpoint)
 *   scimeta.device   — ҚҰРЫЛҒЫҒА ТӘН күй (онбординг, first_run).
 *                      Бэкаптан шығарылған → қайта орнатқанда онбординг қайта көрсетіледі.
 */
public class SettingsStore {

    private static final String FILE = "scimeta.settings";
    private static final String DEVICE_FILE = "scimeta.device";

    private static final String K_THEME = "theme_mode";
    private static final String K_LANG = "language";
    private static final String K_SERVER = "server_url";
    private static final String K_SORT = "default_sort";
    private static final String K_DESC = "default_desc";
    private static final String K_LAST_SYNC = "last_sync_at";
    private static final String K_AUTO_SYNC = "auto_sync";
    private static final String K_SYNC_LIMIT = "sync_limit";
    private static final String K_VIEW_MODE = "view_mode";
    private static final String K_RESOLVED = "resolved_url";

    // Құрылғыға тән
    private static final String K_FIRST_RUN = "first_run";
    private static final String K_ONBOARDING = "onboarding_done";
    private static final String K_INSTALL_ID = "install_id";

    private final SharedPreferences prefs;
    private final SharedPreferences device;

    public SettingsStore(Context context) {
        Context app = context.getApplicationContext();
        prefs = app.getSharedPreferences(FILE, Context.MODE_PRIVATE);
        device = app.getSharedPreferences(DEVICE_FILE, Context.MODE_PRIVATE);
    }

    // ------------------------------------------------------------------
    // Бэкапталатын баптаулар
    // ------------------------------------------------------------------

    public int getThemeMode() {
        return prefs.getInt(K_THEME, AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM);
    }

    public void setThemeMode(int mode) {
        prefs.edit().putInt(K_THEME, mode).apply();
    }

    /** "" = жүйелік тіл. */
    public String getLanguage() {
        return prefs.getString(K_LANG, "");
    }

    public void setLanguage(String tag) {
        prefs.edit().putString(K_LANG, tag == null ? "" : tag).apply();
    }

    public String getServerUrl() {
        return prefs.getString(K_SERVER, BuildConfig.API_BASE_URL);
    }

    public void setServerUrl(String url) {
        prefs.edit().putString(K_SERVER, url).apply();
    }

    public String getDefaultSort() {
        return prefs.getString(K_SORT, "DATE");
    }

    public void setDefaultSort(String field) {
        prefs.edit().putString(K_SORT, field).apply();
    }

    public boolean getDefaultDesc() {
        return prefs.getBoolean(K_DESC, true);
    }

    public void setDefaultDesc(boolean desc) {
        prefs.edit().putBoolean(K_DESC, desc).apply();
    }

    public long getLastSyncAt() {
        return prefs.getLong(K_LAST_SYNC, 0L);
    }

    public void setLastSyncAt(long value) {
        prefs.edit().putLong(K_LAST_SYNC, value).apply();
    }

    public boolean isAutoSync() {
        return prefs.getBoolean(K_AUTO_SYNC, true);
    }

    public void setAutoSync(boolean value) {
        prefs.edit().putBoolean(K_AUTO_SYNC, value).apply();
    }

    public int getSyncLimit() {
        return prefs.getInt(K_SYNC_LIMIT, 200);
    }

    public void setSyncLimit(int value) {
        prefs.edit().putInt(K_SYNC_LIMIT, Math.max(20, Math.min(1000, value))).apply();
    }

    public String getViewMode() {
        return prefs.getString(K_VIEW_MODE, "LIST");
    }

    public void setViewMode(String mode) {
        prefs.edit().putString(K_VIEW_MODE, mode).apply();
    }

    public String getResolvedUrl() {
        return prefs.getString(K_RESOLVED, null);
    }

    public void setResolvedUrl(String url) {
        prefs.edit().putString(K_RESOLVED, url).apply();
    }

    public void clearResolvedUrl() {
        prefs.edit().remove(K_RESOLVED).apply();
    }

    // ------------------------------------------------------------------
    // Құрылғыға тән күй (бэкапталмайды)
    // ------------------------------------------------------------------

    public boolean isFirstRun() {
        return device.getBoolean(K_FIRST_RUN, true);
    }

    public void setFirstRun(boolean value) {
        device.edit().putBoolean(K_FIRST_RUN, value).apply();
    }

    public boolean isOnboardingDone() {
        return device.getBoolean(K_ONBOARDING, false);
    }

    public void setOnboardingDone(boolean value) {
        device.edit().putBoolean(K_ONBOARDING, value).apply();
    }

    /** Орнатудың бірегей ID — бэкап қалпына келтірілгенін анықтауға болады. */
    public String installId() {
        String existing = device.getString(K_INSTALL_ID, null);
        if (existing != null) return existing;
        String fresh = java.util.UUID.randomUUID().toString();
        device.edit().putString(K_INSTALL_ID, fresh).apply();
        return fresh;
    }

    // ------------------------------------------------------------------

    public void clear() {
        prefs.edit().clear().apply();
        device.edit().clear().apply();
    }
}