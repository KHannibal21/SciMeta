package com.scimeta.app.data.remote.dto;

import com.google.gson.annotations.SerializedName;

/** POST /backup жауабы. */
public class BackupDto {
    public Boolean success;

    @SerializedName("backup_path")
    public String backupPath;

    public String message;
}