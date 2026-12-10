# 🧠 SciMeta Backend

Ғылыми жарияланымдарды автоматты түрде өңдеуге, мета-белгілеуге және классификациялауға арналған толық циклді жүйе.  
**Python + FastAPI + SQLite + PyTorch (SciBERT)** стекінде жасалған.

## 📋 Мазмұны

- [Мүмкіндіктер](#мүмкіндіктер)
- [Жоба құрылымы](#жоба-құрылымы)
- [Талаптар](#талаптар)
- [Орнату](#орнату)
- [Конфигурация](#конфигурация)
- [Пайдалану](#пайдалану)
  - [1. ArXiv датасетін жинау](#1-arxiv-датасетін-жинау)
  - [2. Датасетті аудару](#2-датасетті-аудару)
  - [3. Датасеттерді біріктіру](#3-датасеттерді-біріктіру)
  - [4. Классификаторды оқыту](#4-классификаторды-оқыту)
  - [5. Серверді іске қосу](#5-серверді-іске-қосу)
  - [6. CLI клиенті арқылы жұмыс](#6-cli-клиенті-арқылы-жұмыс)
- [Диагностика](#диагностика)
- [API Құжаттамасы](#api-құжаттамасы)
- [Модельдер](#модельдер)
- [Жасалым (Build) және орналастыру](#жасалым-және-орналастыру)
- [Жиі қойылатын сұрақтар](#жиі-қойылатын-сұрақтар)
- [Лицензия](#лицензия)

## Мүмкіндіктер

- **Датасет жинау:** ArXiv-тен 14 негізгі санат бойынша теңдестірілген мақалаларды автоматты жүктеу.
- **Көптілді аударма:** Google Translate арқылы ағылшынша мақалаларды орыс және қазақ тілдеріне тегін аудару.
- **Біріктіру және дедупликация:** Үш тілді датасетті біріктіру, қайталанған мақалаларды жою.
- **Мета-белгілеу:** PDF, DOCX, TXT файлдарынан мәтінді шығару, авторларды, тақырыптарды, аннотацияларды, кілт сөздерді анықтау (spaCy NER, KeyBERT, эвристика).
- **Классификация:** 14 санатқа жіктеу (SciBERT + TF‑IDF fallback).
- **Семантикалық іздеу:** Sentence‑BERT эмбеддингтері арқылы косинус ұқсастықпен іздеу.
- **Кері байланыс және дообучение:** Пайдаланушы түзетулері бойынша модельді қайта оқыту.
- **REST API:** FastAPI, Swagger UI автоматты құжаттама.
- **CLI клиент:** Барлық операцияларды терминалдан басқару (жүктеу, іздеу, статистика).
- **Тұрақтылық:** SQLite WAL режимі, чекпоинттер, graceful shutdown, retry логикасы.

## Жоба құрылымы
SciMeta/
├── app/ # Backend қосымшасы
│ ├── main.py # FastAPI кіру нүктесі
│ ├── database.py # SQLite/SQLModel дерекқор қабаты
│ ├── nlp.py # NLP пайплайны (NER, классификация, эмбеддингтер)
│ ├── extractor.py # PDF/DOCX/TXT мәтінін шығару
│ ├── schemas.py # Pydantic схемалары
│ └── train_bert_classifier.py # SciBERT оқыту скрипті
├── backend/scripts/ # Көмекші скрипттер
│ ├── collect_arxiv_dataset.py # ArXiv датасетін жинау
│ ├── translate_dataset.py # Датасетті аудару (Google Translate)
│ └── merge_multilingual.py # Үш тілді датасеттерді біріктіру
├── data/ # Деректер, жүктелген файлдар, модельдер
│ ├── uploads/ # Пайдаланушы жүктеген файлдар
│ └── training/ # Оқытуға арналған уақытша CSV
├── models/ # Сақталған ML модельдері
│ └── bert_classifier/ # Fine-tuned SciBERT
├── logs/ # Лог файлдары
├── debug_analyze.py # Жүйе диагностикасы
├── requirements.txt # Python тәуелділіктері
└── README.md # Бұл файл

text

## Талаптар

- **Python 3.10+** (3.11 немесе 3.12 ұсынылады)
- **16 GB RAM** (үлкен модельдер үшін)
- **20 GB бос диск кеңістігі**
- **Windows 10/11, Linux, macOS**
- **AMD GPU иелері үшін:** PyTorch CPU режимінде жұмыс істейді (CUDA қажет емес)

## Орнату

1. **Репозиторийді клондаңыз:**
   ```bash
   git clone <repo_url> SciMeta
   cd SciMeta
Виртуалды орта құрыңыз (ұсынылады):

python -m venv venv
source venv/bin/activate      # Linux/macOS
venv\Scripts\activate         # Windows
Тәуелділіктерді орнатыңыз:

pip install -r requirements.txt
spaCy модельдерін жүктеңіз:

python -m spacy download en_core_web_sm
python -m spacy download xx_ent_wiki_sm
Tesseract OCR (міндетті емес):
Егер сканерленген PDF-термен жұмыс істесеңіз, Tesseract орнатыңыз және PATH-қа қосыңыз.

Конфигурация
Негізгі баптаулар app/main.py ішіндегі AppConfig класында.
Маңызды айнымалылар:

Айнымалы	Сипаттамасы	Әдепкі мәні
MAX_UPLOAD_SIZE_MB	Жүктелетін файлдың максималды өлшемі	100
ALLOWED_ORIGINS	CORS рұқсат етілген домендер	http://localhost:3000,http://localhost:5173
SCIMETA_API_URL	API серверінің URL-і (клиент үшін)	http://localhost:8000
Оларды .env файлы арқылы қайта анықтауға болады.

Пайдалану
## 1. ArXiv датасетін жинау
Барлық 14 санат бойынша 4000 теңдестірілген мақала жинау:

python backend/scripts/collect_arxiv_dataset.py `
  --all-categories `
  --total-max 4000 `
  --balance-by label `
  --output-dir data `
  --output-filename arxiv_balanced

## 2. Датасетті аудару
Аудару скрипті backend/scripts/translate_dataset.py.
Алдымен орыс тіліне, содан кейін қазақ тіліне аударыңыз:

python backend/scripts/translate_dataset.py `
  --input data/arxiv_balanced.csv `
  --output-dir data/translated `
  --languages ru `
  --workers 2

python backend/scripts/translate_dataset.py `
  --input data/arxiv_balanced.csv `
  --output-dir data/translated `
  --languages kk `
  --workers 2

## 3. Датасеттерді біріктіру
Аударылған файлдарды бір мультиязычный CSV-ге біріктіру:

python backend/scripts/merge_multilingual.py `
  --en data/arxiv_balanced.csv `
  --ru data/translated/arxiv_balanced_ru.csv `
  --kk data/translated/arxiv_balanced_kk.csv `
  --output data/arxiv_multilingual_final.csv `
  --max-per-class 1000

## 4. Классификаторды оқыту

python app/train_bert_classifier.py `
  --data data/arxiv_multilingual_final.csv `
  --output-dir models/bert_classifier `
  --model bert-base-multilingual-cased `
  --multilingual `
  --epochs 4 `
  --batch-size 4
## 5. Серверді іске қосу

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
API құжаттамасы http://localhost:8000/docs мекенжайында қолжетімді.

## 6. CLI клиенті арқылы жұмыс
Клиент скрипті backend/sample_client.py. Серверге қосылып, файл жүктеу, іздеу және т.б. әрекеттерді орындауға мүмкіндік береді:

# Health check
python backend/sample_client.py --api-url http://localhost:8000 health

# PDF жүктеу
python backend/sample_client.py upload document.pdf

# Тізім
python backend/sample_client.py list

# Семантикалық іздеу
python backend/sample_client.py search "machine learning"

## Диагностика
Жүйенің барлық компоненттерін тексеру үшін арнайы debug_analyze.py скриптін іске қосыңыз:

python debug_analyze.py
Ол дерекқорды, NLP модельдерін, экстракторды және FastAPI импортын тексереді.

## API Құжаттамасы
Толық интерактивті құжаттама сервер іске қосылғаннан кейін қолжетімді:

Swagger UI: http://localhost:8000/docs

ReDoc: http://localhost:8000/redoc

Негізгі эндпоинттер:

Әдіс	Жол	Сипаттамасы
POST	/upload	Файл жүктеу және мета-белгілеу
GET	/metadata/{id}	Метадеректерді алу
POST	/search	Семантикалық іздеу
GET	/search?q=...	Мәтінді іздеу
GET	/publications	Пагинациямен тізім
POST	/feedback	Пайдаланушы түзетуін жіберу
POST	/train	Модельді дообучить ету
GET	/statistics	Жүйе статистикасы
GET	/health	Денсаулық тексеруі

## Модельдер
Классификация:

bert-base-multilingual-cased (мультиязычный) немесе allenai/scibert_scivocab_uncased (ағылшынша).

TF‑IDF + LogisticRegression (резерв).

NER (атаулы мәндерді тану):

en_core_web_sm (ағылшынша), xx_ent_wiki_sm (көптілді).

Эмбеддингтер: all-MiniLM-L6-v2 (Sentence‑BERT).

Кілт сөздер: KeyBERT (all-MiniLM-L6-v2).

Барлық модельдер бірінші сұраныс кезінде автоматты жүктеледі (lazy loading).

## Жасалым және орналастыру
Production ортаға шығару үшін:

uvicorn орнына gunicorn + uvicorn жұмысшыларын пайдаланыңыз (Linux).

.env файлында CORS_ORIGINS-ты нақты доменге өзгертіңіз.

SQLite орнына PostgreSQL ауысуға болады (SQLModel үйлесімді).

Модельдерді алдын ала жылыту үшін ensure_models() функциясын қолданыңыз.

## Жиі қойылатын сұрақтар
Q: Неліктен PyTorch CPU режимінде?
A: Vega 8 GPU DirectML-мен баяу жұмыс істейді. CPU-да шағын модельдер (SciBERT) жылдамырақ.

Q: Аудару кезінде көптеген қателер шығады.
A: Google Translate тегін API-інде rate limit бар. --rate-limit параметрін үлкейтіңіз немесе --workers азайтыңыз.

Q: Бірінші сұраныс ұзақ орындалады.
A: Модельдер бірінші жүктелгенде суық старт болады. Бұл қалыпты жағдай. Серверді іске қосқанда ensure_models() шақырылады.

## Лицензия
MIT License. Еркін пайдалануға және өзгертуге болады.