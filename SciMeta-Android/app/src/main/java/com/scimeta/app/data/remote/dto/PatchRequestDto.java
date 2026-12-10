package com.scimeta.app.data.remote.dto;

/** PATCH /metadata/{id} — backend `{"metadata": {...}}` күтеді. */
public class PatchRequestDto {

    public MetadataDto metadata;

    public PatchRequestDto(MetadataDto metadata) {
        this.metadata = metadata;
    }
}