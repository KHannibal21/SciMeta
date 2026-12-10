package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** POST /train сұранысы. */
public class TrainRequestDto {

    @SerializedName("use_feedback")
    public boolean useFeedback = true;

    public int epochs = 2;

    @SerializedName("additional_csv")
    public String additionalCsv;
}