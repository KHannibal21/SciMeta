package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** POST /feedback жауабы. */
public class FeedbackResponseDto {
    public Boolean success;

    @SerializedName("feedback_id")
    public Integer feedbackId;

    public String message;
}