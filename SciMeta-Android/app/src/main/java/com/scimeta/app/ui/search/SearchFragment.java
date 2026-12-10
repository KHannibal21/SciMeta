//package com.scimeta.app.ui.search;
//
//import android.os.Bundle;
//import android.text.Editable;
//import android.text.TextWatcher;
//import android.view.LayoutInflater;
//import android.view.View;
//import android.view.ViewGroup;
//import android.view.inputmethod.EditorInfo;
//
//import androidx.annotation.NonNull;
//import androidx.annotation.Nullable;
//import androidx.fragment.app.Fragment;
//import androidx.lifecycle.ViewModelProvider;
//import androidx.recyclerview.widget.LinearLayoutManager;
//import androidx.recyclerview.widget.RecyclerView;
//
//import com.google.android.material.chip.Chip;
//import com.scimeta.app.R;
//import com.scimeta.app.core.util.Callback;
//import com.scimeta.app.core.util.Util;
//import com.scimeta.app.data.remote.dto.SearchResponseDto;
//import com.scimeta.app.databinding.FragmentSearchBinding;
//import com.scimeta.app.domain.model.Publication;
//import com.scimeta.app.ui.common.DetailSheet;
//import com.scimeta.app.ui.common.PublicationAdapter;
//import com.scimeta.app.ui.main.MainViewModel;
//
//import java.util.List;
//
///** Локальды іздеу + серверлік семантикалық іздеу. */
//public class SearchFragment extends Fragment implements PublicationAdapter.Listener {
//
//    private FragmentSearchBinding b;
//    private MainViewModel vm;
//    private PublicationAdapter adapter;
//
//    @Nullable
//    @Override
//    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
//                             @Nullable Bundle s) {
//        b = FragmentSearchBinding.inflate(i, c, false);
//        return b.getRoot();
//    }
//
//    @Override
//    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
//        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
//        b.header.headerEyebrow.setText(R.string.nav_search);
//        b.header.headerTitle.setText(R.string.sr_start_title);
//        b.header.headerSubtitle.setText(R.string.sr_start_body);
//
//        adapter = new PublicationAdapter(this);
//        b.list.setLayoutManager(new LinearLayoutManager(requireContext()));
//        b.list.setAdapter(adapter);
//
//        b.query.addTextChangedListener(new TextWatcher() {
//            @Override public void beforeTextChanged(CharSequence a, int x, int y, int z) { }
//            @Override public void onTextChanged(CharSequence a, int x, int y, int z) { }
//            @Override
//            public void afterTextChanged(Editable e) {
//                if (b == null) return;
//                String q = e.toString();
//                vm.setQuery(q);
//                b.btnClear.setVisibility(q.isEmpty() ? View.GONE : View.VISIBLE);
//                b.btnSemantic.setEnabled(q.trim().length() >= 2);
//            }
//        });
//
//        b.query.setOnEditorActionListener((v, actionId, event) -> {
//            if (actionId == EditorInfo.IME_ACTION_SEARCH) {
//                vm.repo.rememberQuery(b.query.getText().toString());
//                loadHistory();
//                return true;
//            }
//            return false;
//        });
//
//        b.btnClear.setOnClickListener(v -> b.query.setText(""));
//
//        b.btnSemantic.setOnClickListener(v -> {
//            String q = b.query.getText().toString().trim();
//            if (q.length() < 2) return;
//            b.semanticProgress.setVisibility(View.VISIBLE);
//            vm.semanticSearch(q, 15);
//            loadHistory();
//        });
//
//        b.query.setText(vm.currentQuery());
//        loadHistory();
//
//        vm.searchResults().observe(getViewLifecycleOwner(), list -> {
//            if (b == null) return;
//            String q = b.query.getText().toString().trim();
//            adapter.submitList(list);
//            b.resultCount.setText(q.isEmpty() ? "" : getString(R.string.sr_results, list.size()));
//            boolean showEmpty = !q.isEmpty() && list.isEmpty();
//            b.empty.emptyRoot.setVisibility(showEmpty ? View.VISIBLE : View.GONE);
//            b.empty.emptyTitle.setText(R.string.sr_empty_title);
//            b.empty.emptyBody.setText(R.string.sr_empty_body);
//            b.list.setVisibility(list.isEmpty() ? View.GONE : View.VISIBLE);
//        });
//
//        vm.remoteResults().observe(getViewLifecycleOwner(), this::renderSemantic);
//
//        vm.banner().observe(getViewLifecycleOwner(), msg -> {
//            if (b == null || msg == null || msg.isEmpty()) return;
//            b.semanticProgress.setVisibility(View.GONE);
//            Util.snack(requireActivity().findViewById(R.id.root),
//                    requireActivity().findViewById(R.id.bottom_nav), msg).show();
//            vm.consumeBanner();
//        });
//    }
//
//    /**
//     * Іздеу тарихы. ТҮЗЕТІЛГЕН:
//     *   • Callback енді функционалды интерфейс, бірақ қатені де өңдейміз
//     *   • фрагмент өшірілген болса — UI-ға тимейміз (b == null / !isAdded())
//     */
//    private void loadHistory() {
//        vm.repo.recentQueries(6, new Callback<List<String>>() {
//            @Override
//            public void onSuccess(List<String> queries) {
//                if (b == null || !isAdded()) return;
//                b.history.removeAllViews();
//                boolean empty = queries == null || queries.isEmpty();
//                b.history.setVisibility(empty ? View.GONE : View.VISIBLE);
//                if (empty) return;
//                for (String q : queries) {
//                    Chip chip = new Chip(requireContext());
//                    chip.setText(q);
//                    chip.setCloseIconVisible(true);
//                    chip.setOnClickListener(v -> {
//                        if (b != null) b.query.setText(q);
//                    });
//                    chip.setOnCloseIconClickListener(v -> {
//                        vm.repo.clearHistory();
//                        loadHistory();
//                    });
//                    b.history.addView(chip);
//                }
//            }
//
//            @Override
//            public void onError(String message) {
//                if (b == null || !isAdded()) return;
//                b.history.setVisibility(View.GONE);
//            }
//        });
//    }
//
//    private void renderSemantic(List<SearchResponseDto.Item> items) {
//        if (b == null || !isAdded()) return;
//        b.semanticProgress.setVisibility(View.GONE);
//        b.semanticBlock.removeAllViews();
//        boolean empty = items == null || items.isEmpty();
//        b.semanticCard.setVisibility(empty ? View.GONE : View.VISIBLE);
//        if (empty) return;
//
//        for (SearchResponseDto.Item item : items) {
//            Chip chip = new Chip(requireContext());
//            String title = item.title == null ? "#" + item.serverId : item.title;
//            if (title.length() > 46) title = title.substring(0, 46) + "…";
//            chip.setText(title + " · "
//                    + Util.percent(item.similarity == null ? 0 : item.similarity));
//            chip.setOnClickListener(v -> {
//                Publication local = findByServerId(item.serverId);
//                if (local != null) {
//                    DetailSheet.create(local.id).show(getChildFragmentManager(), "detail");
//                } else {
//                    vm.syncNow();
//                }
//            });
//            b.semanticBlock.addView(chip);
//        }
//    }
//
//    @Nullable
//    private Publication findByServerId(Integer serverId) {
//        if (serverId == null) return null;
//        for (Publication p : vm.repo.snapshot()) {
//            if (serverId.equals(p.serverId)) return p;
//        }
//        return null;
//    }
//
//    @Override
//    public void onOpen(Publication p) {
//        startActivity(com.scimeta.app.ui.detail.DetailActivity.intent(requireContext(), p.id));
//    }
//
//    @Override
//    public void onLongPress(Publication p) {
//        startActivity(com.scimeta.app.ui.detail.DetailActivity.intent(requireContext(), p.id));
//    }
//
//    @Override
//    public void onFavorite(Publication p) {
//        vm.repo.toggleFavorite(p.id);
//    }
//
//    @Override
//    public void onStartDrag(RecyclerView.ViewHolder vh) { }
//
//    @Override
//    public void onDestroyView() {
//        super.onDestroyView();
//        b = null;
//    }
//}