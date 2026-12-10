package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

public class ChangePasswordDto {
    @SerializedName("old_password")
    public String oldPassword;

    @SerializedName("new_password")
    public String newPassword;

    public ChangePasswordDto(String oldPassword, String newPassword) {
        this.oldPassword = oldPassword;
        this.newPassword = newPassword;
    }
}