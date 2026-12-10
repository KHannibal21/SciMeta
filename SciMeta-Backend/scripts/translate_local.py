#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — жергілікті аудару (NLLB-200, GPU batch).
==================================================
Google банынан кейінгі негізгі жол. Интернет қажет емес (тексеру кезінде
модель бір рет жүктеледі), rate-limit жоқ, batch генерация → жылдам.

Шығыс форматы translate_dataset.py-мен БІРДЕЙ → merge өзгеріссіз жұмыс істейді.

Қолдану:
    python scripts/translate_local.py --input data/arxiv_dataset.csv --dry-run
    python scripts/translate_local.py --input data/arxiv_dataset.csv --limit 100
    python scripts/translate_local.py --input data/arxiv_dataset.csv --per-label 600
    python scripts/translate_local.py --input data/arxiv_dataset.csv --per-label 600 --resume
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from translate_dataset import (  # noqa: E402
    DATA_DIR, LatexGuard, OutputWriter, ProgressStore, TextChunker,
    _build_fieldnames, _iter_rows, _read_header, _row_key, _script_ok,
    _worst_status,
)

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

try:
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
except ImportError as exc:
    print(f"❌ torch/transformers қажет: {exc}")
    sys.exit(1)

logger = logging.getLogger("translate_local")

NLLB_CODES = {"en": "eng_Latn", "ru": "rus_Cyrl", "kk": "kaz_Cyrl"}
DEFAULT_MODEL = "facebook/nllb-200-distilled-600M"


# ============================================================================
# МОДЕЛЬ
# ============================================================================
class LocalTranslator:
    """NLLB batch-аудармашы. fp16 жүктеу кезінде → GPU-ға fp32 көшірілмейді."""

    def __init__(self, model_name: str, device: str, batch_size: int,
                 max_new_tokens: int, max_input_tokens: int) -> None:
        self.batch_size = max(1, batch_size)
        self.max_new_tokens = max_new_tokens
        self.max_input_tokens = max_input_tokens

        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device

        if device == "cpu":
            logger.warning("⚠️ CPU режимі — өте баяу (~20 tok/s). CUDA орнатыңыз!")
        else:
            torch.cuda.empty_cache()
            try:
                free, total = torch.cuda.mem_get_info()
                logger.info("🎮 VRAM: бос %.2f GB / %.2f GB",
                            free / 1024**3, total / 1024**3)
            except Exception:  # noqa: BLE001
                pass

        want_half = device == "cuda"
        logger.info("📥 Модель жүктелуде: %s (%s, %s)",
                    model_name, device, "fp16" if want_half else "fp32")
        started = time.perf_counter()

        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.tokenizer.src_lang = NLLB_CODES["en"]

        # ── НЕГІЗГІ ТҮЗЕТУ ──
        # dtype берілсе салмақтар бірден fp16 болып жүктеледі,
        # GPU-ға fp32 көшірме түспейді → .half() қажет емес.
        load_kwargs: Dict[str, Any] = {"low_cpu_mem_usage": True}
        if want_half:
            load_kwargs["dtype"] = torch.float16
        try:
            model = AutoModelForSeq2SeqLM.from_pretrained(model_name, **load_kwargs)
        except TypeError:
            # transformers < 5: dtype → torch_dtype
            load_kwargs.pop("dtype", None)
            if want_half:
                load_kwargs["torch_dtype"] = torch.float16
            try:
                model = AutoModelForSeq2SeqLM.from_pretrained(model_name, **load_kwargs)
            except TypeError:
                load_kwargs.pop("torch_dtype", None)
                model = AutoModelForSeq2SeqLM.from_pretrained(model_name)
                if want_half:
                    model = model.half()   # соңғы шара, VRAM көп қажет

        self.model = model.to(device).eval()

        if want_half:
            actual = next(self.model.parameters()).dtype
            if actual != torch.float16:
                logger.warning("⚠️ fp16 қолданылмады (%s) — VRAM көп қажет болуы мүмкін", actual)
            try:
                used = torch.cuda.memory_allocated() / 1024**3
                logger.info("💾 Модель VRAM: %.2f GB", used)
            except Exception:  # noqa: BLE001
                pass

        self._bos_cache: Dict[str, int] = {}
        logger.info("✅ Модель дайын (%.1f с)", time.perf_counter() - started)

    def _bos(self, lang: str) -> int:
        code = NLLB_CODES[lang]
        if code not in self._bos_cache:
            tid = self.tokenizer.convert_tokens_to_ids(code)
            if tid is None or tid == self.tokenizer.unk_token_id:
                raise ValueError(f"Модель {code} тілін қолдамайды")
            self._bos_cache[code] = int(tid)
        return self._bos_cache[code]

    def _generate(self, texts: Sequence[str], bos: int) -> List[str]:
        enc = self.tokenizer(
            list(texts), return_tensors="pt", padding=True,
            truncation=True, max_length=self.max_input_tokens,
        )
        enc = {k: v.to(self.device) for k, v in enc.items()}
        with torch.inference_mode():
            generated = self.model.generate(
                **enc,
                forced_bos_token_id=bos,
                max_new_tokens=self.max_new_tokens,
                max_length=None,          # warning-ды өшіреді
                num_beams=1,
                do_sample=False,
            )
        return [t.strip() for t in
                self.tokenizer.batch_decode(generated, skip_special_tokens=True)]

    def translate_many(self, texts: Sequence[str], lang: str,
                       on_done: Optional[Any] = None) -> List[Optional[str]]:
        """Бір тілге көп мәтін. on_done(n) — әр GPU batch сайын шақырылады."""
        if not texts:
            return []
        bos = self._bos(lang)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out: List[Optional[str]] = [None] * len(texts)

        for start in range(0, len(order), self.batch_size):
            idx = order[start:start + self.batch_size]
            try:
                decoded = self._generate([texts[i] for i in idx], bos)
                for i, text in zip(idx, decoded):
                    out[i] = text
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                half = max(1, len(idx) // 2)
                logger.warning("⚠️ OOM — batch %d → %d", len(idx), half)
                for sub_start in range(0, len(idx), half):
                    sub = idx[sub_start:sub_start + half]
                    try:
                        decoded = self._generate([texts[i] for i in sub], bos)
                        for i, text in zip(sub, decoded):
                            out[i] = text
                    except torch.cuda.OutOfMemoryError:
                        torch.cuda.empty_cache()
                        logger.error("❌ OOM тіпті batch=%d кезінде", len(sub))
                    except Exception as exc:  # noqa: BLE001
                        logger.error("❌ Batch қатесі: %s", exc)
            except Exception as exc:  # noqa: BLE001
                logger.error("❌ Batch қатесі: %s", exc)
            finally:
                if on_done is not None:
                    on_done(len(idx))

        return out


# ============================================================================
# ТАҢДАУ
# ============================================================================
def select_keys(input_path: Path, per_label: Optional[int],
                sample: Optional[int], seed: int) -> Optional[Set[str]]:
    if per_label:
        buckets: Dict[str, List[str]] = {}
        for index, row in enumerate(_iter_rows(input_path)):
            label = (row.get("label") or "").strip()
            if label:
                buckets.setdefault(label, []).append(_row_key(row, index))
        rng = random.Random(seed)
        chosen: Set[str] = set()
        for label in sorted(buckets):
            keys = buckets[label]
            take = min(per_label, len(keys))
            picked = keys if take >= len(keys) else rng.sample(keys, take)
            chosen.update(picked)
            logger.info("   %s=%d/%d", label, take, len(keys))
        logger.info("🎲 Стратифицированная: %d жол", len(chosen))
        return chosen

    if sample:
        keys = [_row_key(r, i) for i, r in enumerate(_iter_rows(input_path))]
        rng = random.Random(seed)
        chosen = set(keys if sample >= len(keys) else rng.sample(keys, sample))
        logger.info("🎲 Sample: %d жол", len(chosen))
        return chosen

    return None


def load_done_ok(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    done: Set[str] = set()
    for index, row in enumerate(_iter_rows(path)):
        if (row.get("translation_status") or "").strip() == "ok":
            done.add(_row_key(row, index))
    return done


# ============================================================================
# НЕГІЗГІ ПРОЦЕС
# ============================================================================
def run_language(
    translator: LocalTranslator,
    input_path: Path,
    header: List[str],
    lang: str,
    fields: List[str],
    derive_text: bool,
    output_dir: Path,
    keys: Optional[Set[str]],
    *,
    limit: Optional[int],
    resume: bool,
    overwrite: bool,
    row_batch: int,
    max_chars: int,
    shutdown: "ShutdownFlag",
) -> Dict[str, Any]:
    started = time.perf_counter()
    output_path = output_dir / f"{input_path.stem}_{lang}.csv"
    fieldnames, base_fields = _build_fieldnames(header, lang, fields, derive_text)

    done_ok: Set[str] = set()
    if resume and not overwrite:
        done_ok = load_done_ok(output_path)
        logger.info("📂 Бар шығыс: ok=%d", len(done_ok))

    append_mode = resume and not overwrite
    writer = OutputWriter(output_path, fieldnames, append=append_mode)
    store = ProgressStore(input_path.stem, lang)
    chunker = TextChunker(max_chars)

    pending: List[Tuple[str, Dict[str, str]]] = []
    for index, row in enumerate(_iter_rows(input_path)):
        key = _row_key(row, index)
        if keys is not None and key not in keys:
            continue
        if append_mode and key in done_ok:
            continue
        pending.append((key, row))
        if limit and len(pending) >= limit:
            break

    logger.info("📋 [%s] Жоспар: %d жол", lang, len(pending))
    if not pending:
        writer.close()
        return {"rows": 0, "skipped": len(done_ok)}

    stats = {"ok": 0, "partial": 0, "fallback": 0, "chunks": 0, "math_missing": 0}
    seen: Set[str] = set(done_ok)
    processed = 0
    bar = tqdm(total=len(pending), desc=f"local[{lang}]", unit="row") if tqdm else None

    for batch_start in range(0, len(pending), row_batch):
        if shutdown.stop:
            break
        batch = pending[batch_start:batch_start + row_batch]

        # 1. Барлық чанктерді жинау
        items: List[str] = []
        layout: List[Tuple[int, str, int, int, List[str]]] = []
        for pos, (_key, row) in enumerate(batch):
            for field in fields:
                raw = (row.get(field) or "").strip()
                if not raw:
                    layout.append((pos, field, 0, 0, []))
                    continue
                masked, tokens = LatexGuard.mask(raw)
                # Көп сөйлемді мәтінді МІНДЕТТІ бөлу — әйтпесе NLLB
                # бірінші сөйлемнен кейін EOS қойып, қалғанын тастайды
                sentences = chunker.sentences(masked)
                chunks = sentences if len(sentences) > 1 else chunker.chunk(masked)
                offset = len(items)
                items.extend(chunks)
                layout.append((pos, field, offset, len(chunks), tokens))

        # 2. Бір тілге бір өтуде аудару
        stats["chunks"] += len(items)
        chunk_bar = tqdm(
            total=len(items), desc=f"  chunks[{lang}]", unit="ch",
            leave=False, mininterval=0.5,
        ) if tqdm else None
        translated = translator.translate_many(
            items, lang, on_done=chunk_bar.update if chunk_bar else None
        ) if items else []
        if chunk_bar is not None:
            chunk_bar.close()

        # 3. Қайта құрастыру
        rebuilt: Dict[Tuple[int, str], Tuple[str, str]] = {}
        for pos, field, offset, count, tokens in layout:
            raw = (batch[pos][1].get(field) or "").strip()
            if count == 0:
                rebuilt[(pos, field)] = ("", "skipped")
                continue
            masked, _ = LatexGuard.mask(raw)
            sentences = chunker.sentences(masked)
            source_chunks = sentences if len(sentences) > 1 else chunker.chunk(masked)
            parts: List[str] = []
            failed = 0
            for i in range(count):
                value = translated[offset + i] if offset + i < len(translated) else None
                if value and _script_ok(value, lang):
                    parts.append(value)
                else:
                    parts.append(source_chunks[i] if i < len(source_chunks) else "")
                    failed += 1
            merged, missing = LatexGuard.unmask(" ".join(parts), tokens)
            stats["math_missing"] += missing
            if count == 0:
                status = "skipped"
            elif failed == count:
                merged = raw
                status = "fallback"
            elif failed or missing:
                status = "partial"
            else:
                status = "ok"
            rebuilt[(pos, field)] = (merged, status)

        # 4. Жолдарды жазу
        out_rows: List[Dict[str, Any]] = []
        for pos, (key, row) in enumerate(batch):
            out: Dict[str, Any] = {c: row.get(c, "") for c in base_fields}
            statuses: List[str] = []
            for field in fields:
                text, status = rebuilt.get((pos, field), (row.get(field, ""), "fallback"))
                out[f"{field}_{lang}"] = text
                out[f"{field}_{lang}_status"] = status
                statuses.append(status)

            if derive_text:
                t_text, t_st = rebuilt.get((pos, "title"), ("", "skipped"))
                a_text, a_st = rebuilt.get((pos, "abstract"), ("", "skipped"))
                parts = [p for p in (t_text.strip(), a_text.strip()) if p]
                out[f"text_{lang}"] = " ".join(parts) if parts else row.get("text", "")
                out[f"text_{lang}_status"] = _worst_status([t_st, a_st])
                statuses.append(out[f"text_{lang}_status"])

            row_status = _worst_status(statuses)
            out["translation_lang"] = lang
            out["translation_backend"] = "nllb_local"
            out["translation_status"] = row_status
            stats[row_status] = stats.get(row_status, 0) + 1
            out_rows.append(out)
            seen.add(key)
            processed += 1

        writer.write(out_rows)
        store.save(seen, stats)
        if bar:
            bar.update(len(out_rows))

        if batch_start == 0:
            elapsed = time.perf_counter() - started
            per_row = elapsed / max(1, processed)
            logger.info("⏱️ %.2f с/жол → қалғаны ~%.0f мин",
                        per_row, per_row * (len(pending) - processed) / 60)

    if bar:
        bar.close()
    writer.close()
    store.save(seen, stats)

    elapsed = time.perf_counter() - started
    result = {
        "output": str(output_path),
        "rows_written": writer.rows_written,
        "processed": processed,
        "status": {k: stats[k] for k in ("ok", "partial", "fallback")},
        "chunks": stats["chunks"],
        "elapsed_seconds": round(elapsed, 1),
        "sec_per_row": round(elapsed / max(1, processed), 2),
        "interrupted": shutdown.stop,
    }
    logger.info("✅ [%s] %d жол, %.1f мин, статус: %s",
                lang, writer.rows_written, elapsed / 60, result["status"])
    return result


class ShutdownFlag:
    def __init__(self) -> None:
        self.stop = False

    def handler(self, signum: int, frame: Any) -> None:
        if not self.stop:
            logger.warning("⚠️ SIGINT — ағымдағы батч аяқталып тоқтайды")
            self.stop = True
        else:
            logger.error("❌ Мәжбүрлі шығу")
            sys.exit(130)


# ============================================================================
# CLI
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta жергілікті аудару (NLLB, GPU batch)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", default=str(DATA_DIR / "translated"))
    parser.add_argument("--languages", nargs="+", default=["ru", "kk"])
    parser.add_argument("--fields", nargs="+", default=["title", "abstract"])
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--row-batch", type=int, default=256)
    parser.add_argument("--max-chars", type=int, default=1000)
    parser.add_argument("--max-input-tokens", type=int, default=512)
    parser.add_argument("--max-new-tokens", type=int, default=400)
    parser.add_argument("--per-label", type=int, default=None)
    parser.add_argument("--sample", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-derive-text", action="store_true")
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-cpu", action="store_true", help="CPU-да жұмыс істеуге саналы рұқсат (өте баяу)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(
                BASE_DIR / "logs" / f"translate_local_{datetime.now():%Y%m%d_%H%M%S}.log",
                encoding="utf-8",
            ),
        ],
    )

    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = (BASE_DIR / input_path).resolve()
    if not input_path.exists():
        logger.error("❌ Кіріс табылмады: %s", input_path)
        return 1

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = (BASE_DIR / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    header = _read_header(input_path)
    if not header:
        logger.error("❌ CSV тақырыбы жоқ")
        return 1
    missing = [f for f in args.fields if f not in header]
    if missing:
        logger.error("❌ Бағандар жоқ: %s", missing)
        return 1

    unsupported = [l for l in args.languages if l not in NLLB_CODES]
    if unsupported:
        logger.error("❌ Қолдау көрсетілмейтін тілдер: %s", unsupported)
        return 1

    keys = select_keys(input_path, args.per_label, args.sample, args.seed)
    derive_text = (not args.no_derive_text) and "text" not in args.fields

    if args.dry_run:
        total = 0
        for index, row in enumerate(_iter_rows(input_path)):
            key = _row_key(row, index)
            if keys is not None and key not in keys:
                continue
            total += 1
            if args.limit and total >= args.limit:
                break
        logger.info("🔍 Dry run: %d жол × %d өріс × %d тіл = %d аударма",
                    total, len(args.fields), len(args.languages),
                    total * len(args.fields) * len(args.languages))
        logger.info("   Модель: %s, device=%s, batch=%d",
                    args.model, args.device, args.batch_size)
        return 0

    shutdown = ShutdownFlag()
    signal.signal(signal.SIGINT, shutdown.handler)

    if args.device != "cpu" and not torch.cuda.is_available() and not args.allow_cpu:
        logger.error("❌ CUDA қолжетімсіз — CPU-да 1.3B ~30 с/жол → 120+ сағат.")
        logger.error("   Тексеру: python -c \"import torch; print(torch.__version__, torch.cuda.is_available())\"")
        logger.error("   Орнату: pip install torch --index-url https://download.pytorch.org/whl/cu126")
        logger.error("   Саналы түрде CPU қаласаң: --allow-cpu")
        return 1

    translator = LocalTranslator(
        args.model, args.device, args.batch_size,
        args.max_new_tokens, args.max_input_tokens,
    )

    summary: Dict[str, Any] = {
        "input": str(input_path), "model": args.model,
        "backend": "nllb_local", "languages": {},
    }
    for lang in args.languages:
        if shutdown.stop:
            break
        logger.info("=" * 76)
        logger.info("🌍 %s (%s)", lang.upper(), NLLB_CODES[lang])
        logger.info("=" * 76)
        summary["languages"][lang] = run_language(
            translator, input_path, header, lang, args.fields, derive_text,
            output_dir, keys,
            limit=args.limit, resume=args.resume, overwrite=args.overwrite,
            row_batch=args.row_batch, max_chars=args.max_chars, shutdown=shutdown,
        )

    manifest = output_dir / f"{input_path.stem}_local.manifest.json"
    payload = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        **summary,
    }
    if manifest.exists():
        try:
            old = json.loads(manifest.read_text(encoding="utf-8"))
            for lang, info in old.get("languages", {}).items():
                payload["languages"].setdefault(lang, info)
        except (OSError, json.JSONDecodeError):
            pass
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("📋 Манифест: %s", manifest)

    print("\n" + "=" * 76)
    for lang, info in summary["languages"].items():
        print(f"  {lang}: {info.get('rows_written', 0)} жол, "
              f"{info.get('elapsed_seconds', 0) / 60:.1f} мин, {info.get('status')}")
    print("=" * 76)
    return 0


if __name__ == "__main__":
    sys.exit(main())