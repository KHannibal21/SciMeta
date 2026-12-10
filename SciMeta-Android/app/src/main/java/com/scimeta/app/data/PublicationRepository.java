package com.scimeta.app.data;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.net.Uri;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.lifecycle.LiveData;
import androidx.lifecycle.MutableLiveData;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.scimeta.app.R;
import com.scimeta.app.core.error.ApiException;
import com.scimeta.app.core.error.ErrorMapper;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.NetworkMonitor;
import com.scimeta.app.data.local.dao.FeedbackDao;
import com.scimeta.app.data.local.dao.PendingOpDao;
import com.scimeta.app.data.local.dao.PublicationDao;
import com.scimeta.app.data.local.dao.SearchHistoryDao;
import com.scimeta.app.data.local.db.AppDatabase;
import com.scimeta.app.data.local.entity.FeedbackEntity;
import com.scimeta.app.data.local.entity.PendingOpEntity;
import com.scimeta.app.data.local.entity.PublicationEntity;
import com.scimeta.app.data.local.entity.SearchHistoryEntity;
import com.scimeta.app.data.local.file.DocumentStore;
import com.scimeta.app.data.remote.ProgressRequestBody;
import com.scimeta.app.data.remote.RetrofitClient;
import com.scimeta.app.data.remote.api.SciMetaApi;
import com.scimeta.app.data.remote.dto.DeleteResponseDto;
import com.scimeta.app.data.remote.dto.FeedbackRequestDto;
import com.scimeta.app.data.remote.dto.FeedbackResponseDto;
import com.scimeta.app.data.remote.dto.HealthDto;
import com.scimeta.app.data.remote.dto.MetadataDto;
import com.scimeta.app.data.remote.dto.PatchRequestDto;
import com.scimeta.app.data.remote.dto.PublicationListItemDto;
import com.scimeta.app.data.remote.dto.SearchRequestDto;
import com.scimeta.app.data.remote.dto.SearchResponseDto;
import com.scimeta.app.data.remote.dto.StatisticsDto;
import com.scimeta.app.data.remote.dto.UploadResponseDto;
import com.scimeta.app.domain.mapper.MetadataMapper;
import com.scimeta.app.domain.model.Publication;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.RequestBody;
import retrofit2.Call;
import retrofit2.Response;

/**
 * Библиотекаға арналған жалғыз шындық көзі.
 * Оқу — жадтағы көшірмеден (Room-нан гидрация), жазу — optimistic + кезек.
 *
 * ОФЛАЙН КЕПІЛДІКТЕРІ:
 *   • барлық метадеректер Room-да → желісіз толық қолжетімді
 *   • өзгерту/жою бірден жергілікті қолданылады және pending_ops-қа түседі
 *   • желі пайда болғанда кезек АВТОМАТТЫ ойналады (NetworkCallback)
 *   • жою — soft: файл кезек орындалғанша дискіде қалады → undo толық
 *   • бір нысанға бір түрлі оп — біреу ғана (coalesce)
 */
public final class PublicationRepository {

    private static final String TAG = "SciMetaRepo";
    private static final int MAX_PENDING_ATTEMPTS = 6;
    private static final long AUTO_DRAIN_DEBOUNCE_MS = 5000L;

    private static volatile PublicationRepository instance;

    private final Context app;
    private final PublicationDao pubDao;
    private final FeedbackDao feedbackDao;
    private final SearchHistoryDao historyDao;
    private final PendingOpDao opDao;
    private final SettingsStore settings;
    private final DocumentStore documents;
    private final Gson gson = new GsonBuilder().disableHtmlEscaping().create();

    private final List<Publication> cache = new ArrayList<>();
    private final MutableLiveData<List<Publication>> live =
            new MutableLiveData<>(new ArrayList<>());
    private final MutableLiveData<SyncState> syncLive =
            new MutableLiveData<>(SyncState.idle(0));
    private final MutableLiveData<Integer> pendingLive = new MutableLiveData<>(0);

    private final Object drainLock = new Object();
    private volatile boolean hydrated = false;
    private volatile long lastRefreshAt = 0L;
    private volatile long lastAutoDrainAt = 0L;

    private PublicationRepository(Context context) {
        this.app = context.getApplicationContext();
        AppDatabase db = AppDatabase.get(app);
        this.pubDao = db.publicationDao();
        this.feedbackDao = db.feedbackDao();
        this.historyDao = db.searchHistoryDao();
        this.opDao = db.pendingOpDao();
        this.settings = new SettingsStore(app);
        this.documents = new DocumentStore(app);
        hydrate();
        registerConnectivityWatcher();
    }

    public static PublicationRepository get(Context context) {
        if (instance == null) {
            synchronized (PublicationRepository.class) {
                if (instance == null) instance = new PublicationRepository(context);
            }
        }
        return instance;
    }

    // ==================================================================
    // Reactive surface
    // ==================================================================

    public LiveData<List<Publication>> all() { return live; }

    public LiveData<SyncState> syncState() { return syncLive; }

    public LiveData<Integer> pendingCount() { return pendingLive; }

    public boolean isHydrated() { return hydrated; }

    public void refreshFromDisk(boolean force) {
        long now = System.currentTimeMillis();
        if (!force && now - lastRefreshAt < 1500L) return;
        AppExecutors.io(() -> {
            List<PublicationEntity> rows = pubDao.getAll();
            List<Publication> loaded = new ArrayList<>(rows.size());
            for (PublicationEntity e : rows) loaded.add(MetadataMapper.fromEntity(e));
            synchronized (cache) {
                cache.clear();
                cache.addAll(loaded);
                sortLocked();
            }
            lastRefreshAt = System.currentTimeMillis();
            publish();
            refreshPending();
        });
    }

    public void refreshFromDisk() { refreshFromDisk(false); }

    @Nullable
    private String findCacheIdByServerId(int serverId) {
        synchronized (cache) {
            for (Publication p : cache) {
                if (p.serverId != null && p.serverId == serverId) return p.id;
            }
        }
        return null;
    }

    public DocumentStore documents() { return documents; }

    public List<Publication> snapshot() {
        synchronized (cache) {
            return snapshotLocked();
        }
    }

    @Nullable
    public Publication find(String id) {
        if (id == null) return null;
        synchronized (cache) {
            for (Publication p : cache) if (id.equals(p.id)) return p.copy();
        }
        return null;
    }

    public int indexOf(String id) {
        synchronized (cache) {
            for (int i = 0; i < cache.size(); i++) {
                if (cache.get(i).id.equals(id)) return i;
            }
        }
        return -1;
    }

    public String newId() {
        return "loc_" + UUID.randomUUID().toString().substring(0, 12);
    }

    // ==================================================================
    // Local mutations
    // ==================================================================

    public void upsert(Publication p) {
        p.updatedAt = System.currentTimeMillis();
        synchronized (cache) {
            int idx = indexLocked(p.id);
            if (idx < 0) {
                p.order = nextOrderLocked();
                cache.add(0, p.copy());
            } else {
                cache.set(idx, p.copy());
            }
        }
        publish();

        final PublicationEntity entity = MetadataMapper.toEntity(p);
        AppExecutors.io(() -> {
            pubDao.upsert(entity);
            if (entity.pendingUpload) {
                enqueue(PendingOpEntity.KIND_UPLOAD, idPayload(p.id));
            }
        });
    }

    public void toggleFavorite(String id) {
        final boolean value;
        synchronized (cache) {
            int idx = indexLocked(id);
            if (idx < 0) return;
            Publication p = cache.get(idx);
            p.favorite = !p.favorite;
            p.updatedAt = System.currentTimeMillis();
            value = p.favorite;
        }
        publish();
        final long ts = System.currentTimeMillis();
        AppExecutors.io(() -> pubDao.setFavorite(id, value, ts));
    }

    /**
     * Soft-delete: жазба жойылады, ФАЙЛ дискіде қалады.
     * Файл кезектегі DELETE опі сәтті орындалғанда ғана өшіріледі →
     * undo файлды да қайтарады, процесс өлсе де файл жоғалмайды.
     */
    public void delete(List<String> ids) {
        final List<Map<String, Object>> payloads = new ArrayList<>();
        synchronized (cache) {
            for (Publication p : cache) {
                if (!ids.contains(p.id)) continue;
                Map<String, Object> payload = new LinkedHashMap<>();
                payload.put("id", p.id);
                payload.put("serverId", p.serverId);
                payload.put("filePath", p.filePath);
                payloads.add(payload);
            }
            cache.removeIf(p -> ids.contains(p.id));
        }
        publish();

        AppExecutors.io(() -> {
            pubDao.deleteByIds(new ArrayList<>(ids));
            for (Map<String, Object> payload : payloads) {
                enqueue(PendingOpEntity.KIND_DELETE, gson.toJson(payload));
            }
            refreshPending();
        });
    }

    /** Undo: жазбаны қайтару + кезектегі DELETE оптерін алып тастау. */
    public void restore(List<Publication> restored) {
        synchronized (cache) {
            for (Publication p : restored) {
                if (indexLocked(p.id) < 0) cache.add(p.copy());
            }
            sortLocked();
        }
        publish();

        AppExecutors.io(() -> {
            List<PublicationEntity> entities = new ArrayList<>();
            for (Publication p : restored) entities.add(MetadataMapper.toEntity(p));
            pubDao.upsertAll(entities);

            List<PendingOpEntity> ops = opDao.getAll();
            if (ops != null) {
                for (PendingOpEntity op : ops) {
                    if (!PendingOpEntity.KIND_DELETE.equals(op.kind)) continue;
                    Map<?, ?> payload = parsePayload(op.payload);
                    Object id = payload == null ? null : payload.get("id");
                    if (id == null) continue;
                    for (Publication p : restored) {
                        if (id.equals(p.id)) {
                            opDao.remove(op.id);
                            break;
                        }
                    }
                }
            }
            refreshPending();
        });
    }

    public void reorder(String fromId, String toId) {
        final List<Publication> ordered;
        synchronized (cache) {
            int from = indexLocked(fromId);
            int to = indexLocked(toId);
            if (from < 0 || to < 0 || from == to) return;
            Publication moved = cache.remove(from);
            cache.add(to, moved);
            for (int i = 0; i < cache.size(); i++) cache.get(i).order = i;
            ordered = snapshotLocked();
        }
        publish();
        AppExecutors.io(() -> {
            for (Publication p : ordered) pubDao.setOrder(p.id, p.order);
        });
    }

    public void touchView(String id) {
        final long now = System.currentTimeMillis();
        synchronized (cache) {
            int idx = indexLocked(id);
            if (idx < 0) return;
            Publication p = cache.get(idx);
            p.lastViewedAt = now;
            p.viewCount++;
        }
        AppExecutors.io(() -> pubDao.touchView(id, now));
    }

    public void clear() {
        synchronized (cache) {
            cache.clear();
        }
        publish();
        AppExecutors.io(() -> {
            pubDao.clear();
            feedbackDao.clear();
            historyDao.clear();
            opDao.clear();
            documents.deleteAll();
            refreshPending();
        });
        syncLive.postValue(SyncState.idle(0));
    }

    public String exportJson() {
        List<Publication> items = snapshot();
        List<Map<String, Object>> pubs = new ArrayList<>(items.size());
        for (Publication p : items) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("id", p.id);
            row.put("serverId", p.serverId);
            row.put("filename", p.filename);
            row.put("favorite", p.favorite);
            row.put("notes", p.notes);
            row.put("tags", p.tags);
            row.put("addedAt", p.addedAt);
            row.put("updatedAt", p.updatedAt);
            row.put("pageCount", p.pageCount);
            row.put("metadata", MetadataMapper.toMetadata(p));
            pubs.add(row);
        }
        Map<String, Object> root = new LinkedHashMap<>();
        root.put("schema", 3);
        root.put("exportedAt", System.currentTimeMillis());
        root.put("count", pubs.size());
        root.put("publications", pubs);
        return gson.toJson(root);
    }

    // ==================================================================
    // Documents
    // ==================================================================

    public void attachDocument(String id, Uri uri, Callback<Publication> cb) {
        AppExecutors.io(() -> {
            Publication p = find(id);
            if (p == null) {
                AppExecutors.main(() -> cb.onError(app.getString(R.string.error_unknown)));
                return;
            }
            String name = documents.displayName(uri);
            try {
                if (p.filePath != null) documents.delete(p.filePath);
                File saved = documents.save(uri, name, p.id);
                p.filePath = saved.getAbsolutePath();
                p.fileSizeBytes = saved.length();
                p.filename = name;
                p.fileType = DocumentStore.extensionOf(name);
                if ("pdf".equals(p.fileType)) {
                    p.pageCount = countPdfPages(saved);
                }
                upsert(p);
                final Publication out = p.copy();
                AppExecutors.main(() -> cb.onSuccess(out));
            } catch (IOException e) {
                AppExecutors.main(() -> cb.onError(app.getString(R.string.up_err_read)));
            }
        });
    }

    /** Құжатты ашу алдында: жергілікті файл жоқ болса серверден түсіру. */
    public void ensureDocument(String id, Callback<Publication> cb) {
        DocumentFetcher.ensure(app, id, cb);
    }

    private int countPdfPages(File file) {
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

    // ==================================================================
    // Search history
    // ==================================================================

    public void rememberQuery(String query) {
        final String q = query == null ? "" : query.trim();
        if (q.length() < 2) return;
        AppExecutors.io(() -> {
            SearchHistoryEntity e = new SearchHistoryEntity();
            e.query = q;
            e.usedAt = System.currentTimeMillis();
            historyDao.put(e);
        });
    }

    public void recentQueries(int limit, Callback<List<String>> cb) {
        AppExecutors.io(() -> {
            List<String> out = historyDao.recent(limit);
            AppExecutors.main(() -> cb.onSuccess(out == null ? new ArrayList<>() : out));
        });
    }

    public void clearHistory() {
        AppExecutors.io(historyDao::clear);
    }

    // ==================================================================
    // Remote: health / statistics
    // ==================================================================

    public void health(Callback<HealthDto> cb) {
        if (!NetworkMonitor.isOnline(app)) {
            cb.onError(app.getString(R.string.error_network));
            return;
        }
        api().health().enqueue(new SimpleCallback<>(app, cb));
    }

    public void remoteStatistics(Callback<StatisticsDto> cb) {
        if (!NetworkMonitor.isOnline(app)) {
            cb.onError(app.getString(R.string.error_network));
            return;
        }
        api().statistics().enqueue(new SimpleCallback<>(app, cb));
    }

    // ==================================================================
    // Remote: upload
    // ==================================================================

    public interface UploadListener {
        void onProgress(int percent);

        void onDone(Publication publication, boolean fromServer);

        void onError(String message);
    }

    public void upload(Uri uri, String displayName, String title, String authors,
                       String abstractText, Integer year, int pageCount,
                       UploadListener listener) {

        AppExecutors.network(() -> {
            final String localId = newId();
            File stored;
            try {
                stored = documents.save(uri, displayName, localId);
            } catch (IOException e) {
                AppExecutors.main(() -> listener.onError(app.getString(R.string.up_err_read)));
                return;
            }

            final long size = stored.length();
            final String path = stored.getAbsolutePath();
            final int pages = pageCount > 0 ? pageCount
                    : ("pdf".equals(DocumentStore.extensionOf(displayName))
                       ? countPdfPages(stored) : 0);

            if (!NetworkMonitor.isOnline(app)) {
                Publication local = localDraft(localId, displayName, title, authors,
                        abstractText, year, pages, path, size);
                upsert(local);
                refreshFromDisk(true);
                AppExecutors.main(() -> listener.onDone(local, false));
                return;
            }

            RequestBody raw = RequestBody.create(
                    stored, MediaType.parse(DocumentStore.mimeOf(displayName)));
            ProgressRequestBody body = new ProgressRequestBody(raw,
                    (sent, total, percent) ->
                            AppExecutors.main(() -> listener.onProgress(percent)));
            MultipartBody.Part part =
                    MultipartBody.Part.createFormData("file", displayName, body);

            try {
                Response<UploadResponseDto> response = api().upload(part).execute();

                if (!response.isSuccessful() || response.body() == null) {
                    ApiException ex = ErrorMapper.fromHttp(response);
                    Log.w(TAG, "upload fallback: " + ex.getMessage());
                    Publication local = localDraft(localId, displayName, title, authors,
                            abstractText, year, pages, path, size);
                    upsert(local);
                    refreshFromDisk(true);
                    AppExecutors.main(() -> listener.onDone(local, false));
                    return;
                }

                Publication draft = localDraft(localId, displayName, title, authors,
                        abstractText, year, pages, path, size);
                Publication p = mergeUploadResult(response.body(), draft, displayName);
                upsert(p);
                refreshFromDisk(true);
                AppExecutors.main(() -> listener.onDone(p, true));

            } catch (IOException e) {
                ApiException ex = ErrorMapper.fromThrowable(app, e);
                Log.w(TAG, "upload offline fallback: " + ex.getMessage());
                Publication local = localDraft(localId, displayName, title, authors,
                        abstractText, year, pages, path, size);
                upsert(local);
                refreshFromDisk(true);
                AppExecutors.main(() -> listener.onDone(local, false));
            }
        });
    }

    // ==================================================================
    // Remote: feedback / reanalyze / patch / search
    // ==================================================================

    public void sendFeedback(String publicationId, String correctedLabel,
                             Callback<Boolean> cb) {
        Publication p = find(publicationId);
        if (p == null) {
            cb.onError(app.getString(R.string.error_unknown));
            return;
        }

        final FeedbackEntity fb = new FeedbackEntity();
        fb.publicationId = publicationId;
        fb.serverPublicationId = p.serverId;
        fb.originalLabel = p.category;
        fb.correctedLabel = correctedLabel;
        fb.textSnippet = snippet(p);
        fb.createdAt = System.currentTimeMillis();
        fb.synced = false;

        Publication updated = p.copy();
        updated.category = correctedLabel;
        updated.userCorrected = true;
        updated.confidence = 1.0d;
        upsert(updated);

        final Integer serverId = p.serverId;
        AppExecutors.io(() -> {
            final long id = feedbackDao.insert(fb);

            if (serverId == null || !NetworkMonitor.isOnline(app)) {
                queueFeedback(id);
                AppExecutors.main(() -> cb.onSuccess(false));
                return;
            }
            try {
                Response<FeedbackResponseDto> r = api()
                        .feedback(new FeedbackRequestDto(serverId, correctedLabel))
                        .execute();
                if (r.isSuccessful()) {
                    feedbackDao.markSynced(id);
                    AppExecutors.main(() -> cb.onSuccess(true));
                } else {
                    queueFeedback(id);
                    AppExecutors.main(() -> cb.onSuccess(false));
                }
            } catch (IOException e) {
                queueFeedback(id);
                AppExecutors.main(() -> cb.onSuccess(false));
            }
        });
    }

    public void reanalyze(String publicationId, Callback<Publication> cb) {
        Publication p = find(publicationId);
        if (p == null || p.serverId == null) {
            cb.onError(app.getString(R.string.detail_needs_server));
            return;
        }
        if (!NetworkMonitor.isOnline(app)) {
            cb.onError(app.getString(R.string.error_network));
            return;
        }

        final Publication snapshot = p;
        api().reanalyze(p.serverId).enqueue(new SimpleCallback<MetadataDto>(app,
                new Callback<MetadataDto>() {
                    @Override
                    public void onSuccess(MetadataDto md) {
                        Publication fresh =
                                MetadataMapper.baseFromMetadata(md, snapshot.filename);
                        fresh.id = snapshot.id;
                        fresh.serverId = snapshot.serverId;
                        fresh.favorite = snapshot.favorite;
                        fresh.notes = snapshot.notes;
                        fresh.tags = new ArrayList<>(snapshot.tags);
                        fresh.order = snapshot.order;
                        fresh.addedAt = snapshot.addedAt;
                        fresh.pageCount = snapshot.pageCount;
                        fresh.filePath = snapshot.filePath;
                        fresh.fileSizeBytes = snapshot.fileSizeBytes;
                        upsert(fresh);
                        cb.onSuccess(fresh);
                    }

                    @Override
                    public void onError(String message) {
                        cb.onError(message);
                    }
                }));
    }

    public void pushMetadata(String publicationId, Callback<Boolean> cb) {
        Publication p = find(publicationId);
        if (p == null) {
            cb.onError(app.getString(R.string.error_unknown));
            return;
        }
        if (p.serverId == null || !NetworkMonitor.isOnline(app)) {
            AppExecutors.io(() -> {
                enqueue(PendingOpEntity.KIND_PATCH, idPayload(p.id));
                AppExecutors.main(() -> cb.onSuccess(false));
            });
            return;
        }

        api().patch(p.serverId, new PatchRequestDto(MetadataMapper.toMetadata(p)))
                .enqueue(new SimpleCallback<MetadataDto>(app, new Callback<MetadataDto>() {
                    @Override
                    public void onSuccess(MetadataDto value) {
                        cb.onSuccess(true);
                    }

                    @Override
                    public void onError(String message) {
                        AppExecutors.io(() ->
                                enqueue(PendingOpEntity.KIND_PATCH, idPayload(publicationId)));
                        cb.onSuccess(false);
                    }
                }));
    }

    /** Тыныш кезекке қою (хабарлама көрсетпейді). NotesFragment үшін. */
    public void queueMetadataSync(String publicationId) {
        if (publicationId == null) return;
        AppExecutors.io(() -> enqueue(PendingOpEntity.KIND_PATCH, idPayload(publicationId)));
    }

    public void semanticSearch(String query, int limit,
                               Callback<List<SearchResponseDto.Item>> cb) {
        rememberQuery(query);
        if (!NetworkMonitor.isOnline(app)) {
            cb.onError(app.getString(R.string.error_network));
            return;
        }
        api().semanticSearch(new SearchRequestDto(query, limit))
                .enqueue(new SimpleCallback<SearchResponseDto>(app,
                        new Callback<SearchResponseDto>() {
                            @Override
                            public void onSuccess(SearchResponseDto value) {
                                cb.onSuccess(value.results == null
                                        ? new ArrayList<>() : value.results);
                            }

                            @Override
                            public void onError(String message) {
                                cb.onError(message);
                            }
                        }));
    }

    // ==================================================================
    // Sync
    // ==================================================================

    public void sync(int limit, Callback<SyncState> cb) {
        if (!NetworkMonitor.isOnline(app)) {
            AppExecutors.io(() -> {
                int pending = opDao.count();
                SyncState st = new SyncState(SyncState.Phase.OFFLINE, 0, 0, pending,
                        System.currentTimeMillis(), app.getString(R.string.error_network));
                syncLive.postValue(st);
                AppExecutors.main(() -> cb.onSuccess(st));
            });
            return;
        }

        Integer current = pendingLive.getValue();
        syncLive.postValue(new SyncState(SyncState.Phase.RUNNING, 0, 0,
                current == null ? 0 : current, System.currentTimeMillis(), null));

        AppExecutors.network(() -> {
            int pushed = drainQueue();
            int imported = 0;
            String error = null;

            try {
                Response<List<PublicationListItemDto>> r =
                        api().publications(0, limit, null).execute();
                if (r.isSuccessful() && r.body() != null) {
                    imported = mergeRemote(r.body());
                    DocumentFetcher.fetchMissing(app, 20);
                } else {
                    error = ErrorMapper.fromHttp(r).getMessage();
                }
            } catch (IOException e) {
                error = ErrorMapper.fromThrowable(app, e).getMessage();
            }

            final int pending = opDao.count();
            settings.setLastSyncAt(System.currentTimeMillis());
            SyncState.Phase phase =
                    error == null ? SyncState.Phase.DONE : SyncState.Phase.ERROR;
            final SyncState st = new SyncState(phase, imported, pushed, pending,
                    System.currentTimeMillis(), error);
            syncLive.postValue(st);
            AppExecutors.main(() -> {
                if (st.phase == SyncState.Phase.ERROR) cb.onError(st.message);
                else cb.onSuccess(st);
            });
        });
    }

    /**
     * Желі пайда болғанда кезекті автоматты ойнату.
     * Периодтық worker-ді немесе қолмен басуды күтпейді.
     */
    private void registerConnectivityWatcher() {
        try {
            ConnectivityManager cm = (ConnectivityManager)
                    app.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return;
            NetworkRequest request = new NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build();
            cm.registerNetworkCallback(request, new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(@NonNull Network network) {
                    autoDrain("network available");
                }

                @Override
                public void onCapabilitiesChanged(@NonNull Network network,
                                                  @NonNull NetworkCapabilities caps) {
                    if (caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) {
                        autoDrain("network validated");
                    }
                }
            });
        } catch (Exception e) {
            Log.w(TAG, "connectivity watcher тіркелмеді: " + e.getMessage());
        }
    }

    private void autoDrain(String reason) {
        if (!NetworkMonitor.isOnline(app)) return;
        long now = System.currentTimeMillis();
        if (now - lastAutoDrainAt < AUTO_DRAIN_DEBOUNCE_MS) return;
        lastAutoDrainAt = now;

        AppExecutors.network(() -> {
            if (opDao.count() == 0) return;
            Log.i(TAG, "auto-drain (" + reason + ")");
            syncLive.postValue(new SyncState(SyncState.Phase.RUNNING, 0, 0,
                    opDao.count(), System.currentTimeMillis(), null));
            int pushed = drainQueue();
            int pending = opDao.count();
            settings.setLastSyncAt(System.currentTimeMillis());
            refreshFromDisk(true);
            DocumentFetcher.fetchMissing(app, 20);
            syncLive.postValue(new SyncState(SyncState.Phase.DONE, 0, pushed, pending,
                    System.currentTimeMillis(), null));
        });
    }

    private int mergeRemote(List<PublicationListItemDto> items) {
        int imported = 0;
        List<PublicationEntity> toWrite = new ArrayList<>();
        List<Publication> toCache = new ArrayList<>();

        for (PublicationListItemDto dto : items) {
            if (dto == null || Boolean.TRUE.equals(dto.deleted)) continue;
            Integer sid = dto.serverId != null ? dto.serverId : dto.id;
            if (sid == null) continue;

            PublicationEntity existing = pubDao.getByServerId(sid);
            String cachedId = findCacheIdByServerId(sid);
            String localId = existing != null ? existing.id
                    : (cachedId != null ? cachedId : "srv_" + sid);

            Publication incoming = MetadataMapper.fromListItem(dto, localId);
            Publication cached = cachedId != null ? find(cachedId) : null;

            if (existing != null) {
                incoming.favorite = existing.favorite;
                incoming.notes = existing.notes;
                incoming.tags = MetadataMapper.safeList(existing.tags);
                incoming.order = existing.orderIndex;
                incoming.viewCount = existing.viewCount;
                incoming.lastViewedAt = existing.lastViewedAt;
                incoming.addedAt = existing.addedAt;
                incoming.filePath = existing.filePath;
                incoming.fileSizeBytes = existing.fileSizeBytes;
                if (existing.pageCount > 0) incoming.pageCount = existing.pageCount;
                if (existing.userCorrected) {
                    incoming.category = existing.category;
                    incoming.confidence = existing.confidence;
                    incoming.userCorrected = true;
                }
                keepLocalIfServerEmpty(incoming,
                        existing.title,
                        MetadataMapper.safeList(existing.authors));
            } else if (cached != null) {
                incoming.favorite = cached.favorite;
                incoming.notes = cached.notes;
                incoming.tags = MetadataMapper.safeList(cached.tags);
                incoming.order = cached.order;
                incoming.viewCount = cached.viewCount;
                incoming.lastViewedAt = cached.lastViewedAt;
                incoming.addedAt = cached.addedAt;
                incoming.filePath = cached.filePath;
                incoming.fileSizeBytes = cached.fileSizeBytes;
                incoming.pageCount = cached.pageCount;
                if (cached.userCorrected) {
                    incoming.category = cached.category;
                    incoming.confidence = cached.confidence;
                    incoming.userCorrected = true;
                }
                keepLocalIfServerEmpty(incoming, cached.title, cached.authors);
            } else {
                incoming.order = nextOrderPersisted();
                imported++;
            }

            toWrite.add(MetadataMapper.toEntity(incoming));
            toCache.add(incoming);
        }

        if (!toWrite.isEmpty()) pubDao.upsertAll(toWrite);

        synchronized (cache) {
            for (Publication p : toCache) {
                int idx = indexLocked(p.id);
                if (idx >= 0) cache.set(idx, p.copy());
                else cache.add(p.copy());
            }
            sortLocked();
        }
        publish();
        return imported;
    }

    private static void keepLocalIfServerEmpty(Publication incoming,
                                               String localTitle,
                                               List<String> localAuthors) {
        if ((incoming.title == null || incoming.title.trim().isEmpty())
                && localTitle != null && !localTitle.trim().isEmpty()) {
            incoming.title = localTitle;
        }
        if ((incoming.authors == null || incoming.authors.isEmpty())
                && localAuthors != null && !localAuthors.isEmpty()) {
            incoming.authors = new ArrayList<>(localAuthors);
        }
    }

    private int drainQueue() {
        synchronized (drainLock) {
            opDao.dropExhausted(MAX_PENDING_ATTEMPTS);
            List<PendingOpEntity> ops = opDao.getAll();
            int done = 0;
            if (ops == null) {
                refreshPending();
                return 0;
            }

            for (PendingOpEntity op : ops) {
                if (!NetworkMonitor.isOnline(app)) break;
                try {
                    if (executeOp(op)) {
                        opDao.remove(op.id);
                        done++;
                    } else {
                        opDao.recordFailure(op.id, "rejected");
                    }
                } catch (Exception e) {
                    opDao.recordFailure(op.id, e.getMessage());
                }
            }
            refreshPending();
            return done;
        }
    }

    private boolean executeOp(PendingOpEntity op) throws IOException {
        Map<?, ?> payload = parsePayload(op.payload);
        if (payload == null) return true;

        switch (op.kind) {

            case PendingOpEntity.KIND_DELETE: {
                Number sid = (Number) payload.get("serverId");
                String path = (String) payload.get("filePath");
                boolean ok;
                if (sid == null) {
                    ok = true;
                } else {
                    Response<DeleteResponseDto> r = api().delete(sid.intValue(), false).execute();
                    ok = r.isSuccessful() || r.code() == 404;
                }
                // Файл ТЕК сәтті жоюдан кейін өшіріледі
                if (ok && path != null && !path.trim().isEmpty()) {
                    documents.delete(path);
                }
                return ok;
            }

            case PendingOpEntity.KIND_PATCH: {
                String id = (String) payload.get("id");
                PublicationEntity e = id == null ? null : pubDao.getById(id);
                if (e == null || e.serverId == null) return true;
                Publication p = MetadataMapper.fromEntity(e);
                Response<MetadataDto> r = api()
                        .patch(e.serverId, new PatchRequestDto(MetadataMapper.toMetadata(p)))
                        .execute();
                return r.isSuccessful() || r.code() == 404;
            }

            case PendingOpEntity.KIND_FEEDBACK: {
                Number fid = (Number) payload.get("feedbackId");
                if (fid == null) return true;
                FeedbackEntity target = null;
                for (FeedbackEntity f : feedbackDao.getUnsynced()) {
                    if (f.id == fid.longValue()) target = f;
                }
                if (target == null) return true;
                if (target.serverPublicationId == null) {
                    PublicationEntity e = pubDao.getById(target.publicationId);
                    if (e == null || e.serverId == null) return false;
                    target.serverPublicationId = e.serverId;
                }
                Response<FeedbackResponseDto> r = api().feedback(
                        new FeedbackRequestDto(target.serverPublicationId,
                                target.correctedLabel)).execute();
                if (r.isSuccessful()) {
                    feedbackDao.markSynced(target.id);
                    return true;
                }
                return r.code() == 404;
            }

            case PendingOpEntity.KIND_UPLOAD: {
                String id = (String) payload.get("id");
                PublicationEntity e = id == null ? null : pubDao.getById(id);
                if (e == null || e.serverId != null) return true;
                Publication p = MetadataMapper.fromEntity(e);

                File local = documents.find(p.filePath);
                File temp = local != null ? local : writeTextPayload(p);
                String name = local != null ? p.filename : safeName(p);
                String mime = local != null
                        ? DocumentStore.mimeOf(name) : "text/plain";
                try {
                    RequestBody raw = RequestBody.create(temp, MediaType.parse(mime));
                    MultipartBody.Part part =
                            MultipartBody.Part.createFormData("file", name, raw);
                    Response<UploadResponseDto> r = api().upload(part).execute();
                    if (r.isSuccessful() && r.body() != null && r.body().id != null) {
                        final int newServerId = r.body().id;
                        pubDao.markUploaded(p.id, newServerId, System.currentTimeMillis());
                        synchronized (cache) {
                            int idx = indexLocked(p.id);
                            if (idx >= 0) {
                                cache.get(idx).serverId = newServerId;
                                cache.get(idx).status = "published";
                            }
                        }
                        publish();
                        return true;
                    }
                    return r.code() == 400 || r.code() == 422;
                } finally {
                    if (local == null) deleteQuietly(temp);
                }
            }

            default:
                return true;
        }
    }

    // ==================================================================
    // Internals
    // ==================================================================

    private void hydrate() {
        AppExecutors.io(() -> {
            List<PublicationEntity> rows = pubDao.getAll();
            List<Publication> loaded = new ArrayList<>();
            for (PublicationEntity e : rows) loaded.add(MetadataMapper.fromEntity(e));

            synchronized (cache) {
                for (Publication p : loaded) {
                    int idx = indexLocked(p.id);
                    if (idx < 0) {
                        cache.add(p.copy());
                    } else if (p.updatedAt >= cache.get(idx).updatedAt) {
                        cache.set(idx, p.copy());
                    }
                }
                sortLocked();
            }
            hydrated = true;
            lastRefreshAt = System.currentTimeMillis();
            publish();
            refreshPending();
            autoDrain("app start");
        });
    }

    private void refreshPending() {
        pendingLive.postValue(opDao.count());
    }

    /**
     * Бір нысанға бір түрлі оп — біреу ғана.
     * PATCH/UPLOAD қайталанса, ескісі алынып, жаңасы қосылады:
     * executeOp ағымдағы күйді оқиды, сондықтан соңғысы жеткілікті.
     */
    private void enqueue(String kind, String payload) {
        String key = opKey(kind, payload);
        List<PendingOpEntity> existing = opDao.getAll();
        if (existing != null && key != null) {
            for (PendingOpEntity op : existing) {
                if (kind.equals(op.kind) && key.equals(opKey(op.kind, op.payload))) {
                    opDao.remove(op.id);
                }
            }
        }
        PendingOpEntity op = new PendingOpEntity();
        op.kind = kind;
        op.payload = payload;
        op.createdAt = System.currentTimeMillis();
        op.attempts = 0;
        opDao.insert(op);
        refreshPending();
    }

    @Nullable
    private String opKey(String kind, String payload) {
        Map<?, ?> map = parsePayload(payload);
        if (map == null) return null;
        Object id = map.get("id");
        if (id == null) id = map.get("serverId");
        if (id == null) id = map.get("feedbackId");
        return id == null ? null : kind + ":" + id;
    }

    @Nullable
    private Map<?, ?> parsePayload(String payload) {
        if (payload == null || payload.trim().isEmpty()) return null;
        try {
            return gson.fromJson(payload, Map.class);
        } catch (Exception e) {
            return null;
        }
    }

    private void queueFeedback(long feedbackId) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("feedbackId", feedbackId);
        enqueue(PendingOpEntity.KIND_FEEDBACK, gson.toJson(payload));
    }

    private String idPayload(String id) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", id);
        return gson.toJson(m);
    }

    private void publish() {
        List<Publication> copy;
        synchronized (cache) {
            copy = snapshotLocked();
        }
        live.postValue(copy);
    }

    private List<Publication> snapshotLocked() {
        List<Publication> out = new ArrayList<>(cache.size());
        for (Publication p : cache) out.add(p.copy());
        return out;
    }

    private void sortLocked() {
        Collections.sort(cache, (a, b) -> Integer.compare(a.order, b.order));
    }

    private int indexLocked(String id) {
        if (id == null) return -1;
        for (int i = 0; i < cache.size(); i++) {
            if (id.equals(cache.get(i).id)) return i;
        }
        return -1;
    }

    private int nextOrderLocked() {
        int min = 0;
        for (Publication p : cache) min = Math.min(min, p.order);
        return min - 1;
    }

    private int nextOrderPersisted() {
        Integer min = pubDao.minOrder();
        return (min == null ? 0 : min) - 1;
    }

    private SciMetaApi api() {
        return RetrofitClient.api(app);
    }

    private Publication localDraft(String id, String filename, String title, String authors,
                                   String abstractText, Integer year, int pageCount,
                                   String filePath, long fileSize) {
        Publication p = new Publication();
        p.id = id;
        p.filename = filename;
        p.fileType = MetadataMapper.extensionOf(filename);
        p.filePath = filePath;
        p.fileSizeBytes = fileSize;
        p.title = title != null && !title.trim().isEmpty()
                ? title : MetadataMapper.stripExtension(filename);
        p.authors = splitAuthors(authors);
        p.abstractText = abstractText == null ? "" : abstractText;
        p.year = year;
        p.pageCount = pageCount;
        p.status = "draft";
        p.journal = app.getString(R.string.up_local_journal);
        p.language = detectLanguage(p.title + " " + p.abstractText);
        p.addedAt = System.currentTimeMillis();
        p.updatedAt = p.addedAt;

        HeuristicClassifier.Result r =
                HeuristicClassifier.classify(p.title, p.abstractText, "");
        p.category = r.category;
        p.confidence = r.confidence;
        p.scores = r.scores;
        p.keywords = Keywords.of(p.title + " " + p.abstractText);
        p.summary = p.abstractText.length() > 220
                ? p.abstractText.substring(0, 220) + "…" : p.abstractText;
        p.sections.add(new Publication.Section("1", "Abstract", 1));
        return p;
    }

    private File writeTextPayload(Publication p) throws IOException {
        File dir = new File(app.getCacheDir(), "staging");
        if (!dir.exists() && !dir.mkdirs()) throw new IOException("cache dir");
        File out = new File(dir, "payload_" + p.id + ".txt");
        try (OutputStream os = new FileOutputStream(out)) {
            String text = p.title + "\n\n" + (p.abstractText == null ? "" : p.abstractText);
            os.write(text.getBytes(StandardCharsets.UTF_8));
            os.flush();
        }
        return out;
    }

    private static void deleteQuietly(File f) {
        if (f != null && f.exists() && !f.delete()) f.deleteOnExit();
    }

    private String safeName(Publication p) {
        String base = p.title == null ? "paper"
                : p.title.replaceAll("[^\\p{L}\\p{Nd}]+", "_");
        if (base.length() > 60) base = base.substring(0, 60);
        return base + ".txt";
    }

    private static List<String> splitAuthors(String raw) {
        List<String> out = new ArrayList<>();
        if (raw == null) return out;
        for (String s : raw.split("[,;]")) {
            String v = s.trim();
            if (!v.isEmpty()) out.add(v);
        }
        return out;
    }

    private static String snippet(Publication p) {
        String text = (p.title == null ? "" : p.title) + "\n"
                + (p.abstractText == null ? "" : p.abstractText);
        return text.length() > 2000 ? text.substring(0, 2000) : text;
    }

    private static String detectLanguage(String text) {
        String t = text == null ? "" : text.toLowerCase(Locale.ROOT);
        if (t.matches("(?s).*[әіңғүұқөһ].*")) return "kk";
        if (t.matches("(?s).*[а-яё].*")) return "ru";
        return "en";
    }

    private Publication mergeUploadResult(UploadResponseDto body,
                                          Publication draft,
                                          String displayName) {
        Publication p = MetadataMapper.fromUpload(body, draft.id, displayName);

        p.filePath = draft.filePath;
        p.fileSizeBytes = draft.fileSizeBytes;
        if (draft.pageCount > 0) p.pageCount = draft.pageCount;
        p.favorite = draft.favorite;
        p.notes = draft.notes;
        p.tags = MetadataMapper.safeList(draft.tags);
        p.order = draft.order;
        p.addedAt = draft.addedAt;
        p.viewCount = draft.viewCount;
        p.lastViewedAt = draft.lastViewedAt;
        p.updatedAt = System.currentTimeMillis();

        if (isBlank(p.title)) p.title = draft.title;
        if (p.authors == null || p.authors.isEmpty()) {
            p.authors = draft.authors != null
                    ? new ArrayList<>(draft.authors) : new ArrayList<>();
        }
        if (isBlank(p.abstractText)) p.abstractText = draft.abstractText;
        if (p.year == null) p.year = draft.year;
        if (isBlank(p.category)) {
            p.category = draft.category;
            p.confidence = draft.confidence;
        }
        if (isBlank(p.filename)) p.filename = displayName;
        if (isBlank(p.language)) {
            p.language = detectLanguage(
                    (p.title == null ? "" : p.title) + " "
                            + (p.abstractText == null ? "" : p.abstractText));
        }
        return p;
    }

    private static boolean isBlank(String value) {
        return value == null || value.trim().isEmpty();
    }

    private static final class SimpleCallback<T> implements retrofit2.Callback<T> {

        private final Context ctx;
        private final Callback<T> delegate;

        SimpleCallback(Context ctx, Callback<T> delegate) {
            this.ctx = ctx.getApplicationContext();
            this.delegate = delegate;
        }

        @Override
        public void onResponse(@NonNull Call<T> call, @NonNull Response<T> response) {
            if (response.isSuccessful() && response.body() != null) {
                final T body = response.body();
                AppExecutors.main(() -> delegate.onSuccess(body));
            } else {
                final String msg = ErrorMapper.fromHttp(response).getMessage();
                AppExecutors.main(() -> delegate.onError(msg));
            }
        }

        @Override
        public void onFailure(@NonNull Call<T> call, @NonNull Throwable t) {
            final String msg = ErrorMapper.fromThrowable(ctx, t).getMessage();
            AppExecutors.main(() -> delegate.onError(msg));
        }
    }
}