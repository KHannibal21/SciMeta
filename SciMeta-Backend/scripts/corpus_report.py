#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Корпус статистикасын қайта есептеу — файлдарды ӨЗГЕРТПЕЙДІ."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent.parent
D = BASE / "data"
LANGS = ("en", "ru", "kk")
ORDER = ["Computer Science", "Artificial Intelligence", "Machine Learning",
         "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
         "Mathematics", "Social Sciences", "Economics", "Education"]


def read(rel):
    p = D / rel
    if not p.exists():
        print(f"  ⚠️ табылмады: {rel}")
        return None
    return pd.read_csv(p, encoding="utf-8-sig", on_bad_lines="skip")


def col(df, *names):
    for n in names:
        if n in df.columns:
            return n
    return None


def line(t=""):
    print(t)


def main():
    W = 66
    line("=" * W)
    line("  SciMeta — КОРПУС СТАТИСТИКАСЫ (тексеру есебі)")
    line(f"  Күні: {datetime.now():%Y-%m-%d %H:%M:%S}")
    line("=" * W)

    # 1 — бастапқы корпус
    line("\n[1] Бастапқы корпус — data/arxiv_dataset.csv")
    en = read("arxiv_dataset.csv")
    if en is not None:
        lab = col(en, "label")
        line(f"    Жолдар          : {len(en):>7,}".replace(",", " "))
        line(f"    Санаттар        : {en[lab].nunique():>7}")
        line(f"    Бағандар        : {len(en.columns):>7}")

    # 2 — аудармалар
    for lg in ("ru", "kk"):
        line(f"\n[2.{lg}] Аударма — data/translated/arxiv_dataset_{lg}.csv")
        tr = read(f"translated/arxiv_dataset_{lg}.csv")
        if tr is None:
            continue
        st = col(tr, "status", "translation_status")
        line(f"    Жолдар (шикі)   : {len(tr):>7,}".replace(",", " "))
        if st:
            vc = tr[st].fillna("—").value_counts().to_dict()
            for k in ("ok", "partial", "fallback"):
                if k in vc:
                    line(f"    {k:<15} : {vc[k]:>7,}".replace(",", " "))
            ok = int(vc.get("ok", 0))
            line(f"    Жарамды (ok)    : {ok:>7,}".replace(",", " "))
            line(f"    Сапа            : {ok / len(tr) * 100:>6.2f} %")
        else:
            line("    status бағаны жоқ")

    # 3 — біріктірілген жиын
    line("\n[3] Оқыту жиыны — data/train_final.csv")
    tf = read("train_final.csv")
    if tf is not None:
        lab, lng = col(tf, "label"), col(tf, "language")
        line(f"    Жолдар          : {len(tf):>7,}".replace(",", " "))
        cnt = tf[lng].value_counts().to_dict()
        line("    Тілдер          : " +
             "  ".join(f"{k}={cnt.get(k, 0)}" for k in LANGS))
        line("\n    Санат × тіл:")
        line(f"      {'Санат':<26}{'en':>6}{'ru':>6}{'kk':>6}{'Σ':>7}")
        line("      " + "-" * 51)
        tot = {k: 0 for k in LANGS}
        for L in ORDER:
            sub = tf[tf[lab] == L]
            if sub.empty:
                continue
            c = sub[lng].value_counts().to_dict()
            row = [int(c.get(k, 0)) for k in LANGS]
            for k, v in zip(LANGS, row):
                tot[k] += v
            line(f"      {L:<26}{row[0]:>6}{row[1]:>6}{row[2]:>6}{sum(row):>7}")
        line("      " + "-" * 51)
        line(f"      {'БАРЛЫҒЫ':<26}{tot['en']:>6}{tot['ru']:>6}"
             f"{tot['kk']:>6}{sum(tot.values()):>7}")

    # 4 — wide формат
    line("\n[4] Wide формат — data/train_final_wide.csv")
    wd = read("train_final_wide.csv")
    if wd is not None:
        line(f"    Жолдар          : {len(wd):>7,}".replace(",", " "))
        line(f"    Бағандар        : {len(wd.columns):>7}")
        mask = None
        for c in ("text", "text_ru", "text_kk"):
            if c in wd.columns:
                m = wd[c].fillna("").astype(str).str.strip().str.len() >= 80
                mask = m if mask is None else (mask & m)
        if mask is not None:
            n = int(mask.sum())
            line(f"    Толық параллель : {n:>7,}".replace(",", " "))
            line(f"    6 бағыт × жұп   : {n * 6:>7,}".replace(",", " "))

    # 5 — манифест
    mf = D / "train_final.manifest.json"
    if mf.exists():
        line("\n[5] Манифест — data/train_final.manifest.json")
        m = json.loads(mf.read_text(encoding="utf-8"))
        for k in ("long_rows", "wide_rows", "parallel_full", "labels_present"):
            if k in m:
                v = m[k]
                line(f"    {k:<16}: {len(v) if isinstance(v, list) else v}")

    line("\n" + "=" * W)
    line("  Есеп аяқталды. Файлдар өзгертілмеді (read-only).")
    line("=" * W)


if __name__ == "__main__":
    main()