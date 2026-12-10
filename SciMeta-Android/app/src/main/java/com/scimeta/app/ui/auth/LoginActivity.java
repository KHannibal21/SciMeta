package com.scimeta.app.ui.auth;

import android.content.Intent;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.Patterns;
import android.view.View;

import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;

import com.scimeta.app.R;
import com.scimeta.app.core.theme.ThemeManager;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.Insets;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.data.AuthRepository;
import com.scimeta.app.data.remote.dto.UserDto;
import com.scimeta.app.databinding.ActivityLoginBinding;
import com.scimeta.app.ui.main.MainActivity;

/**
 * Кіру / тіркелу. Онбординг бұған дейін Splash → Onboarding тізбегінде өтеді.
 * Тіркелу режимінде құпиясөзді растау тексеріледі.
 */
public class LoginActivity extends AppCompatActivity {

    private ActivityLoginBinding b;
    private AuthRepository repo;
    private boolean registerMode;
    private boolean busy;
    private boolean binding;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivityLoginBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());
        Insets.apply(b.scroll, Insets.ALL | Insets.IME);
        b.mesh.setDark(ThemeManager.isDark(this));

        repo = AuthRepository.get(this);

        binding = true;
        b.modeGroup.check(R.id.mode_login);
        binding = false;

        b.modeGroup.addOnButtonCheckedListener((group, id, checked) -> {
            if (binding || !checked) return;
            registerMode = id == R.id.mode_register;
            applyMode();
        });

        TextWatcher clearer = new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int c, int d) { }
            @Override public void onTextChanged(CharSequence s, int a, int c, int d) { }
            @Override public void afterTextChanged(Editable e) { hideErrors(); }
        };
        b.inEmail.addTextChangedListener(clearer);
        b.inPassword.addTextChangedListener(clearer);
        b.inConfirm.addTextChangedListener(clearer);
        b.inName.addTextChangedListener(clearer);

        b.btnSubmit.setOnClickListener(v -> submit());
        applyMode();
    }

    private void applyMode() {
        b.tilName.setVisibility(registerMode ? View.VISIBLE : View.GONE);
        b.tilConfirm.setVisibility(registerMode ? View.VISIBLE : View.GONE);
        b.btnSubmit.setText(registerMode
                ? R.string.auth_register_action : R.string.auth_login_action);
        if (!registerMode) b.inConfirm.setText("");
        hideErrors();
    }

    private void hideErrors() {
        if (b == null) return;
        b.errorText.setVisibility(View.GONE);
        b.tilEmail.setError(null);
        b.tilPassword.setError(null);
        b.tilConfirm.setError(null);
    }

    private void showError(String message) {
        b.errorText.setText(message);
        b.errorText.setVisibility(View.VISIBLE);
    }

    private String text(com.google.android.material.textfield.TextInputEditText field) {
        return field.getText() == null ? "" : field.getText().toString();
    }

    private void submit() {
        if (busy) return;
        hideErrors();

        String email = text(b.inEmail).trim();
        String password = text(b.inPassword);
        String confirm = text(b.inConfirm);
        String name = text(b.inName).trim();

        if (email.isEmpty() || !Patterns.EMAIL_ADDRESS.matcher(email).matches()) {
            b.tilEmail.setError(getString(R.string.auth_error_email));
            b.inEmail.requestFocus();
            return;
        }

        int minLength = registerMode ? 8 : 1;
        if (password.length() < minLength) {
            b.tilPassword.setError(getString(R.string.auth_error_password));
            b.inPassword.requestFocus();
            return;
        }

        if (registerMode) {
            if (confirm.isEmpty()) {
                b.tilConfirm.setError(getString(R.string.auth_error_confirm_required));
                b.inConfirm.requestFocus();
                return;
            }
            if (!password.equals(confirm)) {
                b.tilConfirm.setError(getString(R.string.auth_error_confirm_mismatch));
                b.inConfirm.requestFocus();
                return;
            }
        }

        setBusy(true);
        Callback<UserDto> callback = new Callback<UserDto>() {
            @Override
            public void onSuccess(UserDto value) {
                if (b == null) return;
                setBusy(false);
                Intent intent = new Intent(LoginActivity.this, MainActivity.class);
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                        | Intent.FLAG_ACTIVITY_CLEAR_TASK);
                startActivity(intent);
                overridePendingTransition(R.anim.scimeta_fade_in, R.anim.scimeta_fade_out);
                finish();
            }

            @Override
            public void onError(String message) {
                if (b == null) return;
                setBusy(false);
                showError(message);
            }
        };

        if (registerMode) {
            repo.register(email, password, name.isEmpty() ? null : name, callback);
        } else {
            repo.login(email, password, callback);
        }
    }

    private void setBusy(boolean value) {
        busy = value;
        b.btnSubmit.setEnabled(!value);
        b.inEmail.setEnabled(!value);
        b.inPassword.setEnabled(!value);
        b.inConfirm.setEnabled(!value);
        b.inName.setEnabled(!value);
        b.modeLogin.setEnabled(!value);
        b.modeRegister.setEnabled(!value);
        b.progress.setVisibility(value ? View.VISIBLE : View.GONE);
        b.btnSubmit.setText(value ? R.string.auth_working
                : (registerMode ? R.string.auth_register_action : R.string.auth_login_action));
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (b != null) b.mesh.setDark(ThemeManager.isDark(this));
    }

    @Override
    protected void onDestroy() {
        LifecycleLogger.log(this, "onDestroy");
        b = null;
        super.onDestroy();
    }

    @Override
    protected void attachBaseContext(android.content.Context newBase) {
        super.attachBaseContext(LanguageManager.wrap(newBase));
    }
}