package com.scimeta.app.data;

import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.domain.model.CategoryStat;
import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Коллекциялармен жұмыс (талап 3):
 *   HashMap  — категория → есептегіштер
 *   HashSet  — бірегей категориялар / авторлар
 *   ArrayList — сұрыпталған нәтиже тізімі
 */
public final class CategoryStatsCalculator {

    private CategoryStatsCalculator() { }

    /** HashMap + HashSet + ArrayList қолданылатын агрегация. */
    public static List<CategoryStat> compute(List<Publication> publications) {
        Map<String, int[]> counters = new HashMap<>();      // [total, favorites]
        Map<String, Double> confidenceSum = new HashMap<>();
        Set<String> seenCategories = new HashSet<>();

        for (Publication p : publications) {
            String cat = p.category == null ? "Unclassified" : p.category;
            seenCategories.add(cat);

            int[] c = counters.get(cat);
            if (c == null) {
                c = new int[]{0, 0};
                counters.put(cat, c);
            }
            c[0]++;
            if (p.favorite) c[1]++;

            Double sum = confidenceSum.get(cat);
            confidenceSum.put(cat, (sum == null ? 0d : sum) + p.confidence);
        }

        List<CategoryStat> result = new ArrayList<>();
        for (String cat : seenCategories) {
            int[] c = counters.get(cat);
            double sum = confidenceSum.get(cat) == null ? 0d : confidenceSum.get(cat);
            double avg = c[0] == 0 ? 0d : sum / c[0];
            result.add(new CategoryStat(cat, c[0], c[1], avg));
        }

        // Категория саны көп болса — алдымен көп мақаласы барлар
        result.sort((a, b) -> {
            int cmp = Integer.compare(b.total, a.total);
            return cmp != 0 ? cmp : a.category.compareToIgnoreCase(b.category);
        });
        return result;
    }

    /** Барлық бірегей авторлар (HashSet). */
    public static Set<String> uniqueAuthors(List<Publication> publications) {
        Set<String> authors = new HashSet<>();
        for (Publication p : publications) authors.addAll(p.authors);
        return authors;
    }

    /** AppConfig тізімінде бар, бірақ деректерде жоқ категориялар. */
    public static List<String> emptyCategories(List<Publication> publications) {
        Set<String> present = new HashSet<>();
        for (Publication p : publications) {
            if (p.category != null) present.add(p.category);
        }
        List<String> empty = new ArrayList<>();
        for (String cat : AppConfig.CATEGORIES) {
            if (!present.contains(cat)) empty.add(cat);
        }
        return empty;
    }
}