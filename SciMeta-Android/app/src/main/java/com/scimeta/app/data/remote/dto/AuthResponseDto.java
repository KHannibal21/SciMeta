package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

public class AuthResponseDto {
    public String token;

    @SerializedName("expires_at")
    public String expiresAt;

    public UserDto user;
}