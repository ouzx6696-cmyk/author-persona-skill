# -*- coding: utf-8 -*-
"""Desensitization watchlist, mapping validation, public artifact audit, and anti-copy checks."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

COMMON_WHITELIST = {
    "道", "说", "问", "答", "喊", "叹", "笑", "说道", "问道", "答道",
    "一个", "这个", "他们", "我们", "自己", "什么", "怎么", "没有", "知道",
    "主角", "导师", "前辈", "长辈", "少年", "少女", "老者", "青年", "同伴", "敌人",
    "大人", "先生", "姑娘", "皇帝", "陛下", "夫人", "王爷", "大臣", "将军",
}

_TITLE_BRACKET_RE = re.compile(r"《([\u4e00-\u9fa5A-Za-z0-9]{2,12})》")
_ASCII_TERM_RE = re.compile(r"^[A-Za-z0-9_ ]+$")

# Structural machine fields that only hold IDs or keys rather than prose.
_SKIP_SCAN_KEYS = frozenset({
    "schema_version", "skill_version", "work_id", "artifact_policy",
    "window_id", "era_id", "chapter_id", "metric_anchors", "id",
})


def compute_work_id(author_name: str, work_title: str) -> str:
    """Deterministic anonymized work identifier."""
    digest = hashlib.sha256(f"{author_name}|{work_title}".encode("utf-8")).hexdigest()[:6].upper()
    return f"WORK_{digest}"


def extract_watchlist(
    sampled_text: str,
    speakers: List[Dict[str, Any]],
    author_name: str = "",
    work_title: str = "",
    max_speakers: int = 5,
    max_brackets: int = 8,
    quoted_term_counts: Optional[Dict[str, int]] = None,
    max_quoted_terms: int = 6,
) -> List[Dict[str, Any]]:
    """Collect proper-noun watchlist from author/title, speakers, 《》 terms, and repeated quoted terms."""
    entries: List[Dict[str, Any]] = []
    seen = set()

    def _add(term: str, score: int, kind: str) -> None:
        t = str(term or "").strip()
        if len(t) < 2 or t in COMMON_WHITELIST or t in seen:
            return
        seen.add(t)
        entries.append({"term": t, "score": score, "suggested_type": kind})

    _add(author_name, 1000, "author_identity")
    _add(work_title, 999, "work_identity")

    ranked_speakers = sorted(
        (s for s in (speakers or []) if isinstance(s, dict)),
        key=lambda s: (-int(s.get("occurrences", 0)), str(s.get("name", ""))),
    )
    for sp in ranked_speakers[:max_speakers]:
        occ = int(sp.get("occurrences", 0))
        if occ >= 2:
            _add(str(sp.get("name", "")), occ * 5, "character")

    brackets: Counter[str] = Counter()
    for m in _TITLE_BRACKET_RE.finditer(sampled_text or ""):
        term = m.group(1).strip()
        if term and term not in COMMON_WHITELIST:
            brackets[term] += 1
    for term, freq in sorted(brackets.items(), key=lambda kv: (-kv[1], kv[0]))[:max_brackets]:
        _add(term, freq * 10, "worldview_term")

    if quoted_term_counts:
        ranked_q = sorted(
            ((t, int(c)) for t, c in quoted_term_counts.items() if int(c) >= 3),
            key=lambda kv: (-kv[1], kv[0]),
        )
        for term, freq in ranked_q[:max_quoted_terms]:
            _add(term, freq * 6, "quoted_term")

    return entries


def term_pattern(term: str) -> str:
    """Regex source matching one identity term with word boundaries for ASCII terms."""
    escaped = re.escape(term)
    if term.isascii() and _ASCII_TERM_RE.match(term):
        return rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])"
    return escaped


def count_term(text: str, term: str) -> int:
    """Count occurrences of term in text, boundary-aware for ASCII identifiers."""
    if not text or not term:
        return 0
    return len(re.findall(term_pattern(term), text))


def apply_desensitization(text: str, mapping: Dict[str, str]) -> str:
    """Apply longest-first single-pass desensitization mapping."""
    if not text or not mapping:
        return text
    keys = [
        k for k in sorted(mapping, key=lambda x: (-len(x), x))
        if k and k not in COMMON_WHITELIST and mapping.get(k) and mapping[k] != k
    ]
    if not keys:
        return text
    pattern = re.compile("|".join(term_pattern(k) for k in keys))
    return pattern.sub(lambda m: str(mapping[m.group(0)]), text)


def validate_desensitization_map(
    mapping: Any,
    watchlist: List[Dict[str, Any]],
) -> Tuple[List[str], List[str]]:
    """Validate desensitization_map entries and check coverage against watchlist."""
    errors: List[str] = []
    warnings: List[str] = []
    if not isinstance(mapping, dict):
        return (["desensitization_map 必须是 JSON 对象"], [])

    watch_terms = [str(item.get("term", "")).strip() for item in watchlist if item.get("term")]
    for orig, repl in mapping.items():
        orig_s = str(orig).strip()
        repl_s = str(repl).strip()
        if not orig_s:
            errors.append("desensitization_map 存在空键")
            continue
        if not repl_s:
            errors.append(f"desensitization_map['{orig_s}'] 替换标签不能为空")
            continue
        if repl_s == orig_s:
            errors.append(f"desensitization_map['{orig_s}'] 替换标签不得与原名相同")
            continue
        for wterm in watch_terms:
            if wterm and count_term(repl_s, wterm) > 0:
                errors.append(
                    f"desensitization_map['{orig_s}'] 的替换标签「{repl_s}」仍包含原专名「{wterm}」"
                )

    for item in watchlist:
        term = str(item.get("term", "")).strip()
        kind = str(item.get("suggested_type", ""))
        if not term or kind in ("author_identity", "work_identity"):
            continue
        if term not in mapping:
            warnings.append(f"专名候选「{term}」未列入 desensitization_map（若正文中未使用则无妨）")

    return errors, warnings


def scan_public_text(
    text: str,
    watchlist: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Scan public Markdown text for any surviving watchlist/identity terms."""
    leaks: List[Dict[str, Any]] = []
    if not text:
        return leaks
    for item in watchlist:
        term = str(item.get("term", "")).strip()
        if len(term) < 2:
            continue
        hits = count_term(text, term)
        if hits > 0:
            leaks.append({
                "path": "style_profile.md",
                "term": term,
                "type": item.get("suggested_type", "unknown"),
                "count": hits,
                "reason": f"公开 Markdown 泄漏原专名/身份词「{term}」（出现 {hits} 次）",
            })
    return leaks


def scan_public_json(
    obj: Any,
    watchlist: List[Dict[str, Any]],
    path: str = "$",
) -> List[Dict[str, Any]]:
    """Recursively scan all string values in public JSON for identity/proper-noun leaks."""
    leaks: List[Dict[str, Any]] = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in _SKIP_SCAN_KEYS:
                continue
            leaks.extend(scan_public_json(val, watchlist, f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            leaks.extend(scan_public_json(item, watchlist, f"{path}[{idx}]"))
    elif isinstance(obj, str) and obj.strip():
        for item in watchlist:
            term = str(item.get("term", "")).strip()
            if len(term) < 2:
                continue
            hits = count_term(obj, term)
            if hits > 0:
                leaks.append({
                    "path": path,
                    "term": term,
                    "type": item.get("suggested_type", "unknown"),
                    "count": hits,
                    "reason": f"公开 JSON ({path}) 泄漏原专名/身份词「{term}」（出现 {hits} 次）",
                })
    return leaks


def longest_common_substring_len(a: str, b: str, limit: int = 3000) -> int:
    """Bounded DP longest common substring length (pure stdlib)."""
    a, b = a[:limit], b[:limit]
    if not a or not b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                val = prev[j - 1] + 1
                cur[j] = val
                if val > best:
                    best = val
        prev = cur
    return best


def ngram_overlap_ratio(candidate: str, reference: str, n: int = 5) -> float:
    """Character n-gram overlap ratio (candidate n-grams present in reference)."""
    if len(candidate) < n or len(reference) < n:
        return 0.0
    ref_grams = {reference[i : i + n] for i in range(len(reference) - n + 1)}
    if not ref_grams:
        return 0.0
    total = len(candidate) - n + 1
    hits = sum(1 for i in range(total) if candidate[i : i + n] in ref_grams)
    return hits / max(1, total)


def _exact_lcs_via_5gram_seeds(candidate: str, reference: str) -> int:
    """Exact LCS >= 5 via 5-gram indexing and maximal leftward/rightward extension (no 4500-char cutoff)."""
    n = 5
    if len(candidate) < n or len(reference) < n:
        return 0
    ref_index: Dict[str, List[int]] = {}
    for j in range(len(reference) - n + 1):
        gram = reference[j : j + n]
        ref_index.setdefault(gram, []).append(j)

    best = 0
    cand_len = len(candidate)
    ref_len = len(reference)
    for i in range(cand_len - n + 1):
        gram = candidate[i : i + n]
        positions = ref_index.get(gram)
        if not positions:
            continue
        for j in positions:
            # Start only at left-maximal seeds to avoid O(L^2) redundant work
            if i > 0 and j > 0 and candidate[i - 1] == reference[j - 1]:
                continue
            k = n
            while i + k < cand_len and j + k < ref_len and candidate[i + k] == reference[j + k]:
                k += 1
            if k > best:
                best = k
    return best


def check_copy_risk(
    candidate_text: str,
    reference_windows: Optional[List[str]] = None,
    lcs_threshold: int = 40,
    five_gram_threshold: float = 0.35,
    seven_gram_threshold: float = 0.15,
) -> Dict[str, Any]:
    """Compare candidate against EVERY reference window individually (no 20k or 4.5k truncation blindspot)."""
    refs = [r for r in (reference_windows or []) if r]
    if not refs or not candidate_text:
        return {
            "is_copy_risk": False,
            "longest_match": 0,
            "five_gram_overlap": 0.0,
            "seven_gram_overlap": 0.0,
            "reason": "无参照文本，跳过复制检测",
        }

    cand = re.sub(r"\s+", "", candidate_text)[:20000]
    best_lcs = 0
    best_ov5 = 0.0
    best_ov7 = 0.0

    for ref in refs:
        clean_ref = re.sub(r"\s+", "", ref)
        if not clean_ref:
            continue
        ov5 = ngram_overlap_ratio(cand, clean_ref, 5)
        if ov5 == 0.0 and len(cand) >= 5 and len(clean_ref) >= 5:
            # Zero shared 5-grams implies LCS < 5; skip without losing exactness.
            continue
        lcs = (
            _exact_lcs_via_5gram_seeds(cand, clean_ref)
            if (len(cand) >= 5 and len(clean_ref) >= 5)
            else longest_common_substring_len(cand, clean_ref, limit=4500)
        )
        ov7 = ngram_overlap_ratio(cand, clean_ref, 7)
        if lcs > best_lcs:
            best_lcs = lcs
        if ov5 > best_ov5:
            best_ov5 = ov5
        if ov7 > best_ov7:
            best_ov7 = ov7

    if len(cand) < 200:
        is_risk = best_lcs >= lcs_threshold
    else:
        is_risk = (best_lcs >= lcs_threshold) or (
            best_ov5 >= five_gram_threshold and best_ov7 >= seven_gram_threshold
        )

    reason = ""
    if is_risk:
        reason = (
            f"与原文窗口连续一致 {best_lcs} 字（阈值 {lcs_threshold}）"
            f" / 5-gram 重叠 {best_ov5:.2f}，疑似直接复现原文"
        )
    return {
        "is_copy_risk": is_risk,
        "longest_match": best_lcs,
        "five_gram_overlap": round(best_ov5, 3),
        "seven_gram_overlap": round(best_ov7, 3),
        "reason": reason,
    }


def check_demo_originality(
    demo_text: str,
    reference_windows: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Tighter originality check ensuring synthetic isomorphic_demo isn't copied from corpus."""
    return check_copy_risk(
        candidate_text=demo_text,
        reference_windows=reference_windows,
        lcs_threshold=18,
        five_gram_threshold=0.30,
        seven_gram_threshold=0.12,
    )
