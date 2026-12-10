package com.scimeta.app.core.util;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Color;
import android.view.View;

import androidx.annotation.ColorInt;

import com.google.android.material.snackbar.Snackbar;
import com.scimeta.app.R;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** Ортақ көмекшілер. Insets логикасы → Insets.java */
public final class Util {

    private Util() { }

    public static String join(List<String> values, String sep) {
        if (values == null || values.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < values.size(); i++) {
            if (i > 0) sb.append(sep);
            sb.append(values.get(i));
        }
        return sb.toString();
    }

    public static String formatDate(long millis) {
        return new SimpleDateFormat("dd MMM yyyy", Locale.getDefault())
                .format(new Date(millis));
    }

    public static String formatDateTime(long millis) {
        return new SimpleDateFormat("dd MMM yyyy, HH:mm", Locale.getDefault())
                .format(new Date(millis));
    }

    public static String kb(long bytes) {
        return String.format(Locale.US, "%.1f", bytes / 1024f);
    }

    public static String percent(double v) {
        return Math.round(v * 100) + "%";
    }

    public static String safe(String s) {
        return s == null ? "" : s;
    }

    public static String extension(String name) {
        if (name == null) return "";
        int i = name.lastIndexOf('.');
        return i < 0 ? "" : name.substring(i + 1).toLowerCase(Locale.US);
    }

    public static String stripExtension(String name) {
        if (name == null) return "";
        int i = name.lastIndexOf('.');
        return i <= 0 ? name : name.substring(0, i);
    }

    @ColorInt
    public static int withAlpha(@ColorInt int color, int alpha) {
        return Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color));
    }

    public static void copy(Context ctx, String label, String text) {
        ClipboardManager cm =
                (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) cm.setPrimaryClip(ClipData.newPlainText(label, text));
    }

    /**
     * Snackbar. Anchor көрінбейтін болса (клавиатура ашық → bottomNav GONE),
     * anchor қолданылмайды — әйтпесе Snackbar қате орналасады.
     */
    public static Snackbar snack(View anchor, View navAnchor, String text) {
        Snackbar sb = Snackbar.make(anchor, text, Snackbar.LENGTH_LONG);
        if (navAnchor != null
                && navAnchor.getVisibility() == View.VISIBLE
                && navAnchor.getHeight() > 0) {
            sb.setAnchorView(navAnchor);
        }
        sb.setBackgroundTint(anchor.getContext().getColor(R.color.sm_ink_600));
        sb.setTextColor(anchor.getContext().getColor(R.color.sm_paper_100));
        sb.setActionTextColor(anchor.getContext().getColor(R.color.sm_lime_500));
        return sb;
    }

    // ------------------------------------------------------------------
    // Кері үйлесімділік (ескі шақырулар бұзылмауы үшін)
    // ------------------------------------------------------------------

    /** @deprecated қолданыңыз {@link Insets#apply(View, int)} */
    @Deprecated
    public static void applyTopInset(View v) {
        Insets.apply(v, Insets.TOP | Insets.HORIZONTAL);
    }

    /** @deprecated қолданыңыз {@link Insets#apply(View, int)} */
    @Deprecated
    public static void applyBottomInset(View v) {
        Insets.apply(v, Insets.BOTTOM | Insets.HORIZONTAL);
    }

    /** @deprecated қолданыңыз {@link Insets#apply(View, int)} */
    @Deprecated
    public static void applyVerticalInsets(View v) {
        Insets.apply(v, Insets.ALL | Insets.IME);
    }
}