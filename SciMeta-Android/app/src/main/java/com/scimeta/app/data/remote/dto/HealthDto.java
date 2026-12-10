package com.scimeta.app.data.remote.dto;

import java.util.LinkedHashMap;
import java.util.Map;

/** GET /health жауабы. */
public class HealthDto {
    public String status;
    public String version;
    public Map<String, Boolean> models = new LinkedHashMap<>();
}