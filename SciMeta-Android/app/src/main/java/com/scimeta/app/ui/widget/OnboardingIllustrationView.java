package com.scimeta.app.ui.widget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.provider.Settings;
import android.util.AttributeSet;
import android.view.View;

import androidx.annotation.Nullable;

import com.scimeta.app.core.util.Util;

/**
 * Онбординг иллюстрациялары — таза Canvas, сурет файлдары жоқ.
 * scene: 0 = құжат, 1 = жіктеу, 2 = тілдер, 3 = кітапхана.
 */
public class OnboardingIllustrationView extends View {

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint label = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final Path path = new Path();

    private int scene = 0;
    private int accent = Color.parseColor("#6C4CF1");
    private long start = System.nanoTime();
    private float motionScale = 1f;
    private boolean running = true;

    private static final int[] WHEEL = {
            Color.parseColor("#2D7FF9"),
            Color.parseColor("#8B5CF6"),
            Color.parseColor("#A3E635"),
            Color.parseColor("#14B8A6"),
            Color.parseColor("#F59E0B"),
            Color.parseColor("#EC4899")
    };

    public OnboardingIllustrationView(Context c) { this(c, null); }

    public OnboardingIllustrationView(Context c, @Nullable AttributeSet a) {
        super(c, a);
        setWillNotDraw(false);
        line.setStyle(Paint.Style.STROKE);
        label.setTextAlign(Paint.Align.CENTER);
        label.setFakeBoldText(true);
        try {
            motionScale = Settings.Global.getFloat(
                    c.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1f);
        } catch (Exception ignored) {
            motionScale = 1f;
        }
        if (motionScale == 0f) running = false;
    }

    public void setScene(int value) {
        scene = value;
        start = System.nanoTime();
        invalidate();
    }

    public void setAccent(int color) {
        accent = color;
        invalidate();
    }

    private float dp(float v) {
        return v * getResources().getDisplayMetrics().density;
    }

    private void roundRect(Canvas c, float l, float t, float r, float b, float rad, int color) {
        rect.set(l, t, r, b);
        fill.setColor(color);
        c.drawRoundRect(rect, rad, rad, fill);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight();
        if (w <= 0 || h <= 0) return;

        float u = Math.min(w, h) / 10f;
        float cx = w / 2f, cy = h / 2f;
        double t = running ? (System.nanoTime() - start) / 1_000_000_000d : 0d;

        // Жұмсақ halo
        float pulse = (float) (0.5 + 0.5 * Math.sin(t * 1.1));
        fill.setColor(Util.withAlpha(accent, (int) (16 + 12 * pulse)));
        canvas.drawCircle(cx, cy, u * (4.4f + 0.25f * pulse), fill);
        fill.setColor(Util.withAlpha(accent, 12));
        canvas.drawCircle(cx, cy, u * 5.6f, fill);

        switch (scene) {
            case 1: drawClassify(canvas, cx, cy, u, t); break;
            case 2: drawLanguages(canvas, cx, cy, u, t); break;
            case 3: drawLibrary(canvas, cx, cy, u, t); break;
            default: drawDocument(canvas, cx, cy, u, t); break;
        }

        if (running && getWindowVisibility() == VISIBLE) postInvalidateOnAnimation();
    }

    // ------------------------------------------------------------------
    // 0 — құжат → метадеректер
    // ------------------------------------------------------------------

    private void drawDocument(Canvas c, float cx, float cy, float u, double t) {
        float dl = cx - 4.3f * u, dr = cx - 0.7f * u;
        float dt = cy - 3.2f * u, db = cy + 3.2f * u;

        roundRect(c, dl, dt, dr, db, 0.5f * u, Color.parseColor("#FFFFFF"));
        line.setColor(Util.withAlpha(accent, 90));
        line.setStrokeWidth(dp(1.4f));
        rect.set(dl, dt, dr, db);
        c.drawRoundRect(rect, 0.5f * u, 0.5f * u, line);

        // Бүктелген бұрыш
        path.reset();
        path.moveTo(dr - 1.1f * u, dt);
        path.lineTo(dr, dt + 1.1f * u);
        path.lineTo(dr - 1.1f * u, dt + 1.1f * u);
        path.close();
        fill.setColor(Util.withAlpha(accent, 60));
        c.drawPath(path, fill);

        // Мәтін жолдары
        float[] widths = {2.4f, 2.9f, 2.2f, 2.7f, 1.8f};
        for (int i = 0; i < widths.length; i++) {
            float y = dt + 1.7f * u + i * 0.72f * u;
            roundRect(c, dl + 0.5f * u, y, dl + 0.5f * u + widths[i] * u, y + 0.22f * u,
                    0.11f * u, Util.withAlpha(Color.parseColor("#334155"), i == 0 ? 150 : 70));
        }

        // Метадеректер таңбалары
        int[] colors = {accent, Color.parseColor("#2D7FF9"), Color.parseColor("#A3E635")};
        float[] tw = {2.9f, 2.2f, 2.6f};
        for (int i = 0; i < 3; i++) {
            float bob = (float) Math.sin(t * 1.3 + i * 1.1) * 0.16f * u;
            float px = cx + 0.9f * u;
            float py = cy - 2.1f * u + i * 1.85f * u + bob;

            line.setColor(Util.withAlpha(colors[i], 90));
            line.setStrokeWidth(dp(1.2f));
            c.drawLine(dr, dt + 1.6f * u + i * 1.5f * u, px, py + 0.55f * u, line);

            roundRect(c, px, py, px + tw[i] * u, py + 1.1f * u, 0.55f * u,
                    Util.withAlpha(colors[i], 52));
            line.setColor(Util.withAlpha(colors[i], 160));
            rect.set(px, py, px + tw[i] * u, py + 1.1f * u);
            c.drawRoundRect(rect, 0.55f * u, 0.55f * u, line);
            roundRect(c, px + 0.45f * u, py + 0.42f * u,
                    px + tw[i] * u - 0.45f * u, py + 0.66f * u, 0.12f * u,
                    Util.withAlpha(colors[i], 210));
        }
    }

    // ------------------------------------------------------------------
    // 1 — жіктеу графы
    // ------------------------------------------------------------------

    private void drawClassify(Canvas c, float cx, float cy, float u, double t) {
        float orbit = 3.5f * u;
        float rot = (float) (t * 0.16);

        for (int i = 0; i < WHEEL.length; i++) {
            double ang = rot + i * (Math.PI * 2 / WHEEL.length);
            float x = cx + (float) Math.cos(ang) * orbit;
            float y = cy + (float) Math.sin(ang) * orbit * 0.86f;

            line.setColor(Util.withAlpha(WHEEL[i], i == 2 ? 190 : 70));
            line.setStrokeWidth(dp(i == 2 ? 2f : 1.2f));
            c.drawLine(cx, cy, x, y, line);

            float r = (i == 2 ? 0.78f : 0.55f) * u;
            fill.setColor(Util.withAlpha(WHEEL[i], i == 2 ? 235 : 150));
            c.drawCircle(x, y, r, fill);

            if (i == 2) {
                float ring = r + 0.4f * u + (float) (0.12 * u * Math.sin(t * 2.2));
                line.setColor(Util.withAlpha(WHEEL[i], 130));
                line.setStrokeWidth(dp(1.6f));
                c.drawCircle(x, y, ring, line);
            }
        }

        fill.setColor(Color.parseColor("#FFFFFF"));
        c.drawCircle(cx, cy, 1.35f * u, fill);
        line.setColor(Util.withAlpha(accent, 160));
        line.setStrokeWidth(dp(2f));
        c.drawCircle(cx, cy, 1.35f * u, line);

        for (int i = 0; i < 3; i++) {
            float y = cy - 0.5f * u + i * 0.5f * u;
            roundRect(c, cx - 0.75f * u, y, cx + (i == 2 ? 0.25f : 0.75f) * u, y + 0.18f * u,
                    0.09f * u, Util.withAlpha(accent, 130));
        }
    }

    // ------------------------------------------------------------------
    // 2 — үш тіл
    // ------------------------------------------------------------------

    private void drawLanguages(Canvas c, float cx, float cy, float u, double t) {
        String[] tags = {"EN", "RU", "KK"};
        int[] colors = {
                Color.parseColor("#2D7FF9"),
                Color.parseColor("#8B5CF6"),
                Color.parseColor("#A3E635")
        };
        float cw = 3.0f * u, ch = 4.2f * u;

        for (int i = 0; i < 3; i++) {
            float bob = (float) Math.sin(t * 1.15 + i * 0.9) * 0.22f * u;
            float offsetX = (i - 1) * 2.25f * u;
            float rotation = (i - 1) * 7f;

            c.save();
            c.rotate(rotation, cx + offsetX, cy + bob);

            float l = cx + offsetX - cw / 2f;
            float tp = cy + bob - ch / 2f;
            roundRect(c, l, tp, l + cw, tp + ch, 0.6f * u, Color.parseColor("#FFFFFF"));
            line.setColor(Util.withAlpha(colors[i], 170));
            line.setStrokeWidth(dp(1.8f));
            rect.set(l, tp, l + cw, tp + ch);
            c.drawRoundRect(rect, 0.6f * u, 0.6f * u, line);

            roundRect(c, l + 0.4f * u, tp + 0.4f * u, l + cw - 0.4f * u, tp + 1.0f * u,
                    0.3f * u, Util.withAlpha(colors[i], 60));

            label.setColor(colors[i]);
            label.setTextSize(1.05f * u);
            c.drawText(tags[i], cx + offsetX, cy + bob + 0.35f * u, label);

            for (int k = 0; k < 2; k++) {
                float y = tp + ch - 1.1f * u + k * 0.45f * u;
                roundRect(c, l + 0.5f * u, y, l + cw - (k == 1 ? 1.2f : 0.5f) * u, y + 0.16f * u,
                        0.08f * u, Util.withAlpha(Color.parseColor("#334155"), 60));
            }
            c.restore();
        }
    }

    // ------------------------------------------------------------------
    // 3 — кітапхана + жұлдызша
    // ------------------------------------------------------------------

    private void drawLibrary(Canvas c, float cx, float cy, float u, double t) {
        float cw = 2.2f * u, ch = 2.7f * u, gap = 0.45f * u;
        float totalW = cw * 3 + gap * 2;
        float totalH = ch * 2 + gap;
        float left = cx - totalW / 2f;
        float top = cy - totalH / 2f;

        int starred = 1;
        for (int row = 0; row < 2; row++) {
            for (int col = 0; col < 3; col++) {
                int idx = row * 3 + col;
                float l = left + col * (cw + gap);
                float tp = top + row * (ch + gap);
                int hue = WHEEL[idx % WHEEL.length];

                roundRect(c, l, tp, l + cw, tp + ch, 0.4f * u, Color.parseColor("#FFFFFF"));
                line.setColor(Util.withAlpha(hue, idx == starred ? 220 : 80));
                line.setStrokeWidth(dp(idx == starred ? 2f : 1.2f));
                rect.set(l, tp, l + cw, tp + ch);
                c.drawRoundRect(rect, 0.4f * u, 0.4f * u, line);

                roundRect(c, l + 0.3f * u, tp + 0.3f * u, l + 0.95f * u, tp + 0.95f * u,
                        0.2f * u, Util.withAlpha(hue, 170));
                for (int k = 0; k < 2; k++) {
                    float y = tp + 1.35f * u + k * 0.42f * u;
                    roundRect(c, l + 0.3f * u, y, l + cw - (k == 1 ? 0.8f : 0.3f) * u,
                            y + 0.16f * u, 0.08f * u,
                            Util.withAlpha(Color.parseColor("#334155"), 60));
                }

                if (idx == starred) {
                    float sc = 1f + (float) (0.08 * Math.sin(t * 2.4));
                    drawStar(c, l + cw - 0.55f * u, tp + 0.55f * u, 0.42f * u * sc,
                            Color.parseColor("#F59E0B"));
                }
            }
        }

        // Лупа
        float mx = cx + totalW / 2f - 0.2f * u;
        float my = cy + totalH / 2f - 0.1f * u;
        float mr = 1.35f * u;
        fill.setColor(Util.withAlpha(Color.parseColor("#FFFFFF"), 210));
        c.drawCircle(mx, my, mr, fill);
        line.setColor(Util.withAlpha(accent, 220));
        line.setStrokeWidth(dp(2.6f));
        c.drawCircle(mx, my, mr, line);
        c.drawLine(mx + mr * 0.72f, my + mr * 0.72f,
                mx + mr * 1.55f, my + mr * 1.55f, line);
    }

    private void drawStar(Canvas c, float cx, float cy, float r, int color) {
        path.reset();
        for (int i = 0; i < 10; i++) {
            float rad = (i % 2 == 0) ? r : r * 0.45f;
            double ang = -Math.PI / 2 + i * Math.PI / 5;
            float x = cx + (float) Math.cos(ang) * rad;
            float y = cy + (float) Math.sin(ang) * rad;
            if (i == 0) path.moveTo(x, y);
            else path.lineTo(x, y);
        }
        path.close();
        fill.setColor(color);
        c.drawPath(path, fill);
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