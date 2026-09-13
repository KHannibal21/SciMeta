#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
TF‑IDF + Logistic Regression классификаторын үйрету (максималды сапа).
Grid search, кросс-валидация, мультитілдік қолдау.
"""

import os
import sys
import json
import logging
import argparse
import time
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime

os.environ["PYTHONWARNINGS"] = "ignore"

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score, GridSearchCV
from sklearn.metrics import classification_report, accuracy_score, f1_score, precision_score, recall_score
from sklearn.pipeline import Pipeline
import joblib

# Логтау
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("train_classifier")

ALL_POSSIBLE_LABELS = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

@dataclass
class TrainingConfig:
    """Оқыту параметрлері"""
    max_features: int = 5000
    ngram_range: Tuple[int, int] = (1, 2)
    min_df: int = 2
    max_df: float = 0.95
    sublinear_tf: bool = True
    C: float = 1.0
    max_iter: int = 2000
    class_weight: str = "balanced"
    solver: str = "lbfgs"
    test_size: float = 0.2
    random_state: int = 42
    min_samples_per_class: int = 5
    min_text_length: int = 50
    cv_folds: int = 5
    use_cv: bool = False
    multilingual: bool = False
    tune_hyperparams: bool = False
    top_n_features: int = 50
    output_dir: str = "models"

def compute_text_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()

def load_and_clean_dataset(
    csv_path: str,
    config: TrainingConfig,
    text_column: str = "text",
    label_column: str = "label",
    language_column: Optional[str] = None,
) -> Tuple[pd.DataFrame, List[str]]:
    logger.info(f"📂 Деректер жүктелуде: {csv_path}")
    if not Path(csv_path).exists():
        raise FileNotFoundError(f"Файл табылмады: {csv_path}")

    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    required = [text_column, label_column]
    for col in required:
        if col not in df.columns:
            raise ValueError(f"'{col}' бағаны датасетте жоқ")

    initial = len(df)
    logger.info(f"   Бастапқы жолдар: {initial}")

    # Барлығын string түріне келтіру (ArrowDtype проблемасын шешеді)
    df[text_column] = df[text_column].astype(str)
    df[label_column] = df[label_column].astype(str)

    # Бос және қысқа мәтіндерді жою
    df = df.dropna(subset=required)
    df = df[df[text_column].str.len() >= config.min_text_length]

    # Дедупликация
    df["_hash"] = df[text_column].apply(compute_text_hash)
    df = df.drop_duplicates(subset="_hash")
    df = df.drop(columns=["_hash"])
    logger.info(f"   Дубликаттардан кейін: {len(df)}")

    # Тек белгілі label-дер
    valid_labels = [l for l in df[label_column].unique() if l in ALL_POSSIBLE_LABELS]
    if not valid_labels:
        raise ValueError("Датасетте танымал label-дер жоқ")
    df = df[df[label_column].isin(valid_labels)]
    logger.info(f"   Белгілі label-дермен: {len(df)}")

    # Аз үлгілі кластарды алып тастау
    label_counts = df[label_column].value_counts()
    low_classes = label_counts[label_counts < config.min_samples_per_class].index.tolist()
    if low_classes:
        logger.warning(f"   Жеткіліксіз үлгісі бар кластар өшірілді: {low_classes}")
        df = df[~df[label_column].isin(low_classes)]

    available_labels = sorted(df[label_column].unique())
    logger.info(f"✅ Тазартылған датасет: {len(df)} үлгі, {len(available_labels)} класс")
    return df, available_labels

def train_model(
    csv_path: str,
    config: TrainingConfig,
    text_column: str = "text",
    label_column: str = "label",
    language_column: Optional[str] = None,
):
    start_time = time.time()
    os.makedirs(config.output_dir, exist_ok=True)

    df, labels = load_and_clean_dataset(csv_path, config, text_column, label_column, language_column)
    if len(labels) < 2:
        raise ValueError(f"Кем дегенде 2 класс керек, табылды: {len(labels)}")

    label2id = {lab: i for i, lab in enumerate(labels)}
    id2label = {i: lab for lab, i in label2id.items()}

    # DataFrame-тен тізімдерге түрлендіру (қауіпсіз)
    X = df[text_column].tolist()
    y = df[label_column].tolist()

    # Stratified split
    try:
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=config.test_size, random_state=config.random_state, stratify=y
        )
    except ValueError:
        logger.warning("Стратификация сәтсіз, қарапайым бөлу қолданылады")
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=config.test_size, random_state=config.random_state
        )
    logger.info(f"🚂 Тренировка: {len(X_train)}, 🧪 Тест: {len(X_test)}")

    # Векторизатор + классификатор
    vect = TfidfVectorizer(
        max_features=config.max_features,
        ngram_range=config.ngram_range,
        min_df=config.min_df,
        max_df=config.max_df,
        sublinear_tf=config.sublinear_tf,
        stop_words=None if config.multilingual else "english",
        analyzer="char_wb" if config.multilingual else "word",
    )
    clf = LogisticRegression(
        C=config.C,
        max_iter=config.max_iter,
        class_weight=config.class_weight,
        solver=config.solver,
        random_state=config.random_state,
    )
    pipeline = Pipeline([("vect", vect), ("clf", clf)])

    # Hyperparameter tuning
    if config.tune_hyperparams:
        logger.info("🔧 Гиперпараметрлерді іздеу (Grid Search)...")
        param_grid = {
            "vect__max_features": [5000, 10000, 15000],
            "vect__ngram_range": [(1, 1), (1, 2), (1, 3)],
            "clf__C": [0.1, 1.0, 10.0],
        }
        grid = GridSearchCV(
            pipeline, param_grid, cv=3, scoring="f1_weighted", n_jobs=-1, verbose=1
        )
        grid.fit(X_train, y_train)
        pipeline = grid.best_estimator_
        logger.info(f"✅ Үздік параметрлер: {grid.best_params_}")
        logger.info(f"✅ CV F1: {grid.best_score_:.4f}")

    # Cross-validation (егер сұралса)
    cv_results = {}
    if config.use_cv and not config.tune_hyperparams:
        logger.info(f"🔄 {config.cv_folds}-fold кросс-валидация")
        skf = StratifiedKFold(n_splits=config.cv_folds, shuffle=True, random_state=config.random_state)
        for metric in ["accuracy", "f1_weighted"]:
            scores = cross_val_score(pipeline, X_train, y_train, cv=skf, scoring=metric, n_jobs=-1)
            cv_results[f"cv_{metric}_mean"] = float(scores.mean())
            cv_results[f"cv_{metric}_std"] = float(scores.std())
            logger.info(f"   {metric}: {scores.mean():.4f} ± {scores.std():.4f}")

    # Үйрету
    logger.info("🚀 Модель үйретілуде...")
    pipeline.fit(X_train, y_train)

    # Бағалау
    y_pred = pipeline.predict(X_test)
    test_acc = accuracy_score(y_test, y_pred)
    test_f1 = f1_score(y_test, y_pred, average="weighted", zero_division=0)
    test_prec = precision_score(y_test, y_pred, average="weighted", zero_division=0)
    test_rec = recall_score(y_test, y_pred, average="weighted", zero_division=0)

    logger.info("📊 Тест нәтижелері:")
    logger.info(f"   Accuracy: {test_acc:.4f}")
    logger.info(f"   F1 (weighted): {test_f1:.4f}")
    print(classification_report(y_test, y_pred, zero_division=0))

    # Сақтау
    model_path = Path(config.output_dir) / "classifier.joblib"
    labels_path = Path(config.output_dir) / "labels.json"
    joblib.dump({
        "pipeline": pipeline,
        "labels": labels,
        "label2id": label2id,
        "id2label": id2label,
        "config": asdict(config),
    }, model_path)
    with open(labels_path, "w", encoding="utf-8") as f:
        json.dump({"labels": labels, "id2label": id2label}, f, indent=2, ensure_ascii=False)

    # Топ-сөздер
    if hasattr(pipeline.named_steps["vect"], "get_feature_names_out"):
        feature_names = pipeline.named_steps["vect"].get_feature_names_out()
        coef = pipeline.named_steps['clf'].coef_
        top_features = {}
        for i, lab in enumerate(labels):
            indices = coef[i].argsort()[-config.top_n_features:][::-1]
            top_features[lab] = {feature_names[j]: float(coef[i][j]) for j in indices}
        with open(Path(config.output_dir) / "top_features.json", "w", encoding="utf-8") as f:
            json.dump(top_features, f, indent=2, ensure_ascii=False)
        logger.info("📊 Топ-сөздер сақталды")

    total_time = time.time() - start_time
    logger.info(f"✅ Оқыту аяқталды ({total_time:.1f} сек). Модель: {model_path}")

def main():
    parser = argparse.ArgumentParser(description="TF‑IDF классификаторды үйрету")
    parser.add_argument("--data", required=True, help="CSV файлы")
    parser.add_argument("--text-column", default="text", help="Мәтін бағанының аты")
    parser.add_argument("--label-column", default="label", help="Класс бағанының аты")
    parser.add_argument("--language-column", default=None, help="Тіл бағаны (міндетті емес)")
    parser.add_argument("--output-dir", default="models", help="Шығыс каталог")
    parser.add_argument("--max-features", type=int, default=5000)
    parser.add_argument("--ngram-range", type=int, nargs=2, default=[1, 2])
    parser.add_argument("--C", type=float, default=1.0)
    parser.add_argument("--multilingual", action="store_true", help="Көптілді режим (символдық n‑граммалар)")
    parser.add_argument("--cv", action="store_true", help="Кросс-валидация қосу")
    parser.add_argument("--cv-folds", type=int, default=5)
    parser.add_argument("--tune-params", action="store_true", help="Grid search арқылы параметрлерді іздеу")
    parser.add_argument("--top-n-features", type=int, default=50, help="Топ-сөздер саны")
    args = parser.parse_args()

    config = TrainingConfig(
        max_features=args.max_features,
        ngram_range=tuple(args.ngram_range),
        C=args.C,
        multilingual=args.multilingual,
        use_cv=args.cv,
        cv_folds=args.cv_folds,
        tune_hyperparams=args.tune_params,
        top_n_features=args.top_n_features,
        output_dir=args.output_dir,
    )
    try:
        train_model(
            csv_path=args.data,
            config=config,
            text_column=args.text_column,
            label_column=args.label_column,
            language_column=args.language_column,
        )
    except Exception as e:
        logger.exception("Оқыту кезінде қате")
        sys.exit(1)

if __name__ == "__main__":
    main()