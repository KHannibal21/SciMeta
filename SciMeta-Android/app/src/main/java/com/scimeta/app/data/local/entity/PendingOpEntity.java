package com.scimeta.app.data.local.entity;

import androidx.annotation.NonNull;
import androidx.room.Entity;
import androidx.room.Index;
import androidx.room.PrimaryKey;

/** Offline кезек: желі қайтқанда SyncWorker орындайды. */
@Entity(tableName = "pending_ops", indices = {@Index("createdAt")})
public class PendingOpEntity {

    public static final String KIND_UPLOAD = "UPLOAD";
    public static final String KIND_DELETE = "DELETE";
    public static final String KIND_PATCH = "PATCH";
    public static final String KIND_FEEDBACK = "FEEDBACK";

    @PrimaryKey(autoGenerate = true)
    public long id;

    @NonNull
    public String kind = "";

    public String payload;
    public long createdAt;
    public int attempts;
    public String lastError;
}