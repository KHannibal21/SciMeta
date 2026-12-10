package com.scimeta.app.ui.detail;

import android.app.Application;
import android.net.Uri;

import androidx.annotation.NonNull;
import androidx.lifecycle.AndroidViewModel;
import androidx.lifecycle.LiveData;
import androidx.lifecycle.MediatorLiveData;
import androidx.lifecycle.MutableLiveData;

import com.scimeta.app.R;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Бір публикацияның күйі. DetailFragment-ке scope-талады.
 *
 * ОФЛАЙН: дерек Room-нан гидрацияланады. Гидрация бітпейінше null
 * ЭМИТТЕЛМЕЙДІ — әйтпесе желісіз ашылған деталь өзін жауып жібереді.
 */
public class DetailViewModel extends AndroidViewModel {

    public final PublicationRepository repo;

    private final MutableLiveData<String> idLive = new MutableLiveData<>();
    private final MutableLiveData<Boolean> busy = new MutableLiveData<>(false);
    private final MutableLiveData<String> message = new MutableLiveData<>();
    private final MutableLiveData<Boolean> deleted = new MutableLiveData<>(false);

    private final MediatorLiveData<Publication> publication = new MediatorLiveData<>();

    private List<Publication> lastDeleted;

    public DetailViewModel(@NonNull Application app) {
        super(app);
        repo = PublicationRepository.get(app);
        publication.addSource(repo.all(), list -> resolve());
        publication.addSource(idLive, id -> resolve());
    }

    private void resolve() {
        String id = idLive.getValue();
        if (id == null) return;

        List<Publication> list = repo.all().getValue();
        if (list != null) {
            for (Publication p : list) {
                if (id.equals(p.id)) {
                    publication.setValue(p);
                    return;
                }
            }
        }
        Publication direct = repo.find(id);
        if (direct != null) {
            publication.setValue(direct);
            return;
        }
        // Гидрация аяқталмайынша «жоқ» деп жарияламаймыз
        if (repo.isHydrated()) publication.setValue(null);
    }

    public void setId(String id) {
        if (id != null && !id.equals(idLive.getValue())) {
            idLive.setValue(id);
            repo.touchView(id);
        }
    }

    public LiveData<Publication> publication() { return publication; }

    public LiveData<Boolean> busy() { return busy; }

    public LiveData<String> message() { return message; }

    public LiveData<Boolean> deleted() { return deleted; }

    public void consumeMessage() { message.setValue(null); }

    public Publication current() { return publication.getValue(); }

    public void toggleFavorite() {
        Publication p = current();
        if (p != null) repo.toggleFavorite(p.id);
    }

    public void saveEdits(String title, String authors, String abstractText,
                          String year, String notes) {
        Publication p = current();
        if (p == null) return;

        Publication updated = p.copy();
        if (title != null && !title.trim().isEmpty()) updated.title = title.trim();

        updated.authors = new ArrayList<>();
        if (authors != null) {
            for (String s : authors.split("[,;]")) {
                String v = s.trim();
                if (!v.isEmpty()) updated.authors.add(v);
            }
        }
        updated.abstractText = abstractText == null ? "" : abstractText.trim();
        updated.notes = notes == null ? "" : notes.trim();
        try {
            updated.year = Integer.parseInt(year.trim());
        } catch (Exception e) {
            updated.year = p.year;
        }

        repo.upsert(updated);
        repo.pushMetadata(updated.id, sent ->
                message.setValue(getApplication().getString(
                        sent ? R.string.toast_saved : R.string.toast_saved_offline)));
    }

    /** Тек ескертпелерді сақтау + кезекке қою (желі қайтқанда жіберіледі). */
    public void saveNotes(String notes) {
        Publication p = current();
        if (p == null) return;
        Publication updated = p.copy();
        updated.notes = notes == null ? "" : notes.trim();
        repo.upsert(updated);
        repo.queueMetadataSync(updated.id);
        message.setValue(getApplication().getString(R.string.detail_notes_saved));
    }

    public void correctCategory(String label) {
        Publication p = current();
        if (p == null || label == null || label.equals(p.category)) return;

        repo.sendFeedback(p.id, label, new Callback<Boolean>() {
            @Override
            public void onSuccess(Boolean sent) {
                message.setValue(getApplication().getString(
                        sent ? R.string.toast_feedback_sent
                                : R.string.toast_feedback_queued));
            }

            @Override
            public void onError(String msg) {
                message.setValue(msg);
            }
        });
    }

    public void reanalyze() {
        Publication p = current();
        if (p == null) return;
        busy.setValue(true);
        repo.reanalyze(p.id, new Callback<Publication>() {
            @Override
            public void onSuccess(Publication value) {
                busy.setValue(false);
                message.setValue(getApplication().getString(R.string.toast_reanalyzed));
            }

            @Override
            public void onError(String msg) {
                busy.setValue(false);
                message.setValue(msg);
            }
        });
    }

    public void attachDocument(Uri uri) {
        Publication p = current();
        if (p == null || uri == null) return;
        busy.setValue(true);
        repo.attachDocument(p.id, uri, new Callback<Publication>() {
            @Override
            public void onSuccess(Publication value) {
                busy.setValue(false);
                message.setValue(getApplication()
                        .getString(R.string.detail_document_attached));
            }

            @Override
            public void onError(String msg) {
                busy.setValue(false);
                message.setValue(msg);
            }
        });
    }

    public void delete() {
        Publication p = current();
        if (p == null) return;
        lastDeleted = Arrays.asList(p.copy());
        repo.delete(Arrays.asList(p.id));
        deleted.setValue(true);
        message.setValue(getApplication().getString(R.string.toast_deleted));
    }

    public void undoDelete() {
        if (lastDeleted == null) return;
        repo.restore(lastDeleted);
        lastDeleted = null;
        deleted.setValue(false);
        message.setValue(getApplication().getString(R.string.toast_restored));
    }
}