package com.scimeta.app.data.local.db;

import androidx.room.TypeConverter;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.reflect.TypeToken;
import com.scimeta.app.domain.model.Publication;

import java.lang.reflect.Type;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Room ↔ JSON түрлендіргіштері.
 * ЕСКЕРТУ: әр тип жұбы үшін БІР ғана конвертер болуы керек,
 * әйтпесе Room "Multiple methods define the same conversion" қатесін береді.
 */
public class Converters {

    private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();

    private static final Type STR_LIST = new TypeToken<List<String>>() { }.getType();
    private static final Type SECTIONS =
            new TypeToken<List<Publication.Section>>() { }.getType();
    private static final Type ENTITIES =
            new TypeToken<List<Publication.Entity>>() { }.getType();
    private static final Type DOUBLE_MAP =
            new TypeToken<Map<String, Double>>() { }.getType();
    private static final Type STRING_MAP =
            new TypeToken<Map<String, String>>() { }.getType();
    private static final Type DOUBLE_LIST = new TypeToken<List<Double>>() { }.getType();

    // ---- List<String> ----
    @TypeConverter
    public static String fromStringList(List<String> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static List<String> toStringList(String value) {
        if (value == null || value.isEmpty()) return new ArrayList<>();
        List<String> out = GSON.fromJson(value, STR_LIST);
        return out == null ? new ArrayList<>() : out;
    }

    // ---- List<Publication.Section> ----
    @TypeConverter
    public static String fromSections(List<Publication.Section> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static List<Publication.Section> toSections(String value) {
        if (value == null || value.isEmpty()) return new ArrayList<>();
        List<Publication.Section> out = GSON.fromJson(value, SECTIONS);
        return out == null ? new ArrayList<>() : out;
    }

    // ---- List<Publication.Entity> ----
    @TypeConverter
    public static String fromEntities(List<Publication.Entity> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static List<Publication.Entity> toEntities(String value) {
        if (value == null || value.isEmpty()) return new ArrayList<>();
        List<Publication.Entity> out = GSON.fromJson(value, ENTITIES);
        return out == null ? new ArrayList<>() : out;
    }

    // ---- Map<String, Double> (scores + fieldConfidence) ----
    @TypeConverter
    public static String fromDoubleMap(Map<String, Double> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static Map<String, Double> toDoubleMap(String value) {
        if (value == null || value.isEmpty()) return new LinkedHashMap<>();
        Map<String, Double> out = GSON.fromJson(value, DOUBLE_MAP);
        return out == null ? new LinkedHashMap<>() : out;
    }

    // ---- Map<String, String> (fieldMethods) ----
    @TypeConverter
    public static String fromStringMap(Map<String, String> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static Map<String, String> toStringMap(String value) {
        if (value == null || value.isEmpty()) return new LinkedHashMap<>();
        Map<String, String> out = GSON.fromJson(value, STRING_MAP);
        return out == null ? new LinkedHashMap<>() : out;
    }

    // ---- List<Double> (embedding) ----
    @TypeConverter
    public static String fromDoubleList(List<Double> value) {
        return value == null ? null : GSON.toJson(value);
    }

    @TypeConverter
    public static List<Double> toDoubleList(String value) {
        if (value == null || value.isEmpty()) return null;
        return GSON.fromJson(value, DOUBLE_LIST);
    }
}