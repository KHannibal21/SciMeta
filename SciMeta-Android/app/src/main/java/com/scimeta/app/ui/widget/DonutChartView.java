package com.scimeta.app.ui.widget;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;

import com.scimeta.app.R;

import java.util.ArrayList;
import java.util.List;

public class DonutChartView extends View {

    public static class Slice {
        public final String label;
        public final int value;
        public final int color;

        public Slice(String label, int value, int color) {
            this.label = label;
            this.value = value;
            this.color = color;
        }
    }

    private final Paint arc = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint sub = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final List<Slice> slices = new ArrayList<>();
    private float progress = 1f;
    private boolean labels = true;
    private ValueAnimator animator;
    private int total;

    public DonutChartView(Context c) { this(c, null); }

    public DonutChartView(Context c, @Nullable AttributeSet a) {
        super(c, a);
        arc.setStyle(Paint.Style.STROKE);
        arc.setStrokeCap(Paint.Cap.BUTT);
        text.setTextAlign(Paint.Align.CENTER);
        sub.setTextAlign(Paint.Align.CENTER);
        text.setColor(ContextCompat.getColor(c, R.color.sm_paper_100));
        sub.setColor(ContextCompat.getColor(c, R.color.sm_slate_400));
    }

    public void setLabelColor(int primary, int secondary) {
        text.setColor(primary);
        sub.setColor(secondary);
        invalidate();
    }

    public void setLabels(boolean show) {
        labels = show;
        invalidate();
    }

    public void setData(List<Slice> data, boolean animate) {
        slices.clear();
        slices.addAll(data);
        total = 0;
        for (Slice s : slices) total += s.value;
        if (animator != null) animator.cancel();
        if (!animate || total == 0) {
            progress = 1f;
            invalidate();
            return;
        }
        progress = 0f;
        animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(900);
        animator.setInterpolator(new DecelerateInterpolator());
        animator.addUpdateListener(a -> {
            progress = (float) a.getAnimatedValue();
            invalidate();
        });
        animator.start();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight();
        float size = Math.min(w, h);
        float stroke = size * 0.17f;
        float pad = stroke / 2f + 6f;
        box.set((w - size) / 2f + pad, (h - size) / 2f + pad,
                (w + size) / 2f - pad, (h + size) / 2f - pad);
        arc.setStrokeWidth(stroke);

        if (total <= 0) {
            arc.setColor(0x226C4CF1);
            canvas.drawArc(box, 0, 360, false, arc);
            return;
        }

        float start = -90f;
        float gap = slices.size() > 1 ? 1.6f : 0f;
        for (Slice s : slices) {
            float sweep = (s.value / (float) total) * 360f * progress;
            arc.setColor(s.color);
            canvas.drawArc(box, start, Math.max(0f, sweep - gap), false, arc);

            if (labels && progress > 0.98f && sweep > 26f) {
                double mid = Math.toRadians(start + sweep / 2f);
                float rr = (box.width() / 2f);
                float cx = box.centerX() + (float) Math.cos(mid) * rr;
                float cy = box.centerY() + (float) Math.sin(mid) * rr;
                sub.setTextSize(stroke * 0.42f);
                sub.setColor(0xFF0B0F1E);
                canvas.drawText(Math.round(s.value * 100f / total) + "%", cx, cy + stroke * 0.15f, sub);
            }
            start += sweep;
        }

        text.setTextSize(size * 0.20f);
        canvas.drawText(String.valueOf(Math.round(total * progress)), w / 2f, h / 2f + size * 0.04f, text);
        sub.setTextSize(size * 0.075f);
        sub.setColor(0xFF94A3B8);
        canvas.drawText("PAPERS", w / 2f, h / 2f + size * 0.16f, sub);
    }

    @Override
    protected void onDetachedFromWindow() {
        if (animator != null) animator.cancel();
        super.onDetachedFromWindow();
    }
}