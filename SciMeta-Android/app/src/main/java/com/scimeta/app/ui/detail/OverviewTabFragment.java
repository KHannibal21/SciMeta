package com.scimeta.app.ui.detail;

import android.content.res.ColorStateList;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.FragmentDetailOverviewBinding;
import com.scimeta.app.databinding.ItemLegendBinding;
import com.scimeta.app.databinding.ItemMetaBinding;
import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Шолу қойындысы.
 * ТҮЗЕТУ: ViewModel requireParentFragment() арқылы алынады —
 * бұрын requireActivity() қолданылған, бұл планшетте екі панельдің
 * деректерін араластыратын еді.
 */
public class OverviewTabFragment extends Fragment {

    private static final String ARG_ID = "id";

    public static OverviewTabFragment create(String id) {
        OverviewTabFragment f = new OverviewTabFragment();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private FragmentDetailOverviewBinding b;
    private DetailViewModel vm;
    private boolean binding;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentDetailOverviewBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireParentFragment()).get(DetailViewModel.class);

        b.btnSave.setOnClickListener(v -> vm.saveEdits(
                text(b.editTitle), text(b.editAuthors), text(b.editAbstract),
                text(b.editYear), text(b.editNotes)));

        b.btnReanalyze.setOnClickListener(v -> vm.reanalyze());
        b.btnOpenNotes.setOnClickListener(v -> openNotes());
        b.btnOpenRefs.setOnClickListener(v -> openReferences());

        vm.publication().observe(getViewLifecycleOwner(), p -> {
            if (p == null || b == null) return;
            render(p);
        });
    }

    private void openNotes() {
        Fragment parent = getParentFragment();
        if (parent instanceof DetailFragment) ((DetailFragment) parent).openNotes();
    }

    private void openReferences() {
        Fragment parent = getParentFragment();
        if (parent instanceof DetailFragment) ((DetailFragment) parent).openReferences();
    }

    private void render(Publication p) {
        binding = true;
        int color = ContextCompat.getColor(requireContext(), AppConfig.colorRes(p.category));

        b.categoryLabel.setText(AppConfig.labelRes(p.category));
        b.categoryLabel.setTextColor(color);
        b.correctedBadge.setVisibility(p.userCorrected ? View.VISIBLE : View.GONE);

        b.confidence.setColors(color,
                ContextCompat.getColor(requireContext(), R.color.sm_lime_500));
        b.confidence.setValue((float) p.confidence, true);
        b.confidenceValue.setText(Util.percent(p.confidence));

        b.abstractText.setText(p.abstractText == null || p.abstractText.isEmpty()
                ? getString(R.string.detail_no_abstract) : p.abstractText);

        b.keywords.removeAllViews();
        for (String k : p.keywords) {
            Chip chip = new Chip(requireContext());
            chip.setText(k);
            chip.setClickable(false);
            chip.setChipBackgroundColor(ColorStateList.valueOf(Util.withAlpha(color, 40)));
            chip.setTextColor(color);
            b.keywords.addView(chip);
        }
        b.keywordsLabel.setVisibility(p.keywords.isEmpty() ? View.GONE : View.VISIBLE);

        b.metaGrid.removeAllViews();
        addMeta(getString(R.string.detail_authors),
                p.authors.isEmpty() ? "—" : Util.join(p.authors, ", "));
        addMeta(getString(R.string.detail_year),
                p.year == null ? "—" : String.valueOf(p.year));
        addMeta(getString(R.string.detail_language),
                p.language == null ? "—" : p.language.toUpperCase(Locale.ROOT));
        addMeta(getString(R.string.detail_doi), p.doi == null ? "—" : p.doi);
        addMeta(getString(R.string.detail_journal), p.journal == null ? "—" : p.journal);
        addMeta(getString(R.string.detail_domain), p.domain == null ? "—" : p.domain);
        addMeta(getString(R.string.detail_refs), String.valueOf(p.references.size()));
        addMeta(getString(R.string.detail_added), Util.formatDateTime(p.addedAt));
        addMeta(getString(R.string.detail_views), String.valueOf(p.viewCount));
        addMeta(getString(R.string.detail_server),
                p.serverId == null ? getString(R.string.detail_pending_upload)
                        : "#" + p.serverId);

        renderScores(p);
        renderFieldConfidence(p);
        buildCategoryPicker(p);

        b.editTitle.setText(p.title);
        b.editAuthors.setText(Util.join(p.authors, ", "));
        b.editAbstract.setText(Util.safe(p.abstractText));
        b.editYear.setText(p.year == null ? "" : String.valueOf(p.year));
        b.editNotes.setText(Util.safe(p.notes));

        b.btnReanalyze.setEnabled(p.serverId != null);
        b.btnOpenRefs.setEnabled(!p.references.isEmpty());
        binding = false;
    }

    private void renderScores(Publication p) {
        b.scoresBox.removeAllViews();
        List<Map.Entry<String, Double>> rows = new ArrayList<>(p.scores.entrySet());
        rows.sort((x, y) -> Double.compare(y.getValue(), x.getValue()));
        int shown = 0;
        for (Map.Entry<String, Double> e : rows) {
            if (e.getValue() <= 0 || shown >= 6) continue;
            ItemLegendBinding row = ItemLegendBinding.inflate(
                    getLayoutInflater(), b.scoresBox, false);
            int c = ContextCompat.getColor(requireContext(), AppConfig.colorRes(e.getKey()));
            row.legendSwatch.setBackgroundTintList(ColorStateList.valueOf(c));
            row.legendLabel.setText(AppConfig.labelRes(e.getKey()));
            row.legendValue.setText(Util.percent(e.getValue()));
            b.scoresBox.addView(row.getRoot());
            shown++;
        }
        b.scoresLabel.setVisibility(shown == 0 ? View.GONE : View.VISIBLE);
        b.scoresBox.setVisibility(shown == 0 ? View.GONE : View.VISIBLE);
    }

    private void renderFieldConfidence(Publication p) {
        b.fieldsBox.removeAllViews();
        if (p.fieldConfidence.isEmpty()) {
            b.fieldsLabel.setVisibility(View.GONE);
            b.fieldsBox.setVisibility(View.GONE);
            return;
        }
        b.fieldsLabel.setVisibility(View.VISIBLE);
        b.fieldsBox.setVisibility(View.VISIBLE);
        for (Map.Entry<String, Double> e : p.fieldConfidence.entrySet()) {
            ItemLegendBinding row = ItemLegendBinding.inflate(
                    getLayoutInflater(), b.fieldsBox, false);
            String method = p.fieldMethods.get(e.getKey());
            row.legendSwatch.setBackgroundTintList(ColorStateList.valueOf(
                    ContextCompat.getColor(requireContext(), R.color.sm_blue_600)));
            row.legendLabel.setText(method == null ? e.getKey() : e.getKey() + " · " + method);
            row.legendValue.setText(Util.percent(e.getValue()));
            b.fieldsBox.addView(row.getRoot());
        }
    }

    private void buildCategoryPicker(Publication p) {
        b.categoryPicker.removeAllViews();
        for (String cat : AppConfig.CATEGORIES) {
            Chip chip = new Chip(requireContext());
            chip.setText(AppConfig.labelRes(cat));
            chip.setCheckable(true);
            chip.setChecked(cat.equals(p.category));
            int c = ContextCompat.getColor(requireContext(), AppConfig.colorRes(cat));
            chip.setChipStrokeColor(ColorStateList.valueOf(Util.withAlpha(c, 140)));
            chip.setTextColor(c);
            chip.setOnClickListener(v -> {
                if (binding) return;
                for (int i = 0; i < b.categoryPicker.getChildCount(); i++) {
                    ((Chip) b.categoryPicker.getChildAt(i))
                            .setChecked(i == b.categoryPicker.indexOfChild(v));
                }
                vm.correctCategory(cat);
            });
            b.categoryPicker.addView(chip);
        }
    }

    private void addMeta(String label, String value) {
        ItemMetaBinding row = ItemMetaBinding.inflate(getLayoutInflater(), b.metaGrid, false);
        row.metaLabel.setText(label);
        row.metaValue.setText(value);
        row.getRoot().setOnClickListener(v -> {
            Util.copy(requireContext(), label, value);
            Util.snack(b.getRoot(), null, getString(R.string.toast_copied)).show();
        });
        b.metaGrid.addView(row.getRoot());
    }

    private String text(com.google.android.material.textfield.TextInputEditText e) {
        return e.getText() == null ? "" : e.getText().toString().trim();
    }

    @Override
    public void onDestroyView() {
        b = null;
        super.onDestroyView();
    }
}