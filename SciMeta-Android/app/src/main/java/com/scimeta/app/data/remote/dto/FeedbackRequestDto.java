package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** POST /feedback сұранысы. */
public class FeedbackRequestDto {

    @SerializedName("publication_id")
    public int publicationId;

    @SerializedName("corrected_label")
    public String correctedLabel;

    public FeedbackRequestDto(int publicationId, String correctedLabel) {
        this.publicationId = publicationId;
        this.correctedLabel = correctedLabel;
    }
}