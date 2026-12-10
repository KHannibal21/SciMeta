package com.scimeta.app.data.remote.dto;

/** GET /publications элементі. */
public class PublicationListItemDto {
    public Integer id;
    public Integer serverId;
    public String filename;
    public String title;
    public MetadataDto metadata;
    public String createdAt;
    public String updatedAt;
    public Boolean deleted;
}