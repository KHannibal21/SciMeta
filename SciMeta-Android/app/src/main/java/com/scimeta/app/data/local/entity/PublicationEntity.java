package com.scimeta.app.data.local.entity;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.room.ColumnInfo;
import androidx.room.Entity;
import androidx.room.Index;
import androidx.room.PrimaryKey;

import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Публикацияның локальды көшірмесі (schema v3). */
@Entity(
        tableName = "publications",
        indices = {
                @Index("serverId"),
                @Index("category"),
                @Index("addedAt"),
                @Index("orderIndex"),
                @Index("favorite")
        }
)
public class PublicationEntity {

    @PrimaryKey
    @NonNull
    public String id = "";

    @Nullable
    public Integer serverId;

    public String filename;
    public String title;
    public List<String> authors = new ArrayList<>();
    public String abstractText;
    public List<String> keywords = new ArrayList<>();
    @Nullable public Integer year;
    public String doi;
    public String language;
    public String journal;
    public String fileType;

    // v3
    public String filePath;
    @ColumnInfo(defaultValue = "0")
    public long fileSizeBytes;

    public String category;
    public double confidence;
    public Map<String, Double> scores = new LinkedHashMap<>();
    public List<Double> embedding;

    public List<Publication.Section> sections = new ArrayList<>();
    public List<String> references = new ArrayList<>();
    public List<Publication.Entity> entities = new ArrayList<>();

    public String summary;
    public String domain;
    public String status;
    public String mlVersion;

    public Map<String, Double> fieldConfidence = new LinkedHashMap<>();
    public Map<String, String> fieldMethods = new LinkedHashMap<>();

    public String notes;
    public boolean favorite;
    public boolean userCorrected;
    public List<String> tags = new ArrayList<>();

    public long addedAt;
    public long updatedAt;
    @Nullable public Long lastViewedAt;
    public int viewCount;

    public int orderIndex;
    public int pageCount;

    @ColumnInfo(defaultValue = "0")
    public boolean pendingUpload;

    @ColumnInfo(defaultValue = "0")
    public boolean pendingDelete;
}