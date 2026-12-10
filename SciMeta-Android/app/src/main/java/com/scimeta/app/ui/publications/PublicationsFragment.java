package com.scimeta.app.ui.publications;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.fragment.app.FragmentManager;
import androidx.fragment.app.FragmentTransaction;
import androidx.lifecycle.ViewModelProvider;
import androidx.recyclerview.widget.GridLayoutManager;
import androidx.recyclerview.widget.ItemTouchHelper;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.DeviceProfile;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.data.SyncState;
import com.scimeta.app.data.remote.dto.SearchResponseDto;
import com.scimeta.app.databinding.FragmentPublicationsBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.category.CategoryBrowserActivity;
import com.scimeta.app.ui.common.DetailSheet;
import com.scimeta.app.ui.common.FilterSheet;
import com.scimeta.app.ui.common.PublicationAdapter;
import com.scimeta.app.ui.common.SortSheet;
import com.scimeta.app.ui.detail.DetailActivity;
import com.scimeta.app.ui.detail.DetailFragment;
import com.scimeta.app.ui.detail.DetailHost;
import com.scimeta.app.ui.main.MainViewModel;

import java.util.ArrayList;
import java.util.List;

/**
 * Кітапхана (Master).
 *
 * ТҮЗЕТУ (көп таңдау):
 *   • категория браузерінің нәтижесі ТАҢДАУҒА ҚОСЫЛАДЫ, бәрін жоймайды
 *   • санауыш БАРЛЫҚ таңдалған санатты көрсетеді (немесе «N санат»)
 *   • сүзгі батырмасы белсенді күйде көрінеді (фон + мөлдірлік)
 */
public class PublicationsFragment extends Fragment
        implements PublicationAdapter.Listener, DetailHost {

    private static final String TAG_PANE = "detail_pane_fragment";
    private static final String K_SCROLL = "list_scroll";

    private FragmentPublicationsBinding b;
    private MainViewModel vm;
    private PublicationAdapter adapter;
    private ItemTouchHelper touchHelper;
    private ActivityResultLauncher<Intent> categoryLauncher;

    private boolean twoPane;
    private OnBackPressedCallback paneBackCallback;
    private int pendingScroll;
    private boolean uiBinding;

    // ==================================================================
    // Lifecycle
    // ==================================================================

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        twoPane = DeviceProfile.isTwoPane(requireContext());
        if (savedInstanceState != null) {
            pendingScroll = savedInstanceState.getInt(K_SCROLL, 0);
        }

        categoryLauncher = registerForActivityResult(
                new ActivityResultContracts.StartActivityForResult(), result -> {
                    if (result.getResultCode() != android.app.Activity.RESULT_OK) return;
                    Intent data = result.getData();
                    String category = data == null ? null
                            : data.getStringExtra(CategoryBrowserActivity.EXTRA_CATEGORY);
                    if (category == null || category.trim().isEmpty()) return;

                    // ТҮЗЕТУ: clear() ЖОҚ — таңдауға қосылады
                    MainViewModel.Filter filter = vm.currentFilter();
                    if (filter.categories.contains(category)) {
                        Util.snack(requireActivity().findViewById(R.id.root),
                                requireActivity().findViewById(R.id.bottom_nav),
                                getString(R.string.lib_category_already)).show();
                        return;
                    }
                    filter.categories.add(category);
                    vm.setFilter(filter);

                    Util.snack(requireActivity().findViewById(R.id.root),
                                    requireActivity().findViewById(R.id.bottom_nav),
                                    getString(R.string.lib_categories_n, filter.categories.size()))
                            .setAction(R.string.flt_reset_all, v -> {
                                MainViewModel.Filter reset = vm.currentFilter();
                                reset.categories.clear();
                                vm.setFilter(reset);
                            })
                            .show();
                });
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container,
                             @Nullable Bundle savedInstanceState) {
        b = FragmentPublicationsBinding.inflate(inflater, container, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        LifecycleLogger.log(this, "onViewCreated", twoPane ? "two-pane" : "single-pane");
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);

        b.header.headerEyebrow.setText(R.string.app_name);
        b.header.headerTitle.setText(R.string.lib_title);
        b.header.headerSubtitle.setText(R.string.lib_subtitle);

        adapter = new PublicationAdapter(this);
        b.list.setAdapter(adapter);
        b.list.setHasFixedSize(false);

        setupDrag();
        setupSearch();
        setupButtons();
        setupPaneBack();
        observe();

        applyViewMode(vm.currentViewMode());
        renderFavoritesButton(vm.currentFilter());
        renderFilterButton(vm.currentFilter());

        if (pendingScroll > 0) {
            b.list.post(() -> {
                if (b != null) b.list.scrollToPosition(pendingScroll);
            });
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        LifecycleLogger.log(this, "onResume");
        if (vm != null) {
            vm.repo.refreshFromDisk();
            if (b != null) syncManualHint();
        }
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle outState) {
        super.onSaveInstanceState(outState);
        if (b != null && b.list.getLayoutManager() instanceof LinearLayoutManager) {
            outState.putInt(K_SCROLL,
                    ((LinearLayoutManager) b.list.getLayoutManager())
                            .findFirstVisibleItemPosition());
        }
    }

    @Override
    public void onDestroyView() {
        LifecycleLogger.log(this, "onDestroyView");
        paneBackCallback = null;
        b = null;
        super.onDestroyView();
    }

    // ==================================================================
    // Setup
    // ==================================================================

    private void setupDrag() {
        touchHelper = new ItemTouchHelper(new ItemTouchHelper.SimpleCallback(
                ItemTouchHelper.UP | ItemTouchHelper.DOWN, 0) {

            @Override
            public boolean isLongPressDragEnabled() {
                return false;
            }

            @Override
            public boolean canDropOver(@NonNull RecyclerView rv,
                                       @NonNull RecyclerView.ViewHolder current,
                                       @NonNull RecyclerView.ViewHolder target) {
                return !adapter.isGrid();
            }

            @Override
            public boolean onMove(@NonNull RecyclerView rv,
                                  @NonNull RecyclerView.ViewHolder from,
                                  @NonNull RecyclerView.ViewHolder to) {
                int a = from.getBindingAdapterPosition();
                int c = to.getBindingAdapterPosition();
                if (a == RecyclerView.NO_POSITION || c == RecyclerView.NO_POSITION) {
                    return false;
                }
                Publication pa = adapter.getCurrentList().get(a);
                Publication pc = adapter.getCurrentList().get(c);
                vm.repo.reorder(pa.id, pc.id);
                adapter.notifyItemMoved(a, c);
                return true;
            }

            @Override
            public void onSwiped(@NonNull RecyclerView.ViewHolder viewHolder, int direction) {
            }
        });
        touchHelper.attachToRecyclerView(b.list);
    }

    private void setupSearch() {
        uiBinding = true;
        b.query.setText(vm.currentQuery());
        uiBinding = false;
        b.btnClearQuery.setVisibility(vm.currentQuery().isEmpty() ? View.GONE : View.VISIBLE);
        b.btnSemantic.setEnabled(vm.currentQuery().trim().length() >= 2);

        b.query.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int c, int d) { }
            @Override public void onTextChanged(CharSequence s, int a, int c, int d) { }

            @Override
            public void afterTextChanged(Editable editable) {
                if (b == null || uiBinding) return;
                String value = editable.toString();
                vm.setQuery(value);
                b.btnClearQuery.setVisibility(value.isEmpty() ? View.GONE : View.VISIBLE);
                b.btnSemantic.setEnabled(value.trim().length() >= 2);
                if (value.trim().length() < 2) vm.clearSemantic();
            }
        });

        b.query.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEARCH) {
                vm.repo.rememberQuery(b.query.getText().toString());
                return true;
            }
            return false;
        });

        b.btnClearQuery.setOnClickListener(v -> {
            b.query.setText("");
            vm.clearSemantic();
        });

        b.btnSemantic.setOnClickListener(v -> {
            String value = b.query.getText().toString().trim();
            if (value.length() < 2) return;
            vm.repo.rememberQuery(value);
            vm.runSemanticSearch(value);
        });
    }

    private void setupButtons() {
        b.btnFavorites.setOnClickListener(v -> {
            boolean on = vm.toggleFavoritesOnly();
            Util.snack(requireActivity().findViewById(R.id.root),
                    requireActivity().findViewById(R.id.bottom_nav),
                    getString(on
                            ? R.string.toast_favorites_filter_on
                            : R.string.toast_favorites_filter_off)).show();
        });

        b.btnViewMode.setOnClickListener(v -> vm.toggleViewMode());

        b.btnSort.setOnClickListener(v ->
                new SortSheet().show(getChildFragmentManager(), "sort"));

        b.btnFilter.setOnClickListener(v ->
                new FilterSheet().show(getChildFragmentManager(), "filter"));

        // Ұзақ басу → категориялар тізімі (таңдауға ҚОСАДЫ)
        b.btnFilter.setOnLongClickListener(v -> {
            MainViewModel.Filter filter = vm.currentFilter();
            String preselected = filter.categories.isEmpty()
                    ? null : filter.categories.iterator().next();
            categoryLauncher.launch(
                    CategoryBrowserActivity.intent(requireContext(), preselected));
            return true;
        });

        b.btnDeleteSel.setOnClickListener(v -> deleteSelection());

        b.btnSync.setOnClickListener(v -> {
            b.syncBar.setVisibility(View.VISIBLE);
            vm.syncNow();
        });
    }

    private void setupPaneBack() {
        paneBackCallback = new OnBackPressedCallback(false) {
            @Override
            public void handleOnBackPressed() {
                vm.select(null);
            }
        };
        requireActivity().getOnBackPressedDispatcher()
                .addCallback(getViewLifecycleOwner(), paneBackCallback);
    }

    private void observe() {
        vm.visible().observe(getViewLifecycleOwner(), list -> {
            if (b == null) return;
            adapter.submitList(list);
            boolean empty = list.isEmpty();
            b.empty.emptyRoot.setVisibility(empty ? View.VISIBLE : View.GONE);
            b.list.setVisibility(empty ? View.GONE : View.VISIBLE);
            if (empty) renderEmptyState();
            updateCount(list.size());
            syncManualHint();
        });

        vm.selection().observe(getViewLifecycleOwner(), selection -> {
            if (b == null) return;
            adapter.setSelected(selection);
            boolean active = !selection.isEmpty();
            b.btnDeleteSel.setVisibility(active ? View.VISIBLE : View.GONE);
            List<Publication> current = vm.visible().getValue();
            updateCount(active ? -selection.size() : (current == null ? 0 : current.size()));
        });

        vm.filterState().observe(getViewLifecycleOwner(), filter -> {
            if (b == null) return;
            renderFavoritesButton(filter);
            renderFilterButton(filter);
            List<Publication> current = vm.visible().getValue();
            updateCount(current == null ? 0 : current.size());
            if (current != null && current.isEmpty()) renderEmptyState();
        });

        vm.viewMode().observe(getViewLifecycleOwner(), this::applyViewMode);
        vm.syncState().observe(getViewLifecycleOwner(), this::renderSync);
        vm.semanticResults().observe(getViewLifecycleOwner(), this::renderSemantic);

        vm.banner().observe(getViewLifecycleOwner(), message -> {
            if (b == null || message == null || message.isEmpty()) return;
            Util.snack(requireActivity().findViewById(R.id.root),
                    requireActivity().findViewById(R.id.bottom_nav), message).show();
            vm.consumeBanner();
        });

        vm.selected().observe(getViewLifecycleOwner(), id -> {
            if (b == null) return;
            adapter.setActiveId(twoPane ? id : null);
            if (!twoPane) return;
            if (id == null) removePaneFragment();
            else showDetailPane(id);
        });
    }

    // ==================================================================
    // UI rendering
    // ==================================================================

    private void renderEmptyState() {
        MainViewModel.Filter filter = vm.currentFilter();
        boolean searching = !vm.currentQuery().trim().isEmpty() || filter.activeCount() > 0;
        if (searching && filter.favoritesOnly && filter.activeCount() == 1) {
            b.empty.emptyTitle.setText(R.string.lib_empty_favorites_title);
            b.empty.emptyBody.setText(R.string.lib_empty_favorites_body);
        } else if (searching) {
            b.empty.emptyTitle.setText(R.string.lib_empty_query_title);
            b.empty.emptyBody.setText(R.string.lib_empty_query_body);
        } else {
            b.empty.emptyTitle.setText(R.string.lib_empty_lib_title);
            b.empty.emptyBody.setText(R.string.lib_empty_lib_body);
        }
    }

    private void renderFavoritesButton(MainViewModel.Filter filter) {
        boolean on = filter != null && filter.favoritesOnly;
        int amber = ContextCompat.getColor(requireContext(), R.color.sm_amber_500);
        int muted = ContextCompat.getColor(requireContext(), R.color.sm_slate_400);

        b.btnFavorites.setIconResource(on ? R.drawable.ic_star_filled : R.drawable.ic_star);
        b.btnFavorites.setIconTint(ColorStateList.valueOf(on ? amber : muted));
        b.btnFavorites.setBackgroundTintList(ColorStateList.valueOf(
                on ? Util.withAlpha(amber, 42) : Color.TRANSPARENT));
        b.btnFavorites.setContentDescription(getString(
                on ? R.string.lib_favorites_off : R.string.lib_favorites_on));
    }

    /** Сүзгі белсенді ме — батырманың өзінен көрінуі керек. */
    private void renderFilterButton(MainViewModel.Filter filter) {
        if (b == null || filter == null) return;
        int count = filter.categories.size();
        boolean active = filter.activeCount() > 0;
        int accent = ContextCompat.getColor(requireContext(), R.color.flt_accent);

        b.btnFilter.setBackgroundTintList(ColorStateList.valueOf(
                active ? Util.withAlpha(accent, 42) : Color.TRANSPARENT));
        b.btnFilter.setAlpha(active ? 1f : 0.7f);
        b.btnFilter.setContentDescription(count > 0
                ? getString(R.string.lib_categories_n, count)
                : getString(R.string.flt_open));
    }

    private void applyViewMode(MainViewModel.ViewMode mode) {
        if (b == null) return;
        boolean grid = mode == MainViewModel.ViewMode.GRID;
        adapter.setGrid(grid);
        b.list.setLayoutManager(grid
                ? new GridLayoutManager(requireContext(), 2)
                : new LinearLayoutManager(requireContext()));
        b.btnViewMode.setIconResource(grid ? R.drawable.ic_list : R.drawable.ic_grid);
        b.btnViewMode.setContentDescription(getString(
                grid ? R.string.lib_view_list : R.string.lib_view_grid));
        syncManualHint();
    }

    private void syncManualHint() {
        if (b == null) return;
        boolean manual = vm.currentSort() == MainViewModel.SortField.MANUAL
                && vm.currentViewMode() == MainViewModel.ViewMode.LIST;
        adapter.setManualOrder(manual);
        b.dragHint.setVisibility(manual ? View.VISIBLE : View.GONE);
    }

    private String labelText(String category) {
        int res = AppConfig.labelRes(category);
        return res != 0 ? getString(res) : category;
    }

    private void updateCount(int value) {
        MainViewModel.Filter filter = vm.currentFilter();
        StringBuilder text = new StringBuilder();
        if (value < 0) {
            text.append(getString(R.string.lib_selected, -value));
        } else {
            text.append(getString(R.string.sr_results, value));
        }
        if (filter.favoritesOnly) text.append(" ★");

        // ТҮЗЕТУ: БАРЛЫҚ таңдалған санат көрсетіледі
        int count = filter.categories.size();
        if (count == 1) {
            text.append(" · ").append(labelText(filter.categories.iterator().next()));
        } else if (count == 2) {
            List<String> names = new ArrayList<>(2);
            for (String c : filter.categories) names.add(labelText(c));
            text.append(" · ").append(names.get(0)).append(", ").append(names.get(1));
        } else if (count > 2) {
            text.append(" · ").append(getString(R.string.lib_categories_n, count));
        }
        b.countBadge.setText(text.toString());
    }

    private void renderSync(SyncState state) {
        if (b == null) return;
        boolean running = state != null && state.phase == SyncState.Phase.RUNNING;
        b.syncBar.setVisibility(running ? View.VISIBLE : View.GONE);
        b.btnSync.setEnabled(!running);
    }

    private void renderSemantic(List<SearchResponseDto.Item> items) {
        if (b == null) return;
        b.semanticChips.removeAllViews();
        boolean empty = items == null || items.isEmpty();
        b.semanticCard.setVisibility(empty ? View.GONE : View.VISIBLE);
        if (empty) return;

        for (SearchResponseDto.Item item : items) {
            Chip chip = new Chip(requireContext());
            String title = item.title == null ? "#" + item.serverId : item.title;
            if (title.length() > 40) title = title.substring(0, 40) + "…";
            chip.setText(title + " · "
                    + Util.percent(item.similarity == null ? 0 : item.similarity));
            chip.setOnClickListener(v -> {
                Publication local = findByServerId(item.serverId);
                if (local == null) {
                    vm.syncNow();
                } else if (twoPane) {
                    vm.select(local.id);
                } else {
                    DetailSheet.create(local.id).show(getChildFragmentManager(), "detail");
                }
            });
            b.semanticChips.addView(chip);
        }
    }

    @Nullable
    private Publication findByServerId(Integer serverId) {
        if (serverId == null) return null;
        for (Publication p : vm.repo.snapshot()) {
            if (serverId.equals(p.serverId)) return p;
        }
        return null;
    }

    // ==================================================================
    // Master–Detail
    // ==================================================================

    private void showDetailPane(String id) {
        if (b == null || b.detailPane == null) return;
        FragmentManager fm = getChildFragmentManager();
        Fragment existing = fm.findFragmentById(R.id.detail_pane);

        if (existing instanceof DetailFragment) {
            String currentId = existing.getArguments() != null
                    ? existing.getArguments().getString(DetailFragment.ARG_ID) : null;
            if (id.equals(currentId)) {
                if (b.placeholder != null) {
                    b.placeholder.placeholderRoot.setVisibility(View.GONE);
                }
                paneBackCallback.setEnabled(true);
                return;
            }
        }

        FragmentTransaction tx = fm.beginTransaction()
                .setReorderingAllowed(true)
                .replace(R.id.detail_pane, DetailFragment.create(id), TAG_PANE);
        if (existing == null) tx.addToBackStack(TAG_PANE);
        tx.commit();

        if (b.placeholder != null) {
            b.placeholder.placeholderRoot.setVisibility(View.GONE);
        }
        paneBackCallback.setEnabled(true);
    }

    private void removePaneFragment() {
        if (b == null || b.detailPane == null) return;
        FragmentManager fm = getChildFragmentManager();
        if (fm.getBackStackEntryCount() > 0) {
            fm.popBackStack(TAG_PANE, FragmentManager.POP_BACK_STACK_INCLUSIVE);
        }
        Fragment existing = fm.findFragmentById(R.id.detail_pane);
        if (existing != null) {
            fm.beginTransaction().remove(existing).commit();
        }
        if (b.placeholder != null) {
            b.placeholder.placeholderRoot.setVisibility(View.VISIBLE);
        }
        paneBackCallback.setEnabled(false);
        adapter.setActiveId(null);
    }

    @Override
    public void onDetailClosed() {
        vm.select(null);
    }

    @Override
    public void onDetailMissing() {
        vm.select(null);
    }

    @Override
    public void onOpenFullScreen(String publicationId) {
        startActivity(DetailActivity.intent(requireContext(), publicationId));
    }

    // ==================================================================
    // PublicationAdapter.Listener
    // ==================================================================

    @Override
    public void onOpen(Publication p) {
        if (twoPane) {
            vm.select(p.id);
        } else {
            startActivity(DetailActivity.intent(requireContext(), p.id));
        }
    }

    @Override
    public void onFavorite(Publication p) {
        vm.repo.toggleFavorite(p.id);
    }

    @Override
    public void onLongPress(Publication p) {
        vm.toggleSelection(p.id);
    }

    @Override
    public void onStartDrag(RecyclerView.ViewHolder viewHolder) {
        if (!adapter.isGrid()) touchHelper.startDrag(viewHolder);
    }

    // ==================================================================
    // Әрекеттер
    // ==================================================================

    private void deleteSelection() {
        List<Publication> removed = vm.takeSelected();
        if (removed.isEmpty()) return;
        List<String> ids = new ArrayList<>(removed.size());
        for (Publication p : removed) ids.add(p.id);
        vm.clearSelection();
        vm.repo.delete(ids);
        Util.snack(requireActivity().findViewById(R.id.root),
                        requireActivity().findViewById(R.id.bottom_nav),
                        getString(R.string.toast_deleted))
                .setAction(R.string.action_undo, v -> vm.repo.restore(removed))
                .show();
        vm.syncNow();
    }
}