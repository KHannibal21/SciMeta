package com.scimeta.app.ui.category;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;
import androidx.lifecycle.ViewModelProvider;

import com.scimeta.app.R;
import com.scimeta.app.core.util.Insets;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.data.CategoryStatsCalculator;
import com.scimeta.app.databinding.ActivityCategoryBrowserBinding;
import com.scimeta.app.domain.model.CategoryStat;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.List;

/**
 * Категориялар тізімі — ListView + жеке Adapter (талап 9).
 * Insets: toolbar → TOP+HORIZONTAL, btn_clear → BOTTOM+HORIZONTAL,
 *         list → тек HORIZONTAL (тігінен шетке тимейді).
 */
public class CategoryBrowserActivity extends AppCompatActivity {

    public static final String EXTRA_CATEGORY = "com.scimeta.app.extra.CATEGORY";
    public static final String EXTRA_PRESELECTED = "com.scimeta.app.extra.PRESELECTED";

    private static final String K_SCROLL = "list_scroll";

    public static Intent intent(Context ctx, @Nullable String preselected) {
        Intent i = new Intent(ctx, CategoryBrowserActivity.class);
        i.putExtra(EXTRA_PRESELECTED, preselected);
        return i;
    }

    private ActivityCategoryBrowserBinding b;
    private MainViewModel vm;
    private CategoryListAdapter adapter;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivityCategoryBrowserBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());

        setSupportActionBar(b.toolbar);
        if (getSupportActionBar() != null) {
            getSupportActionBar().setDisplayHomeAsUpEnabled(true);
            getSupportActionBar().setTitle(R.string.categories_title);
        }
        b.toolbar.setNavigationOnClickListener(v -> finish());

        Insets.apply(b.toolbar, Insets.TOOLBAR);
        Insets.apply(b.btnClear, Insets.BOTTOM | Insets.HORIZONTAL);
        Insets.horizontal(b.list);
        Insets.horizontal(b.summary);
        b.list.setClipToPadding(false);

        vm = new ViewModelProvider(this).get(MainViewModel.class);
        adapter = new CategoryListAdapter(this);
        b.list.setAdapter(adapter);
        b.list.setEmptyView(b.empty);

        b.list.setOnItemClickListener((parent, view, position, id) -> {
            CategoryStat stat = adapter.getItem(position);
            Intent result = new Intent();
            result.putExtra(EXTRA_CATEGORY, stat.category);
            setResult(RESULT_OK, result);
            LifecycleLogger.log(this, "category selected", stat.category);
            finish();
        });

        b.btnClear.setOnClickListener(v -> {
            setResult(RESULT_OK, new Intent());
            finish();
        });

        vm.all().observe(this, publications -> {
            List<CategoryStat> stats = CategoryStatsCalculator.compute(publications);
            adapter.submit(stats);
            b.summary.setText(getString(R.string.categories_summary_fmt,
                    stats.size(), publications.size(),
                    CategoryStatsCalculator.uniqueAuthors(publications).size()));
            if (savedInstanceState != null) {
                b.list.setSelection(savedInstanceState.getInt(K_SCROLL, 0));
            }
        });
    }

    @Override
    protected void onSaveInstanceState(@NonNull Bundle outState) {
        super.onSaveInstanceState(outState);
        if (b != null) outState.putInt(K_SCROLL, b.list.getFirstVisiblePosition());
        LifecycleLogger.log(this, "onSaveInstanceState");
    }

    @Override
    protected void onStart() {
        super.onStart();
        LifecycleLogger.log(this, "onStart");
    }

    @Override
    protected void onResume() {
        super.onResume();
        LifecycleLogger.log(this, "onResume");
    }

    @Override
    protected void onPause() {
        super.onPause();
        LifecycleLogger.log(this, "onPause");
    }

    @Override
    protected void onStop() {
        super.onStop();
        LifecycleLogger.log(this, "onStop");
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        LifecycleLogger.log(this, "onDestroy");
        b = null;
    }

    @Override
    protected void attachBaseContext(android.content.Context newBase) {
        super.attachBaseContext(LanguageManager.wrap(newBase));
    }
}