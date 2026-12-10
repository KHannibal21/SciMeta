#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — компиляцияланған regex паттерндер
==============================================
Барлық паттерндер бір жерде, бір рет компиляцияланады.
EN / RU / KK үш тіліне де арналған.
"""

from __future__ import annotations

import re

from .config import ALL_LETTERS, CYRILLIC_LETTERS, KAZAKH_SPECIFIC_CHARS

# ============================================================================
# ТАҚЫРЫПТЫ ПРОПУСК ЕТУ
# ============================================================================
TITLE_SKIP_PATTERNS = [
    re.compile(r"^\s*(draft|preprint|submitted|accepted|published|typeset|prepared|compiled)\b", re.I),
    re.compile(r"^\s*(arxiv|biorxiv|medrxiv|ssrn|repec|chemrxiv)\b", re.I),
    re.compile(r"draft\s+version\s+\w+\s+\d{1,2},?\s+\d{4}", re.I),
    re.compile(r"(prepared|typeset)\s+using\b", re.I),
    re.compile(r"(©|\(c\)|copyright)\s*\d{4}", re.I),
    re.compile(r"^\s*(abstract|аннотация|аңдатпа|түйін|introduction|введение|кіріспе)\b", re.I),
    re.compile(r"^\s*(keywords?|кілт\s*сөздер|ключевые\s*слова|key\s*words)\b", re.I),
    re.compile(r"^\s*(summary|резюме|түйіндеме|қорытынды)\b", re.I),
    re.compile(r"^\s*(references|библиография|список\s+литературы|литература|әдебиеттер)\b", re.I),
    re.compile(r"^\s*(conclusion|заключение|қорытынды|acknowledg(e)?ments?)\b", re.I),
    re.compile(r"^\s*\d{1,2}\s+(january|february|march|april|may|june|july|august|september|october|november|december)", re.I),
    re.compile(r"^\s*(available\s+online|journal\s+of|ieee\s+transactions|proceedings\s+of)\b", re.I),
    re.compile(r"^\s*(elsevier|springer|mdpi|nature|science\s*direct|wiley|acm)\b", re.I),
    re.compile(r"^\s*(volume|vol\.|issue|pp\.|pages|doi|https?|www\.|received|accepted)\b", re.I),
    re.compile(r"^\s*(journal|proceedings|conference|transactions|letters)\b", re.I),
    re.compile(r"^\s*\\(?:title|author|date|maketitle|begin|end|documentclass|usepackage)\b", re.I),
    re.compile(r"^\s*%"),
    re.compile(r"^\s*\$\s*\d+"),
    re.compile(r"^\s*\d+\s*%"),
    re.compile(r"^\s*[-–—=*_]{2,}\s*$"),
    re.compile(r"^\s*\d+\s*$"),
]

# ============================================================================
# ABSTRACT
# ============================================================================
_ABSTRACT_HEAD = r"(?:ABSTRACT|Аннотация|АННОТАЦИЯ|Аңдатпа|АҢДАТПА|Түйін|SUMMARY|Summary|Резюме)"
_ABSTRACT_STOP = (
    r"(?:KEYWORDS?|Key\s*words|КЛЮЧЕВЫЕ\s*СЛОВА|Ключевые\s*слова|"
    r"КІЛТ\s*СӨЗДЕР|Кілт\s*сөздер|INTRODUCTION|ВВЕДЕНИЕ|Введение|КІРІСПЕ|Кіріспе|"
    r"1\s*[.\)]\s|I\.\s|INDEX\s+TERMS|CCS\s+CONCEPTS|ACKNOWLEDG)"
)

ABSTRACT_PATTERNS = [
    # Heading + newline + body, stop at next section
    re.compile(
        rf"(?:^|\n)[ \t]*{_ABSTRACT_HEAD}[ \t]*[:\-—.]*[ \t]*\n?"
        rf"([\s\S]{{100,4000}}?)"
        rf"(?=\n[ \t]*{_ABSTRACT_STOP}|\n[ \t]*\n[ \t]*\n|\Z)",
        re.I,
    ),
    # Inline "Abstract—text..." (IEEE style)
    re.compile(
        rf"(?:^|\n)[ \t]*{_ABSTRACT_HEAD}[ \t]*[—–\-:][ \t]*"
        rf"([\s\S]{{100,4000}}?)"
        rf"(?=\n[ \t]*{_ABSTRACT_STOP}|\n[ \t]*\n|\Z)",
        re.I,
    ),
]

LATEX_ABSTRACT_PATTERN = re.compile(
    r"\\begin\{abstract\}([\s\S]{80,4000}?)\\end\{abstract\}", re.I
)
LATEX_ABSTRACT_CMD_PATTERN = re.compile(r"\\abstract\s*\{([\s\S]{80,3000}?)\}", re.I)

INTRODUCTION_PATTERN = re.compile(
    r"(?:^|\n)[ \t]*(?:1\s*[.\)]\s*)?"
    r"(?:INTRODUCTION|ВВЕДЕНИЕ|Введение|КІРІСПЕ|Кіріспе)\b",
    re.I,
)

# ============================================================================
# АВТОРЛАР
# ============================================================================
AUTHOR_LABEL_PATTERNS = [
    re.compile(
        rf"(?:^|\n)[ \t]*(?:authors?|by|авторы?|автор|авторлар|written\s+by)"
        rf"[ \t]*[:\-—][ \t]*([^\n]{{5,300}})",
        re.I,
    ),
    re.compile(r"(?:^|\n)[ \t]*author\s*\(s\)[ \t]*[:\-][ \t]*([^\n]{5,300})", re.I),
]

AUTHOR_SPLIT_PATTERN = re.compile(
    r"\s*(?:,|;|&|\band\b|\bи\b|\bжәне\b|\bмен\b|\bпен\b|\bбен\b)\s*", re.I
)

ALL_CAPS_AUTHOR_PATTERN = re.compile(
    r"\b([A-Z][A-Z]{1,}(?:\s+[A-Z]\.?)?\s+[A-Z][A-Z]{1,}"
    r"(?:\s*,\s*[A-Z][A-Z]{1,}(?:\s+[A-Z]\.?)?\s+[A-Z][A-Z]{1,})*)\b"
)

CYRILLIC_AUTHOR_PATTERN = re.compile(
    rf"(?:^|\n)[ \t]*([{CYRILLIC_LETTERS}][а-яёіңүәғқөұһ]{{2,}}"
    rf"(?:\s+[А-ЯЁІҢҮӘҒҚӨҰҺ]\.?)?\s+"
    rf"[{CYRILLIC_LETTERS}][а-яёіңүәғқөұһ]{{2,}}"
    rf"(?:\s*,\s*[{CYRILLIC_LETTERS}][а-яёіңүәғқөұһ]{{2,}}"
    rf"(?:\s+[А-ЯЁІҢҮӘҒҚӨҰҺ]\.?)?\s+"
    rf"[{CYRILLIC_LETTERS}][а-яёіңүәғқөұһ]{{2,}})*)[ \t]*(?:\n|$)"
)

INITIALS_PATTERN = re.compile(rf"^[{ALL_LETTERS}]{{1,3}}\.?$")
NAME_TOKEN_PATTERN = re.compile(rf"^[{ALL_LETTERS}\-'.\s]+$")

AFFILIATION_MARKERS = re.compile(
    r"(email|@|институт|лаборатория|университ|faculty|department|laboratory|"
    r"institute|college|school|hospital|academy|алматы|астана|шымкент|"
    r"қарағанды|қазақстан|казахстан|назарбаев|научный|исследовательский|"
    r"кафедра|факультет|университеті|институты|орталығы|\bkz\b|\bru\b|\bedu\b)",
    re.I,
)

EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# ============================================================================
# DOI / YEAR / URL
# ============================================================================
DOI_PATTERNS = [
    re.compile(r"(?:doi|DOI)[ \t]*[:=]?[ \t]*(10\.\d{4,9}/[^\s)\"'<>\]]+)", re.I),
    re.compile(r"doi\.org/(10\.\d{4,9}/[^\s)\"'<>\]]+)", re.I),
    re.compile(r"\\(?:url|href)\s*\{https?://(?:dx\.)?doi\.org/(10\.\d{4,9}/[^\s}\"'<>]+)\}", re.I),
    re.compile(r"\b(10\.\d{4,9}/[^\s)\"'<>\]]+)"),
]
DOI_VALID_PATTERN = re.compile(r"^10\.\d{4,9}/\S+$")

ARXIV_ID_PATTERN = re.compile(
    r"(?:arxiv[:\s]*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7})",
    re.I,
)

YEAR_PATTERN = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
YEAR_CONTEXT_PATTERN = re.compile(
    r"(?:©|\(c\)|copyright|received|accepted|published|опубликован|"
    r"жарияланған|қабылданған|принят)[^\n]{0,40}?\b(19[5-9]\d|20[0-4]\d)\b",
    re.I,
)

URL_PATTERN = re.compile(r"https?://[^\s<>\"')\]]+", re.I)

# ============================================================================
# БӨЛІМДЕР
# ============================================================================
NUMBERED_SECTION_PATTERN = re.compile(
    rf"(?:^|\n)[ \t]*(\d{{1,2}}(?:\.\d{{1,2}}){{0,3}})[.)]?[ \t]+"
    rf"([A-ZА-ЯЁӘІҢҒҮҚӨҰҺ][^\n]{{3,100}})"
)
ROMAN_SECTION_PATTERN = re.compile(
    r"(?:^|\n)[ \t]*([IVX]{1,6})[.)][ \t]+([A-ZА-ЯЁ][^\n]{3,100})"
)
UNNUMBERED_SECTION_PATTERN = re.compile(
    r"(?:^|\n)[ \t]*(ABSTRACT|INTRODUCTION|RELATED\s+WORK|BACKGROUND|"
    r"METHODOLOGY|METHODS?|EXPERIMENTS?|RESULTS?|DISCUSSION|CONCLUSIONS?|"
    r"REFERENCES|ACKNOWLEDGEMENTS?|APPENDIX|"
    r"ВВЕДЕНИЕ|МЕТОДЫ?|РЕЗУЛЬТАТЫ|ОБСУЖДЕНИЕ|ЗАКЛЮЧЕНИЕ|ЛИТЕРАТУРА|"
    r"КІРІСПЕ|ӘДІСТЕР|НӘТИЖЕЛЕР|ҚОРЫТЫНДЫ|ӘДЕБИЕТТЕР)[ \t]*(?:\n|$)",
    re.I,
)

# ============================================================================
# КІЛТ СӨЗДЕР
# ============================================================================
KEYWORDS_PATTERN = re.compile(
    r"(?:^|\n)[ \t]*(?:keywords?|key\s*words|index\s+terms|"
    r"кілт(?:тік)?\s*сөздер?|ключевые\s*слова?)"
    r"[ \t]*[:\-—.]?[ \t]*([^\n]{5,500})",
    re.I,
)
KEYWORD_SPLIT_PATTERN = re.compile(
    r"\s*(?:[,;•·|]|\band\b|\bи\b|\bжәне\b)\s*", re.I
)

# ============================================================================
# ӘДЕБИЕТТЕР
# ============================================================================
REF_HEADER_PATTERNS = [
    re.compile(r"(?:^|\n)[ \t]*(?:\d+[.)]\s*)?(?:REFERENCES|BIBLIOGRAPHY|WORKS\s+CITED|LITERATURE)\b", re.I),
    re.compile(r"(?:^|\n)[ \t]*(?:СПИСОК\s+ЛИТЕРАТУРЫ|ЛИТЕРАТУРА|БИБЛИОГРАФИЯ|БИБЛИОГРАФИЧЕСКИЙ\s+СПИСОК)\b", re.I),
    re.compile(r"(?:^|\n)[ \t]*(?:ПАЙДАЛАНЫЛҒАН\s+ӘДЕБИЕТТЕР|ӘДЕБИЕТТЕР(?:\s+ТІЗІМІ)?|ҚОЛДАНЫЛҒАН\s+ӘДЕБИЕТТЕР)\b", re.I),
]

REF_ITEM_START_PATTERN = re.compile(
    r"^\s*(?:[\[\(]?\d{1,3}[\]\)\.]|\d{1,3}[a-z]?\.)\s+"
)
BIBITEM_PATTERN = re.compile(r"^\s*\\bibitem(?:\[[^\]]*\])?(?:\{[^}]*\})?")
REF_SECTION_END_PATTERN = re.compile(
    r"^\s*(?:APPENDIX|ПРИЛОЖЕНИЕ|ҚОСЫМША|ACKNOWLEDG(E)?MENT|SUPPLEMENTARY)", re.I
)

REFERENCE_LIKELIHOOD_PATTERN = re.compile(
    r"(?:(?:19[5-9]\d|20[0-4]\d)|\bdoi\b|\bISBN\b|\bISSN\b|arXiv|"
    r"[Pp]p?\.\s*\d+|[Vv]ol\.?\s*\d+|\bet\s+al\.?|\(eds?\.?\)|"
    r"[A-Z][a-z]+,\s+[A-Z]\.|[А-ЯЁ][а-яё]+,\s+[А-ЯЁ]\.)"
)
INITIALS_PAIR_PATTERN = re.compile(rf"[{ALL_LETTERS}]\.\s*[{ALL_LETTERS}]\.")
BRACKET_REF_PATTERN = re.compile(
    rf"[\[\(](\d{{1,3}})[\]\)]\s*([A-ZА-ЯЁІҢҮӘҒҚӨҰҺ][^\n]{{25,600}})"
)

REF_ABBREVIATIONS = (
    "et al.", "e.g.", "i.e.", "cf.", "vs.", "etc.", "Vol.", "vol.",
    "No.", "no.", "pp.", "Pp.", "Ed.", "Eds.", "eds.", "Ibid.", "ibid.",
    "Fig.", "Sec.", "Ch.", "Dr.", "Prof.", "J.", "Proc.", "Trans.",
)

# ============================================================================
# ТІЛ АНЫҚТАУ
# ============================================================================
KAZAKH_CHARS_PATTERN = re.compile(rf"[{''.join(sorted(KAZAKH_SPECIFIC_CHARS))}]")
CYRILLIC_PATTERN = re.compile(r"[а-яёА-ЯЁ]")
LATIN_PATTERN = re.compile(r"[a-zA-Z]")
CJK_PATTERN = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
ARABIC_PATTERN = re.compile(r"[\u0600-\u06ff]")

# Kazakh-specific function words (қазақ тілін растау үшін)
KAZAKH_MARKER_WORDS = re.compile(
    r"\b(?:және|үшін|бойынша|арқылы|болып|табылады|көрсетеді|"
    r"нәтижесінде|зерттеу|мақала|жұмыс|деректер|әдіс)\b", re.I
)
RUSSIAN_MARKER_WORDS = re.compile(
    r"\b(?:и|в|на|для|который|является|показывает|результаты|"
    r"исследование|статья|работа|данные|метод)\b", re.I
)

# ============================================================================
# XML / BibTeX escaping
# ============================================================================
BIBTEX_SPECIAL = re.compile(r"([&%$#_{}~^\\])")
XML_SPECIAL = re.compile(r"[&<>\"]")


__all__ = [
    "TITLE_SKIP_PATTERNS", "ABSTRACT_PATTERNS", "LATEX_ABSTRACT_PATTERN",
    "LATEX_ABSTRACT_CMD_PATTERN", "INTRODUCTION_PATTERN",
    "AUTHOR_LABEL_PATTERNS", "AUTHOR_SPLIT_PATTERN", "ALL_CAPS_AUTHOR_PATTERN",
    "CYRILLIC_AUTHOR_PATTERN", "INITIALS_PATTERN", "NAME_TOKEN_PATTERN",
    "AFFILIATION_MARKERS", "EMAIL_PATTERN",
    "DOI_PATTERNS", "DOI_VALID_PATTERN", "ARXIV_ID_PATTERN",
    "YEAR_PATTERN", "YEAR_CONTEXT_PATTERN", "URL_PATTERN",
    "NUMBERED_SECTION_PATTERN", "ROMAN_SECTION_PATTERN", "UNNUMBERED_SECTION_PATTERN",
    "KEYWORDS_PATTERN", "KEYWORD_SPLIT_PATTERN",
    "REF_HEADER_PATTERNS", "REF_ITEM_START_PATTERN", "BIBITEM_PATTERN",
    "REF_SECTION_END_PATTERN", "REFERENCE_LIKELIHOOD_PATTERN",
    "INITIALS_PAIR_PATTERN", "BRACKET_REF_PATTERN", "REF_ABBREVIATIONS",
    "KAZAKH_CHARS_PATTERN", "CYRILLIC_PATTERN", "LATIN_PATTERN",
    "CJK_PATTERN", "ARABIC_PATTERN",
    "KAZAKH_MARKER_WORDS", "RUSSIAN_MARKER_WORDS",
    "BIBTEX_SPECIAL", "XML_SPECIAL",
]