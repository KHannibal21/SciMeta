package com.scimeta.app.ui.common;

import android.content.res.ColorStateList;
import android.graphics.Color;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.HapticFeedbackConstants;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.ColorUtils;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.bottomsheet.BottomSheetDialogFragment;
import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.SheetFilterBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;

/**
 * Сүзгілер: категория (КӨП таңдау), жыл, таңдаулы, файл түрі.
 *
 * ТҮЗЕТУ:
 *   • singleSelection=false АШЫҚ түрде → көп таңдау
 *   • state_checked бойынша ТОЛЫҚ ColorStateList: фон, мәтін, жиек,
 *     құсбелгі → таңдалғаны бірден көрінеді
 *   • таңдау ЖЕРГІЛІКТІ көшірмеде жиналады, «Қолдану» басқанда ғана
 *     vm.setFilter() — крестикпен жабу ештеңені өзгертпейді
 *   • әр санатта мақала саны, тақырыпта таңдалғандар санауышы
 */
public class FilterSheet extends BottomSheetDialogFragment {

    private static final int[][] STATES = {
            {android.R.attr.state_checked},
            {-android.R.attr.state_checked}
    };

    private SheetFilterBinding b;
    private MainViewModel vm;
    private MainViewModel.Filter draft;

    private final Map<Integer, String> typeIds = new LinkedHashMap<>();
    private final Map<String, Integer> counts = new LinkedHashMap<>();
    private final Set<String> selected = new LinkedHashSet<>();
    private String selectedType;
    private boolean binding;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = SheetFilterBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
        draft = vm.currentFilter();

        selected.clear();
        selected.addAll(draft.categories);
        selectedType = draft.fileType;

        countCategories();
        buildCategories();
        buildTypes();

        binding = true;
        b.switchFav.setChecked(draft.favoritesOnly);
        b.yearFrom.setText(draft.yearFrom > 0 ? String.valueOf(draft.yearFrom) : "");
        b.yearTo.setText(draft.yearTo > 0 ? String.valueOf(draft.yearTo) : "");
        binding = false;

        b.btnClose.setOnClickListener(v -> dismiss());

        b.btnCatAll.setOnClickListener(v -> {
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            selected.clear();
            for (String cat : AppConfig.CATEGORIES) selected.add(cat);
            syncChips();
        });

        b.btnCatClear.setOnClickListener(v -> {
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            selected.clear();
            syncChips();
        });

        b.btnReset.setOnClickListener(v -> {
            vm.setFilter(new MainViewModel.Filter());
            dismiss();
        });

        b.btnApply.setOnClickListener(v -> {
            draft.categories.clear();
            draft.categories.addAll(selected);
            draft.fileType = selectedType;
            draft.favoritesOnly = b.switchFav.isChecked();
            draft.yearFrom = parse(text(b.yearFrom));
            draft.yearTo = parse(text(b.yearTo));
            vm.setFilter(draft);
            dismiss();
        });

        renderBadge();
    }

    // ==================================================================
    // Категориялар — КӨП таңдау
    // ==================================================================

    private void countCategories() {
        counts.clear();
        for (Publication p : vm.repo.snapshot()) {
            if (p == null || p.category == null) continue;
            Integer n = counts.get(p.category);
            counts.put(p.category, n == null ? 1 : n + 1);
        }
    }

    private void buildCategories() {
        b.categoryGroup.removeAllViews();
        b.categoryGroup.setSingleSelection(false);
        b.categoryGroup.setSelectionRequired(false);

        for (String cat : AppConfig.CATEGORIES) {
            int color = ContextCompat.getColor(requireContext(), AppConfig.colorRes(cat));
            Integer n = counts.get(cat);
            int amount = n == null ? 0 : n;

            Chip chip = new Chip(requireContext());
            chip.setTag(cat);
            chip.setText(getString(AppConfig.labelRes(cat)) + "  " + amount);
            chip.setCheckable(true);
            chip.setCloseIconVisible(false);
            chip.setChipIconVisible(false);
            chip.setCheckedIconVisible(true);
            chip.setEnsureMinTouchTargetSize(true);
            chip.setTextSize(13f);
            chip.setChipStrokeWidth(dp(1.6f));
            chip.setAlpha(amount == 0 ? 0.6f : 1f);
            paintChip(chip, color);

            binding = true;
            chip.setChecked(selected.contains(cat));
            binding = false;

            chip.setOnCheckedChangeListener((v, checked) -> {
                if (binding) return;
                v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
                if (checked) selected.add(cat);
                else selected.remove(cat);
                renderBadge();
            });

            b.categoryGroup.addView(chip);
        }
    }

    /** Таңдалған күй БЕС белгімен: фон, мәтін, жиек, құсбелгі, көлеңке. */
    private void paintChip(Chip chip, int color) {
        int onColor = ColorUtils.calculateLuminance(color) > 0.45
                ? 0xFF10131A : 0xFFFFFFFF;
        chip.setChipBackgroundColor(new ColorStateList(STATES,
                new int[]{color, Color.TRANSPARENT}));
        chip.setTextColor(new ColorStateList(STATES,
                new int[]{onColor, color}));
        chip.setChipStrokeColor(new ColorStateList(STATES,
                new int[]{color, Util.withAlpha(color, 110)}));
        chip.setCheckedIconTint(new ColorStateList(STATES,
                new int[]{onColor, color}));
        chip.setRippleColor(ColorStateList.valueOf(Util.withAlpha(color, 60)));
    }

    private void syncChips() {
        binding = true;
        for (int i = 0; i < b.categoryGroup.getChildCount(); i++) {
            Chip chip = (Chip) b.categoryGroup.getChildAt(i);
            chip.setChecked(selected.contains(String.valueOf(chip.getTag())));
        }
        binding = false;
        renderBadge();
    }

    private void renderBadge() {
        int n = selected.size();
        b.catBadge.setText(n == 0
                ? getString(R.string.flt_all)
                : getString(R.string.flt_selected, n));
        b.btnCatClear.setEnabled(n > 0);
    }

    // ==================================================================
    // Файл түрі — бір таңдау
    // ==================================================================

    private void buildTypes() {
        b.typeGroup.removeAllViews();
        b.typeGroup.setSingleSelection(true);
        b.typeGroup.setSelectionRequired(true);
        typeIds.clear();

        String[] types = {null, "pdf", "docx", "txt"};
        for (String t : types) {
            Chip chip = new Chip(requireContext());
            chip.setId(View.generateViewId());
            chip.setText(t == null ? getString(R.string.filter_any) : t.toUpperCase());
            chip.setCheckable(true);
            chip.setCloseIconVisible(false);
            chip.setChipIconVisible(false);
            chip.setCheckedIconVisible(true);
            chip.setEnsureMinTouchTargetSize(true);
            chip.setTextSize(13f);
            chip.setChipStrokeWidth(dp(1.6f));

            int accent = ContextCompat.getColor(requireContext(), AppConfig.colorRes("Computer Science"));
            paintChip(chip, accent);

            typeIds.put(chip.getId(), t);
            boolean sel = t == null ? selectedType == null
                    : t.equalsIgnoreCase(selectedType);
            binding = true;
            chip.setChecked(sel);
            binding = false;

            chip.setOnClickListener(v -> {
                v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
                selectedType = typeIds.get(v.getId());
                binding = true;
                for (int k = 0; k < b.typeGroup.getChildCount(); k++) {
                    Chip c = (Chip) b.typeGroup.getChildAt(k);
                    c.setChecked(c.getId() == v.getId());
                }
                binding = false;
            });

            b.typeGroup.addView(chip);
        }
    }

    // ==================================================================

    private String text(com.google.android.material.textfield.TextInputEditText e) {
        return e.getText() == null ? "" : e.getText().toString().trim();
    }

    private static int parse(String s) {
        try {
            return Integer.parseInt(s.trim());
        } catch (Exception e) {
            return 0;
        }
    }

    private float dp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                getResources().getDisplayMetrics());
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}