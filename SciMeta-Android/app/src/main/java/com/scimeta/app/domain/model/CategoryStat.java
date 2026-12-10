package com.scimeta.app.domain.model;

/** Категория бойынша агрегация нәтижесі (талап 3 — объектілермен жұмыс). */
public class CategoryStat {

    public final String category;
    public final int total;
    public final int favorites;
    public final double averageConfidence;

    public CategoryStat(String category, int total, int favorites, double averageConfidence) {
        this.category = category;
        this.total = total;
        this.favorites = favorites;
        this.averageConfidence = averageConfidence;
    }

    public int getNonFavorites() {
        return total - favorites;
    }
}