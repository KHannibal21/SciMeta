package com.scimeta.app.ui.detail;

import android.content.Intent;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;
import androidx.fragment.app.FragmentManager;
import androidx.fragment.app.FragmentTransaction;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.tabs.TabLayoutMediator;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.DeviceProfile;
import com.scimeta.app.core.util.ExternalIntents;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.FragmentDetailBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.edit.EditPublicationActivity;

import java.util.Locale;

/**
 * Қайта қолданылатын деталь фрагменті (талап 11, 12, 13).
 *
 * Телефон: DetailActivity ішінде толық экран.
 * Планшет: PublicationsFragment-тің оң жақ панелінде.
 *
 * Вложенные фрагменттер (Notes / References) childFragmentManager арқылы
 * add() / replace() / remove() / addToBackStack() әдістерімен басқарылады.
 */
public class DetailFragment extends Fragment {

    public static final String ARG_ID = "publication_id";
    private static final String TAG_NOTES = "nested_notes";
    private static final String TAG_REFS = "nested_references";

    public static DetailFragment create(String id) {
        DetailFragment f = new DetailFragment();
        Bundle args = new Bundle();
        args.putString(ARG_ID, id);
        f.setArguments(args);
        return f;
    }

    private FragmentDetailBinding b;
    private DetailViewModel vm;
    private String publicationId;
    private boolean twoPane;
    private OnBackPressedCallback backCallback;
    private ActivityResultLauncher<Intent> editLauncher;
    private TabLayoutMediator tabMediator;

    // ------------------------------------------------------------------
    // Lifecycle
    // ------------------------------------------------------------------

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");

        twoPane = DeviceProfile.isTwoPane(requireContext());
        publicationId = getArguments() != null
                ? getArguments().getString(ARG_ID) : null;

        // Scope — осы фрагмент (Activity ЕМЕС)
        vm = new ViewModelProvider(this).get(DetailViewModel.class);
        vm.setId(publicationId);

        editLauncher = registerForActivityResult(
                new ActivityResultContracts.StartActivityForResult(), result -> {
                    LifecycleLogger.log(this, "edit result",
                            String.valueOf(result.getResultCode()));
                });
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentDetailBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        LifecycleLogger.log(this, "onViewCreated");

        setupToolbar();
        setupPager();
        setupNestedContainer();
        setupBackHandling();
        observeViewModel();
    }

    private void setupToolbar() {
        b.detailToolbar.setTitle("");
        if (twoPane) {
            b.detailToolbar.setNavigationIcon(R.drawable.ic_close);
            b.detailToolbar.setNavigationContentDescription(R.string.detail_close);
            b.detailToolbar.setNavigationOnClickListener(v -> closeSelf());
        } else {
            b.detailToolbar.setNavigationIcon(R.drawable.ic_arrow_back);
            b.detailToolbar.setNavigationContentDescription(R.string.detail_back);
            b.detailToolbar.setNavigationOnClickListener(v -> {
                if (!closeNested()) requireActivity().finish();
            });
        }

        Menu menu = b.detailToolbar.getMenu();
        MenuItem full = menu.findItem(R.id.action_open_full);
        if (full != null) full.setVisible(twoPane);

        b.detailToolbar.setOnMenuItemClickListener(this::onMenuClick);
    }

    private void setupPager() {
        b.detailPager.setAdapter(new DetailPagerAdapter(this, publicationId));
        b.detailPager.setOffscreenPageLimit(1);

        tabMediator = new TabLayoutMediator(b.detailTabs, b.detailPager,
                (tab, position) -> {
                    switch (position) {
                        case 0: tab.setText(R.string.detail_tab_overview); break;
                        case 1: tab.setText(R.string.detail_tab_structure); break;
                        default: tab.setText(R.string.detail_tab_document); break;
                    }
                });
        tabMediator.attach();
    }

    private void setupNestedContainer() {
        getChildFragmentManager().addOnBackStackChangedListener(() -> {
            if (b == null) return;
            boolean has = getChildFragmentManager()
                    .findFragmentById(R.id.nested_container) != null;
            b.nestedContainer.setVisibility(has ? View.VISIBLE : View.GONE);
            if (backCallback != null) backCallback.setEnabled(has);
        });
    }

    private void setupBackHandling() {
        backCallback = new OnBackPressedCallback(false) {
            @Override
            public void handleOnBackPressed() {
                if (!closeNested() && twoPane) closeSelf();
            }
        };
        requireActivity().getOnBackPressedDispatcher()
                .addCallback(getViewLifecycleOwner(), backCallback);
    }

    private void observeViewModel() {
        vm.publication().observe(getViewLifecycleOwner(), p -> {
            if (b == null) return;
            if (p == null) {
                DetailHost host = resolveHost();
                if (host != null) host.onDetailMissing();
                return;
            }
            render(p);
        });

        vm.busy().observe(getViewLifecycleOwner(), busy -> {
            if (b != null) {
                b.detailProgress.setVisibility(
                        Boolean.TRUE.equals(busy) ? View.VISIBLE : View.GONE);
            }
        });

        vm.message().observe(getViewLifecycleOwner(), msg -> {
            if (b == null || msg == null || msg.isEmpty()) return;
            Util.snack(b.getRoot(), null, msg).show();
            vm.consumeMessage();
        });

        vm.deleted().observe(getViewLifecycleOwner(), isDeleted -> {
            if (Boolean.TRUE.equals(isDeleted)) {
                DetailHost host = resolveHost();
                if (host != null) host.onDetailClosed();
            }
        });
    }

    private void render(Publication p) {
        int color = requireContext().getColor(AppConfig.colorRes(p.category));
        b.categoryLabel.setText(AppConfig.labelRes(p.category));
        b.categoryLabel.setTextColor(color);
        b.correctedBadge.setVisibility(p.userCorrected ? View.VISIBLE : View.GONE);
        b.title.setText(p.title);
        b.metaLine.setText(buildMetaLine(p));

        Menu menu = b.detailToolbar.getMenu();
        MenuItem fav = menu.findItem(R.id.action_favorite);
        if (fav != null) {
            fav.setIcon(p.favorite ? R.drawable.ic_star_filled : R.drawable.ic_star);
        }
        MenuItem doi = menu.findItem(R.id.action_open_doi);
        if (doi != null) {
            boolean hasDoi = p.doi != null && !p.doi.trim().isEmpty();
            doi.setTitle(hasDoi ? R.string.action_open_doi : R.string.action_open_scholar);
        }
        MenuItem re = menu.findItem(R.id.action_reanalyze);
        if (re != null) re.setEnabled(p.serverId != null);
    }

    private String buildMetaLine(Publication p) {
        StringBuilder sb = new StringBuilder();
        if (p.year != null) sb.append(p.year);
        if (p.language != null) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(p.language.toUpperCase(Locale.ROOT));
        }
        if (p.fileType != null) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(p.fileType.toUpperCase(Locale.ROOT));
        }
        if (p.pageCount > 0) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(getString(R.string.up_pages, p.pageCount));
        }
        if (p.fileSizeBytes > 0) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(getString(R.string.up_size, Util.kb(p.fileSizeBytes)));
        }
        return sb.toString();
    }

    // ------------------------------------------------------------------
    // Menu
    // ------------------------------------------------------------------

    private boolean onMenuClick(MenuItem item) {
        Publication p = vm.current();
        if (p == null) return false;

        int id = item.getItemId();
        if (id == R.id.action_favorite) {
            vm.toggleFavorite();
            return true;
        }
        if (id == R.id.action_notes) {
            openNotes();
            return true;
        }
        if (id == R.id.action_references) {
            openReferences();
            return true;
        }
        if (id == R.id.action_edit) {
            editLauncher.launch(EditPublicationActivity.intent(requireContext(), p.id));
            return true;
        }
        if (id == R.id.action_open_doi) {
            if (!ExternalIntents.openDoi(requireContext(), p.doi)) {
                ExternalIntents.openScholar(requireContext(), p.title);
            }
            return true;
        }
        if (id == R.id.action_share) {
            ExternalIntents.shareText(requireContext(), p.title,
                    ExternalIntents.buildPlainCitation(p));
            return true;
        }
        if (id == R.id.action_export_bibtex) {
            if (!ExternalIntents.shareBibtexFile(requireContext(), p)) {
                Util.snack(b.getRoot(), null, getString(R.string.se_export_fail)).show();
            }
            return true;
        }
        if (id == R.id.action_email) {
            ExternalIntents.sendEmail(requireContext(), p.title,
                    ExternalIntents.buildPlainCitation(p));
            return true;
        }
        if (id == R.id.action_reanalyze) {
            vm.reanalyze();
            return true;
        }
        if (id == R.id.action_open_full) {
            DetailHost host = resolveHost();
            if (host != null) host.onOpenFullScreen(p.id);
            return true;
        }
        if (id == R.id.action_delete) {
            confirmDelete();
            return true;
        }
        return false;
    }

    private void confirmDelete() {
        new MaterialAlertDialogBuilder(requireContext())
                .setTitle(R.string.detail_delete_title)
                .setMessage(R.string.detail_delete_body)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.action_delete, (d, w) -> vm.delete())
                .show();
    }

    // ------------------------------------------------------------------
    // Вложенные фрагменты: add / replace / remove / addToBackStack
    // ------------------------------------------------------------------

    /** Notes — add() + addToBackStack(). */
    public void openNotes() {
        showNested(NotesFragment.create(publicationId), TAG_NOTES, false);
    }

    /** References — replace() + addToBackStack() (егер басқа вложенный ашық болса). */
    public void openReferences() {
        showNested(ReferencesFragment.create(publicationId), TAG_REFS, true);
    }

    private void showNested(Fragment fragment, String tag, boolean preferReplace) {
        FragmentManager fm = getChildFragmentManager();
        boolean occupied = fm.findFragmentById(R.id.nested_container) != null;

        FragmentTransaction tx = fm.beginTransaction()
                .setReorderingAllowed(true);

        if (occupied && preferReplace) {
            tx.replace(R.id.nested_container, fragment, tag);
        } else {
            if (occupied) tx.hide(fm.findFragmentById(R.id.nested_container));
            tx.add(R.id.nested_container, fragment, tag);
        }
        tx.addToBackStack(tag);
        tx.commit();

        b.nestedContainer.setVisibility(View.VISIBLE);
        backCallback.setEnabled(true);
        LifecycleLogger.log(this, "nested opened", tag);
    }

    /**
     * Вложенный фрагментті жабу.
     * Back stack бар болса — popBackStack(), әйтпесе тікелей remove().
     * @return true егер жабылды
     */
    public boolean closeNested() {
        FragmentManager fm = getChildFragmentManager();
        if (fm.getBackStackEntryCount() > 0) {
            fm.popBackStack();
            return true;
        }
        Fragment current = fm.findFragmentById(R.id.nested_container);
        if (current != null) {
            fm.beginTransaction().remove(current).commit();
            b.nestedContainer.setVisibility(View.GONE);
            backCallback.setEnabled(false);
            return true;
        }
        return false;
    }

    private void closeSelf() {
        DetailHost host = resolveHost();
        if (host != null) host.onDetailClosed();
        else requireActivity().finish();
    }

    @Nullable
    private DetailHost resolveHost() {
        Fragment parent = getParentFragment();
        if (parent instanceof DetailHost) return (DetailHost) parent;
        if (getActivity() instanceof DetailHost) return (DetailHost) getActivity();
        return null;
    }

    // ------------------------------------------------------------------
    // Teardown
    // ------------------------------------------------------------------

    @Override
    public void onDestroyView() {
        LifecycleLogger.log(this, "onDestroyView");
        if (tabMediator != null) {
            tabMediator.detach();
            tabMediator = null;
        }
        backCallback = null;
        b = null;
        super.onDestroyView();
    }
}