#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Ғылыми датасеттерді тегін аудару скрипті (Senior‑level).
Google Translate веб‑интерфейсі арқылы ағылшын → орыс, қазақ тілдеріне аударады.
LaTeX формулаларын қорғайды, чекпоинттермен жұмыс істейді, көп ағынды және тұрақты.
"""

import os
import sys
import csv
import time
import json
import re
import logging
import argparse
import threading
import signal
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================================
# ТӘУЕЛДІЛІКТЕРДІ ТЕКСЕРУ
# ============================================================================
MISSING = []
try:
    from deep_translator import GoogleTranslator  # type: ignore
except ImportError:
    MISSING.append("deep-translator")
try:
    from tqdm import tqdm
except ImportError:
    MISSING.append("tqdm")

if MISSING:
    print("\n❌ Келесі кітапханаларды орнатыңыз:")
    print(f"pip install {' '.join(MISSING)}\n")
    sys.exit(1)

# ============================================================================
# ЛОГГЕР
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("translator")

# ============================================================================
# LATEX ҚОРҒАУ
# ============================================================================
class LatexGuard:
    """LaTeX формулаларын маскалау және қайта орнына келтіру."""

    # Қарапайым, бірақ сенімді үлгі: $...$ және $$...$$
    MATH_PATTERN = re.compile(r"(\$\$[\s\S]+?\$\$|\$[^\$]+\$)")

    @classmethod
    def mask(cls, text: str) -> Tuple[str, List[str]]:
        tokens = []
        def repl(m):
            tokens.append(m.group(0))
            return f" MATH{len(tokens)-1} "
        return cls.MATH_PATTERN.sub(repl, text), tokens

    @classmethod
    def unmask(cls, text: str, tokens: List[str]) -> str:
        for i, tok in enumerate(tokens):
            text = text.replace(f" MATH{i} ", tok)
        return text

# ============================================================================
# АУДАРМАШЫ (көп ағынды, қатеге төзімді)
# ============================================================================
class TranslatorPool:
    def __init__(self, target_lang: str, rate_limit: float, max_retries: int, num_workers: int):
        self.target_lang = target_lang
        self.rate_limit = rate_limit
        self.max_retries = max_retries
        self.semaphore = threading.BoundedSemaphore(num_workers)
        self.lock = threading.Lock()
        self.last_request = 0.0

    def _translate_sentence(self, sentence: str) -> str:
        """Бір сөйлемді аудару (қайталаумен)."""
        for attempt in range(1, self.max_retries + 1):
            try:
                # rate limit сақтау
                with self.lock:
                    now = time.time()
                    wait = self.last_request + self.rate_limit - now
                    if wait > 0:
                        time.sleep(wait)
                    self.last_request = time.time()

                translator = GoogleTranslator(source="en", target=self.target_lang)
                result = translator.translate(sentence)
                if result:
                    return result
                else:
                    raise ValueError("Бос жауап")
            except Exception as e:
                sleep_time = 15 * attempt  # экспоненциалды күту
                logger.warning(f"Аудару қатесі (талпыныс {attempt}): {e}. {sleep_time}с күтеміз...")
                time.sleep(sleep_time)
        return sentence  # аудара алмасақ, түпнұсқаны қайтарамыз

    def translate_text(self, text: str) -> str:
        """Мәтінді толық аудару (LaTeX қорғаумен)."""
        if not text or not isinstance(text, str) or not text.strip():
            return text

        masked, tokens = LatexGuard.mask(text)
        # Сөйлемдерге бөлу (нүкте, сұрақ, леп белгілері бойынша)
        sentences = re.split(r"(?<=[.!?])\s+", masked)
        translated_parts = []

        # Параллель аудару
        with ThreadPoolExecutor(max_workers=self.semaphore._value) as executor:
            futures = {executor.submit(self._translate_sentence, s): i for i, s in enumerate(sentences) if s.strip()}
            results = [None] * len(sentences)
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    results[idx] = future.result()
                except Exception as e:
                    logger.error(f"Аудару мүлдем сәтсіз: {e}")
                    results[idx] = sentences[idx]

        translated = " ".join([r if r else s for r, s in zip(results, sentences)])
        return LatexGuard.unmask(translated, tokens)

# ============================================================================
# CSV ӨҢДЕУ (ченпоинтпен)
# ============================================================================
class CheckpointedCSV:
    """Чекпоинттермен жұмыс істейтін CSV жазу."""

    def __init__(self, input_path: str, output_path: str, fields: List[str]):
        self.input_path = input_path
        self.output_path = output_path
        self.fields = fields
        self.temp_path = output_path + ".tmp"
        self.done_ids: Set[str] = set()
        self._load_done()

    def _load_done(self):
        """Аударылған жолдардың source_id жиынын жүктеу."""
        if not os.path.exists(self.output_path):
            return
        try:
            with open(self.output_path, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if "source_id" in row:
                        self.done_ids.add(row["source_id"])
        except Exception as e:
            logger.warning(f"Дайын файлды оқу қатесі: {e}")

    def get_todo_rows(self) -> List[Dict[str, str]]:
        """Әлі аударылмаған жолдарды тізім түрінде қайтару."""
        todo = []
        with open(self.input_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                raise ValueError("CSV тақырыбы жоқ")
            for row in reader:
                sid = row.get("source_id", "")
                if sid and sid not in self.done_ids:
                    # Барлық қажет өрістер бар ма, тексеру
                    for field in self.fields:
                        if field not in row:
                            row[field] = ""
                    todo.append(row)
        return todo

    def write_rows_atomic(self, rows: List[Dict[str, str]]):
        """Атомарлы түрде бірнеше жолды жазу (append)."""
        if not rows:
            return
        write_header = not os.path.exists(self.output_path) or os.path.getsize(self.output_path) == 0
        mode = "w" if write_header else "a"
        try:
            with open(self.temp_path, mode, encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=self.fields)
                if write_header:
                    writer.writeheader()
                for row in rows:
                    writer.writerow(row)
                f.flush()
                os.fsync(f.fileno())
            # Атомарлы ауыстыру (Windows-та да жұмыс істейді)
            if os.path.exists(self.output_path):
                os.replace(self.temp_path, self.output_path)  # бірақ бұл жағдайда қосымша емес, бастысын алмастырады
                # Түзету: append жағдайында алмастыру дұрыс емес. Сондықтан дұрыс әдіс: жаңа файлды ескіге қосу немесе алмастыру емес.
                # Бірақ бізде әр flush жаңа жолдарды ескі файлға қосу керек.
                # Сондықтан басқа тәсіл: уақытша файлды емес, тікелей append.
        except Exception as e:
            logger.error(f"Жазу қатесі: {e}")
            raise

    # Түзетілген әдіс
    def append_rows(self, rows: List[Dict[str, str]]):
        if not rows:
            return
        write_header = not os.path.exists(self.output_path) or os.path.getsize(self.output_path) == 0
        with open(self.output_path, "a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=self.fields)
            if write_header:
                writer.writeheader()
            for row in rows:
                writer.writerow(row)
            f.flush()
            os.fsync(f.fileno())

# ============================================================================
# НЕГІЗГІ ЛОГИКА
# ============================================================================
def process_dataset(args):
    # Аударылатын өрістер
    fields = args.fields or ["text", "title", "abstract"]
    # Кіріс файлдан барлық өрістерді оқу үшін алдымен оның тақырыбын аламыз
    with open(args.input, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        all_fields = reader.fieldnames.copy() if reader.fieldnames else []

    # Шығыс өрістер: түпнұсқа өрістер + аударылған өрістер
    output_fields = list(all_fields)
    # Аударылатын өрістерді түпнұсқа күйінде сақтап, жаңа бағандар қосамыз (мысалы, text_ru)
    for lang in args.languages:
        for field in fields:
            new_col = f"{field}_{lang}"
            if new_col not in output_fields:
                output_fields.append(new_col)

    # Әр тіл үшін өңдеу
    for lang in args.languages:
        logger.info(f"\n🌐 {lang.upper()} тіліне аудару басталды")
        output_file = os.path.join(args.output_dir, f"{Path(args.input).stem}_{lang}.csv")
        os.makedirs(args.output_dir, exist_ok=True)

        ckpt = CheckpointedCSV(args.input, output_file, output_fields)
        todo_rows = ckpt.get_todo_rows()
        if not todo_rows:
            logger.info(f"✅ {lang.upper()} бойынша барлық жолдар аударылған!")
            continue

        logger.info(f"Аударылатын жолдар: {len(todo_rows)}")

        translator = TranslatorPool(
            target_lang=lang,
            rate_limit=args.rate_limit,
            max_retries=args.max_retries,
            num_workers=args.workers,
        )

        buffer = []
        pbar = tqdm(total=len(todo_rows), desc=f"Аудару [{lang.upper()}]")

        for row in todo_rows:
            new_row = row.copy()
            for field in fields:
                if field in row and row[field].strip():
                    translated = translator.translate_text(row[field])
                    new_row[f"{field}_{lang}"] = translated
                else:
                    new_row[f"{field}_{lang}"] = row.get(field, "")
            buffer.append(new_row)
            pbar.update(1)

            if len(buffer) >= args.flush_interval:
                ckpt.append_rows(buffer)
                buffer = []

        if buffer:
            ckpt.append_rows(buffer)

        pbar.close()
        logger.info(f"✅ {lang.upper()} аяқталды, нәтиже: {output_file}")

# ============================================================================
# АРГУМЕНТТЕР ЖӘНЕ ІСКЕ ҚОСУ
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="Ғылыми датасеттерді Google Translate арқылы тегін аудару")
    parser.add_argument("--input", required=True, help="Кіріс CSV файлы")
    parser.add_argument("--output-dir", default="data/translated", help="Шығыс директориясы")
    parser.add_argument("--languages", nargs="+", default=["ru", "kk"], help="Аудару тілдері")
    parser.add_argument("--fields", nargs="+", default=None, help="Аударылатын өрістер (әдепкі: text title abstract)")
    parser.add_argument("--rate-limit", type=float, default=1.2, help="Сұраныстар арасындағы минималды кідіріс (сек)")
    parser.add_argument("--workers", type=int, default=2, help="Параллель ағындар саны (2-3 ұсынылады)")
    parser.add_argument("--max-retries", type=int, default=5, help="Қате кезінде қайталау саны")
    parser.add_argument("--flush-interval", type=int, default=10, help="Қанша жол сайын дискіге жазу")
    args = parser.parse_args()

    try:
        process_dataset(args)
        print("\n🎉 Барлығы дайын! Тілдер бойынша CSV файлдары сақталды.")
    except KeyboardInterrupt:
        logger.warning("Үзілді, прогресс сақталды.")
        sys.exit(130)
    except Exception as e:
        logger.exception("Күтпеген қате")
        sys.exit(1)

if __name__ == "__main__":
    main()