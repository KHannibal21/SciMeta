package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** GET /ml/status жауабы. */
public class MLStatusDto {

    @SerializedName("bert_classifier")
    public Model bertClassifier;

    public Model keybert;
    public Model spacy;
    public Model embedder;

    @SerializedName("fallback_tfidf")
    public Model fallbackTfidf;

    public static class Model {
        public Boolean loaded;

        @SerializedName("model_path")
        public String modelPath;

        public Boolean exists;
        public Boolean available;
        public String model;
    }
}