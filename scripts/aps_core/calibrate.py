# -*- coding: utf-8 -*-
"""Tiered fidelity calibration, stylometric distance, author-aware anti-slop, and Critic-Refiner convergence."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from . import trim_decimal
from .metrics import CALIBRATION_METRIC_PATHS, analyze_text, dig_metric
from .privacy import check_copy_risk
from .slop_lint import lint_against_baseline
from .stylometry import compare_to_author_fingerprint

_SCENE_SPLIT_RE = re.compile(r"^\s*(?:-{3,}|={3,}|#{1,6}\s*场景[^\n]*)\s*$", re.M)
_SCENE_HEADING_RE = re.compile(r"^#{1,6}\s*场景")
_EXPLICIT_HEADER_LINE_RE = re.compile(r"^(?:#{1,6}\s*\S+|【[^】\n]{1,20}】|场景[0-9一二三四五六七八九十].{0,20})$")


def _strip_scene_delimiters(text: str) -> str:
    """Remove scene separators ('---'/'===') and '# 场景...' headers before prose measurement."""
    if not text:
        return ""
    return _SCENE_SPLIT_RE.sub("", text).strip()

_SCENE_TYPE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "日常": ("日常", "互动", "探索"),
    "对白": ("对白", "谈判", "博弈", "交锋"),
    "冲突": ("冲突", "打斗", "高压", "战斗"),
    "抉择": ("抉择", "危机", "关键", "决定", "情感"),
}

# (key, label, unit, default_tol, is_pct_point, tier)
_METRIC_SPEC: Tuple[Tuple[str, str, str, float, bool, str], ...] = (
    ("avg_sent_len", "平均句长", "字", 0.15, False, "hard"),
    ("short_sent_ratio", "短句率", "%", 0.10, True, "hard"),
    ("avg_para_len", "平均段长", "字", 0.25, False, "hard"),
    ("dialogue_ratio", "对话占比", "%", 0.10, True, "advisory"),
    ("bare_dialogue_ratio", "无标签对白率", "%", 0.15, True, "advisory"),
    ("metaphor_density", "比喻密度", "/千字", 0.35, False, "advisory"),
)

BLIND_REVIEW_RUBRIC: Tuple[Dict[str, str], ...] = (
    {
        "dimension": "语域词格与用词质感",
        "check_question": "试写的书面语/口语比例、四字格密度、修饰语克制度是否贴近目标的 prose_texture.lexical_register？",
    },
    {
        "dimension": "句内语序与节奏呼吸",
        "check_question": "短句爆发、长句分句走势与单句成段停顿是否像同一位写作者的呼吸，而非均匀的 AI 平行句？",
    },
    {
        "dimension": "对白潜台词与标签生态",
        "check_question": "人物对话的起句方式、标签精简度与无标签轮次是否符合 voiceprint_rules 且避免了装饰性情绪标签？",
    },
    {
        "dimension": "叙述立场与反面美学守线",
        "check_question": "是否严格守住了 L1 anti_style 禁写条款（例如未越界插入心理独白或感叹号抒情）？",
    },
    {
        "dimension": "去 AI 腔与整体辨识度",
        "check_question": "若隐去标签将无风格基线与本试写并列盲测，读者能否一眼辨认出哪篇更接近目标作家的独特手感？",
    },
)


def split_trial_scenes(trial_text: str | List[str], single_scene: bool = False) -> List[str]:
    """Split trial text on standalone '---' / '===' / '# 场景...' delimiters (unless single_scene=True)."""
    if isinstance(trial_text, list):
        return [str(p).strip() for p in trial_text if str(p).strip()]

    text = str(trial_text)
    if single_scene:
        cleaned = text.strip()
        return [cleaned] if cleaned else []

    parts: List[str] = []
    pending_heading = ""
    last = 0
    for match in _SCENE_SPLIT_RE.finditer(text):
        segment = text[last : match.start()]
        delimiter = match.group(0).strip()
        if segment.strip():
            parts.append(f"{pending_heading}\n{segment}" if pending_heading else segment)
            pending_heading = ""
        if _SCENE_HEADING_RE.match(delimiter):
            pending_heading = delimiter
        last = match.end()
    tail = text[last:]
    if tail.strip():
        parts.append(f"{pending_heading}\n{tail}" if pending_heading else tail)
    elif pending_heading and parts:
        # Stray trailing scene heading without body: ignore cleanly rather than inventing a 0-char scene
        pass
    return [p.strip() for p in parts if p and p.strip()]


def check_scene_contract(scenes: List[str], single_scene: bool = False) -> Dict[str, Any]:
    """Require 2-3 scenes >=800 chars (or 1 scene >=600 chars in single_scene held-out mode)."""
    issues: List[str] = []
    if single_scene:
        if len(scenes) < 1:
            issues.append("单场景回测须至少包含 1 个有效场景")
        for idx, scene in enumerate(scenes, 1):
            body_len = len(_strip_scene_delimiters(scene))
            if body_len < 600:
                issues.append(f"场景 {idx} 不足 600 字（实际 {body_len} 字）")
    else:
        if not (2 <= len(scenes) <= 3):
            issues.append(f"试写场景数须为 2–3 个（以 '---' 或 '# 场景' 分隔），实际 {len(scenes)} 个")
        for idx, scene in enumerate(scenes, 1):
            body_len = len(_strip_scene_delimiters(scene))
            if body_len < 800:
                issues.append(f"场景 {idx} 不足 800 字（实际 {body_len} 字）")

    labels: List[Optional[str]] = []
    for scene in scenes:
        first_line = next((ln.strip() for ln in scene.splitlines() if ln.strip()), "")
        # Only inspect scene-type keywords on explicit heading lines (never misread body prose)
        found = None
        if _EXPLICIT_HEADER_LINE_RE.match(first_line):
            for tname, kws in _SCENE_TYPE_KEYWORDS.items():
                if any(kw in first_line for kw in kws):
                    found = tname
                    break
        labels.append(found)

    distinct_labels = sorted({lbl for lbl in labels if lbl is not None})
    typed_count = sum(1 for lbl in labels if lbl is not None)
    if not single_scene and typed_count >= 2 and len(distinct_labels) < 2:
        issues.append(f"已标注场景类型但覆盖不足 2 类（当前仅：{', '.join(distinct_labels)}）")

    return {
        "scene_count": len(scenes),
        "char_counts": [len(_strip_scene_delimiters(s)) for s in scenes],
        "detected_types": labels,
        "single_scene_mode": single_scene,
        "issues": issues,
        "passed": len(issues) == 0,
    }


def evaluate_card_in_text(
    card: Dict[str, Any],
    text: str,
    reference_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Honest surface-marker audit (cannot prove full stylistic fidelity on its own)."""
    cid = str(card.get("id", "C00"))
    name = str(card.get("name", "未命名技法"))
    body = " ".join([
        name,
        str(card.get("mechanism", "")),
        *[str(s) for s in (card.get("protocol") or [])],
    ])

    profile = None
    markers: List[str] = []
    if any(t in body for t in ("比喻", "点染", "喻体")):
        profile, markers = "metaphor", ["宛若", "仿佛", "如同", "犹如", "宛如", "像", "如"]
    elif any(t in body for t in ("动作", "推拉", "切分", "动词")):
        profile, markers = "action", ["拔", "斩", "冲", "退", "踏", "抓", "挥", "握", "转身", "抬眼"]
    elif any(t in body for t in ("设问", "线索", "疑问", "反问")):
        profile, markers = "question", ["难道", "为何", "究竟", "？", "?"]
    elif any(t in body for t in ("省略号", "悬置")):
        profile, markers = "ellipsis", ["……", "..."]
    elif any(t in body for t in ("破折号", "揭底")):
        profile, markers = "dash", ["——", "--"]
    elif any(t in body for t in ("对话标签", "无标签", "裸对白", "标签", "对白", "台词", "声纹", "口吻")):
        profile, markers = "dialogue_tag", ["说道", "问道", "答道", "笑道", "说", "道", "问", "“", "「"]
    elif any(t in body for t in ("视角", "人称", "镜头", "景别", "限知", "全知")):
        profile, markers = "perspective", ["他", "她", "我", "你"]
    elif any(t in body for t in ("短句", "节奏", "段落", "换行", "收束", "转场", "留白", "悬念", "节拍")):
        profile, markers = "rhythm", []

    if profile is None:
        return {
            "id": cid,
            "name": name,
            "status": "manual_review_needed",
            "notes": "属语域/结构/潜台词类机制，须在人工盲测对比中核验",
        }

    if profile == "rhythm":
        paras = [p.strip() for p in text.splitlines() if p.strip()]
        short_paras = [p for p in paras if len(p) <= 10]
        if short_paras or len(paras) >= 4:
            return {
                "id": cid,
                "name": name,
                "status": "marker_detected",
                "notes": f"检测到段落节奏结构：{len(paras)} 段 / 极短段 {len(short_paras)} 段",
            }
        return {
            "id": cid,
            "name": name,
            "status": "marker_missing",
            "notes": "未检测到明显的段落呼吸切分",
        }

    hits = [m for m in markers if m in text]
    if not hits:
        return {
            "id": cid,
            "name": name,
            "status": "marker_missing",
            "notes": "试写未检测到该技法表层触发标记",
        }

    status = "marker_detected"
    notes = f"检测到表层标记：{'、'.join(hits[:3])}"
    ell_cnt = text.count("……") + text.count("...")
    dsh_cnt = text.count("——") + text.count("--")
    if profile == "ellipsis" and ell_cnt > max(3, len(text) // 350):
        status = "deformed"
        notes = "省略号密度过高，疑似发生技法退化"
    elif profile == "dash" and dsh_cnt > max(3, len(text) // 350):
        status = "deformed"
        notes = "破折号密度过高，疑似发生技法退化"
    elif profile == "dialogue_tag" and reference_metrics:
        card_blob = f"{card.get('name', '')} {card.get('mechanism', '')} {card.get('trigger', '')}"
        if "无标签" not in card_blob and "裸对白" not in card_blob:
            freqs = ((reference_metrics.get("dialogue_ecology") or {}).get("tag_frequencies")) or {}
            if isinstance(freqs, dict) and freqs:
                top_tag = max(sorted(freqs), key=lambda k: freqs[k])
                if top_tag and top_tag not in text:
                    status = "marker_missing"
                    notes = f"主力对话标签「{top_tag}」在试写中缺失"

    return {"id": cid, "name": name, "status": status, "notes": notes}


def _floor_half_width(key: str, ref_val: float) -> float:
    if key == "avg_sent_len":
        return max(2.0, abs(ref_val) * 0.12)
    if key == "short_sent_ratio":
        return 0.08
    if key == "avg_para_len":
        return max(4.0, abs(ref_val) * 0.20)
    if key == "dialogue_ratio":
        return 0.08
    if key == "bare_dialogue_ratio":
        return 0.12
    return max(1.2, abs(ref_val) * 0.25)


def _build_revision_directives(
    scene_contract: Dict[str, Any],
    copy_check: Dict[str, Any],
    slop_audit: Dict[str, Any],
    rhythm_rows: List[Dict[str, Any]],
    stylometry_audit: Dict[str, Any],
    deformed_cards: List[Dict[str, str]],
    baseline_not_beaten: bool = False,
) -> List[str]:
    """Synthesize 3-6 prioritized, concrete surgical rewrite directives for the next refinement round."""
    directives: List[str] = []
    if not scene_contract.get("passed"):
        directives.append(f"[格式红线] {'; '.join(scene_contract.get('issues') or [])}")
    if copy_check.get("is_copy_risk"):
        directives.append(f"[防抄袭红线] 重写与原文重合片段：{copy_check.get('reason', '')}")
    if baseline_not_beaten:
        b_dist = stylometry_audit.get("baseline_distance")
        t_dist = stylometry_audit.get("distance")
        if b_dist is not None and t_dist is not None:
            directives.append(f"[A/B 基线未胜出] 试写 D_HC={t_dist} 未严格低于基线 {b_dist}，须按下方特征压低溢出并补回骨架。")
        else:
            directives.append("[A/B 基线未胜出] 已开启 --require-beat-baseline，但未提供有效 --baseline 基线文本。")

    for fc in slop_audit.get("flagged_categories", [])[:2]:
        samples = fc.get("samples") or []
        loc = f"（例：第{samples[0]['line']}行「{samples[0]['match']}」）" if samples else ""
        directives.append(f"[去AI腔·{fc['label']}] 命中 {fc['hits']} 处{loc} — {fc['advice']}")

    for r in rhythm_rows:
        if r.get("status") == "failed":
            directives.append(
                f"[硬节拍修复·{r['metric']}] 当前 {r['trial']} 偏离允许区间 {r['threshold']}（基准 {r['reference']}），请针对性增减短句或分段切换。"
            )

    if stylometry_audit.get("available") and (baseline_not_beaten or stylometry_audit.get("status") in ("failed", "advisory")):
        over = stylometry_audit.get("top_overused") or []
        under = stylometry_audit.get("top_underused") or []
        if over:
            over_desc = "、".join(f"{x['label']}({x['ratio']}x)" for x in over[:3])
            directives.append(f"[文风过度偏移] 压低高频溢出特征：{over_desc}")
        if under:
            under_desc = "、".join(f"{x['label']}(当前{x['cand_rate']} vs 基准{x['ref_rate']})" for x in under[:3])
            directives.append(f"[文风骨架缺失] 补回原作者高频标志特征：{under_desc}")

    for dc in deformed_cards[:2]:
        directives.append(f"[技法防退化·{dc['id']}] {dc['notes']}")

    return directives[:6]


def _build_convergence_delta(
    prev_report: Dict[str, Any],
    curr_stylometry: Dict[str, Any],
    curr_slop: Dict[str, Any],
    curr_rhythm_rows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compare current calibration round against previous round to verify monotonic convergence."""
    prev_stylo = prev_report.get("stylometry_audit") or {}
    prev_slop = prev_report.get("slop_audit") or {}
    prev_rows = prev_report.get("rhythm_comparison") or []

    prev_dist = prev_stylo.get("distance")
    curr_dist = curr_stylometry.get("distance")
    dist_delta = (
        round(float(curr_dist) - float(prev_dist), 4)
        if (prev_dist is not None and curr_dist is not None)
        else None
    )
    prev_slop_hits = int(prev_slop.get("excess_hits", 0))
    curr_slop_hits = int(curr_slop.get("excess_hits", 0))
    prev_hard_fail = sum(1 for r in prev_rows if r.get("status") == "failed")
    curr_hard_fail = sum(1 for r in curr_rhythm_rows if r.get("status") == "failed")

    improved_signals = 0
    worsened_signals = 0
    if dist_delta is not None:
        if dist_delta < -0.003:
            improved_signals += 1
        elif dist_delta > 0.005:
            worsened_signals += 1
    if curr_slop_hits < prev_slop_hits:
        improved_signals += 1
    elif curr_slop_hits > prev_slop_hits:
        worsened_signals += 1
    if curr_hard_fail < prev_hard_fail:
        improved_signals += 1
    elif curr_hard_fail > prev_hard_fail:
        worsened_signals += 1

    converged = improved_signals > 0 and worsened_signals == 0
    recommendation = (
        "指标呈单调收敛趋势，可继续完成收尾验收。"
        if converged
        else "未见明确收敛；若连续两轮精修仍未达标，请停止在试写上硬修，回退检查 style_profile 中的 style_anchors 与 craft_cards 是否有传话失真。"
    )
    return {
        "prev_distance": prev_dist,
        "curr_distance": curr_dist,
        "distance_delta": dist_delta,
        "prev_slop_excess_hits": prev_slop_hits,
        "curr_slop_excess_hits": curr_slop_hits,
        "prev_hard_failures": prev_hard_fail,
        "curr_hard_failures": curr_hard_fail,
        "converged": converged,
        "recommendation": recommendation,
    }


def run_calibration(
    trial_text: str,
    style_profile: Dict[str, Any],
    reference_windows: Optional[List[str]] = None,
    baseline_text: Optional[str] = None,
    prev_report: Optional[Dict[str, Any]] = None,
    strict_stylometry: bool = False,
    single_scene: bool = False,
    require_beat_baseline: bool = False,
) -> Dict[str, Any]:
    """Run tiered calibration, Hellinger-Cosine stylometry, anti-slop lint, baseline A/B, and Critic-Refiner delta."""
    scenes = split_trial_scenes(trial_text, single_scene=single_scene)
    scene_contract = check_scene_contract(scenes, single_scene=single_scene)

    clean_trial = _strip_scene_delimiters(trial_text)
    clean_baseline = _strip_scene_delimiters(baseline_text) if baseline_text else None

    ref_metrics = style_profile.get("metrics") or {}
    bands = style_profile.get("natural_bands") or {}
    stylo_fp = style_profile.get("stylometry") or {}
    slop_baseline = style_profile.get("slop_baseline") or {}

    trial_metrics = analyze_text(clean_trial)
    baseline_metrics = analyze_text(clean_baseline) if clean_baseline else None

    per_scene_metrics: List[Dict[str, Any]] = []
    for idx, scene in enumerate(scenes, 1):
        clean_sc = _strip_scene_delimiters(scene)
        sm = analyze_text(clean_sc)
        per_scene_metrics.append({
            "scene": idx,
            "chars": len(clean_sc),
            "avg_sent_len": sm["sentence_cadence"]["avg_sent_len"],
            "short_sent_ratio_pct": sm["sentence_cadence"]["short_sent_ratio_pct"],
            "dialogue_ratio_pct": sm["dialogue_ecology"]["dialogue_ratio_pct"],
            "bare_dialogue_ratio_pct": sm["dialogue_ecology"]["bare_dialogue_ratio_pct"],
        })

    copy_check = check_copy_risk(clean_trial, reference_windows)

    rhythm_rows: List[Dict[str, Any]] = []
    baseline_rows: List[Dict[str, Any]] = []
    reasons: List[str] = list(scene_contract["issues"])
    advisory_notes: List[str] = []
    if copy_check["is_copy_risk"]:
        reasons.append(f"复制风险：{copy_check['reason']}")

    closer_count = 0
    drifted_count = 0
    similar_count = 0

    for key, label, unit, default_tol, is_pp, tier in _METRIC_SPEC:
        path = CALIBRATION_METRIC_PATHS[key]
        ref_val = float(dig_metric(ref_metrics, path) or 0.0)
        trial_val = float(dig_metric(trial_metrics, path) or 0.0)
        floor = _floor_half_width(key, ref_val)

        if key in bands and isinstance(bands[key], dict):
            lo = min(float(bands[key]["lo"]), max(0.0, ref_val - floor))
            hi = max(float(bands[key]["hi"]), ref_val + floor)
            basis = "author_band"
            in_band = lo <= trial_val <= hi
            scale = 100.0 if is_pp else 1.0
            threshold_desc = f"[{trim_decimal(lo * scale, 1)}, {trim_decimal(hi * scale, 1)}]{unit}"
            tol_span = max(hi - lo, floor)
        else:
            basis = "default_tolerance"
            if is_pp:
                in_band = abs(trial_val - ref_val) <= default_tol
                threshold_desc = f"±{trim_decimal(default_tol * 100.0, 0)}pp"
                tol_span = default_tol
            elif key == "metaphor_density" and ref_val < 1.5:
                in_band = abs(trial_val - ref_val) <= 1.2
                threshold_desc = "±1.2/千字"
                tol_span = 1.2
            else:
                tol_abs = max(floor, abs(ref_val) * default_tol)
                in_band = abs(trial_val - ref_val) <= tol_abs
                threshold_desc = f"±{trim_decimal(default_tol * 100.0, 0)}%"
                tol_span = tol_abs

        scale = 100.0 if is_pp else 1.0
        dev = (trial_val - ref_val) * scale
        if in_band:
            row_status = "passed"
        elif tier == "hard":
            row_status = "failed"
            reasons.append(
                f"{label}偏离核心节拍区间：基准 {trim_decimal(ref_val * scale, 1)}{unit}，"
                f"试写 {trim_decimal(trial_val * scale, 1)}{unit}（允许 {threshold_desc}）"
            )
        else:
            row_status = "advisory"
            advisory_notes.append(
                f"{label}存在场景波动提示：基准 {trim_decimal(ref_val * scale, 1)}{unit}，"
                f"试写 {trim_decimal(trial_val * scale, 1)}{unit}（参考 {threshold_desc}）"
            )

        rhythm_rows.append({
            "key": key,
            "metric": label,
            "tier": tier,
            "reference": f"{trim_decimal(ref_val * scale, 1)}{unit}",
            "trial": f"{trim_decimal(trial_val * scale, 1)}{unit}",
            "deviation": f"{'+' if dev >= 0 else ''}{trim_decimal(dev, 1)}{unit}",
            "threshold": threshold_desc,
            "basis": basis,
            "status": row_status,
        })

        if baseline_metrics is not None:
            base_val = float(dig_metric(baseline_metrics, path) or 0.0)
            base_err = abs(base_val - ref_val)
            trial_err = abs(trial_val - ref_val)
            margin = max(1e-6, tol_span * 0.05)
            if trial_err + margin < base_err:
                conv = "closer"
                closer_count += 1
            elif trial_err > base_err + margin:
                conv = "drifted"
                drifted_count += 1
            else:
                conv = "similar"
                similar_count += 1
            baseline_rows.append({
                "key": key,
                "metric": label,
                "reference": f"{trim_decimal(ref_val * scale, 1)}{unit}",
                "baseline": f"{trim_decimal(base_val * scale, 1)}{unit}",
                "trial": f"{trim_decimal(trial_val * scale, 1)}{unit}",
                "baseline_err": trim_decimal(base_err * scale, 2),
                "trial_err": trim_decimal(trial_err * scale, 2),
                "convergence": conv,
            })

    craft_checks = [
        evaluate_card_in_text(card, clean_trial, ref_metrics)
        for card in (style_profile.get("craft_cards") or [])
    ]
    deformed_cards = [c for c in craft_checks if c["status"] == "deformed"]
    for dc in deformed_cards:
        reasons.append(f"技法 {dc['id']}({dc['name']}) 发生退化：{dc['notes']}")

    stylometry_audit = compare_to_author_fingerprint(clean_trial, stylo_fp, top_k=5)
    if clean_baseline and stylometry_audit.get("available"):
        base_stylo = compare_to_author_fingerprint(clean_baseline, stylo_fp, top_k=3)
        b_dist = base_stylo.get("distance")
        t_dist = stylometry_audit.get("distance")
        stylometry_audit["baseline_distance"] = b_dist
        if b_dist is not None and t_dist is not None:
            stylometry_audit["converged_vs_baseline"] = t_dist < b_dist
            if b_dist > 0:
                stylometry_audit["distance_reduction_pct"] = round((b_dist - t_dist) * 100.0 / b_dist, 1)
            else:
                stylometry_audit["distance_reduction_pct"] = 0.0 if t_dist == 0 else -100.0

    baseline_not_beaten = False
    if require_beat_baseline:
        if not clean_baseline:
            baseline_not_beaten = True
            reasons.append("开启了 --require-beat-baseline 但未提供有效的 --baseline 基线文本")
        elif stylometry_audit.get("available") and stylometry_audit.get("converged_vs_baseline") is False:
            baseline_not_beaten = True
            reasons.append(
                f"A/B 基线对比未胜出：试写 D_HC={stylometry_audit.get('distance')} 未优于无风格基线 {stylometry_audit.get('baseline_distance')}"
            )

    if stylometry_audit.get("available"):
        st_status = stylometry_audit["status"]
        if st_status == "failed" or (strict_stylometry and st_status == "advisory"):
            reasons.append(
                f"法医文风距离超标：Hellinger-Cosine D_HC={stylometry_audit['distance']}（status={st_status}）"
            )
        elif st_status == "advisory":
            advisory_notes.append(
                f"法医文风距离提示：D_HC={stylometry_audit['distance']}，处于作者自相似带边缘"
            )

    slop_audit = lint_against_baseline(clean_trial, slop_baseline)
    if clean_baseline:
        base_slop = lint_against_baseline(clean_baseline, slop_baseline)
        slop_audit["baseline_excess_hits"] = base_slop.get("excess_hits", 0)
        slop_audit["baseline_excess_rate_per_1k"] = base_slop.get("excess_rate_per_1k", 0.0)

    if slop_audit["status"] == "failed":
        cat_names = "、".join(fc["label"] for fc in slop_audit.get("flagged_categories", []))
        reasons.append(
            f"中文小说 AI-Slop 检测未通过（超标 {slop_audit['excess_hits']} 处 / {slop_audit['excess_rate_per_1k']}/千字：{cat_names}）"
        )
    elif slop_audit["status"] == "advisory":
        cat_names = "、".join(fc["label"] for fc in slop_audit.get("flagged_categories", []))
        advisory_notes.append(
            f"中文小说 AI-Slop 轻度提示（超标 {slop_audit['excess_hits']} 处：{cat_names}）"
        )

    revision_directives = _build_revision_directives(
        scene_contract=scene_contract,
        copy_check=copy_check,
        slop_audit=slop_audit,
        rhythm_rows=rhythm_rows,
        stylometry_audit=stylometry_audit,
        deformed_cards=deformed_cards,
        baseline_not_beaten=baseline_not_beaten,
    )

    convergence_delta = (
        _build_convergence_delta(prev_report, stylometry_audit, slop_audit, rhythm_rows)
        if isinstance(prev_report, dict) and prev_report
        else None
    )

    anti_style = ((style_profile.get("contract") or {}).get("anti_style")) or []
    diagnostic_checklist: Dict[str, Any] = {
        "hard_failures": [r for r in rhythm_rows if r["status"] == "failed"],
        "advisory_metrics": [r for r in rhythm_rows if r["status"] == "advisory"],
        "anti_style_audit_items": list(anti_style),
        "craft_audit_items": craft_checks,
        "blind_review_rubric": list(BLIND_REVIEW_RUBRIC),
    }

    baseline_summary = None
    if baseline_metrics is not None:
        baseline_summary = {
            "closer_count": closer_count,
            "similar_count": similar_count,
            "drifted_count": drifted_count,
            "total_metrics": len(baseline_rows),
        }

    stylo_failed = (
        stylometry_audit.get("available")
        and (
            stylometry_audit.get("status") == "failed"
            or (strict_stylometry and stylometry_audit.get("status") == "advisory")
        )
    )
    overall_passed = (
        scene_contract["passed"]
        and (not copy_check["is_copy_risk"])
        and all(r["status"] != "failed" for r in rhythm_rows)
        and (not deformed_cards)
        and (not stylo_failed)
        and (not baseline_not_beaten)
        and (slop_audit["status"] != "failed")
    )

    return {
        "status": "passed" if overall_passed else "failed",
        "scene_contract": scene_contract,
        "copy_check": copy_check,
        "stylometry_audit": stylometry_audit,
        "slop_audit": slop_audit,
        "rhythm_comparison": rhythm_rows,
        "per_scene_metrics": per_scene_metrics,
        "craft_card_checks": craft_checks,
        "baseline_comparison": baseline_rows if baseline_metrics is not None else None,
        "baseline_summary": baseline_summary,
        "convergence_delta": convergence_delta,
        "revision_directives": revision_directives,
        "advisory_notes": advisory_notes,
        "diagnostic_checklist": diagnostic_checklist,
        "reasons": reasons,
    }


def render_calibration_markdown(result: Dict[str, Any]) -> str:
    """Render a concise Markdown summary of tiered calibration, stylometry, anti-slop, and directives."""
    sa = result.get("stylometry_audit") or {}
    slop = result.get("slop_audit") or {}
    lines = [
        f"# 保真闭环校准报告：{result['status'].upper()}",
        "",
        f"- **场景契约**：{'通过' if result['scene_contract']['passed'] else '未通过'}"
        f"（{result['scene_contract']['scene_count']} 个场景，字数 {result['scene_contract']['char_counts']}）",
        f"- **防复制检测**：{'风险' if result['copy_check']['is_copy_risk'] else '通过'}"
        f"（最长一致 {result['copy_check']['longest_match']} 字，5-gram 重叠 {result['copy_check']['five_gram_overlap']}）",
    ]
    if sa.get("available"):
        sband = sa.get("self_distance_band") or {}
        base_str = ""
        if sa.get("baseline_distance") is not None:
            base_str = f" · 对比基线 `{sa['baseline_distance']}`（距缩 {sa.get('distance_reduction_pct', 0)}%）"
        lines.append(
            f"- **法医文风距离（Hellinger-Cosine）**：`{sa['distance']}`（判定 `{sa['status']}`"
            f"，作者理想上限 `{sband.get('ideal_ceiling', '-')}` / 合格上限 `{sband.get('acceptable_ceiling', '-')}`）{base_str}"
        )
    if slop:
        ex_cnt = len(slop.get("exempted_categories") or [])
        base_slop_str = (
            f" · 基线超标 `{slop['baseline_excess_hits']}` 处"
            if slop.get("baseline_excess_hits") is not None
            else ""
        )
        lines.append(
            f"- **中文小说 Anti-Slop**：`{slop.get('status', 'passed')}`"
            f"（超标命中 {slop.get('excess_hits', 0)} 处 / {slop.get('excess_rate_per_1k', 0)}/千字 · "
            f"原著基线豁免 {ex_cnt} 类）{base_slop_str}"
        )

    lines.extend([
        "",
        "## 分层节拍对照（hard 阻断 / advisory 提示）",
        "",
        "| 指标 | 层级 | 基线 | 试写 | 偏差 | 允许区间 | 依据 | 判定 |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for r in result["rhythm_comparison"]:
        lines.append(
            f"| {r['metric']} | {r['tier']} | {r['reference']} | {r['trial']} | "
            f"{r['deviation']} | {r['threshold']} | {r['basis']} | {r['status']} |"
        )
    lines.append("")

    if sa.get("available") and (sa.get("top_overused") or sa.get("top_underused")):
        lines.extend([
            "## 法医文风 Top 漂移归因",
            "",
            "| 方向 | 特征 | 原著基线 | 试写实测 | 倍率/贡献 |",
            "|---|---|---|---|---|",
        ])
        for x in (sa.get("top_overused") or [])[:4]:
            lines.append(
                f"| 过度溢出 | {x['label']} | {x['ref_rate']} | {x['cand_rate']} | {x['ratio']}x |"
            )
        for x in (sa.get("top_underused") or [])[:4]:
            lines.append(
                f"| 显著缺失 | {x['label']} | {x['ref_rate']} | {x['cand_rate']} | {x['ratio']}x |"
            )
        lines.append("")

    if slop.get("flagged_categories") or slop.get("exempted_categories"):
        lines.extend(["## 中文小说 AI-Slop 细项诊断", ""])
        for fc in slop.get("flagged_categories", []):
            lines.append(
                f"- **超标 · {fc['label']}**：命中 {fc['hits']} 次（{fc['rate_per_1k']}/千字，允许 {fc['allowed_rate']}）— {fc['advice']}"
            )
        for ex in slop.get("exempted_categories", []):
            lines.append(
                f"- *豁免 · {ex['label']}*：试写 {ex['rate_per_1k']}/千字在原著基线（{ex['author_base_rate']}/千字）双倍容差内"
            )
        lines.append("")

    if result.get("baseline_comparison"):
        bs = result.get("baseline_summary") or {}
        lines.extend([
            f"## 对比基线收敛度（无风格基线 vs 风格试写：收敛 {bs.get('closer_count', 0)}/{bs.get('total_metrics', 0)} 项）",
            "",
            "| 指标 | 作家基准 | 无风格基线 | 风格试写 | 基线误差 | 试写误差 | 收敛判定 |",
            "|---|---|---|---|---|---|---|",
        ])
        for b in result["baseline_comparison"]:
            lines.append(
                f"| {b['metric']} | {b['reference']} | {b['baseline']} | {b['trial']} | "
                f"{b['baseline_err']} | {b['trial_err']} | {b['convergence']} |"
            )
        lines.append("")

    if result.get("convergence_delta"):
        cd = result["convergence_delta"]
        lines.extend([
            f"## 跨轮精修收敛对比（`{'已收敛' if cd['converged'] else '未收敛'}`）",
            "",
            f"- **文风距离**：`{cd['prev_distance']}` → `{cd['curr_distance']}`（变化 `{cd['distance_delta']}`）",
            f"- **Hard 失败项**：{cd['prev_hard_failures']} → {cd['curr_hard_failures']} · **AI-Slop 超标**：{cd['prev_slop_excess_hits']} → {cd['curr_slop_excess_hits']}",
            f"- **结论**：{cd['recommendation']}",
            "",
        ])

    if result["per_scene_metrics"]:
        lines.extend([
            "## 分场景实测",
            "",
            "| 场景 | 字数 | 平均句长 | 短句率 | 对话占比 | 无标签对白率 |",
            "|---|---|---|---|---|---|",
        ])
        for sm in result["per_scene_metrics"]:
            lines.append(
                f"| 场景 {sm['scene']} | {sm['chars']} | {sm['avg_sent_len']} | {sm['short_sent_ratio_pct']} | {sm['dialogue_ratio_pct']} | {sm['bare_dialogue_ratio_pct']} |"
            )
        lines.append("")

    if result.get("revision_directives"):
        lines.append("## 定向精修指令（Critic-Refiner Directives）")
        for idx, d in enumerate(result["revision_directives"], 1):
            lines.append(f"{idx}. {d}")
        lines.append("")

    if result.get("advisory_notes"):
        lines.append("## 场景提示（Advisory，不阻断）")
        for note in result["advisory_notes"]:
            lines.append(f"- {note}")
        lines.append("")

    if result["reasons"]:
        lines.append("## 未通过原因")
        for reason in result["reasons"]:
            lines.append(f"- {reason}")
        lines.append("")

    lines.append("## 人工/Agent 五维盲测核查清单")
    for item in (result.get("diagnostic_checklist") or {}).get("blind_review_rubric", []):
        lines.append(f"- **{item['dimension']}**：{item['check_question']}")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
