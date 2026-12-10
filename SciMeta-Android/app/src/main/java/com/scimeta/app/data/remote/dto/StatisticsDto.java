package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** GET /statistics жауабы. */
public class StatisticsDto {

    @SerializedName("total_publications")
    public int totalPublications;

    @SerializedName("with_embeddings")
    public int withEmbeddings;

    @SerializedName("feedback_count")
    public int feedbackCount;

    @SerializedName("recent_30d")
    public int recent30d;

    @SerializedName("avg_per_day")
    public double avgPerDay;
}