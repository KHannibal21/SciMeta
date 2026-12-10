package com.scimeta.app.ui.stats;

import android.content.res.ColorStateList;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.GridLayout;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.data.remote.dto.StatisticsDto;
import com.scimeta.app.databinding.FragmentStatsBinding;
import com.scimeta.app.databinding.ItemKpiBinding;
import com.scimeta.app.databinding.ItemLegendBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.main.MainViewModel;
import com.scimeta.app.ui.widget.BarChartView;
import com.scimeta.app.ui.widget.DonutChartView;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Атлас: локальды үлестірім + серверлік санақ. */
public class StatsFragment extends Fragment {

    private FragmentStatsBinding b;
    private MainViewModel vm;
    private boolean byCategory = true;
    private List<Publication> data = new ArrayList<>();

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c, @Nullable Bundle s) {
        b = FragmentStatsBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
        b.header.headerEyebrow.setText(R.string.nav_stats);
        b.header.headerTitle.setText(R.string.st_title);
        b.header.headerSubtitle.setText(R.string.st_subtitle);

        b.metricGroup.check(R.id.metric_category);
        b.metricGroup.addOnButtonCheckedListener((group, id, checked) -> {
            if (!checked) return;
            byCategory = id == R.id.metric_category;
            renderCharts(true);
        });
        b.switchLabels.setOnCheckedChangeListener((v, checked) -> {
            b.donut.setLabels(checked);
            b.bars.setLabels(checked);
        });
        b.btnReplay.setOnClickListener(v -> renderCharts(true));
        b.btnServerStats.setOnClickListener(v -> {
            b.serverStats.setText(R.string.st_loading);
            vm.loadRemoteStats();
        });

        int onSurface = com.google.android.material.color.MaterialColors.getColor(
                b.getRoot(), com.google.android.material.R.attr.colorOnSurface);
        int muted = com.google.android.material.color.MaterialColors.getColor(
                b.getRoot(), com.google.android.material.R.attr.colorOnSurfaceVariant);
        b.donut.setLabelColor(onSurface, muted);
        b.bars.setLabelColor(muted);

        vm.all().observe(getViewLifecycleOwner(), list -> {
            data = list;
            renderKpi();
            renderCharts(true);
            renderKeywords();
            b.statsEmpty.setVisibility(list.isEmpty() ? View.VISIBLE : View.GONE);
        });

        vm.remoteStats().observe(getViewLifecycleOwner(), this::renderServerStats);
        vm.loadRemoteStats();
    }

    private void renderServerStats(StatisticsDto dto) {
        if (b == null) return;
        if (dto == null) {
            b.serverStats.setText(R.string.st_server_unavailable);
            return;
        }
        b.serverStats.setText(getString(R.string.st_server_line,
                dto.totalPublications, dto.withEmbeddings, dto.feedbackCount, dto.recent30d));
    }

    private void renderKpi() {
        b.kpiGrid.removeAllViews();
        int favorites = 0;
        int refs = 0;
        double conf = 0;
        for (Publication p : data) {
            if (p.favorite) favorites++;
            refs += p.references.size();
            conf += p.confidence;
        }
        String avg = data.isEmpty() ? "—" : Util.percent(conf / data.size());
        addKpi(String.valueOf(data.size()), getString(R.string.st_total), R.color.sm_violet_500);
        addKpi(String.valueOf(favorites), getString(R.string.st_favorites), R.color.sm_amber_500);
        addKpi(avg, getString(R.string.st_conf), R.color.sm_lime_500);
        addKpi(String.valueOf(refs), getString(R.string.st_refs), R.color.sm_blue_600);
    }

    private void addKpi(String value, String label, int colorRes) {
        ItemKpiBinding k = ItemKpiBinding.inflate(getLayoutInflater(), b.kpiGrid, false);
        k.kpiValue.setText(value);
        k.kpiLabel.setText(label);
        k.kpiAccent.setBackgroundTintList(ColorStateList.valueOf(
                ContextCompat.getColor(requireContext(), colorRes)));
        GridLayout.LayoutParams lp = new GridLayout.LayoutParams();
        lp.width = 0;
        lp.columnSpec = GridLayout.spec(GridLayout.UNDEFINED, 1f);
        lp.setMargins(8, 8, 8, 8);
        k.getRoot().setLayoutParams(lp);
        b.kpiGrid.addView(k.getRoot());
    }

    private void renderCharts(boolean animate) {
        b.chartTitle.setText(byCategory ? R.string.st_by_category : R.string.st_by_year);
        b.donut.setVisibility(byCategory ? View.VISIBLE : View.GONE);
        b.bars.setVisibility(byCategory ? View.GONE : View.VISIBLE);
        b.legend.removeAllViews();

        if (byCategory) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            for (Publication p : data) {
                Integer n = counts.get(p.category);
                counts.put(p.category, n == null ? 1 : n + 1);
            }
            List<Map.Entry<String, Integer>> sorted = new ArrayList<>(counts.entrySet());
            sorted.sort((a, c) -> Integer.compare(c.getValue(), a.getValue()));

            List<DonutChartView.Slice> slices = new ArrayList<>();
            for (Map.Entry<String, Integer> e : sorted) {
                int color = ContextCompat.getColor(requireContext(), AppConfig.colorRes(e.getKey()));
                slices.add(new DonutChartView.Slice(
                        getString(AppConfig.labelRes(e.getKey())), e.getValue(), color));
                addLegend(getString(AppConfig.labelRes(e.getKey())), String.valueOf(e.getValue()), color);
            }
            b.donut.setLabels(b.switchLabels.isChecked());
            b.donut.setData(slices, animate);
        } else {
            Map<Integer, Integer> counts = new TreeMap<>();
            for (Publication p : data) {
                int y = p.year == null ? 0 : p.year;
                Integer n = counts.get(y);
                counts.put(y, n == null ? 1 : n + 1);
            }
            int[] palette = {R.color.sm_violet_600, R.color.sm_blue_600, R.color.sm_sky_400,
                    R.color.sm_teal_500, R.color.sm_lime_500, R.color.sm_amber_500,
                    R.color.sm_magenta_500, R.color.sm_crimson_500};
            List<BarChartView.Bar> bars = new ArrayList<>();
            int i = 0;
            for (Map.Entry<Integer, Integer> e : counts.entrySet()) {
                int color = ContextCompat.getColor(requireContext(), palette[i % palette.length]);
                bars.add(new BarChartView.Bar(String.valueOf(e.getKey()), e.getValue(), color));
                addLegend(String.valueOf(e.getKey()), String.valueOf(e.getValue()), color);
                i++;
            }
            b.bars.setLabels(b.switchLabels.isChecked());
            b.bars.setData(bars, animate);
        }
    }

    private void addLegend(String label, String value, int color) {
        ItemLegendBinding row = ItemLegendBinding.inflate(getLayoutInflater(), b.legend, false);
        row.legendLabel.setText(label);
        row.legendValue.setText(value);
        row.legendSwatch.setBackgroundTintList(ColorStateList.valueOf(color));
        b.legend.addView(row.getRoot());
    }

    private void renderKeywords() {
        b.keywords.removeAllViews();
        Map<String, Integer> freq = new LinkedHashMap<>();
        for (Publication p : data) {
            for (String k : p.keywords) {
                Integer n = freq.get(k);
                freq.put(k, n == null ? 1 : n + 1);
            }
        }
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(freq.entrySet());
        sorted.sort((a, c) -> Integer.compare(c.getValue(), a.getValue()));
        int[] palette = {R.color.sm_violet_500, R.color.sm_blue_600, R.color.sm_lime_500,
                R.color.sm_amber_500, R.color.sm_magenta_500, R.color.sm_teal_500};
        for (int i = 0; i < Math.min(12, sorted.size()); i++) {
            Map.Entry<String, Integer> e = sorted.get(i);
            int color = ContextCompat.getColor(requireContext(), palette[i % palette.length]);
            Chip chip = new Chip(requireContext());
            chip.setText(e.getKey() + " · " + e.getValue());
            chip.setClickable(false);
            chip.setChipBackgroundColor(ColorStateList.valueOf(Util.withAlpha(color, 42)));
            chip.setTextColor(color);
            b.keywords.addView(chip);
        }
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}