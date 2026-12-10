package com.scimeta.app.ui.common;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.bottomsheet.BottomSheetDialogFragment;
import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.ItemMetaBinding;
import com.scimeta.app.databinding.SheetDetailBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

/** Публикация картасы: қарау, өңдеу, түзету, reanalyze, share, жою. */
public class DetailSheet extends BottomSheetDialogFragment {

    private static final String ARG_ID = "id";

    public static DetailSheet create(String id) {
        DetailSheet f = new DetailSheet();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private SheetDetailBinding b;
    private MainViewModel vm;
    private Publication pub;
    private boolean editing;
    private String pickedCategory;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container,
                             @Nullable Bundle savedInstanceState) {
        b = SheetDetailBinding.inflate(inflater, container, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
        pub = vm.repo.find(requireArguments().getString(ARG_ID));
        if (pub == null) {
            dismissAllowingStateLoss();
            return;
        }
        vm.repo.touchView(pub.id);
        pickedCategory = pub.category;
        render();
        buildCategoryPicker();

        b.btnClose.setOnClickListener(v -> dismiss());
        b.btnFav.setOnClickListener(v -> {
            vm.repo.toggleFavorite(pub.id);
            pub = vm.repo.find(pub.id);
            render();
        });
        b.btnEdit.setOnClickListener(v -> toggleEdit());
        b.btnSave.setOnClickListener(v -> save());
        b.btnDelete.setOnClickListener(v -> deleteWithUndo());
        b.btnShare.setOnClickListener(v -> share());
        b.btnReanalyze.setOnClickListener(v -> reanalyze());
    }

    private void toggleEdit() {
        editing = !editing;
        b.editBlock.setVisibility(editing ? View.VISIBLE : View.GONE);
        b.btnSave.setVisibility(editing ? View.VISIBLE : View.GONE);
        b.btnEdit.setText(editing ? R.string.action_cancel : R.string.action_edit);
        if (editing) fillEditor();
    }

    private void render() {
        int color = ContextCompat.getColor(requireContext(), AppConfig.colorRes(pub.category));
        b.monogram.setBackgroundTintList(ColorStateList.valueOf(Util.withAlpha(color, 210)));
        b.monogramText.setText(AppConfig.monogram(pub.category));
        b.category.setText(AppConfig.labelRes(pub.category));
        b.category.setTextColor(color);
        b.corrected.setVisibility(pub.userCorrected ? View.VISIBLE : View.GONE);
        b.title.setText(pub.title);
        b.authors.setText(pub.authors.isEmpty() ? "—" : Util.join(pub.authors, " · "));
        b.abstractText.setText(pub.abstractText == null || pub.abstractText.isEmpty()
                ? getString(R.string.detail_no_abstract) : pub.abstractText);
        b.confidence.setColors(color, ContextCompat.getColor(requireContext(), R.color.sm_lime_500));
        b.confidence.setValue((float) pub.confidence, true);
        b.confidenceText.setText(Util.percent(pub.confidence));
        b.btnFav.setIconResource(pub.favorite ? R.drawable.ic_star_filled : R.drawable.ic_star);
        b.btnReanalyze.setEnabled(pub.serverId != null);

        // ТҮЗЕТУ: екі тармақ та String болуы керек
        b.syncBadge.setText(pub.serverId == null
                ? getString(R.string.detail_pending_upload)
                : getString(R.string.detail_server_id, pub.serverId));

        b.syncBadge.setTextColor(ContextCompat.getColor(requireContext(),
                pub.serverId == null ? R.color.sm_amber_500 : R.color.sm_slate_400));

        b.keywords.removeAllViews();
        for (String k : pub.keywords) {
            Chip c = new Chip(requireContext());
            c.setText(k);
            c.setClickable(false);
            c.setChipBackgroundColor(ColorStateList.valueOf(Util.withAlpha(color, 40)));
            c.setTextColor(color);
            b.keywords.addView(c);
        }

        b.metaGrid.removeAllViews();
        addMeta(getString(R.string.detail_year), pub.year == null ? "—" : String.valueOf(pub.year));
        addMeta(getString(R.string.detail_language),
                pub.language == null ? "—" : pub.language.toUpperCase(Locale.ROOT));
        addMeta(getString(R.string.detail_refs), String.valueOf(pub.references.size()));
        addMeta(getString(R.string.detail_added), Util.formatDate(pub.addedAt));
        addMeta(getString(R.string.detail_doi), pub.doi == null ? "—" : pub.doi);
        addMeta(getString(R.string.filter_type),
                pub.fileType == null ? "—" : pub.fileType.toUpperCase(Locale.ROOT));
        if (pub.pageCount > 0) {
            addMeta(getString(R.string.detail_pages), String.valueOf(pub.pageCount));
        }
        if (pub.domain != null && !pub.domain.isEmpty()) {
            addMeta(getString(R.string.detail_domain), pub.domain);
        }
    }

    private void addMeta(String label, String value) {
        ItemMetaBinding row = ItemMetaBinding.inflate(getLayoutInflater(), b.metaGrid, false);
        row.metaLabel.setText(label);
        row.metaValue.setText(value);
        row.getRoot().setOnClickListener(v -> {
            Util.copy(requireContext(), label, value);
            snack(getString(R.string.toast_copied));
        });
        b.metaGrid.addView(row.getRoot());
    }

    private void buildCategoryPicker() {
        b.categoryPicker.removeAllViews();
        for (String cat : AppConfig.CATEGORIES) {
            Chip chip = new Chip(requireContext());
            chip.setText(AppConfig.labelRes(cat));
            chip.setCheckable(true);
            chip.setChecked(cat.equals(pickedCategory));
            int c = ContextCompat.getColor(requireContext(), AppConfig.colorRes(cat));
            chip.setChipStrokeColor(ColorStateList.valueOf(Util.withAlpha(c, 140)));
            chip.setTextColor(c);
            chip.setOnClickListener(v -> {
                pickedCategory = cat;
                for (int i = 0; i < b.categoryPicker.getChildCount(); i++) {
                    ((Chip) b.categoryPicker.getChildAt(i))
                            .setChecked(i == b.categoryPicker.indexOfChild(v));
                }
            });
            b.categoryPicker.addView(chip);
        }
    }

    private void fillEditor() {
        b.editTitle.setText(pub.title);
        b.editAuthors.setText(Util.join(pub.authors, ", "));
        b.editAbstract.setText(Util.safe(pub.abstractText));
        b.editYear.setText(pub.year == null ? "" : String.valueOf(pub.year));
        b.editNotes.setText(Util.safe(pub.notes));
    }

    private void save() {
        Publication updated = pub.copy();
        String t = text(b.editTitle);
        if (!t.isEmpty()) updated.title = t;
        String a = text(b.editAuthors);
        updated.authors = new ArrayList<>();
        if (!a.isEmpty()) {
            for (String s : a.split("[,;]")) {
                String v = s.trim();
                if (!v.isEmpty()) updated.authors.add(v);
            }
        }
        updated.abstractText = text(b.editAbstract);
        updated.notes = text(b.editNotes);
        try {
            updated.year = Integer.parseInt(text(b.editYear));
        } catch (Exception e) {
            updated.year = pub.year;
        }

        boolean categoryChanged = pickedCategory != null && !pickedCategory.equals(updated.category);
        if (categoryChanged) {
            updated.category = pickedCategory;
            updated.userCorrected = true;
            updated.confidence = 1.0;
        }

        vm.repo.upsert(updated);
        pub = updated;
        editing = false;
        b.editBlock.setVisibility(View.GONE);
        b.btnSave.setVisibility(View.GONE);
        b.btnEdit.setText(R.string.action_edit);
        render();
        buildCategoryPicker();

        if (categoryChanged) {
            vm.sendFeedback(pub.id, pickedCategory, new Callback<Boolean>() {
                @Override
                public void onSuccess(Boolean sent) {
                    snack(getString(sent
                            ? R.string.toast_feedback_sent
                            : R.string.toast_feedback_queued));
                }

                @Override
                public void onError(String message) {
                    snack(message);
                }
            });
        } else {
            vm.pushMetadata(pub.id, new Callback<Boolean>() {
                @Override
                public void onSuccess(Boolean sent) {
                    snack(getString(sent ? R.string.toast_saved : R.string.toast_saved_offline));
                }

                @Override
                public void onError(String message) {
                    snack(getString(R.string.toast_saved_offline));
                }
            });
        }
    }

    private void reanalyze() {
        b.btnReanalyze.setEnabled(false);
        b.reanalyzeProgress.setVisibility(View.VISIBLE);
        vm.reanalyze(pub.id, new Callback<Publication>() {
            @Override
            public void onSuccess(Publication value) {
                if (b == null) return;
                pub = value;
                pickedCategory = value.category;
                b.reanalyzeProgress.setVisibility(View.GONE);
                b.btnReanalyze.setEnabled(true);
                render();
                buildCategoryPicker();
                snack(getString(R.string.toast_reanalyzed));
            }

            @Override
            public void onError(String message) {
                if (b == null) return;
                b.reanalyzeProgress.setVisibility(View.GONE);
                b.btnReanalyze.setEnabled(pub.serverId != null);
                snack(message);
            }
        });
    }

    private void deleteWithUndo() {
        List<Publication> removed = new ArrayList<>();
        removed.add(pub.copy());
        vm.repo.delete(Arrays.asList(pub.id));
        Util.snack(requireActivity().findViewById(R.id.root),
                        requireActivity().findViewById(R.id.bottom_nav),
                        getString(R.string.toast_deleted))
                .setAction(R.string.action_undo, x -> vm.repo.restore(removed))
                .show();
        dismiss();
    }

    private void share() {
        StringBuilder bib = new StringBuilder();
        String key = (pub.authors.isEmpty() ? "anon" : pub.authors.get(0).split("\\s+")[0])
                .replaceAll("[^A-Za-z0-9]", "") + (pub.year == null ? "" : pub.year);
        bib.append("@article{").append(key).append(",\n");
        bib.append("  title = {").append(pub.title).append("},\n");
        if (!pub.authors.isEmpty()) {
            bib.append("  author = {").append(Util.join(pub.authors, " and ")).append("},\n");
        }
        if (pub.year != null) bib.append("  year = {").append(pub.year).append("},\n");
        if (pub.doi != null) bib.append("  doi = {").append(pub.doi).append("},\n");
        if (!pub.keywords.isEmpty()) {
            bib.append("  keywords = {").append(Util.join(pub.keywords, ", ")).append("},\n");
        }
        bib.append("}\n");

        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_SUBJECT, pub.title);
        send.putExtra(Intent.EXTRA_TEXT, bib.toString());
        startActivity(Intent.createChooser(send, getString(R.string.action_share)));
    }

    private String text(com.google.android.material.textfield.TextInputEditText e) {
        return e.getText() == null ? "" : e.getText().toString().trim();
    }

    private void snack(String msg) {
        Util.snack(requireActivity().findViewById(R.id.root),
                requireActivity().findViewById(R.id.bottom_nav), msg).show();
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}