#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — жүйе диагностикасы (Production v5.0)
==============================================

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ Дерекқор ӘДЕПКІ read-only (миграциялар ЖҰМЫС ІСТЕМЕЙДІ)
    ✅ app/nlp.py ↔ app/nlp/ көлеңкелеу тексеруі
    ✅ Артефакт тексеруі: labels.json / joblib steps / preprocess.json
    ✅ Parity: NLP_TFIDF_PREPROCESS, NLP_TFIDF_LANGUAGES, embedding dim, label order
    ✅ CUDA / VRAM / bf16 / RAM есебі
    ✅ spaCy модельдері ӘР ТІЛ бойынша, Tesseract бинарник
    ✅ Exit code: 0 = OK/WARN, 1 = FAIL (--strict: WARN да FAIL)
    ✅ --json машиналық режим, --skip-heavy жылдам режим
    ✅ Уақытша файл try/finally-мен тазаланады

Қолдану:
    python scripts/debug_analyze.py
    python scripts/debug_analyze.py --skip-heavy
    python scripts/debug_analyze.py --json > report.json
    python scripts/debug_analyze.py --only artifacts,parity
    python scripts/debug_analyze.py --api-url http://localhost:8000
    python scripts/debug_analyze.py --allow-db-write   # миграцияларды қолдану

Автор: SciMeta Team
Нұсқа: 5.0.0
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import logging
import os
import platform
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("debug_analyze")

OK = "OK"
WARN = "WARN"
FAIL = "FAIL"
SKIP = "SKIP"

_ICONS = {OK: "✅", WARN: "⚠️ ", FAIL: "❌", SKIP: "⏭️ "}


# ============================================================================
# НӘТИЖЕ ЖӘНЕ ЕСЕП
# ============================================================================
@dataclass
class Check:
    stage: str
    name: str
    status: str
    detail: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage, "name": self.name, "status": self.status,
            "detail": self.detail, "data": self.data, "ms": round(self.ms, 1),
        }


class Report:
    def __init__(self, json_mode: bool, verbose: bool) -> None:
        self.json_mode = json_mode
        self.verbose = verbose
        self.checks: List[Check] = []
        self._stage: str = ""

    def stage(self, title: str) -> None:
        self._stage = title
        if not self.json_mode:
            print(f"\n{title}")

    def add(self, name: str, status: str, detail: str = "",
            data: Optional[Dict[str, Any]] = None, ms: float = 0.0) -> None:
        check = Check(self._stage, name, status, detail, data or {}, ms)
        self.checks.append(check)
        if self.json_mode:
            return
        if status == SKIP and not self.verbose:
            return
        suffix = f" ({ms:.0f} ms)" if ms >= 1 else ""
        print(f"  {_ICONS[status]} {name}: {detail}{suffix}")

    def run(self, name: str, fn: Callable[[], Tuple[str, str, Dict[str, Any]]]) -> None:
        started = time.perf_counter()
        try:
            status, detail, data = fn()
        except Exception as exc:  # noqa: BLE001
            status, detail, data = FAIL, f"{type(exc).__name__}: {exc}", {}
            if self.verbose:
                logger.exception("%s", name)
        self.add(name, status, detail, data, (time.perf_counter() - started) * 1000)

    def counts(self) -> Dict[str, int]:
        out = {OK: 0, WARN: 0, FAIL: 0, SKIP: 0}
        for check in self.checks:
            out[check.status] = out.get(check.status, 0) + 1
        return out

    def payload(self) -> Dict[str, Any]:
        return {
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "schema_version": 5,
            "base_dir": str(BASE_DIR),
            "counts": self.counts(),
            "checks": [c.to_dict() for c in self.checks],
        }


def _import(module: str) -> Any:
    return importlib.import_module(module)


def _try_import(module: str) -> Tuple[Any, Optional[str]]:
    try:
        return importlib.import_module(module), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


# ============================================================================
# STAGE 1: ОРТА
# ============================================================================
def stage_environment(rep: Report) -> None:
    rep.stage("1. Орта және жолдар")

    rep.add("Python", OK, platform.python_version(),
            {"version": platform.python_version(), "platform": platform.platform()})

    env_mod, err = _try_import("app.env")
    if env_mod is None:
        rep.add("app.env", FAIL, f"жүктелмеді: {err}")
    else:
        files = getattr(env_mod, "loaded_files", lambda: [])()
        if files:
            rep.add(".env", OK, ", ".join(Path(f).name for f in files), {"files": files})
        else:
            rep.add(".env", WARN, "файл жоқ — тек процесс ортасы қолданылады",
                    {"hint": "backend/.env жасаңыз"})

    shadow_file = BASE_DIR / "app" / "nlp.py"
    shadow_pkg = BASE_DIR / "app" / "nlp"
    if shadow_file.exists() and shadow_pkg.is_dir():
        rep.add("nlp көлеңкелеу", FAIL,
                "app/nlp.py ЖӘНЕ app/nlp/ бар — Python монолитті алады!",
                {"fix": "Remove-Item backend\\app\\nlp.py"})
    elif shadow_file.exists():
        rep.add("nlp көлеңкелеу", FAIL, "app/nlp.py монолиті әлі бар, пакет жоқ")
    else:
        rep.add("nlp көлеңкелеу", OK, "тек app/nlp/ пакеті")

    dirs = {
        "data": BASE_DIR / "data",
        "data/uploads": BASE_DIR / "data" / "uploads",
        "data/training": BASE_DIR / "data" / "training",
        "models": BASE_DIR / "models",
        "models/bert_classifier": BASE_DIR / "models" / "bert_classifier",
        "logs": BASE_DIR / "logs",
    }
    for name, path in dirs.items():
        if path.is_dir():
            rep.add(f"dir {name}", OK, str(path))
        else:
            rep.add(f"dir {name}", WARN, "жоқ (автоматты жасалады)", {"path": str(path)})

    roots = os.getenv("EXTRACTOR_ALLOWED_ROOTS", "")
    upload_dir = str((BASE_DIR / "data").resolve())
    if roots:
        parts = [p.strip() for p in roots.replace(";", os.pathsep).split(os.pathsep) if p.strip()]
        covered = any(upload_dir.startswith(p) for p in parts)
        if covered:
            rep.add("EXTRACTOR_ALLOWED_ROOTS", OK, "uploads қамтылған")
        else:
            rep.add("EXTRACTOR_ALLOWED_ROOTS", FAIL,
                    "data/ тізімде жоқ → upload 400 береді",
                    {"roots": parts, "needed": upload_dir})
    else:
        rep.add("EXTRACTOR_ALLOWED_ROOTS", OK, "әдепкі (temp + data + cwd)")


# ============================================================================
# STAGE 2: ТӘУЕЛДІЛІКТЕР
# ============================================================================
_PACKAGES = [
    ("numpy", "numpy", True),
    ("pandas", "pandas", True),
    ("scikit-learn", "sklearn", True),
    ("joblib", "joblib", True),
    ("torch", "torch", True),
    ("transformers", "transformers", True),
    ("datasets", "datasets", False),
    ("sentence-transformers", "sentence_transformers", True),
    ("keybert", "keybert", False),
    ("spacy", "spacy", True),
    ("langdetect", "langdetect", False),
    ("PyMuPDF", "fitz", True),
    ("pdfminer.six", "pdfminer", False),
    ("python-docx", "docx", True),
    ("chardet", "chardet", False),
    ("Pillow", "PIL", False),
    ("pytesseract", "pytesseract", False),
    ("fastapi", "fastapi", True),
    ("sqlmodel", "sqlmodel", True),
    ("arxiv", "arxiv", False),
    ("deep-translator", "deep_translator", False),
    ("tqdm", "tqdm", False),
    ("psutil", "psutil", False),
]


def stage_dependencies(rep: Report) -> None:
    rep.stage("2. Тәуелділіктер")
    missing_required: List[str] = []
    for dist, module, required in _PACKAGES:
        mod, err = _try_import(module)
        if mod is None:
            status = FAIL if required else WARN
            rep.add(dist, status, "орнатылмаған", {"pip": dist})
            if required:
                missing_required.append(dist)
        else:
            version = getattr(mod, "__version__", "?")
            rep.add(dist, OK, str(version), {"version": str(version)})
    if missing_required:
        rep.add("Орнату командасы", WARN,
                "pip install " + " ".join(missing_required))


# ============================================================================
# STAGE 3: ЖАБДЫҚ
# ============================================================================
def stage_hardware(rep: Report) -> None:
    rep.stage("3. Жабдық")

    psutil, _ = _try_import("psutil")
    if psutil is not None:
        mem = psutil.virtual_memory()
        rep.add("RAM", OK,
                f"{mem.total / 1024**3:.1f} GB (бос {mem.available / 1024**3:.1f} GB)",
                {"total_gb": round(mem.total / 1024**3, 2)})

    torch, err = _try_import("torch")
    if torch is None:
        rep.add("PyTorch", FAIL, f"жоқ: {err}")
        return

    rep.add("PyTorch", OK, torch.__version__)
    if not torch.cuda.is_available():
        rep.add("CUDA", WARN, "қолжетімсіз — CPU режимі (баяу)",
                {"hint": "pip install torch --index-url https://download.pytorch.org/whl/cu121"})
        return

    props = torch.cuda.get_device_properties(0)
    vram = props.total_memory / 1024**3
    rep.add("GPU", OK, f"{props.name} ({vram:.1f} GB, sm_{props.major}{props.minor})",
            {"name": props.name, "vram_gb": round(vram, 2), "cuda": torch.version.cuda})
    try:
        bf16 = bool(torch.cuda.is_bf16_supported())
    except Exception:  # noqa: BLE001
        bf16 = False
    rep.add("bf16", OK if bf16 else WARN, "қолдау бар" if bf16 else "жоқ → fp16")
    if vram < 7.0:
        rep.add("VRAM бюджеті", WARN,
                f"{vram:.1f} GB — batch 4×accum 8, max_len 256, grad-checkpoint ұсынылады")


# ============================================================================
# STAGE 4: АРТЕФАКТІЛЕР
# ============================================================================
def _load_json(path: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not path.exists():
        return None, "файл жоқ"
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return (data if isinstance(data, dict) else None), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, str(exc)


def stage_artifacts(rep: Report) -> Dict[str, Any]:
    rep.stage("4. Модель артефактілері")
    facts: Dict[str, Any] = {}
    bert_dir = BASE_DIR / "models" / "bert_classifier"

    config, err = _load_json(bert_dir / "config.json")
    if config is None:
        rep.add("BERT config.json", WARN, f"жоқ/бұзылған: {err} — BERT жүктелмейді")
    else:
        id2label = config.get("id2label") or {}
        generic = bool(id2label) and all(
            str(v).startswith("LABEL_") for v in id2label.values()
        )
        rep.add("BERT config.json", WARN if generic else OK,
                f"num_labels={config.get('num_labels')} "
                f"model_type={config.get('model_type')}"
                + (" (id2label generic → labels.json керек)" if generic else ""),
                {"num_labels": config.get("num_labels")})
        facts["bert_num_labels"] = config.get("num_labels")

    weights = [p for p in ("model.safetensors", "pytorch_model.bin")
               if (bert_dir / p).exists()]
    rep.add("BERT weights", OK if weights else WARN,
            ", ".join(weights) if weights else "жоқ")

    tokenizer_files = [p for p in
                       ("tokenizer.json", "tokenizer_config.json", "vocab.txt",
                        "sentencepiece.bpe.model", "spiece.model")
                       if (bert_dir / p).exists()]
    rep.add("BERT tokenizer", OK if tokenizer_files else WARN,
            ", ".join(tokenizer_files) if tokenizer_files else "жоқ")

    labels, err = _load_json(bert_dir / "labels.json")
    if labels is None:
        rep.add("labels.json", WARN, f"жоқ: {err}")
    else:
        missing = [k for k in ("labels", "label2id", "id2label") if k not in labels]
        if missing:
            rep.add("labels.json", FAIL,
                    f"жетіспейді: {missing} → registry fallback тәртіпті қолданады",
                    {"missing": missing})
        else:
            rep.add("labels.json", OK,
                    f"{len(labels['labels'])} label, label2id бар")
            facts["bert_labels"] = labels["labels"]

    metrics, _ = _load_json(bert_dir / "metrics.json")
    if metrics:
        summary = {k: metrics.get(k) for k in
                   ("eval_f1_macro", "eval_accuracy", "eval_f1_macro_ru", "eval_f1_macro_kk")
                   if metrics.get(k) is not None}
        rep.add("BERT metrics.json", OK,
                ", ".join(f"{k}={v}" for k, v in summary.items()) or "бос")
        facts["bert_metrics"] = summary

    joblib_path = BASE_DIR / "models" / "classifier.joblib"
    if not joblib_path.exists():
        rep.add("classifier.joblib", WARN, "жоқ — TF-IDF fallback өшірулі")
    else:
        joblib, err = _try_import("joblib")
        if joblib is None:
            rep.add("classifier.joblib", FAIL, f"joblib жоқ: {err}")
        else:
            try:
                data = joblib.load(joblib_path)
                pipeline = data.get("pipeline") if isinstance(data, dict) else None
                steps = getattr(pipeline, "named_steps", {})
                has_vect = "vect" in steps
                has_clf = "clf" in steps
                if not (has_vect and has_clf):
                    rep.add("classifier.joblib", FAIL,
                            f"қадамтар {list(steps)} — registry 'vect'/'clf' іздейді",
                            {"steps": list(steps)})
                else:
                    classes = [str(c) for c in getattr(steps["clf"], "classes_", [])]
                    vocab = len(steps["vect"].get_feature_names_out())
                    rep.add("classifier.joblib", OK,
                            f"{len(classes)} класс, vocab={vocab}")
                    facts["tfidf_classes"] = classes
                    facts["tfidf_vocab"] = vocab
                facts["tfidf_preprocess"] = (data or {}).get("preprocess_mode")
                facts["tfidf_languages"] = (data or {}).get("languages")
            except Exception as exc:  # noqa: BLE001
                rep.add("classifier.joblib", FAIL, f"оқылмады: {exc}")

    preprocess, _ = _load_json(BASE_DIR / "models" / "preprocess.json")
    if preprocess:
        facts["preprocess_file"] = preprocess
        rep.add("preprocess.json", OK,
                f"mode={preprocess.get('mode')} analyzer={preprocess.get('analyzer')}")
    else:
        rep.add("preprocess.json", WARN, "жоқ — parity тексеру мүмкін емес")

    # Токенайзер кириллицаны таниды ма (жеңіл тексеру, весов жоқ)
    transformers, _ = _try_import("transformers")
    if transformers is not None and tokenizer_files:
        try:
            tok = transformers.AutoTokenizer.from_pretrained(str(bert_dir))
            tokens = tok.tokenize("исследование және зерттеу талдау")
            joined = " ".join(tokens).lower()
            import re as _re
            supports = bool(_re.search(r"[а-яёәіңғүұқөһ]", joined))
            rep.add("Кириллица қолдауы", OK if supports else FAIL,
                    "токенайзер таниды" if supports
                    else "EN-only модель → RU/KK үшін xlm-roberta-base керек",
                    {"probe_tokens": tokens[:10]})
            facts["cyrillic_supported"] = supports
        except Exception as exc:  # noqa: BLE001
            rep.add("Кириллица қолдауы", WARN, f"тексеру сәтсіз: {exc}")

    return facts


# ============================================================================
# STAGE 5: PARITY
# ============================================================================
def stage_parity(rep: Report, facts: Dict[str, Any]) -> None:
    rep.stage("5. Конфигурация үйлесімділігі")

    cfg_path = BASE_DIR / "app" / "nlp" / "config.py"
    canonical: List[str] = []
    if cfg_path.exists():
        try:
            name = "scimeta_dbg_cfg"
            spec = importlib.util.spec_from_file_location(name, cfg_path)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module          # ← КРИТИЧНО для dataclasses
                spec.loader.exec_module(module)
                canonical = list(getattr(module, "DEFAULT_LABELS", []))
        except Exception as exc:  # noqa: BLE001
            rep.add("DEFAULT_LABELS", WARN, f"оқылмады: {exc}")

    env_mode = os.getenv("NLP_TFIDF_PREPROCESS", "auto")
    file_mode = facts.get("tfidf_preprocess")
    if file_mode is None:
        prep = facts.get("preprocess_file") or {}
        file_mode = prep.get("mode")
    if file_mode is None:
        rep.add("TF-IDF preprocess parity", SKIP, "preprocess.json жоқ")
    elif env_mode != file_mode:
        rep.add("TF-IDF preprocess parity", FAIL,
                f"env={env_mode} ≠ trained={file_mode} → сөздік сәйкес емес",
                {"fix": f"NLP_TFIDF_PREPROCESS={file_mode}"})
    else:
        rep.add("TF-IDF preprocess parity", OK, f"mode={env_mode}")

    env_langs = {s.strip() for s in os.getenv("NLP_TFIDF_LANGUAGES", "en").split(",") if s.strip()}
    trained_langs = facts.get("tfidf_languages")
    if trained_langs is None:
        prep = facts.get("preprocess_file") or {}
        trained_langs = (prep.get("backend_env") or {}).get("NLP_TFIDF_LANGUAGES")
        if isinstance(trained_langs, str):
            trained_langs = [s.strip() for s in trained_langs.split(",")]
    if not trained_langs:
        rep.add("TF-IDF languages parity", SKIP, "обученные тілдер белгісіз")
    else:
        trained = {str(s) for s in trained_langs}
        missing = trained - env_langs
        extra = env_langs - trained
        if missing:
            rep.add("TF-IDF languages parity", FAIL,
                    f"env-де жоқ: {sorted(missing)} → сенімділік ×0.6",
                    {"fix": "NLP_TFIDF_LANGUAGES=" + ",".join(sorted(trained))})
        elif extra:
            rep.add("TF-IDF languages parity", WARN,
                    f"env артық көрсетеді: {sorted(extra)}")
        else:
            rep.add("TF-IDF languages parity", OK, ",".join(sorted(env_langs)))

    bert_labels = facts.get("bert_labels")
    tfidf_classes = facts.get("tfidf_classes")
    if bert_labels and tfidf_classes:
        if list(bert_labels) == list(tfidf_classes):
            rep.add("Label order (BERT vs TF-IDF)", OK, "сәйкес")
        else:
            rep.add("Label order (BERT vs TF-IDF)", WARN,
                    "тәртіп әртүрлі — registry._labels соңғы жүктелгеннен алынады",
                    {"bert": bert_labels, "tfidf": tfidf_classes})
    if canonical and bert_labels:
        expected = [l for l in canonical if l in set(bert_labels)]
        if list(bert_labels) == expected:
            rep.add("Label order (canonical)", OK, "DEFAULT_LABELS тәртібімен")
        else:
            rep.add("Label order (canonical)", WARN,
                    "канондық тәртіптен өзгеше (train_bert v5 түзетеді)")

    embedder_name = os.getenv("NLP_EMBEDDER_MODEL", "intfloat/multilingual-e5-small")
    if "minilm-l6" in embedder_name.lower() and "multilingual" not in embedder_name.lower():
        rep.add("Embedder мультилингва", FAIL,
                f"{embedder_name} — EN-only, RU/KK векторлары жарамсыз",
                {"fix": "NLP_EMBEDDER_MODEL=intfloat/multilingual-e5-small"})
    else:
        rep.add("Embedder мультилингва", OK, embedder_name)

    dims = facts.get("db_embedding_dims") or {}
    if dims:
        if len(dims) > 1:
            rep.add("DB embedding dims", FAIL,
                    f"әртүрлі өлшемдер: {dims} → semantic_search бос қайтарады",
                    {"dims": dims})
        else:
            rep.add("DB embedding dims", OK, f"біркелкі: {dims}")


# ============================================================================
# STAGE 6: ДЕРЕКТЕРҚОР (read-only)
# ============================================================================
def stage_database(rep: Report, allow_write: bool) -> Dict[str, Any]:
    rep.stage("6. Дерекқор")
    facts: Dict[str, Any] = {}
    db_path = BASE_DIR / "data" / "db.sqlite"

    if not db_path.exists():
        rep.add("db.sqlite", WARN, "жоқ — backend бірінші іске қосылуы керек")
        return facts

    size_mb = db_path.stat().st_size / 1024 / 1024
    rep.add("db.sqlite", OK, f"{size_mb:.2f} MB")

    try:
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        rep.add("DB read-only қосылым", FAIL, str(exc))
        return facts

    try:
        integrity = conn.execute("PRAGMA quick_check").fetchone()
        state = str(integrity[0]) if integrity else "unknown"
        rep.add("integrity", OK if state == "ok" else FAIL, state)

        journal = conn.execute("PRAGMA journal_mode").fetchone()
        rep.add("journal_mode", OK if journal and str(journal[0]).lower() == "wal" else WARN,
                str(journal[0]) if journal else "?")

        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        required = {"publications", "user_feedback", "schema_version"}
        missing = required - tables
        if missing:
            rep.add("Кестелер", WARN, f"жетіспейді: {sorted(missing)}")
        else:
            rep.add("Кестелер", OK, ", ".join(sorted(required)))

        if "publications" in tables:
            total = conn.execute(
                "SELECT COUNT(*) FROM publications WHERE deleted_at IS NULL"
            ).fetchone()[0]
            deleted = conn.execute(
                "SELECT COUNT(*) FROM publications WHERE deleted_at IS NOT NULL"
            ).fetchone()[0]
            with_emb = conn.execute(
                "SELECT COUNT(*) FROM publications "
                "WHERE embedding_json IS NOT NULL AND deleted_at IS NULL"
            ).fetchone()[0]
            rep.add("Публикациялар", OK,
                    f"{total} белсенді, {deleted} жойылған, {with_emb} эмбеддингті",
                    {"active": total, "deleted": deleted, "with_embeddings": with_emb})
            facts["db_counts"] = {"active": total, "with_embeddings": with_emb}

            rows = conn.execute(
                "SELECT embedding_json FROM publications "
                "WHERE embedding_json IS NOT NULL LIMIT 25"
            ).fetchall()
            dims: Dict[str, int] = {}
            for (raw,) in rows:
                try:
                    vec = json.loads(raw)
                    if isinstance(vec, list):
                        key = str(len(vec))
                        dims[key] = dims.get(key, 0) + 1
                except (json.JSONDecodeError, TypeError):
                    continue
            if dims:
                facts["db_embedding_dims"] = dims
                rep.add("Embedding өлшемдері (sample)", OK, str(dims))
            elif with_emb:
                rep.add("Embedding өлшемдері", WARN, "оқылмады")

        if "user_feedback" in tables:
            fb = conn.execute("SELECT COUNT(*) FROM user_feedback").fetchone()[0]
            rep.add("Кері байланыс", OK, f"{fb} жазба")

        if "schema_version" in tables:
            ver = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
            rep.add("Schema version", OK if ver and ver >= 5 else WARN,
                    f"v{ver}" + ("" if ver and ver >= 5 else " — миграциялар қажет"))
    except sqlite3.Error as exc:
        rep.add("DB оқу", FAIL, str(exc))
    finally:
        conn.close()

    if allow_write:
        database, err = _try_import("app.database")
        if database is None:
            rep.add("init_db", FAIL, f"модуль жоқ: {err}")
        else:
            try:
                database.init_db()
                rep.add("init_db", OK, "миграциялар қолданылды (--allow-db-write)")
            except Exception as exc:  # noqa: BLE001
                rep.add("init_db", FAIL, str(exc))
    else:
        rep.add("init_db", SKIP, "read-only режим (--allow-db-write қосыңыз)")

    return facts


# ============================================================================
# STAGE 7: ЭКСТРАКТОР
# ============================================================================
def stage_extractor(rep: Report) -> None:
    rep.stage("7. Мәтін шығару")
    extractor, err = _try_import("app.extractor")
    if extractor is None:
        rep.add("app.extractor", FAIL, f"импорт сәтсіз: {err}")
        return
    rep.add("app.extractor", OK, "импортталды")

    try:
        caps = extractor.get_capabilities()
        for key in ("pymupdf", "pdfminer", "python_docx", "tesseract_binary", "ocr_ready"):
            value = caps.get(key)
            if key == "ocr_ready":
                rep.add(key, OK if value else WARN,
                        "дайын" if value else "өшірулі/қолжетімсіз")
            else:
                rep.add(key, OK if value else WARN, "бар" if value else "жоқ")
        rep.add("soffice (.doc)", OK if caps.get("soffice") else WARN,
                str(caps.get("soffice") or "жоқ — legacy .doc оқылмайды"))
        rep.add("Қолдау форматтары", OK,
                ", ".join(caps.get("supported_extensions", [])))
    except Exception as exc:  # noqa: BLE001
        rep.add("get_capabilities", FAIL, str(exc))

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8",
            dir=str(BASE_DIR / "data"),
        ) as handle:
            handle.write(
                "Deep Learning Approaches for Scientific Text Classification\n\n"
                "John Smith, Jane Doe\n\n"
                "Abstract: This paper presents a comprehensive study of deep learning "
                "methods for scientific text classification. We evaluate transformer "
                "architectures on a multilingual corpus and report macro-averaged F1 "
                "scores across fourteen research domains. Our results demonstrate "
                "consistent improvements over lexical baselines.\n\n"
                "Keywords: deep learning, classification, transformer\n\n"
                "1. Introduction\nDeep learning has transformed text classification.\n"
            )
            tmp_path = Path(handle.name)
        result = extractor.extract_text_from_file(str(tmp_path))
        if result.success:
            rep.add("Экстракция тесті", OK,
                    f"{len(result.text)} таңба, әдіс={result.metrics.method_used}",
                    {"metrics": result.metrics.to_dict()})
        else:
            rep.add("Экстракция тесті", FAIL, str(result.error))
    except Exception as exc:  # noqa: BLE001
        rep.add("Экстракция тесті", FAIL, str(exc))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# ============================================================================
# STAGE 8: NLP МОДЕЛЬДЕРІ
# ============================================================================
def stage_models(rep: Report, skip_heavy: bool) -> Any:
    rep.stage("8. NLP модельдері")
    nlp, err = _try_import("app.nlp")
    if nlp is None:
        rep.add("app.nlp", FAIL, f"импорт сәтсіз: {err}")
        return None
    rep.add("app.nlp", OK, f"v{getattr(nlp, '__version__', '?')}")
    models = nlp.models

    try:
        from app.nlp.registry import models as _m  # noqa: F401
        rep.add("registry", OK, f"device={models.device}")
    except Exception as exc:  # noqa: BLE001
        rep.add("registry", FAIL, str(exc))

    for lang in ("en", "ru", "kk"):
        try:
            nlp_obj = models.get_spacy(lang)
            rep.add(f"spaCy[{lang}]", OK if nlp_obj is not None else WARN,
                    "жүктелді" if nlp_obj is not None
                    else "модель жоқ → python -m spacy download ...")
        except Exception as exc:  # noqa: BLE001
            rep.add(f"spaCy[{lang}]", FAIL, str(exc))

    try:
        vec, clf = models.tfidf_classifier
        rep.add("TF-IDF", OK if (vec is not None and clf is not None) else WARN,
                "жүктелді" if vec is not None else "жоқ")
    except Exception as exc:  # noqa: BLE001
        rep.add("TF-IDF", FAIL, str(exc))

    if skip_heavy:
        rep.add("Embedder / BERT / KeyBERT", SKIP, "--skip-heavy")
        return models

    try:
        info = nlp.embedding_info()
        rep.add("Embedder", OK if info.get("loaded") else WARN,
                f"{info.get('model')} dim={info.get('dim')}")
    except Exception as exc:  # noqa: BLE001
        rep.add("Embedder", FAIL, str(exc))

    try:
        info = nlp.available_classifiers()
        rep.add("BERT classifier", OK if info.get("bert_loaded") else WARN,
                f"loaded={info.get('bert_loaded')} cyrillic={info.get('bert_cyrillic')}")
    except Exception as exc:  # noqa: BLE001
        rep.add("BERT classifier", FAIL, str(exc))

    rep.add("KeyBERT", OK if models.keybert is not None else WARN,
            "жүктелді (ортақ embedder)" if models.keybert is not None else "жоқ")

    try:
        from app.nlp.llm_extractor import llm_status
        info = llm_status()
        if not info.get("enabled"):
            rep.add("LLM (Ollama)", SKIP, "өшірулі")
        else:
            rep.add("LLM (Ollama)", OK if info.get("available") else WARN,
                    f"{info.get('model')} available={info.get('available')}")
    except Exception:  # noqa: BLE001
        rep.add("LLM (Ollama)", SKIP, "модуль жоқ")

    return models


# ============================================================================
# STAGE 9: КОНВЕЙЕР
# ============================================================================
_SAMPLE = (
    "Wasserstein Contraction of Coordinate Ascent Variational Inference\n\n"
    "Rocco Caprio, Adrien Corenflos, Sam Power\n\n"
    "Abstract: We study contraction in Wasserstein distance of the coordinate ascent "
    "variational inference algorithm under a transport-information inequality at the "
    "fixed points and a functional smoothness condition. Our results are sharp and "
    "hold on general smooth manifolds, extending previous Euclidean analyses.\n\n"
    "Keywords: variational inference, optimal transport, convergence\n\n"
    "1. Introduction\nVariational inference approximates intractable posteriors.\n\n"
    "2. Method\nWe analyse the coordinate ascent updates.\n\n"
    "References\n[1] Blei D. M., Kucukelbir A., McAuliffe J. D. Variational inference: "
    "A review for statisticians. Journal of the American Statistical Association, 2017.\n"
)


def stage_pipeline(rep: Report, models: Any, mode: str) -> None:
    rep.stage("9. Талдау конвейері")
    if models is None:
        rep.add("analyze_document", SKIP, "nlp қолжетімсіз")
        return
    if mode == "skip":
        rep.add("analyze_document", SKIP, "--pipeline-mode skip")
        return

    nlp, err = _try_import("app.nlp")
    if nlp is None:
        rep.add("analyze_document", FAIL, str(err))
        return

    if mode == "fallback":
        # Ауыр модельдерді әдейі өшіру → лексикон/TF-IDF жолын тексеру
        slots = getattr(models, "_slots", None)
        if isinstance(slots, dict):
            for key in ("embedder", "bert", "keybert"):
                slots[key] = None
            rep.add("Fallback режимі", OK, "embedder/bert/keybert өшірілді")

    try:
        metadata = nlp.analyze_document(
            _SAMPLE, filename="debug_sample.txt",
            use_cache=False, include_diagnostics=True,
        )
    except Exception as exc:  # noqa: BLE001
        rep.add("analyze_document", FAIL, str(exc))
        return

    required = ("title", "authors", "abstract", "keywords", "sections", "references",
                "classification", "language", "_confidence", "_methods")
    missing = [k for k in required if k not in metadata]
    if missing:
        rep.add("Шығыс кілттері", FAIL, f"жетіспейді: {missing}")
    else:
        rep.add("Шығыс кілттері", OK, f"{len(metadata)} өріс")

    classification = metadata.get("classification") or {}
    rep.add("Категория", OK if classification.get("label") not in (None, "unknown") else WARN,
            f"{classification.get('label')} "
            f"({classification.get('confidence')}, {classification.get('model_used')})")
    rep.add("Тақырып", OK if metadata.get("title") else WARN,
            str(metadata.get("title"))[:70])
    rep.add("Авторлар", OK if metadata.get("authors") else WARN,
            ", ".join(metadata.get("authors") or []) or "табылмады")
    rep.add("Аңдатпа", OK if len(metadata.get("abstract") or "") > 100 else WARN,
            f"{len(metadata.get('abstract') or '')} таңба")
    rep.add("Кілт сөздер", OK if metadata.get("keywords") else WARN,
            ", ".join((metadata.get("keywords") or [])[:6]) or "жоқ")
    rep.add("Бөлімдер", OK if metadata.get("sections") else WARN,
            f"{len(metadata.get('sections') or [])} бөлім")
    rep.add("Әдебиеттер", OK if metadata.get("references") else WARN,
            f"{len(metadata.get('references') or [])} жазба")
    rep.add("Тіл", OK, str(metadata.get("language")))
    rep.add("Эмбеддинг", OK if metadata.get("embedding") else WARN,
            f"{len(metadata['embedding'])}D" if metadata.get("embedding") else "жоқ")

    warnings_list = metadata.get("_warnings") or []
    rep.add("Конвейер ескертулері", WARN if warnings_list else OK,
            ", ".join(warnings_list[:6]) if warnings_list else "жоқ")
    rep.add("Уақыт", OK, f"{metadata.get('processing_ms', 0):.0f} ms")


# ============================================================================
# STAGE 10: СХЕМАЛАР ЖӘНЕ ЭКСПОРТ
# ============================================================================
def stage_schemas(rep: Report) -> None:
    rep.stage("10. Схемалар және экспорт")
    schemas, err = _try_import("app.schemas")
    if schemas is None:
        rep.add("app.schemas", FAIL, str(err))
        return
    rep.add("app.schemas", OK, "импортталды")

    try:
        payload = {
            "title": "Test & Validation <check>",
            "classification": {"label": "Physics", "model_used": "lexicon", "confidence": 0.7},
            "entities": [{"text": "MIT", "type": "ORG", "score": 1.5}],
            "year": float("nan"),
            "doi": "version 10.5",
            "authors": [123, "John Smith"],
        }
        model = schemas.validate_metadata_dict(payload)
        checks = [
            ("lexicon model_used", model.classification is not None
             and model.classification.model_used == "lexicon"),
            ("entity score clamp", bool(model.entities) and model.entities[0].score == 1.0),
            ("NaN year → None", model.year is None),
            ("bad DOI → None", model.doi is None),
            ("numeric author dropped", model.authors == ["John Smith"]),
        ]
        for name, passed in checks:
            rep.add(f"schemas: {name}", OK if passed else FAIL,
                    "дұрыс" if passed else "күтілген мінез-құлық емес")
    except Exception as exc:  # noqa: BLE001
        rep.add("schemas валидация", FAIL, str(exc))

    nlp, _ = _try_import("app.nlp")
    if nlp is None:
        rep.add("Экспорт", SKIP, "nlp жоқ")
        return
    sample = {"title": "A & B <test>", "authors": ["John Smith"], "year": 2024,
              "doi": "10.1234/abc", "keywords": ["ml"], "abstract": "Study of X."}
    for fmt in ("json", "xml", "bibtex", "dublin_core", "ris"):
        try:
            out = nlp.export_metadata(sample, fmt)
            valid = bool(out and out.strip())
            if fmt in ("xml", "dublin_core"):
                import xml.etree.ElementTree as ET
                ET.fromstring(out)
            rep.add(f"export {fmt}", OK if valid else FAIL, f"{len(out)} байт")
        except Exception as exc:  # noqa: BLE001
            rep.add(f"export {fmt}", FAIL, str(exc))


# ============================================================================
# STAGE 11: API (опционально)
# ============================================================================
def stage_api(rep: Report, base_url: Optional[str]) -> None:
    rep.stage("11. API")
    if not base_url:
        rep.add("API smoke", SKIP, "--api-url берілмеген")
        return
    base = base_url.rstrip("/")
    for name, path in (("health", "/health"), ("ml/status", "/ml/status"),
                       ("statistics", "/statistics"), ("publications", "/publications?limit=1")):
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(f"{base}{path}", timeout=10) as response:
                body = response.read().decode("utf-8", errors="replace")
                ms = (time.perf_counter() - started) * 1000
                ok = response.status == 200
                detail = f"HTTP {response.status}"
                if name == "health":
                    try:
                        detail += f" status={json.loads(body).get('status')}"
                    except json.JSONDecodeError:
                        pass
                rep.add(f"GET {path}", OK if ok else FAIL, detail, ms=ms)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            rep.add(f"GET {path}", FAIL, str(exc))


# ============================================================================
# CLI
# ============================================================================
_STAGES = ("environment", "dependencies", "hardware", "artifacts", "parity",
           "database", "extractor", "models", "pipeline", "schemas", "api")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta жүйе диагностикасы (v5.0)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--json", action="store_true", help="Машиналық шығыс")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--skip-heavy", action="store_true",
                        help="Embedder/BERT жүктемеу")
    parser.add_argument("--pipeline-mode", choices=["full", "fallback", "skip"],
                        default="full")
    parser.add_argument("--allow-db-write", action="store_true",
                        help="init_db() + миграцияларды қолдану")
    parser.add_argument("--api-url", default=None)
    parser.add_argument("--only", default=None,
                        help=f"Үтірмен бөлінген кезеңдер: {','.join(_STAGES)}")
    parser.add_argument("--strict", action="store_true", help="WARN да FAIL саналады")
    parser.add_argument("--output", "-o", default=None, help="JSON есепті файлға")
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    selected = set(_STAGES)
    if args.only:
        requested = {s.strip() for s in args.only.split(",") if s.strip()}
        unknown = requested - set(_STAGES)
        if unknown:
            print(f"Белгісіз кезеңдер: {sorted(unknown)}", file=sys.stderr)
            return 2
        selected = requested

    skip_heavy = args.skip_heavy
    pipeline_mode = "skip" if skip_heavy and args.pipeline_mode == "full" else args.pipeline_mode

    rep = Report(json_mode=args.json, verbose=args.verbose)
    started = time.perf_counter()

    if not args.json:
        print("=" * 78)
        print("🔍 SciMeta DEBUG ANALYZER v5.0")
        print(f"   {BASE_DIR}")
        print("=" * 78)

    facts: Dict[str, Any] = {}
    if "environment" in selected:
        stage_environment(rep)
    if "dependencies" in selected:
        stage_dependencies(rep)
    if "hardware" in selected:
        stage_hardware(rep)
    if "artifacts" in selected:
        facts.update(stage_artifacts(rep))
    if "database" in selected:
        facts.update(stage_database(rep, args.allow_db_write))
    if "parity" in selected:
        stage_parity(rep, facts)
    if "extractor" in selected:
        stage_extractor(rep)

    models = None
    if "models" in selected:
        models = stage_models(rep, skip_heavy)
    if "pipeline" in selected:
        stage_pipeline(rep, models, pipeline_mode)
    if "schemas" in selected:
        stage_schemas(rep)
    if "api" in selected:
        stage_api(rep, args.api_url)

    elapsed = time.perf_counter() - started
    counts = rep.counts()
    payload = rep.payload()
    payload["elapsed_seconds"] = round(elapsed, 2)
    payload["facts"] = facts

    if args.output:
        Path(args.output).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("\n" + "=" * 78)
        print(f"📋 ҚОРЫТЫНДЫ  ({elapsed:.1f} с)")
        print(f"   OK={counts[OK]}  WARN={counts[WARN]}  FAIL={counts[FAIL]}  SKIP={counts[SKIP]}")
        if counts[FAIL]:
            print("\n   Қателер:")
            for check in rep.checks:
                if check.status == FAIL:
                    print(f"     ❌ [{check.stage}] {check.name}: {check.detail}")
        if counts[WARN]:
            print("\n   Ескертулер:")
            for check in rep.checks:
                if check.status == WARN:
                    print(f"     ⚠️  [{check.stage}] {check.name}: {check.detail}")
        print("=" * 78)
        if args.output:
            print(f"📄 Есеп: {args.output}")

    if counts[FAIL]:
        return 1
    if args.strict and counts[WARN]:
        return 1
    return 0


__all__ = ["Report", "Check", "main"]

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nҮзілді", file=sys.stderr)
        sys.exit(130)