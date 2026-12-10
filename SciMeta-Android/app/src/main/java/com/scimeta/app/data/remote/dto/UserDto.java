package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

public class UserDto {
    public int id;
    public String email;

    @SerializedName("display_name")
    public String displayName;

    @SerializedName("created_at")
    public String createdAt;
}