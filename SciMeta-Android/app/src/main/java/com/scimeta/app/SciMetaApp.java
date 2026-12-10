package com.scimeta.app;

import android.app.Application;

import androidx.appcompat.app.AppCompatDelegate;
import androidx.core.os.LocaleListCompat;

import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.data.local.db.AppDatabase;
import com.scimeta.app.data.remote.RetrofitClient;
import com.scimeta.app.worker.SyncWorker;

/** Іске қосу нүктесі. Тіл бапталмаған болса — жүйелік тіл сақталады. */
public class SciMetaApp extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        LifecycleLogger.register(this);

        SettingsStore settings = new SettingsStore(this);
        AppCompatDelegate.setDefaultNightMode(settings.getThemeMode());

        String tag = settings.getLanguage();
        if (tag != null && !tag.isEmpty()) {
            LocaleListCompat current = AppCompatDelegate.getApplicationLocales();
            if (current.isEmpty() || !tag.equals(current.get(0).getLanguage())) {
                AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(tag));
            }
        }

        AppDatabase.get(this);
        RetrofitClient.api(this);
        PublicationRepository.get(this);

        SyncWorker.schedulePeriodic(this, settings.isAutoSync());
        if (settings.isAutoSync()) SyncWorker.requestNow(this);
    }
}