package com.scimeta.app.ui.widget;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.provider.Settings;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

import androidx.annotation.Nullable;

import com.scimeta.app.core.util.Util;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Бағаналы диаграмма (жылдар / санаттар).
 *
 * ТҮЗЕТУ: ең биік бағанның мәтіндік белгісі үстінен кесіліп қалатын.
 * Себебі: баған биіктігі бүкіл view биіктігіне есептеліп, белгіге орын
 * қалдырылмайтын. Енді жоғарғы шегініс мәтіннің нақты биіктігінен
 * (FontMetrics) есептеледі — белгі әрқашан толық көрінеді.
 *
 * Қосымша:
 *   • төменгі шегініс санат белгілеріне резервтеледі (қысылмайды)
 *   • бағандар тар болса белгі қарпі автоматты кішірейеді, әлі тар болса
 *     тек максимум көрсетіледі → мәтіндер қабаттаспайды
 *   • санат атаулары сыймаса 45° бұрылады және шегініс соған сай өседі
 *   • тор сызықтары, градиент, максимумға жарық, түрту таңдауы, анимация
 */
public class BarChartView extends View {

    // ==================================================================
    // Модель
    // ==================================================================

    public static class Bar {
        public final String label;
        public final float value;
        public final int color;

        public Bar(String label, float value, int color) {
            this.label = label == null ? "" : label;
            this.value = Math.max(0f, value);
            this.color = color;
        }
    }

    public interface OnBarSelectedListener {
        void onBarSelected(Bar bar, int index);
    }

    // ==================================================================
    // Күй
    // ==================================================================

    private final List<Bar> bars = new ArrayList<>();
    private final List<Shader> shaders = new ArrayList<>();
    private final List<RectF> hitBoxes = new ArrayList<>();

    private final Paint barPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint gridPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint valuePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint emptyPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path barPath = new Path();
    private final RectF rect = new RectF();

    private final float[] radii = new float[8];

    private float maxValue = 1f;
    private float progress = 1f;
    private boolean showValues = true;
    private boolean shadersDirty = true;
    private int selectedIndex = -1;
    private int pressedIndex = -1;

    private float motionScale = 1f;
    private ValueAnimator animator;
    private OnBarSelectedListener listener;

    private int gridColor = Color.parseColor("#226C4CF1");
    private int valueColor = Color.parseColor("#334155");
    private int labelColor = Color.parseColor("#94A3B8");
    private int emptyColor = Color.parseColor("#94A3B8");
    private String emptyText = "Нет данных";

    private static final float VALUE_SP = 11f;
    private static final float VALUE_MIN_SP = 7.5f;
    private static final float LABEL_SP = 10f;
    private static final int GRID_LINES = 4;

    private boolean showLabels = true;

    public BarChartView(Context c) {
        this(c, null);
    }

    public BarChartView(Context c, @Nullable AttributeSet a) {
        super(c, a);
        setWillNotDraw(false);

        gridPaint.setStyle(Paint.Style.STROKE);
        gridPaint.setStrokeWidth(dp(1f));

        valuePaint.setTextAlign(Paint.Align.CENTER);
        valuePaint.setFakeBoldText(true);
        labelPaint.setTextAlign(Paint.Align.CENTER);
        emptyPaint.setTextAlign(Paint.Align.CENTER);

        try {
            motionScale = Settings.Global.getFloat(
                    c.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1f);
        } catch (Exception ignored) {
            motionScale = 1f;
        }

        setClickable(true);
        applyTextSizes(VALUE_SP);
    }

    // ==================================================================
    // Публичный API
    // ==================================================================

    public void setBars(List<Bar> data) {
        setBars(data, true);
    }

    /** Алиас — ескі шақырулармен үйлесімділік үшін. */
    public void setData(List<Bar> data) {
        setBars(data, true);
    }

    public void setData(List<Bar> data, boolean animate) {
        setBars(data, animate);
    }

    public void setBars(List<Bar> data, boolean animate) {
        cancelAnimator();
        bars.clear();
        if (data != null) {
            for (Bar b : data) {
                if (b != null) bars.add(b);
            }
        }
        maxValue = 1f;
        for (Bar b : bars) maxValue = Math.max(maxValue, b.value);
        selectedIndex = -1;
        pressedIndex = -1;
        shadersDirty = true;
        applyTextSizes(VALUE_SP);
        updateDescription();

        if (bars.isEmpty()) {
            progress = 1f;
            invalidate();
            return;
        }
        if (!animate || motionScale == 0f) {
            progress = 1f;
            invalidate();
            return;
        }
        progress = 0f;
        animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(720);
        animator.setInterpolator(new DecelerateInterpolator(1.4f));
        animator.addUpdateListener(a -> {
            progress = (float) a.getAnimatedValue();
            invalidate();
        });
        animator.start();
    }

    public void setShowValues(boolean show) {
        if (showValues == show) return;
        showValues = show;
        shadersDirty = true;
        invalidate();
    }

    public void setLabels(boolean show) {
        if (showLabels == show && showValues == show) return;
        showLabels = show;
        showValues = show;
        shadersDirty = true;
        invalidate();
    }

    public void setLabelColor(int label) {
        labelColor = label;
        emptyColor = label;
        invalidate();
    }

    public void setColors(int grid, int value, int label) {
        gridColor = grid;
        valueColor = value;
        labelColor = label;
        emptyColor = label;
        invalidate();
    }

    public void setEmptyText(String text) {
        emptyText = text == null ? "" : text;
        invalidate();
    }

    public void setOnBarSelectedListener(OnBarSelectedListener l) {
        listener = l;
    }

    public void replay() {
        setBars(new ArrayList<>(bars), true);
    }

    public boolean isEmpty() {
        return bars.isEmpty();
    }

    // ==================================================================
    // Өлшеу
    // ==================================================================

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        int minH = (int) dp(120f);
        int hMode = MeasureSpec.getMode(heightSpec);
        int hSize = MeasureSpec.getSize(heightSpec);
        int height;
        if (hMode == MeasureSpec.EXACTLY) {
            height = Math.max(hSize, minH);
        } else if (hMode == MeasureSpec.AT_MOST) {
            height = Math.min(Math.max(hSize, minH), (int) dp(220f));
        } else {
            height = minH;
        }
        int width = MeasureSpec.getSize(widthSpec);
        setMeasuredDimension(Math.max(width, (int) dp(80f)), height);
        shadersDirty = true;
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        super.onSizeChanged(w, h, ow, oh);
        shadersDirty = true;
    }

    // ==================================================================
    // Геометрия — НЕГІЗГІ ТҮЗЕТУ
    // ==================================================================

    /** Мәтін биіктігі (ascent..descent), px. */
    private float textHeight(Paint p) {
        Paint.FontMetrics fm = p.getFontMetrics();
        return fm.descent - fm.ascent;
    }

    private float valueGap() {
        return dp(5f);
    }

    /**
     * Жоғарғы шегініс: мәтін биіктігі + аралық + тыныс алу орны.
     * Осының арқасында ең биік бағанның белгісі view-дан шықпайды.
     */
    private float topInset() {
        if (!showValues || bars.isEmpty()) return dp(8f);
        return textHeight(valuePaint) + valueGap() + dp(3f);
    }

    private float bottomInset(float labelWidth, boolean rotated) {
        float base = textHeight(labelPaint) + dp(10f);
        if (!rotated) return base;
        // 45° бұрылған мәтіннің тік проекциясы
        return (float) (labelWidth * 0.7071f) + dp(12f);
    }

    private void applyTextSizes(float valueSp) {
        valuePaint.setTextSize(sp(valueSp));
        labelPaint.setTextSize(sp(LABEL_SP));
        emptyPaint.setTextSize(sp(12f));
    }

    private String formatValue(float v) {
        if (v >= 10000f) {
            return String.format(Locale.US, "%.0fk", v / 1000f);
        }
        if (v >= 1000f) {
            String s = String.format(Locale.US, "%.1fk", v / 1000f);
            return s.replace(".0k", "k");
        }
        if (Math.abs(v - Math.round(v)) < 0.01f) {
            return String.valueOf(Math.round(v));
        }
        return String.format(Locale.US, "%.1f", v);
    }

    private float widestValueText() {
        float w = 0f;
        for (Bar b : bars) {
            w = Math.max(w, valuePaint.measureText(formatValue(b.value)));
        }
        return w;
    }

    private float widestLabelText() {
        float w = 0f;
        for (Bar b : bars) {
            w = Math.max(w, labelPaint.measureText(b.label));
        }
        return w;
    }

    // ==================================================================
    // Отрисовка
    // ==================================================================

    @Override
    protected void onDraw(Canvas canvas) {
        final int w = getWidth();
        final int h = getHeight();
        if (w <= 0 || h <= 0) return;

        if (bars.isEmpty()) {
            emptyPaint.setColor(emptyColor);
            Paint.FontMetrics fm = emptyPaint.getFontMetrics();
            canvas.drawText(emptyText, w / 2f, h / 2f - (fm.ascent + fm.descent) / 2f, emptyPaint);
            hitBoxes.clear();
            return;
        }

        final float padL = getPaddingLeft() + dp(6f);
        final float padR = getPaddingRight() + dp(6f);
        final float chartLeft = padL;
        final float chartRight = w - padR;
        final float chartWidth = Math.max(dp(24f), chartRight - chartLeft);

        final int n = bars.size();
        final float slot = chartWidth / n;

        // 1. Мәтін өлшемдеріне қарай шегіністер
        float valueSize = VALUE_SP;
        applyTextSizes(valueSize);
        float widestValue = widestValueText();
        while (valueSize > VALUE_MIN_SP && widestValue + dp(3f) > slot) {
            valueSize -= 0.5f;
            applyTextSizes(valueSize);
            widestValue = widestValueText();
        }
        boolean allValuesFit = showValues && widestValue + dp(2f) <= slot;

        float widestLabel = widestLabelText();
        boolean rotated = widestLabel + dp(4f) > slot;

        float top = getPaddingTop() + topInset();
        float bottom = h - getPaddingBottom() - bottomInset(widestLabel, rotated);
        float chartHeight = bottom - top;
        if (chartHeight < dp(28f)) {
            // Тым аласа view — санат белгілерін жасырып, диаграмманы сақтаймыз
            rotated = false;
            bottom = h - getPaddingBottom() - dp(4f);
            chartHeight = Math.max(dp(20f), bottom - top);
        }

        // 2. Тор
        gridPaint.setColor(gridColor);
        for (int i = 0; i <= GRID_LINES; i++) {
            float y = top + chartHeight * i / GRID_LINES;
            canvas.drawLine(chartLeft, y, chartRight, y, gridPaint);
        }

        // 3. Бағандар
        float barWidth = Math.min(slot * 0.62f, dp(46f));
        barWidth = Math.max(barWidth, dp(4f));
        float radius = Math.min(barWidth / 2f, dp(6f));
        radii[0] = radius; radii[1] = radius;
        radii[2] = radius; radii[3] = radius;
        radii[4] = 0f; radii[5] = 0f; radii[6] = 0f; radii[7] = 0f;

        if (shadersDirty || shaders.size() != n) buildShaders(top, bottom);

        hitBoxes.clear();
        int maxIndex = 0;
        for (int i = 1; i < n; i++) {
            if (bars.get(i).value > bars.get(maxIndex).value) maxIndex = i;
        }

        Paint.FontMetrics valueFm = valuePaint.getFontMetrics();

        for (int i = 0; i < n; i++) {
            Bar b = bars.get(i);
            float centerX = chartLeft + slot * (i + 0.5f);
            float ratio = maxValue > 0f ? b.value / maxValue : 0f;
            float full = chartHeight * ratio;
            float barH = Math.max(full * progress, b.value > 0f ? dp(2f) : 0f);
            float barTop = bottom - barH;

            rect.set(centerX - barWidth / 2f, barTop, centerX + barWidth / 2f, bottom);
            hitBoxes.add(new RectF(centerX - slot / 2f, top, centerX + slot / 2f, bottom));

            // Максимумға жұмсақ жарық
            if (i == maxIndex && b.value > 0f && progress > 0.4f) {
                glowPaint.setColor(Util.withAlpha(b.color, 40));
                canvas.drawRoundRect(
                        rect.left - dp(3f), rect.top - dp(3f),
                        rect.right + dp(3f), rect.bottom,
                        radius + dp(3f), radius + dp(3f), glowPaint);
            }

            barPath.reset();
            barPath.addRoundRect(rect, radii, Path.Direction.CW);
            barPaint.setShader(i < shaders.size() ? shaders.get(i) : null);
            if (barPaint.getShader() == null) barPaint.setColor(b.color);
            barPaint.setAlpha(i == pressedIndex ? 200 : 255);
            canvas.drawPath(barPath, barPaint);
            barPaint.setAlpha(255);

            // Таңдалған баған — контур
            if (i == selectedIndex) {
                gridPaint.setColor(Util.withAlpha(b.color, 200));
                gridPaint.setStrokeWidth(dp(1.6f));
                canvas.drawPath(barPath, gridPaint);
                gridPaint.setStrokeWidth(dp(1f));
            }

            // 4. Мән белгісі — БАҒАННЫҢ ҮСТІНДЕ, толық көрінеді
            boolean drawThis = allValuesFit || i == maxIndex;
            if (showValues && drawThis && b.value > 0f && progress > 0.55f) {
                float alpha = Math.min(1f, (progress - 0.55f) / 0.45f);
                valuePaint.setColor(Util.withAlpha(valueColor, (int) (255 * alpha)));
                // descent бағаннан valueGap() жоғары тұрады → мәтіннің төбесі
                // ең биік бағанда дәл paddingTop + breathing room болады
                float baseline = barTop - valueGap() - valueFm.descent;
                canvas.drawText(formatValue(b.value), centerX, baseline, valuePaint);
            }

            // 5. Санат белгісі
            if (showLabels && chartHeight > dp(28f)) {
                labelPaint.setColor(i == selectedIndex
                        ? Util.withAlpha(b.color, 255) : labelColor);
                if (rotated) {
                    canvas.save();
                    float ly = bottom + dp(8f);
                    canvas.translate(centerX, ly);
                    canvas.rotate(-45f);
                    labelPaint.setTextAlign(Paint.Align.RIGHT);
                    canvas.drawText(b.label, 0f, 0f, labelPaint);
                    labelPaint.setTextAlign(Paint.Align.CENTER);
                    canvas.restore();
                } else {
                    Paint.FontMetrics lfm = labelPaint.getFontMetrics();
                    float ly = bottom + dp(8f) - lfm.ascent;
                    canvas.drawText(ellipsize(b.label, slot - dp(3f), labelPaint),
                            centerX, ly, labelPaint);
                }
            }
        }
    }

    private void buildShaders(float top, float bottom) {
        shaders.clear();
        float h = Math.max(dp(2f), bottom - top);
        for (Bar b : bars) {
            shaders.add(new LinearGradient(
                    0f, bottom - h, 0f, bottom,
                    new int[]{Util.withAlpha(b.color, 255), Util.withAlpha(b.color, 150)},
                    new float[]{0f, 1f}, Shader.TileMode.CLAMP));
        }
        shadersDirty = false;
    }

    private String ellipsize(String text, float maxWidth, Paint p) {
        if (maxWidth <= 0f) return "";
        if (p.measureText(text) <= maxWidth) return text;
        String ell = "…";
        float ellW = p.measureText(ell);
        int end = text.length();
        while (end > 0 && p.measureText(text, 0, end) + ellW > maxWidth) end--;
        return end <= 0 ? ell : text.substring(0, end) + ell;
    }

    // ==================================================================
    // Түрту
    // ==================================================================

    private int indexAt(float x, float y) {
        for (int i = 0; i < hitBoxes.size(); i++) {
            RectF r = hitBoxes.get(i);
            if (x >= r.left && x <= r.right && y >= r.top - dp(20f) && y <= r.bottom + dp(20f)) {
                return i;
            }
        }
        return -1;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (bars.isEmpty()) return super.onTouchEvent(event);
        int idx;
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                pressedIndex = indexAt(event.getX(), event.getY());
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                idx = indexAt(event.getX(), event.getY());
                if (idx != pressedIndex) {
                    pressedIndex = idx;
                    invalidate();
                }
                return true;
            case MotionEvent.ACTION_UP:
                idx = indexAt(event.getX(), event.getY());
                pressedIndex = -1;
                if (idx >= 0) {
                    selectedIndex = (selectedIndex == idx) ? -1 : idx;
                    if (listener != null && selectedIndex >= 0) {
                        listener.onBarSelected(bars.get(selectedIndex), selectedIndex);
                    }
                    performClick();
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_CANCEL:
                pressedIndex = -1;
                invalidate();
                return true;
            default:
                return super.onTouchEvent(event);
        }
    }

    @Override
    public boolean performClick() {
        return super.performClick();
    }

    private void updateDescription() {
        if (bars.isEmpty()) {
            setContentDescription(emptyText);
            return;
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < bars.size(); i++) {
            if (i > 0) sb.append(", ");
            sb.append(bars.get(i).label).append(": ").append(formatValue(bars.get(i).value));
        }
        setContentDescription(sb.toString());
    }

    // ==================================================================
    // Ресурстар
    // ==================================================================

    private void cancelAnimator() {
        if (animator != null) {
            animator.cancel();
            animator = null;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        cancelAnimator();
        shaders.clear();
        super.onDetachedFromWindow();
    }

    private float dp(float v) {
        return v * getResources().getDisplayMetrics().density;
    }

    private float sp(float v) {
        return v * getResources().getDisplayMetrics().scaledDensity;
    }

}