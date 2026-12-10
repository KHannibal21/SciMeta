package com.scimeta.app.core.util;

import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;

import androidx.appcompat.app.AppCompatActivity;
import androidx.core.os.ConfigurationCompat;
import androidx.core.os.LocaleListCompat;

import com.scimeta.app.core.prefs.SettingsStore;

import java.util.Locale;

/**
 * Тілді басқару — AppCompat per-app locales API-ынсыз (recreate жоқ).
 *
 * МАҢЫЗДЫ: Resources.updateConfiguration() — уақытша мутация.
 * ResourcesManager базалық конфигурацияны қайта қолдануы мүмкін,
 * сондықтан ensure() ӘР инфляция/навигация алдында шақырылады.
 * Идемпотент: локаль дұрыс болса ештеңе істемейді.
 */
public final class LanguageManager {

    private LanguageManager() { }

    public static String currentTag(Context context) {
        String tag = new SettingsStore(context).getLanguage();
        return tag == null ? "" : tag;
    }

    public static Locale systemLocale() {
        LocaleListCompat locales = ConfigurationCompat.getLocales(
                Resources.getSystem().getConfiguration());
        if (!locales.isEmpty() && locales.get(0) != null) return locales.get(0);
        return Locale.getDefault();
    }

    public static Locale resolve(String tag) {
        return (tag == null || tag.isEmpty()) ? systemLocale() : Locale.forLanguageTag(tag);
    }

    /** Activity.attachBaseContext: super.attachBaseContext(LanguageManager.wrap(newBase)); */
    public static Context wrap(Context base) {
        String tag = currentTag(base);
        Locale locale = resolve(tag);
        Locale.setDefault(locale);
        if (tag.isEmpty()) return base;
        Configuration config = new Configuration(base.getResources().getConfiguration());
        config.setLocale(locale);
        config.setLayoutDirection(locale);
        return base.createConfigurationContext(config);
    }

    /** Сақталған тілді ағымдағы Resources-қа қайта қолдану. */
    public static void ensure(Context context) {
        if (context == null) return;
        Locale locale = resolve(currentTag(context));
        Locale.setDefault(locale);
        applyTo(context.getResources(), locale);
        Context app = context.getApplicationContext();
        if (app != null && app != context) applyTo(app.getResources(), locale);
    }

    @SuppressWarnings("deprecation")
    private static void applyTo(Resources res, Locale locale) {
        if (res == null) return;
        Configuration current = res.getConfiguration();
        Locale existing = current.getLocales().isEmpty()
                ? null : current.getLocales().get(0);
        if (existing != null && existing.equals(locale)) return;
        Configuration config = new Configuration(current);
        config.setLocale(locale);
        config.setLayoutDirection(locale);
        res.updateConfiguration(config, res.getDisplayMetrics());
    }

    /** Тілді ауыстыру: prefs + Resources. Activity ҚАЙТА ЖАСАЛМАЙДЫ. */
    public static void applyLanguage(AppCompatActivity activity, String newTag) {
        if (activity == null) return;
        new SettingsStore(activity).setLanguage(newTag == null ? "" : newTag);
        ensure(activity);
    }
}