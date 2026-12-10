package com.scimeta.app.data.remote.dto;

/** POST /search сұранысы. */
public class SearchRequestDto {

    public String query;
    public int limit;

    public SearchRequestDto(String query, int limit) {
        this.query = query;
        this.limit = limit;
    }
}