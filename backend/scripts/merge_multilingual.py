#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Көптілді датасеттерді біріктіру (екі режимде).
1. --en, --ru, --kk берілсе: бөлек файлдардан біріктіреді.
2. Тек --en берілсе: файл ішіндегі text_ru, text_kk аудармаларынан
   ұзын форматты (long) датасет жасайды.
Балансировка, дедупликация, кросс-тілдік дубликаттарды жою.
"""

import argparse
import hashlib
import logging
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

# ============================================================================
# ЛОГТАУ
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("merge_multilingual")

# ============================================================================
# КОНСТАНТТАР
# ============================================================================
ALL_POSSIBLE_LABELS: List[str] = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

LABEL_TRANSLATIONS: Dict[str, str] = {
    "компьютерные науки": "Computer Science", "информатика": "Computer Science",
    "искусственный интеллект": "Artificial Intelligence", "ии": "Artificial Intelligence",
    "машинное обучение": "Machine Learning", "мо": "Machine Learning",
    "биология": "Biology", "медицина": "Medicine", "физика": "Physics",
    "химия": "Chemistry", "инженерия": "Engineering", "математика": "Mathematics",
    "социальные науки": "Social Sciences", "социология": "Social Sciences",
    "экология": "Environmental Science", "окружающая среда": "Environmental Science",
    "экономика": "Economics", "психология": "Psychology", "образование": "Education",
    "компьютерлік ғылымдар": "Computer Science", "жасанды интеллект": "Artificial Intelligence",
    "машиналық оқыту": "Machine Learning", "әлеуметтік ғылымдар": "Social Sciences",
    "қоршаған орта ғылымдары": "Environmental Science", "білім": "Education",
}

# ============================================================================
# НОРМАЛИЗАЦИЯ ЖӘНЕ ХЕШТЕР
# ============================================================================
def normalize_label(label: str) -> str:
    if not isinstance(label, str):
        return "Unknown"
    label = label.strip()
    if label in ALL_POSSIBLE_LABELS:
        return label
    label_lower = label.lower()
    if label_lower in LABEL_TRANSLATIONS:
        return LABEL_TRANSLATIONS[label_lower]
    for eng in ALL_POSSIBLE_LABELS:
        if eng.lower() == label_lower:
            return eng
    logger.warning(f"Белгі танылмады: '{label}', өзгеріссіз қалдырылды")
    return label

def compute_text_hash(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""
    return hashlib.md5(text.strip().lower().encode("utf-8")).hexdigest()

def compute_title_hash(title: str) -> str:
    if not isinstance(title, str) or not title.strip():
        return ""
    return hashlib.md5(title.strip().lower().encode("utf-8")).hexdigest()

def normalize_doi(doi: str) -> str:
    if not isinstance(doi, str) or not doi.strip():
        return ""
    doi = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "doi "):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi

# ============================================================================
# ДЕДУПЛИКАЦИЯ
# ============================================================================
def deduplicate_multilingual(df: pd.DataFrame, method: str = "doi_title_text") -> pd.DataFrame:
    initial = len(df)
    logger.info(f"Дедупликация әдісі: {method}, бастапқы жолдар: {initial}")
    if "doi" in df.columns:
        df["_doi_norm"] = df["doi"].apply(normalize_doi)
    else:
        df["_doi_norm"] = ""
    if "title" in df.columns:
        df["_title_hash"] = df["title"].apply(compute_title_hash)
    else:
        df["_title_hash"] = ""
    df["_text_hash"] = df["text"].apply(compute_text_hash)

    def make_key(row):
        parts = []
        if "doi" in method and row["_doi_norm"]:
            parts.append(f"doi:{row['_doi_norm']}")
        if "title" in method and row["_title_hash"]:
            parts.append(f"title:{row['_title_hash']}")
        if "text" in method and row["_text_hash"]:
            parts.append(f"text:{row['_text_hash']}")
        return "|".join(parts) if parts else ""

    df["_dedup_key"] = df.apply(make_key, axis=1)
    df = df[df["_dedup_key"] != ""]
    df = df.drop_duplicates(subset="_dedup_key", keep="first")
    removed = initial - len(df)
    logger.info(f"Дубликаттар жойылды: {removed}, қалды: {len(df)}")
    for col in ["_doi_norm", "_title_hash", "_text_hash", "_dedup_key"]:
        if col in df.columns:
            df = df.drop(columns=col)
    return df

# ============================================================================
# ФАЙЛДЫ ЖҮКТЕУ
# ============================================================================
def load_and_prepare(path: Path, lang: str, en_reference: Optional[pd.DataFrame] = None) -> Optional[pd.DataFrame]:
    if not path.exists():
        logger.warning(f"Файл табылмады: {path}")
        return None
    logger.info(f"Жүктеу: {path} ({lang})")
    df = pd.read_csv(path, encoding="utf-8-sig")
    if "label" not in df.columns:
        logger.error(f"{lang} файлында 'label' бағаны жоқ!")
        return None
    df["label"] = df["label"].apply(normalize_label)

    if lang != "en":
        for col_base in ["text", "title", "abstract"]:
            lang_col = f"{col_base}_{lang}"
            if lang_col in df.columns:
                df[col_base] = df[lang_col]
    df["language"] = lang

    if lang != "en" and en_reference is not None:
        key_col = None
        if "source_id" in df.columns and "source_id" in en_reference.columns:
            key_col = "source_id"
        elif "title_hash" in df.columns and "title_hash" in en_reference.columns:
            key_col = "title_hash"
        if key_col:
            en_dict = en_reference.set_index(key_col).to_dict(orient="index")
            for idx, row in df.iterrows():
                key = row.get(key_col)
                if pd.notna(key) and key in en_dict:
                    en_row = en_dict[key]
                    for col in en_reference.columns:
                        if col not in ("text", "title", "abstract", "label", "language"):
                            if col not in df.columns or pd.isna(row.get(col)):
                                df.at[idx, col] = en_row.get(col)

    df = df.dropna(subset=["text", "label"])
    df = df[df["text"].astype(str).str.len() > 50]
    unknown = set(df["label"].unique()) - set(ALL_POSSIBLE_LABELS)
    if unknown:
        logger.warning(f"{lang}: белгісіз label-дер алынып тасталды: {unknown}")
        df = df[df["label"].isin(ALL_POSSIBLE_LABELS)]
    logger.info(f"{lang}: {len(df)} жол қабылданды")
    return df

# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def merge_datasets(
    en_path: str,
    ru_path: Optional[str] = None,
    kk_path: Optional[str] = None,
    output_path: str = "data/train_final.csv",
    max_per_class: Optional[int] = None,
    random_state: int = 42,
    no_dedup: bool = False,
    dedup_method: str = "doi_title_text",
) -> None:
    en_df = load_and_prepare(Path(en_path), "en")
    if en_df is None:
        logger.error("Ағылшын датасеті жоқ")
        return

    base_columns = [c for c in en_df.columns if not c.endswith("_ru") and not c.endswith("_kk")]

    dfs = []
    en_part = en_df[base_columns].copy()
    en_part["language"] = "en"
    dfs.append(en_part)

    if ru_path:
        ru_df = load_and_prepare(Path(ru_path), "ru", en_reference=en_df)
        if ru_df is not None:
            ru_part = ru_df[base_columns].copy()
            ru_part["language"] = "ru"
            dfs.append(ru_part)
    elif "text_ru" in en_df.columns:
        ru_part = en_df[base_columns].copy()
        ru_part["text"] = en_df["text_ru"]
        if "title_ru" in en_df.columns:
            ru_part["title"] = en_df["title_ru"]
        if "abstract_ru" in en_df.columns:
            ru_part["abstract"] = en_df["abstract_ru"]
        ru_part["language"] = "ru"
        ru_part = ru_part.dropna(subset=["text"])
        dfs.append(ru_part)

    if kk_path:
        kk_df = load_and_prepare(Path(kk_path), "kk", en_reference=en_df)
        if kk_df is not None:
            kk_part = kk_df[base_columns].copy()
            kk_part["language"] = "kk"
            dfs.append(kk_part)
    elif "text_kk" in en_df.columns:
        kk_part = en_df[base_columns].copy()
        kk_part["text"] = en_df["text_kk"]
        if "title_kk" in en_df.columns:
            kk_part["title"] = en_df["title_kk"]
        if "abstract_kk" in en_df.columns:
            kk_part["abstract"] = en_df["abstract_kk"]
        kk_part["language"] = "kk"
        kk_part = kk_part.dropna(subset=["text"])
        dfs.append(kk_part)

    merged = pd.concat(dfs, ignore_index=True)

    if not no_dedup:
        merged = deduplicate_multilingual(merged, method=dedup_method)

    if max_per_class is not None:
        logger.info(f"Теңгерім: әр класқа максимум {max_per_class} үлгі")
        balanced = []
        for label, group in merged.groupby("label"):
            if len(group) > max_per_class:
                group = group.sample(n=max_per_class, random_state=random_state)
            balanced.append(group)
        merged = pd.concat(balanced, ignore_index=True)
        merged = merged.sample(frac=1, random_state=random_state).reset_index(drop=True)

    logger.info("=" * 60)
    logger.info("ҚОРЫТЫНДЫ СТАТИСТИКА")
    logger.info(f"Барлығы: {len(merged)} мақала")
    logger.info("Тілдер бойынша:")
    logger.info(merged["language"].value_counts().to_string())
    logger.info("Кластар бойынша:")
    logger.info(merged["label"].value_counts().to_string())
    logger.info("=" * 60)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output, index=False, encoding="utf-8-sig")
    logger.info(f"Сақталды: {output}")

# ============================================================================
# CLI
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="Көптілді датасеттерді біріктіру (long формат)")
    parser.add_argument("--en", required=True, help="Ағылшын CSV (немесе wide формат)")
    parser.add_argument("--ru", default=None, help="Орыс CSV файлы (text_ru, т.б.)")
    parser.add_argument("--kk", default=None, help="Қазақ CSV файлы (text_kk, т.б.)")
    parser.add_argument("--output", default="data/train_final.csv", help="Шығыс файлы (long формат)")
    parser.add_argument("--max-per-class", type=int, default=None, help="Класс бойынша максимум үлгі саны")
    parser.add_argument("--random-state", type=int, default=42, help="Кездейсоқтық тұқымы")
    parser.add_argument("--no-dedup", action="store_true", help="Дедупликацияны өшіру")
    parser.add_argument("--dedup-method", default="doi_title_text",
                        choices=["doi", "title", "text", "doi_title", "doi_title_text"],
                        help="Дедупликация әдісі")
    args = parser.parse_args()

    try:
        merge_datasets(
            en_path=args.en,
            ru_path=args.ru,
            kk_path=args.kk,
            output_path=args.output,
            max_per_class=args.max_per_class,
            random_state=args.random_state,
            no_dedup=args.no_dedup,
            dedup_method=args.dedup_method,
        )
    except Exception as e:
        logger.exception("Қате орын алды")
        sys.exit(1)

if __name__ == "__main__":
    main()