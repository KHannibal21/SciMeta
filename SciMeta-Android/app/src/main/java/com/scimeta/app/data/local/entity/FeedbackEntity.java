package com.scimeta.app.data.local.entity;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.room.ColumnInfo;
import androidx.room.Entity;
import androidx.room.Index;
import androidx.room.PrimaryKey;

/** Пайдаланушы категория түзетуі (adaptive learning). */
@Entity(
        tableName = "feedback",
        indices = {@Index("publicationId"), @Index("synced")}
)
public class FeedbackEntity {

    @PrimaryKey(autoGenerate = true)
    public long id;

    @NonNull
    public String publicationId = "";

    @Nullable
    public Integer serverPublicationId;

    public String originalLabel;
    public String correctedLabel;
    public String textSnippet;
    public long createdAt;

    @ColumnInfo(defaultValue = "0")
    public boolean synced;
}