# -*- coding: utf-8 -*-
"""Quote verification against corpus/windows with exact offset era re-derivation."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from . import ERA_ID_TO_LABEL

MIN_QUOTE_CHARS = 6
MAX_QUOTE_CHARS = 80

_QUOTE_MAP = {
    "“": '"',
    "”": '"',
    "「": '"',
    "」": '"',
    "『": '"',
    "』": '"',
    "‘": "'",
    "’": "'",
    "—": "-",
}


def normalize_quote(text: str) -> str:
    """Normalize whitespace and punctuation variants for resilient verbatim matching."""
    out: List[str] = []
    for ch in text:
        if ch.isspace():
            continue
        if ch == "…":
            out.append("...")
        else:
            out.append(_QUOTE_MAP.get(ch, ch))
    return "".join(out)


def normalize_with_map(text: str) -> Tuple[str, List[int]]:
    """Normalize text while keeping an exact map from normalized char index -> raw char index."""
    chars: List[str] = []
    pos_map: List[int] = []
    for idx, ch in enumerate(text):
        if ch.isspace():
            continue
        if ch == "…":
            for dot in "...":
                chars.append(dot)
                pos_map.append(idx)
        else:
            chars.append(_QUOTE_MAP.get(ch, ch))
            pos_map.append(idx)
    return "".join(chars), pos_map


def _era_for_offset(offset: int, era_spans: List[Dict[str, Any]]) -> Tuple[str, str]:
    for span in era_spans:
        if span.get("start", 0) <= offset < span.get("end", 0):
            eid = str(span.get("era_id", ""))
            elabel = str(span.get("era", ERA_ID_TO_LABEL.get(eid, "未分期")))
            return eid, elabel
    return "", "未分期"


def verify_quote_in_corpus(
    quote: str,
    window_id: str,
    windows_by_id: Dict[str, Dict[str, Any]],
    sampled_text: str,
    era_spans: List[Dict[str, Any]],
    norm_sampled: Optional[Tuple[str, List[int]]] = None,
) -> Dict[str, Any]:
    """Verify a quote against reading windows or sampled_text and derive real era from offset."""
    clean_quote = str(quote or "").strip()
    if len(clean_quote) < MIN_QUOTE_CHARS:
        return {
            "status": "rejected_too_short",
            "reason": f"引文少于 {MIN_QUOTE_CHARS} 字（实际 {len(clean_quote)} 字）",
            "window_id": window_id,
            "actual_era_id": "",
            "actual_era": "未分期",
            "offset": None,
        }
    if len(clean_quote) > MAX_QUOTE_CHARS:
        return {
            "status": "rejected_too_long",
            "reason": f"引文超过 {MAX_QUOTE_CHARS} 字上限（实际 {len(clean_quote)} 字）",
            "window_id": window_id,
            "actual_era_id": "",
            "actual_era": "未分期",
            "offset": None,
        }

    norm_needle = normalize_quote(clean_quote)
    if len(norm_needle) < MIN_QUOTE_CHARS:
        return {
            "status": "rejected_too_short",
            "reason": f"规范化后有效字符不足 {MIN_QUOTE_CHARS} 字",
            "window_id": window_id,
            "actual_era_id": "",
            "actual_era": "未分期",
            "offset": None,
        }

    # 1. Check declared window first
    decl_win = windows_by_id.get(window_id)
    if decl_win:
        w_norm, w_map = normalize_with_map(decl_win["text"])
        pos = w_norm.find(norm_needle)
        if pos != -1:
            raw_local = w_map[pos]
            global_offset = int(decl_win.get("start", 0)) + raw_local
            actual_eid, actual_era = _era_for_offset(global_offset, era_spans)
            if not actual_eid:
                actual_eid = str(decl_win.get("era_id", ""))
                actual_era = str(decl_win.get("era", ERA_ID_TO_LABEL.get(actual_eid, "未分期")))
            return {
                "status": "verified",
                "reason": "",
                "window_id": window_id,
                "actual_era_id": actual_eid,
                "actual_era": actual_era,
                "offset": global_offset,
            }

    # 2. Relocate across other reading windows
    for other_id in sorted(windows_by_id):
        if other_id == window_id:
            continue
        win = windows_by_id[other_id]
        w_norm, w_map = normalize_with_map(win["text"])
        pos = w_norm.find(norm_needle)
        if pos != -1:
            raw_local = w_map[pos]
            global_offset = int(win.get("start", 0)) + raw_local
            actual_eid, actual_era = _era_for_offset(global_offset, era_spans)
            if not actual_eid:
                actual_eid = str(win.get("era_id", ""))
                actual_era = str(win.get("era", ERA_ID_TO_LABEL.get(actual_eid, "未分期")))
            return {
                "status": "relocated",
                "reason": f"未在声明窗口 {window_id} 命中，已自动重定位至 {other_id}",
                "window_id": other_id,
                "actual_era_id": actual_eid,
                "actual_era": actual_era,
                "offset": global_offset,
            }

    # 3. Search full sampled_text (supports quotes pulled via `aps.py slice`)
    s_norm, s_map = norm_sampled if norm_sampled is not None else normalize_with_map(sampled_text)
    pos = s_norm.find(norm_needle)
    if pos != -1:
        global_offset = s_map[pos]
        actual_eid, actual_era = _era_for_offset(global_offset, era_spans)
        # Find enclosing window if any; otherwise do not falsely echo declared window_id
        matched_wid = ""
        for wid, win in sorted(windows_by_id.items()):
            if win.get("start", 0) <= global_offset < win.get("end", 0):
                matched_wid = wid
                break
        if not matched_wid:
            matched_wid = "SLICE"
            for span in era_spans:
                sp = int(span.get("start", 0))
                ep = int(span.get("end", 0))
                if sp <= global_offset < ep and span.get("chapter_id"):
                    matched_wid = str(span["chapter_id"])
                    break
        status = "relocated" if matched_wid != window_id else "verified"
        return {
            "status": status,
            "reason": "来自声明窗口内采样切片" if status == "verified" else f"重定位至 {matched_wid}（语料偏移 {global_offset}）",
            "window_id": matched_wid,
            "actual_era_id": actual_eid,
            "actual_era": actual_era,
            "offset": global_offset,
        }

    return {
        "status": "unverified",
        "reason": "引文未在采样语料中规范化命中",
        "window_id": window_id,
        "actual_era_id": "",
        "actual_era": "未分期",
        "offset": None,
    }


def verify_all_cards_evidence(
    cards: List[Dict[str, Any]],
    windows_by_id: Dict[str, Dict[str, Any]],
    sampled_text: str,
    era_spans: List[Dict[str, Any]],
    is_fallback: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[str], List[str]]:
    """Verify every craft card's evidence_refs, re-derive eras, and enforce cross-era rule."""
    norm_sampled = normalize_with_map(sampled_text)
    distinct_corpus_eras = {
        str(s.get("era_id", "")) for s in era_spans if str(s.get("era_id", "")).strip()
    }
    require_cross_era = (not is_fallback) and len(distinct_corpus_eras) >= 2

    errors: List[str] = []
    warnings: List[str] = []
    verified_cards: List[Dict[str, Any]] = []
    total_verified = 0
    total_relocated = 0
    total_rejected = 0
    has_cross_era_card = False
    all_verified_eras = set()
    seen_quotes: Dict[str, str] = {}

    for card in cards:
        if not isinstance(card, dict):
            continue
        cid = str(card.get("id", "?"))
        refs = card.get("evidence_refs") or []
        verified_refs: List[Dict[str, Any]] = []
        valid_eras_in_card = set()
        seen_in_card = set()

        for ref in refs:
            if not isinstance(ref, dict):
                continue
            wid = str(ref.get("window_id", "")).strip()
            quote = str(ref.get("quote", "")).strip()
            claimed_era_id = str(ref.get("era_id", "")).strip()
            note = str(ref.get("note", "")).strip()

            norm_q = normalize_quote(quote)
            if norm_q and norm_q in seen_in_card:
                errors.append(f"技法卡 {cid} 内部重复引用了同一条原文证据，请提供至少 2 条不同锚点")
            elif norm_q:
                seen_in_card.add(norm_q)
            if norm_q and norm_q in seen_quotes and seen_quotes[norm_q] != cid:
                errors.append(
                    f"技法卡 {cid} 与 {seen_quotes[norm_q]} 重复引用了同一条原文证据，请为每张卡挑选独立锚点"
                )
            elif norm_q and norm_q not in seen_quotes:
                seen_quotes[norm_q] = cid

            check = verify_quote_in_corpus(
                quote=quote,
                window_id=wid,
                windows_by_id=windows_by_id,
                sampled_text=sampled_text,
                era_spans=era_spans,
                norm_sampled=norm_sampled,
            )
            status = check["status"]
            if status in ("verified", "relocated"):
                if status == "verified":
                    total_verified += 1
                else:
                    total_relocated += 1
                    warnings.append(f"技法卡 {cid} 证据：{check['reason']}")
                actual_eid = check["actual_era_id"]
                if claimed_era_id and actual_eid and claimed_era_id != actual_eid:
                    warnings.append(
                        f"技法卡 {cid} 证据声明时期 {claimed_era_id} 与语料实测 {actual_eid} 不符，已按实测覆盖"
                    )
                if actual_eid:
                    valid_eras_in_card.add(actual_eid)
                    all_verified_eras.add(actual_eid)
                verified_refs.append({
                    "window_id": check["window_id"],
                    "quote": quote,
                    "era_id": actual_eid or claimed_era_id,
                    "era": check["actual_era"],
                    "offset": check["offset"],
                    "note": note,
                    "verification_status": status,
                })
            else:
                total_rejected += 1
                errors.append(f"技法卡 {cid} 证据未通过回验：{check['reason']}")
                verified_refs.append({
                    "window_id": wid,
                    "quote": quote,
                    "era_id": claimed_era_id,
                    "era": "未分期",
                    "offset": None,
                    "note": note,
                    "verification_status": status,
                })

        valid_count = sum(
            1 for r in verified_refs if r["verification_status"] in ("verified", "relocated")
        )
        if valid_count < 2:
            errors.append(f"技法卡 {cid} 有效核验的原文证据不足 2 条（实际 {valid_count} 条）")
        if len(valid_eras_in_card) >= 2:
            has_cross_era_card = True

        updated = dict(card)
        updated["evidence_refs"] = verified_refs
        updated["verified_eras"] = sorted(valid_eras_in_card)
        verified_cards.append(updated)

    if require_cross_era and not has_cross_era_card:
        errors.append(
            "跨期证据校验未通过：至少一张技法卡必须自身包含来自 2 个不同实测时期（era_id）的核验证据"
        )
    if not is_fallback and len(distinct_corpus_eras) >= 3 and len(all_verified_eras) < 3:
        errors.append(
            f"全书跨期覆盖不足：语料共 {len(distinct_corpus_eras)} 个时期，"
            f"全部技法卡合计仅覆盖 {len(all_verified_eras)} 个实测时期（要求 ≥3 个时期）"
        )

    summary = {
        "verified": total_verified,
        "relocated": total_relocated,
        "rejected": total_rejected,
        "cross_era_satisfied": (True if not require_cross_era else has_cross_era_card),
        "cross_era_required": require_cross_era,
        "global_eras_covered": sorted(all_verified_eras),
    }
    return verified_cards, summary, errors, warnings
