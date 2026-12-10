package com.scimeta.app.ui.widget;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.provider.Settings;
import android.util.AttributeSet;
import android.view.View;

import androidx.annotation.Nullable;

/** Живой фон: үш дрейфующий радиалды дақ. Tema өзгергенде өзін жаңартады. */
public class MeshBackgroundView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private boolean dark = true;
    private boolean running = true;
    private long start = System.nanoTime();
    private float motionScale = 1f;

    private final int[] hues = new int[]{
            Color.parseColor("#6C4CF1"),
            Color.parseColor("#2D7FF9"),
            Color.parseColor("#EC4899")
    };

    public MeshBackgroundView(Context c) { this(c, null); }

    public MeshBackgroundView(Context c, @Nullable AttributeSet a) {
        super(c, a);
        setWillNotDraw(false);
        try {
            motionScale = Settings.Global.getFloat(
                    c.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1f);
        } catch (Exception ignored) {
            motionScale = 1f;
        }
        if (motionScale == 0f) running = false;
        syncDarkFromConfig();
    }

    public void setDark(boolean isDark) {
        if (dark == isDark) return;
        dark = isDark;
        invalidate();
    }

    private void syncDarkFromConfig() {
        int flag = getResources().getConfiguration().uiMode
                & Configuration.UI_MODE_NIGHT_MASK;
        dark = flag == Configuration.UI_MODE_NIGHT_YES;
    }

    @Override
    protected void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        int flag = newConfig.uiMode & Configuration.UI_MODE_NIGHT_MASK;
        setDark(flag == Configuration.UI_MODE_NIGHT_YES);
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        syncDarkFromConfig();
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth();
        float h = getHeight();
        if (w <= 0 || h <= 0) return;

        canvas.drawColor(dark ? Color.parseColor("#080B18") : Color.parseColor("#FBF9F5"));

        double t = running ? (System.nanoTime() - start) / 1_000_000_000d : 0d;
        int alpha = dark ? 78 : 46;
        float radius = Math.max(w, h) * 0.72f;

        float[][] centers = new float[][]{
                {(float) (w * (0.22 + 0.10 * Math.sin(t * 0.16))),
                        (float) (h * (0.16 + 0.07 * Math.cos(t * 0.13)))},
                {(float) (w * (0.86 + 0.08 * Math.cos(t * 0.11))),
                        (float) (h * (0.42 + 0.09 * Math.sin(t * 0.17)))},
                {(float) (w * (0.40 + 0.12 * Math.sin(t * 0.09))),
                        (float) (h * (0.92 + 0.05 * Math.cos(t * 0.15)))}
        };

        for (int i = 0; i < 3; i++) {
            int c = hues[i];
            int edge = Color.argb(0, Color.red(c), Color.green(c), Color.blue(c));
            int core = Color.argb(alpha, Color.red(c), Color.green(c), Color.blue(c));
            paint.setShader(new RadialGradient(centers[i][0], centers[i][1], radius,
                    new int[]{core, edge}, new float[]{0f, 1f}, Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, w, h, paint);
        }
        paint.setShader(null);

        if (running && getWindowVisibility() == VISIBLE) postInvalidateOnAnimation();
    }

    @Override
    protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (visibility == VISIBLE && motionScale != 0f) {
            running = true;
            invalidate();
        } else {
            running = false;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        running = false;
        super.onDetachedFromWindow();
    }
}