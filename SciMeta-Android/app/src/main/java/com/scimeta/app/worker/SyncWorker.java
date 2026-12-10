package com.scimeta.app.worker;

import android.content.Context;

import androidx.annotation.NonNull;
import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.ExistingWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.data.SyncState;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Фондық синхрондау: offline кезегін итеріп, серверден жаңаларды тартады. */
public class SyncWorker extends Worker {

    private static final String UNIQUE_ONE_TIME = "scimeta-sync-now";
    private static final String UNIQUE_PERIODIC = "scimeta-sync-periodic";

    public SyncWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        SettingsStore settings = new SettingsStore(getApplicationContext());
        if (!settings.isAutoSync()) return Result.success();

        PublicationRepository repo = PublicationRepository.get(getApplicationContext());
        CountDownLatch latch = new CountDownLatch(1);
        final boolean[] ok = {true};

        repo.sync(settings.getSyncLimit(), new Callback<SyncState>() {
            @Override
            public void onSuccess(SyncState value) {
                ok[0] = value.phase != SyncState.Phase.ERROR;
                latch.countDown();
            }

            @Override
            public void onError(String message) {
                ok[0] = false;
                latch.countDown();
            }
        });

        try {
            if (!latch.await(4, TimeUnit.MINUTES)) return Result.retry();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return Result.retry();
        }
        return ok[0] ? Result.success() : Result.retry();
    }

    public static void requestNow(Context context) {
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build();
        OneTimeWorkRequest request = new OneTimeWorkRequest.Builder(SyncWorker.class)
                .setConstraints(constraints)
                .build();
        WorkManager.getInstance(context.getApplicationContext())
                .enqueueUniqueWork(UNIQUE_ONE_TIME, ExistingWorkPolicy.REPLACE, request);
    }

    public static void schedulePeriodic(Context context, boolean enabled) {
        WorkManager wm = WorkManager.getInstance(context.getApplicationContext());
        if (!enabled) {
            wm.cancelUniqueWork(UNIQUE_PERIODIC);
            return;
        }
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .setRequiresBatteryNotLow(true)
                .build();
        PeriodicWorkRequest request = new PeriodicWorkRequest.Builder(
                SyncWorker.class, 6, TimeUnit.HOURS)
                .setConstraints(constraints)
                .build();
        wm.enqueueUniquePeriodicWork(
                UNIQUE_PERIODIC, ExistingPeriodicWorkPolicy.KEEP, request);
    }
}