package com.scimeta.app.core.util;

import android.graphics.Rect;
import android.view.View;
import android.view.ViewGroup;

import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.scimeta.app.R;

/**
 * Жүйелік барлар мен клавиатураға арналған отступтар (edge-to-edge).
 *
 * НЕГІЗГІ ЕРЕЖЕЛЕР:
 *   1. Бір view — бір listener. Бірнеше рет шақыру қауіпсіз (base padding сақталады).
 *   2. Insets-ті тек экран шетіне тиетін СЫРТҚЫ контейнер қолданады.
 *      Ішкі фрагменттер insets қолданбайды — әйтпесе отступ екі еселенеді.
 *   3. Material BottomNavigationView өз inset-ін өзі қосады, бірақ біздің
 *      listener оны ауыстырады → екі еселену жоқ.
 */
public final class Insets {

    public static final int TOP = 1;
    public static final int BOTTOM = 1 << 1;
    public static final int LEFT = 1 << 2;
    public static final int RIGHT = 1 << 3;
    /** Клавиатураны да есепке алу (BOTTOM бірге қолданылады). */
    public static final int IME = 1 << 4;

    public static final int HORIZONTAL = LEFT | RIGHT;
    public static final int VERTICAL = TOP | BOTTOM;
    public static final int ALL = TOP | BOTTOM | LEFT | RIGHT;
    /** Toolbar: статус-бар + бүйірлік вырез. */
    public static final int TOOLBAR = TOP | HORIZONTAL;
    /** Төменгі панель: навбар + клавиатура + бүйірлік вырез. */
    public static final int BOTTOM_BAR = BOTTOM | HORIZONTAL | IME;

    private Insets() { }

    // ------------------------------------------------------------------
    // Негізгі API
    // ------------------------------------------------------------------

    public static void apply(View v, int sides) {
        apply(v, sides, 0, 0);
    }

    /**
     * @param extraTopDp    insets-ке қосымша үстіңгі отступ (dp)
     * @param extraBottomDp insets-ке қосымша төменгі отступ (dp)
     */
    public static void apply(View v, int sides, int extraTopDp, int extraBottomDp) {
        if (v == null) return;
        final Rect base = basePadding(v);
        final int extraTop = dp(v, extraTopDp);
        final int extraBottom = dp(v, extraBottomDp);

        ViewCompat.setOnApplyWindowInsetsListener(v, (view, insets) -> {
            androidx.core.graphics.Insets bars = insets.getInsets(
                    WindowInsetsCompat.Type.systemBars()
                            | WindowInsetsCompat.Type.displayCutout());
            androidx.core.graphics.Insets keyboard =
                    insets.getInsets(WindowInsetsCompat.Type.ime());

            int bottomInset = (sides & BOTTOM) != 0 ? bars.bottom : 0;
            if ((sides & IME) != 0) {
                bottomInset = Math.max(bottomInset, keyboard.bottom);
            }

            int left = base.left + ((sides & LEFT) != 0 ? bars.left : 0);
            int top = base.top + ((sides & TOP) != 0 ? bars.top : 0) + extraTop;
            int right = base.right + ((sides & RIGHT) != 0 ? bars.right : 0);
            int bottom = base.bottom + bottomInset + extraBottom;

            setPaddingIfChanged(view, left, top, right, bottom);
            // Insets-ті жұтпаймыз — басқа view-лар да оқи алады
            return insets;
        });

        ViewCompat.requestApplyInsets(v);
    }

    /** Скролл тізімі: төменгі inset + қосымша отступ, clipToPadding өшіріледі. */
    public static void scrollBottom(View v, int extraBottomDp) {
        apply(v, BOTTOM | HORIZONTAL, 0, extraBottomDp);
        if (v instanceof ViewGroup) {
            ((ViewGroup) v).setClipToPadding(false);
        }
    }

    /** Тек бүйірлік отступтар (landscape cutout). */
    public static void horizontal(View v) {
        apply(v, HORIZONTAL);
    }

    // ------------------------------------------------------------------
    // Көмекшілер
    // ------------------------------------------------------------------

    /** Базовый padding — бір рет сақталады, кейін өзгерістерден қорғалған. */
    private static Rect basePadding(View v) {
        Object tag = v.getTag(R.id.tag_base_padding);
        if (tag instanceof Rect) return (Rect) tag;
        Rect r = new Rect(
                v.getPaddingLeft(), v.getPaddingTop(),
                v.getPaddingRight(), v.getPaddingBottom());
        v.setTag(R.id.tag_base_padding, r);
        return r;
    }

    private static void setPaddingIfChanged(View v, int l, int t, int r, int b) {
        if (v.getPaddingLeft() == l && v.getPaddingTop() == t
                && v.getPaddingRight() == r && v.getPaddingBottom() == b) {
            return;
        }
        v.setPadding(l, t, r, b);
    }

    public static int dp(View v, int value) {
        if (value == 0) return 0;
        return Math.round(value * v.getResources().getDisplayMetrics().density);
    }

    /** Кез келген view үшін ағымдағы бар inset-терін оқу (listener орнатпай). */
    public static androidx.core.graphics.Insets barsOf(View v) {
        WindowInsetsCompat root = ViewCompat.getRootWindowInsets(v);
        if (root == null) return androidx.core.graphics.Insets.NONE;
        return root.getInsets(WindowInsetsCompat.Type.systemBars()
                | WindowInsetsCompat.Type.displayCutout());
    }

    public static boolean isKeyboardVisible(View v) {
        WindowInsetsCompat root = ViewCompat.getRootWindowInsets(v);
        return root != null && root.isVisible(WindowInsetsCompat.Type.ime());
    }
}