package com.scimeta.app.data.remote.dto;

/** DELETE /metadata/{id} жауабы. */
public class DeleteResponseDto {
    public Boolean success;
    public Integer deleted;
    public Boolean hard;
    public String message;
}