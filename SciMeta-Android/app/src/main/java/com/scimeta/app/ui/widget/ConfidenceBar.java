package com.scimeta.app.ui.widget;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

import androidx.annotation.Nullable;

public class ConfidenceBar extends View {

    private final Paint track = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private float target = 0f;
    private float shown = 0f;
    private int colorA = Color.parseColor("#6C4CF1");
    private int colorB = Color.parseColor("#A3E635");
    private ValueAnimator animator;

    public ConfidenceBar(Context c) { this(c, null); }

    public ConfidenceBar(Context c, @Nullable AttributeSet a) {
        super(c, a);
        track.setColor(Color.parseColor("#226C4CF1"));
    }

    public void setColors(int a, int b) {
        colorA = a;
        colorB = b;
        rebuildShader();
        invalidate();
    }

    public void setValue(float v, boolean animate) {
        target = Math.max(0f, Math.min(1f, v));
        if (animator != null) animator.cancel();
        if (!animate) {
            shown = target;
            invalidate();
            return;
        }
        animator = ValueAnimator.ofFloat(shown, target);
        animator.setDuration(650);
        animator.setInterpolator(new DecelerateInterpolator());
        animator.addUpdateListener(a -> {
            shown = (float) a.getAnimatedValue();
            invalidate();
        });
        animator.start();
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        rebuildShader();
    }

    private void rebuildShader() {
        if (getWidth() <= 0) return;
        fill.setShader(new LinearGradient(0, 0, getWidth(), 0,
                colorA, colorB, Shader.TileMode.CLAMP));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float r = getHeight() / 2f;
        rect.set(0, 0, getWidth(), getHeight());
        canvas.drawRoundRect(rect, r, r, track);
        if (shown > 0.001f) {
            rect.set(0, 0, getWidth() * shown, getHeight());
            canvas.drawRoundRect(rect, r, r, fill);
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        if (animator != null) animator.cancel();
        super.onDetachedFromWindow();
    }
}