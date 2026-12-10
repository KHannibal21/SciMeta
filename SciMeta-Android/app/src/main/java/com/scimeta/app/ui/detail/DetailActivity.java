package com.scimeta.app.ui.detail;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;

import com.scimeta.app.R;
import com.scimeta.app.core.util.Insets;
import com.scimeta.app.core.util.LanguageManager;
import com.scimeta.app.core.util.LifecycleLogger;
import com.scimeta.app.databinding.ActivityDetailBinding;

/** Телефондағы толық экран деталь хосты. */
public class DetailActivity extends AppCompatActivity implements DetailHost {

    public static final String EXTRA_ID = "publication_id";
    private static final String TAG_DETAIL = "detail_fragment";

    public static Intent intent(Context ctx, String id) {
        Intent i = new Intent(ctx, DetailActivity.class);
        i.putExtra(EXTRA_ID, id);
        return i;
    }

    private ActivityDetailBinding b;

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LifecycleLogger.log(this, "onCreate");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        b = ActivityDetailBinding.inflate(getLayoutInflater());
        setContentView(b.getRoot());

        Insets.apply(b.getRoot(), Insets.ALL | Insets.IME);

        String id = getIntent().getStringExtra(EXTRA_ID);
        if (id == null) {
            finish();
            return;
        }

        if (savedInstanceState == null) {
            getSupportFragmentManager().beginTransaction()
                    .setReorderingAllowed(true)
                    .add(R.id.detail_host_container, DetailFragment.create(id), TAG_DETAIL)
                    .commit();
        }
    }

    @Override
    public void onDetailClosed() {
        finish();
    }

    @Override
    public void onDetailMissing() {
        finish();
    }

    @Override
    public void onOpenFullScreen(String publicationId) {
        LifecycleLogger.log(this, "already full screen");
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