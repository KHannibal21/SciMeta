package com.scimeta.app.core.util;

import android.app.Activity;
import android.app.Application;
import android.os.Bundle;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

/**
 * Өмірлік циклді Logcat-қа жазу (талап 6).
 * Тег: SciMetaLifecycle — Logcat сүзгісі: tag:SciMetaLifecycle
 */
public final class LifecycleLogger implements Application.ActivityLifecycleCallbacks {

    private static final String TAG = "SciMetaLifecycle";

    /** Компонент деңгейіндегі лог (Activity / Fragment). */
    public static void log(Object owner, String event) {
        Log.d(TAG, owner.getClass().getSimpleName() + " → " + event);
    }

    public static void log(Object owner, String event, String extra) {
        Log.d(TAG, owner.getClass().getSimpleName() + " → " + event + " (" + extra + ")");
    }

    /** Application деңгейінде тіркеу — барлық Activity автоматты логтанады. */
    public static void register(Application app) {
        app.registerActivityLifecycleCallbacks(new LifecycleLogger());
    }

    @Override
    public void onActivityCreated(@NonNull Activity a, @Nullable Bundle s) {
        Log.i(TAG, a.getClass().getSimpleName() + " onCreate, restored=" + (s != null));
    }

    @Override
    public void onActivityStarted(@NonNull Activity a) {
        Log.i(TAG, a.getClass().getSimpleName() + " onStart");
    }

    @Override
    public void onActivityResumed(@NonNull Activity a) {
        Log.i(TAG, a.getClass().getSimpleName() + " onResume");
    }

    @Override
    public void onActivityPaused(@NonNull Activity a) {
        Log.i(TAG, a.getClass().getSimpleName() + " onPause");
    }

    @Override
    public void onActivityStopped(@NonNull Activity a) {
        Log.i(TAG, a.getClass().getSimpleName() + " onStop");
    }

    @Override
    public void onActivitySaveInstanceState(@NonNull Activity a, @NonNull Bundle out) {
        Log.i(TAG, a.getClass().getSimpleName() + " onSaveInstanceState");
    }

    @Override
    public void onActivityDestroyed(@NonNull Activity a) {
        Log.i(TAG, a.getClass().getSimpleName() + " onDestroy, finishing=" + a.isFinishing());
    }
}