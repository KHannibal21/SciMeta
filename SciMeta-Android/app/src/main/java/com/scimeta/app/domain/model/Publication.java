package com.scimeta.app.domain.model;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Публикацияның UI/domain моделі. */
public class Publication {

    public String id;
    public Integer serverId;
    public String filename;
    public String title;
    public List<String> authors = new ArrayList<>();
    public String abstractText;
    public List<String> keywords = new ArrayList<>();
    public Integer year;
    public String doi;
    public String language;
    public String journal;
    public String fileType;

    /** Жергілікті тұрақты құжат жолы (filesDir/documents/...). */
    public String filePath;
    public long fileSizeBytes;

    public String category;
    public double confidence;
    public Map<String, Double> scores = new LinkedHashMap<>();
    public List<Double> embedding;

    public List<Section> sections = new ArrayList<>();
    public List<String> references = new ArrayList<>();
    public List<Entity> entities = new ArrayList<>();

    public String summary;
    public String domain;
    public String status;
    public String mlVersion;

    public Map<String, Double> fieldConfidence = new LinkedHashMap<>();
    public Map<String, String> fieldMethods = new LinkedHashMap<>();

    public String notes;
    public boolean favorite;
    public boolean userCorrected;
    public List<String> tags = new ArrayList<>();

    public long addedAt;
    public long updatedAt;
    public Long lastViewedAt;
    public int viewCount;

    public int order;
    public int pageCount;

    public static class Section {
        public String number;
        public String title;
        public int level;

        public Section() { }

        public Section(String number, String title, int level) {
            this.number = number;
            this.title = title;
            this.level = level;
        }
    }

    public static class Entity {
        public String text;
        public String type;

        public Entity() { }

        public Entity(String text, String type) {
            this.text = text;
            this.type = type;
        }
    }

    public boolean hasDocument() {
        return filePath != null && !filePath.trim().isEmpty();
    }

    public Publication copy() {
        Publication p = new Publication();
        p.id = id;
        p.serverId = serverId;
        p.filename = filename;
        p.title = title;
        p.authors = new ArrayList<>(authors);
        p.abstractText = abstractText;
        p.keywords = new ArrayList<>(keywords);
        p.year = year;
        p.doi = doi;
        p.language = language;
        p.journal = journal;
        p.fileType = fileType;
        p.filePath = filePath;
        p.fileSizeBytes = fileSizeBytes;
        p.category = category;
        p.confidence = confidence;
        p.scores = new LinkedHashMap<>(scores);
        p.embedding = embedding == null ? null : new ArrayList<>(embedding);
        p.sections = new ArrayList<>(sections);
        p.references = new ArrayList<>(references);
        p.entities = new ArrayList<>(entities);
        p.summary = summary;
        p.domain = domain;
        p.status = status;
        p.mlVersion = mlVersion;
        p.fieldConfidence = new LinkedHashMap<>(fieldConfidence);
        p.fieldMethods = new LinkedHashMap<>(fieldMethods);
        p.notes = notes;
        p.favorite = favorite;
        p.userCorrected = userCorrected;
        p.tags = new ArrayList<>(tags);
        p.addedAt = addedAt;
        p.updatedAt = updatedAt;
        p.lastViewedAt = lastViewedAt;
        p.viewCount = viewCount;
        p.order = order;
        p.pageCount = pageCount;
        return p;
    }

    public boolean matches(String q) {
        if (q == null || q.trim().isEmpty()) return true;
        String needle = q.toLowerCase().trim();
        if (contains(title, needle)) return true;
        if (contains(abstractText, needle)) return true;
        if (contains(doi, needle)) return true;
        if (contains(category, needle)) return true;
        if (contains(journal, needle)) return true;
        if (contains(notes, needle)) return true;
        for (String a : authors) if (contains(a, needle)) return true;
        for (String k : keywords) if (contains(k, needle)) return true;
        for (String t : tags) if (contains(t, needle)) return true;
        return false;
    }

    private static boolean contains(String hay, String needle) {
        return hay != null && hay.toLowerCase().contains(needle);
    }
}