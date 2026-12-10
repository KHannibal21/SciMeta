#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — метадеректер экспорты
====================================

ЖАҚСАРТУЛАР:
    ✅ XML толық escaping (ElementTree / saxutils) — "&" бұзбайды
    ✅ BibTeX арнайы таңбалар экрандалады (& % $ # _ { } ~ ^ \\)
    ✅ Тақырып регистрі қос фигуралық жақшамен қорғалады
    ✅ Цитата кілті: фамилия + жыл + тақырыптың бірінші сөзі
    ✅ RIS қосылды (Zotero / Mendeley / EndNote)
    ✅ Бірыңғай export_metadata() диспетчері
"""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

from .patterns import BIBTEX_SPECIAL

logger = logging.getLogger(__name__)

_BIBTEX_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

_STOPWORDS_KEY = frozenset({
    "a", "an", "the", "on", "of", "for", "in", "to", "and", "with", "via",
    "is", "are", "from", "by", "at", "as", "using", "towards", "toward",
})


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def _bibtex_escape(text: str) -> str:
    """Бір проход — қос экрандау жоқ."""
    if not text:
        return ""
    return BIBTEX_SPECIAL.sub(lambda m: _BIBTEX_MAP[m.group(0)], str(text))


def _authors_list(metadata: Dict[str, Any]) -> List[str]:
    raw = metadata.get("authors") or []
    if isinstance(raw, str):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return [str(a).strip() for a in raw if str(a).strip()]


def _surname(author: str) -> str:
    """
    'John Smith' → 'Smith'; 'Smith, John' → 'Smith'.
    Кириллицаны транслитерациялау — кілт ASCII болуы үшін.
    """
    if "," in author:
        base = author.split(",")[0].strip()
    else:
        parts = [p for p in author.split() if p]
        base = parts[-1] if parts else "anon"
    base = re.sub(r"[^A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі\-]", "", base)
    return _transliterate(base) or "anon"


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ә": "a", "ғ": "g", "қ": "k", "ң": "n", "ө": "o", "ұ": "u", "ү": "u",
    "һ": "h", "і": "i",
}


def _transliterate(text: str) -> str:
    out = []
    for char in text:
        lower = char.lower()
        if lower in _TRANSLIT:
            mapped = _TRANSLIT[lower]
            out.append(mapped.capitalize() if char.isupper() else mapped)
        elif char.isascii():
            out.append(char)
    return "".join(out)


def _citation_key(metadata: Dict[str, Any]) -> str:
    authors = _authors_list(metadata)
    surname = _surname(authors[0]) if authors else "anon"
    year = metadata.get("year") or ""
    title = str(metadata.get("title") or "")
    word = ""
    for token in re.findall(r"[A-Za-zА-Яа-яЁё]+", title):
        if token.lower() not in _STOPWORDS_KEY and len(token) > 3:
            word = _transliterate(token).lower()
            break
    key = f"{surname}{year}{word}".lower()
    key = re.sub(r"[^a-z0-9]", "", key)
    return key or "scimeta"


def _keywords_list(metadata: Dict[str, Any]) -> List[str]:
    raw = metadata.get("keywords") or []
    if isinstance(raw, str):
        return [p.strip() for p in raw.split(",") if p.strip()]
    return [str(k).strip() for k in raw if str(k).strip()]


# ============================================================================
# XML
# ============================================================================
def export_as_xml(metadata: Dict[str, Any]) -> str:
    """
    Толық XML. ElementTree автоматты түрде экрандайды.
    """
    root = ET.Element("publication")

    def add(tag: str, value: Any) -> None:
        if value is None or value == "":
            return
        ET.SubElement(root, tag).text = str(value)

    add("title", metadata.get("title"))
    add("doi", metadata.get("doi"))
    add("language", metadata.get("language"))
    add("year", metadata.get("year"))
    add("domain", metadata.get("domain"))
    add("filename", metadata.get("filename"))
    add("summary", metadata.get("summary"))

    authors = _authors_list(metadata)
    if authors:
        authors_el = ET.SubElement(root, "authors")
        for author in authors:
            ET.SubElement(authors_el, "author").text = author

    abstract = metadata.get("abstract")
    if abstract:
        ET.SubElement(root, "abstract").text = str(abstract)

    keywords = _keywords_list(metadata)
    if keywords:
        kw_el = ET.SubElement(root, "keywords")
        for keyword in keywords:
            ET.SubElement(kw_el, "keyword").text = keyword

    sections = metadata.get("sections") or []
    if sections:
        sec_el = ET.SubElement(root, "sections")
        for section in sections:
            if not isinstance(section, dict):
                continue
            node = ET.SubElement(sec_el, "section")
            if section.get("number"):
                node.set("number", str(section["number"]))
            if section.get("level"):
                node.set("level", str(section["level"]))
            node.text = str(section.get("title") or "")

    references = metadata.get("references") or []
    if references:
        ref_el = ET.SubElement(root, "references")
        for reference in references:
            ET.SubElement(ref_el, "ref").text = str(reference)

    entities = metadata.get("entities") or []
    if entities:
        ent_el = ET.SubElement(root, "entities")
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            node = ET.SubElement(ent_el, "entity")
            node.set("type", str(entity.get("type") or "MISC"))
            node.text = str(entity.get("text") or "")

    classification = metadata.get("classification") or {}
    if classification.get("label"):
        cls_el = ET.SubElement(root, "classification")
        ET.SubElement(cls_el, "label").text = str(classification["label"])
        if classification.get("confidence") is not None:
            ET.SubElement(cls_el, "confidence").text = str(classification["confidence"])
        if classification.get("model_used"):
            ET.SubElement(cls_el, "model").text = str(classification["model_used"])

    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode")


# ============================================================================
# BIBTEX
# ============================================================================
def export_as_bibtex(metadata: Dict[str, Any]) -> str:
    """
    BibTeX. Арнайы таңбалар экрандалады, тақырып регистрі қорғалады.
    """
    key = _citation_key(metadata)
    title = _bibtex_escape(str(metadata.get("title") or ""))
    authors = _authors_list(metadata)
    year = metadata.get("year")
    doi = metadata.get("doi")
    keywords = _keywords_list(metadata)
    abstract = str(metadata.get("abstract") or "")

    lines: List[str] = [f"@article{{{key},"]
    # Қос жақша — BibTeX тақырып регистрін сақтайды
    lines.append(f"  title = {{{{{title}}}}},")
    if authors:
        joined = " and ".join(_bibtex_escape(a) for a in authors)
        lines.append(f"  author = {{{joined}}},")
    if year:
        lines.append(f"  year = {{{_bibtex_escape(str(year))}}},")
    if doi:
        lines.append(f"  doi = {{{_bibtex_escape(str(doi))}}},")
    journal = metadata.get("journal") or metadata.get("domain")
    if journal:
        lines.append(f"  journal = {{{_bibtex_escape(str(journal))}}},")
    if keywords:
        joined = ", ".join(_bibtex_escape(k) for k in keywords)
        lines.append(f"  keywords = {{{joined}}},")
    if abstract:
        clipped = abstract[:1000].rsplit(" ", 1)[0] if len(abstract) > 1000 else abstract
        lines.append(f"  abstract = {{{_bibtex_escape(clipped)}}},")
    if metadata.get("language"):
        lines.append(f"  language = {{{_bibtex_escape(str(metadata['language']))}}},")
    lines.append("}")
    return "\n".join(lines) + "\n"


# ============================================================================
# DUBLIN CORE
# ============================================================================
def export_as_dublin_core(metadata: Dict[str, Any]) -> str:
    """
    Dublin Core XML. Барлық мәндер xml_escape арқылы өтеді.
    """
    parts: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">',
    ]

    def add(tag: str, value: Any) -> None:
        if value is None or value == "":
            return
        parts.append(f"  <dc:{tag}>{xml_escape(str(value))}</dc:{tag}>")

    add("title", metadata.get("title"))
    for author in _authors_list(metadata):
        add("creator", author)
    add("description", metadata.get("abstract"))
    for keyword in _keywords_list(metadata):
        add("subject", keyword)
    add("date", metadata.get("year"))
    if metadata.get("doi"):
        add("identifier", f"doi:{metadata['doi']}")
    add("language", metadata.get("language"))
    add("type", "Text")
    add("publisher", metadata.get("journal"))
    if metadata.get("domain"):
        add("subject", metadata["domain"])

    parts.append("</metadata>")
    return "\n".join(parts)


# ============================================================================
# RIS
# ============================================================================
def export_as_ris(metadata: Dict[str, Any]) -> str:
    """RIS — Zotero / Mendeley / EndNote импорт үшін."""
    lines: List[str] = ["TY  - JOUR"]

    def add(tag: str, value: Any) -> None:
        if value is None or value == "":
            return
        text = re.sub(r"\s+", " ", str(value)).strip()
        if text:
            lines.append(f"{tag}  - {text}")

    add("TI", metadata.get("title"))
    for author in _authors_list(metadata):
        add("AU", author)
    add("PY", metadata.get("year"))
    add("DO", metadata.get("doi"))
    add("AB", metadata.get("abstract"))
    add("LA", metadata.get("language"))
    add("JO", metadata.get("journal") or metadata.get("domain"))
    for keyword in _keywords_list(metadata):
        add("KW", keyword)
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"


# ============================================================================
# ДИСПЕТЧЕР
# ============================================================================
_FORMATS = {
    "xml": export_as_xml,
    "bibtex": export_as_bibtex,
    "bib": export_as_bibtex,
    "dublin_core": export_as_dublin_core,
    "dublin-core": export_as_dublin_core,
    "dublin": export_as_dublin_core,
    "dc": export_as_dublin_core,
    "ris": export_as_ris,
}


def export_metadata(metadata: Dict[str, Any], fmt: str = "json") -> str:
    """
    Бірыңғай экспорт нүктесі.

    Formats: json | xml | bibtex | dublin_core | ris
    """
    normalized = (fmt or "json").strip().lower()
    if normalized == "json":
        payload = {k: v for k, v in metadata.items() if not k.startswith("_")}
        return json.dumps(payload, ensure_ascii=False, indent=2, default=str)

    exporter = _FORMATS.get(normalized)
    if exporter is None:
        raise ValueError(
            f"Белгісіз формат: {fmt}. Қолжетімді: json, {', '.join(sorted(set(_FORMATS)))}"
        )
    return exporter(metadata)


def supported_formats() -> List[str]:
    return ["json"] + sorted(set(_FORMATS))


__all__ = [
    "export_as_xml",
    "export_as_bibtex",
    "export_as_dublin_core",
    "export_as_ris",
    "export_metadata",
    "supported_formats",
]