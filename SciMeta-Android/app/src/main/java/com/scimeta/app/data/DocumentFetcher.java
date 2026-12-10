package com.scimeta.app.data;

import android.content.Context;
import android.util.Log;

import androidx.annotation.Nullable;

import com.scimeta.app.R;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.NetworkMonitor;
import com.scimeta.app.data.remote.RetrofitClient;
import com.scimeta.app.domain.model.Publication;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

import okhttp3.ResponseBody;
import retrofit2.Response;

/**
 * Сервердегі құжат файлдарын жергілікті дискіге түсіру.
 *
 * Файлдар filesDir/documents ішінде жазылады — DocumentStore-мен бір каталог,
 * сондықтан find()/delete() олармен әдеттегідей жұмыс істейді.
 *
 * ensure()      — бір құжатты қажет кезде (ашу алдында)
 * fetchMissing()— синхронизациядан кейін жаппай, шектеулі пакетпен
 */
public final class DocumentFetcher {

    private static final String TAG = "SciMetaDocs";
    private static final String DIR_NAME = "documents";
    private static final AtomicBoolean BULK_RUNNING = new AtomicBoolean(false);

    private DocumentFetcher() { }

    /** Құжатты ашу алдында: бар болса бірден, жоқ болса серверден түсіру. */
    public static void ensure(Context context, String publicationId,
                              Callback<Publication> cb) {
        final Context app = context.getApplicationContext();
        final PublicationRepository repo = PublicationRepository.get(app);

        AppExecutors.network(() -> {
            Publication p = repo.find(publicationId);
            if (p == null) {
                AppExecutors.main(() -> cb.onError(app.getString(R.string.error_unknown)));
                return;
            }
            if (hasLocalFile(p)) {
                final Publication ready = p.copy();
                AppExecutors.main(() -> cb.onSuccess(ready));
                return;
            }
            if (p.serverId == null) {
                AppExecutors.main(() ->
                        cb.onError(app.getString(R.string.detail_needs_server)));
                return;
            }
            if (!NetworkMonitor.isOnline(app)) {
                AppExecutors.main(() -> cb.onError(app.getString(R.string.error_network)));
                return;
            }
            try {
                Publication done = download(app, repo, p);
                AppExecutors.main(() -> cb.onSuccess(done));
            } catch (IOException e) {
                Log.w(TAG, "download failed id=" + publicationId + ": " + e.getMessage());
                final String msg = app.getString(R.string.up_err_read);
                AppExecutors.main(() -> cb.onError(msg));
            }
        });
    }

    /** Синхронизациядан кейін: файлсыз жазбаларды түсіру. */
    public static void fetchMissing(Context context, int limit) {
        final Context app = context.getApplicationContext();
        if (!NetworkMonitor.isOnline(app)) return;
        if (!BULK_RUNNING.compareAndSet(false, true)) return;

        final PublicationRepository repo = PublicationRepository.get(app);
        AppExecutors.network(() -> {
            int fetched = 0;
            try {
                List<Publication> candidates = new ArrayList<>();
                for (Publication p : repo.snapshot()) {
                    if (p.serverId == null || hasLocalFile(p)) continue;
                    candidates.add(p);
                    if (candidates.size() >= Math.max(1, limit)) break;
                }
                if (candidates.isEmpty()) return;
                Log.i(TAG, "файлсыз жазба: " + candidates.size());

                for (Publication p : candidates) {
                    if (!NetworkMonitor.isOnline(app)) break;
                    try {
                        download(app, repo, p);
                        fetched++;
                    } catch (IOException e) {
                        Log.w(TAG, "skip id=" + p.id + ": " + e.getMessage());
                    }
                }
            } finally {
                BULK_RUNNING.set(false);
                if (fetched > 0) {
                    Log.i(TAG, "түсірілді: " + fetched);
                    repo.refreshFromDisk(true);
                }
            }
        });
    }

    public static boolean hasLocalFile(@Nullable Publication p) {
        if (p == null || p.filePath == null || p.filePath.trim().isEmpty()) return false;
        File f = new File(p.filePath);
        return f.isFile() && f.length() > 0;
    }

    // ------------------------------------------------------------------

    private static Publication download(Context app, PublicationRepository repo,
                                        Publication p) throws IOException {
        Response<ResponseBody> response =
                RetrofitClient.api(app).downloadDocument(p.serverId).execute();
        if (!response.isSuccessful() || response.body() == null) {
            throw new IOException("HTTP " + response.code());
        }

        File target = targetFile(app, p);
        File temp = new File(target.getAbsolutePath() + ".part");
        try (InputStream in = response.body().byteStream();
             OutputStream out = new FileOutputStream(temp)) {
            byte[] buffer = new byte[16384];
            int read;
            while ((read = in.read(buffer)) != -1) {
                out.write(buffer, 0, read);
            }
            out.flush();
        } catch (IOException e) {
            deleteQuietly(temp);
            throw e;
        }

        if (target.exists() && !target.delete()) {
            deleteQuietly(temp);
            throw new IOException("target replace failed");
        }
        if (!temp.renameTo(target)) {
            deleteQuietly(temp);
            throw new IOException("rename failed");
        }

        Publication updated = p.copy();
        updated.filePath = target.getAbsolutePath();
        updated.fileSizeBytes = target.length();
        if ("pdf".equalsIgnoreCase(extensionOf(target.getName()))) {
            int pages = pdfPages(target);
            if (pages > 0) updated.pageCount = pages;
        }
        repo.upsert(updated);
        Log.i(TAG, "түсірілді: " + target.getName() + " (" + target.length() + " B)");
        return updated;
    }

    private static File targetFile(Context app, Publication p) throws IOException {
        File dir = new File(app.getFilesDir(), DIR_NAME);
        if (!dir.exists() && !dir.mkdirs()) throw new IOException("documents dir");
        String base = p.filename != null && !p.filename.trim().isEmpty()
                ? p.filename.trim()
                : "document_" + p.serverId;
        String safe = base.replaceAll("[^\\p{L}\\p{Nd}._-]+", "_");
        if (safe.length() > 80) {
            String ext = extensionOf(safe);
            safe = safe.substring(0, 70) + (ext.isEmpty() ? "" : "." + ext);
        }
        return new File(dir, p.id + "_" + safe);
    }

    private static String extensionOf(String name) {
        if (name == null) return "";
        int dot = name.lastIndexOf('.');
        return dot < 0 || dot == name.length() - 1 ? "" : name.substring(dot + 1).toLowerCase();
    }

    private static int pdfPages(File file) {
        try (android.os.ParcelFileDescriptor pfd =
                     android.os.ParcelFileDescriptor.open(
                             file, android.os.ParcelFileDescriptor.MODE_READ_ONLY);
             android.graphics.pdf.PdfRenderer renderer =
                     new android.graphics.pdf.PdfRenderer(pfd)) {
            return renderer.getPageCount();
        } catch (Exception e) {
            return 0;
        }
    }

    private static void deleteQuietly(File f) {
        if (f != null && f.exists() && !f.delete()) f.deleteOnExit();
    }
}