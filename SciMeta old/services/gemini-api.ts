import * as FileSystem from 'expo-file-system/legacy';

// Актуальные модели Gemini, поддерживающие загрузку документов
type GeminiModel =
  | 'gemini-3-pro-preview'
  | 'gemini-3-flash-preview'
  | 'gemini-2.5-pro'
  | 'gemini-2.5-flash'
  | 'gemini-2.5-flash-lite';

// Интерфейс метаданных, возвращаемых моделью
export interface PublicationMetadata {
  title: string;
  authors: string[];
  abstract: string;
  keywords: string[];
  doi?: string;
  language: string;
  year: number;
  citationsCount?: number;
  sections?: { title: string; content: string }[];
  references?: string[];
}

// Конфигурация моделей (порядок попыток)
const MODELS: GeminiModel[] = [
  'gemini-3-pro-preview',
  'gemini-3-flash-preview',
  'gemini-2.5-pro',
  'gemini-2.5-flash',
  'gemini-2.5-flash-lite',
];

// URL для Gemini API (v1)
const GEMINI_API_URL = 'https://generativelanguage.googleapis.com/v1/models';

// Получение ключей из .env
const PRIMARY_API_KEY = process.env.EXPO_PUBLIC_GEMINI_API_KEY;
const FALLBACK_API_KEY = process.env.EXPO_PUBLIC_GEMINI_API_KEY_FALLBACK;

const API_KEYS = [PRIMARY_API_KEY, FALLBACK_API_KEY].filter(Boolean) as string[];

if (API_KEYS.length === 0) {
  console.warn('Gemini API keys are missing. Please set EXPO_PUBLIC_GEMINI_API_KEY and/or EXPO_PUBLIC_GEMINI_API_KEY_FALLBACK in .env');
}

/**
 * Преобразует файл в base64
 */
async function fileToBase64(uri: string): Promise<string> {
  try {
    return await FileSystem.readAsStringAsync(uri, {
      encoding: 'base64',
    });
  } catch (error) {
    throw new Error(`Failed to read file: ${error}`);
  }
}

/**
 * Определяет MIME-тип по расширению файла
 */
function getMimeType(fileName: string): string {
  const ext = fileName.split('.').pop()?.toLowerCase();
  switch (ext) {
    case 'pdf':
      return 'application/pdf';
    case 'docx':
      return 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    case 'txt':
      return 'text/plain';
    default:
      return 'application/octet-stream';
  }
}

/**
 * Создаёт промпт для модели на казахском языке
 */
function createPrompt(): string {
  return `
Сен ғылыми жарияланымдарды талдайтын AI көмекшісісің. Берілген құжаттан төмендегі метадеректерді JSON форматында шығар:

{
  "title": "мақала тақырыбы (қазақша)",
  "authors": ["Автор1", "Автор2"],
  "abstract": "қысқаша мазмұны (қазақша)",
  "keywords": ["кілт сөз1 (қазақша)", "кілт сөз2 (қазақша)"],
  "doi": "DOI нөмірі (болмаса null)",
  "language": "құжаттың түпнұсқа тілі (kk, en, ru ...)",
  "year": 2025,
  "citationsCount": 42,
  "sections": [
    {"title": "Бөлім атауы (қазақша)", "content": "мәтіні (қазақша)"},
    ...
  ],
  "references": ["Дереккөз1", "Дереккөз2"]
}

Егер қандай да бір өріс табылмаса, оны JSON-да көрсетпе немесе null қой. Тек ғылыми мақалаға қатысты ақпаратты шығар.

**МАҢЫЗДЫ:** Құжат қай тілде жазылса да, **барлық мәтіндік өрістерді** (title, abstract, keywords, sections) **қазақ тіліне аудар**. Ал language өрісінде құжаттың түпнұсқа тілін көрсет (мысалы, егер ағылшын болса — "en", орысша болса — "ru", қазақша болса — "kk").

Басқа ештеңе жазба, тек JSON.
  `.trim();
}

/**
 * Отправляет запрос к Gemini API с файлом, используя конкретный API-ключ
 */
async function callGeminiWithFile(
  model: GeminiModel,
  base64File: string,
  mimeType: string,
  prompt: string,
  apiKey: string
): Promise<any> {
  const url = `${GEMINI_API_URL}/${model}:generateContent?key=${apiKey}`;

  const requestBody = {
    contents: [
      {
        parts: [
          { text: prompt },
          {
            inline_data: {
              mime_type: mimeType,
              data: base64File,
            },
          },
        ],
      },
    ],
    generationConfig: {
      temperature: 0.2,
      maxOutputTokens: 8192,
      topP: 0.8,
      topK: 40,
    },
  };

  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(requestBody),
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Gemini API error (${response.status}): ${errorText}`);
  }

  const data = await response.json();
  return data;
}

/**
 * Извлекает JSON из текстового ответа модели
 */
function extractJSONFromResponse(text: string): any {
  const jsonMatch = text.match(/```json\s*([\s\S]*?)\s*```/) || text.match(/{[\s\S]*}/);
  if (jsonMatch) {
    try {
      return JSON.parse(jsonMatch[1] || jsonMatch[0]);
    } catch (e) {
      console.warn('Failed to parse JSON from model response', e);
    }
  }
  throw new Error('No valid JSON found in response');
}

/**
 * Основная функция анализа документа с поддержкой резервного API-ключа
 */
export async function analyzeDocument(
  fileUri: string,
  fileName: string
): Promise<PublicationMetadata> {
  if (API_KEYS.length === 0) {
    throw new Error('No Gemini API keys configured');
  }

  const base64 = await fileToBase64(fileUri);
  const mimeType = getMimeType(fileName);
  const prompt = createPrompt();

  let lastError: Error | null = null;

  // Перебираем модели и для каждой модели – все ключи
  for (const model of MODELS) {
    for (const apiKey of API_KEYS) {
      try {
        console.log(`Trying model: ${model} with key: ${apiKey.slice(0, 8)}...`);
        const response = await callGeminiWithFile(model, base64, mimeType, prompt, apiKey);

        const candidate = response.candidates?.[0];
        if (!candidate) throw new Error('No candidates in response');

        const text = candidate.content?.parts?.map((p: any) => p.text).join('') || '';
        if (!text) throw new Error('Empty response text');

        const metadata = extractJSONFromResponse(text);
        if (!metadata.title || !metadata.authors) {
          throw new Error('Missing required fields in metadata');
        }

        // Успех – возвращаем результат
        return metadata as PublicationMetadata;
      } catch (error) {
        console.warn(`Model ${model} with key ${apiKey.slice(0, 8)}... failed:`, error);
        lastError = error as Error;
        // Продолжаем со следующим ключом или моделью
      }
    }
  }

  throw new Error(`All models and API keys failed. Last error: ${lastError?.message}`);
}