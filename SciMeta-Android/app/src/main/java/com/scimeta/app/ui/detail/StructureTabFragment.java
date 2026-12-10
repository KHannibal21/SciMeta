package com.scimeta.app.ui.detail;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;
import androidx.recyclerview.widget.LinearLayoutManager;

import com.scimeta.app.R;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.FragmentDetailStructureBinding;
import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.List;

/** Құрылым қойындысы: бөлімдер + сілтемелер + нысандар. */
public class StructureTabFragment extends Fragment implements StructureAdapter.Listener {

    private static final String ARG_ID = "id";

    public static StructureTabFragment create(String id) {
        StructureTabFragment f = new StructureTabFragment();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private FragmentDetailStructureBinding b;
    private DetailViewModel vm;
    private StructureAdapter adapter;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentDetailStructureBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireParentFragment()).get(DetailViewModel.class);
        adapter = new StructureAdapter(this);
        b.list.setLayoutManager(new LinearLayoutManager(requireContext()));
        b.list.setAdapter(adapter);

        vm.publication().observe(getViewLifecycleOwner(), p -> {
            if (p == null || b == null) return;
            List<StructureAdapter.Row> rows = build(p);
            adapter.submitList(rows);
            boolean empty = rows.isEmpty();
            b.empty.setVisibility(empty ? View.VISIBLE : View.GONE);
            b.list.setVisibility(empty ? View.GONE : View.VISIBLE);
        });
    }

    private List<StructureAdapter.Row> build(Publication p) {
        List<StructureAdapter.Row> rows = new ArrayList<>();
        if (!p.sections.isEmpty()) {
            rows.add(StructureAdapter.Row.header(getString(R.string.detail_sections)));
            for (Publication.Section s : p.sections) {
                if (s != null && s.title != null) rows.add(StructureAdapter.Row.section(s));
            }
        }
        if (!p.references.isEmpty()) {
            rows.add(StructureAdapter.Row.header(getString(R.string.detail_refs)));
            int n = 1;
            int shown = 0;
            for (String r : p.references) {
                if (r == null || r.trim().isEmpty()) continue;
                rows.add(StructureAdapter.Row.reference(r.trim(), n++));
                if (++shown >= 8) break;
            }
        }
        if (!p.entities.isEmpty()) {
            rows.add(StructureAdapter.Row.header(getString(R.string.detail_entities)));
            for (Publication.Entity e : p.entities) {
                if (e != null && e.text != null) rows.add(StructureAdapter.Row.entity(e));
            }
        }
        return rows;
    }

    @Override
    public void onCopy(String label, String value) {
        if (label != null && label.startsWith("Reference")) {
            Fragment parent = getParentFragment();
            if (parent instanceof DetailFragment) {
                ((DetailFragment) parent).openReferences();
                return;
            }
        }
        Util.copy(requireContext(), label, value);
        Util.snack(b.getRoot(), null, getString(R.string.toast_copied)).show();
    }

    @Override
    public void onDestroyView() {
        b = null;
        super.onDestroyView();
    }
}