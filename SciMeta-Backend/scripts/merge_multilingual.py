#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — көптілді датасеттерді біріктіру (v5.1)
===============================================

БІР скрипт, ЕКІ формат:
  --format long  → бір мақала × бір тіл = бір жол (классификатор оқыту)
  --format wide  → бір мақала = бір жол, text_ru/text_kk бағандары (embedder MNRL)
  --format both  → екеуі де

КІРІС (екі режим):
  1. --en / --ru / --kk → бөлек файлдардан (translate_dataset.py шығысы)
  2. Тек --en → wide форматтан (text_ru, text_kk) long жасау

НЕГІЗГІ КЕПІЛДІК:
  Тіл тексеруі ЕКІ форматқа да қолданылады. Аударылмаған (ағылшын) жолдар
  wide файлында NaN болады — EN↔EN жалған параллель пары жасалмайды.

Қолдану:
    python scripts/merge_multilingual.py --en data/arxiv_dataset.csv \
        --ru data/translated/arxiv_dataset_ru.csv \
        --kk data/translated/arxiv_dataset_kk.csv \
        --format both --max-per-class 400 --balance-languages

    python scripts/merge_multilingual.py --en data/arxiv_dataset.csv --format wide --wide-complete-only

Автор: SciMeta Team
Нұсқа: 5.1.0
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app import env as _env  # noqa: F401
except Exception:
    pass

import pandas as pd

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"merge_{datetime.now():%Y%m%d_%H%M%S}.log", encoding="utf-8"
        ),
    ],
)
logger = logging.getLogger("merge_multilingual")


# ============================================================================
# BACKEND КОНФИГУРАЦИЯСЫ (бір көзден)
# ============================================================================
def _load_backend_config() -> Any:
    path = BASE_DIR / "app" / "nlp" / "config.py"
    if not path.exists():
        return None
    try:
        name = "scimeta_cfg_merge"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ backend config жүктелмеді: %s", exc)
        return None


_CFG = _load_backend_config()

if _CFG is not None and hasattr(_CFG, "DEFAULT_LABELS"):
    ALL_POSSIBLE_LABELS: List[str] = list(_CFG.DEFAULT_LABELS)
    logger.info("✅ Канондық label тәртібі app/nlp/config.py-дан алынды")
else:
    ALL_POSSIBLE_LABELS = [
        "Computer Science", "Artificial Intelligence", "Machine Learning",
        "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
        "Mathematics", "Social Sciences", "Environmental Science",
        "Economics", "Psychology", "Education",
    ]
    logger.warning("⚠️ Жергілікті label тізімі қолданылады")

LABEL_TRANSLATIONS: Dict[str, str] = {
    "компьютерные науки": "Computer Science", "информатика": "Computer Science",
    "искусственный интеллект": "Artificial Intelligence", "ии": "Artificial Intelligence",
    "машинное обучение": "Machine Learning", "мо": "Machine Learning",
    "биология": "Biology", "медицина": "Medicine", "физика": "Physics",
    "химия": "Chemistry", "инженерия": "Engineering", "математика": "Mathematics",
    "социальные науки": "Social Sciences", "социология": "Social Sciences",
    "экология": "Environmental Science", "окружающая среда": "Environmental Science",
    "экономика": "Economics", "психология": "Psychology", "образование": "Education",
    "компьютерлік ғылымдар": "Computer Science",
    "ақпараттық технологиялар": "Computer Science",
    "жасанды интеллект": "Artificial Intelligence",
    "машиналық оқыту": "Machine Learning",
    "әлеуметтік ғылымдар": "Social Sciences",
    "қоршаған орта ғылымдары": "Environmental Science",
    "экология ғылымдары": "Environmental Science",
    "білім": "Education", "білім беру": "Education",
    "инженерлік": "Engineering", "техника": "Engineering",
}

SUPPORTED_LANGUAGES = ("en", "ru", "kk")
TRANSLATED_FIELDS = ("text", "title", "abstract")

_CYRILLIC_RE = re.compile(r"[а-яё]", re.IGNORECASE)
_LATIN_RE = re.compile(r"[a-z]", re.IGNORECASE)
_KK_CHARS_RE = re.compile(r"[әіңғүұқөһ]", re.IGNORECASE)
_KK_MARKERS_RE = re.compile(
    r"\b(?:және|үшін|бойынша|арқылы|болып|табылады|көрсетеді|"
    r"нәтижесінде|зерттеу|мақала|жұмыс|деректер|әдіс)\b",
    re.IGNORECASE,
)
_WS_RE = re.compile(r"\s+")


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def normalize_label(label: Any) -> str:
    if not isinstance(label, str):
        return "Unknown"
    cleaned = label.strip()
    if cleaned in ALL_POSSIBLE_LABELS:
        return cleaned
    lowered = cleaned.lower()
    if lowered in LABEL_TRANSLATIONS:
        return LABEL_TRANSLATIONS[lowered]
    for canonical in ALL_POSSIBLE_LABELS:
        if canonical.lower() == lowered:
            return canonical
    return cleaned


def compute_text_hash(text: Any) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""
    return hashlib.sha1(_WS_RE.sub(" ", text).strip().lower().encode("utf-8")).hexdigest()


def compute_title_hash(title: Any) -> str:
    if not isinstance(title, str) or not title.strip():
        return ""
    return hashlib.sha1(_WS_RE.sub(" ", title).strip().lower().encode("utf-8")).hexdigest()


def normalize_doi(doi: Any) -> str:
    if not isinstance(doi, str) or not doi.strip():
        return ""
    value = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
                   "doi:", "doi "):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value.strip().rstrip(".,;)")


def detect_script_language(text: Any) -> str:
    """Мәтіннің нақты тілі (аударылмаған жолдарды ұстау үшін)."""
    if not isinstance(text, str) or len(text) < 40:
        return "unknown"
    sample = text[:2000].lower()
    cyr = len(_CYRILLIC_RE.findall(sample))
    lat = len(_LATIN_RE.findall(sample))
    kk_chars = len(_KK_CHARS_RE.findall(sample))
    total = cyr + lat
    if total < 30:
        return "unknown"
    if kk_chars >= 3:
        return "kk"
    if cyr >= 30 and cyr / total > 0.35:
        return "kk" if _KK_MARKERS_RE.search(sample) else "ru"
    return "en"


def pick_key_column(df: pd.DataFrame) -> Optional[str]:
    for candidate in ("source_id", "title_hash", "doi"):
        if candidate in df.columns and df[candidate].notna().any():
            return candidate
    return None


# ============================================================================
# СТАТИСТИКА
# ============================================================================
@dataclass
class MergeStats:
    inputs: Dict[str, str] = field(default_factory=dict)
    rows_loaded: Dict[str, int] = field(default_factory=dict)
    rows_after_length: Dict[str, int] = field(default_factory=dict)
    rows_unknown_label: Dict[str, int] = field(default_factory=dict)
    rows_untranslated: Dict[str, int] = field(default_factory=dict)
    rows_merged: int = 0
    duplicates_removed: int = 0
    rows_deduped: int = 0
    rows_balanced: int = 0
    final_long_rows: int = 0
    final_wide_rows: int = 0
    wide_complete_rows: int = 0
    wide_pairs: Dict[str, int] = field(default_factory=dict)
    per_language: Dict[str, int] = field(default_factory=dict)
    per_label: Dict[str, int] = field(default_factory=dict)
    matrix: Dict[str, Dict[str, int]] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "schema_version": 51,
            "inputs": self.inputs,
            "rows_loaded": self.rows_loaded,
            "rows_after_length": self.rows_after_length,
            "rows_unknown_label": self.rows_unknown_label,
            "rows_untranslated_dropped": self.rows_untranslated,
            "rows_merged": self.rows_merged,
            "duplicates_removed": self.duplicates_removed,
            "rows_after_dedup": self.rows_deduped,
            "rows_after_balance": self.rows_balanced,
            "final_long_rows": self.final_long_rows,
            "final_wide_rows": self.final_wide_rows,
            "wide_complete_rows": self.wide_complete_rows,
            "wide_parallel_pairs": self.wide_pairs,
            "per_language": self.per_language,
            "per_label": self.per_label,
            "label_language_matrix": self.matrix,
            "warnings": self.warnings,
        }


# ============================================================================
# ЖҮКТЕУ
# ============================================================================
def _backfill_from_reference(
    df: "pd.DataFrame",
    reference: "pd.DataFrame",
    lang: str,
    key_col: str,
) -> "pd.DataFrame":
    """
    Аударылған фреймдегі бос/жоқ метадеректерді ағылшын эталоннан толтырады.

    ТҮЗЕТУ: key_col индекске айналады, сондықтан fill_cols-тан АЛЫП ТАСТАЛАДЫ
    (әйтпесе KeyError: "['source_id'] not in index").

    Мәтін бағандары (text/title/abstract) ҚОРҒАЛҒАН — ағылшын мәтіні
    аударылған мәтінге ағып кетпеуі керек.
    """
    if reference is None or df is None or df.empty:
        return df
    if key_col not in df.columns or key_col not in reference.columns:
        return df

    ref = reference.copy()
    ref[key_col] = ref[key_col].astype(str).str.strip()
    ref = ref[(ref[key_col] != "") & (ref[key_col].str.lower() != "nan")]
    if ref.empty:
        return df
    ref = ref.drop_duplicates(subset=[key_col], keep="first")

    protected = {
        "text", "title", "abstract",
        f"text_{lang}", f"title_{lang}", f"abstract_{lang}",
    }
    fill_cols = [c for c in ref.columns if c != key_col and c not in protected]
    if not fill_cols:
        return df

    lookup = ref.set_index(key_col)[fill_cols].to_dict(orient="index")

    out = df.copy()
    out[key_col] = out[key_col].astype(str).str.strip()

    filled = 0
    for col in fill_cols:
        values = out[key_col].map(lambda k: lookup.get(k, {}).get(col))
        if col not in out.columns:
            out[col] = values
            filled += int(values.notna().sum())
            continue
        mask = out[col].isna() | (out[col].astype(str).str.strip().isin(["", "nan", "None"]))
        if mask.any():
            out.loc[mask, col] = values[mask]
            filled += int(mask.sum())

    if filled:
        logger.info("   %s: эталоннан %d мән толтырылды", lang, filled)
    return out


def load_language_frame(
    path: Path,
    lang: str,
    reference: Optional[pd.DataFrame],
    min_length: int,
    stats: MergeStats,
) -> Optional[pd.DataFrame]:
    if not path.exists():
        logger.error("❌ Файл табылмады: %s", path)
        stats.warnings.append(f"missing_file:{lang}:{path}")
        return None

    logger.info("📂 Жүктеу: %s (%s)", path, lang)
    df = pd.read_csv(path, encoding="utf-8-sig", on_bad_lines="skip")
    stats.inputs[lang] = str(path)
    stats.rows_loaded[lang] = len(df)

    for required in ("label", "text"):
        if required not in df.columns:
            logger.error("❌ %s: '%s' бағаны жоқ", lang, required)
            stats.warnings.append(f"no_{required}_column:{lang}")
            return None

    # Промоут: text_ru → text, title_ru → title, abstract_ru → abstract
    for base in TRANSLATED_FIELDS:
        localized = f"{base}_{lang}"
        if localized in df.columns:
            df[base] = df[localized]

    # ───────────────────────────────────────────────────────────────
    # ЖАҢА БЛОК: аударма статусы бойынша сүзу (эвристикаға сенбейміз)
    # translate_dataset.py v5 жазатын баған. Ескі файлдарда жоқ → өткізіледі.
    status_col = "translation_status"
    if status_col in df.columns:
        bad = df[status_col].astype(str).str.strip().isin(["fallback", "partial"])
        count = int(bad.sum())
        if count:
            logger.warning(
                "⚠️ %s: %d жол аударма статусы бойынша алынып тасталды",
                lang, count,
            )
            stats.warnings.append(f"translation_status_filtered:{lang}:{count}")
            df = df[~bad].copy()
    # ───────────────────────────────────────────────────────────────

    df["label"] = df["label"].map(normalize_label)
    df["language"] = lang

    if lang != "en" and reference is not None:
        key_col = pick_key_column(df)
        if key_col:
            df = _backfill_from_reference(df, reference, lang, key_col)
        else:
            logger.warning("⚠️ %s: байланыстыру кілті жоқ", lang)
            stats.warnings.append(f"no_join_key:{lang}")

    df = df.dropna(subset=["text", "label"]).copy()
    df["text"] = df["text"].astype(str)
    df = df[df["text"].str.len() >= min_length]
    stats.rows_after_length[lang] = len(df)

    unknown_mask = ~df["label"].isin(ALL_POSSIBLE_LABELS)
    unknown_count = int(unknown_mask.sum())
    if unknown_count:
        bad_labels = sorted(set(df.loc[unknown_mask, "label"]))[:8]
        logger.warning("⚠️ %s: %d белгісіз label алынып тасталды: %s",
                       lang, unknown_count, bad_labels)
        stats.warnings.append(f"unknown_labels:{lang}:{unknown_count}")
    df = df[~unknown_mask]
    stats.rows_unknown_label[lang] = unknown_count

    logger.info("   %s: %d жарамды жол", lang, len(df))
    return df.reset_index(drop=True)


def build_from_wide(
    en_df: pd.DataFrame,
    lang: str,
    base_columns: List[str],
    min_length: int,
    stats: MergeStats,
) -> Optional[pd.DataFrame]:
    text_col = f"text_{lang}"
    if text_col not in en_df.columns:
        return None

    logger.info("🔧 Wide форматтан %s құрастыру (%s)", lang, text_col)
    part = en_df.reindex(columns=base_columns).copy()
    part["text"] = en_df[text_col].values
    for base in ("title", "abstract"):
        localized = f"{base}_{lang}"
        if localized in en_df.columns and base in part.columns:
            part[base] = en_df[localized].values

    part["language"] = lang
    part = part.dropna(subset=["text"]).copy()
    part["text"] = part["text"].astype(str)
    part = part[part["text"].str.len() >= min_length]

    stats.inputs[lang] = f"{stats.inputs.get('en', '?')}::{text_col}"
    stats.rows_loaded[lang] = int(en_df[text_col].notna().sum())
    stats.rows_after_length[lang] = len(part)
    stats.rows_unknown_label[lang] = 0

    logger.info("   %s: %d жарамды жол", lang, len(part))
    return part.reset_index(drop=True)


# ============================================================================
# ТІЛ ТЕКСЕРУІ
# ============================================================================
def verify_languages(
    df: pd.DataFrame, keep_untranslated: bool, stats: MergeStats
) -> pd.DataFrame:
    logger.info("🔍 Тіл тексеруі (аударылмаған жолдарды іздеу)...")
    detected = df["text"].map(detect_script_language)
    declared = df["language"].astype(str)
    mismatch = (detected != "unknown") & (detected != declared)

    for lang in SUPPORTED_LANGUAGES:
        count = int((mismatch & (declared == lang)).sum())
        stats.rows_untranslated[lang] = count
        if count:
            logger.warning(
                "⚠️ %s: %d жол аударылмаған — %s",
                lang, count,
                "ҚАЛДЫРЫЛДЫ" if keep_untranslated else "АЛЫНЫП ТАСТАЛДЫ",
            )
            stats.warnings.append(f"untranslated:{lang}:{count}")

    if mismatch.any() and not keep_untranslated:
        df = df[~mismatch].copy()

    logger.info("   Тіл тексеруінен кейін: %d жол", len(df))
    return df.reset_index(drop=True)


# ============================================================================
# ДЕДУПЛИКАЦИЯ
# ============================================================================
def deduplicate(df: pd.DataFrame, method: str, stats: MergeStats) -> pd.DataFrame:
    initial = len(df)
    logger.info("🔄 Дедупликация: %s (тіл бойынша), %d жол", method, initial)

    doi_norm = df["doi"].map(normalize_doi) if "doi" in df.columns else pd.Series([""] * len(df))
    title_hash = df["title"].map(compute_title_hash) if "title" in df.columns else pd.Series([""] * len(df))
    text_hash = df["text"].map(compute_text_hash)

    use_doi, use_title, use_text = "doi" in method, "title" in method, "text" in method
    keys: List[str] = []
    fallback = 0
    for doi, th, tx in zip(doi_norm, title_hash, text_hash):
        parts: List[str] = []
        if use_doi and doi:
            parts.append(f"doi:{doi}")
        if use_title and th:
            parts.append(f"title:{th}")
        if use_text and tx:
            parts.append(f"text:{tx}")
        if not parts:
            fallback += 1
            parts.append(f"text:{tx}" if tx else "empty")
        keys.append("|".join(parts))

    df = df.copy()
    df["_dedup_key"] = keys
    df = df[df["_dedup_key"] != "empty"]
    df = df.drop_duplicates(subset=["language", "_dedup_key"], keep="first")
    df = df.drop(columns=["_dedup_key"])

    if fallback:
        logger.info("   %d жолда негізгі кілт жоқ → text hash fallback", fallback)
        stats.warnings.append(f"dedup_fallback:{fallback}")

    stats.duplicates_removed = initial - len(df)
    stats.rows_deduped = len(df)
    logger.info("   Жойылды: %d, қалды: %d", stats.duplicates_removed, len(df))
    return df.reset_index(drop=True)


# ============================================================================
# ТЕҢГЕРІМ (long)
# ============================================================================
def balance(
    df: pd.DataFrame,
    max_per_class: Optional[int],
    balance_languages: bool,
    random_state: int,
    stats: MergeStats,
) -> pd.DataFrame:
    if max_per_class is None and not balance_languages:
        stats.rows_balanced = len(df)
        return df.sample(frac=1.0, random_state=random_state).reset_index(drop=True)

    working = df
    if max_per_class is not None:
        logger.info("⚖️ Теңгерім: әр (label, language) ≤ %d", max_per_class)
        parts: List[pd.DataFrame] = []
        for _key, group in working.groupby(["label", "language"], sort=False):
            if len(group) > max_per_class:
                group = group.sample(n=max_per_class, random_state=random_state)
            parts.append(group)
        working = pd.concat(parts, ignore_index=True)

    if balance_languages:
        logger.info("⚖️ Тілдерді теңестіру (әр класта минимумға дейін)")
        parts = []
        for _label, group in working.groupby("label", sort=False):
            target = int(group["language"].value_counts().min())
            if target < 1:
                continue
            for _lang, sub in group.groupby("language", sort=False):
                if len(sub) > target:
                    sub = sub.sample(n=target, random_state=random_state)
                parts.append(sub)
        working = pd.concat(parts, ignore_index=True)
        stats.warnings.append("languages_equalized")

    stats.rows_balanced = len(working)
    return working.sample(frac=1.0, random_state=random_state).reset_index(drop=True)


def refresh_hashes(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["text_hash"] = df["text"].map(compute_text_hash)
    if "title" in df.columns:
        df["title_hash"] = df["title"].map(compute_title_hash)
    if "doi" in df.columns:
        df["doi"] = df["doi"].map(normalize_doi)
    return df


# ============================================================================
# WIDE ҚҰРАСТЫРУ (верификацияланған long-тан pivot)
# ============================================================================
def build_wide(
    verified_long: pd.DataFrame,
    target_languages: List[str],
    complete_only: bool,
    stats: MergeStats,
) -> pd.DataFrame:
    """
    Верификацияланған long → wide.
    Аударылмаған жолдар long-тан алынған → wide-та NaN.
    Сондықтан EN↔EN жалған пары МҮМКІН ЕМЕС.
    """
    key_col = pick_key_column(verified_long)
    if key_col is None:
        logger.error("❌ Wide құрау мүмкін емес: source_id/title_hash/doi жоқ")
        stats.warnings.append("wide_no_key")
        return pd.DataFrame()

    logger.info("🔧 Wide құрастыру ('%s' кілті бойынша)", key_col)

    meta_cols = [
        c for c in verified_long.columns
        if c not in (*TRANSLATED_FIELDS, "language", "text_hash", "title_hash")
        and not any(c.endswith(f"_{lng}") for lng in SUPPORTED_LANGUAGES)
    ]
    if key_col not in meta_cols:
        meta_cols.append(key_col)

    en_rows = verified_long[verified_long["language"] == "en"].copy()
    if en_rows.empty:
        logger.error("❌ Wide құрау мүмкін емес: EN жолдары жоқ")
        stats.warnings.append("wide_no_english")
        return pd.DataFrame()

    en_rows = en_rows.drop_duplicates(subset=key_col, keep="first")
    wide = en_rows.set_index(key_col)[
        [c for c in meta_cols if c != key_col] + list(TRANSLATED_FIELDS)
    ].copy()

    for lang in target_languages:
        if lang == "en":
            continue
        sub = verified_long[verified_long["language"] == lang].copy()
        if sub.empty:
            for base in TRANSLATED_FIELDS:
                wide[f"{base}_{lang}"] = pd.NA
            wide[f"has_{lang}"] = False
            continue
        sub = sub.drop_duplicates(subset=key_col, keep="first").set_index(key_col)
        for base in TRANSLATED_FIELDS:
            if base in sub.columns:
                wide[f"{base}_{lang}"] = sub[base].reindex(wide.index)
            else:
                wide[f"{base}_{lang}"] = pd.NA
        text_col = f"text_{lang}"
        wide[f"has_{lang}"] = wide[text_col].notna() & (
            wide[text_col].astype(str).str.len() > 0
        )

    wide = wide.reset_index()

    for base in TRANSLATED_FIELDS:
        wide[f"{base}_hash"] = wide[base].map(compute_text_hash)

    has_cols = [f"has_{lng}" for lng in target_languages if lng != "en"]
    if has_cols:
        wide["languages_available"] = 1 + wide[has_cols].sum(axis=1)
        complete_mask = wide[has_cols].all(axis=1)
        stats.wide_complete_rows = int(complete_mask.sum())
        for lang in target_languages:
            if lang == "en":
                continue
            pair_col = f"text_{lang}"
            if pair_col in wide.columns:
                stats.wide_pairs[f"en-{lang}"] = int(wide[pair_col].notna().sum())
        if complete_only:
            before = len(wide)
            wide = wide[complete_mask].copy()
            logger.info("   Тек толық параллель жолдар: %d → %d", before, len(wide))
            stats.warnings.append("wide_complete_only_applied")
    else:
        wide["languages_available"] = 1

    stats.final_wide_rows = len(wide)
    logger.info("   Wide: %d жол, %d толық параллель",
                stats.final_wide_rows, stats.wide_complete_rows)
    if stats.wide_pairs:
        logger.info("   Параллель парлар: %s", stats.wide_pairs)
    return wide.reset_index(drop=True)


# ============================================================================
# ATOMIC WRITE
# ============================================================================
def write_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".tmp.{os.getpid()}")
    with temp.open("w", encoding="utf-8-sig", newline="") as handle:
        df.to_csv(handle, index=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def write_manifest(stats: MergeStats, path: Path, outputs: Dict[str, Path]) -> None:
    payload = stats.to_dict()
    payload["outputs"] = {}
    for kind, out in outputs.items():
        entry: Dict[str, Any] = {"path": str(out)}
        if out.exists():
            entry["size_bytes"] = out.stat().st_size
            digest = hashlib.sha256()
            with out.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            entry["sha256"] = digest.hexdigest()
        payload["outputs"][kind] = entry

    manifest = path.with_suffix(".manifest.json")
    temp = manifest.with_suffix(f".tmp.{os.getpid()}")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, manifest)
    logger.info("📋 Манифест: %s", manifest)


# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def merge_datasets(
    en_path: str,
    ru_path: Optional[str] = None,
    kk_path: Optional[str] = None,
    output_path: str = "data/train_final.csv",
    output_format: str = "long",
    wide_output_path: Optional[str] = None,
    wide_complete_only: bool = False,
    max_per_class: Optional[int] = None,
    balance_languages: bool = False,
    random_state: int = 42,
    no_dedup: bool = False,
    dedup_method: str = "doi_title_text",
    min_length: int = 80,
    keep_untranslated: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    stats = MergeStats()

    def resolve(p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else (BASE_DIR / path).resolve()

    long_out = resolve(output_path)
    if wide_output_path:
        wide_out = resolve(wide_output_path)
    else:
        wide_out = long_out.with_name(f"{long_out.stem}_wide.csv")

    want_long = output_format in ("long", "both")
    want_wide = output_format in ("wide", "both")

    en_file = resolve(en_path)
    en_df = load_language_frame(en_file, "en", None, min_length, stats)
    if en_df is None or en_df.empty:
        logger.error("❌ Ағылшын датасеті жоқ немесе бос")
        return stats.to_dict()

    base_columns = [
        c for c in en_df.columns
        if not any(c.endswith(f"_{lng}") for lng in ("ru", "kk"))
    ]
    for required in ("text", "label", "language"):
        if required not in base_columns:
            base_columns.append(required)

    frames: List[pd.DataFrame] = [en_df.reindex(columns=base_columns).copy()]
    target_languages: List[str] = ["en"]

    for lang, explicit in (("ru", ru_path), ("kk", kk_path)):
        part: Optional[pd.DataFrame] = None
        if explicit:
            loaded = load_language_frame(resolve(explicit), lang, en_df, min_length, stats)
            if loaded is not None:
                part = loaded.reindex(columns=base_columns).copy()
                part["language"] = lang
        else:
            part = build_from_wide(en_df, lang, base_columns, min_length, stats)

        if part is not None and not part.empty:
            frames.append(part)
            target_languages.append(lang)
        else:
            logger.info("ℹ️ %s: деректер жоқ, өткізілді", lang)

    merged = pd.concat(frames, ignore_index=True)
    merged["language"] = merged["language"].fillna("en")
    stats.rows_merged = len(merged)
    logger.info("🔗 Біріктірілді: %d жол (%s)", len(merged), ", ".join(target_languages))

    merged = verify_languages(merged, keep_untranslated, stats)

    if not no_dedup:
        merged = deduplicate(merged, dedup_method, stats)
    else:
        stats.rows_deduped = len(merged)
        logger.info("ℹ️ Дедупликация өшірулі")

    merged = refresh_hashes(merged)

    # Wide — ТЕҢГЕРІМГЕ ДЕЙІН (парлар бұзылмауы үшін)
    wide_df: Optional[pd.DataFrame] = None
    if want_wide:
        wide_df = build_wide(merged, target_languages, wide_complete_only, stats)

    outputs: Dict[str, Path] = {}

    if want_long:
        long_df = balance(merged, max_per_class, balance_languages, random_state, stats)
        label_order = {label: i for i, label in enumerate(ALL_POSSIBLE_LABELS)}
        long_df["_order"] = long_df["label"].map(label_order).fillna(999)
        long_df = long_df.sort_values(["_order", "language"], kind="stable").drop(columns=["_order"])
        long_df = long_df.sample(frac=1.0, random_state=random_state).reset_index(drop=True)

        stats.final_long_rows = len(long_df)
        stats.per_language = {k: int(v) for k, v in long_df["language"].value_counts().items()}
        stats.per_label = {k: int(v) for k, v in long_df["label"].value_counts().items()}
        stats.matrix = {
            label: {lng: int(cnt) for lng, cnt in group["language"].value_counts().items()}
            for label, group in long_df.groupby("label", sort=False)
        }
    else:
        stats.rows_balanced = len(merged)
        stats.per_language = {k: int(v) for k, v in merged["language"].value_counts().items()}
        stats.per_label = {k: int(v) for k, v in merged["label"].value_counts().items()}

    logger.info("=" * 72)
    logger.info("📊 ҚОРЫТЫНДЫ")
    logger.info("   Тілдер: %s", stats.per_language)
    logger.info("   Аударылмаған (алынды): %s", stats.rows_untranslated)
    logger.info("   Дубликаттар жойылды: %d", stats.duplicates_removed)
    if want_long:
        logger.info("   Long: %d жол", stats.final_long_rows)
        for label in ALL_POSSIBLE_LABELS:
            if label in stats.per_label:
                row = stats.matrix.get(label, {})
                detail = " ".join(f"{lng}={row.get(lng, 0)}" for lng in SUPPORTED_LANGUAGES)
                logger.info("      %-26s %5d  (%s)", label, stats.per_label[label], detail)
    if want_wide and wide_df is not None:
        logger.info("   Wide: %d жол, %d толық параллель",
                    stats.final_wide_rows, stats.wide_complete_rows)
        logger.info("   Парлар: %s", stats.wide_pairs)
    logger.info("=" * 72)

    missing = [l for l in ALL_POSSIBLE_LABELS if l not in stats.per_label]
    if missing:
        logger.warning("⚠️ Датасетте жоқ кластар: %s", missing)
        stats.warnings.append(f"missing_labels:{','.join(missing)}")
    for lang in target_languages:
        if stats.per_language.get(lang, 0) == 0 and lang != "en":
            logger.warning("⚠️ %s тілінде деректер жоқ", lang)
            stats.warnings.append(f"no_data_for:{lang}")

    if dry_run:
        logger.info("🔍 --dry-run: файлдар жазылмады")
        return stats.to_dict()

    if want_long:
        write_atomic(long_df, long_out)
        outputs["long"] = long_out
        logger.info("✅ Long сақталды: %s (%d жол)", long_out, stats.final_long_rows)
    if want_wide and wide_df is not None and not wide_df.empty:
        write_atomic(wide_df, wide_out)
        outputs["wide"] = wide_out
        logger.info("✅ Wide сақталды: %s (%d жол)", wide_out, stats.final_wide_rows)

    if outputs:
        anchor = outputs.get("long", outputs.get("wide"))
        write_manifest(stats, anchor, outputs)
    return stats.to_dict()


# ============================================================================
# CLI
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta көптілді датасеттерді біріктіру (v5.1)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--en", required=True, help="Ағылшын CSV (немесе wide)")
    parser.add_argument("--ru", default=None)
    parser.add_argument("--kk", default=None)
    parser.add_argument("--output", default="data/train_final.csv")
    parser.add_argument("--format", choices=["long", "wide", "both"], default="long",
                        dest="output_format")
    parser.add_argument("--wide-output", default=None)
    parser.add_argument("--wide-complete-only", action="store_true",
                        help="Тек барлық тілі бар жолдар (MNRL үшін)")
    parser.add_argument("--max-per-class", type=int, default=None)
    parser.add_argument("--balance-languages", action="store_true")
    parser.add_argument("--min-length", type=int, default=80)
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--no-dedup", action="store_true")
    parser.add_argument("--dedup-method", default="doi_title_text",
                        choices=["doi", "title", "text", "doi_title", "doi_title_text"])
    parser.add_argument("--keep-untranslated", action="store_true",
                        help="Аударылмаған жолдарды қалдыру (ҚАУІПТІ)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        result = merge_datasets(
            en_path=args.en,
            ru_path=args.ru,
            kk_path=args.kk,
            output_path=args.output,
            output_format=args.output_format,
            wide_output_path=args.wide_output,
            wide_complete_only=args.wide_complete_only,
            max_per_class=args.max_per_class,
            balance_languages=args.balance_languages,
            random_state=args.random_state,
            no_dedup=args.no_dedup,
            dedup_method=args.dedup_method,
            min_length=args.min_length,
            keep_untranslated=args.keep_untranslated,
            dry_run=args.dry_run,
        )
        produced = result.get("final_long_rows", 0) or result.get("final_wide_rows", 0)
        return 0 if produced > 0 or args.dry_run else 1
    except KeyboardInterrupt:
        logger.warning("⚠️ Пайдаланушы үзді")
        return 130
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Қате: %s", exc, exc_info=True)
        return 1


__all__ = ["merge_datasets", "build_wide", "verify_languages", "MergeStats"]

if __name__ == "__main__":
    sys.exit(main())