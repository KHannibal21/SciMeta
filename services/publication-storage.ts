import {
  deleteServerPublication,
  listServerPublications,
} from "@/services/backend-api";
import type { FileType, Publication, PublicationStats } from "@/types/publication";
import {
  calculateStats,
  createFromServerResponse,
  isPublication,
  normalizePublication,
} from "@/types/publication";
import AsyncStorage from "@react-native-async-storage/async-storage";

// ============================================================================
// КОНСТАНТАЛАР
// ============================================================================
const STORAGE_KEYS = {
  PUBLICATIONS: "@scimeta_publications",
  PUBLICATIONS_INDEX: "@scimeta_publications_index",
  SEARCH_HISTORY: "@scimeta_search_history",
  SETTINGS: "@scimeta_settings",
  SCHEMA_VERSION: "@scimeta_schema_version",
  LAST_BACKUP: "@scimeta_last_backup",
} as const;

const MAX_HISTORY_ITEMS = 10;
const MAX_PUBLICATIONS = 1000;
const CURRENT_SCHEMA_VERSION = 3;

// ============================================================================
// ТИПТЕР
// ============================================================================
interface PublicationsIndex {
  byId: Record<string, Publication>;
  byServerId: Record<number, string>;
  ids: string[];
  updatedAt: string;
}

export interface PublicationFilters {
  query?: string;
  fileType?: FileType;
  category?: string;
  language?: string;
  year?: number;
  yearFrom?: number;
  yearTo?: number;
  isFavorite?: boolean;
  hasEmbedding?: boolean;
  hasEntities?: boolean;
  serverSynced?: boolean;
  tags?: string[];
}

export interface SortOptions {
  by: "addedAt" | "title" | "year" | "category" | "confidence";
  order: "asc" | "desc";
}

export interface AppSettings {
  theme: "light" | "dark" | "system";
  language: string;
  autoSync: boolean;
  maxFileSizeMB: number;
  serverUrl?: string;
}

// ============================================================================
// MUTEX (Race Condition қорғау)
// ============================================================================
let indexLockPromise: Promise<void> = Promise.resolve();

async function withIndexLock<T>(operation: () => Promise<T>): Promise<T> {
  const currentLock = indexLockPromise.then(async () => {
    try {
      return await operation();
    } catch (error) {
      console.error("❌ Индекс операциясы сәтсіз:", error);
      throw error;
    }
  });
  indexLockPromise = currentLock.then(() => {}).catch(() => {});
  return currentLock;
}

// ============================================================================
// ИНДЕКС БАСҚАРУ
// ============================================================================
async function loadIndex(): Promise<PublicationsIndex> {
  try {
    const data = await AsyncStorage.getItem(STORAGE_KEYS.PUBLICATIONS_INDEX);
    if (data) {
      const parsed = JSON.parse(data);
      return {
        byId: parsed.byId || {},
        byServerId: parsed.byServerId || {},
        ids: parsed.ids || [],
        updatedAt: parsed.updatedAt || new Date().toISOString(),
      };
    }
  } catch (error) {
    console.error("❌ Индексті жүктеу сәтсіз:", error);
  }
  return {
    byId: {},
    byServerId: {},
    ids: [],
    updatedAt: new Date().toISOString(),
  };
}

async function saveIndex(index: PublicationsIndex): Promise<void> {
  try {
    index.updatedAt = new Date().toISOString();
    await AsyncStorage.setItem(STORAGE_KEYS.PUBLICATIONS_INDEX, JSON.stringify(index));
  } catch (error) {
    console.error("❌ Индексті сақтау сәтсіз:", error);
    throw new Error("Индексті сақтау сәтсіз");
  }
}

async function rebuildIndex(): Promise<PublicationsIndex> {
  console.log("🔄 Индекс қайта құрылуда...");
  const data = await AsyncStorage.getItem(STORAGE_KEYS.PUBLICATIONS);
  const index: PublicationsIndex = {
    byId: {},
    byServerId: {},
    ids: [],
    updatedAt: new Date().toISOString(),
  };
  if (data) {
    try {
      const publications: Publication[] = JSON.parse(data);
      for (const pub of publications) {
        if (isPublication(pub)) {
          index.byId[pub.id] = pub;
          index.ids.push(pub.id);
          if (pub.serverId) {
            index.byServerId[pub.serverId] = pub.id;
          }
        }
      }
    } catch (error) {
      console.error("❌ Публикацияларды парсингтеу сәтсіз:", error);
    }
  }
  await saveIndex(index);
  console.log(`✅ Индекс қайта құрылды: ${index.ids.length} публикация`);
  return index;
}

async function savePublicationsArray(publications: Publication[]): Promise<void> {
  await AsyncStorage.setItem(STORAGE_KEYS.PUBLICATIONS, JSON.stringify(publications));
}

// ============================================================================
// CRUD ОПЕРАЦИЯЛАРЫ
// ============================================================================
export async function savePublication(publication: Publication | Partial<Publication>): Promise<Publication> {
  return withIndexLock(async () => {
    try {
      const normalized = normalizePublication(publication);
      const index = await loadIndex();

      if (index.ids.length >= MAX_PUBLICATIONS && !index.byId[normalized.id]) {
        throw new Error(`Публикациялардың максималды санына жетті (${MAX_PUBLICATIONS})`);
      }

      index.byId[normalized.id] = normalized;
      if (!index.ids.includes(normalized.id)) {
        index.ids.unshift(normalized.id);
      }
      if (normalized.serverId) {
        index.byServerId[normalized.serverId] = normalized.id;
      }

      await saveIndex(index);
      await savePublicationsArray(Object.values(index.byId));

      console.log(`✅ Публикация сақталды: ${normalized.id}`);
      return normalized;
    } catch (error) {
      console.error("❌ Публикацияны сақтау сәтсіз:", error);
      throw error;
    }
  });
}

export async function savePublicationsBatch(publications: Publication[]): Promise<void> {
  return withIndexLock(async () => {
    try {
      const index = await loadIndex();

      for (const pub of publications) {
        const normalized = normalizePublication(pub);
        if (index.ids.length >= MAX_PUBLICATIONS && !index.byId[normalized.id]) {
          console.warn(`⚠️ Публикациялар лимитіне жетті, қалғандары өткізілді`);
          break;
        }
        index.byId[normalized.id] = normalized;
        if (!index.ids.includes(normalized.id)) {
          index.ids.unshift(normalized.id);
        }
        if (normalized.serverId) {
          index.byServerId[normalized.serverId] = normalized.id;
        }
      }

      await saveIndex(index);
      await savePublicationsArray(Object.values(index.byId));

      console.log(`✅ ${publications.length} публикация пакеттік сақталды`);
    } catch (error) {
      console.error("❌ Пакеттік сақтау сәтсіз:", error);
      throw error;
    }
  });
}

export async function getPublicationById(id: string): Promise<Publication | null> {
  try {
    const index = await loadIndex();
    return index.byId[id] || null;
  } catch (error) {
    console.error("❌ Публикацияны алу сәтсіз:", error);
    return null;
  }
}

export async function getPublicationByServerId(serverId: number): Promise<Publication | null> {
  try {
    const index = await loadIndex();
    const id = index.byServerId[serverId];
    return id ? index.byId[id] || null : null;
  } catch (error) {
    console.error("❌ ServerId бойынша публикацияны алу сәтсіз:", error);
    return null;
  }
}

export async function updatePublication(id: string, updates: Partial<Publication>): Promise<Publication | null> {
  return withIndexLock(async () => {
    try {
      const index = await loadIndex();
      const existing = index.byId[id];
      if (!existing) {
        console.warn(`⚠️ Публикация табылмады: ${id}`);
        return null;
      }

      const updated: Publication = {
        ...existing,
        ...updates,
        id: existing.id,
        updatedAt: new Date().toISOString(),
      };

      index.byId[id] = updated;
      if (updates.serverId && updates.serverId !== existing.serverId) {
        if (existing.serverId) delete index.byServerId[existing.serverId];
        index.byServerId[updates.serverId] = id;
      }

      await saveIndex(index);
      await savePublicationsArray(Object.values(index.byId));

      console.log(`✅ Публикация жаңартылды: ${id}`);
      return updated;
    } catch (error) {
      console.error("❌ Публикацияны жаңарту сәтсіз:", error);
      throw error;
    }
  });
}

export async function deletePublication(id: string): Promise<boolean> {
  return withIndexLock(async () => {
    let serverId: number | undefined;
    try {
      const index = await loadIndex();
      const pub = index.byId[id];
      if (!pub) {
        console.warn(`⚠️ Публикация табылмады: ${id}`);
        return false;
      }

      serverId = pub.serverId;

      delete index.byId[id];
      index.ids = index.ids.filter((pubId) => pubId !== id);
      if (serverId) {
        delete index.byServerId[serverId];
      }

      await saveIndex(index);
      await savePublicationsArray(Object.values(index.byId));
      console.log(`✅ Локальды публикация жойылды: ${id}`);
    } catch (error) {
      console.error("❌ Локальды жою сәтсіз:", error);
      throw error;
    }

    if (serverId) {
      try {
        await deleteServerPublication(serverId);
        console.log(`☁️ Серверден жойылды: serverId=${serverId}`);
      } catch (error: any) {
        console.error(`⚠️ Серверден жою сәтсіз (serverId=${serverId}):`, error?.message || error);
      }
    }

    return true;
  });
}

export async function getStoredPublications(): Promise<Publication[]> {
  try {
    const index = await loadIndex();
    return index.ids
      .map((id) => index.byId[id])
      .filter((pub): pub is Publication => pub !== undefined);
  } catch (error) {
    console.error("❌ Публикацияларды алу сәтсіз:", error);
    return [];
  }
}

// ============================================================================
// СЕРВЕРДЕН ЖҮКТЕУ
// ============================================================================
export async function syncPublicationsFromServer(limit: number = 200): Promise<number> {
  try {
    console.log("☁️ Серверден публикациялар жүктелуде...");
    const serverPubs = await listServerPublications(0, limit);
    if (!serverPubs || serverPubs.length === 0) {
      console.log("ℹ️ Серверде публикациялар жоқ.");
      return 0;
    }

    const index = await loadIndex();
    const newPublications: Publication[] = [];

    for (const sp of serverPubs) {
      if (sp.serverId && index.byServerId[sp.serverId]) continue;

      try {
        const publication = createFromServerResponse(
          sp.id,
          sp.filename,
          sp.metadata,
          sp.filename?.endsWith(".pdf") ? "pdf" : sp.filename?.endsWith(".docx") ? "docx" : sp.filename?.endsWith(".txt") ? "txt" : "pdf"
        );
        newPublications.push(publication);
      } catch (e) {
        console.warn(`⚠️ Публикацияны импорттау сәтсіз (serverId=${sp.serverId}):`, e);
      }
    }

    if (newPublications.length > 0) {
      await savePublicationsBatch(newPublications);
      console.log(`✅ Серверден ${newPublications.length} жаңа публикация жүктелді`);
    }

    return newPublications.length;
  } catch (error) {
    console.error("❌ Серверден жүктеу сәтсіз:", error);
    throw error;
  }
}

// ============================================================================
// ІЗДЕУ ЖӘНЕ СҮЗГІЛЕУ
// ============================================================================
export async function searchPublications(
  filters: PublicationFilters = {},
  sort: SortOptions = { by: "addedAt", order: "desc" }
): Promise<Publication[]> {
  try {
    let publications = await getStoredPublications();

    // Сүзгілер
    if (filters.query) {
      const query = filters.query.toLowerCase().trim();
      publications = publications.filter((pub) => {
        const searchFields = [
          pub.title,
          pub.abstract || "",
          pub.authors.join(" "),
          pub.keywords.join(" "),
          pub.category || "",
          pub.doi || "",
        ];
        return searchFields.some((field) => field.toLowerCase().includes(query));
      });
    }

    if (filters.fileType) {
      publications = publications.filter((pub) => pub.fileType === filters.fileType);
    }

    if (filters.category) {
      publications = publications.filter((pub) => pub.category === filters.category);
    }

    if (filters.language) {
      publications = publications.filter((pub) => pub.language === filters.language);
    }

    if (filters.year) {
      publications = publications.filter((pub) => pub.year === filters.year);
    }

    if (filters.yearFrom) {
      publications = publications.filter((pub) => pub.year && pub.year >= filters.yearFrom!);
    }

    if (filters.yearTo) {
      publications = publications.filter((pub) => pub.year && pub.year <= filters.yearTo!);
    }

    if (filters.isFavorite !== undefined) {
      publications = publications.filter((pub) => pub.isFavorite === filters.isFavorite);
    }

    if (filters.hasEmbedding !== undefined) {
      publications = publications.filter((pub) => (pub.embedding && pub.embedding.length > 0) === filters.hasEmbedding);
    }

    if (filters.hasEntities !== undefined) {
      publications = publications.filter((pub) => (pub.entities && pub.entities.length > 0) === filters.hasEntities);
    }

    if (filters.serverSynced !== undefined) {
      publications = publications.filter((pub) => (pub.serverId !== undefined) === filters.serverSynced);
    }

    if (filters.tags && filters.tags.length > 0) {
      publications = publications.filter((pub) => pub.tags && filters.tags!.some((tag) => pub.tags!.includes(tag)));
    }

    // Сұрыптау
    publications.sort((a, b) => {
      let comparison = 0;
      switch (sort.by) {
        case "addedAt":
          comparison = new Date(a.addedAt).getTime() - new Date(b.addedAt).getTime();
          break;
        case "title":
          comparison = a.title.localeCompare(b.title);
          break;
        case "year":
          comparison = (a.year || 0) - (b.year || 0);
          break;
        case "category":
          comparison = (a.category || "").localeCompare(b.category || "");
          break;
        case "confidence":
          comparison = (a.classificationConfidence || 0) - (b.classificationConfidence || 0);
          break;
      }
      return sort.order === "asc" ? comparison : -comparison;
    });

    return publications;
  } catch (error) {
    console.error("❌ Публикацияларды іздеу сәтсіз:", error);
    return [];
  }
}

export async function getUniqueCategories(): Promise<string[]> {
  try {
    const index = await loadIndex();
    const categories = new Set<string>();
    for (const id of index.ids) {
      const pub = index.byId[id];
      if (pub?.category) categories.add(pub.category);
    }
    return Array.from(categories).sort();
  } catch (error) {
    console.error("❌ Категорияларды алу сәтсіз:", error);
    return [];
  }
}

export async function getUniqueLanguages(): Promise<string[]> {
  try {
    const index = await loadIndex();
    const languages = new Set<string>();
    for (const id of index.ids) {
      const pub = index.byId[id];
      if (pub?.language) languages.add(pub.language);
    }
    return Array.from(languages).sort();
  } catch (error) {
    console.error("❌ Тілдерді алу сәтсіз:", error);
    return [];
  }
}

export async function getUniqueYears(): Promise<number[]> {
  try {
    const index = await loadIndex();
    const years = new Set<number>();
    for (const id of index.ids) {
      const pub = index.byId[id];
      if (pub?.year) years.add(pub.year);
    }
    return Array.from(years).sort((a, b) => b - a);
  } catch (error) {
    console.error("❌ Жылдарды алу сәтсіз:", error);
    return [];
  }
}

// ============================================================================
// ИЗБРАННОЕ ЖӘНЕ ЕСКЕРТПЕЛЕР
// ============================================================================
export async function toggleFavorite(id: string): Promise<Publication | null> {
  try {
    const pub = await getPublicationById(id);
    if (!pub) return null;
    return await updatePublication(id, { isFavorite: !pub.isFavorite });
  } catch (error) {
    console.error("❌ Избранное ауыстыру сәтсіз:", error);
    return null;
  }
}

export async function updateNotes(id: string, notes: string): Promise<Publication | null> {
  try {
    return await updatePublication(id, { notes });
  } catch (error) {
    console.error("❌ Ескертпелерді жаңарту сәтсіз:", error);
    return null;
  }
}

export async function addTag(id: string, tag: string): Promise<Publication | null> {
  try {
    const pub = await getPublicationById(id);
    if (!pub) return null;
    const tags = [...(pub.tags || [])];
    if (!tags.includes(tag)) tags.push(tag);
    return await updatePublication(id, { tags });
  } catch (error) {
    console.error("❌ Тег қосу сәтсіз:", error);
    return null;
  }
}

export async function removeTag(id: string, tag: string): Promise<Publication | null> {
  try {
    const pub = await getPublicationById(id);
    if (!pub) return null;
    const tags = (pub.tags || []).filter((t) => t !== tag);
    return await updatePublication(id, { tags });
  } catch (error) {
    console.error("❌ Тегті жою сәтсіз:", error);
    return null;
  }
}

// ============================================================================
// ІЗДЕУ ТАРИХЫ
// ============================================================================
export async function getSearchHistory(): Promise<string[]> {
  try {
    const data = await AsyncStorage.getItem(STORAGE_KEYS.SEARCH_HISTORY);
    return data ? JSON.parse(data) : [];
  } catch (error) {
    console.error("❌ Іздеу тарихын алу сәтсіз:", error);
    return [];
  }
}

export async function saveSearchHistory(query: string): Promise<string[]> {
  try {
    const history = await getSearchHistory();
    const trimmed = query.trim();
    if (!trimmed) return history;
    const filtered = history.filter((q) => q !== trimmed);
    filtered.unshift(trimmed);
    const limited = filtered.slice(0, MAX_HISTORY_ITEMS);
    await AsyncStorage.setItem(STORAGE_KEYS.SEARCH_HISTORY, JSON.stringify(limited));
    return limited;
  } catch (error) {
    console.error("❌ Іздеу тарихын сақтау сәтсіз:", error);
    return [];
  }
}

export async function clearSearchHistory(): Promise<void> {
  try {
    await AsyncStorage.removeItem(STORAGE_KEYS.SEARCH_HISTORY);
    console.log("✅ Іздеу тарихы тазартылды");
  } catch (error) {
    console.error("❌ Іздеу тарихын тазалау сәтсіз:", error);
    throw error;
  }
}

// ============================================================================
// СТАТИСТИКА
// ============================================================================
export async function getPublicationStats(): Promise<PublicationStats> {
  try {
    const publications = await getStoredPublications();
    return calculateStats(publications);
  } catch (error) {
    console.error("❌ Статистиканы алу сәтсіз:", error);
    return {
      total: 0,
      byYear: {},
      byType: {},
      byLanguage: {},
      byCategory: {},
      topKeywords: [],
      topAuthors: [],
    };
  }
}

// ============================================================================
// МИГРАЦИЯЛАР
// ============================================================================
export async function runMigrations(): Promise<void> {
  try {
    const versionStr = await AsyncStorage.getItem(STORAGE_KEYS.SCHEMA_VERSION);
    const version = versionStr ? parseInt(versionStr) : 0;

    if (version >= CURRENT_SCHEMA_VERSION) {
      console.log(`✅ Схема жаңартылған (v${version})`);
      return;
    }

    console.log(`🔄 Миграциялар іске қосылуда: v${version} → v${CURRENT_SCHEMA_VERSION}`);

    if (version < 2) {
      console.log("  → v2 миграциясы: updatedAt өрісін қосу");
      const publications = await getStoredPublications();
      const updated = publications.map((pub) => ({
        ...pub,
        updatedAt: pub.updatedAt || pub.addedAt,
      }));
      await savePublicationsArray(updated);
      await rebuildIndex();
    }

    if (version < 3) {
      console.log("  → v3 миграциясы: Публикацияларды нормализациялау");
      const publications = await getStoredPublications();
      const normalized = publications.map((pub) => normalizePublication(pub));
      await savePublicationsArray(normalized);
      await rebuildIndex();
    }

    await AsyncStorage.setItem(STORAGE_KEYS.SCHEMA_VERSION, CURRENT_SCHEMA_VERSION.toString());
    console.log(`✅ Миграциялар аяқталды (v${CURRENT_SCHEMA_VERSION})`);
  } catch (error) {
    console.error("❌ Миграция сәтсіз:", error);
    throw error;
  }
}

// ============================================================================
// ЭКСПОРТ / ИМПОРТ
// ============================================================================
export async function exportData(): Promise<string> {
  try {
    const publications = await getStoredPublications();
    const history = await getSearchHistory();
    const settings = await getSettings();

    const exportData = {
      version: CURRENT_SCHEMA_VERSION,
      exportedAt: new Date().toISOString(),
      publications,
      searchHistory: history,
      settings,
    };

    return JSON.stringify(exportData, null, 2);
  } catch (error) {
    console.error("❌ Деректерді экспорттау сәтсіз:", error);
    throw error;
  }
}

export async function importData(jsonString: string): Promise<number> {
  try {
    const data = JSON.parse(jsonString);

    if (!data.publications || !Array.isArray(data.publications)) {
      throw new Error("Жарамсыз импорт деректері: publications массиві жоқ");
    }

    let imported = 0;
    const validPublications: Publication[] = [];

    for (const pub of data.publications) {
      try {
        const normalized = normalizePublication(pub);
        validPublications.push(normalized);
        imported++;
      } catch (error) {
        console.warn(`⚠️ Публикацияны импорттау сәтсіз:`, error);
      }
    }

    if (validPublications.length > 0) {
      await savePublicationsBatch(validPublications);
    }

    if (data.searchHistory && Array.isArray(data.searchHistory)) {
      for (const query of data.searchHistory) {
        await saveSearchHistory(query);
      }
    }

    if (data.settings) {
      await saveSettings(data.settings);
    }

    console.log(`✅ ${imported} публикация импортталды`);
    return imported;
  } catch (error) {
    console.error("❌ Деректерді импорттау сәтсіз:", error);
    throw error;
  }
}

// ============================================================================
// БАПТАУЛАР
// ============================================================================
export async function getSettings(): Promise<AppSettings> {
  try {
    const data = await AsyncStorage.getItem(STORAGE_KEYS.SETTINGS);
    if (data) {
      return JSON.parse(data);
    }
  } catch (error) {
    console.error("❌ Баптауларды алу сәтсіз:", error);
  }

  return {
    theme: "system",
    language: "kk",
    autoSync: true,
    maxFileSizeMB: 50,
  };
}

export async function saveSettings(settings: AppSettings): Promise<void> {
  try {
    await AsyncStorage.setItem(STORAGE_KEYS.SETTINGS, JSON.stringify(settings));
    console.log("✅ Баптаулар сақталды");
  } catch (error) {
    console.error("❌ Баптауларды сақтау сәтсіз:", error);
    throw error;
  }
}

// ============================================================================
// ТАЗАЛАУ
// ============================================================================
export async function clearAllData(): Promise<void> {
  try {
    await AsyncStorage.multiRemove(Object.values(STORAGE_KEYS));
    console.log("✅ Барлық деректер тазартылды");
  } catch (error) {
    console.error("❌ Деректерді тазалау сәтсіз:", error);
    throw error;
  }
}

export async function getStorageSize(): Promise<number> {
  try {
    const keys = await AsyncStorage.getAllKeys();
    let totalSize = 0;

    for (const key of keys) {
      if (key.startsWith("@scimeta")) {
        const value = await AsyncStorage.getItem(key);
        if (value) {
          totalSize += value.length * 2; // UTF-16
        }
      }
    }

    return totalSize;
  } catch (error) {
    console.error("❌ Сақтау орнының өлшемін алу сәтсіз:", error);
    return 0;
  }
}

// ============================================================================
// ИНИЦИАЛИЗАЦИЯ
// ============================================================================
export async function initializeStorage(): Promise<void> {
  try {
    console.log("🔄 Сақтау орны инициализациялануда...");

    await runMigrations();

    const index = await loadIndex();
    if (index.ids.length === 0) {
      console.log("ℹ️ Публикациялар табылмады, индексті қайта құру әрекеті...");
      await rebuildIndex();
    }

    const finalIndex = await loadIndex();
    console.log(`✅ Сақтау орны инициализацияланды: ${finalIndex.ids.length} публикация`);
  } catch (error) {
    console.error("❌ Сақтау орнын инициализациялау сәтсіз:", error);
    throw error;
  }
}