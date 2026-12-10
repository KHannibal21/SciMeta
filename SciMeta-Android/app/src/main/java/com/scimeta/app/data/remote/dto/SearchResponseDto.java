package com.scimeta.app.data.remote.dto;

import java.util.ArrayList;
import java.util.List;

/** POST /search жауабы. */
public class SearchResponseDto {

    public List<Item> results = new ArrayList<>();

    public static class Item {
        public Integer serverId;
        public Double similarity;
        public String title;
    }
}