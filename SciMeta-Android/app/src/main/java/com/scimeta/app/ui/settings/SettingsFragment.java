package com.scimeta.app.ui.settings;

import android.content.res.ColorStateList;
import android.net.Uri;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.appcompat.app.AppCompatDelegate;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.chip.Chip;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.textfield.TextInputEditText;
import com.google.android.material.textfield.TextInputLayout;
import com.scimeta.app.BuildConfig;
import com.scimeta.app.R;
import com.scimeta.app.core.auth.AuthSession;
import com.scimeta.app.core.net.EndpointResolver;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.theme.ThemeManager;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.data.AuthRepository;
import com.scimeta.app.data.SyncState;
import com.scimeta.app.data.remote.RetrofitClient;
import com.scimeta.app.data.remote.dto.HealthDto;
import com.scimeta.app.data.remote.dto.UserDto;
import com.scimeta.app.databinding.FragmentSettingsBinding;
import com.scimeta.app.ui.main.MainActivity;
import com.scimeta.app.ui.main.MainViewModel;
import com.scimeta.app.worker.SyncWorker;

import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Баптаулар.
 * Backend блогы: ТЕК байланыс күйі (адрес көрсетілмейді).
 *
 * Тіл ауыстыру: onLanguageChanged() вьюхты жояды, сондықтан ол
 * post() арқылы шақырылады — тыңдаушы диспетчері аяқталсын.
 */
public class SettingsFragment extends Fragment {

    private enum Link { CHECKING, CONNECTED, OFFLINE }

    private FragmentSettingsBinding b;
    private SettingsStore settings;
    private MainViewModel vm;
    private ActivityResultLauncher<String> exporter;
    private final Map<Integer, MainViewModel.SortField> sortIds = new LinkedHashMap<>();
    private boolean uiBinding;
    private boolean checking;

    @Override
    public void onCreate(@Nullable Bundle s) {
        super.onCreate(s);
        exporter = registerForActivityResult(
                new ActivityResultContracts.CreateDocument("application/json"), uri -> {
                    if (uri != null) writeExport(uri);
                });
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentSettingsBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        settings = new SettingsStore(requireContext());
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);

        b.header.headerEyebrow.setText(R.string.app_name);
        b.header.headerTitle.setText(R.string.se_title);
        b.header.headerSubtitle.setText(getString(R.string.se_version, BuildConfig.VERSION_NAME));
        b.version.setText(BuildConfig.APPLICATION_ID + " · " + BuildConfig.VERSION_NAME);

        renderAccount();
        b.btnLogout.setOnClickListener(v -> confirmLogout());
        b.btnChangePassword.setOnClickListener(v -> showPasswordDialog());
        b.btnChangeProfile.setOnClickListener(v -> showProfileDialog());

        syncThemeButtons();
        syncLanguageButtons();
        registerToggleListeners();
        buildSortChips();

        b.btnCheck.setOnClickListener(v -> checkConnection(true));

        b.switchAutoSync.setChecked(settings.isAutoSync());
        b.switchAutoSync.setOnCheckedChangeListener((v, checked) -> {
            settings.setAutoSync(checked);
            SyncWorker.schedulePeriodic(requireContext(), checked);
        });

        b.btnSyncNow.setOnClickListener(v -> {
            b.btnSyncNow.setEnabled(false);
            vm.syncNow();
        });

        b.btnExport.setOnClickListener(v -> exporter.launch("scimeta-library.json"));
        b.btnClear.setOnClickListener(v -> confirmClear());

        vm.syncState().observe(getViewLifecycleOwner(), this::renderSync);
        vm.pendingCount().observe(getViewLifecycleOwner(), this::renderPending);
        vm.banner().observe(getViewLifecycleOwner(), msg -> {
            if (b == null || msg == null || msg.isEmpty()) return;
            snack(msg);
            vm.consumeBanner();
        });

        renderPending(vm.pendingCount().getValue());
        renderSync(vm.syncState().getValue());
        renderLink(Link.CHECKING);
        checkConnection(false);
    }

    // ==================================================================
    // Байланыс күйі
    // ==================================================================

    private void renderLink(Link state) {
        if (b == null) return;
        int colorRes;
        int textRes;
        switch (state) {
            case CONNECTED:
                colorRes = R.color.sm_green_500;
                textRes = R.string.se_status_connected;
                break;
            case OFFLINE:
                colorRes = R.color.sm_crimson_500;
                textRes = R.string.se_status_offline;
                break;
            default:
                colorRes = R.color.sm_amber_500;
                textRes = R.string.se_status_checking;
                break;
        }
        int color = ContextCompat.getColor(requireContext(), colorRes);
        b.statusDot.setBackgroundTintList(ColorStateList.valueOf(color));
        b.connectionStatus.setText(textRes);
        b.connectionStatus.setTextColor(color);
    }

    private void checkConnection(boolean manual) {
        if (checking) return;
        checking = true;
        b.btnCheck.setEnabled(false);
        renderLink(Link.CHECKING);

        EndpointResolver.resolve(requireContext(), manual, new EndpointResolver.Listener() {
            @Override
            public void onResolved(String url) {
                if (b == null || !isAdded()) {
                    checking = false;
                    return;
                }
                RetrofitClient.invalidate();
                probeHealth(manual);
            }

            @Override
            public void onFailed() {
                if (b == null || !isAdded()) {
                    checking = false;
                    return;
                }
                checking = false;
                b.btnCheck.setEnabled(true);
                renderLink(Link.OFFLINE);
                if (manual) snack(getString(R.string.se_status_offline));
            }
        });
    }

    private void probeHealth(boolean manual) {
        vm.repo.health(new Callback<HealthDto>() {
            @Override
            public void onSuccess(HealthDto value) {
                if (b == null || !isAdded()) {
                    checking = false;
                    return;
                }
                checking = false;
                b.btnCheck.setEnabled(true);
                renderLink(Link.CONNECTED);
                if (manual) snack(getString(R.string.se_status_connected));
            }

            @Override
            public void onError(String message) {
                if (b == null || !isAdded()) {
                    checking = false;
                    return;
                }
                checking = false;
                b.btnCheck.setEnabled(true);
                renderLink(Link.OFFLINE);
                if (manual) snack(getString(R.string.se_status_offline));
            }
        });
    }

    // ==================================================================
    // Тема / тіл
    // ==================================================================

    private void syncThemeButtons() {
        uiBinding = true;
        int mode = settings.getThemeMode();
        int id = mode == AppCompatDelegate.MODE_NIGHT_NO ? R.id.theme_light
                : mode == AppCompatDelegate.MODE_NIGHT_YES ? R.id.theme_dark
                  : R.id.theme_system;
        b.themeGroup.check(id);
        uiBinding = false;
    }

    private void syncLanguageButtons() {
        uiBinding = true;
        String tag = settings.getLanguage();
        int id;
        if (tag == null || tag.isEmpty()) id = R.id.lang_system;
        else if ("ru".equals(tag)) id = R.id.lang_ru;
        else if ("kk".equals(tag)) id = R.id.lang_kk;
        else id = R.id.lang_en;
        b.langGroup.check(id);
        uiBinding = false;
    }

    private void registerToggleListeners() {
        b.themeGroup.addOnButtonCheckedListener((g, checkedId, checked) -> {
            if (uiBinding || !checked || !isAdded()) return;
            int newMode = checkedId == R.id.theme_light ? AppCompatDelegate.MODE_NIGHT_NO
                    : checkedId == R.id.theme_dark ? AppCompatDelegate.MODE_NIGHT_YES
                      : AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM;
            if (newMode == settings.getThemeMode()) return;
            ThemeManager.apply((AppCompatActivity) requireActivity(), newMode);
        });

        b.langGroup.addOnButtonCheckedListener((g, checkedId, checked) -> {
            if (uiBinding || !checked || !isAdded()) return;
            String newTag = checkedId == R.id.lang_ru ? "ru"
                    : checkedId == R.id.lang_kk ? "kk"
                      : checkedId == R.id.lang_en ? "en"
                        : "";
            if (newTag.equals(settings.getLanguage())) return;

            uiBinding = true;
            final AppCompatActivity activity = (AppCompatActivity) requireActivity();
            LanguageManager.applyLanguage(activity, newTag);

            // Вьюх осы тыңдаушының ішінде жойылады — диспетчер аяқталсын
            g.post(() -> {
                uiBinding = false;
                if (activity.isFinishing() || activity.isDestroyed()) return;
                if (activity instanceof MainActivity) {
                    ((MainActivity) activity).onLanguageChanged();
                }
            });
        });
    }

    private void buildSortChips() {
        b.defaultSort.removeAllViews();
        sortIds.clear();
        int[] labels = {R.string.sort_date, R.string.sort_title, R.string.sort_year,
                R.string.sort_category, R.string.sort_confidence};
        MainViewModel.SortField[] fields = {
                MainViewModel.SortField.DATE, MainViewModel.SortField.TITLE,
                MainViewModel.SortField.YEAR, MainViewModel.SortField.CATEGORY,
                MainViewModel.SortField.CONFIDENCE};
        String current = settings.getDefaultSort();
        for (int i = 0; i < fields.length; i++) {
            Chip chip = new Chip(requireContext());
            chip.setId(View.generateViewId());
            chip.setText(labels[i]);
            chip.setCheckable(true);
            chip.setChecked(fields[i].name().equals(current));
            sortIds.put(chip.getId(), fields[i]);
            chip.setOnClickListener(v -> {
                MainViewModel.SortField f = sortIds.get(v.getId());
                settings.setDefaultSort(f.name());
                vm.setSort(f, settings.getDefaultDesc());
                for (int k = 0; k < b.defaultSort.getChildCount(); k++) {
                    Chip c = (Chip) b.defaultSort.getChildAt(k);
                    c.setChecked(c.getId() == v.getId());
                }
            });
            b.defaultSort.addView(chip);
        }
    }

    // ==================================================================
    // Синхрондау / деректер
    // ==================================================================

    private void renderPending(Integer count) {
        if (b == null) return;
        int n = count == null ? 0 : count;
        b.pendingBadge.setText(getString(R.string.se_pending, n));
        b.pendingBadge.setVisibility(n > 0 ? View.VISIBLE : View.GONE);
    }

    private void renderSync(SyncState state) {
        if (b == null) return;
        if (state == null || state.phase == SyncState.Phase.IDLE) {
            long last = settings.getLastSyncAt();
            b.syncStatus.setText(last == 0
                    ? getString(R.string.se_never_synced)
                    : getString(R.string.se_last_sync, Util.formatDateTime(last)));
            b.btnSyncNow.setEnabled(true);
            b.syncProgress.setVisibility(View.GONE);
            return;
        }
        switch (state.phase) {
            case RUNNING:
                b.syncStatus.setText(R.string.se_syncing);
                b.syncProgress.setVisibility(View.VISIBLE);
                b.btnSyncNow.setEnabled(false);
                break;
            case DONE:
                b.syncStatus.setText(getString(R.string.se_sync_result,
                        state.imported, state.pushed, Util.formatDateTime(state.at)));
                b.syncProgress.setVisibility(View.GONE);
                b.btnSyncNow.setEnabled(true);
                if (!checking) renderLink(Link.CONNECTED);
                break;
            case OFFLINE:
                b.syncStatus.setText(R.string.se_sync_offline);
                b.syncProgress.setVisibility(View.GONE);
                b.btnSyncNow.setEnabled(true);
                if (!checking) renderLink(Link.OFFLINE);
                break;
            default:
                b.syncStatus.setText(getString(R.string.se_sync_error,
                        state.message == null ? "" : state.message));
                b.syncProgress.setVisibility(View.GONE);
                b.btnSyncNow.setEnabled(true);
                break;
        }
    }

    private void confirmClear() {
        new MaterialAlertDialogBuilder(requireContext())
                .setTitle(R.string.se_clear_title)
                .setMessage(R.string.se_clear_body)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.action_delete, (d, w) -> {
                    vm.repo.clear();
                    settings.clear();
                    RetrofitClient.invalidate();
                    snack(getString(R.string.se_clear_done));
                    b.switchAutoSync.setChecked(settings.isAutoSync());
                    syncThemeButtons();
                    syncLanguageButtons();
                    buildSortChips();
                    renderSync(null);
                    checkConnection(false);
                })
                .show();
    }

    private void writeExport(Uri uri) {
        final String json = vm.repo.exportJson();
        AppExecutors.io(() -> {
            boolean ok = false;
            try (OutputStream os = requireContext().getContentResolver().openOutputStream(uri)) {
                if (os != null) {
                    os.write(json.getBytes(StandardCharsets.UTF_8));
                    os.flush();
                    ok = true;
                }
            } catch (Exception ignored) {
                ok = false;
            }
            final boolean result = ok;
            AppExecutors.main(() -> {
                if (b == null) return;
                snack(getString(result ? R.string.se_export_done : R.string.se_export_fail));
            });
        });
    }

    private void snack(String msg) {
        Util.snack(requireActivity().findViewById(R.id.root),
                requireActivity().findViewById(R.id.bottom_nav), msg).show();
    }

    // ==================================================================
    // Аккаунт
    // ==================================================================

    private void renderAccount() {
        UserDto user = AuthSession.get(requireContext()).user();
        String email = user != null && user.email != null ? user.email : "";
        String name = user != null && user.displayName != null && !user.displayName.isEmpty()
                ? user.displayName : getString(R.string.auth_account);
        b.accountName.setText(name);
        b.accountEmail.setText(email);
    }

    private void confirmLogout() {
        new MaterialAlertDialogBuilder(requireContext())
                .setTitle(R.string.auth_logout_confirm_title)
                .setMessage(R.string.auth_logout_confirm_body)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.auth_logout, (d, w) -> {
                    b.btnLogout.setEnabled(false);
                    AuthRepository.get(requireContext()).logout(() -> {
                        // MainActivity тыңдаушысы БД-ні тазалап, LoginActivity ашады
                    });
                })
                .show();
    }

    private void showPasswordDialog() {
        LinearLayout box = new LinearLayout(requireContext());
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = getResources().getDimensionPixelSize(R.dimen.sp_20);
        box.setPadding(pad, pad, pad, 0);

        TextInputLayout oldLayout = new TextInputLayout(requireContext());
        oldLayout.setHint(getString(R.string.auth_old_password));
        TextInputEditText oldInput = new TextInputEditText(requireContext());
        oldInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        oldLayout.addView(oldInput);

        TextInputLayout newLayout = new TextInputLayout(requireContext());
        newLayout.setHint(getString(R.string.auth_new_password));
        TextInputEditText newInput = new TextInputEditText(requireContext());
        newInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        newLayout.addView(newInput);

        TextInputLayout confirmLayout = new TextInputLayout(requireContext());
        confirmLayout.setHint(getString(R.string.auth_confirm_password));
        TextInputEditText confirmInput = new TextInputEditText(requireContext());
        confirmInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        confirmLayout.addView(confirmInput);

        box.addView(oldLayout);
        box.addView(newLayout);
        box.addView(confirmLayout);

        new MaterialAlertDialogBuilder(requireContext())
                .setTitle(R.string.auth_change_password)
                .setView(box)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.action_save, (d, w) -> {
                    String oldPass = oldInput.getText() == null
                            ? "" : oldInput.getText().toString();
                    String newPass = newInput.getText() == null
                            ? "" : newInput.getText().toString();
                    String confirmPass = confirmInput.getText() == null
                            ? "" : confirmInput.getText().toString();

                    if (newPass.length() < 8) {
                        snack(getString(R.string.auth_error_password));
                        return;
                    }
                    if (!newPass.equals(confirmPass)) {
                        snack(getString(R.string.auth_error_confirm_mismatch));
                        return;
                    }
                    AuthRepository.get(requireContext()).changePassword(
                            oldPass, newPass, new Callback<String>() {
                                @Override
                                public void onSuccess(String value) {
                                    snack(getString(R.string.auth_password_changed));
                                }

                                @Override
                                public void onError(String message) {
                                    snack(message);
                                }
                            });
                })
                .show();
    }

    private void showProfileDialog() {
        UserDto current = AuthSession.get(requireContext()).user();
        String startName = current != null && current.displayName != null
                ? current.displayName : "";
        String startEmail = current != null && current.email != null ? current.email : "";

        LinearLayout box = new LinearLayout(requireContext());
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = getResources().getDimensionPixelSize(R.dimen.sp_20);
        box.setPadding(pad, pad, pad, 0);

        TextInputLayout nameLayout = new TextInputLayout(requireContext());
        nameLayout.setHint(getString(R.string.profile_name_hint));
        TextInputEditText nameInput = new TextInputEditText(requireContext());
        nameInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        nameInput.setText(startName);
        nameLayout.addView(nameInput);

        TextInputLayout emailLayout = new TextInputLayout(requireContext());
        emailLayout.setHint(getString(R.string.profile_email_hint));
        TextInputEditText emailInput = new TextInputEditText(requireContext());
        emailInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        emailInput.setText(startEmail);
        emailLayout.addView(emailInput);

        TextInputLayout passLayout = new TextInputLayout(requireContext());
        passLayout.setHint(getString(R.string.profile_current_password));
        TextInputEditText passInput = new TextInputEditText(requireContext());
        passInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        passLayout.addView(passInput);

        box.addView(nameLayout);
        box.addView(emailLayout);
        box.addView(passLayout);

        new MaterialAlertDialogBuilder(requireContext())
                .setTitle(R.string.profile_change)
                .setView(box)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.action_save, (d, w) -> {
                    String name = nameInput.getText() == null
                            ? "" : nameInput.getText().toString().trim();
                    String email = emailInput.getText() == null
                            ? "" : emailInput.getText().toString().trim();
                    String pass = passInput.getText() == null
                            ? "" : passInput.getText().toString();

                    boolean nameChanged = !name.equals(startName);
                    boolean emailChanged = !email.equalsIgnoreCase(startEmail);

                    if (!nameChanged && !emailChanged) {
                        snack(getString(R.string.profile_no_change));
                        return;
                    }
                    if (emailChanged && pass.isEmpty()) {
                        snack(getString(R.string.profile_password_required));
                        return;
                    }

                    b.btnChangeProfile.setEnabled(false);
                    AuthRepository.get(requireContext()).updateProfile(
                            nameChanged ? name : null,
                            emailChanged ? email : null,
                            emailChanged ? pass : null,
                            new Callback<UserDto>() {
                                @Override
                                public void onSuccess(UserDto value) {
                                    if (b == null) return;
                                    b.btnChangeProfile.setEnabled(true);
                                    renderAccount();
                                    snack(getString(R.string.profile_updated));
                                }

                                @Override
                                public void onError(String message) {
                                    if (b == null) return;
                                    b.btnChangeProfile.setEnabled(true);
                                    snack(message);
                                }
                            });
                })
                .show();
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}