package com.scimeta.app.ui.upload;

import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import androidx.appcompat.app.AppCompatActivity;
import androidx.lifecycle.Observer;

import com.scimeta.app.R;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.detail.DetailActivity;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Жүктеуден кейінгі аяқтау:
 *   1. дискімен үйлестіру + серверден канондық метадеректерді тарту
 *   2. авторлар/санат пайда болған сәтте DetailActivity-ді ашу
 *
 * Күту шегі 6 с — AI кейде авторларды таппайды, сонда да ашылады.
 */
public final class PostUploadFlow {

    private static final long TIMEOUT_MS = 6000L;

    private PostUploadFlow() { }

    public static void open(AppCompatActivity activity, MainViewModel vm, String publicationId) {
        if (activity == null || vm == null || publicationId == null) return;

        vm.repo.refreshFromDisk(true);
        vm.syncNow();

        final Handler handler = new Handler(Looper.getMainLooper());
        final long deadline = SystemClock.elapsedRealtime() + TIMEOUT_MS;
        final AtomicBoolean fired = new AtomicBoolean(false);

        final Observer<List<Publication>> watcher = new Observer<List<Publication>>() {
            @Override
            public void onChanged(List<Publication> list) {
                Publication p = locate(vm, publicationId);
                boolean ready = isComplete(p);
                boolean expired = SystemClock.elapsedRealtime() > deadline;
                if ((ready || expired) && fired.compareAndSet(false, true)) {
                    vm.visible().removeObserver(this);
                    handler.removeCallbacksAndMessages(null);
                    launch(activity, publicationId, ready);
                }
            }
        };
        vm.visible().observe(activity, watcher);

        handler.postDelayed(() -> {
            if (fired.compareAndSet(false, true)) {
                vm.visible().removeObserver(watcher);
                launch(activity, publicationId, false);
            }
        }, TIMEOUT_MS);
    }

    private static Publication locate(MainViewModel vm, String id) {
        for (Publication p : vm.repo.snapshot()) {
            if (id.equals(p.id)) return p;
        }
        return null;
    }

    private static boolean isComplete(Publication p) {
        if (p == null || p.serverId == null) return false;
        boolean hasAuthors = p.authors != null && !p.authors.isEmpty();
        boolean hasCategory = p.category != null && !p.category.trim().isEmpty()
                && !"Unknown".equalsIgnoreCase(p.category.trim());
        return hasAuthors || hasCategory;
    }

    private static void launch(AppCompatActivity activity, String id, boolean ready) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        LifecycleLogger.log("PostUploadFlow", "open detail ready=" + ready);
        Intent intent = DetailActivity.intent(activity, id);
        activity.startActivity(intent);
        activity.overridePendingTransition(R.anim.scimeta_fade_in, R.anim.scimeta_fade_out);
    }
}