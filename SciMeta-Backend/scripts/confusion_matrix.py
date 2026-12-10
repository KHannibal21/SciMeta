#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Екі классификатордың қате матрицасын құру — ҚАЙТА ОҚЫТУСЫЗ.
Дәл сол бөліністі қалпына келтіру үшін оқыту скрипттерінің
өз функциялары импортталады.

Қолдану (backend/ ішінен):
    python scripts/confusion_matrix.py --model tfidf
    python scripts/confusion_matrix.py --model bert
    python scripts/confusion_matrix.py --model both
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import confusion_matrix, accuracy_score, f1_score
from sklearn.model_selection import train_test_split

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

OUT = BASE / "models" / "_cm"
OUT.mkdir(parents=True, exist_ok=True)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod          # dataclass + PEP 563 үшін МІНДЕТТІ
    spec.loader.exec_module(mod)
    return mod


def canonical_labels(y) -> list[str]:
    present = set(y)
    try:
        from app.nlp.config import DEFAULT_LABELS
        order = [l for l in DEFAULT_LABELS if l in present]
        extra = sorted(present - set(order))
        return order + extra
    except Exception:
        return sorted(present)


def save_and_plot(y_true, y_pred, labels, tag, title, ref_metrics=None):
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    acc = accuracy_score(y_true, y_pred)
    f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)

    pd.DataFrame(cm, index=labels, columns=labels).to_csv(
        OUT / f"cm_{tag}.csv", encoding="utf-8-sig")
    np.savetxt(OUT / f"cm_{tag}_raw.csv", cm, fmt="%d", delimiter=",")

    row = cm.sum(axis=1, keepdims=True)
    cmn = np.divide(cm, row, out=np.zeros_like(cm, dtype=float), where=row != 0)

    for data, name, fmt, cmap in (
        (cm,  f"cm_{tag}.png",      "d",    "Blues"),
        (cmn, f"cm_{tag}_norm.png", ".2f",  "Purples"),
    ):
        fig, ax = plt.subplots(figsize=(13, 11))
        im = ax.imshow(data, cmap=cmap)
        ax.set_xticks(range(len(labels)))
        ax.set_yticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=90, fontsize=9)
        ax.set_yticklabels(labels, fontsize=9)
        ax.set_xlabel("Болжанған санат", fontsize=11)
        ax.set_ylabel("Нақты санат", fontsize=11)
        ax.set_title(f"{title}\naccuracy={acc:.4f}   macro-F1={f1:.4f}", fontsize=13)
        thresh = data.max() / 2.0
        for i in range(len(labels)):
            for j in range(len(labels)):
                v = data[i, j]
                txt = format(int(v), fmt) if fmt == "d" else format(v, fmt)
                if fmt == "d" and v == 0:
                    txt = "·"
                ax.text(j, i, txt, ha="center", va="center", fontsize=7,
                        color="white" if v > thresh else "black")
        fig.colorbar(im, ax=ax, shrink=0.8)
        fig.tight_layout()
        fig.savefig(OUT / name, dpi=200)
        plt.close(fig)

    print(f"\n=== {tag.upper()} ===")
    print(f"  үлгілер: {len(y_true)}   дұрыс: {int(cm.trace())}   қате: {len(y_true)-int(cm.trace())}")
    print(f"  accuracy = {acc:.7f}   macro-F1 = {f1:.7f}")
    if ref_metrics and ref_metrics.exists():
        m = json.loads(ref_metrics.read_text(encoding="utf-8"))
        ref_acc = m.get("accuracy", m.get("eval_accuracy"))
        ref_f1 = m.get("f1_macro", m.get("eval_f1_macro"))
        if ref_acc is not None:
            ok = abs(acc - ref_acc) < 1e-6
            print(f"  metrics.json accuracy = {ref_acc:.7f}  → {'СӘЙКЕС ✓' if ok else 'СӘЙКЕС ЕМЕС ✗'}")
            print(f"  metrics.json macro-F1 = {ref_f1:.7f}")
            if not ok:
                print("  ⚠️ Бөлініс сәйкес емес: preprocess/seed/length параметрлерін тексеріңіз")
    print(f"  сақталды: {OUT}")
    return cm


def build_tfidf():
    tc = load_module("tc_mod", BASE / "scripts" / "train_classifier.py")
    cfg = tc.TrainingConfig(preprocess="plain", allow_spacy=False)
    csv = BASE / "data" / "train_final.csv"

    df, labels = tc.load_and_clean_dataset(str(csv), cfg)
    prep = tc.Preprocessor(cfg.preprocess, allow_spacy=False)
    X, y, langs = [], [], []
    for text, lang, lab in zip(df[cfg.text_column].tolist(),
                               df["_lang"].tolist(),
                               df[cfg.label_column].tolist()):
        p = prep(text, lang)
        if p.strip():
            X.append(p); y.append(lab); langs.append(lang)

    _, X_te, _, y_te, _, _ = train_test_split(
        X, y, langs, test_size=cfg.test_size,
        random_state=cfg.random_state, stratify=y)

    import joblib
    payload = joblib.load(BASE / "models" / "classifier.joblib")
    y_pr = payload["pipeline"].predict(X_te)
    order = canonical_labels(y_te)
    return y_te, list(y_pr), order, BASE / "models" / "metrics.json"


def build_bert():
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification

    tb = load_module("tb_mod", BASE / "scripts" / "train_bert_classifier.py")
    cfg = tb.TrainingConfig(language_column="language")
    csv = BASE / "data" / "train_final.csv"

    df, labels = tb.load_and_clean_dataset(str(csv), cfg)
    _, val_ds, _, id2label, _ = tb.prepare_datasets(df, labels, cfg)

    mdir = BASE / "models" / "bert_classifier"
    tok = AutoTokenizer.from_pretrained(str(mdir))
    model = AutoModelForSequenceClassification.from_pretrained(str(mdir)).eval()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(dev)

    texts = list(val_ds["text"])
    y_true = [id2label[int(i)] for i in val_ds["labels"]]
    preds = []
    with torch.no_grad():
        for i in range(0, len(texts), 16):
            enc = tok(texts[i:i+16], padding=True, truncation=True,
                      max_length=384, return_tensors="pt").to(dev)
            preds.extend(model(**enc).logits.argmax(-1).tolist())
    y_pr = [id2label[int(i)] for i in preds]
    return y_true, y_pr, canonical_labels(y_true), mdir / "metrics.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["tfidf", "bert", "both"], default="both")
    a = ap.parse_args()

    if a.model in ("tfidf", "both"):
        yt, yp, lb, ref = build_tfidf()
        save_and_plot(yt, yp, lb, "tfidf", "TF-IDF + Logistic Regression", ref)

    if a.model in ("bert", "both"):
        yt, yp, lb, ref = build_bert()
        save_and_plot(yt, yp, lb, "bert", "XLM-RoBERTa (fine-tuned)", ref)


if __name__ == "__main__":
    main()