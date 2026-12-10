#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — мәтін утилиталары
================================

ЕҢ МАҢЫЗДЫ ТҮЗЕТУ:
    Ескі `safe_text()` барлық \\s+ → " " ауыстырды, яғни ЖОЛ ҮЗІЛІСТЕРІН ЖОЙДЫ.
    Содан кейін abstract/sections/references паттерндері (олар `(?:^|\\n)`
    талап етеді) ешқашан сәйкес келмеді.

    Жаңа нұсқа: `preserve_lines=True` әдепкі → тек көлденең бос орындар
    қалыпқа келтіріледі, құрылым сақталады.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .config import ALL_LETTERS, settings

# ============================================================================
# UNICODE ҚАЛЫПҚА КЕЛТІРУ
# ============================================================================
_LIGATURES: Dict[str, str] = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
    "\u0132": "IJ", "\u0133": "ij", "\u0152": "OE", "\u0153": "oe",
}

_INVISIBLE = (
    "\u00ad"                        # soft hyphen
    "\u200b\u200c\u200d\u200e\u200f"  # zero-width / direction marks
    "\u2060\ufeff\u180e"            # word joiner / BOM
)

_SPACES: Dict[str, str] = {
    "\u00a0": " ", "\u1680": " ", "\u2000": " ", "\u2001": " ",
    "\u2002": " ", "\u2003": " ", "\u2004": " ", "\u2005": " ",
    "\u2006": " ", "\u2007": " ", "\u2008": " ", "\u2009": " ",
    "\u200a": " ", "\u202f": " ", "\u205f": " ", "\u3000": " ",
}

_DASHES: Dict[str, str] = {
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-",
}

_QUOTES: Dict[str, str] = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
}

_CHAR_MAP: Dict[int, Optional[str]] = {}
for _src, _dst in {**_LIGATURES, **_SPACES, **_DASHES, **_QUOTES}.items():
    _CHAR_MAP[ord(_src)] = _dst
for _ch in _INVISIBLE:
    _CHAR_MAP[ord(_ch)] = None

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_HSPACE_RE = re.compile(r"[^\S\n]+")
_ALLSPACE_RE = re.compile(r"\s+")
_TRAILING_HSPACE_RE = re.compile(r"[^\S\n]+\n")
_LEADING_HSPACE_RE = re.compile(r"\n[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def normalize_unicode(text: str) -> str:
    """NFC + лигатуралар + көрінбейтін таңбалар + бірыңғай тырнақшалар."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_CHAR_MAP)
    return _CONTROL_RE.sub("", text)


def normalize_whitespace(text: str, preserve_lines: bool = True) -> str:
    """
    Бос орындарды қалыпқа келтіру.

    preserve_lines=True  → жол үзілістері САҚТАЛАДЫ (құрылымдық талдау үшін)
    preserve_lines=False → барлығы бір жолға (классификация/эмбеддинг үшін)
    """
    if not text:
        return ""
    if preserve_lines:
        text = _HSPACE_RE.sub(" ", text)
        text = _TRAILING_HSPACE_RE.sub("\n", text)
        text = _LEADING_HSPACE_RE.sub("\n", text)
        text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    else:
        text = _ALLSPACE_RE.sub(" ", text)
    return text.strip()


def prepare_text(text: str, preserve_lines: bool = True) -> str:
    """Толық нормализация: unicode + бос орындар."""
    return normalize_whitespace(normalize_unicode(text), preserve_lines=preserve_lines)


def truncate_at_word(text: str, max_length: int) -> str:
    """Сөз шекарасы бойынша қысқарту (ортасынан кеспейді)."""
    if not text or len(text) <= max_length:
        return text or ""
    cut = text[:max_length]
    space = cut.rfind(" ")
    if space > max_length * 0.6:
        cut = cut[:space]
    return cut.rstrip()


def safe_text(
    text: str,
    max_length: int = settings.MAX_TEXT_LENGTH,
    preserve_lines: bool = True,
) -> str:
    """
    Негізгі қауіпсіз мәтін дайындау.

    ЕСКЕРТУ: әдепкі preserve_lines=True. Ескі нұсқада False болған,
    сол себепті барлық құрылымдық паттерндер істен шыққан.
    """
    if not text:
        return ""
    cleaned = prepare_text(text, preserve_lines=preserve_lines)
    return truncate_at_word(cleaned, max_length)


def flatten(text: str, max_length: Optional[int] = None) -> str:
    """Бір жолға түсіру (классификация / эмбеддинг / іздеу үшін)."""
    flat = normalize_whitespace(normalize_unicode(text), preserve_lines=False)
    return truncate_at_word(flat, max_length) if max_length else flat


# ============================================================================
# LATEX ТАЗАЛАУ (құрылымды сақтай отырып)
# ============================================================================
_LATEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_LATEX_INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)(?:[^$\\]|\\.)*\$(?!\$)")
_LATEX_DISPLAY_MATH_RE = re.compile(r"\$\$[\s\S]*?\$\$")
_LATEX_ENV_MATH_RE = re.compile(
    r"\\begin\{(equation|align|gather|multline|displaymath|eqnarray)\*?\}[\s\S]*?"
    r"\\end\{\1\*?\}"
)
_LATEX_CMD_WITH_ARG_RE = re.compile(r"\\[a-zA-Z]+\*?\{([^{}]*)\}")
_LATEX_CMD_EMPTY_RE = re.compile(r"\\[a-zA-Z]+\*?\{\}")
_LATEX_BARE_CMD_RE = re.compile(
    r"\\(?:textbf|textit|textrm|textsc|emph|underline|hline|vspace|hspace|"
    r"newpage|noindent|centering|raggedright|small|large|Large|normalsize|"
    r"footnotesize|scriptsize|tiny|bfseries|itshape|rmfamily)\b"
)
_LATEX_STRUCT_CMD_RE = re.compile(
    r"^\s*\\(?:documentclass|usepackage|begin|end|maketitle|tableofcontents|"
    r"bibliographystyle|bibliography|newcommand|renewcommand|setlength)\b[^\n]*",
    re.MULTILINE,
)
_LATEX_ESCAPES = {
    "\\%": "%", "\\$": "$", "\\&": "&", "\\#": "#", "\\_": "_",
    "\\{": "{", "\\}": "}", "\\~": "~", "\\^": "^", "\\\\": "\n",
}


def clean_latex(text: str, preserve_lines: bool = True) -> str:
    """
    LaTeX артефактілерін тазалау.

    ТҮЗЕТУ: ескі нұсқа соңында `\\s+ → " "` жасап, жол үзілістерін жоятын.
    """
    if not text:
        return ""
    text = normalize_unicode(text)
    text = _LATEX_COMMENT_RE.sub("", text)
    text = _LATEX_STRUCT_CMD_RE.sub("", text)
    text = _LATEX_ENV_MATH_RE.sub(" ", text)
    text = _LATEX_DISPLAY_MATH_RE.sub(" ", text)
    text = _LATEX_INLINE_MATH_RE.sub(" ", text)

    # \textbf{X} → X (ішкі қабаттар үшін 3 проход)
    for _ in range(3):
        new_text = _LATEX_CMD_WITH_ARG_RE.sub(r"\1", text)
        new_text = _LATEX_CMD_EMPTY_RE.sub("", new_text)
        if new_text == text:
            break
        text = new_text

    text = _LATEX_BARE_CMD_RE.sub("", text)
    for src, dst in _LATEX_ESCAPES.items():
        text = text.replace(src, dst)

    return normalize_whitespace(text, preserve_lines=preserve_lines)


# ============================================================================
# OCR АРТЕФАКТІЛЕРІ (ҚАУІПСІЗ нұсқа)
# ============================================================================
def collapse_spaced_lines(text: str) -> str:
    """
    'R E A S O N I N G' → 'REASONING'.

    ТҮЗЕТУ: ескі нұсқа кез келген 3+ әріп тізбегін склеивалды,
    орыс предлогтарын бүлдіретін ('он и в самом' → 'он ивс самом').
    Жаңа нұсқа: тек ТОЛЫҚ жол бір таңбалы әріптерден тұрса ғана.
    """
    if not text:
        return text
    out: List[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        tokens = stripped.split()
        if len(tokens) >= 4 and all(len(t) == 1 and t.isalpha() for t in tokens):
            indent = line[: len(line) - len(line.lstrip())]
            out.append(indent + "".join(tokens))
        else:
            out.append(line)
    return "\n".join(out)


_HYPHEN_PREFIXES = frozenset({
    "self", "non", "pre", "post", "multi", "cross", "inter", "intra",
    "anti", "semi", "sub", "super", "trans", "cis", "co", "de", "re",
    "un", "well", "ill", "high", "low", "long", "short", "state", "end",
    "user", "data", "model", "fine", "few", "zero", "one", "two",
})
_HYPHEN_BREAK_RE = re.compile(
    rf"([{ALL_LETTERS}]+)-\n([{ALL_LETTERS}]+)"
)


def dehyphenate(text: str) -> str:
    """
    Тасымалданған сөздерді біріктіру, нақты дефистерді сақтау.
    'self-\\nattention' → 'self-attention' (дефис қалады)
    'computa-\\ntional' → 'computational'
    """
    if not text or "-" not in text:
        return text

    def _repl(match: re.Match) -> str:
        left, right = match.group(1), match.group(2)
        if left.lower() in _HYPHEN_PREFIXES:
            return f"{left}-{right}"
        if right[:1].isupper():
            return f"{left}-{right}"
        return f"{left}{right}"

    return _HYPHEN_BREAK_RE.sub(_repl, text)


def repair_ocr_artifacts(text: str) -> str:
    """Қауіпсіз OCR жөндеу: тек дефисация + spaced-line collapse."""
    if not text:
        return text
    text = dehyphenate(text)
    text = collapse_spaced_lines(text)
    return text


# ============================================================================
# ҚАЙТАЛАНАТЫН HEADER / FOOTER
# ============================================================================
_PURE_NUMBER_RE = re.compile(r"^\s*(?:\d{1,4}|[ivxlcdm]{1,7})\s*$", re.IGNORECASE)
_PAGE_LABEL_RE = re.compile(
    r"^\s*(?:page|стр\.?|бет)\s*\d+(?:\s*(?:of|из|/|–|-)\s*\d+)?\s*$",
    re.IGNORECASE,
)


def strip_running_lines(pages: Sequence[str], min_pages: int = 4) -> List[str]:
    """
    Қайталанатын колонтитулдарды алып тастау.
    Бірінші беттегі тақырып жойылмайды (ол бір рет қана кездеседі).
    """
    if len(pages) < min_pages:
        return list(pages)

    edge_counter: Counter = Counter()
    for page in pages:
        lines = [ln.strip() for ln in page.split("\n") if ln.strip()]
        if not lines:
            continue
        edges = lines[:2] + lines[-2:]
        for line in set(edges):
            if 3 <= len(line) <= 120:
                edge_counter[line] += 1

    threshold = max(3, int(len(pages) * 0.6))
    boilerplate = {ln for ln, cnt in edge_counter.items() if cnt >= threshold}

    cleaned: List[str] = []
    for page in pages:
        lines = page.split("\n")
        total = len(lines)
        kept: List[str] = []
        for idx, line in enumerate(lines):
            stripped = line.strip()
            at_edge = idx < 2 or idx >= total - 2
            if at_edge and stripped:
                if stripped in boilerplate:
                    continue
                if _PURE_NUMBER_RE.match(stripped) or _PAGE_LABEL_RE.match(stripped):
                    continue
            kept.append(line)
        cleaned.append("\n".join(kept))
    return cleaned


# ============================================================================
# СӨЙЛЕМДЕР / АБЗАЦТАР
# ============================================================================
_ABBREV_GUARD = (
    "et al.", "e.g.", "i.e.", "cf.", "vs.", "etc.", "Fig.", "Eq.", "Ref.",
    "Vol.", "No.", "pp.", "Dr.", "Prof.", "Mr.", "Ms.", "St.", "approx.",
    "т.б.", "т.с.с.", "ж.т.б.", "см.", "рис.", "табл.",
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-ZА-ЯЁӘІҢҒҮҚӨҰҺ\"'(])")


def split_sentences(text: str) -> List[str]:
    """Сөйлемдерге бөлу (қысқартуларды қорғап)."""
    if not text:
        return []
    guarded = text
    placeholders: Dict[str, str] = {}
    for i, abbr in enumerate(_ABBREV_GUARD):
        token = f"\x01AB{i}\x01"
        placeholders[token] = abbr
        guarded = guarded.replace(abbr, token)
    parts = _SENTENCE_SPLIT_RE.split(guarded)
    result: List[str] = []
    for part in parts:
        for token, abbr in placeholders.items():
            part = part.replace(token, abbr)
        part = part.strip()
        if part:
            result.append(part)
    return result


def split_paragraphs(text: str) -> List[str]:
    """Бос жолмен бөлінген абзацтар."""
    if not text:
        return []
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def nonempty_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


def head_lines(text: str, count: int) -> List[str]:
    """Алғашқы N бос емес жол."""
    return nonempty_lines(text)[:count]


# ============================================================================
# КӨМЕКШІ ПРЕДИКАТТАР
# ============================================================================
def word_count(text: str) -> int:
    return len(text.split()) if text else 0


def has_cyrillic(text: str) -> bool:
    return bool(re.search(r"[а-яёА-ЯЁ]", text))


def digit_ratio(text: str) -> float:
    if not text:
        return 0.0
    digits = sum(1 for c in text if c.isdigit())
    return digits / len(text)


def uppercase_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c.isupper()) / len(letters)


def title_case_ratio(text: str) -> float:
    words = [w for w in text.split() if w and w[0].isalpha()]
    if not words:
        return 0.0
    good = sum(1 for w in words if w[0].isupper() and (len(w) == 1 or w[1:].islower()))
    return good / len(words)


def dedupe_preserve_order(items: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


__all__ = [
    "normalize_unicode", "normalize_whitespace", "prepare_text",
    "truncate_at_word", "safe_text", "flatten", "clean_latex",
    "collapse_spaced_lines", "dehyphenate", "repair_ocr_artifacts",
    "strip_running_lines", "split_sentences", "split_paragraphs",
    "nonempty_lines", "head_lines", "word_count", "has_cyrillic",
    "digit_ratio", "uppercase_ratio", "title_case_ratio",
    "dedupe_preserve_order",
]