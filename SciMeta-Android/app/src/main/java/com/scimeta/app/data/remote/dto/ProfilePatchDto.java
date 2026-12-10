package com.scimeta.app.data.remote.dto;

/**
 * PATCH /auth/profile.
 * Gson null өрістерді жібермейді → сервер оларды «өзгертілмеді» деп санайды.
 * Атын тазалау үшін бос жол ("") жіберіледі.
 */
public class ProfilePatchDto {

    public String display_name;
    public String email;
    public String current_password;

    public ProfilePatchDto(String displayName, String email, String currentPassword) {
        this.display_name = displayName;
        this.email = email;
        this.current_password = currentPassword;
    }
}