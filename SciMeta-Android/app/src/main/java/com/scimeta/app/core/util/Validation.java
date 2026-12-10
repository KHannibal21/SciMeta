package com.scimeta.app.core.util;

import com.scimeta.app.R;

import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;

/**
 * Пайдаланушы енгізген деректерді тексеру (талап 2).
 * Әдістер қате хабарламасының ресурс ID-ын қайтарады, қате болмаса — null.
 */
public final class Validation {

    public static final int MIN_TITLE = 3;
    public static final int MAX_TITLE = 500;
    public static final int MAX_ABSTRACT = 8000;
    public static final int MIN_YEAR = 1900;

    private Validation() { }

    public static Integer titleError(String title) {
        String t = title == null ? "" : title.trim();
        if (t.isEmpty()) return R.string.validation_title_required;
        if (t.length() < MIN_TITLE) return R.string.validation_title_short;
        if (t.length() > MAX_TITLE) return R.string.validation_title_long;
        return null;
    }

    public static Integer yearError(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) return null; // жыл міндетті емес
        int max = Calendar.getInstance().get(Calendar.YEAR) + 1;
        try {
            int y = Integer.parseInt(s);
            if (y < MIN_YEAR || y > max) return R.string.validation_year_invalid;
            return null;
        } catch (NumberFormatException e) {
            return R.string.validation_year_invalid;
        }
    }

    public static Integer abstractError(String text) {
        if (text != null && text.length() > MAX_ABSTRACT) {
            return R.string.validation_abstract_long;
        }
        return null;
    }

    /** Авторлар жолын тізімге айналдыру (үтір / нүктелі үтір). */
    public static List<String> parseAuthors(String raw) {
        List<String> out = new ArrayList<>();
        if (raw == null) return out;
        for (String part : raw.split("[,;]")) {
            String v = part.trim();
            if (!v.isEmpty() && !out.contains(v)) out.add(v);
        }
        return out;
    }

    public static Integer parseYearOrNull(String raw) {
        try {
            return Integer.parseInt(raw.trim());
        } catch (Exception e) {
            return null;
        }
    }
}