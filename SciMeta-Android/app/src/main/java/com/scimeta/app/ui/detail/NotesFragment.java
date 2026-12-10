package com.scimeta.app.ui.detail;

import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.scimeta.app.R;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.databinding.FragmentNotesBinding;
import com.scimeta.app.domain.model.Publication;

/** Вложенный фрагмент: жеке ескертпелер (nested fragment, талап 13). */
public class NotesFragment extends Fragment {

    private static final String ARG_ID = "id";
    private static final String K_DRAFT = "notes_draft";
    private static final int MAX_NOTES = 4000;

    public static NotesFragment create(String id) {
        NotesFragment f = new NotesFragment();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private FragmentNotesBinding b;
    private DetailViewModel vm;
    private boolean restoring;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentNotesBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        LifecycleLogger.log(this, "onViewCreated");
        // Parent — DetailFragment
        vm = new ViewModelProvider(requireParentFragment()).get(DetailViewModel.class);

        restoring = true;
        if (s != null && s.containsKey(K_DRAFT)) {
            b.inNotes.setText(s.getString(K_DRAFT, ""));
        } else {
            Publication p = vm.current();
            b.inNotes.setText(p == null ? "" : p.notes == null ? "" : p.notes);
        }
        restoring = false;
        updateCounter();

        b.inNotes.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence a, int x, int y, int z) { }
            @Override public void onTextChanged(CharSequence a, int x, int y, int z) { }
            @Override
            public void afterTextChanged(Editable e) {
                if (!restoring) updateCounter();
            }
        });

        b.btnCloseNotes.setOnClickListener(v -> closeMe());
        b.btnSaveNotes.setOnClickListener(v -> {
            String text = b.inNotes.getText() == null
                    ? "" : b.inNotes.getText().toString();
            if (text.length() > MAX_NOTES) text = text.substring(0, MAX_NOTES);
            vm.saveNotes(text);
            closeMe();
        });
    }

    private void updateCounter() {
        int len = b.inNotes.getText() == null ? 0 : b.inNotes.getText().length();
        b.notesCounter.setText(getString(R.string.detail_notes_counter_fmt, len, MAX_NOTES));
        b.tilNotes.setError(len > MAX_NOTES
                ? getString(R.string.detail_notes_too_long) : null);
        b.btnSaveNotes.setEnabled(len <= MAX_NOTES);
    }

    private void closeMe() {
        Fragment parent = getParentFragment();
        if (parent instanceof DetailFragment) {
            ((DetailFragment) parent).closeNested();
        }
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle out) {
        super.onSaveInstanceState(out);
        if (b != null && b.inNotes.getText() != null) {
            out.putString(K_DRAFT, b.inNotes.getText().toString());
        }
    }

    @Override
    public void onDestroyView() {
        LifecycleLogger.log(this, "onDestroyView");
        b = null;
        super.onDestroyView();
    }
}