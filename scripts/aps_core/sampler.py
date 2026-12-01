# -*- coding: utf-8 -*-
"""Five-era stratified sampling, continuous close-reading windows, and targeted slicing."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from . import ERA_ID_TO_LABEL, ERA_LABEL_TO_ID
from .dialogue import _is_concept_quote, iter_quotes, strip_dialogues
from .io_corpus import split_sentences, strip_chapter_headings
from .rhetoric import count_similes

_CHAPTER_NUM_RE = re.compile(r"[0-9零一二两三四五六七八九十百千万〇]+")
_ACTION_CUE_RE = re.compile(r"[走跑跳冲杀斩拔握拍击退进闪跨劈砸刺踏抓挥甩跃撕咬]")
_MONOLOGUE_CUE_RE = re.compile(
    r"(?:暗想|心想|暗道|思索|回忆|琢磨|沉思|觉得|认为|疑惑|犹豫|暗自|寻思|不由得|心里|脑海|恍然|盘算)"
)
_CLAUSE_SPLIT_RE = re.compile(r"[，；、,;]")
_ERA_LABEL_UPPER = {k.upper(): v for k, v in ERA_LABEL_TO_ID.items()}

_ERA_IDS_BY_COUNT: Dict[int, Tuple[str, ...]] = {
    1: ("ERA_1",),
    2: ("ERA_1", "ERA_5"),
    3: ("ERA_1", "ERA_3", "ERA_5"),
    4: ("ERA_1", "ERA_2", "ERA_4", "ERA_5"),
    5: ("ERA_1", "ERA_2", "ERA_3", "ERA_4", "ERA_5"),
}


def _chapter_label(chapter: Dict[str, Any]) -> Tuple[str, str]:
    title = str(chapter.get("title", ""))
    vol = str(chapter.get("volume", "")).strip()
    num = ""
    if any(k in title for k in ("章", "回", "节")):
        m = _CHAPTER_NUM_RE.search(title)
        if m:
            num = m.group(0)
    if not num:
        num = str(chapter.get("chapter_no", chapter.get("index", "?")))
    return vol, num


def _era_range_desc(first: Dict[str, Any], last: Dict[str, Any]) -> str:
    v1, n1 = _chapter_label(first)
    v2, n2 = _chapter_label(last)
    if v1 and v1 == v2:
        return f"{v1} 第{n1}~{n2}章"
    if v1 or v2:
        left = f"{v1}·第{n1}章" if v1 else f"第{n1}章"
        right = f"{v2}·第{n2}章" if v2 else f"第{n2}章"
        return f"{left} ~ {right}"
    return f"第{n1}~{n2}章"


def _snap_slice_to_lines(text: str, start: int, end: int) -> Tuple[int, int]:
    """Snap [start, end) to full line boundaries so sentences aren't torn mid-line."""
    start = max(0, min(start, len(text)))
    end = max(start, min(end, len(text)))
    if start > 0:
        nl = text.rfind("\n", 0, start)
        if nl != -1 and start - nl < 300:
            start = nl + 1
    if end < len(text):
        nl = text.find("\n", end)
        if nl != -1 and nl - end < 300:
            end = nl + 1
    return start, end


def create_reading_plan(
    text: str,
    chapters: List[Dict[str, Any]],
    budget_chars: int = 150000,
    is_fallback: bool = False,
) -> Dict[str, Any]:
    """Build a 1..5 era stratified sample within budget_chars (soft target)."""
    if not chapters:
        return {
            "sampled_text": text[:budget_chars],
            "sampled_chapters": [],
            "era_ranges": [],
            "era_count": 0,
            "coverage_pct": 0.0,
            "sample_range_desc": "空语料",
            "is_fallback": is_fallback,
        }

    total_ch = len(chapters)
    if total_ch >= 10:
        era_count = 5
    elif total_ch >= 8:
        era_count = 4
    elif total_ch >= 6:
        era_count = 3
    elif total_ch >= 2:
        era_count = 2
    else:
        era_count = 1

    era_ids = _ERA_IDS_BY_COUNT[era_count]
    buckets: List[List[Dict[str, Any]]] = [[] for _ in range(era_count)]
    for idx, ch in enumerate(chapters):
        b_idx = min(era_count - 1, (idx * era_count) // total_ch)
        buckets[b_idx].append(ch)

    total_text_chars = max(len(text), 1)
    per_era_budget = max(1, budget_chars // era_count)

    sampled_items: List[Tuple[str, str, Dict[str, Any]]] = []
    era_ranges: List[Dict[str, Any]] = []

    for b_idx, bucket in enumerate(buckets):
        if not bucket:
            continue
        eid = era_ids[b_idx]
        elabel = ERA_ID_TO_LABEL[eid]

        if total_text_chars <= budget_chars:
            chosen = list(bucket)
        else:
            # Arc-Block sampling: pick contiguous 2-3 chapter blocks (opening + middle + late)
            # instead of isolated single chapters so narrative/scene arcs stay intact.
            chosen_idx_set = set()
            acc = 0
            min_keep = 2 if len(bucket) >= 2 else 1
            block_size = 3 if len(bucket) >= 6 else 2

            anchors = [0]
            if len(bucket) >= 4:
                anchors.append(max(block_size, len(bucket) // 2 - block_size // 2))
            if len(bucket) >= 8:
                anchors.append(max(0, len(bucket) - block_size))

            per_anchor_budget = max(1, per_era_budget // max(1, len(anchors)))
            for anchor in anchors:
                anchor_acc = 0
                for offset in range(block_size):
                    c_i = anchor + offset
                    if c_i >= len(bucket) or c_i in chosen_idx_set:
                        continue
                    ch = bucket[c_i]
                    if anchor_acc > 0 and anchor_acc + ch["length"] > per_anchor_budget and acc + ch["length"] > per_era_budget:
                        continue
                    if anchor_acc > 0 and anchor_acc + ch["length"] > per_anchor_budget and len(chosen_idx_set) >= min_keep:
                        continue
                    chosen_idx_set.add(c_i)
                    anchor_acc += ch["length"]
                    acc += ch["length"]

            # Ensure min_keep is always satisfied
            for c_i in range(len(bucket)):
                if len(chosen_idx_set) >= min_keep:
                    break
                if c_i not in chosen_idx_set:
                    chosen_idx_set.add(c_i)
                    acc += bucket[c_i]["length"]

            chosen = [bucket[i] for i in sorted(chosen_idx_set)]

        chosen.sort(key=lambda c: c["chapter_idx"])
        era_ranges.append({
            "era_id": eid,
            "era": elabel,
            "range_desc": _era_range_desc(bucket[0], bucket[-1]),
            "sampled_count": len(chosen),
            "total_count": len(bucket),
        })
        for ch in chosen:
            sampled_items.append((eid, elabel, ch))

    sampled_parts: List[str] = []
    sampled_chapters: List[Dict[str, Any]] = []
    cursor = 0
    for eid, elabel, ch in sampled_items:
        chunk = text[ch["start"] : ch["end"]]
        if not chunk:
            continue
        sampled_parts.append(chunk)
        end_cursor = cursor + len(chunk)
        sampled_chapters.append({
            **ch,
            "era_id": eid,
            "era": elabel,
            "orig_start": ch["start"],
            "orig_end": ch["end"],
            "start": cursor,
            "end": end_cursor,
        })
        cursor = end_cursor

    sampled_text = "".join(sampled_parts)
    coverage_pct = round(len(sampled_text) * 100.0 / total_text_chars, 2)
    range_desc = " | ".join(f"{r['era']}({r['range_desc']})" for r in era_ranges)

    return {
        "sampled_text": sampled_text,
        "sampled_chapters": sampled_chapters,
        "era_ranges": era_ranges,
        "era_count": len(era_ranges),
        "coverage_pct": coverage_pct,
        "sample_range_desc": range_desc,
        "is_fallback": is_fallback,
    }


def _segment_profile(seg: str) -> Tuple[float, float, str]:
    """Return (dialogue_ratio, action_score, scene_hint) for a reading window."""
    n = max(len(seg), 1)
    dlg_chars = sum(len(inner) for _, _, inner in iter_quotes(seg))
    dlg_ratio = dlg_chars / n
    act_hits = len(_ACTION_CUE_RE.findall(seg))
    sents = split_sentences(seg)
    short_ratio = (sum(1 for s in sents if len(s) <= 10) / len(sents)) if sents else 0.0
    act_score = (act_hits * 1000.0 / n) + short_ratio * 20.0
    if dlg_ratio >= 0.35:
        hint = "高对话互动段"
    elif short_ratio >= 0.35 or act_hits * 1000.0 / n >= 12.0:
        hint = "高动作/短句脉冲段"
    else:
        hint = "常规叙事/描写段"
    return dlg_ratio, act_score, hint


def build_regular_metric_slices(
    sampled_text: str,
    slice_chars: int = 2500,
    max_slices: int = 15,
) -> List[str]:
    """Build evenly spaced non-overlapping slices for unbiased natural_bands estimation."""
    total = len(sampled_text)
    if total == 0:
        return []
    if total <= slice_chars * 1.5:
        return [sampled_text]
    count = min(max_slices, max(1, total // slice_chars))
    stride = total // count
    slices: List[str] = []
    for idx in range(count):
        raw_start = idx * stride
        raw_end = min(total, raw_start + slice_chars)
        cs, ce = _snap_slice_to_lines(sampled_text, raw_start, raw_end)
        seg = sampled_text[cs:ce]
        if len(seg.strip()) >= 200:
            slices.append(seg)
    return slices


def build_reading_windows(
    sampled_text: str,
    sampled_chapters: List[Dict[str, Any]],
    target_windows: int = 8,
    window_chars: int = 2500,
) -> List[Dict[str, Any]]:
    """Produce 6-10 (scaled down for short corpora) continuous close-reading windows."""
    if not sampled_text.strip():
        return []
    target_windows = max(1, min(10, target_windows))

    if len(sampled_text) <= window_chars * 1.4:
        eid = sampled_chapters[0].get("era_id", "ERA_1") if sampled_chapters else "ERA_1"
        elabel = sampled_chapters[0].get("era", ERA_ID_TO_LABEL["ERA_1"]) if sampled_chapters else ERA_ID_TO_LABEL["ERA_1"]
        ch = sampled_chapters[0] if sampled_chapters else {}
        _d, _a, hint = _segment_profile(sampled_text)
        return [{
            "window_id": "W01",
            "era_id": eid,
            "era": elabel,
            "chapter_id": ch.get("chapter_id", "C0001"),
            "chapter_title": ch.get("title", "全文"),
            "start": 0,
            "end": len(sampled_text),
            "chars": len(sampled_text),
            "scene_hint": hint,
            "text": sampled_text,
        }]

    era_groups: Dict[str, List[Dict[str, Any]]] = {}
    for ch in sampled_chapters:
        era_groups.setdefault(ch.get("era_id", "ERA_1"), []).append(ch)
    if not era_groups:
        era_groups = {"ERA_1": [{"chapter_id": "C0001", "title": "全文", "era_id": "ERA_1",
                                 "era": ERA_ID_TO_LABEL["ERA_1"], "start": 0, "end": len(sampled_text)}]}

    ordered_eids = sorted(era_groups.keys())
    # Allocate windows across eras (at least 1 per era, up to 2 when target allows).
    alloc: Dict[str, int] = {eid: 1 for eid in ordered_eids}
    remaining = max(0, target_windows - len(ordered_eids))
    # Prefer adding a 2nd window to eras that have more sampled chars
    by_size = sorted(
        ordered_eids,
        key=lambda e: (-sum(c["end"] - c["start"] for c in era_groups[e]), e),
    )
    for eid in by_size:
        if remaining <= 0:
            break
        era_len = sum(c["end"] - c["start"] for c in era_groups[eid])
        if era_len >= window_chars * 1.8:
            alloc[eid] += 1
            remaining -= 1

    raw_windows: List[Dict[str, Any]] = []
    for eid in ordered_eids:
        chs = sorted(era_groups[eid], key=lambda c: c["start"])
        elabel = chs[0].get("era", ERA_ID_TO_LABEL.get(eid, "未分期"))

        # Group sampled chapters inside the era into contiguous runs so windows never straddle jumps.
        runs: List[List[Dict[str, Any]]] = []
        for ch in chs:
            if (
                runs
                and ch.get("chapter_idx") is not None
                and runs[-1][-1].get("chapter_idx") is not None
                and int(ch["chapter_idx"]) == int(runs[-1][-1]["chapter_idx"]) + 1
                and int(ch["start"]) == int(runs[-1][-1]["end"])
            ):
                runs[-1].append(ch)
            else:
                runs.append([ch])

        primary_run = runs[len(runs) // 2]
        p_start = primary_run[0]["start"]
        p_end = primary_run[-1]["end"]
        mid_center = (p_start + p_end) // 2
        w1_start = max(p_start, mid_center - window_chars // 2)
        w1_end = min(p_end, w1_start + window_chars)
        w1_start, w1_end = _snap_slice_to_lines(sampled_text, w1_start, w1_end)
        w1_start = max(p_start, w1_start)
        w1_end = min(p_end, w1_end)
        w1_text = sampled_text[w1_start:w1_end]
        w1_dlg, w1_act, w1_hint = _segment_profile(w1_text)

        def _chap_for(pos: int) -> Dict[str, Any]:
            for ch in chs:
                if ch["start"] <= pos < ch["end"]:
                    return ch
            return chs[0]

        c1 = _chap_for(w1_start)
        raw_windows.append({
            "era_id": eid,
            "era": elabel,
            "chapter_id": c1.get("chapter_id", ""),
            "chapter_title": c1.get("title", ""),
            "start": w1_start,
            "end": w1_end,
            "chars": len(w1_text),
            "scene_hint": w1_hint,
            "text": w1_text,
        })

        if alloc[eid] >= 2:
            best_candidate: Optional[Tuple[float, int, int, str, str]] = None
            step = max(600, window_chars // 2)
            for run in runs:
                r_start = run[0]["start"]
                r_end = run[-1]["end"]
                pos = r_start
                while pos + 600 < r_end:
                    cand_end = min(r_end, pos + window_chars)
                    cs, ce = _snap_slice_to_lines(sampled_text, pos, cand_end)
                    cs = max(r_start, cs)
                    ce = min(r_end, ce)
                    if not (ce <= w1_start or cs >= w1_end):
                        pos += step
                        continue
                    ctext = sampled_text[cs:ce]
                    if len(ctext.strip()) < 600:
                        pos += step
                        continue
                    cdlg, cact, chint = _segment_profile(ctext)
                    contrast = abs(cdlg - w1_dlg) * 40.0 + abs(cact - w1_act)
                    if best_candidate is None or contrast > best_candidate[0]:
                        best_candidate = (contrast, cs, ce, chint, ctext)
                    pos += step

            if best_candidate is not None:
                _, w2_s, w2_e, w2_hint, w2_text = best_candidate
                c2 = _chap_for(w2_s)
                raw_windows.append({
                    "era_id": eid,
                    "era": elabel,
                    "chapter_id": c2.get("chapter_id", ""),
                    "chapter_title": c2.get("title", ""),
                    "start": w2_s,
                    "end": w2_e,
                    "chars": len(w2_text),
                    "scene_hint": w2_hint,
                    "text": w2_text,
                })

    raw_windows.sort(key=lambda w: w["start"])
    for idx, win in enumerate(raw_windows, 1):
        win["window_id"] = f"W{idx:02d}"
    return raw_windows


def _score_slice(text: str, focus: Optional[str]) -> float:
    n = max(len(text), 1)
    if focus == "dialogue":
        dlg_chars = sum(len(inner) for _, _, inner in iter_quotes(text))
        return round(dlg_chars / n, 4)
    if focus == "action":
        acts = len(_ACTION_CUE_RE.findall(text))
        sents = split_sentences(text)
        short = (sum(1 for s in sents if len(s) <= 10) / len(sents)) if sents else 0.0
        return round(acts * 1000.0 / n + short * 25.0, 3)
    if focus == "simile":
        return round(count_similes(text) * 1000.0 / n, 3)
    if focus == "short_burst":
        sents = split_sentences(text)
        if not sents:
            return 0.0
        burst = 0
        run = 0
        for s in sents:
            if len(s) <= 12:
                run += 1
            else:
                if run >= 3:
                    burst += run
                run = 0
        if run >= 3:
            burst += run
        return round(burst / len(sents), 4)
    if focus == "long_sentence":
        sents = split_sentences(text)
        if not sents:
            return 0.0
        long_ratio = sum(1 for s in sents if len(s) >= 40) / len(sents)
        avg_clauses = sum(len(_CLAUSE_SPLIT_RE.split(s)) for s in sents) / len(sents)
        return round(long_ratio * 20.0 + avg_clauses, 3)
    if focus == "monologue":
        narr = strip_dialogues(text)
        hits = len(_MONOLOGUE_CUE_RE.findall(narr))
        return round(hits * 1000.0 / max(len(narr), 1), 3)
    return 1.0


def slice_corpus(
    sampled_text: str,
    sampled_chapters: List[Dict[str, Any]],
    era_id: Optional[str] = None,
    chapter_id: Optional[str] = None,
    focus: Optional[str] = None,
    limit: int = 3,
    window_chars: int = 1800,
) -> List[Dict[str, Any]]:
    """Active corpus exploration by era, chapter, or stylistic focus."""
    if not sampled_text:
        return []

    target_chs = list(sampled_chapters)
    if era_id:
        norm_era = era_id.strip().upper()
        if norm_era in _ERA_LABEL_UPPER:
            norm_era = _ERA_LABEL_UPPER[norm_era]
        target_chs = [c for c in target_chs if str(c.get("era_id", "")).upper() == norm_era]
    if chapter_id:
        norm_ch = chapter_id.strip().upper()
        target_chs = [c for c in target_chs if str(c.get("chapter_id", "")).upper() == norm_ch]

    if not target_chs:
        return []

    results: List[Dict[str, Any]] = []
    if focus in ("ending", "opening"):
        step = max(1, len(target_chs) // max(1, limit))
        picked = target_chs[::step][:limit]
        for idx, ch in enumerate(picked, 1):
            if focus == "ending":
                ce = ch["end"]
                cs = max(ch["start"], ce - window_chars)
            else:
                cs = ch["start"]
                ce = min(ch["end"], cs + window_chars)
            cs, ce = _snap_slice_to_lines(sampled_text, cs, ce)
            cs = max(ch["start"], cs)
            ce = min(ch["end"], ce)
            seg = sampled_text[cs:ce]
            results.append({
                "slice_id": f"S{idx:02d}",
                "era_id": ch.get("era_id", ""),
                "era": ch.get("era", ""),
                "chapter_id": ch.get("chapter_id", ""),
                "chapter_title": ch.get("title", ""),
                "start": cs,
                "end": ce,
                "chars": len(seg),
                "focus": focus,
                "score": 1.0,
                "text": seg,
            })
        return results

    candidates: List[Dict[str, Any]] = []
    step = max(400, window_chars // 2)
    for ch in target_chs:
        pos = ch["start"]
        while pos < ch["end"]:
            end_p = min(ch["end"], pos + window_chars)
            cs, ce = _snap_slice_to_lines(sampled_text, pos, end_p)
            cs = max(ch["start"], cs)
            ce = min(ch["end"], ce)
            seg = sampled_text[cs:ce]
            if len(seg.strip()) >= 200:
                score = _score_slice(seg, focus)
                candidates.append({
                    "era_id": ch.get("era_id", ""),
                    "era": ch.get("era", ""),
                    "chapter_id": ch.get("chapter_id", ""),
                    "chapter_title": ch.get("title", ""),
                    "start": cs,
                    "end": ce,
                    "chars": len(seg),
                    "focus": focus or "chronological",
                    "score": score,
                    "text": seg,
                })
            if end_p >= ch["end"]:
                break
            pos += step

    if focus:
        candidates.sort(key=lambda item: (-item["score"], item["start"]))

    selected: List[Dict[str, Any]] = []
    for cand in candidates:
        if any(not (cand["end"] <= s["start"] or cand["start"] >= s["end"]) for s in selected):
            continue
        selected.append(cand)
        if len(selected) >= limit:
            break

    for idx, item in enumerate(selected, 1):
        item["slice_id"] = f"S{idx:02d}"
    return selected


_SKELETON_FUNC_CHARS = frozenset("却倒便竟才就又仍而但若如似")
_SKELETON_PUNC_CHARS = frozenset("，,。！!？?；;：:、…—-\n\"“”「」『』")
_BARE_DIALOGUE_LINE_RE = re.compile(r'^\s*(?:“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*")\s*$')


def _fold_span(span: str, slot_label: str) -> str:
    """Fold content characters into length-annotated structural slots while preserving punctuation and key connectives."""
    out: List[str] = []
    run_len = 0
    for ch in span:
        if ch.isspace():
            if run_len > 0:
                out.append(f"[{slot_label}·{run_len}]")
                run_len = 0
            continue
        if ch in _SKELETON_PUNC_CHARS or ch in _SKELETON_FUNC_CHARS:
            if run_len > 0:
                out.append(f"[{slot_label}·{run_len}]")
                run_len = 0
            out.append(ch)
        else:
            run_len += 1
    if run_len > 0:
        out.append(f"[{slot_label}·{run_len}]")
    return "".join(out)


def delexicalize_passage(text: str, max_paragraphs: int = 5) -> Dict[str, Any]:
    """Convert a prose passage into a zero-leak delexicalized sentence/paragraph rhythm skeleton."""
    body = strip_chapter_headings(text or "")
    paras = [p.strip() for p in body.splitlines() if p.strip()][:max_paragraphs]
    clipped = "\n".join(paras)
    if len(clipped) > 480:
        # Keep whole paragraphs up to ~480 chars
        kept: List[str] = []
        acc = 0
        for p in paras:
            if kept and acc + len(p) > 480:
                break
            kept.append(p)
            acc += len(p)
        paras = kept
        clipped = "\n".join(paras)

    skeleton_lines: List[str] = []
    bare_turns = 0
    for para in paras:
        if _BARE_DIALOGUE_LINE_RE.match(para):
            bare_turns += 1
        spans = iter_quotes(para)
        if not spans:
            skeleton_lines.append(_fold_span(para, "叙"))
            continue
        parts: List[str] = []
        cursor = 0
        for q_start, q_end, q_inner in spans:
            if q_start > cursor:
                parts.append(_fold_span(para[cursor:q_start], "叙"))
            if _is_concept_quote(para, q_start, q_end, q_inner):
                parts.append(_fold_span(para[q_start:q_end], "叙"))
            else:
                q_chunk = para[q_start:q_end]
                open_q = q_chunk[0]
                close_q = q_chunk[-1]
                parts.append(open_q + _fold_span(q_chunk[1:-1], "话") + close_q)
            cursor = q_end
        if cursor < len(para):
            parts.append(_fold_span(para[cursor:], "叙"))
        skeleton_lines.append("".join(parts))

    sents = split_sentences(clipped)
    return {
        "skeleton_text": "\n".join(skeleton_lines),
        "sent_len_seq": [len(s) for s in sents[:30]],
        "para_len_seq": [len(p) for p in paras],
        "bare_dialogue_turns": bare_turns,
    }


def extract_structural_skeletons(
    sampled_text: str,
    sampled_chapters: List[Dict[str, Any]],
    max_per_focus: int = 2,
) -> List[Dict[str, Any]]:
    """Extract ZeroStylus-inspired delexicalized sentence+paragraph skeletons across key focuses."""
    if not sampled_text.strip():
        return []
    skeletons: List[Dict[str, Any]] = []
    seen_texts = set()
    idx = 0
    for focus in ("dialogue", "action", "ending", "opening"):
        hits = slice_corpus(
            sampled_text=sampled_text,
            sampled_chapters=sampled_chapters,
            focus=focus,
            limit=max_per_focus,
            window_chars=700,
        )
        for item in hits:
            skel = delexicalize_passage(item.get("text", ""), max_paragraphs=5)
            sk_txt = skel["skeleton_text"].strip()
            if not sk_txt or sk_txt in seen_texts:
                continue
            seen_texts.add(sk_txt)
            idx += 1
            skeletons.append({
                "skeleton_id": f"SK{idx:02d}",
                "focus": focus,
                "era_id": item.get("era_id", ""),
                "sent_len_seq": skel["sent_len_seq"],
                "para_len_seq": skel["para_len_seq"],
                "bare_dialogue_turns": skel["bare_dialogue_turns"],
                "skeleton_text": sk_txt,
            })
    return skeletons
