#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — multilingual-e5 дообучение (MNRL).
============================================
Параллель корпус: бір мақаланың en/ru/kk нұсқалары = позитив жұп,
батч ішіндегі басқалары = негативтер (MultipleNegativesRankingLoss).

Мақсат: қазақша сұраныс орысша мақаланы СЕМАНТИКА бойынша табатын болуы.

Қолдану:
    python scripts/train_embedder.py --data data/train_final_wide.csv --dry-run
    python scripts/train_embedder.py --data data/train_final_wide.csv
    python scripts/train_embedder.py --data data/train_final_wide.csv --epochs 3 --batch-size 48
"""

from __future__ import annotations

import argparse
import gc
import inspect
import json
import logging
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("WANDB_DISABLED", "true")

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
from app import env as _env  # noqa: F401

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_OUTPUT = BASE_DIR / "models" / "embedder"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"train_embedder_{datetime.now():%Y%m%d_%H%M%S}.log",
            encoding="utf-8"),
    ],
)
logger = logging.getLogger("train_embedder")

_MISSING: List[str] = []


def _require(module: str) -> Any:
    try:
        return __import__(module, fromlist=["*"])
    except Exception as exc:  # noqa: BLE001
        _MISSING.append(f"{module} ({exc.__class__.__name__}: {exc})")
        return None

def _require_first(*modules: str) -> Any:
    """Жаңа жолдан, болмаса ескісінен жүктейді (deprecation болдырмау)."""
    for module in modules:
        try:
            return __import__(module, fromlist=["*"])
        except Exception:  # noqa: BLE001
            continue
    _MISSING.append(f"{modules[0]} (модуль табылмады)")
    return None

np = _require("numpy")
pd = _require("pandas")
torch = _require("torch")
_st = _require("sentence_transformers")
_st_losses = _require_first(
    "sentence_transformers.sentence_transformer.losses",
    "sentence_transformers.losses",
)
_st_eval = _require_first(
    "sentence_transformers.sentence_transformer.evaluation",
    "sentence_transformers.evaluation",
)
_ds = _require("datasets")

SentenceTransformer = getattr(_st, "SentenceTransformer", None)
losses = _st_losses
evaluation = _st_eval

_st_args = _require_first(
    "sentence_transformers.sentence_transformer.training_args",
    "sentence_transformers.training_args",
)
_st_trainer = _require_first(
    "sentence_transformers.sentence_transformer.trainer",
    "sentence_transformers.trainer",
)
SentenceTransformerTrainingArguments = getattr(_st_args, "SentenceTransformerTrainingArguments", None)
BatchSamplers = getattr(_st_args, "BatchSamplers", None)
SentenceTransformerTrainer = getattr(_st_trainer, "SentenceTransformerTrainer", None)

LANGS = ("en", "ru", "kk")
DEFAULT_MODEL = "intfloat/multilingual-e5-small"


def _check_deps() -> None:
    if _MISSING:
        logger.error("❌ Жетіспейтін тәуелділіктер:")
        for item in _MISSING:
            logger.error("   • %s", item)
        logger.error("Орнату: pip install sentence-transformers datasets pandas torch")
        raise SystemExit(1)


# ============================================================================
# ДЕРЕКТЕР
# ============================================================================
def detect_columns(df: Any) -> Dict[str, str]:
    """
    Wide-формат: ағылшын 'text' (суффикссіз), ru/kk — 'text_ru'/'text_kk'.
    Long-форматта 'text_en' болуы мүмкін — екі нұсқа да қолдау көрсетіледі.
    """
    candidates = {
        "en": ("text_en", "en_text", "text", "en"),
        "ru": ("text_ru", "ru_text", "ru"),
        "kk": ("text_kk", "kk_text", "kk"),
    }
    found: Dict[str, str] = {}
    for lang, names in candidates.items():
        for candidate in names:
            if candidate in df.columns:
                found[lang] = candidate
                break
    return found


def load_parallel(csv_path: Path, min_length: int, max_chars: int) -> Tuple[Any, Dict[str, str]]:
    if not csv_path.exists():
        raise FileNotFoundError(f"Датасет табылмады: {csv_path}")
    df = pd.read_csv(csv_path, encoding="utf-8-sig", on_bad_lines="skip")
    logger.info("📂 %s: %d жол, %d баған", csv_path.name, len(df), len(df.columns))

    cols = detect_columns(df)
    missing = [l for l in LANGS if l not in cols]
    if missing:
        raise ValueError(
            f"Тіл бағандары табылмады: {missing}. Қолжетімді: {list(df.columns)}"
        )
    logger.info("   Бағандар: %s", cols)

    key = "source_id" if "source_id" in df.columns else None
    if key is None:
        df["source_id"] = [f"row_{i}" for i in range(len(df))]
        key = "source_id"

    for lang in LANGS:
        df[cols[lang]] = df[cols[lang]].fillna("").astype(str).str.strip()

    mask = True
    for lang in LANGS:
        mask = mask & (df[cols[lang]].str.len() >= min_length)
    df = df[mask].copy()
    df = df.drop_duplicates(subset=[key], keep="first").reset_index(drop=True)

    for lang in LANGS:
        df[cols[lang]] = df[cols[lang]].str.slice(0, max_chars)

    logger.info("✅ Толық параллель: %d мақала", len(df))
    if len(df) < 100:
        raise ValueError("Тым аз параллель жол (<100)")
    return df, cols


def build_pairs(df: Any, cols: Dict[str, str], anchor_prefix: str,
                positive_prefix: str, seed: int) -> Tuple[List[Dict[str, str]], List[int]]:
    """Әр мақаладан 6 бағытталған жұп: en→ru, ru→en, en→kk, kk→en, ru→kk, kk→ru."""
    rng = random.Random(seed)
    pairs: List[Dict[str, str]] = []
    owners: List[int] = []
    for idx, row in df.iterrows():
        for a in LANGS:
            for b in LANGS:
                if a == b:
                    continue
                pairs.append({
                    "anchor": anchor_prefix + row[cols[a]],
                    "positive": positive_prefix + row[cols[b]],
                })
                owners.append(int(idx))
    order = list(range(len(pairs)))
    rng.shuffle(order)
    return [pairs[i] for i in order], [owners[i] for i in order]


def make_evaluator(df: Any, cols: Dict[str, str], anchor_prefix: str,
                   positive_prefix: str, name: str, query_lang: str,
                   corpus_langs: Tuple[str, ...],
                   distractors: Any = None) -> Any:
    """
    Кросс-лингва іздеу. distractors — басқа мақалалардың мәтіндері,
    олар корпусқа қосылады, бірақ relevant ЕМЕС → тапсырма қиындайды.
    """
    queries: Dict[str, str] = {}
    corpus: Dict[str, str] = {}
    relevant: Dict[str, set] = {}

    for idx, row in df.iterrows():
        qid = f"q{idx}"
        queries[qid] = anchor_prefix + row[cols[query_lang]]
        hits = set()
        for lang in corpus_langs:
            cid = f"{lang}_{idx}"
            corpus[cid] = positive_prefix + row[cols[lang]]
            hits.add(cid)
        relevant[qid] = hits

    if distractors is not None:
        for idx, row in distractors.iterrows():
            for lang in corpus_langs:
                corpus[f"d_{lang}_{idx}"] = positive_prefix + row[cols[lang]]

    return evaluation.InformationRetrievalEvaluator(
        queries=queries, corpus=corpus, relevant_docs=relevant,
        name=name, show_progress_bar=False, batch_size=32,
    )

def _score(evaluator: Any, model: Any) -> Tuple[float, Dict[str, float]]:
    """ST 6.x қайтарады dict, ескісі float — екеуі де қолдау көрсетіледі."""
    raw = evaluator(model)
    if isinstance(raw, dict):
        flat = {k: float(v) for k, v in raw.items()
                if isinstance(v, (int, float))}
        for key in ("cos_ndcg@10", "cosine_ndcg@10", "ndcg@10",
                    "cos_mrr@10", "mrr@10", "cos_map@100", "map@100"):
            if key in flat:
                return flat[key], flat
        for key, value in flat.items():
            if "ndcg" in key.lower():
                return value, flat
        return (next(iter(flat.values())) if flat else 0.0), flat
    return float(raw), {}

# ============================================================================
# НЕГІЗГІ
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta multilingual-e5 MNRL дообучение",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--data", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--warmup-ratio", type=float, default=0.1)
    parser.add_argument("--max-seq-length", type=int, default=256)
    parser.add_argument("--max-chars", type=int, default=1800)
    parser.add_argument("--min-length", type=int, default=80)
    parser.add_argument("--val-fraction", type=float, default=0.1)
    parser.add_argument("--anchor-prefix", default="query: ")
    parser.add_argument("--positive-prefix", default="passage: ")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--eval-only", action="store_true",
                        help="Тек бағалау, оқыту жоқ")
    parser.add_argument("--hard-eval", action="store_true",
                        help="Корпусқа train мақалаларын дистрактор ретінде қосу")
    parser.add_argument("--distractors", type=int, default=4000)
    args = parser.parse_args()

    _check_deps()
    started = time.perf_counter()

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    cuda = torch.cuda.is_available()
    if cuda:
        props = torch.cuda.get_device_properties(0)
        logger.info("🎮 %s (%.1f GB)", props.name, props.total_memory / 1024**3)
        torch.cuda.empty_cache()
    else:
        logger.warning("⚠️ CUDA жоқ — CPU өте баяу болады")

    csv_path = Path(args.data)
    if not csv_path.is_absolute():
        csv_path = (BASE_DIR / csv_path).resolve()
    df, cols = load_parallel(csv_path, args.min_length, args.max_chars)

    val_n = max(20, int(len(df) * args.val_fraction))
    val_df = df.iloc[:val_n].reset_index(drop=True)
    train_df = df.iloc[val_n:].reset_index(drop=True)
    logger.info("🚂 Train: %d мақала | 🧪 Val: %d", len(train_df), len(val_df))

    train_pairs, _ = build_pairs(train_df, cols, args.anchor_prefix,
                                 args.positive_prefix, args.seed)
    logger.info("🔗 Жұптар: %d (6 бағыт × мақала)", len(train_pairs))

    if args.dry_run:
        logger.info("🔍 Dry run:anchor=%.90s", train_pairs[0]["anchor"])
        logger.info("            positive=%.90s", train_pairs[0]["positive"])
        return 0

    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("📥 Модель: %s", args.model)
    model = SentenceTransformer(args.model, device="cuda" if cuda else "cpu")
    model.max_seq_length = args.max_seq_length

    train_dataset = _ds.Dataset.from_list(train_pairs)

    dist = None
    if args.hard_eval:
        dist = train_df.iloc[:max(0, args.distractors)]
        logger.info("🎯 Қиындетілген корпус: +%d мақала дистрактор", len(dist))

    evaluators = [
        make_evaluator(val_df, cols, args.anchor_prefix, args.positive_prefix,
                       "en2rukk", "en", ("ru", "kk"), dist),
        make_evaluator(val_df, cols, args.anchor_prefix, args.positive_prefix,
                       "kk2enru", "kk", ("en", "ru"), dist),
    ]

    logger.info("📐 Кросс-лингва сапасы: %s", args.model)
    baseline: Dict[str, float] = {}
    detail: Dict[str, Dict[str, float]] = {}
    for ev in evaluators:
        try:
            score, full = _score(ev, model)
            baseline[ev.name] = round(score, 4)
            detail[ev.name] = {k: round(v, 4) for k, v in full.items()}
            logger.info("   %-10s %.4f", ev.name, score)
        except Exception as exc:  # noqa: BLE001
            logger.warning("   %s бағалау сәтсіз: %s", ev.name, exc)

    if args.eval_only:
        logger.info("=" * 72)
        logger.info("🔍 Eval-only аяқталды: %.1f мин",
                    (time.perf_counter() - started) / 60)
        for name, metrics in detail.items():
            logger.info("   %s: %s", name, metrics)
        logger.info("=" * 72)
        return 0

    loss = losses.MultipleNegativesRankingLoss(model)

    kwargs: Dict[str, Any] = {
        "output_dir": str(out_dir / "checkpoints"),
        "num_train_epochs": args.epochs,
        "per_device_train_batch_size": args.batch_size,
        "per_device_eval_batch_size": args.batch_size,
        "learning_rate": args.lr,
        "warmup_ratio": args.warmup_ratio,
        "bf16": cuda and not args.fp16,
        "fp16": cuda and args.fp16,
        "logging_steps": 50,
        "eval_strategy": "steps",
        "eval_steps": 200,
        "save_strategy": "steps",
        "save_steps": 200,
        "save_total_limit": 2,
        "load_best_model_at_end": False,
        "report_to": [],
        "seed": args.seed,
        "dataloader_num_workers": 0,
    }
    params = inspect.signature(SentenceTransformerTrainingArguments.__init__).parameters
    if "evaluation_strategy" in params and "eval_strategy" not in params:
        kwargs["evaluation_strategy"] = kwargs.pop("eval_strategy")
    if BatchSamplers is not None and "batch_sampler" in params:
        # Бір мақала батчта екі рет кездеспеуі керек (жалған негатив)
        kwargs["batch_sampler"] = BatchSamplers.NO_DUPLICATES
    if "warmup_ratio" not in params and "warmup_steps" in params:
        steps = max(1, len(train_pairs) // args.batch_size * args.epochs)
        kwargs["warmup_steps"] = max(1, int(steps * args.warmup_ratio))
        kwargs.pop("warmup_ratio", None)

    supported = {k: v for k, v in kwargs.items() if k in params}
    dropped = sorted(set(kwargs) - set(supported))
    if dropped:
        logger.info("ℹ️ Қолдау көрсетілмейтін параметрлер: %s", dropped)
    train_args = SentenceTransformerTrainingArguments(**supported)

    trainer_kwargs: Dict[str, Any] = {
        "model": model, "args": train_args,
        "train_dataset": train_dataset, "loss": loss,
        "evaluator": evaluators[0],
    }
    tparams = inspect.signature(SentenceTransformerTrainer.__init__).parameters
    if "processing_class" in tparams:
        trainer_kwargs["processing_class"] = model.tokenizer
    trainer = SentenceTransformerTrainer(
        **{k: v for k, v in trainer_kwargs.items() if k in tparams}
    )

    logger.info("🎯 Дообучение басталды (%d қадам/эпоха)",
                len(train_pairs) // args.batch_size)
    trainer.train()

    logger.info("📊 Қорытынды кросс-лингва сапасы")
    final: Dict[str, float] = {}
    for ev in evaluators:
        try:
            score, _ = _score(ev, model)
            final[ev.name] = round(score, 4)
            delta = score - baseline.get(ev.name, 0.0)
            logger.info("   %-10s %.4f  (Δ %+.4f)", ev.name, score, delta)
        except Exception as exc:  # noqa: BLE001
            logger.warning("   %s сәтсіз: %s", ev.name, exc)

    model.save_pretrained(str(out_dir))
    logger.info("💾 Модель сақталды: %s", out_dir)

    payload = {
        "base_model": args.model,
        "output_dir": str(out_dir),
        "trained_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "train_articles": len(train_df),
        "val_articles": len(val_df),
        "train_pairs": len(train_pairs),
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.lr,
        "max_seq_length": args.max_seq_length,
        "anchor_prefix": args.anchor_prefix,
        "positive_prefix": args.positive_prefix,
        "loss": "MultipleNegativesRankingLoss",
        "baseline": baseline,
        "final": final,
        "training_seconds": round(time.perf_counter() - started, 1),
        "device": "cuda" if cuda else "cpu",
    }
    (out_dir / "embedder_metrics.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    logger.info("=" * 72)
    logger.info("✅ Аяқталды: %.1f мин", (time.perf_counter() - started) / 60)
    logger.info("   en→ru/kk: %.4f → %.4f",
                baseline.get("en2rukk", 0), final.get("en2rukk", 0))
    logger.info("   kk→en/ru: %.4f → %.4f",
                baseline.get("kk2enru", 0), final.get("kk2enru", 0))
    logger.info("⚠️  Backend осы модельді жүктеуі керек: %s", out_dir)
    logger.info("⚠️  Префикстер: anchor='%s', positive='%s'",
                args.anchor_prefix, args.positive_prefix)
    logger.info("=" * 72)

    if cuda:
        torch.cuda.empty_cache()
    gc.collect()
    return 0


if __name__ == "__main__":
    sys.exit(main())