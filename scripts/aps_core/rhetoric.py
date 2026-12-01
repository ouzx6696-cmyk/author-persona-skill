# -*- coding: utf-8 -*-
"""Explicit rhetoric detectors: simile, rhetorical question, and parallelism."""
from __future__ import annotations

import re
from typing import List

_STRONG_MARKERS = (
    "宛如", "宛若", "犹如", "如同", "恰似", "恍若", "恍如", "仿若",
    "好似", "就像", "像是", "仿佛", "恰如", "浑如", "似的",
)

# Idioms like 始终如一 / 一如既往 are non-figurative, while "如一 + classifier"
# (如一柄长刀 / 如一道闪电) is a genuine simile.
_RU_IDIOM_TAIL = (
    r"(?:一(?:[^\u4e00-\u9fa5]|$|[日贯体味致般律成])"
    r"|既往|往日|往前|往昔|往常|从(?:前|来))"
)

_BARE_RU_RE = re.compile(
    r"(?<![不譬例诸无比])如"
    r"(?![果何是此例下上前今后今同实愿期次许旧常初二了着过说])"
    r"(?!" + _RU_IDIOM_TAIL + r")"
    r"(?=[一这那每]{0,2}[\u4e00-\u9fa5]{1,12})"
)

_BARE_XIANG_RE = re.compile(
    r"(?<![不好图摄录影偶神活])像(?=[一这那每]{0,2}[\u4e00-\u9fa5]{1,12})"
)

_SENT_SPLIT = re.compile(r"[。！？\n]")
_NEGATION_GUARD = re.compile(r"(?:不像|哪里像|怎么像|谁像)")
_RHETORICAL_Q_RE = re.compile(r"(?:难道|岂|莫非|何必|何曾|怎能|何尝)[\u4e00-\u9fa5]{1,25}[？?]")
_PARALLELISM_RE = re.compile(
    r"((?:[\u4e00-\u9fa5]{2,6}[，、]){2,}[\u4e00-\u9fa5]{2,6}[。！？])"
)


def is_simile_sentence(sentence: str) -> bool:
    """Return True when a sentence carries an explicit simile construction."""
    if _NEGATION_GUARD.search(sentence):
        sentence = _NEGATION_GUARD.sub("", sentence)
    for marker in _STRONG_MARKERS:
        if marker in sentence:
            return True
    if _BARE_RU_RE.search(sentence):
        return True
    if _BARE_XIANG_RE.search(sentence):
        return True
    return False


def find_simile_sentences(text: str, min_len: int = 8, max_len: int = 80) -> List[str]:
    """Extract clean sentences containing explicit similes."""
    results: List[str] = []
    for raw in _SENT_SPLIT.split(text):
        sent = raw.strip().strip("，、；：")
        if not (min_len <= len(sent) <= max_len):
            continue
        if is_simile_sentence(sent):
            results.append(sent)
    return results


def count_similes(text: str) -> int:
    """Count explicit simile-bearing sentences."""
    return len(find_simile_sentences(text))


def count_rhetorical_questions(text: str) -> int:
    """Count rhetorical-question constructions."""
    return len(_RHETORICAL_Q_RE.findall(text))


def count_parallelisms(text: str) -> int:
    """Count parallel-clause constructions."""
    return len(_PARALLELISM_RE.findall(text))
