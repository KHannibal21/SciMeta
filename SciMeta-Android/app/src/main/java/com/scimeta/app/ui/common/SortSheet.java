package com.scimeta.app.ui.common;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.bottomsheet.BottomSheetDialogFragment;
import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.databinding.SheetSortBinding;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.LinkedHashMap;
import java.util.Map;

/** Тек сұрыптау режимі (сүзгілерсіз). */
public class SortSheet extends BottomSheetDialogFragment {

    private SheetSortBinding b;
    private MainViewModel vm;
    private MainViewModel.SortField picked;
    private final Map<Integer, MainViewModel.SortField> ids = new LinkedHashMap<>();

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = SheetSortBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
        picked = vm.currentSort();

        int[] labels = {
                R.string.sort_manual, R.string.sort_date, R.string.sort_title,
                R.string.sort_year, R.string.sort_category, R.string.sort_confidence
        };
        MainViewModel.SortField[] fields = {
                MainViewModel.SortField.MANUAL, MainViewModel.SortField.DATE,
                MainViewModel.SortField.TITLE, MainViewModel.SortField.YEAR,
                MainViewModel.SortField.CATEGORY, MainViewModel.SortField.CONFIDENCE
        };

        b.sortGroup.removeAllViews();
        ids.clear();
        for (int i = 0; i < fields.length; i++) {
            Chip chip = new Chip(requireContext());
            chip.setId(View.generateViewId());
            chip.setText(labels[i]);
            chip.setCheckable(true);
            chip.setChecked(fields[i] == picked);
            ids.put(chip.getId(), fields[i]);
            chip.setOnClickListener(v -> {
                picked = ids.get(v.getId());
                for (int k = 0; k < b.sortGroup.getChildCount(); k++) {
                    Chip c = (Chip) b.sortGroup.getChildAt(k);
                    c.setChecked(c.getId() == v.getId());
                }
                b.switchDesc.setEnabled(picked != MainViewModel.SortField.MANUAL);
            });
            b.sortGroup.addView(chip);
        }

        b.switchDesc.setChecked(vm.currentDesc());
        b.switchDesc.setEnabled(picked != MainViewModel.SortField.MANUAL);

        b.btnClose.setOnClickListener(v -> dismiss());
        b.btnApply.setOnClickListener(v -> {
            boolean desc = picked == MainViewModel.SortField.MANUAL
                    ? false : b.switchDesc.isChecked();
            vm.setSort(picked, desc);
            dismiss();
        });
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}