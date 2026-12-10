package com.scimeta.app.data.local.entity;

import androidx.annotation.NonNull;
import androidx.room.Entity;
import androidx.room.PrimaryKey;

/** Іздеу тарихы. */
@Entity(tableName = "search_history")
public class SearchHistoryEntity {

    @PrimaryKey
    @NonNull
    public String query = "";

    public long usedAt;
}