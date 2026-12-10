#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — экстракторлар пакеті
=================================
Әр модуль — таза логика: паттерндер + скоринг + приоритет тізбегі.
Барлығы бірыңғай ExtractionResult қайтарады.
"""

from __future__ import annotations

from .abstract import extract_abstract
from .authors import extract_authors
from .entities import extract_entities
from .identifiers import (
    detect_language,
    extract_arxiv_id,
    extract_doi,
    extract_year,
)
from .keywords import extract_keywords
from .references import extract_references, reference_section_start
from .sections import extract_sections
from .summary import generate_summary
from .title import extract_title

__all__ = [
    "extract_title",
    "extract_authors",
    "extract_abstract",
    "extract_keywords",
    "extract_sections",
    "extract_references",
    "reference_section_start",
    "extract_doi",
    "extract_arxiv_id",
    "extract_year",
    "detect_language",
    "extract_entities",
    "generate_summary",
]