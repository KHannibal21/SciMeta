import type { PublicationMetadata } from "@/services/backend-api";

export interface ExtractedEntity {
  readonly text: string;
  readonly type: string;
  readonly score?: number;
  readonly start?: number;
  readonly end?: number;
}

export interface Section {
  readonly number?: string;
  readonly title: string;
  readonly content?: string;
  readonly level?: number;
}

export interface Classification {
  readonly label: string;
  readonly confidence?: number;
  readonly scores?: Readonly<Record<string, number>>;
  readonly model_used?: "bert" | "tfidf" | "none";
  readonly user_corrected?: boolean;
}

export interface FieldConfidence {
  readonly title?: number;
  readonly authors?: number;
  readonly abstract?: number;
  readonly keywords?: number;
  readonly sections?: number;
  readonly references?: number;
  readonly doi?: number;
  readonly year?: number;
  readonly language?: number;
  readonly classification?: number;
  readonly embedding?: number;
}

export interface FieldMethods {
  readonly title?: string;
  readonly authors?: string;
  readonly abstract?: string;
  readonly keywords?: string;
  readonly sections?: string;
  readonly references?: string;
}

export type FileType = "pdf" | "docx" | "doc" | "txt";

export type PublicationStatus =
  | "published"
  | "preprint"
  | "draft"
  | "unknown"
  | "retracted";

export interface Publication {
  readonly id: string;
  readonly serverId?: number;
  readonly filename?: string;
  readonly title: string;
  readonly authors: ReadonlyArray<string>;
  readonly abstract?: string;
  readonly keywords: ReadonlyArray<string>;
  readonly year?: number;
  readonly doi?: string;
  readonly language?: string;
  readonly journal?: string;
  readonly fileType: FileType;
  readonly sections: ReadonlyArray<Section>;
  readonly references: ReadonlyArray<string>;
  readonly citationsCount: number;
  readonly category?: string;
  readonly classification?: Classification;
  readonly classificationConfidence?: number;
  readonly classificationScores?: Readonly<Record<string, number>>;
  readonly embedding?: ReadonlyArray<number>;
  readonly entities: ReadonlyArray<ExtractedEntity>;
  readonly summary?: string;
  readonly domain?: string;
  readonly status?: PublicationStatus;
  readonly mlVersion?: string;
  notes?: string;
  isFavorite?: boolean;
  readonly tags?: ReadonlyArray<string>;
  readonly addedAt: string;
  readonly updatedAt?: string;
  readonly lastViewedAt?: string;
  readonly viewCount?: number;
  readonly _confidence?: FieldConfidence;
  readonly _methods?: FieldMethods;
  readonly _normalized?: boolean;
}

export interface PublicationStats {
  readonly total: number;
  readonly byYear: Readonly<Record<string, number>>;
  readonly byType: Readonly<Record<string, number>>;
  readonly byLanguage: Readonly<Record<string, number>>;
  readonly byCategory: Readonly<Record<string, number>>;
  readonly averageConfidence?: number;
  readonly topKeywords: ReadonlyArray<{ keyword: string; count: number }>;
  readonly topAuthors: ReadonlyArray<{ author: string; count: number }>;
}

// Type guards
export function isPublication(value: unknown): value is Publication {
  if (!value || typeof value !== "object") return false;
  const pub = value as Partial<Publication>;
  return (
    typeof pub.id === "string" &&
    typeof pub.title === "string" &&
    Array.isArray(pub.authors) &&
    typeof pub.fileType === "string" &&
    typeof pub.addedAt === "string" &&
    Array.isArray(pub.keywords) &&
    Array.isArray(pub.sections) &&
    Array.isArray(pub.references) &&
    typeof pub.citationsCount === "number"
  );
}

export function isServerSynced(pub: Publication): boolean {
  return typeof pub.serverId === "number" && pub.serverId > 0;
}

export function hasEmbedding(pub: Publication): boolean {
  return (
    Array.isArray(pub.embedding) &&
    pub.embedding.length > 0 &&
    pub.embedding.every((n) => typeof n === "number")
  );
}

export function hasClassification(pub: Publication): boolean {
  return (
    !!pub.category &&
    !!pub.classification &&
    typeof pub.classification.label === "string"
  );
}

export function hasEntities(pub: Publication): boolean {
  return Array.isArray(pub.entities) && pub.entities.length > 0;
}

export function isUserCorrected(pub: Publication): boolean {
  return pub.classification?.user_corrected === true;
}

// Factory functions
export function createEmptyPublication(id: string, fileType: FileType = "pdf"): Publication {
  const now = new Date().toISOString();
  return {
    id,
    title: "Untitled",
    authors: [],
    keywords: [],
    sections: [],
    references: [],
    citationsCount: 0,
    entities: [],
    fileType,
    addedAt: now,
    updatedAt: now,
    status: "unknown",
    isFavorite: false,
    _normalized: true,
  };
}

export function createFromServerResponse(
  serverId: number,
  filename: string,
  metadata: PublicationMetadata,
  fileType: FileType = "pdf"
): Publication {
  const id = `srv_${serverId}`;
  const now = new Date().toISOString();
  return normalizePublication({
    id,
    serverId,
    filename,
    title: metadata.title || filename.replace(/\.[^/.]+$/, ""),
    authors: Array.isArray(metadata.authors) ? metadata.authors : [],
    abstract: metadata.abstract || "",
    keywords: Array.isArray(metadata.keywords) ? metadata.keywords : [],
    sections: Array.isArray(metadata.sections) ? metadata.sections : [],
    references: Array.isArray(metadata.references) ? metadata.references : [],
    citationsCount:
      metadata.num_references ??
      (Array.isArray(metadata.references) ? metadata.references.length : 0),
    doi: metadata.doi,
    language: metadata.language,
    year:
      typeof metadata.year === "number"
        ? metadata.year
        : metadata.year
        ? parseInt(metadata.year as unknown as string)
        : undefined,
    category: metadata.classification?.label,
    classification: metadata.classification as unknown as Classification,
    classificationConfidence: metadata.classification?.confidence,
    classificationScores: metadata.classification?.scores,
    embedding: metadata.embedding,
    entities: Array.isArray(metadata.entities) ? metadata.entities : [],
    summary: metadata.summary,
    domain: metadata.domain,
    status: (metadata.status as PublicationStatus) || "published",
    journal: metadata.journal,
    mlVersion: metadata.ml_version,
    fileType,
    addedAt: now,
    updatedAt: now,
    _confidence: metadata._confidence,
    _methods: metadata._methods,
  });
}

// Normalization
export function normalizePublication(pub: Partial<Publication>): Publication {
  const now = new Date().toISOString();
  return {
    id: pub.id || `pub_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    serverId: typeof pub.serverId === "number" ? pub.serverId : undefined,
    filename: pub.filename,
    title: pub.title || "Untitled",
    authors: normalizeStringArray(pub.authors),
    abstract: pub.abstract || "",
    keywords: normalizeStringArray(pub.keywords),
    year: normalizeYear(pub.year),
    doi: pub.doi,
    language: pub.language,
    journal: pub.journal,
    fileType: isValidFileType(pub.fileType) ? pub.fileType : "pdf",
    sections: Array.isArray(pub.sections) ? pub.sections : [],
    references: normalizeStringArray(pub.references),
    citationsCount: typeof pub.citationsCount === "number" ? pub.citationsCount : Array.isArray(pub.references) ? pub.references.length : 0,
    category: pub.category,
    classification: pub.classification,
    classificationConfidence: normalizeConfidence(pub.classificationConfidence),
    classificationScores: pub.classificationScores,
    embedding: normalizeEmbedding(pub.embedding),
    entities: Array.isArray(pub.entities) ? pub.entities : [],
    summary: pub.summary,
    domain: pub.domain,
    status: isValidStatus(pub.status) ? pub.status : "unknown",
    mlVersion: pub.mlVersion,
    notes: pub.notes,
    isFavorite: pub.isFavorite === true,
    tags: normalizeStringArray(pub.tags),
    addedAt: pub.addedAt || now,
    updatedAt: pub.updatedAt || now,
    lastViewedAt: pub.lastViewedAt,
    viewCount: typeof pub.viewCount === "number" ? pub.viewCount : 0,
    _confidence: pub._confidence,
    _methods: pub._methods,
    _normalized: true,
  };
}

function normalizeStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string").map((s) => s.trim()).filter((s) => s.length > 0);
}

function normalizeYear(value: unknown): number | undefined {
  if (typeof value === "number") return value >= 1900 && value <= 2100 ? value : undefined;
  if (typeof value === "string") {
    const parsed = parseInt(value);
    return isNaN(parsed) ? undefined : normalizeYear(parsed);
  }
  return undefined;
}

function normalizeConfidence(value: unknown): number | undefined {
  if (typeof value !== "number" || isNaN(value)) return undefined;
  return Math.max(0, Math.min(1, value));
}

function normalizeEmbedding(value: unknown): ReadonlyArray<number> | undefined {
  if (!Array.isArray(value)) return undefined;
  const numbers = value.filter((n): n is number => typeof n === "number" && !isNaN(n));
  if (numbers.length === 0) return undefined;
  return numbers.length > 2000 ? numbers.slice(0, 2000) : numbers;
}

function isValidFileType(value: unknown): value is FileType {
  return value === "pdf" || value === "docx" || value === "doc" || value === "txt";
}

function isValidStatus(value: unknown): value is PublicationStatus {
  return value === "published" || value === "preprint" || value === "draft" || value === "unknown" || value === "retracted";
}

// Utility functions
export function formatAuthorName(fullName: string): string {
  const parts = fullName.trim().split(/\s+/);
  if (parts.length === 1) return parts[0];
  if (parts.length === 2) return `${parts[0]} ${parts[1][0]}.`;
  return `${parts[0]} ${parts.slice(1).map((p) => p[0] + ".").join(" ")}`;
}

export function formatAuthors(authors: ReadonlyArray<string>, maxCount: number = 3): string {
  if (authors.length === 0) return "Автор не указан";
  if (authors.length === 1) return formatAuthorName(authors[0]);
  const displayed = authors.slice(0, maxCount).map(formatAuthorName);
  const remaining = authors.length - maxCount;
  if (remaining > 0) return `${displayed.join(", ")} и ещё ${remaining}`;
  return displayed.join(", ");
}

export function getCategoryColor(category?: string, fallback: string = "#3B82F6"): string {
  if (!category) return fallback;
  const c = category.toLowerCase();
  const colorMap: Array<[RegExp, string]> = [
    [/computer|ai|machine/, "#3B82F6"],
    [/biology/, "#10B981"],
    [/medicine/, "#14B8A6"],
    [/physics|math/, "#8B5CF6"],
    [/chemistry/, "#F59E0B"],
    [/engineering/, "#EF4444"],
    [/social|psychology/, "#EC4899"],
    [/economics|education/, "#F97316"],
    [/environment/, "#84CC16"],
  ];
  for (const [pattern, color] of colorMap) {
    if (pattern.test(c)) return color;
  }
  return fallback;
}

export function getEntityTypeColor(type: string): string {
  const colorMap: Record<string, string> = {
    PERSON: "#3B82F6", PER: "#3B82F6", ORG: "#8B5CF6", LOC: "#10B981", GPE: "#10B981",
    DATE: "#F59E0B", MONEY: "#EC4899", PRODUCT: "#EF4444", EVENT: "#F97316", WORK_OF_ART: "#14B8A6",
  };
  return colorMap[type.toUpperCase()] || "#6B7280";
}

export function getEntityTypeName(type: string): string {
  const nameMap: Record<string, string> = {
    PERSON: "Тұлға", PER: "Тұлға", ORG: "Ұйым", LOC: "Орын", GPE: "Орын",
    DATE: "Күні", MONEY: "Ақша", PRODUCT: "Өнім", EVENT: "Оқиға", WORK_OF_ART: "Шығарма",
  };
  return nameMap[type.toUpperCase()] || type;
}

export function getLanguageName(code: string): string {
  const langMap: Record<string, string> = {
    kk: "Қазақша", ru: "Орысша", en: "Ағылшын", de: "Неміс", fr: "Француз",
    zh: "Қытай", ja: "Жапон", es: "Испан", it: "Итальян", pt: "Португал",
    ar: "Араб", tr: "Түрік", ko: "Корей", uk: "Украин",
  };
  return langMap[code.toLowerCase()] || code;
}

export function formatConfidence(confidence?: number): string {
  if (confidence === undefined || confidence === null) return "—";
  return `${Math.round(confidence * 100)}%`;
}

export function getFileIcon(fileType: FileType | string): string {
  const iconMap: Record<string, string> = {
    pdf: "doc.richtext.fill", docx: "doc.fill", doc: "doc.fill", txt: "text.alignleft",
  };
  return iconMap[fileType] || "doc.fill";
}

export function calculateStats(publications: Publication[]): PublicationStats {
  const stats: any = {
    total: publications.length,
    byYear: {},
    byType: {},
    byLanguage: {},
    byCategory: {},
    topKeywords: [],
    topAuthors: [],
  };
  const keywordCount = new Map<string, number>();
  const authorCount = new Map<string, number>();
  let totalConfidence = 0;
  let confidenceCount = 0;

  for (const pub of publications) {
    if (pub.year) {
      const yearStr = pub.year.toString();
      stats.byYear[yearStr] = (stats.byYear[yearStr] || 0) + 1;
    }
    stats.byType[pub.fileType] = (stats.byType[pub.fileType] || 0) + 1;
    if (pub.language) {
      stats.byLanguage[pub.language] = (stats.byLanguage[pub.language] || 0) + 1;
    }
    if (pub.category) {
      stats.byCategory[pub.category] = (stats.byCategory[pub.category] || 0) + 1;
    }
    if (pub.classificationConfidence !== undefined) {
      totalConfidence += pub.classificationConfidence;
      confidenceCount++;
    }
    for (const kw of pub.keywords) {
      keywordCount.set(kw, (keywordCount.get(kw) || 0) + 1);
    }
    for (const author of pub.authors) {
      authorCount.set(author, (authorCount.get(author) || 0) + 1);
    }
  }

  if (confidenceCount > 0) {
    stats.averageConfidence = totalConfidence / confidenceCount;
  }

  stats.topKeywords = Array.from(keywordCount.entries())
    .map(([keyword, count]) => ({ keyword, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 20);

  stats.topAuthors = Array.from(authorCount.entries())
    .map(([author, count]) => ({ author, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 20);

  return stats as PublicationStats;
}

export function searchPublications(publications: Publication[], query: string): Publication[] {
  const q = query.toLowerCase().trim();
  if (!q) return publications;
  return publications.filter((pub) => {
    const searchFields = [
      pub.title, pub.abstract || "", pub.authors.join(" "),
      pub.keywords.join(" "), pub.category || "", pub.doi || "",
    ];
    return searchFields.some((field) => field.toLowerCase().includes(q));
  });
}

export function sortPublications(
  publications: Publication[],
  sortBy: "date" | "title" | "category" = "date",
  order: "asc" | "desc" = "desc"
): Publication[] {
  const sorted = [...publications];
  sorted.sort((a, b) => {
    let comparison = 0;
    switch (sortBy) {
      case "date": {
        const timeA = Date.parse(a.addedAt) || 0;
        const timeB = Date.parse(b.addedAt) || 0;
        comparison = timeA - timeB;
        break;
      }
      case "title":
        comparison = a.title.localeCompare(b.title);
        break;
      case "category":
        comparison = (a.category || "").localeCompare(b.category || "");
        break;
    }
    return order === "asc" ? comparison : -comparison;
  });
  return sorted;
}

export default {
  isPublication, isServerSynced, hasEmbedding, hasClassification, hasEntities, isUserCorrected,
  createEmptyPublication, createFromServerResponse,
  normalizePublication,
  formatAuthorName, formatAuthors, getCategoryColor, getEntityTypeColor, getEntityTypeName,
  getLanguageName, formatConfidence, getFileIcon, calculateStats, searchPublications, sortPublications,
};