#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SciMeta Debug Analyzer – жүйені толық диагностикалау скрипті.
Барлық компоненттердің жұмыс істеп тұрғанын тексереді.
"""

import logging
import sys
import time
from pathlib import Path

# ============================================================================
# ЛОГТАУ
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("debug_analyzer")

# ============================================================================
# ЖОБА ТҮБІРЛІК КАТАЛОГЫ
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# ============================================================================
# ТӘУЕЛДІЛІКТЕРДІ ТЕКСЕРУ
# ============================================================================
MISSING = []
try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    MISSING.append("torch")

try:
    import transformers
    TRANSFORMERS_AVAILABLE = True
except ImportError:
    TRANSFORMERS_AVAILABLE = False
    MISSING.append("transformers")

try:
    import spacy
    SPACY_AVAILABLE = True
except ImportError:
    SPACY_AVAILABLE = False
    MISSING.append("spacy")

try:
    import sentence_transformers
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SENTENCE_TRANSFORMERS_AVAILABLE = False
    MISSING.append("sentence-transformers")

try:
    from keybert import KeyBERT
    KEYBERT_AVAILABLE = True
except ImportError:
    KEYBERT_AVAILABLE = False
    MISSING.append("keybert")

try:
    import sklearn
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False
    MISSING.append("scikit-learn")

try:
    import pdfminer
    PDFMINER_AVAILABLE = True
except ImportError:
    PDFMINER_AVAILABLE = False

try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False

try:
    import docx
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import langdetect
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False

try:
    import PIL
    import pytesseract
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False

# ============================================================================
# НЕГІЗГІ ДИАГНОСТИКАЛЫҚ ФУНКЦИЯ
# ============================================================================
def run_diagnostics():
    """Толық жүйе диагностикасын орындайды."""
    logger.info("=" * 80)
    logger.info("🔍 SciMeta DEBUG ANALYZER")
    logger.info("=" * 80)

    # 1. Конфигурация және директориялар
    logger.info("\n📁 1. Конфигурация және директориялар")
    required_dirs = {
        "BASE_DIR": BASE_DIR,
        "DATA_DIR": BASE_DIR / "data",
        "MODEL_DIR": BASE_DIR / "models",
        "BERT_MODEL_DIR": BASE_DIR / "models" / "bert_classifier",
        "UPLOAD_DIR": BASE_DIR / "data" / "uploads",
        "TRAINING_DIR": BASE_DIR / "data" / "training",
    }
    for name, path in required_dirs.items():
        exists = path.exists()
        logger.info(f"   {name}: {path} {'✅' if exists else '❌'}")
        if not exists:
            try:
                path.mkdir(parents=True, exist_ok=True)
                logger.info(f"   📁 {name} автоматты түрде жасалды")
            except Exception as e:
                logger.error(f"   ❌ {name} жасау мүмкін емес: {e}")

    # 2. Негізгі кітапханалар
    logger.info("\n📦 2. Негізгі кітапханалар")
    libs = {
        "PyTorch": TORCH_AVAILABLE,
        "Transformers": TRANSFORMERS_AVAILABLE,
        "spaCy": SPACY_AVAILABLE,
        "Sentence-Transformers": SENTENCE_TRANSFORMERS_AVAILABLE,
        "KeyBERT": KEYBERT_AVAILABLE,
        "scikit-learn": SKLEARN_AVAILABLE,
        "pdfminer.six": PDFMINER_AVAILABLE,
        "PyMuPDF": PYMUPDF_AVAILABLE,
        "python-docx": DOCX_AVAILABLE,
        "langdetect": LANGDETECT_AVAILABLE,
        "OCR (pytesseract+PIL)": OCR_AVAILABLE,
    }
    for lib, available in libs.items():
        logger.info(f"   {lib}: {'✅' if available else '❌'}")

    # 3. Дерекқор
    logger.info("\n🗄️ 3. Дерекқор")
    try:
        from app.database import init_db, get_statistics, count_publications
        logger.info("   📡 database модулі импортталды")
        init_db()
        logger.info("   ✅ Дерекқор инициализацияланды")
        stats = get_statistics()
        logger.info(f"   📊 Публикациялар: {stats['total_publications']}")
        logger.info(f"   📊 Эмбеддингтері бар: {stats['with_embeddings']}")
        logger.info(f"   📊 Кері байланыс саны: {stats['feedback_count']}")
    except Exception as e:
        logger.error(f"   ❌ Дерекқор қатесі: {e}")

    # 4. NLP модельдері
    logger.info("\n🤖 4. NLP модельдері")
    try:
        from app.nlp import models as nlp_models, ensure_models
        ensure_models()
        logger.info("   📡 nlp модулі импортталды және модельдер жүктелді")

        checks = {
            "spaCy (NER)": nlp_models.nlp,
            "Sentence-BERT (embedder)": nlp_models.embedder,
            "SciBERT (classifier)": nlp_models.bert_classifier,
            "KeyBERT": nlp_models.keybert,
        }
        tfidf_vec, tfidf_clf = nlp_models.tfidf_classifier
        checks["TF-IDF (vectorizer)"] = tfidf_vec
        checks["TF-IDF (classifier)"] = tfidf_clf

        for name, obj in checks.items():
            status = "✅" if obj else "❌"
            logger.info(f"   {name}: {status}")
    except Exception as e:
        logger.error(f"   ❌ NLP модельдерін жүктеу қатесі: {e}")

    # 5. Экстрактор (мәтінді шығару)
    logger.info("\n📄 5. Мәтінді шығару (экстрактор)")
    try:
        from app.extractor import extract_text_from_file
        logger.info("   📡 extractor модулі импортталды")

        # Тестік мәтін құрастыру (мәтін файлы ретінде)
        test_txt = BASE_DIR / "data" / "_test_sample.txt"
        test_txt.write_text(
            "Deep Learning in Natural Language Processing.\n"
            "Authors: John Smith, Jane Doe.\n"
            "Abstract: This paper presents a comprehensive review of deep learning methods for NLP tasks...",
            encoding="utf-8"
        )
        result = extract_text_from_file(str(test_txt))
        if result.success:
            logger.info(f"   ✅ Тестік файлдан мәтін шығарылды ({len(result.text)} таңба)")
        else:
            logger.error(f"   ❌ Экстрактор қатесі: {result.error}")
        test_txt.unlink(missing_ok=True)
    except Exception as e:
        logger.error(f"   ❌ Экстрактор тесті сәтсіз: {e}")

    # 6. NLP талдау
    logger.info("\n🧠 6. NLP талдау (analyze_document)")
    try:
        from app.nlp import analyze_document
        sample_text = (
            "Deep Learning in Natural Language Processing.\n\n"
            "Authors: John Smith, Jane Doe.\n\n"
            "Abstract: This paper presents a comprehensive review of deep learning "
            "methods for natural language processing (NLP) tasks. We discuss recent "
            "advances in transformer architectures, pre-training, and fine-tuning, "
            "and evaluate their performance on various benchmarks.\n\n"
            "Keywords: deep learning, NLP, transformer, BERT, GPT.\n\n"
            "1. Introduction\nDeep learning has revolutionized NLP...\n"
        )
        metadata = analyze_document(sample_text, filename="test_paper.txt")
        logger.info(f"   📌 Тақырып: {metadata.get('title')}")
        logger.info(f"   👥 Авторлар: {metadata.get('authors')}")
        logger.info(f"   🎯 Класс: {metadata.get('classification', {}).get('label')}")
        logger.info(f"   🔑 Кілт сөздер: {metadata.get('keywords')}")
        logger.info(f"   ✅ NLP талдау сәтті")
    except Exception as e:
        logger.error(f"   ❌ NLP талдау қатесі: {e}")

    # 7. FastAPI (опционально)
    logger.info("\n🌐 7. FastAPI қосымшасы (импорт)")
    try:
        from app.main import app
        logger.info(f"   ✅ FastAPI қосымшасы жүктелді: {app.title} v{app.version}")
        logger.info("   ℹ️  Endpoint тестін өткізу үшін серверді іске қосыңыз")
    except Exception as e:
        logger.error(f"   ❌ FastAPI импорты сәтсіз: {e}")

    # Қорытынды
    logger.info("\n" + "=" * 80)
    logger.info("📋 ДИАГНОСТИКА АЯҚТАЛДЫ")
    logger.info("=" * 80)
    if any(not avail for avail in libs.values()):
        logger.warning("⚠️  Кейбір кітапханалар орнатылмаған, барлық функциялар жұмыс істемеуі мүмкін")
    logger.info("💡 Егер қателер болса, жоғарыдағы хабарламаларды тексеріңіз")
    logger.info("=" * 80)


if __name__ == "__main__":
    start = time.time()
    try:
        run_diagnostics()
    except KeyboardInterrupt:
        logger.warning("Үзілді")
    except Exception as e:
        logger.exception("Диагностика кезінде күтпеген қате")
    finally:
        elapsed = time.time() - start
        logger.info(f"⏱️  Жалпы уақыт: {elapsed:.2f} сек")