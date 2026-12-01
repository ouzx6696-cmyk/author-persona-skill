# -*- coding: utf-8 -*-
"""Author-aware structural anti-slop linter for Chinese fiction."""
from __future__ import annotations

import re
import statistics
from typing import Any, Dict, List, Optional, Tuple

from .io_corpus import filter_noise, split_sentences, strip_chapter_headings

SLOP_CATEGORY_META: Dict[str, Dict[str, Any]] = {
    "micro_expression_cliche": {
        "label": "微表情与肢体 AI 模板",
        "floor_per_1k": 1.2,
        "advice": "删去「眼中闪过一丝/嘴角勾起一抹/微微一愣/指尖微微颤抖」等现成模板，改用具体物理动作与视野落点。",
    },
    "translation_and_essay_slop": {
        "label": "翻译腔与说明文套话",
        "floor_per_1k": 1.0,
        "advice": "清除「总而言之/值得注意的是/仿佛……一般/空气中弥漫着」等论文或译制腔衔接词。",
    },
    "structural_symmetry_slop": {
        "label": "对称句式与机械排比",
        "floor_per_1k": 1.5,
        "advice": "打散「不是……而是……/与其……不如……」及连续三句同构句首，改回单向线性推进。",
    },
    "abstract_moralizing_ending": {
        "label": "抽象情绪总结与升华尾句",
        "floor_per_1k": 1.0,
        "advice": "砍掉段末「一切都不同了/命运的齿轮/不安与疑惑」式替读者总结意义的句子，留于具体动作或声响。",
    },
    "rhythm_flatness": {
        "label": "节拍器均质化长句连排",
        "floor_per_1k": 0.8,
        "advice": "打破连续 6 句以上的 15–30 字等长均匀播报腔，穿插 10 字以内短动作句或错落分句。",
    },
    "second_order_ai_slop": {
        "label": "二阶 AI 套路（伪钩子/上帝视角/冷意象）",
        "floor_per_1k": 1.0,
        "advice": "清除「风暴即将拉开序幕/大战一触即发/两人并不知道/空气安静了两秒」式预告片伪钩子与全知剧透。",
    },
}

_MICRO_EXPRESSION_RE = re.compile(
    r"(?:(?:眼中|眸中|眼底|眼神中?)闪过一丝|嘴角(?:微不可察地)?勾起一抹|唇角(?:微不可察地)?勾起一抹|"
    r"唇角微扬|空气仿佛凝固|时间仿佛静止|喉结(?:上下|轻轻|微微)?滚动|"
    r"指节(?:因用力而)?泛白|瞳孔(?:骤缩|猛缩|剧烈收缩)|心头(?:猛地)?一震|"
    r"呼吸(?:微微|猛地)?一滞|深吸了?一口气|轻轻地?叹了?一口气|眉头(?:微微|轻轻)?一?蹙|"
    r"微微一[愣怔颤]|指尖微微颤抖|嘴唇微张|"
    r"大吃一惊|难以言喻|不可思议地|下意识地|不由得(?:深深|微微)?感到)"
)

_TRANSLATION_ESSAY_RE = re.compile(
    r"(?:总而言之|综上所述|值得注意的是|由此可见|我们可以看到|从这个角度来看|"
    r"需要指出的是|值得一提的是|必须承认的是|换句话说|某种程度上|毫无疑问|在这一刻|"
    r"空气中弥漫着|泛起一丝涟漪|划破夜空|无声地诉说着|"
    r"仿佛[^。！？\n]{1,14}一般|宛如[^。！？\n]{1,14}似的)"
)

_SYMMETRY_PAIR_RE = re.compile(
    r"(?:不是[^，。！？\n]{2,18}，?而是|与其说[^，。！？\n]{2,18}，?不如说|"
    r"既[^，。！？\n]{1,12}，又[^，。！？\n]{1,12}|不仅[^，。！？\n]{2,16}，而且)"
)

_MORALIZING_ENDING_RE = re.compile(
    r"(?:命运的齿轮|一切都(?:不同了|不一样了|变了|改变了|不再一样)|"
    r"这不仅仅是一[场次个]|某种说不清的|莫名的(?:情绪|不安|恐惧|失落)|"
    r"仿佛预示着|注定不会平静|悄然发生[了着]改变|"
    r"挫败与无力|不安与疑惑|不知该如何是好)"
)

_SECOND_ORDER_SLOP_RE = re.compile(
    r"(?:(?:更大的)?风暴即将拉开序幕|大战[，,]?一触即发|真正的挑战才刚刚开始|故事才刚刚开始|"
    r"两人并不知道|他们不知道的是|要知道，|与此同时，(?:千|万)里之外|"
    r"空气安静了两秒|茶已经凉了|寒潭波澜|坚冰悄然融化)"
)


def _find_pattern_hits(lines: List[str], pattern: re.Pattern[str]) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(lines, 1):
        for m in pattern.finditer(line):
            start = max(0, m.start() - 10)
            end = min(len(line), m.end() + 14)
            hits.append({
                "line": line_no,
                "match": m.group(0),
                "context": line[start:end].strip(),
            })
    return hits


def _find_parallel_openers(lines: List[str]) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    sents_with_line: List[Tuple[int, str]] = []
    for line_no, line in enumerate(lines, 1):
        for st in split_sentences(line):
            if len(st) >= 6:
                sents_with_line.append((line_no, st))
    run = 1
    for i in range(1, len(sents_with_line)):
        # 4-char opener avoids flagging legitimate 3-char protagonist names starting consecutive sentences
        prev_prefix = sents_with_line[i - 1][1][:4]
        cur_prefix = sents_with_line[i][1][:4]
        if prev_prefix == cur_prefix:
            run += 1
            if run == 3:
                ln, st = sents_with_line[i]
                hits.append({
                    "line": ln,
                    "match": f"连续3句「{cur_prefix}…」",
                    "context": st[:28],
                })
        else:
            run = 1
    return hits


def _find_moralizing_endings(lines: List[str]) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(lines, 1):
        sents = split_sentences(line)
        if not sents:
            continue
        tail = sents[-1]
        m = _MORALIZING_ENDING_RE.search(tail)
        if m:
            hits.append({
                "line": line_no,
                "match": m.group(0),
                "context": tail[-32:].strip(),
            })
    return hits


def _find_rhythm_flatness(lines: List[str]) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    sents_with_line: List[Tuple[int, str, int]] = []
    for line_no, line in enumerate(lines, 1):
        for st in split_sentences(line):
            sents_with_line.append((line_no, st, len(st)))

    if len(sents_with_line) < 6:
        return hits

    lens = [x[2] for x in sents_with_line]
    idx = 0
    while idx <= len(lens) - 6:
        window = lens[idx : idx + 6]
        if all(15 <= w <= 30 for w in window) and statistics.pstdev(window) < 3.2:
            ln, st, _ = sents_with_line[idx]
            hits.append({
                "line": ln,
                "match": f"连续6句均长{round(sum(window) / 6.0, 1)}字低方差",
                "context": st[:28],
            })
            idx += 6
        else:
            idx += 1

    if not hits and len(lens) >= 12:
        mean = sum(lens) / len(lens)
        if mean >= 15.0 and (statistics.pstdev(lens) / mean) < 0.22:
            ln, st, _ = sents_with_line[0]
            hits.append({
                "line": ln,
                "match": f"全篇句长过度均质(CV={statistics.pstdev(lens) / mean:.2f})",
                "context": st[:28],
            })
    return hits


def analyze_slop(text: str, pre_cleaned: bool = True) -> Dict[str, Any]:
    """Detect the 6 Chinese fiction AI-slop categories without author baseline adjustment."""
    if pre_cleaned:
        raw_text = text
    else:
        raw_text, _, _ = filter_noise(text)
    clean = strip_chapter_headings(raw_text)
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    chars = len(re.sub(r"\s+", "", clean))
    k1000 = 1000.0 / max(chars, 1)

    raw_hits: Dict[str, List[Dict[str, Any]]] = {
        "micro_expression_cliche": _find_pattern_hits(lines, _MICRO_EXPRESSION_RE),
        "translation_and_essay_slop": _find_pattern_hits(lines, _TRANSLATION_ESSAY_RE),
        "structural_symmetry_slop": _find_pattern_hits(lines, _SYMMETRY_PAIR_RE) + _find_parallel_openers(lines),
        "abstract_moralizing_ending": _find_moralizing_endings(lines),
        "rhythm_flatness": _find_rhythm_flatness(lines),
        "second_order_ai_slop": _find_pattern_hits(lines, _SECOND_ORDER_SLOP_RE),
    }

    categories: Dict[str, Dict[str, Any]] = {}
    total_hits = 0
    for cat, meta in SLOP_CATEGORY_META.items():
        items = raw_hits.get(cat, [])
        cnt = len(items)
        total_hits += cnt
        categories[cat] = {
            "label": meta["label"],
            "hits": cnt,
            "rate_per_1k": round(cnt * k1000, 3),
            "samples": items[:5],
        }

    return {
        "chars": chars,
        "total_hits": total_hits,
        "total_rate_per_1k": round(total_hits * k1000, 3),
        "categories": categories,
    }


def build_slop_baseline(sampled_text: str) -> Dict[str, Any]:
    """Compute numeric-only author baseline slop rates (zero raw quotes saved)."""
    raw = analyze_slop(sampled_text, pre_cleaned=True)
    return {
        "chars": raw["chars"],
        "total_rate_per_1k": raw["total_rate_per_1k"],
        "category_rates_per_1k": {
            cat: info["rate_per_1k"]
            for cat, info in raw["categories"].items()
        },
    }


def lint_against_baseline(
    candidate_text: str,
    author_baseline: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Lint candidate prose against Chinese fiction slop rules with author-baseline exemptions."""
    raw = analyze_slop(candidate_text, pre_cleaned=False)
    chars = max(int(raw.get("chars", 0)), 1)
    k1000 = 1000.0 / chars
    base_rates = (author_baseline or {}).get("category_rates_per_1k") or {}

    flagged_categories: List[Dict[str, Any]] = []
    exempted_categories: List[Dict[str, Any]] = []
    all_samples: List[Dict[str, Any]] = []
    excess_hits = 0

    for cat, meta in SLOP_CATEGORY_META.items():
        info = raw["categories"][cat]
        hits = int(info["hits"])
        rate = float(info["rate_per_1k"])
        base_rate = float(base_rates.get(cat, 0.0))
        floor = float(meta["floor_per_1k"])
        allowed = max(floor, base_rate * 2.0)

        if hits == 0:
            continue

        if rate <= allowed:
            if base_rate > 0.3:
                exempted_categories.append({
                    "category": cat,
                    "label": meta["label"],
                    "hits": hits,
                    "rate_per_1k": round(rate, 2),
                    "author_base_rate": round(base_rate, 2),
                    "allowed_rate": round(allowed, 2),
                })
            continue

        # Avoid false positive only for a truly isolated single incidental hit across the whole snippet
        if hits == 1 and chars < 800 and raw["total_hits"] <= 1 and cat != "translation_and_essay_slop":
            continue
        expected_allowed_hits = int(allowed / k1000)
        cat_excess = max(1, hits - expected_allowed_hits)
        excess_hits += cat_excess
        flagged_categories.append({
            "category": cat,
            "label": meta["label"],
            "hits": hits,
            "excess_hits": cat_excess,
            "rate_per_1k": round(rate, 2),
            "author_base_rate": round(base_rate, 2),
            "allowed_rate": round(allowed, 2),
            "advice": meta["advice"],
            "samples": info["samples"],
        })
        for smp in info["samples"][:3]:
            all_samples.append({
                "category": cat,
                "label": meta["label"],
                **smp,
            })

    excess_rate = round(excess_hits * k1000, 3)
    if excess_hits == 0:
        status = "passed"
    elif excess_hits >= 3 and excess_rate >= 2.5:
        status = "failed"
    else:
        status = "advisory"

    return {
        "status": status,
        "chars": raw["chars"],
        "total_hits": raw["total_hits"],
        "total_rate_per_1k": raw["total_rate_per_1k"],
        "excess_hits": excess_hits,
        "excess_rate_per_1k": excess_rate,
        "flagged_categories": flagged_categories,
        "exempted_categories": exempted_categories,
        "samples": all_samples[:10],
        "categories": raw["categories"],
    }


def format_slop_rules_summary(author_baseline: Optional[Dict[str, Any]] = None) -> List[str]:
    """Generate concise author-aware anti-slop rules for downstream prompts and checklists."""
    base_rates = (author_baseline or {}).get("category_rates_per_1k") or {}
    rules: List[str] = []
    for cat, meta in SLOP_CATEGORY_META.items():
        base_rate = float(base_rates.get(cat, 0.0))
        if base_rate > meta["floor_per_1k"] * 1.5:
            rules.append(
                f"{meta['label']}（原著基线 {base_rate:.2f}/千字较高，按原著节制上限 {base_rate * 2:.2f}/千字控制）：{meta['advice']}"
            )
        else:
            rules.append(f"{meta['label']}：{meta['advice']}")
    return rules


__all__ = [
    "SLOP_CATEGORY_META",
    "analyze_slop",
    "build_slop_baseline",
    "lint_against_baseline",
    "format_slop_rules_summary",
]
