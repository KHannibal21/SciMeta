#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Ағылшын датасетіне орыс және қазақ аудармаларын қосу (wide формат).
Бір мақала = бір жол.
Барлық бастапқы бағандар сақталады, аудармалар text_ru, title_ru, abstract_ru,
text_kk, title_kk, abstract_kk колонкаларына қосылады.
Жетіспейтін метадеректер ағылшын нұсқасынан толтырылады.
"""

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional

import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("merge_wide")

def load_translations(path: str, lang: str) -> Optional[pd.DataFrame]:
    """Аударма файлын жүктейді. Тек source_id (немесе title_hash) және _xx бағандарын қалдырады."""
    p = Path(path)
    if not p.exists():
        logger.warning(f"Файл табылмады: {path}")
        return None

    df = pd.read_csv(p, encoding="utf-8-sig")

    key_col = None
    if "source_id" in df.columns:
        key_col = "source_id"
    elif "title_hash" in df.columns:
        key_col = "title_hash"
    else:
        logger.error(f"{lang}: байланыстыру үшін source_id немесе title_hash жоқ")
        return None

    trans_cols = [c for c in df.columns if c.endswith(f"_{lang}")]
    if not trans_cols:
        logger.warning(f"{lang}: _{lang} бағандары табылмады")
        return None

    df = df[[key_col] + trans_cols]
    df = df.dropna(subset=[key_col])
    df = df.drop_duplicates(subset=[key_col], keep="first")
    logger.info(f"{lang}: {len(df)} аударма жолы жүктелді")
    return df

def merge_wide(
    en_path: str,
    ru_path: Optional[str] = None,
    kk_path: Optional[str] = None,
    output_path: str = "data/arxiv_multilingual_wide.csv",
) -> None:
    """Ағылшын файлына орыс және қазақ аудармаларын left join арқылы қосады."""
    logger.info(f"📂 Ағылшын датасеті: {en_path}")
    en = pd.read_csv(en_path, encoding="utf-8-sig")
    initial_rows = len(en)
    logger.info(f"   Бастапқы жолдар: {initial_rows}")

    key_col = None
    if "source_id" in en.columns:
        key_col = "source_id"
    elif "title_hash" in en.columns:
        key_col = "title_hash"
    else:
        logger.error("❌ Негізгі файлда source_id немесе title_hash жоқ!")
        return
    logger.info(f"   Байланыстыру кілті: {key_col}")

    if ru_path:
        ru = load_translations(ru_path, "ru")
        if ru is not None and key_col in ru.columns:
            en = en.merge(ru, on=key_col, how="left")
            logger.info("✅ Орыс аудармалары қосылды")
        else:
            logger.warning("⚠️ Орыс аудармалары қосылмады")

    if kk_path:
        kk = load_translations(kk_path, "kk")
        if kk is not None and key_col in kk.columns:
            en = en.merge(kk, on=key_col, how="left")
            logger.info("✅ Қазақ аудармалары қосылды")
        else:
            logger.warning("⚠️ Қазақ аудармалары қосылмады")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    en.to_csv(output, index=False, encoding="utf-8-sig")
    logger.info("=" * 60)
    logger.info(f"💾 Сақталды: {output}")
    logger.info(f"   Жолдар: {len(en)} (өзгеріссіз)")
    logger.info(f"   Бағандар: {list(en.columns)}")
    logger.info("=" * 60)

def main():
    parser = argparse.ArgumentParser(description="Wide форматта көптілді датасетті біріктіру")
    parser.add_argument("--en", required=True, help="Ағылшын CSV файлы")
    parser.add_argument("--ru", default=None, help="Орыс CSV файлы (text_ru, title_ru, abstract_ru)")
    parser.add_argument("--kk", default=None, help="Қазақ CSV файлы (text_kk, title_kk, abstract_kk)")
    parser.add_argument("--output", default="data/arxiv_multilingual_wide.csv", help="Шығыс файлы")
    args = parser.parse_args()

    try:
        merge_wide(
            en_path=args.en,
            ru_path=args.ru,
            kk_path=args.kk,
            output_path=args.output,
        )
    except Exception as e:
        logger.exception("Қате орын алды")
        sys.exit(1)

if __name__ == "__main__":
    main()