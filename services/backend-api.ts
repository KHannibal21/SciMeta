import Constants from "expo-constants";
import { Platform } from "react-native";

// ============================================================================
// ТИПТЕР ЖӘНЕ ИНТЕРФЕЙСТЕР
// ============================================================================

/** API клиентінің конфигурациясы */
export interface APIConfig {
  baseUrl: string;
  timeout: number;
  maxRetries: number;
  retryDelay: number;
  warmupEnabled: boolean;
}

/** Базалық API жауабы */
export interface APIResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: string;
  status?: number;
  duration?: number;
  attempt?: number;
}

/** Файл жүктеу прогресі */
export interface UploadProgress {
  loaded: number;
  total: number;
  percentage: number;
}

/** Метадеректер публикациясы (серверден) */
export interface PublicationMetadata {
  filename?: string;
  title?: string;
  authors: string[];
  abstract?: string;
  keywords: string[];
  sections: Array<{
    number?: string;
    title: string;
    content?: string;
    level?: number;
  }>;
  references: string[];
  num_references: number;
  doi?: string;
  language?: string;
  year?: number;
  classification?: {
    label: string;
    confidence?: number;
    scores?: Record<string, number>;
    model_used?: string;
    user_corrected?: boolean;
  };
  embedding?: number[];
  entities: Array<{
    text: string;
    type: string;
    score?: number;
  }>;
  summary?: string;
  domain?: string;
  status?: string;
  journal?: string;
  ml_version?: string;
  _confidence?: Record<string, number>;
  _methods?: Record<string, string>;
}

/** Серверден келген публикация */
export interface ServerPublication {
  id: number;
  serverId: number;
  filename: string;
  title?: string;
  metadata: PublicationMetadata;
  createdAt: string;
  updatedAt?: string;
  deleted?: boolean;
}

/** Жүктеу нәтижесі */
export interface UploadResponse {
  id: number;
  filename: string;
  metadata: PublicationMetadata;
}

/** Семантикалық іздеу нәтижесі */
export interface SearchResult {
  serverId: number;
  similarity: number;
  title?: string;
  metadata?: PublicationMetadata;
}

/** Семантикалық іздеу жауабы */
export interface SearchResponse {
  results: SearchResult[];
}

/** Кері байланыс сұранысы */
export interface FeedbackRequest {
  publication_id: number;
  corrected_label: string;
}

/** Кері байланыс жауабы */
export interface FeedbackResponse {
  success: boolean;
  feedback_id: number;
  message: string;
}

/** Оқыту сұранысы */
export interface TrainRequest {
  use_feedback: boolean;
  epochs: number;
  additional_csv?: string;
}

/** Оқыту жауабы */
export interface TrainResponse {
  success: boolean;
  samples: number;
  metrics?: Record<string, unknown>;
  message: string;
}

/** Статистика */
export interface Statistics {
  total_publications: number;
  with_embeddings: number;
  feedback_count: number;
  recent_30d: number;
  avg_per_day: number;
}

/** ML мәртебесі */
export interface MLStatus {
  bert_classifier: {
    loaded: boolean;
    model_path?: string;
    exists?: boolean;
  };
  keybert: { loaded: boolean; available?: boolean };
  spacy: { loaded: boolean; available?: boolean };
  embedder: { loaded: boolean; model?: string; available?: boolean };
  fallback_tfidf: { loaded: boolean };
}

/** Health check */
export interface HealthStatus {
  status: "ok" | "error";
  version: string;
  models: Record<string, boolean>;
}

/** Диагностика нәтижесі */
export interface NetworkDiagnostics {
  serverReachable: boolean;
  latencyMs: number;
  serverVersion?: string;
  error?: string;
  timestamp: string;
}

/** Backup endpoint жауабы */
export interface BackupResponse {
  success: boolean;
  backup_path: string;
  message: string;
}

/** Feedback list endpoint жауабы */
export interface FeedbackListResponse {
  feedback: unknown[];
  count: number;
}

/** API root endpoint жауабы */
export interface APIInfoResponse {
  name: string;
  version: string;
  docs: string;
  health: string;
  endpoints: Record<string, string>;
}

// ============================================================================
// КОНФИГУРАЦИЯ (ТЕК .env-ден!)
// ============================================================================
function getAPIConfig(): APIConfig {
  const envUrl =
    (Constants.expoConfig?.extra as Record<string, string> | undefined)
      ?.EXPO_PUBLIC_API_URL ||
    (Constants.expoConfig?.extra as Record<string, string> | undefined)
      ?.apiUrl ||
    (process.env as Record<string, string | undefined>)?.EXPO_PUBLIC_API_URL;

  if (!envUrl || !envUrl.trim()) {
    const errorMsg = [
      "❌ EXPO_PUBLIC_API_URL .env файлында көрсетілмеген!",
      "",
      "📝 Жоба түбінде .env файлын жасаңыз:",
      "   EXPO_PUBLIC_API_URL=http://СІЗДІҢ_IP:8000",
      "",
      "🔍 IP адресті білу: ipconfig | findstr IPv4",
      "",
      "🔄 .env жасағаннан кейін қайта іске қосыңыз:",
      "   npx expo start --clear",
      "",
      "📦 Егер APK жиналған болса — қайта жинаңыз:",
      "   npx expo run:android",
    ].join("\n");
    console.error(errorMsg);
    throw new Error(errorMsg);
  }

  const baseUrl = envUrl.trim().replace(/\/+$/, "");
  console.log("✅ [API] URL .env-ден жүктелді:", baseUrl);

  return {
    baseUrl,
    timeout: 300_000, // 5 минут (ML анализ үшін көп уақыт керек)
    maxRetries: 3,
    retryDelay: 1000,
    warmupEnabled: true,
  };
}

const CONFIG = getAPIConfig();
export const API_BASE = CONFIG.baseUrl;

// ============================================================================
// CONNECTION STATE (warm-up tracking)
// ============================================================================
let lastSuccessfulRequestTime = 0;
const WARMUP_THRESHOLD_MS = 30_000; // 30 секунд
let warmupRecentlyFailed = false;
let warmupFailureTime = 0;
const WARMUP_COOLDOWN_MS = 10_000; // 10 секунд cooldown

console.log("🌐 [API] Сервер URL:", API_BASE);
console.log("📱 [API] Платформа:", Platform.OS);

// ============================================================================
// КӨМЕКШІ ФУНКЦИЯЛАР
// ============================================================================
function getMimeType(filename: string): string {
  const ext = filename.split(".").pop()?.toLowerCase() ?? "";
  const mimeTypes: Record<string, string> = {
    pdf: "application/pdf",
    docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    doc: "application/msword",
    txt: "text/plain",
    md: "text/markdown",
    text: "text/plain",
    rst: "text/plain",
  };
  return mimeTypes[ext] || "application/octet-stream";
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function getJitteredDelay(baseDelay: number, attempt: number): number {
  const exponential = baseDelay * Math.pow(2, attempt - 1);
  const jitter = Math.random() * baseDelay * 0.5;
  return Math.min(exponential + jitter, 30_000);
}

function createTimeoutController(timeoutMs: number) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => {
    try {
      controller.abort();
    } catch {}
  }, timeoutMs);
  return { controller, timeoutId };
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}мс`;
  return `${(ms / 1000).toFixed(2)}с`;
}

// ============================================================================
// NETWORK DIAGNOSTICS
// ============================================================================
export async function diagnoseNetwork(): Promise<NetworkDiagnostics> {
  const start = Date.now();
  const timestamp = new Date().toISOString();
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000);
    const response = await fetch(`${API_BASE}/health`, {
      method: "GET",
      signal: controller.signal,
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "Cache-Control": "no-cache",
      },
    });
    clearTimeout(timeoutId);
    const latency = Date.now() - start;
    if (response.ok) {
      let data: HealthStatus | undefined;
      try {
        data = (await response.json()) as HealthStatus;
      } catch {}
      return {
        serverReachable: true,
        latencyMs: latency,
        serverVersion: data?.version,
        timestamp,
      };
    }
    return {
      serverReachable: false,
      latencyMs: latency,
      error: `HTTP ${response.status}`,
      timestamp,
    };
  } catch (error: unknown) {
    const latency = Date.now() - start;
    const err = error as Error & { name?: string };
    return {
      serverReachable: false,
      latencyMs: latency,
      error: err.name === "AbortError" ? "Timeout" : err.message,
      timestamp,
    };
  }
}

// ============================================================================
// WARM-UP
// ============================================================================
async function warmupConnection(): Promise<boolean> {
  if (!CONFIG.warmupEnabled) return true;
  const timeSinceLastRequest = Date.now() - lastSuccessfulRequestTime;
  if (timeSinceLastRequest < WARMUP_THRESHOLD_MS) return true;
  if (warmupRecentlyFailed && Date.now() - warmupFailureTime < WARMUP_COOLDOWN_MS) {
    console.warn("⚠️  [API] Warm-up cooldown, өткізіп жіберу");
    return true;
  }
  console.log(`🔥 [API] Warm-up қажет (соңғы сұраныс ${formatDuration(timeSinceLastRequest)} бұрын)`);
  const diagnostics = await diagnoseNetwork();
  if (diagnostics.serverReachable) {
    console.log(`✅ [API] Warm-up сәтті (latency: ${diagnostics.latencyMs}мс)`);
    warmupRecentlyFailed = false;
    return true;
  }
  console.warn(`⚠️  [API] Warm-up сәтсіз: ${diagnostics.error}. Бірақ негізгі сұранысты жібереміз`);
  warmupRecentlyFailed = true;
  warmupFailureTime = Date.now();
  return false;
}

// ============================================================================
// HTTP КЛИЕНТ (RETRY + JITTER)
// ============================================================================
interface HttpRequestOptions extends RequestInit {
  warmup?: boolean;
  noRetry?: boolean;
}

async function httpRequest<T>(
  endpoint: string,
  options: HttpRequestOptions = {},
  retries = CONFIG.maxRetries
): Promise<APIResponse<T>> {
  const { warmup = false, noRetry = false, ...fetchOptions } = options;
  const url = `${API_BASE}${endpoint}`;
  const startTime = Date.now();

  if (warmup) {
    await warmupConnection();
  }

  for (let attempt = 1; attempt <= retries; attempt++) {
    const { controller, timeoutId } = createTimeoutController(CONFIG.timeout);

    try {
      console.log(`📡 [API] ${fetchOptions.method || "GET"} ${endpoint} (әрекет ${attempt}/${retries})`);
      const response = await fetch(url, {
        ...fetchOptions,
        signal: controller.signal,
        headers: {
          Accept: "application/json",
          "Cache-Control": "no-cache",
          ...fetchOptions.headers,
        },
        cache: "no-store",
      });
      clearTimeout(timeoutId);
      const duration = Date.now() - startTime;

      if (response.ok) {
        const contentType = response.headers.get("content-type");
        let data: T;
        if (contentType?.includes("application/json")) {
          data = (await response.json()) as T;
        } else {
          data = (await response.text()) as unknown as T;
        }
        lastSuccessfulRequestTime = Date.now();
        return { success: true, data, status: response.status, duration, attempt };
      }

      let errorDetail = `HTTP ${response.status}`;
      try {
        const errorJson = (await response.json()) as { detail?: string; error?: string };
        errorDetail = errorJson.detail || errorJson.error || errorDetail;
      } catch {
        errorDetail = await response.text().catch(() => errorDetail);
      }

      if (response.status >= 400 && response.status < 500 && response.status !== 429) {
        return { success: false, error: errorDetail, status: response.status, duration, attempt };
      }

      if (noRetry || attempt >= retries) {
        return { success: false, error: errorDetail, status: response.status, duration, attempt };
      }

      const delay = getJitteredDelay(CONFIG.retryDelay, attempt);
      console.warn(`⚠️  [API] ${response.status} қатесі, ${formatDuration(delay)} кейін қайта әрекет...`);
      await sleep(delay);
    } catch (error: unknown) {
      clearTimeout(timeoutId);
      const duration = Date.now() - startTime;
      const err = error as Error & { name?: string; message?: string };

      if (err.name === "AbortError") {
        if (attempt >= retries || noRetry) {
          return { success: false, error: `Таймаут: сервер ${CONFIG.timeout / 1000} секунд жауап бермейді`, duration, attempt };
        }
        const delay = getJitteredDelay(CONFIG.retryDelay, attempt);
        console.warn(`⚠️  [API] Timeout, ${formatDuration(delay)} кейін қайта әрекет...`);
        await sleep(delay);
        continue;
      }

      const msg = err.message ?? "";
      if (
        msg.includes("Network request failed") ||
        msg.includes("TypeError: Network request failed") ||
        msg.includes("ECONNRESET") ||
        msg.includes("ECONNREFUSED") ||
        msg.includes("Failed to fetch")
      ) {
        if (attempt >= retries || noRetry) {
          return { success: false, error: formatNetworkError(msg), duration, attempt };
        }
        const delay = getJitteredDelay(CONFIG.retryDelay, attempt);
        console.warn(`⚠️  [API] Network қатесі, ${formatDuration(delay)} кейін қайта әрекет...`, msg);
        await sleep(delay);
        continue;
      }

      return { success: false, error: msg || "Белгісіз қате", duration, attempt };
    }
  }
  return { success: false, error: "Максималды әрекеттер саны асып кетті" };
}

function formatNetworkError(rawError: string): string {
  return [
    `Сервер қолжетімсіз: ${API_BASE}`,
    "",
    "🔍 Тексеріңіз:",
    "  • Backend іске қосылған (uvicorn app.main:app --host 0.0.0.0)",
    "  • Телефон мен ПК бір Wi-Fi желісінде",
    "  • 8000 порты firewall-да ашық",
    "  • .env файлында IP адрес дұрыс көрсетілген",
    "",
    `Техникалық қате: ${rawError}`,
  ].join("\n");
}

// ============================================================================
// UPLOAD (XMLHttpRequest, прогресс)
// ============================================================================
export async function uploadFileAsync(
  uri: string,
  name: string,
  onProgress?: (progress: UploadProgress) => void
): Promise<UploadResponse> {
  const url = `${API_BASE}/upload`;
  await warmupConnection();
  console.log(`📤 [API] Жүктелуде: ${name}`);

  for (let attempt = 1; attempt <= CONFIG.maxRetries; attempt++) {
    const { controller, timeoutId } = createTimeoutController(CONFIG.timeout);

    try {
      const data = await new Promise<UploadResponse>((resolve, reject) => {
        const xhr = new XMLHttpRequest();

        const handleAbort = () => {
          try {
            xhr.abort();
          } catch {}
        };
        if (controller.signal.aborted) {
          const abortedError = new Error("AbortError") as Error & { name: string };
          abortedError.name = "AbortError";
          reject(abortedError);
          return;
        }
        controller.signal.addEventListener("abort", handleAbort, { once: true });

        if (xhr.upload) {
          xhr.upload.addEventListener("progress", (event: ProgressEvent) => {
            if (event.lengthComputable && event.total > 0) {
              const percentage = Math.round((event.loaded / event.total) * 100);
              onProgress?.({ loaded: event.loaded, total: event.total, percentage });
            }
          });
        }

        xhr.onload = () => {
          controller.signal.removeEventListener("abort", handleAbort);
          clearTimeout(timeoutId);
          if (xhr.status >= 200 && xhr.status < 300) {
            try {
              const parsed = JSON.parse(xhr.responseText) as UploadResponse;
              resolve(parsed);
            } catch {
              reject(new Error(`JSON parse сәтсіз: ${xhr.responseText.slice(0, 200)}`));
            }
          } else {
            const err = new Error(`HTTP ${xhr.status}: ${xhr.responseText.slice(0, 200)}`) as Error & { status?: number };
            err.status = xhr.status;
            reject(err);
          }
        };

        xhr.onerror = () => {
          controller.signal.removeEventListener("abort", handleAbort);
          clearTimeout(timeoutId);
          reject(new Error("Network request failed"));
        };

        xhr.ontimeout = () => {
          controller.signal.removeEventListener("abort", handleAbort);
          clearTimeout(timeoutId);
          const err = new Error("AbortError") as Error & { name: string };
          err.name = "AbortError";
          reject(err);
        };

        xhr.onabort = () => {
          controller.signal.removeEventListener("abort", handleAbort);
          clearTimeout(timeoutId);
          const err = new Error("AbortError") as Error & { name: string };
          err.name = "AbortError";
          reject(err);
        };

        const form = new FormData();
        const fileEntry = { uri, name, type: getMimeType(name) };
        form.append("file", fileEntry as unknown as Blob);

        xhr.open("POST", url, true);
        xhr.setRequestHeader("Accept", "application/json");
        xhr.timeout = CONFIG.timeout;
        xhr.send(form);
      });

      lastSuccessfulRequestTime = Date.now();
      console.log(`✅ [API] Жүктеу аяқталды: ID ${data.id}`);
      onProgress?.({ loaded: 1, total: 1, percentage: 100 });
      return data;
    } catch (error: unknown) {
      clearTimeout(timeoutId);
      const err = error as Error & { name?: string; message?: string };

      if (attempt >= CONFIG.maxRetries) {
        if (err.name === "AbortError") {
          throw new Error("Таймаут: сервер 5 минут жауап бермейді");
        }
        const msg = err.message ?? "";
        if (msg.includes("Network request failed") || msg.includes("TypeError: Network request failed") || msg.includes("ECONNRESET")) {
          throw new Error(formatNetworkError(msg));
        }
        throw error;
      }

      const delay = getJitteredDelay(CONFIG.retryDelay, attempt);
      console.warn(`⚠️  [API] Upload қатесі (${err.message?.slice(0, 50) ?? "белгісіз"}), ${formatDuration(delay)} кейін қайта әрекет...`);
      await sleep(delay);
    }
  }

  throw new Error("Upload: максималды әрекеттер саны асып кетті");
}

// ============================================================================
// METADATA CRUD
// ============================================================================
export async function getServerMetadata(id: string | number): Promise<PublicationMetadata> {
  const result = await httpRequest<PublicationMetadata>(`/metadata/${id}`);
  if (!result.success) throw new Error(result.error || "Метадеректерді алу сәтсіз");
  return result.data!;
}

export async function getServerRaw(id: string | number): Promise<string> {
  const result = await httpRequest<string>(`/metadata/${id}/raw`);
  if (!result.success) throw new Error(result.error || "Бастапқы мәтінді алу сәтсіз");
  return result.data!;
}

export async function updateServerMetadata(id: string | number, updates: Partial<PublicationMetadata>): Promise<PublicationMetadata> {
  const result = await httpRequest<PublicationMetadata>(`/metadata/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  });
  if (!result.success) throw new Error(result.error || "Метадеректерді жаңарту сәтсіз");
  return result.data!;
}

export async function deleteServerPublication(id: string | number, hard = false): Promise<void> {
  await warmupConnection();
  const result = await httpRequest<unknown>(`/metadata/${id}?hard=${hard}`, { method: "DELETE" });
  if (!result.success) throw new Error(result.error || "Публикацияны жою сәтсіз");
  await sleep(500);
}

export async function reanalyzePublication(id: string | number): Promise<PublicationMetadata> {
  console.log(`🔄 [API] ${id} публикацияны қайта талдау...`);
  await warmupConnection();
  const result = await httpRequest<PublicationMetadata>(`/reanalyze/${id}`, { method: "POST" });
  if (!result.success) throw new Error(result.error || "Қайта талдау сәтсіз");
  console.log(`✅ [API] Қайта талдау аяқталды`);
  return result.data!;
}

// ============================================================================
// EXPORT
// ============================================================================
export async function exportPublication(id: string | number, format: "json" | "xml" | "bibtex" | "dublin" = "json"): Promise<string | PublicationMetadata> {
  const result = await httpRequest<string | PublicationMetadata>(`/metadata/${id}/export?format=${format}`);
  if (!result.success) throw new Error(result.error || "Публикацияны экспорттау сәтсіз");
  return result.data!;
}

// ============================================================================
// SEARCH
// ============================================================================
export async function serverSemanticSearch(query: string, limit = 15): Promise<SearchResult[]> {
  console.log(`🔍 [API] Семантикалық іздеу: "${query}" (шектеу: ${limit})`);
  const result = await httpRequest<SearchResponse>("/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, limit }),
  });
  if (!result.success) throw new Error(result.error || "Семантикалық іздеу сәтсіз");
  console.log(`✅ [API] ${result.data!.results.length} нәтиже табылды`);
  return result.data!.results;
}

export async function serverTextSearch(query: string, limit = 50): Promise<ServerPublication[]> {
  console.log(`🔍 [API] Мәтінді іздеу: "${query}" (шектеу: ${limit})`);
  const result = await httpRequest<ServerPublication[]>(`/search?q=${encodeURIComponent(query)}&limit=${limit}`);
  if (!result.success) throw new Error(result.error || "Мәтінді іздеу сәтсіз");
  console.log(`✅ [API] ${result.data!.length} нәтиже табылды`);
  return result.data!;
}

// ============================================================================
// LIST
// ============================================================================
export async function listServerPublications(offset = 0, limit = 50, query?: string): Promise<ServerPublication[]> {
  let endpoint = `/publications?offset=${offset}&limit=${limit}`;
  if (query) endpoint += `&q=${encodeURIComponent(query)}`;
  const result = await httpRequest<ServerPublication[]>(endpoint);
  if (!result.success) throw new Error(result.error || "Публикациялар тізімін алу сәтсіз");
  return result.data!;
}

// ============================================================================
// FEEDBACK & TRAINING
// ============================================================================
export async function submitFeedback(request: FeedbackRequest): Promise<FeedbackResponse> {
  console.log(`💬 [API] ${request.publication_id} публикация үшін кері байланыс: ${request.corrected_label}`);
  const result = await httpRequest<FeedbackResponse>("/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  if (!result.success) throw new Error(result.error || "Кері байланысты жіберу сәтсіз");
  console.log(`✅ [API] Кері байланыс сақталды: ID ${result.data!.feedback_id}`);
  return result.data!;
}

export async function getAllFeedback(): Promise<unknown[]> {
  const result = await httpRequest<FeedbackListResponse>("/feedback");
  if (!result.success) throw new Error(result.error || "Кері байланысты алу сәтсіз");
  return result.data!.feedback;
}

export async function trainModel(request: TrainRequest): Promise<TrainResponse> {
  console.log(`🎓 [API] Модельді оқыту басталуда (эпохалар: ${request.epochs})`);
  console.warn("⚠️  [API] Бұл бірнеше минут алуы мүмкін!");
  await warmupConnection();
  const result = await httpRequest<TrainResponse>("/train", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  if (!result.success) throw new Error(result.error || "Оқыту сәтсіз");
  console.log(`✅ [API] Оқыту аяқталды: ${result.data!.samples} үлгі`);
  return result.data!;
}

// ============================================================================
// STATISTICS & HEALTH
// ============================================================================
export async function getStatistics(): Promise<Statistics> {
  const result = await httpRequest<Statistics>("/statistics");
  if (!result.success) throw new Error(result.error || "Статистиканы алу сәтсіз");
  return result.data!;
}

export async function checkServerHealth(): Promise<HealthStatus> {
  const result = await httpRequest<HealthStatus>("/health");
  if (!result.success) throw new Error(result.error || "Health check сәтсіз");
  return result.data!;
}

export async function isServerAvailable(): Promise<boolean> {
  try {
    const diagnostics = await diagnoseNetwork();
    return diagnostics.serverReachable;
  } catch {
    return false;
  }
}

export async function getMLStatus(): Promise<MLStatus> {
  const result = await httpRequest<MLStatus>("/ml/status");
  if (!result.success) throw new Error(result.error || "ML мәртебесін алу сәтсіз");
  return result.data!;
}

// ============================================================================
// BACKUP & INFO
// ============================================================================
export async function createBackup(): Promise<BackupResponse> {
  console.log("💾 [API] Дерекқордың қорға көшірмесі жасалуда...");
  const result = await httpRequest<BackupResponse>("/backup", { method: "POST" });
  if (!result.success) throw new Error(result.error || "Қорға көшірме жасау сәтсіз");
  console.log(`✅ [API] Қорға көшірме жасалды: ${result.data!.backup_path}`);
  return result.data!;
}

export async function getAPIInfo(): Promise<APIInfoResponse> {
  const result = await httpRequest<APIInfoResponse>("/");
  if (!result.success) throw new Error(result.error || "API ақпаратын алу сәтсіз");
  return result.data!;
}

// ============================================================================
// ЭКСПОРТТАР
// ============================================================================
export default {
  API_BASE,
  CONFIG,
  diagnoseNetwork,
  uploadFileAsync,
  getServerMetadata,
  getServerRaw,
  updateServerMetadata,
  deleteServerPublication,
  reanalyzePublication,
  exportPublication,
  serverSemanticSearch,
  serverTextSearch,
  listServerPublications,
  submitFeedback,
  getAllFeedback,
  trainModel,
  getStatistics,
  checkServerHealth,
  isServerAvailable,
  getMLStatus,
  createBackup,
  getAPIInfo,
};