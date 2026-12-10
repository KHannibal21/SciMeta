package com.scimeta.app.data;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Offline кілт сөз шығару (жиілік + stop words). */
final class Keywords {

    private static final List<String> STOP = Arrays.asList(
            "the", "and", "for", "with", "that", "this", "from", "which", "into",
            "are", "was", "were", "our", "their", "using", "based", "over", "under",
            "или", "для", "что", "как", "это", "және", "мен", "үшін", "бұл", "олар");

    private Keywords() { }

    static List<String> of(String text) {
        Map<String, Integer> freq = new LinkedHashMap<>();
        if (text != null) {
            for (String t : text.toLowerCase(Locale.ROOT).split("[^\\p{L}\\p{Nd}]+")) {
                if (t.length() < 5 || STOP.contains(t)) continue;
                Integer n = freq.get(t);
                freq.put(t, n == null ? 1 : n + 1);
            }
        }
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(freq.entrySet());
        sorted.sort((a, b) -> Integer.compare(b.getValue(), a.getValue()));
        List<String> out = new ArrayList<>();
        for (int i = 0; i < Math.min(8, sorted.size()); i++) out.add(sorted.get(i).getKey());
        return out;
    }
}