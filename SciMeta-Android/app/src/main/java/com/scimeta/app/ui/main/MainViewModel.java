package com.scimeta.app.ui.main;

import android.app.Application;
import android.net.Uri;

import androidx.annotation.NonNull;
import androidx.lifecycle.AndroidViewModel;
import androidx.lifecycle.LiveData;
import androidx.lifecycle.MediatorLiveData;
import androidx.lifecycle.MutableLiveData;

import com.scimeta.app.R;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.data.SyncState;
import com.scimeta.app.data.remote.dto.SearchResponseDto;
import com.scimeta.app.data.remote.dto.StatisticsDto;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.worker.SyncWorker;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/** Барлық экрандарға ортақ күй. Іздеу кітапхана ішінде. */
public class MainViewModel extends AndroidViewModel {

    public enum SortField { MANUAL, DATE, TITLE, YEAR, CATEGORY, CONFIDENCE }

    public enum ViewMode { LIST, GRID }

    public static class Filter {
        public final Set<String> categories = new LinkedHashSet<>();
        public boolean favoritesOnly;
        public String fileType;
        public int yearFrom;
        public int yearTo;

        public int activeCount() {
            int n = 0;
            if (!categories.isEmpty()) n++;
            if (favoritesOnly) n++;
            if (fileType != null) n++;
            if (yearFrom > 0) n++;
            if (yearTo > 0) n++;
            return n;
        }

        public Filter copy() {
            Filter f = new Filter();
            f.categories.addAll(categories);
            f.favoritesOnly = favoritesOnly;
            f.fileType = fileType;
            f.yearFrom = yearFrom;
            f.yearTo = yearTo;
            return f;
        }
    }

    public final PublicationRepository repo;
    private final SettingsStore settings;

    private final MutableLiveData<String> query = new MutableLiveData<>("");
    private final MutableLiveData<Filter> filter = new MutableLiveData<>(new Filter());
    private final MutableLiveData<SortField> sortField = new MutableLiveData<>(SortField.DATE);
    private final MutableLiveData<Boolean> sortDesc = new MutableLiveData<>(true);
    private final MutableLiveData<ViewMode> viewMode = new MutableLiveData<>(ViewMode.LIST);
    private final MutableLiveData<LinkedHashSet<String>> selection =
            new MutableLiveData<>(new LinkedHashSet<>());
    private final MutableLiveData<String> selectedId = new MutableLiveData<>(null);
    private final MutableLiveData<List<SearchResponseDto.Item>> semanticResults =
            new MutableLiveData<>(new ArrayList<>());
    private final MutableLiveData<Boolean> semanticBusy = new MutableLiveData<>(false);
    private final MutableLiveData<StatisticsDto> remoteStats = new MutableLiveData<>();
    private final MutableLiveData<String> banner = new MutableLiveData<>();

    private final MediatorLiveData<List<Publication>> visible = new MediatorLiveData<>();

    private List<Publication> lastAll = new ArrayList<>();
    private String lastQuery = "";
    private Filter lastFilter = new Filter();
    private SortField lastSort = SortField.DATE;
    private boolean lastDesc = true;

    public MainViewModel(@NonNull Application app) {
        super(app);
        repo = PublicationRepository.get(app);
        settings = new SettingsStore(app);

        try {
            sortField.setValue(SortField.valueOf(settings.getDefaultSort()));
        } catch (Exception e) {
            sortField.setValue(SortField.DATE);
        }
        sortDesc.setValue(settings.getDefaultDesc());
        viewMode.setValue("GRID".equals(settings.getViewMode()) ? ViewMode.GRID : ViewMode.LIST);

        visible.addSource(repo.all(), v -> { lastAll = v; recompute(); });
        visible.addSource(query, v -> { lastQuery = v; recompute(); });
        visible.addSource(filter, v -> { lastFilter = v; recompute(); });
        visible.addSource(sortField, v -> { lastSort = v; recompute(); });
        visible.addSource(sortDesc, v -> { lastDesc = v; recompute(); });
    }

    public LiveData<List<Publication>> visible() { return visible; }
    public LiveData<List<Publication>> all() { return repo.all(); }
    public LiveData<LinkedHashSet<String>> selection() { return selection; }
    public LiveData<String> selected() { return selectedId; }
    public LiveData<ViewMode> viewMode() { return viewMode; }
    public LiveData<Filter> filterState() { return filter; }
    public LiveData<List<SearchResponseDto.Item>> semanticResults() { return semanticResults; }
    public LiveData<Boolean> semanticBusy() { return semanticBusy; }
    public LiveData<SyncState> syncState() { return repo.syncState(); }
    public LiveData<Integer> pendingCount() { return repo.pendingCount(); }
    public LiveData<StatisticsDto> remoteStats() { return remoteStats; }
    public LiveData<String> banner() { return banner; }

    public void consumeBanner() { banner.setValue(null); }

    public Filter currentFilter() { return lastFilter.copy(); }
    public SortField currentSort() { return lastSort; }
    public boolean currentDesc() { return lastDesc; }
    public String currentQuery() { return lastQuery == null ? "" : lastQuery; }
    public ViewMode currentViewMode() { return viewMode.getValue(); }
    public SettingsStore settings() { return settings; }

    public void setQuery(String q) { query.setValue(q == null ? "" : q); }
    public void setFilter(Filter f) { filter.setValue(f); }
    public void select(String id) { selectedId.setValue(id); }

    /** Жұлдызшамен белгіленгендерді ғана көрсету (жылдам тумблер). */
    public boolean toggleFavoritesOnly() {
        Filter f = currentFilter();
        f.favoritesOnly = !f.favoritesOnly;
        filter.setValue(f);
        return f.favoritesOnly;
    }

    public void setSort(SortField field, boolean desc) {
        sortField.setValue(field);
        sortDesc.setValue(desc);
    }

    public void toggleViewMode() {
        ViewMode next = viewMode.getValue() == ViewMode.GRID ? ViewMode.LIST : ViewMode.GRID;
        viewMode.setValue(next);
        settings.setViewMode(next.name());
        if (next == ViewMode.GRID) clearSelection();
    }

    public void toggleSelection(String id) {
        LinkedHashSet<String> set = new LinkedHashSet<>(selection.getValue());
        if (!set.remove(id)) set.add(id);
        selection.setValue(set);
    }

    public void clearSelection() { selection.setValue(new LinkedHashSet<>()); }

    public List<Publication> takeSelected() {
        List<Publication> out = new ArrayList<>();
        for (String id : selection.getValue()) {
            Publication p = repo.find(id);
            if (p != null) out.add(p);
        }
        return out;
    }

    public void clearSemantic() { semanticResults.setValue(new ArrayList<>()); }

    public void runSemanticSearch(String q) {
        if (q == null || q.trim().length() < 2) return;
        semanticBusy.setValue(true);
        repo.semanticSearch(q.trim(), 15, new Callback<List<SearchResponseDto.Item>>() {
            @Override
            public void onSuccess(List<SearchResponseDto.Item> value) {
                semanticBusy.setValue(false);
                semanticResults.setValue(value);
            }

            @Override
            public void onError(String message) {
                semanticBusy.setValue(false);
                semanticResults.setValue(new ArrayList<>());
                banner.setValue(message);
            }
        });
    }

    // ---------- Remote ----------

    public void syncNow() {
        repo.sync(settings.getSyncLimit(), new Callback<SyncState>() {
            @Override
            public void onSuccess(SyncState value) {
                if (value.phase == SyncState.Phase.OFFLINE) {
                    banner.setValue(getApplication().getString(R.string.toast_sync_offline));
                } else {
                    banner.setValue(getApplication().getString(
                            R.string.toast_sync_done, value.imported, value.pushed));
                }
            }

            @Override
            public void onError(String message) {
                banner.setValue(message);
            }
        });
        SyncWorker.requestNow(getApplication());
    }

    public void upload(Uri uri, String name, String title, String authors,
                       String abstractText, Integer year, int pageCount,
                       PublicationRepository.UploadListener listener) {
        repo.upload(uri, name, title, authors, abstractText, year, pageCount, listener);
    }

    public void sendFeedback(String id, String label, Callback<Boolean> cb) {
        repo.sendFeedback(id, label, cb);
    }

    public void reanalyze(String id, Callback<Publication> cb) {
        repo.reanalyze(id, cb);
    }

    public void pushMetadata(String id, Callback<Boolean> cb) {
        repo.pushMetadata(id, cb);
    }

    public void loadRemoteStats() {
        repo.remoteStatistics(new Callback<StatisticsDto>() {
            @Override
            public void onSuccess(StatisticsDto value) { remoteStats.setValue(value); }

            @Override
            public void onError(String message) { remoteStats.setValue(null); }
        });
    }

    // ---------- Filtering ----------

    private void recompute() {
        List<Publication> out = new ArrayList<>();
        for (Publication p : lastAll) {
            if (!p.matches(lastQuery)) continue;
            if (!passes(p, lastFilter)) continue;
            out.add(p);
        }
        sort(out, lastSort, lastDesc);
        visible.setValue(out);

        LinkedHashSet<String> sel = selection.getValue();
        if (sel != null && !sel.isEmpty()) {
            LinkedHashSet<String> keep = new LinkedHashSet<>();
            for (Publication p : out) if (sel.contains(p.id)) keep.add(p.id);
            if (keep.size() != sel.size()) selection.setValue(keep);
        }

        String selId = selectedId.getValue();
        if (selId != null) {
            boolean found = false;
            for (Publication p : lastAll) if (selId.equals(p.id)) { found = true; break; }
            if (!found) selectedId.setValue(null);
        }
    }

    private static boolean passes(Publication p, Filter f) {
        if (f.favoritesOnly && !p.favorite) return false;
        if (f.fileType != null && !f.fileType.equalsIgnoreCase(p.fileType)) return false;
        if (!f.categories.isEmpty() && !f.categories.contains(p.category)) return false;
        int y = p.year == null ? 0 : p.year;
        if (f.yearFrom > 0 && y < f.yearFrom) return false;
        if (f.yearTo > 0 && y > f.yearTo) return false;
        return true;
    }

    private static void sort(List<Publication> list, SortField field, boolean desc) {
        Collections.sort(list, (a, b) -> {
            int c = switch (field) {
                case MANUAL -> Integer.compare(a.order, b.order);
                case TITLE -> safe(a.title).compareToIgnoreCase(safe(b.title));
                case YEAR -> Integer.compare(nz(a.year), nz(b.year));
                case CATEGORY -> safe(a.category).compareToIgnoreCase(safe(b.category));
                case CONFIDENCE -> Double.compare(a.confidence, b.confidence);
                default -> Long.compare(a.addedAt, b.addedAt);
            };
            return desc && field != SortField.MANUAL ? -c : c;
        });
    }

    private static String safe(String s) { return s == null ? "" : s; }

    private static int nz(Integer i) { return i == null ? 0 : i; }
}