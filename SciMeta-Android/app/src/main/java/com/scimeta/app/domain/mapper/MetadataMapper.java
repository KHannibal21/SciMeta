package com.scimeta.app.domain.mapper;

import com.scimeta.app.data.local.entity.PublicationEntity;
import com.scimeta.app.data.remote.dto.MetadataDto;
import com.scimeta.app.data.remote.dto.PublicationListItemDto;
import com.scimeta.app.data.remote.dto.UploadResponseDto;
import com.scimeta.app.domain.model.Publication;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;

/** DTO ⇄ Entity ⇄ Domain түрлендірулері. */
public final class MetadataMapper {

    private MetadataMapper() { }

    // ---------- DTO → Domain ----------

    public static Publication fromUpload(UploadResponseDto dto, String localId, String filename) {
        Publication p = baseFromMetadata(dto.metadata, filename);
        p.id = localId;
        p.serverId = dto.id;
        p.filename = dto.filename != null ? dto.filename : filename;
        p.status = "published";
        return p;
    }

    public static Publication fromListItem(PublicationListItemDto dto, String localId) {
        Publication p = baseFromMetadata(dto.metadata, dto.filename);
        p.id = localId;
        p.serverId = dto.serverId != null ? dto.serverId : dto.id;
        p.addedAt = parseIso(dto.createdAt, System.currentTimeMillis());
        p.updatedAt = parseIso(dto.updatedAt, p.addedAt);
        return p;
    }

    public static Publication baseFromMetadata(MetadataDto md, String filename) {
        Publication p = new Publication();
        long now = System.currentTimeMillis();
        p.addedAt = now;
        p.updatedAt = now;
        p.filename = filename;
        p.fileType = extensionOf(filename);
        p.status = "published";

        if (md == null) {
            p.title = filename == null ? "Untitled" : stripExtension(filename);
            return p;
        }

        p.title = md.title != null && !md.title.trim().isEmpty()
                ? md.title
                : (filename == null ? "Untitled" : stripExtension(filename));
        p.authors = md.authors != null ? new ArrayList<>(md.authors) : new ArrayList<>();
        p.abstractText = md.abstractText == null ? "" : md.abstractText;
        p.keywords = md.keywords != null ? new ArrayList<>(md.keywords) : new ArrayList<>();
        p.references = md.references != null
                ? new ArrayList<>(md.references) : new ArrayList<>();
        p.year = md.year;
        p.doi = md.doi;
        p.language = md.language;
        p.journal = md.journal;
        p.summary = md.summary;
        p.domain = md.domain;
        if (md.status != null) p.status = md.status;
        p.mlVersion = md.mlVersion;

        if (md.sections != null) {
            for (MetadataDto.SectionDto s : md.sections) {
                if (s == null || s.title == null) continue;
                p.sections.add(new Publication.Section(
                        s.number, s.title, s.level == null ? 1 : s.level));
            }
        }
        if (md.entities != null) {
            for (MetadataDto.EntityDto e : md.entities) {
                if (e == null || e.text == null || e.type == null) continue;
                p.entities.add(new Publication.Entity(e.text, e.type));
            }
        }
        if (md.classification != null) {
            p.category = md.classification.label;
            p.confidence = md.classification.confidence == null
                    ? 0d : md.classification.confidence;
            p.userCorrected = Boolean.TRUE.equals(md.classification.userCorrected);
            if (md.classification.scores != null) {
                p.scores = new LinkedHashMap<>(md.classification.scores);
            }
        }
        if (md.embedding != null && !md.embedding.isEmpty()) {
            p.embedding = new ArrayList<>(md.embedding);
        }
        if (md.confidence != null) p.fieldConfidence = new LinkedHashMap<>(md.confidence);
        if (md.methods != null) p.fieldMethods = new LinkedHashMap<>(md.methods);
        return p;
    }

    // ---------- Domain → DTO ----------

    public static MetadataDto toMetadata(Publication p) {
        MetadataDto md = new MetadataDto();
        md.filename = p.filename;
        md.title = p.title;
        md.authors = new ArrayList<>(p.authors);
        md.abstractText = p.abstractText;
        md.keywords = new ArrayList<>(p.keywords);
        md.references = new ArrayList<>(p.references);
        md.numReferences = p.references.size();
        md.doi = p.doi;
        md.language = p.language;
        md.year = p.year;
        md.summary = p.summary;
        md.domain = p.domain;
        md.status = p.status;
        md.journal = p.journal;
        md.mlVersion = p.mlVersion;

        for (Publication.Section s : p.sections) {
            MetadataDto.SectionDto dto = new MetadataDto.SectionDto();
            dto.number = s.number;
            dto.title = s.title;
            dto.level = s.level;
            md.sections.add(dto);
        }
        for (Publication.Entity e : p.entities) {
            MetadataDto.EntityDto dto = new MetadataDto.EntityDto();
            dto.text = e.text;
            dto.type = e.type;
            md.entities.add(dto);
        }
        if (p.category != null) {
            MetadataDto.ClassificationDto c = new MetadataDto.ClassificationDto();
            c.label = p.category;
            c.confidence = p.confidence;
            c.scores = new LinkedHashMap<>(p.scores);
            c.modelUsed = p.userCorrected ? "none" : "bert";
            c.userCorrected = p.userCorrected;
            md.classification = c;
        }
        if (p.embedding != null) md.embedding = new ArrayList<>(p.embedding);
        md.confidence = new LinkedHashMap<>(p.fieldConfidence);
        md.methods = new LinkedHashMap<>(p.fieldMethods);
        return md;
    }

    // ---------- Domain ⇄ Entity ----------

    public static PublicationEntity toEntity(Publication p) {
        PublicationEntity e = new PublicationEntity();
        e.id = p.id;
        e.serverId = p.serverId;
        e.filename = p.filename;
        e.title = p.title;
        e.authors = new ArrayList<>(p.authors);
        e.abstractText = p.abstractText;
        e.keywords = new ArrayList<>(p.keywords);
        e.year = p.year;
        e.doi = p.doi;
        e.language = p.language;
        e.journal = p.journal;
        e.fileType = p.fileType == null ? "pdf" : p.fileType;
        e.filePath = p.filePath;
        e.fileSizeBytes = p.fileSizeBytes;
        e.category = p.category;
        e.confidence = p.confidence;
        e.scores = new LinkedHashMap<>(p.scores);
        e.embedding = p.embedding == null ? null : new ArrayList<>(p.embedding);
        e.sections = new ArrayList<>(p.sections);
        e.references = new ArrayList<>(p.references);
        e.entities = new ArrayList<>(p.entities);
        e.summary = p.summary;
        e.domain = p.domain;
        e.status = p.status;
        e.mlVersion = p.mlVersion;
        e.fieldConfidence = new LinkedHashMap<>(p.fieldConfidence);
        e.fieldMethods = new LinkedHashMap<>(p.fieldMethods);
        e.notes = p.notes;
        e.favorite = p.favorite;
        e.userCorrected = p.userCorrected;
        e.tags = new ArrayList<>(p.tags);
        e.addedAt = p.addedAt;
        e.updatedAt = p.updatedAt;
        e.lastViewedAt = p.lastViewedAt;
        e.viewCount = p.viewCount;
        e.orderIndex = p.order;
        e.pageCount = p.pageCount;
        e.pendingUpload = p.serverId == null && "draft".equals(p.status);
        e.pendingDelete = false;
        return e;
    }

    public static Publication fromEntity(PublicationEntity e) {
        Publication p = new Publication();
        p.id = e.id;
        p.serverId = e.serverId;
        p.filename = e.filename;
        p.title = e.title == null ? "Untitled" : e.title;
        p.authors = e.authors == null ? new ArrayList<>() : new ArrayList<>(e.authors);
        p.abstractText = e.abstractText == null ? "" : e.abstractText;
        p.keywords = e.keywords == null ? new ArrayList<>() : new ArrayList<>(e.keywords);
        p.year = e.year;
        p.doi = e.doi;
        p.language = e.language;
        p.journal = e.journal;
        p.fileType = e.fileType == null ? "pdf" : e.fileType;
        p.filePath = e.filePath;
        p.fileSizeBytes = e.fileSizeBytes;
        p.category = e.category;
        p.confidence = e.confidence;
        p.scores = e.scores == null ? new LinkedHashMap<>() : new LinkedHashMap<>(e.scores);
        p.embedding = e.embedding == null ? null : new ArrayList<>(e.embedding);
        p.sections = e.sections == null ? new ArrayList<>() : new ArrayList<>(e.sections);
        p.references = e.references == null
                ? new ArrayList<>() : new ArrayList<>(e.references);
        p.entities = e.entities == null ? new ArrayList<>() : new ArrayList<>(e.entities);
        p.summary = e.summary;
        p.domain = e.domain;
        p.status = e.status;
        p.mlVersion = e.mlVersion;
        p.fieldConfidence = e.fieldConfidence == null
                ? new LinkedHashMap<>() : new LinkedHashMap<>(e.fieldConfidence);
        p.fieldMethods = e.fieldMethods == null
                ? new LinkedHashMap<>() : new LinkedHashMap<>(e.fieldMethods);
        p.notes = e.notes;
        p.favorite = e.favorite;
        p.userCorrected = e.userCorrected;
        p.tags = e.tags == null ? new ArrayList<>() : new ArrayList<>(e.tags);
        p.addedAt = e.addedAt;
        p.updatedAt = e.updatedAt;
        p.lastViewedAt = e.lastViewedAt;
        p.viewCount = e.viewCount;
        p.order = e.orderIndex;
        p.pageCount = e.pageCount;
        return p;
    }

    // ---------- Көмекшілер ----------

    public static long parseIso(String iso, long fallback) {
        if (iso == null || iso.trim().isEmpty()) return fallback;
        String[] patterns = {
                "yyyy-MM-dd'T'HH:mm:ss.SSSXXX",
                "yyyy-MM-dd'T'HH:mm:ssXXX",
                "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",
                "yyyy-MM-dd'T'HH:mm:ss'Z'",
                "yyyy-MM-dd"
        };
        for (String pattern : patterns) {
            try {
                SimpleDateFormat fmt = new SimpleDateFormat(pattern, Locale.US);
                fmt.setTimeZone(TimeZone.getTimeZone("UTC"));
                Date d = fmt.parse(iso);
                if (d != null) return d.getTime();
            } catch (Exception ignored) { }
        }
        return fallback;
    }

    public static String extensionOf(String filename) {
        if (filename == null) return "pdf";
        int i = filename.lastIndexOf('.');
        if (i < 0 || i == filename.length() - 1) return "pdf";
        String ext = filename.substring(i + 1).toLowerCase(Locale.US);
        switch (ext) {
            case "pdf":
            case "docx":
            case "doc":
            case "txt":
            case "md":
            case "rst":
                return ext;
            default:
                return "txt";
        }
    }

    public static String stripExtension(String filename) {
        if (filename == null) return "Untitled";
        int i = filename.lastIndexOf('.');
        return i <= 0 ? filename : filename.substring(0, i);
    }

    public static List<String> safeList(List<String> in) {
        return in == null ? new ArrayList<>() : new ArrayList<>(in);
    }

    public static Map<String, Double> safeScores(Map<String, Double> in) {
        return in == null ? new LinkedHashMap<>() : new LinkedHashMap<>(in);
    }
}