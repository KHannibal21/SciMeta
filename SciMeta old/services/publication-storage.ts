import { Publication } from '@/types/publication';
import AsyncStorage from '@react-native-async-storage/async-storage';

const STORAGE_KEY = '@sciMeta_publications';
const HISTORY_KEY = '@sciMeta_search_history';

function normalizeStringArray(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.filter((item): item is string => typeof item === 'string').map((item) => item.trim()).filter(Boolean);
  }

  if (typeof value === 'string') {
    return value
      .split(/[;,]\s*/)
      .map((item) => item.trim())
      .filter(Boolean);
  }

  return [];
}

function normalizeSections(value: unknown): Publication['sections'] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)
    .map((item) => ({
      title: typeof item.title === 'string' ? item.title.trim() : 'Бөлім',
      content: typeof item.content === 'string' ? item.content.trim() : '',
    }))
    .filter((section) => section.content.length > 0 || section.title.length > 0);
}

function safeParseJson<T>(value: unknown, fallback: T): T {
  if (value === null || value === undefined) return fallback;
  if (typeof value !== 'string') return fallback;

  try {
    return JSON.parse(value) as T;
  } catch {
    return fallback;
  }
}

function normalizePublication(value: unknown): Publication {
  const raw = (value as Record<string, unknown>) ?? {};

  const title = typeof raw.title === 'string' && raw.title.trim().length > 0 ? raw.title.trim() : 'Без названия';
  const authors = normalizeStringArray(raw.authors);
  const abstract = typeof raw.abstract === 'string' ? raw.abstract.trim() : '';
  const keywords = normalizeStringArray(raw.keywords);
  const doi = typeof raw.doi === 'string' ? raw.doi.trim() : undefined;
  const language = typeof raw.language === 'string' && raw.language.trim().length > 0 ? raw.language.trim() : 'kk';
  const year = typeof raw.year === 'number' && !Number.isNaN(raw.year) ? raw.year : new Date().getFullYear();
  const citationsCount = typeof raw.citationsCount === 'number' && !Number.isNaN(raw.citationsCount) ? raw.citationsCount : 0;
  const sections = normalizeSections(raw.sections);
  const references = normalizeStringArray(raw.references);
  const fileType = typeof raw.fileType === 'string' && raw.fileType.trim().length > 0 ? raw.fileType.trim() : 'pdf';
  const id = typeof raw.id === 'string' && raw.id.trim().length > 0 ? raw.id.trim() : `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

  return {
    id,
    title,
    authors,
    abstract,
    keywords,
    doi,
    language,
    year,
    citationsCount,
    sections,
    references,
    fileType,
  };
}

async function loadStoredPublications(): Promise<Publication[]> {
  const stored = await AsyncStorage.getItem(STORAGE_KEY);
  return safeParseJson<unknown[]>(stored, []).map(normalizePublication);
}

async function savePublications(publications: Publication[]): Promise<void> {
  await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(publications));
}

async function loadSearchHistory(): Promise<string[]> {
  const stored = await AsyncStorage.getItem(HISTORY_KEY);
  return safeParseJson<string[]>(stored, []).filter((item) => typeof item === 'string' && item.trim().length > 0);
}

async function saveSearchHistoryItems(history: string[]): Promise<void> {
  await AsyncStorage.setItem(HISTORY_KEY, JSON.stringify(history));
}

export async function getStoredPublications(): Promise<Publication[]> {
  const publications = await loadStoredPublications();
  return publications.sort((a, b) => b.year - a.year);
}

export async function getPublicationById(id: string): Promise<Publication | null> {
  const publications = await loadStoredPublications();
  return publications.find((publication) => publication.id === id) ?? null;
}

export async function savePublication(publication: Publication): Promise<Publication[]> {
  const publications = await loadStoredPublications();
  const normalized = normalizePublication(publication);
  const updated = publications.filter((item) => item.id !== normalized.id);
  updated.push(normalized);
  await savePublications(updated);
  return updated.sort((a, b) => b.year - a.year);
}

export async function deletePublication(id: string): Promise<Publication[]> {
  const publications = await loadStoredPublications();
  const updated = publications.filter((item) => item.id !== id);
  await savePublications(updated);
  return updated.sort((a, b) => b.year - a.year);
}

export async function getSearchHistory(): Promise<string[]> {
  return loadSearchHistory();
}

export async function saveSearchHistory(query: string): Promise<string[]> {
  const trimmed = query.trim();
  if (!trimmed) return loadSearchHistory();

  const history = await loadSearchHistory();
  const unique = [trimmed, ...history.filter((item) => item !== trimmed)].slice(0, 20);
  await saveSearchHistoryItems(unique);
  return unique;
}

export async function clearSearchHistory(): Promise<void> {
  await AsyncStorage.removeItem(HISTORY_KEY);
}

export async function getPublicationStats() {
  const publications = await getStoredPublications();
  const byYear: Record<string, number> = {};
  const byType: Record<string, number> = {};
  const byLanguage: Record<string, number> = {};

  publications.forEach((publication) => {
    const year = publication.year.toString();
    const type = publication.fileType || 'pdf';
    const lang = publication.language || 'unknown';

    byYear[year] = (byYear[year] || 0) + 1;
    byType[type] = (byType[type] || 0) + 1;
    byLanguage[lang] = (byLanguage[lang] || 0) + 1;
  });

  return {
    total: publications.length,
    byYear,
    byType,
    byLanguage,
  };
}