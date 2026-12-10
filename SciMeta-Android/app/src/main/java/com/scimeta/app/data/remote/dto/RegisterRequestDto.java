package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

public class RegisterRequestDto {
    public String email;
    public String password;

    @SerializedName("display_name")
    public String displayName;

    public RegisterRequestDto(String email, String password, String displayName) {
        this.email = email;
        this.password = password;
        this.displayName = displayName;
    }
}