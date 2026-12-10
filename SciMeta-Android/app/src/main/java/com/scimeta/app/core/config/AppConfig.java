package com.scimeta.app.core.config;

import com.scimeta.app.R;

import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class AppConfig {

    private AppConfig() { }

    public static final long MAX_FILE_BYTES = 100L * 1024 * 1024;

    public static final List<String> SUPPORTED_EXT =
            Arrays.asList("pdf", "docx", "doc", "txt", "md", "text", "rst");

    public static final List<String> CATEGORIES = Arrays.asList(
            "Computer Science", "Artificial Intelligence", "Machine Learning",
            "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
            "Mathematics", "Social Sciences", "Environmental Science",
            "Economics", "Psychology", "Education"
    );

    private static final Map<String, Integer> COLORS = new LinkedHashMap<>();
    private static final Map<String, Integer> LABELS = new LinkedHashMap<>();
    private static final Map<String, String> MONOGRAMS = new LinkedHashMap<>();

    static {
        put("Computer Science", R.color.cat_cs, R.string.cat_cs, "CS");
        put("Artificial Intelligence", R.color.cat_ai, R.string.cat_ai, "AI");
        put("Machine Learning", R.color.cat_ml, R.string.cat_ml, "ML");
        put("Biology", R.color.cat_bio, R.string.cat_bio, "BI");
        put("Medicine", R.color.cat_med, R.string.cat_med, "MD");
        put("Physics", R.color.cat_phys, R.string.cat_phys, "PH");
        put("Chemistry", R.color.cat_chem, R.string.cat_chem, "CH");
        put("Engineering", R.color.cat_eng, R.string.cat_eng, "EN");
        put("Mathematics", R.color.cat_math, R.string.cat_math, "MA");
        put("Social Sciences", R.color.cat_soc, R.string.cat_soc, "SO");
        put("Environmental Science", R.color.cat_env, R.string.cat_env, "EV");
        put("Economics", R.color.cat_econ, R.string.cat_econ, "EC");
        put("Psychology", R.color.cat_psy, R.string.cat_psy, "PS");
        put("Education", R.color.cat_edu, R.string.cat_edu, "ED");
    }

    private static void put(String key, int color, int label, String mono) {
        COLORS.put(key, color);
        LABELS.put(key, label);
        MONOGRAMS.put(key, mono);
    }

    public static int colorRes(String category) {
        Integer v = COLORS.get(category);
        return v == null ? R.color.cat_unknown : v;
    }

    public static int labelRes(String category) {
        Integer v = LABELS.get(category);
        return v == null ? R.string.cat_unknown : v;
    }

    public static String monogram(String category) {
        String v = MONOGRAMS.get(category);
        return v == null ? "??" : v;
    }
}