package com.scimeta.app.ui.widget;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

import androidx.annotation.Nullable;

import com.scimeta.app.core.util.Util;

/** Онбординг нүктелері: белсендісі — сопақша, ауысу анимациялы. */
public class PageIndicatorView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();

    private int count = 4;
    private float position = 0f;
    private int accent = Color.parseColor("#6C4CF1");
    private ValueAnimator animator;

    public PageIndicatorView(Context c) { this(c, null); }

    public PageIndicatorView(Context c, @Nullable AttributeSet a) {
        super(c, a);
    }

    public void setCount(int value) {
        count = Math.max(1, value);
        invalidate();
    }

    public void setAccent(int color) {
        accent = color;
        invalidate();
    }

    public void setActive(int index, boolean animate) {
        float target = Math.max(0, Math.min(count - 1, index));
        if (animator != null) animator.cancel();
        if (!animate) {
            position = target;
            invalidate();
            return;
        }
        animator = ValueAnimator.ofFloat(position, target);
        animator.setDuration(320);
        animator.setInterpolator(new DecelerateInterpolator());
        animator.addUpdateListener(a -> {
            position = (float) a.getAnimatedValue();
            invalidate();
        });
        animator.start();
    }

    private float dp(float v) {
        return v * getResources().getDisplayMetrics().density;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float dot = dp(7f);
        float pill = dp(24f);
        float gap = dp(8f);

        float[] widths = new float[count];
        float total = 0;
        for (int i = 0; i < count; i++) {
            float influence = Math.max(0f, 1f - Math.abs(i - position));
            widths[i] = dot + (pill - dot) * influence;
            total += widths[i];
        }
        total += gap * (count - 1);

        float x = (getWidth() - total) / 2f;
        float cy = getHeight() / 2f;

        for (int i = 0; i < count; i++) {
            float influence = Math.max(0f, 1f - Math.abs(i - position));
            paint.setColor(influence > 0.5f
                    ? accent
                    : Util.withAlpha(accent, 70));
            rect.set(x, cy - dot / 2f, x + widths[i], cy + dot / 2f);
            canvas.drawRoundRect(rect, dot / 2f, dot / 2f, paint);
            x += widths[i] + gap;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        if (animator != null) animator.cancel();
        super.onDetachedFromWindow();
    }
}