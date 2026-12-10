package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Backend PublicationMetadata контрактісі. */
public class MetadataDto {

    public String filename;
    public String title;
    public List<String> authors = new ArrayList<>();

    @SerializedName("abstract")
    public String abstractText;

    public List<String> keywords = new ArrayList<>();
    public List<SectionDto> sections = new ArrayList<>();
    public List<String> references = new ArrayList<>();

    @SerializedName("num_references")
    public Integer numReferences;

    public String doi;
    public String language;
    public Integer year;
    public ClassificationDto classification;
    public List<Double> embedding;
    public List<EntityDto> entities = new ArrayList<>();
    public String summary;
    public String domain;
    public String status;
    public String journal;

    @SerializedName("ml_version")
    public String mlVersion;

    @SerializedName("_confidence")
    public Map<String, Double> confidence = new LinkedHashMap<>();

    @SerializedName("_methods")
    public Map<String, String> methods = new LinkedHashMap<>();

    public static class SectionDto {
        public String number;
        public String title;
        public String content;
        public Integer level;
    }

    public static class EntityDto {
        public String text;
        public String type;
        public Double score;
    }

    public static class ClassificationDto {
        public String label;
        public Double confidence;
        public Map<String, Double> scores;

        @SerializedName("model_used")
        public String modelUsed;

        @SerializedName("user_corrected")
        public Boolean userCorrected;
    }
}