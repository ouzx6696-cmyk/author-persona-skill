# -*- coding: utf-8 -*-
"""v13.0 profile schema validation, register axes, reading coverage gate, and quality self-assessment."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from . import REGISTER_AXES, SCHEMA_VERSION, SCENE_MODES
from .metrics import is_valid_metric_anchor

ALLOWED_PROFILE_KEYS = frozenset({
    "schema_version",
    "contract",
    "prose_texture",
    "rhythm_diagnosis",
    "style_anchors",
    "craft_cards",
    "narrative_mind",
    "scene_grammar",
    "voiceprint_rules",
    "desensitization_map",
    "reading_coverage",
})

PROSE_TEXTURE_SPECS = (
    ("lexical_register", 25),
    ("syntactic_habits", 25),
    ("narratorial_stance", 25),
    ("imagery_palette", 20),
)

RHYTHM_DIAGNOSIS_KEYS = (
    "sentence_cadence",
    "paragraph_breathing",
    "dialogue_ecology",
    "punctuation_valve",
    "narration_and_description",
    "rhetoric_and_evolution",
)

NARRATIVE_MIND_KEYS = (
    "attention_order",
    "info_control",
    "conflict_escalation",
    "cost_management",
    "closure",
    "long_arc",
    "adaptation_boundary",
)

CRAFT_TERMS = (
    "句长", "短句", "长句", "分句", "从句", "句子", "单句", "句式", "每句", "问句", "短句簇",
    "动词", "副词", "名词", "形容词", "代词", "及物", "修饰词", "词性", "动词链", "连用",
    "段落", "段长", "换行", "分段", "极短段", "单句成段", "句群",
    "标点", "逗号", "句号", "省略号", "破折号", "感叹号", "问号", "冒号",
    "对话标签", "无标签", "裸对白", "标签", "说话人", "对白", "台词", "口癖", "口吻", "声纹",
    "设问", "反问", "疑问", "自问", "潜台词",
    "比喻", "排比", "反复", "白描", "点染", "点题", "动作描写", "心理描写", "环境描写", "感官",
    "外化", "通感", "意象", "视角", "人称", "限知", "全知", "镜头", "景别",
    "节奏", "转场", "收束", "钩子", "留白", "悬念", "铺垫", "信息密度", "节拍", "引语", "铺陈",
    "语域", "四字格", "口语", "文言", "倒装", "流水句", "补刀", "反讽", "吐槽", "独白", "心理",
    "定语", "虚词", "语气词",
)

PLOT_DOMAIN_TERMS = (
    "功法", "修炼", "升级", "突破", "打脸", "夺嫡", "王朝", "帝国", "战争", "战役",
    "发明", "工业", "制度", "种田", "系统", "穿越", "副本", "秘境", "宝藏", "装备",
    "魔法体系", "神明", "教廷", "复仇", "夺宝",
)

_GENERIC_CARD_NAMES = frozenset({"动作描写", "心理描写", "环境描写", "外貌描写", "语言描写"})
_VAGUE_TRIGGERS = frozenset({"需要时", "合适的时候", "看情况", "随时", "任意时候"})
_VAGUE_CONTRACTS = frozenset({"提升文笔", "增强可读性", "增加代入感", "优化节奏", "提高质量"})

GENERIC_TABOO_PHRASES = (
    "总而言之", "综上所述", "值得注意的是", "由此可见",
    "我们可以看到", "从这个角度来看", "需要指出的是", "值得一提的是", "必须承认的是",
)

_WINDOW_ANCHOR_RE = re.compile(r"\[(W\d+)\]")


def _check_str(obj: Dict[str, Any], key: str, min_len: int, prefix: str, errors: List[str]) -> str:
    val = str(obj.get(key, "")).strip()
    if not val:
        errors.append(f"{prefix}.{key} 不能为空")
    elif len(val) < min_len:
        errors.append(f"{prefix}.{key} 长度不足（实际 {len(val)} 字，要求 ≥{min_len} 字）")
    return val


def validate_profile(
    profile: Any,
    survey: Dict[str, Any],
) -> Tuple[List[str], List[str]]:
    """Validate v13.0 profile.json against schema, craft gates, and metric anchors."""
    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(profile, dict):
        return (["profile.json 顶层必须是 JSON 对象"], [])

    unknown = sorted(k for k in profile.keys() if k not in ALLOWED_PROFILE_KEYS)
    if unknown:
        errors.append(f"profile.json 顶层含非法字段：{', '.join(unknown)}")

    sv = str(profile.get("schema_version", "")).strip()
    if sv != SCHEMA_VERSION:
        errors.append(f"schema_version 必须为 \"{SCHEMA_VERSION}\"，实际为 \"{sv or '缺失'}\"")

    # 1. L1 Contract
    contract = profile.get("contract")
    if not isinstance(contract, dict):
        errors.append("contract 必须是对象")
    else:
        _check_str(contract, "positioning", 8, "contract", errors)
        _check_str(contract, "reader_promise", 12, "contract", errors)
        _check_str(contract, "narrative_voice", 12, "contract", errors)
        anti = contract.get("anti_style")
        if not isinstance(anti, list) or not (2 <= len(anti) <= 5):
            errors.append("contract.anti_style 必须是包含 2–5 条的数组")
        else:
            for idx, item in enumerate(anti, 1):
                s = str(item or "").strip()
                if len(s) < 6:
                    errors.append(f"contract.anti_style[{idx}] 过短（≥6 字）")

    # 2. L2 Prose Texture & Rhythm Diagnosis
    ptext = profile.get("prose_texture")
    if not isinstance(ptext, dict):
        errors.append("prose_texture 必须是对象")
    else:
        for pkey, min_len in PROSE_TEXTURE_SPECS:
            _check_str(ptext, pkey, min_len, "prose_texture", errors)
        raxes = ptext.get("register_axes")
        if not isinstance(raxes, dict):
            errors.append("prose_texture.register_axes 必须是包含 5 轴语域刻度的对象")
        else:
            for axis in REGISTER_AXES:
                entry = raxes.get(axis)
                if not isinstance(entry, dict):
                    errors.append(f"prose_texture.register_axes.{axis} 必须是对象（含 score 与 anchor）")
                    continue
                score = entry.get("score")
                if not isinstance(score, int) or isinstance(score, bool) or not (1 <= score <= 5):
                    errors.append(f"prose_texture.register_axes.{axis}.score 必须为 1–5 的整数")
                _check_str(entry, "anchor", 8, f"prose_texture.register_axes.{axis}", errors)

    rdiag = profile.get("rhythm_diagnosis")
    if not isinstance(rdiag, dict):
        errors.append("rhythm_diagnosis 必须是对象")
    else:
        for key in RHYTHM_DIAGNOSIS_KEYS:
            _check_str(rdiag, key, 50, "rhythm_diagnosis", errors)

    # 2.5 L3 Style Anchors (2-3 cohesive full-scene non-source passages)
    anchors_block = profile.get("style_anchors")
    if not isinstance(anchors_block, list) or not (2 <= len(anchors_block) <= 3):
        errors.append("style_anchors 必须是包含 2–3 段整段锚点范文的数组")
    else:
        seen_anchor_ids = set()
        anchor_modes = set()
        for idx, item in enumerate(anchors_block, 1):
            if not isinstance(item, dict):
                errors.append(f"style_anchors[{idx}] 必须是 JSON 对象")
                continue
            aid = str(item.get("id", f"#{idx}")).strip() or f"#{idx}"
            if aid in seen_anchor_ids:
                errors.append(f"style_anchors ID 重复：{aid}")
            seen_anchor_ids.add(aid)

            smode = str(item.get("scene_mode", "")).strip()
            if smode not in SCENE_MODES:
                errors.append(
                    f"style_anchors[{aid}].scene_mode 必须为 {'/'.join(SCENE_MODES)} 之一"
                )
            else:
                anchor_modes.add(smode)

            _check_str(item, "title", 4, f"style_anchors[{aid}]", errors)
            _check_str(item, "scenario", 8, f"style_anchors[{aid}]", errors)
            passage = _check_str(item, "passage", 200, f"style_anchors[{aid}]", errors)
            if len(passage) > 600:
                errors.append(
                    f"style_anchors[{aid}].passage 过长（实际 {len(passage)} 字，要求 200–600 字）"
                )
            _check_str(item, "self_calibration_note", 20, f"style_anchors[{aid}]", errors)

        if len(anchor_modes) < 2:
            errors.append("style_anchors 须至少覆盖 2 种不同的 scene_mode（如 daily 与 conflict）")

    # 3. L3 Craft Cards
    metrics = survey.get("metrics") or {}
    total_chars = int((metrics.get("text_summary") or {}).get("total_chars", 0))
    min_cards = 3 if total_chars < 15000 else 4
    max_cards = 7

    cards = profile.get("craft_cards")
    if not isinstance(cards, list):
        errors.append("craft_cards 必须是数组")
    else:
        if not (min_cards <= len(cards) <= max_cards):
            errors.append(
                f"craft_cards 数量须为 {min_cards}–{max_cards} 张，实际 {len(cards)} 张"
            )
        seen_ids = set()
        for idx, card in enumerate(cards, 1):
            if not isinstance(card, dict):
                errors.append(f"craft_cards[{idx}] 必须是 JSON 对象")
                continue
            cid = str(card.get("id", f"#{idx}")).strip() or f"#{idx}"
            if cid in seen_ids:
                errors.append(f"技法卡 ID 重复：{cid}")
            seen_ids.add(cid)

            name = _check_str(card, "name", 3, f"craft_cards[{cid}]", errors)
            if name in _GENERIC_CARD_NAMES:
                errors.append(f"技法卡 {cid}: name「{name}」为词典通用词，不能体现具体行文机制")

            mech = _check_str(card, "mechanism", 15, f"craft_cards[{cid}]", errors)
            serves = _check_str(card, "serves_contract", 8, f"craft_cards[{cid}]", errors)
            if serves in _VAGUE_CONTRACTS:
                errors.append(f"技法卡 {cid}: serves_contract「{serves}」过于空泛，须指明可判断的读者效果")

            trigger = _check_str(card, "trigger", 6, f"craft_cards[{cid}]", errors)
            if trigger in _VAGUE_TRIGGERS:
                errors.append(f"技法卡 {cid}: trigger「{trigger}」不可执行，须给出具体写作信号")

            protocol = card.get("protocol")
            if not isinstance(protocol, list) or not (3 <= len(protocol) <= 5):
                errors.append(f"技法卡 {cid}: protocol 须为 3–5 步操作列表")
                proto_text = ""
            else:
                for s_idx, step in enumerate(protocol, 1):
                    if len(str(step or "").strip()) < 6:
                        errors.append(f"技法卡 {cid}: protocol[{s_idx}] 过短（≥6 字）")
                proto_text = " ".join(str(s) for s in protocol)

            # Craft-mechanism content gate
            body = f"{name} {mech} {proto_text}"
            craft_hits = [t for t in CRAFT_TERMS if t in body]
            plot_hits = [t for t in PLOT_DOMAIN_TERMS if t in body]
            if not craft_hits:
                errors.append(
                    f"技法卡 {cid}: 名称/机理/步骤中未检测到行文层机制词，疑似情节梗概或题材设定"
                )
            elif len(plot_hits) >= 2:
                warnings.append(
                    f"技法卡 {cid}: 含多个题材域词 {plot_hits}，请复核是否偏离行文机制"
                )

            # Failure mode 3-tuple
            fm = card.get("failure_mode")
            if not isinstance(fm, dict):
                errors.append(f"技法卡 {cid}: failure_mode 必须是含三要素的对象")
            else:
                _check_str(fm, "forbidden_scene", 4, f"craft_cards[{cid}].failure_mode", errors)
                _check_str(fm, "degradation_cause", 6, f"craft_cards[{cid}].failure_mode", errors)
                _check_str(fm, "mitigation", 6, f"craft_cards[{cid}].failure_mode", errors)

            # Metric anchors
            anchors = card.get("metric_anchors")
            if not isinstance(anchors, list) or not anchors:
                errors.append(f"技法卡 {cid}: metric_anchors 必须至少绑定 1 个实测指标路径")
            else:
                for anchor in anchors:
                    if not is_valid_metric_anchor(str(anchor), metrics):
                        errors.append(f"技法卡 {cid}: 无效的 metric_anchor '{anchor}'")

            # Evidence refs shape (deep corpus check runs in evidence.py)
            erefs = card.get("evidence_refs")
            if not isinstance(erefs, list) or len(erefs) < 2:
                errors.append(f"技法卡 {cid}: evidence_refs 至少需要 2 条")
            else:
                for e_idx, ref in enumerate(erefs, 1):
                    if not isinstance(ref, dict):
                        errors.append(f"技法卡 {cid}: evidence_refs[{e_idx}] 必须是对象")
                        continue
                    if not str(ref.get("window_id", "")).strip():
                        errors.append(f"技法卡 {cid}: evidence_refs[{e_idx}] 缺少 window_id")
                    if not str(ref.get("quote", "")).strip():
                        errors.append(f"技法卡 {cid}: evidence_refs[{e_idx}] 缺少 quote")
                    note = str(ref.get("note", "")).strip()
                    if len(note) < 8:
                        errors.append(
                            f"技法卡 {cid}: evidence_refs[{e_idx}].note 过短（≥8 字，说明如何体现技法）"
                        )

            # Isomorphic synthetic demo
            demo = card.get("isomorphic_demo")
            if not isinstance(demo, dict):
                errors.append(f"技法卡 {cid}: isomorphic_demo 必须是对象")
            else:
                _check_str(demo, "scenario", 6, f"craft_cards[{cid}].isomorphic_demo", errors)
                _check_str(demo, "positive", 40, f"craft_cards[{cid}].isomorphic_demo", errors)
                _check_str(demo, "negative", 25, f"craft_cards[{cid}].isomorphic_demo", errors)
                _check_str(demo, "contrast_note", 15, f"craft_cards[{cid}].isomorphic_demo", errors)

            for lvl_key in ("transferability", "confidence"):
                val = str(card.get(lvl_key, "")).strip().lower()
                if val not in ("high", "mid", "low"):
                    errors.append(f"技法卡 {cid}: {lvl_key} 必须为 high/mid/low")

    # 4. L4 Narrative Mind
    mind = profile.get("narrative_mind")
    if not isinstance(mind, dict):
        errors.append("narrative_mind 必须是对象")
    else:
        for key in NARRATIVE_MIND_KEYS:
            _check_str(mind, key, 20, "narrative_mind", errors)

    # 5. L4 Scene Grammar
    sg = profile.get("scene_grammar")
    if not isinstance(sg, dict):
        errors.append("scene_grammar 必须是对象")
    else:
        for mode in SCENE_MODES:
            entry = sg.get(mode)
            if not isinstance(entry, dict):
                errors.append(f"scene_grammar.{mode} 必须是对象")
                continue
            for sub in ("rhythm_shift", "dialogue_shift", "focus", "avoid"):
                _check_str(entry, sub, 4, f"scene_grammar.{mode}", errors)

    # 6. Voiceprint Rules
    speakers = ((metrics.get("dialogue_ecology") or {}).get("high_confidence_speakers")) or []
    vrules = profile.get("voiceprint_rules")
    if not isinstance(vrules, list):
        errors.append("voiceprint_rules 必须是数组")
    else:
        if len(speakers) >= 2 and len(vrules) < 2:
            errors.append(
                f"语料检出 {len(speakers)} 名高置信说话人，voiceprint_rules 至少须提供 2 条原型规则"
            )
        for idx, item in enumerate(vrules, 1):
            if not isinstance(item, dict):
                errors.append(f"voiceprint_rules[{idx}] 必须是对象")
                continue
            _check_str(item, "archetype", 2, f"voiceprint_rules[{idx}]", errors)
            _check_str(item, "tone_rule", 4, f"voiceprint_rules[{idx}]", errors)
            _check_str(item, "tag_and_opener_rule", 4, f"voiceprint_rules[{idx}]", errors)
            _check_str(item, "taboo", 4, f"voiceprint_rules[{idx}]", errors)

    if "desensitization_map" not in profile or not isinstance(profile.get("desensitization_map"), dict):
        errors.append("desensitization_map 必须是对象（无须映射时可为空对象 {}）")

    # 7. Auditable Phase 2 Reading Coverage Gate
    windows_meta = survey.get("windows") or []
    valid_windows: Dict[str, str] = {
        str(w.get("window_id", "")).strip(): str(w.get("era_id", "")).strip()
        for w in windows_meta
        if isinstance(w, dict) and str(w.get("window_id", "")).strip()
    }
    rcov = profile.get("reading_coverage")
    if not isinstance(rcov, list) or not rcov:
        errors.append("reading_coverage 必须是非空数组（记录 Phase 2 实际精读过的窗口与观察）")
    else:
        covered_wids = set()
        observations: List[str] = []
        for idx, item in enumerate(rcov, 1):
            if not isinstance(item, dict):
                errors.append(f"reading_coverage[{idx}] 必须是对象")
                continue
            wid = str(item.get("window_id", "")).strip()
            if not wid:
                errors.append(f"reading_coverage[{idx}] 缺少 window_id")
            elif valid_windows and wid not in valid_windows:
                errors.append(f"reading_coverage[{idx}].window_id '{wid}' 不存在于 survey.windows")
            else:
                covered_wids.add(wid)
            obs = _check_str(item, "observation", 12, f"reading_coverage[{idx}]", errors)
            if obs:
                observations.append(obs)

        if len(observations) >= 3:
            distinct_obs = len({re.sub(r"\s+", "", o) for o in observations})
            req_distinct = max(2, math.ceil(len(observations) * 0.7))
            if distinct_obs < req_distinct:
                errors.append(
                    f"reading_coverage 存在大面积重复套话（去重仅 {distinct_obs}/{len(observations)} 条，要求 ≥{req_distinct} 条独立观察）"
                )

        if valid_windows:
            req_windows = max(1, math.ceil(len(valid_windows) * 0.6))
            if len(covered_wids) < req_windows:
                errors.append(
                    f"reading_coverage 覆盖窗口不足（已覆盖 {len(covered_wids)}/{len(valid_windows)}，要求 ≥{req_windows}）"
                )
            is_fallback = bool((survey.get("sampling") or {}).get("is_fallback", False))
            available_eras = {e for e in valid_windows.values() if e}
            covered_eras = {valid_windows[wid] for wid in covered_wids if valid_windows.get(wid)}
            if not is_fallback and len(available_eras) >= 3 and len(covered_eras) < 3:
                errors.append(
                    f"reading_coverage 跨时期覆盖不足（已覆盖 {len(covered_eras)} 个时期，要求 ≥3）"
                )
            elif not is_fallback and len(available_eras) == 2 and len(covered_eras) < 2:
                errors.append("reading_coverage 须覆盖全部 2 个可用时期")

    return errors, warnings


def summarize_reading_coverage(
    profile: Dict[str, Any],
    survey: Dict[str, Any],
) -> Dict[str, Any]:
    """Produce a leak-free numeric summary of Phase 2 close-reading coverage."""
    windows_meta = survey.get("windows") or []
    valid_windows: Dict[str, str] = {
        str(w.get("window_id", "")).strip(): str(w.get("era_id", "")).strip()
        for w in windows_meta
        if isinstance(w, dict) and str(w.get("window_id", "")).strip()
    }
    rcov = profile.get("reading_coverage") if isinstance(profile.get("reading_coverage"), list) else []
    covered_wids = sorted({
        str(item.get("window_id", "")).strip()
        for item in rcov
        if isinstance(item, dict) and str(item.get("window_id", "")).strip() in valid_windows
    })
    eras_covered = sorted({valid_windows[w] for w in covered_wids if valid_windows.get(w)})
    total = len(valid_windows)
    pct = round((len(covered_wids) * 100.0 / total), 1) if total else 0.0
    return {
        "covered_windows": len(covered_wids),
        "total_windows": total,
        "coverage_pct": pct,
        "eras_covered": eras_covered,
    }


def assess_quality(
    profile: Dict[str, Any],
    windows_by_id: Dict[str, Dict[str, Any]],
    era_count: int = 1,
    is_fallback: bool = False,
) -> Dict[str, Any]:
    """Non-blocking quality self-assessment (depth, cross-era long_arc, anti-slop)."""
    notes: List[str] = []

    rdiag = profile.get("rhythm_diagnosis") or {}
    partial_sections = [
        k for k in RHYTHM_DIAGNOSIS_KEYS
        if len(str(rdiag.get(k, "")).strip()) < 100
    ]
    if partial_sections:
        notes.append(f"以下定量诊断小节篇幅偏短（<100 字）：{', '.join(partial_sections)}")

    long_arc = str((profile.get("narrative_mind") or {}).get("long_arc", ""))
    cited_wids = _WINDOW_ANCHOR_RE.findall(long_arc)
    long_arc_eras = sorted({
        str(windows_by_id[wid].get("era_id", ""))
        for wid in cited_wids
        if wid in windows_by_id and windows_by_id[wid].get("era_id")
    })
    if not is_fallback and era_count >= 2 and len(long_arc_eras) < 2:
        notes.append(
            "narrative_mind.long_arc 建议引用至少 2 个不同时期的窗口锚点（如 [W01] 与 [W07]）"
        )

    prose_chunks = [str(rdiag.get(k, "")) for k in RHYTHM_DIAGNOSIS_KEYS]
    ptext = profile.get("prose_texture") or {}
    prose_chunks.extend(str(ptext.get(k, "")) for k, _ in PROSE_TEXTURE_SPECS)
    mind = profile.get("narrative_mind") or {}
    prose_chunks.extend(str(mind.get(k, "")) for k in NARRATIVE_MIND_KEYS)
    all_prose = "\n".join(prose_chunks)
    taboo_hits = [p for p in GENERIC_TABOO_PHRASES if p in all_prose]
    if taboo_hits:
        notes.append(f"诊断文本含通用 AI 套话，建议替换：{', '.join(taboo_hits)}")

    status = "passed" if not notes else "advisory"
    return {
        "status": status,
        "notes": notes,
        "partial_sections": partial_sections,
        "long_arc_eras": long_arc_eras,
        "taboo_hits": taboo_hits,
    }
