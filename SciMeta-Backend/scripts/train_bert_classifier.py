#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import gc
import hashlib
import inspect
import json
import logging
import os
import random
import re
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from importlib import import_module
import importlib.util

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("WANDB_DISABLED", "true")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

# ============================================================================
# ЛОГТАУ
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
from app import env as _env  # noqa: F401

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"train_bert_{datetime.now():%Y%m%d_%H%M%S}.log",
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("train_bert")

# ============================================================================
# ТӘУЕЛДІЛІКТЕР (нақты тексеру, NameError емес)
# ============================================================================
_MISSING: List[str] = []


def _require(module: str, attr: Optional[str] = None) -> Any:
    try:
        mod = import_module(module)
        return getattr(mod, attr) if attr else mod
    except Exception as exc:  # noqa: BLE001
        _MISSING.append(f"{module} ({exc.__class__.__name__}: {exc})")
        return None


np = _require("numpy")
torch = _require("torch")
pd = _require("pandas")
psutil = _require("psutil")

_transformers = _require("transformers")
if _transformers is not None:
    AutoModelForSequenceClassification = _transformers.AutoModelForSequenceClassification
    AutoTokenizer = _transformers.AutoTokenizer
    DataCollatorWithPadding = _transformers.DataCollatorWithPadding
    EarlyStoppingCallback = _transformers.EarlyStoppingCallback
    Trainer = _transformers.Trainer
    TrainingArguments = _transformers.TrainingArguments
else:
    AutoModelForSequenceClassification = AutoTokenizer = None
    DataCollatorWithPadding = EarlyStoppingCallback = None
    Trainer = TrainingArguments = None

_datasets = _require("datasets")
Dataset = _datasets.Dataset if _datasets is not None else None

_sklearn_metrics = _require("sklearn.metrics")
_sklearn_model = _require("sklearn.model_selection")
if _sklearn_metrics is not None:
    accuracy_score = _sklearn_metrics.accuracy_score
    f1_score = _sklearn_metrics.f1_score
    precision_recall_fscore_support = _sklearn_metrics.precision_recall_fscore_support
    classification_report = _sklearn_metrics.classification_report
else:
    accuracy_score = f1_score = precision_recall_fscore_support = None
    classification_report = None
train_test_split = (
    _sklearn_model.train_test_split if _sklearn_model is not None else None
)


def _check_dependencies() -> None:
    if not _MISSING:
        return
    logger.error("❌ Жетіспейтін тәуелділіктер:")
    for item in _MISSING:
        logger.error("   • %s", item)
    logger.error("")
    logger.error("Орнату:")
    logger.error("  pip install torch --index-url https://download.pytorch.org/whl/cu121")
    logger.error("  pip install transformers datasets pandas numpy scikit-learn psutil")
    raise SystemExit(1)


# ============================================================================
# КАНОНДЫҚ LABEL ТӘРТІБІ (app/nlp/config.py DEFAULT_LABELS-мен БІРДЕЙ)
# ============================================================================
_FALLBACK_LABELS: List[str] = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]


def _load_backend_labels() -> Optional[List[str]]:
    """sys.modules-ге тіркеу МІНДЕТТІ: config-те @dataclass + PEP 563."""
    path = BASE_DIR / "app" / "nlp" / "config.py"
    if not path.exists():
        return None
    try:
        name = "scimeta_cfg_bert"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        labels = list(getattr(module, "DEFAULT_LABELS", []))
        return labels or None
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ backend config жүктелмеді: %s", exc)
        return None


_BACKEND_LABELS = _load_backend_labels()
if _BACKEND_LABELS:
    ALL_POSSIBLE_LABELS: List[str] = _BACKEND_LABELS
    logger.info("✅ Канондық label тәртібі app/nlp/config.py-дан алынды")
else:
    ALL_POSSIBLE_LABELS = _FALLBACK_LABELS
    logger.warning("⚠️ backend config табылмады — жергілікті тізім қолданылады")

DEFAULT_OUTPUT_DIR = BASE_DIR / "models" / "bert_classifier"

KAZAKH_CHARS = re.compile(r"[әіңғүұқөһ]", re.IGNORECASE)
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)


def detect_language(text: str) -> str:
    """Жылдам скрипт негізіндегі тіл анықтау (identifiers.py логикасымен сәйкес)."""
    sample = str(text)[:2000].lower()
    if len(KAZAKH_CHARS.findall(sample)) >= 3:
        return "kk"
    if CYRILLIC.search(sample):
        return "ru"
    return "en"


# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
@dataclass
class TrainingConfig:
    # Модель
    model_name: str = "xlm-roberta-base"
    max_length: int = 0                 # 0 = авто
    batch_size: int = 0                 # 0 = авто
    eval_batch_size: int = 0            # 0 = авто
    gradient_accumulation_steps: int = 0  # 0 = авто
    gradient_checkpointing: bool = False
    freeze_embeddings: bool = False
    precision: str = "auto"             # auto | bf16 | fp16 | fp32

    # Оқыту
    learning_rate: float = 2e-5
    weight_decay: float = 0.01
    warmup_ratio: float = 0.06
    num_epochs: int = 4
    max_grad_norm: float = 1.0
    lr_scheduler: str = "linear"
    label_smoothing: float = 0.0
    class_weights: bool = False

    # Деректер
    text_column: str = "text"
    label_column: str = "label"
    language_column: Optional[str] = "language"
    test_size: float = 0.15
    min_samples_per_class: int = 8
    max_samples_per_class: Optional[int] = None
    min_text_length: int = 80
    max_text_length: int = 6000

    # Бағалау / сақтау
    eval_per_epoch: int = 2
    save_total_limit: int = 2
    early_stopping_patience: int = 3
    metric_for_best_model: str = "eval_f1_macro"

    # Жүйе
    seed: int = 42
    num_workers: int = 0                # 0 = авто
    use_compile: bool = False
    report_to: str = "none"
    output_dir: str = str(DEFAULT_OUTPUT_DIR)
    continue_training: bool = False
    resume_checkpoint: Optional[str] = None
    dry_run: bool = False

    # Толтырылады
    device_name: str = "cpu"
    vram_gb: float = 0.0
    resolved_precision: str = "fp32"


# ============================================================================
# ЖҮЙЕ АҚПАРАТЫ ЖӘНЕ АВТО-ТЮНИНГ
# ============================================================================
def set_seed(seed: int) -> None:
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    if np is not None:
        np.random.seed(seed)
    if torch is not None:
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    logger.info("🎲 Seed: %d", seed)


def print_system_info() -> Tuple[str, float]:
    logger.info("=" * 72)
    logger.info("🖥️  Жүйе")
    logger.info("   Python: %s", sys.version.split()[0])
    if psutil is not None:
        mem = psutil.virtual_memory()
        logger.info("   RAM: %.1f GB (қолжетімді %.1f GB)",
                    mem.total / 1024**3, mem.available / 1024**3)
    device_name, vram_gb = "cpu", 0.0
    if torch is not None:
        logger.info("   PyTorch: %s", torch.__version__)
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            device_name = props.name
            vram_gb = props.total_memory / 1024**3
            logger.info("   GPU: %s (%.1f GB VRAM, sm_%d%d)",
                        device_name, vram_gb, props.major, props.minor)
            logger.info("   CUDA: %s", torch.version.cuda)
        else:
            logger.warning("   GPU табылмады — CPU режимі (өте баяу)")
    if _transformers is not None:
        logger.info("   transformers: %s", _transformers.__version__)
    logger.info("=" * 72)
    return device_name, vram_gb


def auto_tune(config: TrainingConfig) -> TrainingConfig:
    """VRAM-ға қарай batch / max_length / precision / checkpointing таңдау."""
    is_cuda = torch is not None and torch.cuda.is_available()
    vram = config.vram_gb

    if not is_cuda:
        defaults = dict(batch_size=2, eval_batch_size=4,
                        gradient_accumulation_steps=16, max_length=192,
                        gradient_checkpointing=False, precision="fp32")
    elif vram < 7.0:            # RTX 3050 6GB
        defaults = dict(batch_size=4, eval_batch_size=8,
                        gradient_accumulation_steps=8, max_length=256,
                        gradient_checkpointing=True, precision="bf16")
    elif vram < 12.0:
        defaults = dict(batch_size=8, eval_batch_size=16,
                        gradient_accumulation_steps=4, max_length=384,
                        gradient_checkpointing=True, precision="bf16")
    elif vram < 24.0:
        defaults = dict(batch_size=16, eval_batch_size=32,
                        gradient_accumulation_steps=2, max_length=384,
                        gradient_checkpointing=False, precision="bf16")
    else:
        defaults = dict(batch_size=32, eval_batch_size=64,
                        gradient_accumulation_steps=1, max_length=512,
                        gradient_checkpointing=False, precision="bf16")

    for key, value in defaults.items():
        if key == "max_length" and config.max_length > 0:
            continue
        if key == "batch_size" and config.batch_size > 0:
            continue
        if key == "eval_batch_size" and config.eval_batch_size > 0:
            continue
        if key == "gradient_accumulation_steps" and config.gradient_accumulation_steps > 0:
            continue
        if key == "precision" and config.precision != "auto":
            continue
        setattr(config, key, value)

    # Precision шешімі
    precision = config.precision
    if precision == "auto":
        precision = "bf16" if is_cuda else "fp32"
    if precision == "bf16":
        supported = False
        try:
            supported = is_cuda and torch.cuda.is_bf16_supported()
        except Exception:  # noqa: BLE001
            supported = False
        if not supported:
            precision = "fp16" if is_cuda else "fp32"
    if precision == "fp16" and not is_cuda:
        precision = "fp32"
    config.resolved_precision = precision

    if config.num_workers <= 0:
        cpu = (psutil.cpu_count(logical=False) if psutil else os.cpu_count()) or 4
        config.num_workers = 0 if sys.platform == "win32" else min(4, max(0, cpu - 2))

    logger.info("⚙️  Авто-тюнинг:")
    logger.info("   batch=%d × accum=%d (effective %d)",
                config.batch_size, config.gradient_accumulation_steps,
                config.batch_size * config.gradient_accumulation_steps)
    logger.info("   max_length=%d, precision=%s, grad_checkpointing=%s",
                config.max_length, config.resolved_precision, config.gradient_checkpointing)
    logger.info("   dataloader_workers=%d", config.num_workers)
    return config


# ============================================================================
# ДЕРЕКТЕР
# ============================================================================
def _text_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", str(text)).strip().lower()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


def load_and_clean_dataset(
    csv_path: str, config: TrainingConfig
) -> Tuple[Any, List[str]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Датасет табылмады: {path}")

    logger.info("📂 Деректер жүктелуде: %s", path)
    df = pd.read_csv(path, encoding="utf-8-sig", on_bad_lines="skip")
    logger.info("   Жолдар: %d, бағандар: %s", len(df), list(df.columns))

    for col in (config.text_column, config.label_column):
        if col not in df.columns:
            raise ValueError(
                f"'{col}' бағаны табылмады. Қолжетімді: {list(df.columns)}"
            )

    # NaN → нақты NaN (astype(str) БҰРЫН емес)
    df = df.dropna(subset=[config.text_column, config.label_column]).copy()
    df[config.text_column] = df[config.text_column].astype(str).str.strip()
    df[config.label_column] = df[config.label_column].astype(str).str.strip()

    # Ұзындық фильтрі
    lengths = df[config.text_column].str.len()
    df = df[(lengths >= config.min_text_length) & (lengths <= config.max_text_length)]
    logger.info("   Ұзындық фильтрінен кейін: %d", len(df))

    # Дедупликация
    df["_hash"] = df[config.text_column].map(_text_hash)
    before = len(df)
    df = df.drop_duplicates(subset="_hash").drop(columns=["_hash"])
    logger.info("   Дедупликация: -%d → %d", before - len(df), len(df))

    # Белгілі label-дер
    known = df[config.label_column].isin(ALL_POSSIBLE_LABELS)
    unknown = df.loc[~known, config.label_column].value_counts()
    if len(unknown) > 0:
        logger.warning("   Белгісіз label-дер алынып тасталды: %s",
                       dict(list(unknown.items())[:8]))
    df = df[known]
    if df.empty:
        raise ValueError(
            "Датасетте танымал label жоқ. Күтілетіндер: " + ", ".join(ALL_POSSIBLE_LABELS)
        )

    # Сирек кластар
    counts = df[config.label_column].value_counts()
    rare = counts[counts < config.min_samples_per_class].index.tolist()
    if rare:
        logger.warning("   Сирек кластар (<%d) алынып тасталды: %s",
                       config.min_samples_per_class, rare)
        df = df[~df[config.label_column].isin(rare)]

    # КАНОНДЫҚ тәртіп (sorted ЕМЕС)
    present = set(df[config.label_column].unique())
    labels = [label for label in ALL_POSSIBLE_LABELS if label in present]
    if len(labels) < 2:
        raise ValueError(f"Кем дегенде 2 класс қажет, табылды: {labels}")

    # Баланстау
    if config.max_samples_per_class:
        parts = []
        for label in labels:
            subset = df[df[config.label_column] == label]
            n = min(len(subset), config.max_samples_per_class)
            parts.append(subset.sample(n=n, random_state=config.seed))
        df = pd.concat(parts).sample(frac=1.0, random_state=config.seed)
        logger.info("   Балансталған: %d жол (≤%d/класс)",
                    len(df), config.max_samples_per_class)

    # Тіл бағаны: датасеттегі 'language' басым, скрипт — fallback
    if config.language_column and config.language_column in df.columns:
        langs = (df[config.language_column].astype(str).str.strip().str.lower()
                 .str.split("-").str[0])
        bad = ~langs.isin(["en", "ru", "kk"])
        df["_lang"] = langs.where(~bad, df[config.text_column].map(detect_language))
        logger.info("   Тіл бағаны '%s' қолданылды", config.language_column)
    else:
        df["_lang"] = df[config.text_column].map(detect_language)
        logger.info("   Тіл авто-анықталды (скрипт негізінде)")

    logger.info("📊 Класс үлестірімі:")
    for label in labels:
        logger.info("   %-26s %d", label, int((df[config.label_column] == label).sum()))
    logger.info("🌍 Тіл үлестірімі: %s", df["_lang"].value_counts().to_dict())

    return df.reset_index(drop=True), labels


def prepare_datasets(
    df: Any, labels: List[str], config: TrainingConfig
) -> Tuple[Any, Any, Dict[str, int], Dict[int, str], List[str]]:
    label2id = {label: idx for idx, label in enumerate(labels)}
    id2label = {idx: label for label, idx in label2id.items()}
    df = df.copy()
    df["labels"] = df[config.label_column].map(label2id)

    stratify = df["labels"]
    class_counts = df["labels"].value_counts()
    min_count = int(class_counts.min())
    n_val = max(1, int(len(df) * config.test_size))
    can_stratify = min_count >= 2 and n_val >= len(labels)

    if can_stratify:
        train_df, val_df = train_test_split(
            df, test_size=config.test_size,
            random_state=config.seed, stratify=stratify,
        )
    else:
        logger.warning(
            "⚠️ Стратификация мүмкін емес (min_class=%d, val=%d) — қарапайым бөлу",
            min_count, n_val,
        )
        train_df, val_df = train_test_split(
            df, test_size=config.test_size, random_state=config.seed
        )

    cols = [config.text_column, "labels"]
    train_pdf = train_df[cols].rename(columns={config.text_column: "text"})
    val_pdf = val_df[cols].rename(columns={config.text_column: "text"})

    # preserve_index=False → __index_level_0__ ЖОҚ
    train_ds = _dataset_from_pandas(train_pdf)
    val_ds = _dataset_from_pandas(val_pdf)
    val_langs = val_df["_lang"].tolist()

    logger.info("🚂 Оқыту: %d | 🧪 Валидация: %d", len(train_ds), len(val_ds))
    return train_ds, val_ds, label2id, id2label, val_langs


def _dataset_from_pandas(pdf: Any) -> Any:
    """datasets 5.x preserve_index қолдамауы мүмкін."""
    try:
        return Dataset.from_pandas(pdf, preserve_index=False)
    except TypeError:
        return Dataset.from_pandas(pdf.reset_index(drop=True))

# ============================================================================
# МЕТРИКАЛАР
# ============================================================================
def make_compute_metrics(labels: List[str], val_langs: List[str]):
    id2label = {i: label for i, label in enumerate(labels)}
    langs_arr = np.array(val_langs) if val_langs else None

    def compute_metrics(eval_pred) -> Dict[str, float]:
        logits, y_true = eval_pred
        if isinstance(logits, tuple):
            logits = logits[0]
        y_pred = np.argmax(logits, axis=-1)

        metrics: Dict[str, float] = {
            "accuracy": float(accuracy_score(y_true, y_pred)),
            "f1_macro": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
            "f1_weighted": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
        }

        # Әр класс бойынша F1
        prec, rec, f1, support = precision_recall_fscore_support(
            y_true, y_pred, labels=list(range(len(labels))), zero_division=0
        )
        for idx, label in enumerate(labels):
            safe = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
            metrics[f"f1_{safe}"] = round(float(f1[idx]), 4)

        # Әр тіл бойынша macro-F1
        if langs_arr is not None and len(langs_arr) == len(y_true):
            for lang in ("en", "ru", "kk"):
                mask = langs_arr == lang
                n = int(mask.sum())
                metrics[f"n_{lang}"] = n
                if n >= 5:
                    metrics[f"f1_macro_{lang}"] = round(float(
                        f1_score(y_true[mask], y_pred[mask], average="macro", zero_division=0)
                    ), 4)
                    metrics[f"acc_{lang}"] = round(float(
                        accuracy_score(y_true[mask], y_pred[mask])
                    ), 4)
        return metrics

    return compute_metrics


# ============================================================================
# TRAINING ARGUMENTS (нұсқа үйлесімділігі)
# ============================================================================
def build_training_args(config: TrainingConfig, steps_per_epoch: int) -> Any:
    eval_steps = max(1, steps_per_epoch // max(1, config.eval_per_epoch))

    desired: Dict[str, Any] = {
        "output_dir": config.output_dir,
        "num_train_epochs": config.num_epochs,
        "per_device_train_batch_size": config.batch_size,
        "per_device_eval_batch_size": config.eval_batch_size or config.batch_size * 2,
        "gradient_accumulation_steps": config.gradient_accumulation_steps,
        "learning_rate": config.learning_rate,
        "weight_decay": config.weight_decay,
        "warmup_ratio": config.warmup_ratio,
        "max_grad_norm": config.max_grad_norm,
        "lr_scheduler_type": config.lr_scheduler,
        "label_smoothing_factor": config.label_smoothing,
        "eval_steps": eval_steps,
        "save_steps": eval_steps,
        "logging_steps": max(1, eval_steps // 4),
        "save_strategy": "steps",
        "save_total_limit": config.save_total_limit,
        "load_best_model_at_end": True,
        "metric_for_best_model": config.metric_for_best_model,
        "greater_is_better": True,
        "logging_strategy": "steps",
        "report_to": [] if config.report_to == "none" else [config.report_to],
        "seed": config.seed,
        "data_seed": config.seed,
        "dataloader_num_workers": config.num_workers,
        "dataloader_pin_memory": torch is not None and torch.cuda.is_available(),
        "remove_unused_columns": True,
        "gradient_checkpointing": config.gradient_checkpointing,
        "bf16": config.resolved_precision == "bf16",
        "fp16": config.resolved_precision == "fp16",
        "optim": "adamw_torch",
        "group_by_length": False,
        "save_safetensors": True,
    }

    # Нұсқаға тәуелді атаулар
    params = inspect.signature(TrainingArguments.__init__).parameters
    if "eval_strategy" in params:
        desired["eval_strategy"] = "steps"
    elif "evaluation_strategy" in params:
        desired["evaluation_strategy"] = "steps"
    if "use_cpu" in params:
        desired["use_cpu"] = not (torch and torch.cuda.is_available())
    elif "no_cuda" in params:
        desired["no_cuda"] = not (torch and torch.cuda.is_available())
    if "include_num_input_tokens_seen" in params:
        desired["include_num_input_tokens_seen"] = False

    # transformers 5.24+: gradient_checkpointing → activation_checkpointing
    if "activation_checkpointing" in params:
        desired["activation_checkpointing"] = config.gradient_checkpointing
        desired.pop("gradient_checkpointing", None)

    # warmup_ratio қолдау көрсетілмесе — warmup_steps-ке айналдырамыз
    if "warmup_ratio" not in params and "warmup_steps" in params:
        total_steps = max(1, steps_per_epoch * config.num_epochs)
        desired["warmup_steps"] = max(1, int(total_steps * config.warmup_ratio))
        desired.pop("warmup_ratio", None)
        logger.info("🔥 warmup_steps=%d (%.0f%% барлық қадамнан)",
                    desired["warmup_steps"], config.warmup_ratio * 100)

    supported = {k: v for k, v in desired.items() if k in params}
    dropped = sorted(set(desired) - set(supported))
    if dropped:
        logger.info("ℹ️ transformers қолдамайтын параметрлер өткізілді: %s", dropped)
    return TrainingArguments(**supported)


def build_trainer(
    model: Any, args: Any, train_ds: Any, val_ds: Any,
    tokenizer: Any, collator: Any, compute_metrics: Any, config: TrainingConfig,
) -> Any:
    kwargs: Dict[str, Any] = {
        "model": model,
        "args": args,
        "train_dataset": train_ds,
        "eval_dataset": val_ds,
        "data_collator": collator,
        "compute_metrics": compute_metrics,
        "callbacks": [EarlyStoppingCallback(
            early_stopping_patience=config.early_stopping_patience
        )],
    }
    params = inspect.signature(Trainer.__init__).parameters
    if "processing_class" in params:
        kwargs["processing_class"] = tokenizer
    elif "tokenizer" in params:
        kwargs["tokenizer"] = tokenizer
    return Trainer(**kwargs)


# ============================================================================
# КЛАСС САЛМАҚТАРЫ
# ============================================================================
def make_weighted_trainer_class(weights: Any) -> Any:
    class WeightedTrainer(Trainer):
        def compute_loss(self, model, inputs, return_outputs=False, **kw):
            labels = inputs.pop("labels")
            outputs = model(**inputs)
            logits = outputs.logits
            loss_fn = torch.nn.CrossEntropyLoss(
                weight=weights.to(logits.device), label_smoothing=0.0
            )
            loss = loss_fn(logits.view(-1, logits.size(-1)), labels.view(-1))
            return (loss, outputs) if return_outputs else loss

    return WeightedTrainer


# ============================================================================
# САҚТАУ (atomic)
# ============================================================================
def atomic_save_artifacts(
    output_dir: Path,
    labels: List[str],
    label2id: Dict[str, int],
    id2label: Dict[int, str],
    metrics: Dict[str, Any],
    config: TrainingConfig,
    extra: Dict[str, Any],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    labels_payload = {
        "labels": labels,
        "label2id": label2id,
        "id2label": {str(k): v for k, v in id2label.items()},
        "num_labels": len(labels),
        "canonical_order": True,
    }
    metrics_payload = {
        **metrics,
        "model_name": config.model_name,
        "num_labels": len(labels),
        "labels": labels,
        "trained_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "device": config.device_name,
        "precision": config.resolved_precision,
        **extra,
    }
    config_payload = asdict(config)

    for name, payload in (
        ("labels.json", labels_payload),
        ("metrics.json", metrics_payload),
        ("training_config.json", config_payload),
    ):
        target = output_dir / name
        temp = target.with_suffix(f".tmp.{os.getpid()}")
        with temp.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    logger.info("💾 labels.json / metrics.json / training_config.json сақталды")


def verify_saved_model(output_dir: Path, labels: List[str]) -> Dict[str, Any]:
    """Оқытудан кейін: модель жүктеледі mü және кириллицаны таниды ма."""
    report: Dict[str, Any] = {"reload_ok": False, "cyrillic_supported": False}
    try:
        tokenizer = AutoTokenizer.from_pretrained(str(output_dir))
        model = AutoModelForSequenceClassification.from_pretrained(str(output_dir))
        model.eval()
        report["reload_ok"] = True
        report["config_num_labels"] = int(model.config.num_labels)
        report["labels_match"] = int(model.config.num_labels) == len(labels)

        probe = "исследование және зерттеу талдау"
        tokens = tokenizer.tokenize(probe)
        joined = " ".join(tokens).lower()
        report["cyrillic_supported"] = bool(re.search(r"[а-яёәіңғүұқөһ]", joined))
        report["probe_tokens"] = tokens[:12]

        samples = [
            "Quantum entanglement in many-body systems",
            "Нейронные сети для классификации текста",
            "Машиналық оқыту әдістерін зерттеу",
        ]
        encoded = tokenizer(samples, padding=True, truncation=True,
                            max_length=128, return_tensors="pt")
        with torch.no_grad():
            preds = model(**encoded).logits.argmax(-1).tolist()
        report["smoke_predictions"] = [labels[i] for i in preds]

        del model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception as exc:  # noqa: BLE001
        report["error"] = str(exc)
        logger.error("❌ Модель тексеру сәтсіз: %s", exc)
    return report


# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def train_model(
    data_path: str,
    output_dir: str = str(DEFAULT_OUTPUT_DIR),
    model_name: str = "xlm-roberta-base",
    epochs: int = 4,
    batch_size: int = 0,
    learning_rate: float = 2e-5,
    max_length: int = 0,
    multilingual: bool = True,
    continue_training: bool = False,
    seed: int = 42,
    use_compile: bool = False,
    fp16: bool = False,
    balance: Optional[int] = None,
    text_column: str = "text",
    label_column: str = "label",
    gradient_checkpointing: Optional[bool] = None,
    class_weights: bool = False,
    resume_checkpoint: Optional[str] = None,
    dry_run: bool = False,
    gradient_accumulation_steps: int = 0,
    precision: str = "auto",
    min_samples_per_class: int = 8,
    test_size: float = 0.15,
    language_column: Optional[str] = "language",
    label_smoothing: float = 0.0,
    freeze_embeddings: bool = False,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Backend `main.py::_invoke_trainer` осы сигнатураны шақырады.
    `multilingual` — кері үйлесімділік үшін (тіл метрикалары әрқашан есептеледі).
    """
    _check_dependencies()
    started = time.perf_counter()

    device_name, vram_gb = print_system_info()
    set_seed(seed)

    config = TrainingConfig(
        model_name=model_name,
        output_dir=str(Path(output_dir).resolve()),
        num_epochs=epochs,
        batch_size=batch_size,
        learning_rate=learning_rate,
        max_length=max_length,
        continue_training=continue_training,
        seed=seed,
        use_compile=use_compile,
        precision=("fp16" if fp16 else precision),
        gradient_accumulation_steps=gradient_accumulation_steps,
        min_samples_per_class=min_samples_per_class,
        test_size=test_size,
        language_column=language_column,
        max_samples_per_class=balance,
        text_column=text_column,
        label_column=label_column,
        class_weights=class_weights,
        resume_checkpoint=resume_checkpoint,
        dry_run=dry_run,
        device_name=device_name,
        vram_gb=vram_gb,
        label_smoothing=label_smoothing,
        freeze_embeddings=freeze_embeddings,
    )
    if gradient_checkpointing is not None:
        config.gradient_checkpointing = gradient_checkpointing
    config = auto_tune(config)

    out_dir = Path(config.output_dir)
    logger.info("📁 Шығыс директориясы: %s", out_dir)
    if out_dir.name != "bert_classifier":
        logger.warning(
            "⚠️ Директория аты 'bert_classifier' емес. Backend оқымайды! "
            "Күтілетін: %s", DEFAULT_OUTPUT_DIR,
        )

    # ── Деректер ──
    df, labels = load_and_clean_dataset(data_path, config)
    train_ds, val_ds, label2id, id2label, val_langs = prepare_datasets(df, labels, config)

    if config.dry_run:
        logger.info("🔍 --dry-run: деректер жарамды, оқыту өткізілді")
        return {
            "dry_run": True,
            "samples": len(df),
            "train": len(train_ds),
            "val": len(val_ds),
            "labels": labels,
            "languages": df["_lang"].value_counts().to_dict(),
        }

    # ── Модель + tokenizer БІР жолдан ──
    has_checkpoint = (out_dir / "config.json").exists()
    source = str(out_dir) if (config.continue_training and has_checkpoint) else config.model_name
    if config.continue_training and has_checkpoint:
        logger.info("🔄 Дообучение: %s", source)
    else:
        logger.info("🆕 Жаңа модель: %s", source)

    tokenizer = AutoTokenizer.from_pretrained(source)
    model = AutoModelForSequenceClassification.from_pretrained(
        source,
        num_labels=len(labels),
        id2label=id2label,
        label2id=label2id,
        ignore_mismatched_sizes=not (config.continue_training and has_checkpoint),
    )
    model.config.label2id = label2id
    model.config.id2label = id2label

    if config.freeze_embeddings:
        base = (getattr(model, "roberta", None)
                or getattr(model, "bert", None)
                or getattr(model, "distilbert", None))
        emb = getattr(base, "embeddings", None) if base is not None else None
        if emb is None:
            emb = model.get_input_embeddings()
        frozen = 0
        if emb is not None:
            for param in emb.parameters():
                if param.requires_grad:
                    frozen += param.numel()
                param.requires_grad = False
        trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
        logger.info("🧊 Embeddings қатырылды: %.1fM → оқытылатын %.1fM параметр",
                    frozen / 1e6, trainable / 1e6)

    if config.gradient_checkpointing:
        enabled = False
        for name in ("activation_checkpointing_enable", "gradient_checkpointing_enable"):
            fn = getattr(model, name, None)
            if fn is None:
                continue
            try:
                fn()
                enabled = True
                break
            except TypeError:
                try:
                    fn(gradient_checkpointing_kwargs={"use_reentrant": False})
                    enabled = True
                    break
                except Exception:  # noqa: BLE001
                    continue
            except Exception:  # noqa: BLE001
                continue
        model.config.use_cache = False
        if hasattr(model, "enable_input_require_grads"):
            model.enable_input_require_grads()
        logger.info("✅ Checkpointing қосылды=%s (VRAM үнемдеу)", enabled)

    if config.use_compile and hasattr(torch, "compile"):
        if sys.platform == "win32":
            logger.warning("⚠️ Windows-та torch.compile қолдауы шектеулі — өткізілді")
        else:
            try:
                model = torch.compile(model, mode="reduce-overhead")
                logger.info("✅ torch.compile қолданылды")
            except Exception as exc:  # noqa: BLE001
                logger.warning("⚠️ torch.compile сәтсіз: %s — қарапайым режим", exc)

    # ── Токенизация (dynamic padding) ──
    def tokenize_fn(batch):
        return tokenizer(
            batch["text"], truncation=True, max_length=config.max_length
        )

    train_ds = train_ds.map(
        tokenize_fn, batched=True, batch_size=512,
        remove_columns=["text"], desc="Tokenize train",
    )
    val_ds = val_ds.map(
        tokenize_fn, batched=True, batch_size=512,
        remove_columns=["text"], desc="Tokenize val",
    )
    try:
        collator = DataCollatorWithPadding(tokenizer=tokenizer, padding="longest")
    except TypeError:
        collator = DataCollatorWithPadding(tokenizer, padding="longest")

    # ── TrainingArguments ──
    effective_batch = config.batch_size * config.gradient_accumulation_steps
    steps_per_epoch = max(1, len(train_ds) // effective_batch)
    args = build_training_args(config, steps_per_epoch)
    logger.info("📐 Қадам/эпоха: %d, барлығы: ~%d",
                steps_per_epoch, steps_per_epoch * config.num_epochs)

    compute_metrics = make_compute_metrics(labels, val_langs)

    if config.class_weights:
        counts = np.array([max(1, int((df[label_column] == l).sum())) for l in labels],
                          dtype=np.float32)
        weights = torch.tensor(counts.sum() / (len(labels) * counts), dtype=torch.float32)
        logger.info("⚖️ Класс салмақтары: %s",
                    {l: round(float(w), 2) for l, w in zip(labels, weights)})
        trainer_cls = make_weighted_trainer_class(weights)
        trainer = trainer_cls(
            model=model, args=args, train_dataset=train_ds, eval_dataset=val_ds,
            data_collator=collator, compute_metrics=compute_metrics,
            callbacks=[EarlyStoppingCallback(config.early_stopping_patience)],
        )
    else:
        trainer = build_trainer(
            model, args, train_ds, val_ds, tokenizer, collator,
            compute_metrics, config,
        )

    # ── Оқыту ──
    logger.info("🎯 Оқыту басталды")
    resume = config.resume_checkpoint
    if resume is None and config.continue_training:
        checkpoints = sorted(out_dir.glob("checkpoint-*"))
        if checkpoints:
            resume = str(checkpoints[-1])
            logger.info("⏯️ Checkpoint-тан жалғастыру: %s", resume)
    try:
        trainer.train(resume_from_checkpoint=resume)
    except KeyboardInterrupt:
        logger.warning("⚠️ Үзілді — checkpoint сақталуда")
        trainer.save_model(str(out_dir))
        tokenizer.save_pretrained(str(out_dir))
        raise

    # ── Бағалау ──
    eval_results = trainer.evaluate()
    logger.info("📊 Валидация:")
    for key in sorted(eval_results):
        value = eval_results[key]
        if isinstance(value, (int, float)):
            logger.info("   %-28s %.4f", key, value)

    logger.info("📋 Толық есеп:")
    preds = trainer.predict(val_ds)
    prediction_output = preds.predictions
    if isinstance(prediction_output, tuple):
        prediction_output = prediction_output[0]
    y_pred = np.argmax(prediction_output, axis=-1)
    if classification_report is not None:
        logger.info("\n%s", classification_report(
            preds.label_ids, y_pred,
            labels=list(range(len(labels))),
            target_names=labels, zero_division=0,
        ))

    # ── Сақтау ──
    trainer.save_model(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))

    elapsed = time.perf_counter() - started
    extra = {
        "training_seconds": round(elapsed, 1),
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "effective_batch_size": effective_batch,
        "max_length": config.max_length,
        "languages_val": {
            lang: int(sum(1 for x in val_langs if x == lang))
            for lang in ("en", "ru", "kk")
        },
    }
    verification = verify_saved_model(out_dir, labels)
    extra["verification"] = verification

    atomic_save_artifacts(
        out_dir, labels, label2id, id2label, eval_results, config, extra
    )

    logger.info("=" * 72)
    logger.info("✅ Оқыту аяқталды: %.1f мин", elapsed / 60)
    logger.info("   f1_macro=%.4f  accuracy=%.4f",
                eval_results.get("eval_f1_macro", 0.0),
                eval_results.get("eval_accuracy", 0.0))
    for lang in ("en", "ru", "kk"):
        key = f"eval_f1_macro_{lang}"
        if key in eval_results:
            logger.info("   %s: f1_macro=%.4f (n=%d)", lang,
                        eval_results[key], eval_results.get(f"eval_n_{lang}", 0))
    logger.info("   reload_ok=%s  cyrillic=%s",
                verification.get("reload_ok"), verification.get("cyrillic_supported"))
    logger.info("📁 %s", out_dir)
    logger.info("=" * 72)

    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    gc.collect()

    return {**eval_results, **extra}


# ============================================================================
# CLI
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta BERT классификаторды оқыту (v5.0)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--data", required=True, help="CSV датасет жолы")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--model", default="xlm-roberta-base",
                        help="xlm-roberta-base | bert-base-multilingual-cased | distilbert-base-multilingual-cased")
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=0, help="0 = VRAM авто")
    parser.add_argument("--grad-accum", type=int, default=0, help="0 = авто")
    parser.add_argument("--lr", type=float, default=2e-5, dest="learning_rate")
    parser.add_argument("--max-length", type=int, default=0, help="0 = авто")
    parser.add_argument("--precision", choices=["auto", "bf16", "fp16", "fp32"], default="auto")
    parser.add_argument("--balance", type=int, default=None, help="Макс. үлгі/класс")
    parser.add_argument("--min-per-class", type=int, default=8)
    parser.add_argument("--test-size", type=float, default=0.15)
    parser.add_argument("--text-column", default="text")
    parser.add_argument("--label-column", default="label")
    parser.add_argument("--class-weights", action="store_true")
    parser.add_argument("--grad-checkpoint", dest="gradient_checkpointing",
                        action="store_true", default=None)
    parser.add_argument("--no-grad-checkpoint", dest="gradient_checkpointing",
                        action="store_false")
    parser.add_argument("--continue", dest="continue_training", action="store_true")
    parser.add_argument("--resume", default=None, help="Checkpoint жолы")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--use-compile", action="store_true")
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Тек деректерді тексеру")
    parser.add_argument("--label-smoothing", type=float, default=0.0)
    parser.add_argument("--freeze-embeddings", action="store_true",
                        help="Сөздік эмбеддингтерін қатыру (~2.3 GB VRAM үнемдейді)")
    args = parser.parse_args()

    try:
        _check_dependencies()
        result = train_model(
            data_path=args.data,
            output_dir=args.output_dir,
            model_name=args.model,
            epochs=args.epochs,
            batch_size=args.batch_size,
            learning_rate=args.learning_rate,
            max_length=args.max_length,
            continue_training=args.continue_training,
            seed=args.seed,
            use_compile=args.use_compile,
            fp16=args.fp16,
            balance=args.balance,
            text_column=args.text_column,
            label_column=args.label_column,
            gradient_checkpointing=args.gradient_checkpointing,
            class_weights=args.class_weights,
            resume_checkpoint=args.resume,
            dry_run=args.dry_run,
            gradient_accumulation_steps=args.grad_accum,
            precision=args.precision,
            min_samples_per_class=args.min_per_class,
            test_size=args.test_size,
            label_smoothing=args.label_smoothing,
            freeze_embeddings=args.freeze_embeddings
        )
        return 0 if result else 1
    except KeyboardInterrupt:
        logger.warning("⚠️ Пайдаланушы үзді")
        return 130
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Қате: %s", exc, exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())