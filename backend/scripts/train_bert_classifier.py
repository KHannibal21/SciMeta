#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
BERT классификаторын дообучение (мультитілді, барлық жаңа API үйлесімді).
Қателерсіз, torch.compile опционалды.
"""
from __future__ import annotations
import os
import sys
import json
import logging
import argparse
import time
import hashlib
import random
import gc
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass

os.environ["PYTHONWARNINGS"] = "ignore"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["WANDB_DISABLED"] = "true"

try:
    import numpy as np
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

try:
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        EarlyStoppingCallback,
        Trainer,
        TrainingArguments,
    )
    from datasets import Dataset
    TRANSFORMERS_AVAILABLE = True
except ImportError:
    TRANSFORMERS_AVAILABLE = False

try:
    from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
    from sklearn.model_selection import train_test_split
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False

try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    TQDM_AVAILABLE = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("train_bert")

ALL_POSSIBLE_LABELS = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

@dataclass
class TrainingConfig:
    model_name: str = "bert-base-multilingual-cased"
    max_length: int = 384
    batch_size: int = 4
    gradient_accumulation_steps: int = 4
    learning_rate: float = 2e-5
    weight_decay: float = 0.01
    warmup_steps: int = 100
    num_epochs: int = 4
    max_grad_norm: float = 1.0
    test_size: float = 0.2
    min_samples_per_class: int = 5
    max_samples_per_class: Optional[int] = None
    min_text_length: int = 50
    eval_steps: Optional[int] = None
    save_steps: Optional[int] = None
    save_total_limit: int = 2
    early_stopping_patience: int = 2
    metric_for_best_model: str = "eval_f1"
    seed: int = 42
    output_dir: str = "models/bert_multilingual"
    logs_dir: str = "logs"
    multilingual: bool = False
    use_fp16: bool = False
    use_compile: bool = False  # torch.compile() отключен по умолчанию
    num_workers: int = 0
    continue_training: bool = False
    report_to: str = "none"

def set_seed(seed: int):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    logger.info(f"🎲 Seed орнатылды: {seed}")

def get_optimal_num_workers():
    if PSUTIL_AVAILABLE:
        cpu_count = psutil.cpu_count(logical=False) or 4
    else:
        cpu_count = os.cpu_count() or 4
    if sys.platform == "win32":
        return min(4, cpu_count // 2)
    return min(6, cpu_count - 2)

def print_system_info():
    logger.info("🖥️ Жүйе ақпараты:")
    if PSUTIL_AVAILABLE:
        mem = psutil.virtual_memory()
        logger.info(f"💾 RAM: {mem.total / 1024**3:.1f} GB")
    logger.info(f"🐍 Python: {sys.version.split()[0]}")
    if TORCH_AVAILABLE:
        logger.info(f"🔥 PyTorch: {torch.__version__}")
        if torch.cuda.is_available():
            logger.info(f"🎮 GPU: {torch.cuda.get_device_name(0)}")
        else:
            logger.info("🎮 GPU жоқ, CPU қолданылады")

def compute_text_hash(text: str) -> str:
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()

def load_and_clean_dataset(
    csv_path: str,
    config: TrainingConfig,
    text_column: str = "text",
    label_column: str = "label",
) -> Tuple[pd.DataFrame, List[str]]:
    if not PANDAS_AVAILABLE:
        raise ImportError("pandas кітапханасы қажет")
    logger.info(f"📂 Деректер жүктелуде: {csv_path}")
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    for col in [text_column, label_column]:
        if col not in df.columns:
            raise ValueError(f"'{col}' бағаны табылмады")

    df[text_column] = df[text_column].astype(str)
    df[label_column] = df[label_column].astype(str)

    df = df.dropna(subset=[text_column, label_column])
    df = df[df[text_column].str.len() >= config.min_text_length]
    df["_hash"] = df[text_column].apply(compute_text_hash)
    df = df.drop_duplicates(subset="_hash").drop(columns=["_hash"])

    valid_labels = [l for l in df[label_column].unique() if l in ALL_POSSIBLE_LABELS]
    if not valid_labels:
        raise ValueError("Датасетте танымал label-дер жоқ")
    df = df[df[label_column].isin(valid_labels)]
    logger.info(f"   Тазартылған жолдар: {len(df)}")

    label_counts = df[label_column].value_counts()
    low_classes = label_counts[label_counts < config.min_samples_per_class].index.tolist()
    if low_classes:
        logger.warning(f"   Жеткіліксіз үлгілер: {low_classes}")
        df = df[~df[label_column].isin(low_classes)]

    available_labels = sorted(df[label_column].unique())
    if len(available_labels) < 2:
        raise ValueError("Кем дегенде 2 класс қажет")

    if config.max_samples_per_class:
        balanced = []
        for lab in available_labels:
            subset = df[df[label_column] == lab]
            n = min(len(subset), config.max_samples_per_class)
            balanced.append(subset.sample(n, random_state=config.seed))
        df = pd.concat(balanced).sample(frac=1, random_state=config.seed)
        logger.info(f"   Балансталған жолдар: {len(df)}")

    return df, available_labels

def prepare_datasets(
    df: pd.DataFrame,
    labels: List[str],
    config: TrainingConfig,
    text_column: str = "text",
    label_column: str = "label",
) -> Tuple[Dataset, Dataset, dict, dict]:
    label2id = {l: i for i, l in enumerate(labels)}
    id2label = {i: l for l, i in label2id.items()}
    df["label_id"] = df[label_column].map(label2id)

    try:
        train_df, val_df = train_test_split(
            df,
            test_size=config.test_size,
            random_state=config.seed,
            stratify=df["label_id"],
        )
    except ValueError:
        logger.warning("Стратификация сәтсіз, қарапайым бөлу қолданылады")
        train_df, val_df = train_test_split(df, test_size=config.test_size, random_state=config.seed)

    train_dataset = Dataset.from_pandas(train_df[[text_column, "label_id"]].rename(columns={text_column: "text", "label_id": "labels"}))
    val_dataset = Dataset.from_pandas(val_df[[text_column, "label_id"]].rename(columns={text_column: "text", "label_id": "labels"}))
    logger.info(f"🚂 Оқыту: {len(train_dataset)}, 🧪 Валидация: {len(val_dataset)}")
    return train_dataset, val_dataset, label2id, id2label

def compute_metrics(eval_pred, labels: List[str]) -> dict:
    logits, true_labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    acc = accuracy_score(true_labels, preds)
    f1 = f1_score(true_labels, preds, average="weighted", zero_division=0)
    prec = precision_score(true_labels, preds, average="weighted", zero_division=0)
    rec = recall_score(true_labels, preds, average="weighted", zero_division=0)
    return {"accuracy": acc, "f1": f1, "precision": prec, "recall": rec}

def train_model(
    data_path: str,
    output_dir: str = "models/bert_multilingual",
    model_name: str = "bert-base-multilingual-cased",
    epochs: int = 4,
    batch_size: int = 4,
    learning_rate: float = 2e-5,
    max_length: int = 384,
    multilingual: bool = False,
    continue_training: bool = False,
    seed: int = 42,
    use_compile: bool = False,
    fp16: bool = False,
    **kwargs
):
    print_system_info()
    set_seed(seed)
    start_time = time.time()

    config = TrainingConfig(
        model_name=model_name,
        max_length=max_length,
        batch_size=batch_size,
        learning_rate=learning_rate,
        num_epochs=epochs,
        output_dir=output_dir,
        multilingual=multilingual,
        continue_training=continue_training,
        seed=seed,
        use_compile=use_compile,
        use_fp16=fp16,
    )

    df, labels = load_and_clean_dataset(data_path, config)
    train_ds, val_ds, label2id, id2label = prepare_datasets(df, labels, config)

    # Если продолжаем обучение и целевая директория существует, берём её, иначе загружаем свежую модель
    if config.continue_training and Path(config.output_dir).exists() and (Path(config.output_dir) / "config.json").exists():
        model_name_or_path = config.output_dir
        logger.info(f"🔄 Дообучение из {config.output_dir}")
    else:
        model_name_or_path = config.model_name
        logger.info(f"🆕 Обучение с нуля: {config.model_name}")

    tokenizer = AutoTokenizer.from_pretrained(config.model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_name_or_path,
        num_labels=len(labels),
        id2label=id2label,
        label2id=label2id,
        ignore_mismatched_sizes=True,
    )

    if config.use_compile and hasattr(torch, "compile"):
        try:
            model = torch.compile(model, mode="reduce-overhead")
            logger.info("✅ torch.compile() қолданылды")
        except Exception as e:
            logger.warning(f"torch.compile() сәтсіз: {e}")

    def tokenize_fn(examples):
        return tokenizer(examples["text"], padding="max_length", truncation=True, max_length=config.max_length)

    train_ds = train_ds.map(tokenize_fn, batched=True, batch_size=1000, remove_columns=["text"])
    val_ds = val_ds.map(tokenize_fn, batched=True, batch_size=1000, remove_columns=["text"])

    if config.eval_steps is None:
        steps_per_epoch = max(1, len(train_ds) // (config.batch_size * config.gradient_accumulation_steps))
        config.eval_steps = max(1, steps_per_epoch // 2)
    if config.save_steps is None:
        config.save_steps = config.eval_steps * 2

    training_args = TrainingArguments(
        output_dir=config.output_dir,
        num_train_epochs=config.num_epochs,
        per_device_train_batch_size=config.batch_size,
        per_device_eval_batch_size=config.batch_size * 2,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        learning_rate=config.learning_rate,
        weight_decay=config.weight_decay,
        warmup_steps=config.warmup_steps,
        max_grad_norm=config.max_grad_norm,
        eval_strategy="steps",
        eval_steps=config.eval_steps,
        save_strategy="steps",
        save_steps=config.save_steps,
        save_total_limit=config.save_total_limit,
        load_best_model_at_end=True,
        metric_for_best_model=config.metric_for_best_model,
        greater_is_better=True,
        logging_dir=None,  # убираем deprecated параметр
        logging_steps=10,
        fp16=config.use_fp16,
        dataloader_num_workers=config.num_workers if config.num_workers > 0 else get_optimal_num_workers(),
        report_to=config.report_to if config.report_to != "none" else "none",
        seed=config.seed,
        use_cpu=not torch.cuda.is_available(),
        remove_unused_columns=False,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        compute_metrics=lambda p: compute_metrics(p, labels),
        callbacks=[EarlyStoppingCallback(early_stopping_patience=config.early_stopping_patience)],
    )

    logger.info("🎯 Оқыту басталды...")
    trainer.train()

    eval_results = trainer.evaluate()
    logger.info("📊 Валидация нәтижелері:")
    for k, v in eval_results.items():
        logger.info(f"   {k}: {v:.4f}")

    trainer.save_model(config.output_dir)
    tokenizer.save_pretrained(config.output_dir)
    with open(Path(config.output_dir) / "labels.json", "w", encoding="utf-8") as f:
        json.dump({"labels": labels, "id2label": id2label}, f, indent=2, ensure_ascii=False)
    with open(Path(config.output_dir) / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(eval_results, f, indent=2)

    elapsed = time.time() - start_time
    logger.info(f"✅ Оқыту аяқталды. Уақыт: {elapsed/60:.1f} мин")

def main():
    parser = argparse.ArgumentParser(description="BERT классификаторды оқыту")
    parser.add_argument("--data", required=True, help="CSV датасет")
    parser.add_argument("--output-dir", default="models/bert_multilingual")
    parser.add_argument("--model", default="bert-base-multilingual-cased")
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=2e-5, dest="learning_rate")
    parser.add_argument("--max-length", type=int, default=384)
    parser.add_argument("--multilingual", action="store_true")
    parser.add_argument("--continue", dest="continue_training", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--use-compile", action="store_true", help="Включить torch.compile()")
    parser.add_argument("--fp16", action="store_true")
    args = parser.parse_args()

    try:
        train_model(
            data_path=args.data,
            output_dir=args.output_dir,
            model_name=args.model,
            epochs=args.epochs,
            batch_size=args.batch_size,
            learning_rate=args.learning_rate,
            max_length=args.max_length,
            multilingual=args.multilingual,
            continue_training=args.continue_training,
            seed=args.seed,
            use_compile=args.use_compile,
            fp16=args.fp16,
        )
    except KeyboardInterrupt:
        logger.warning("Үзілді")
        sys.exit(130)
    except Exception as e:
        logger.exception("Қате")
        sys.exit(1)

if __name__ == "__main__":
    main()