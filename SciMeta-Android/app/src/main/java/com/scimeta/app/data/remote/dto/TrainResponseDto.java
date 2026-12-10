package com.scimeta.app.data.remote.dto;

import java.util.Map;

/** POST /train жауабы. */
public class TrainResponseDto {
    public Boolean success;
    public Integer samples;
    public Map<String, Object> metrics;
    public String message;
}