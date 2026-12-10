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
import androidx.recyclerview.widget.LinearLayoutManager;

import com.scimeta.app.R;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.FragmentReferencesBinding;
import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Вложенный фрагмент: әдебиеттер тізімі + іздеу. */
public class ReferencesFragment extends Fragment {

    private static final String ARG_ID = "id";
    private static final String K_QUERY = "ref_query";

    public static ReferencesFragment create(String id) {
        ReferencesFragment f = new ReferencesFragment();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private FragmentReferencesBinding b;
    private DetailViewModel vm;
    private ReferenceAdapter adapter;
    private List<String> all = new ArrayList<>();

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentReferencesBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        LifecycleLogger.log(this, "onViewCreated");
        vm = new ViewModelProvider(requireParentFragment()).get(DetailViewModel.class);

        adapter = new ReferenceAdapter((number, text) -> {
            Util.copy(requireContext(), "Reference " + number, text);
            Util.snack(b.getRoot(), null, getString(R.string.toast_copied)).show();
        });
        b.refList.setLayoutManager(new LinearLayoutManager(requireContext()));
        b.refList.setAdapter(adapter);

        b.btnCloseRefs.setOnClickListener(v -> closeMe());

        b.refQuery.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence a, int x, int y, int z) { }
            @Override public void onTextChanged(CharSequence a, int x, int y, int z) { }
            @Override
            public void afterTextChanged(Editable e) {
                applyFilter(e.toString());
            }
        });

        if (s != null) b.refQuery.setText(s.getString(K_QUERY, ""));

        vm.publication().observe(getViewLifecycleOwner(), p -> {
            if (b == null || p == null) return;
            all = new ArrayList<>(p.references);
            applyFilter(b.refQuery.getText() == null
                    ? "" : b.refQuery.getText().toString());
        });
    }

    private void applyFilter(String query) {
        String q = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        List<ReferenceAdapter.Row> rows = new ArrayList<>();
        for (int i = 0; i < all.size(); i++) {
            String text = all.get(i);
            if (text == null || text.trim().isEmpty()) continue;
            if (!q.isEmpty() && !text.toLowerCase(Locale.ROOT).contains(q)) continue;
            rows.add(new ReferenceAdapter.Row(i + 1, text.trim()));
        }
        adapter.submitList(rows);
        b.refCount.setText(getString(R.string.detail_references_count_fmt,
                rows.size(), all.size()));
        boolean empty = rows.isEmpty();
        b.refEmpty.setVisibility(empty ? View.VISIBLE : View.GONE);
        b.refList.setVisibility(empty ? View.GONE : View.VISIBLE);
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
        if (b != null && b.refQuery.getText() != null) {
            out.putString(K_QUERY, b.refQuery.getText().toString());
        }
    }

    @Override
    public void onDestroyView() {
        LifecycleLogger.log(this, "onDestroyView");
        b = null;
        super.onDestroyView();
    }
}