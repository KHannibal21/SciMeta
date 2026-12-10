package com.scimeta.app.ui.edit;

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
import com.scimeta.app.core.util.Util;
import com.scimeta.app.core.util.Validation;
import com.scimeta.app.databinding.ActivityEditPublicationBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.detail.DetailViewModel;

/**
 * Метадеректерді толық экранда өңдеу (талап 2, 4, 6, 8).
 * Insets: toolbar → TOP+HORIZONTAL, actions → BOTTOM+HORIZONTAL+IME.
 * ScrollView екеуінің арасында → клавиатура ашылғанда автоматты қысқарады.
 */
public class EditPublicationActivity extends AppCompatActivity {

    public static final String EXTRA_ID = "com.scimeta.app.extra.PUB_ID";
    public static final String EXTRA_UPDATED_ID = "com.scimeta.app.extra.UPDATED_ID";

    private static final String K_TITLE = "draft_title";
    private static final String K_AUTHORS = "draft_authors";
    private static final String K_ABSTRACT = "draft_abstract";
    private static final String K_YEAR = "draft_year";
    private static final String K_NOTES = "draft_notes";

    public static Intent intent(Context ctx, String publicationId) {
        Intent i = new Intent(ctx, EditPublicationActivity.class);
        i.putExtra(EXTRA_ID, publicationId);
        return i;
    }

    private ActivityEditPublicationBinding b;
    private DetailViewModel vm;
    private String publicationId;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivityEditPublicationBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());

        setSupportActionBar(b.toolbar);
        if (getSupportActionBar() != null) {
            getSupportActionBar().setDisplayHomeAsUpEnabled(true);
            getSupportActionBar().setTitle(R.string.edit_title);
        }
        b.toolbar.setNavigationOnClickListener(v -> cancel());

        Insets.apply(b.toolbar, Insets.TOOLBAR);
        Insets.apply(b.actions, Insets.BOTTOM_BAR);
        Insets.horizontal(b.scroll);
        b.scroll.setClipToPadding(false);

        publicationId = getIntent().getStringExtra(EXTRA_ID);
        if (publicationId == null) {
            finish();
            return;
        }

        vm = new ViewModelProvider(this).get(DetailViewModel.class);
        vm.setId(publicationId);

        if (savedInstanceState != null) {
            b.inTitle.setText(savedInstanceState.getString(K_TITLE, ""));
            b.inAuthors.setText(savedInstanceState.getString(K_AUTHORS, ""));
            b.inAbstract.setText(savedInstanceState.getString(K_ABSTRACT, ""));
            b.inYear.setText(savedInstanceState.getString(K_YEAR, ""));
            b.inNotes.setText(savedInstanceState.getString(K_NOTES, ""));
        } else {
            Publication p = vm.repo.find(publicationId);
            if (p == null) {
                finish();
                return;
            }
            fill(p);
        }

        b.btnSave.setOnClickListener(v -> save());
        b.btnCancel.setOnClickListener(v -> cancel());

        vm.message().observe(this, msg -> {
            if (b == null || msg == null || msg.isEmpty()) return;
            Util.snack(b.getRoot(), null, msg).show();
            vm.consumeMessage();
        });
    }

    private void fill(Publication p) {
        b.inTitle.setText(Util.safe(p.title));
        b.inAuthors.setText(Util.join(p.authors, ", "));
        b.inAbstract.setText(Util.safe(p.abstractText));
        b.inYear.setText(p.year == null ? "" : String.valueOf(p.year));
        b.inNotes.setText(Util.safe(p.notes));
        b.metaHint.setText(getString(R.string.edit_hint_fmt,
                p.fileType == null ? "—" : p.fileType.toUpperCase(),
                Util.formatDate(p.addedAt)));
    }

    private void save() {
        String title = text(b.inTitle);
        String authors = text(b.inAuthors);
        String abstractText = text(b.inAbstract);
        String year = text(b.inYear);
        String notes = text(b.inNotes);

        b.tilTitle.setError(null);
        b.tilYear.setError(null);
        b.tilAbstract.setError(null);

        Integer titleErr = Validation.titleError(title);
        if (titleErr != null) {
            b.tilTitle.setError(getString(titleErr));
            b.inTitle.requestFocus();
            return;
        }
        Integer yearErr = Validation.yearError(year);
        if (yearErr != null) {
            b.tilYear.setError(getString(yearErr));
            b.inYear.requestFocus();
            return;
        }
        Integer absErr = Validation.abstractError(abstractText);
        if (absErr != null) {
            b.tilAbstract.setError(getString(absErr));
            b.inAbstract.requestFocus();
            return;
        }

        vm.saveEdits(title, authors, abstractText, year, notes);

        Intent result = new Intent();
        result.putExtra(EXTRA_UPDATED_ID, publicationId);
        setResult(RESULT_OK, result);
        LifecycleLogger.log(this, "saved", publicationId);
        finish();
    }

    private void cancel() {
        setResult(RESULT_CANCELED);
        finish();
    }

    private String text(com.google.android.material.textfield.TextInputEditText e) {
        return e.getText() == null ? "" : e.getText().toString().trim();
    }

    @Override
    public void onBackPressed() {
        cancel();
        super.onBackPressed();
    }

    @Override
    protected void onSaveInstanceState(@NonNull Bundle out) {
        super.onSaveInstanceState(out);
        if (b == null) return;
        out.putString(K_TITLE, text(b.inTitle));
        out.putString(K_AUTHORS, text(b.inAuthors));
        out.putString(K_ABSTRACT, text(b.inAbstract));
        out.putString(K_YEAR, text(b.inYear));
        out.putString(K_NOTES, text(b.inNotes));
        LifecycleLogger.log(this, "draft saved to bundle");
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