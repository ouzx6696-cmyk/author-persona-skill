# -*- coding: utf-8 -*-
"""Deterministic single-source-of-truth renderer and fail-closed public leak auditor."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import REGISTER_AXES, SCHEMA_VERSION, SCENE_MODES, VERSION, atomic_write_json, atomic_write_text, trim_decimal
from .evidence import verify_all_cards_evidence
from .privacy import (
    apply_desensitization,
    check_demo_originality,
    compute_work_id,
    scan_public_json,
    scan_public_text,
    validate_desensitization_map,
)
from .sampler import build_regular_metric_slices
from .schema import assess_quality, summarize_reading_coverage, validate_profile
from .slop_lint import lint_against_baseline
from .stylometry import compare_to_author_fingerprint

_SCENE_LABELS = {
    "daily": "日常推进",
    "dialogue": "对白博弈",
    "conflict": "高压冲突",
    "emotion": "情感/抉择",
}

_RHYTHM_LABELS = (
    ("sentence_cadence", "2.1 句法节拍"),
    ("paragraph_breathing", "2.2 段落与场景呼吸"),
    ("dialogue_ecology", "2.3 对话生态"),
    ("punctuation_valve", "2.4 标点情绪阀"),
    ("narration_and_description", "2.5 叙述视角与描写配比"),
    ("rhetoric_and_evolution", "2.6 显式修辞与跨期演变量"),
)

_MIND_LABELS = (
    ("attention_order", "4.1 注意力入口"),
    ("info_control", "4.2 信息控制与潜台词"),
    ("conflict_escalation", "4.3 冲突加压梯次"),
    ("cost_management", "4.4 代价与不可逆性"),
    ("closure", "4.5 场景/章末收束"),
    ("long_arc", "4.6 长线伏笔与演进"),
    ("adaptation_boundary", "4.7 题材适配边界"),
)

_REGISTER_AXIS_LABELS: Dict[str, str] = {
    "colloquial_vs_literary": "市井口语(1) ↔ 书面文言(5)",
    "concrete_vs_abstract": "白描物象(1) ↔ 抽象阐释(5)",
    "camera_vs_intrusive": "镜头隐身(1) ↔ 叙述介入(5)",
    "elliptical_vs_elaborate": "压缩留白(1) ↔ 绵密铺陈(5)",
    "restrained_vs_expressive": "冷峻克制(1) ↔ 浓烈外放(5)",
}


def _md_cell(val: Any) -> str:
    return str(val or "").replace("|", "｜").replace("\n", " ").strip()


def _sanitize_metrics(
    raw_metrics: Dict[str, Any],
    watchlist: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Strip raw speaker identity lists, raw quoted terms, and watchlist/substring hits before publishing."""
    clean = {k: (dict(v) if isinstance(v, dict) else v) for k, v in raw_metrics.items()}
    dlg = clean.get("dialogue_ecology")
    if isinstance(dlg, dict):
        dlg.pop("high_confidence_speakers", None)
        dlg.pop("low_confidence_candidates", None)
        dlg.pop("quoted_term_counts", None)
    pts = clean.get("prose_texture_signals")
    watch_terms = [
        str(w.get("term", "")).strip()
        for w in (watchlist or [])
        if len(str(w.get("term", "")).strip()) >= 2
    ]
    if isinstance(pts, dict) and isinstance(pts.get("top_content_clusters"), dict):
        filtered_clusters = {}
        for word, freq in pts["top_content_clusters"].items():
            w_s = str(word)
            if watchlist and scan_public_text(w_s, watchlist):
                continue
            if any(wt in w_s or w_s in wt for wt in watch_terms):
                continue
            filtered_clusters[word] = freq
        pts["top_content_clusters"] = filtered_clusters
    return clean


def _build_public_voiceprint(
    raw_metrics: Dict[str, Any],
    mapping: Dict[str, str],
    watchlist: List[Dict[str, Any]],
    raw_mode: bool,
) -> List[Dict[str, Any]]:
    """Build desensitized voiceprint stats keyed by prototype label (never unmapped real names)."""
    speakers = ((raw_metrics.get("dialogue_ecology") or {}).get("high_confidence_speakers")) or []
    profiles: List[Dict[str, Any]] = []
    for sp in speakers[:8]:
        raw_name = str(sp.get("name", "")).strip()
        if not raw_name:
            continue
        if raw_mode:
            label = raw_name
        else:
            label = str(mapping.get(raw_name, "")).strip()
            if not label or label == raw_name:
                continue

        def _clean_phrases(items: List[str]) -> List[str]:
            out: List[str] = []
            for p in items or []:
                mapped = str(p) if raw_mode else apply_desensitization(str(p), mapping)
                if not raw_mode and scan_public_text(mapped, watchlist):
                    continue
                if mapped:
                    out.append(mapped)
            return out[:5]

        profiles.append({
            "archetype": label,
            "occurrences": sp.get("occurrences", 0),
            "chapter_spread": sp.get("chapter_spread", 0),
            "avg_speech_len": sp.get("avg_speech_len", 0.0),
            "tone_type": sp.get("tone_type", ""),
            "common_tags": sp.get("common_tags", []),
            "opening_words": _clean_phrases(sp.get("opening_words", [])),
            "catchphrases": _clean_phrases(sp.get("catchphrases", [])),
        })
    return profiles


def _render_markdown(style_profile: Dict[str, Any]) -> str:
    """Render style_profile.md deterministically from style_profile.json."""
    meta = style_profile["meta"]
    contract = style_profile["contract"]
    metrics = style_profile["metrics"]
    cross_era = style_profile["cross_era"]
    bands = style_profile["natural_bands"]
    ptext = style_profile["prose_texture"]
    rdiag = style_profile["rhythm_diagnosis"]
    anchors = style_profile["style_anchors"]
    cards = style_profile["craft_cards"]
    mind = style_profile["narrative_mind"]
    sg = style_profile["scene_grammar"]
    vrules = style_profile["voiceprint_rules"]
    val_sum = style_profile["validation_summary"]

    ts = metrics.get("text_summary", {})
    sc = metrics.get("sentence_cadence", {})
    pb = metrics.get("paragraph_breathing", {})
    de = metrics.get("dialogue_ecology", {})
    pv = metrics.get("punctuation_valve", {})
    nd = metrics.get("narration_and_description", {})
    er = metrics.get("explicit_rhetoric", {})
    pts = metrics.get("prose_texture_signals", {})
    clusters_str = "、".join(
        f"{w}({c})" for w, c in list((pts.get("top_content_clusters") or {}).items())[:6]
    ) or "无显著高频实词"

    title_tag = meta.get("work_title") or meta["work_id"]
    aaudit = val_sum.get("anchor_audit") or {}
    rcov_sum = val_sum.get("reading_coverage") or {}
    anchor_str = (
        f" · 锚点自检：D_HC=`{aaudit.get('stylometry_distance', '-')}` (`{aaudit.get('stylometry_status', '-')}`)"
        if aaudit
        else ""
    )
    rcov_str = (
        f" · 精读覆盖：`{rcov_sum.get('covered_windows', 0)}/{rcov_sum.get('total_windows', 0)}` 窗口 (`{rcov_sum.get('coverage_pct', 0)}%`)"
        if rcov_sum
        else ""
    )
    lines: List[str] = [
        f"# 《{title_tag}》风格能力档案（v{SCHEMA_VERSION}）",
        "",
        f"> **标识**：`{meta['work_id']}` · **策略**：`{meta['artifact_policy']}` · **技能版本**：`{meta['skill_version']}`",
        f"> **采样范围**：{meta.get('sample_range_desc', '')}（覆盖 {meta.get('coverage_pct', 0)}%，降噪 {ts.get('noise_ratio_pct', '0.00%')}）",
        f"> **校验摘要**：Schema/内容闸门通过 · 原文证据核验 {val_sum['evidence']['verified'] + val_sum['evidence']['relocated']} 条"
        f"（跨期：{val_sum['evidence']['cross_era_satisfied']}）{anchor_str}{rcov_str} · 质量自评：{val_sum['quality']['status']}",
        "",
        "---",
        "",
        "## 一、读者契约与反面美学（L1）",
        "",
        f"- **定位**：{contract['positioning']}",
        f"- **读者契约**：{contract['reader_promise']}",
        f"- **叙事声音**：{contract['narrative_voice']}",
        "- **反面美学（绝对禁写项）**：",
    ]
    for clause in contract["anti_style"]:
        lines.append(f"  - {clause}")

    lines.extend([
        "",
        "---",
        "",
        "## 二、节奏骨架与实测指纹（L2）",
        "",
        "### 实测基准指标（七维高信噪比）",
        "",
        "| 维度 | 核心实测值 | 补充口径 |",
        "|---|---|---|",
        f"| 句法节拍 | 全篇平均 {sc.get('avg_sent_len')} 字 / 中位 {sc.get('median_sent_len')} 字（{sc.get('sent_len_bracket')}） | P10–P90: {sc.get('p10_sent_len')}–{sc.get('p90_sent_len')} 字 · IQR {sc.get('iqr_sent_len')} · 短句率 {sc.get('short_sent_ratio_pct')} · 短句簇 {sc.get('short_burst_ratio_pct')} · 纯叙述均长 {sc.get('narration_avg_sent_len')} 字 |",
        f"| 段落呼吸 | 平均段长 {pb.get('avg_para_len')} 字 / 中位 {pb.get('median_para_len')} 字 | 极短段(≤10字) {pb.get('short_para_ratio_pct')} · 长段(≥150字) {pb.get('long_para_ratio_pct')} · 场景切换 {pb.get('scene_switch_density')}/千字 |",
        f"| 对话生态 | 对话占比 {de.get('dialogue_ratio_pct')}（纯汉字对话 {de.get('pure_han_dialogue_ratio_pct', '-')}） · 均长 {de.get('avg_quote_len')} 字 | 无标签裸对白率 {de.get('bare_dialogue_ratio_pct')} · 道:说比 {de.get('dao_shuo_ratio')} |",
        f"| 标点情绪 | 逗句比 {pv.get('comma_period_ratio')} · 情绪标点 {pv.get('emotion_punc_density')}/千字 | 省略号 {pv.get('ellipsis')}/千字 · 破折号 {pv.get('dash')}/千字 · 感叹 {pv.get('exclamation')}/千字 · 问号 {pv.get('question')}/千字 |",
        f"| 视角描写 | {nd.get('pov_tendency')}（{nd.get('pov_stability')}）· 动作:心理 {nd.get('action_mental_ratio')} | 第三人称(叙述) {nd.get('third_person_count')} vs 第一人称 {nd.get('first_person_count')} · {nd.get('driver_mode')} · 感官 {nd.get('sensory_density')}/千字 |",
        f"| 显式修辞 | 比喻 {er.get('metaphor_density')}/千字 | 反问 {er.get('rhetorical_question_density')}/千字 · 排比 {er.get('parallelism_density')}/千字 |",
        f"| 语言质地 | 四字格 {pts.get('four_char_phrase_density')}/千字 · 书面虚词 {pts.get('literary_particle_density')}/千字 · 口语词 {pts.get('colloquial_particle_density')}/千字 | 句尾语气词 {pts.get('modal_ending_density')}/千字 · 长逗号链(≥4逗) {pts.get('long_comma_chain_ratio_pct')} · 句均分句 {pts.get('avg_clauses_per_sent')} · 高频词：{clusters_str} |",
        "",
    ])

    if cross_era.get("dimensions"):
        eras = cross_era.get("eras", [])
        lines.extend([
            "### 跨期稳态矩阵",
            "",
            "| 维度 | " + " | ".join(eras) + " | 均值 | 趋势 |",
            "|---|" + "|".join(["---"] * len(eras)) + "|---|---|",
        ])
        for dim in cross_era["dimensions"]:
            vals = [("-" if v is None else str(v)) for v in dim["values"]]
            mean_s = "-" if dim["mean"] is None else trim_decimal(dim["mean"], 2)
            lines.append(
                f"| {dim['dimension']} ({dim['unit']}) | " + " | ".join(vals) + f" | {mean_s} | {dim['trend']} |"
            )
        lines.append("")

    if bands:
        lines.extend([
            "### 作者自然波动带（Median ± 3·MAD）",
            "",
            "| 指标 | 中位数 | 容差区间 |",
            "|---|---|---|",
        ])
        for key, b in bands.items():
            lines.append(
                f"| `{key}` | {trim_decimal(b['median'], 3)} | [{trim_decimal(b['lo'], 3)}, {trim_decimal(b['hi'], 3)}] |"
            )
        lines.append("")

    lines.append("### 语言质地与叙述立场（Prose Texture）")
    lines.append("")
    lines.append(f"- **用词语域**：{ptext['lexical_register']}")
    lines.append(f"- **句法微习惯**：{ptext['syntactic_habits']}")
    lines.append(f"- **叙述者立场**：{ptext['narratorial_stance']}")
    lines.append(f"- **意象光谱**：{ptext['imagery_palette']}")
    lines.append("")

    raxes = ptext.get("register_axes") or {}
    if raxes:
        lines.extend([
            "#### 五轴语域坐标（Biber Register Axes）",
            "",
            "| 语域维度 | 刻度 (1-5) | 文本锚定依据 |",
            "|---|---|---|",
        ])
        for axis in REGISTER_AXES:
            ax = raxes.get(axis) or {}
            lines.append(
                f"| {_REGISTER_AXIS_LABELS.get(axis, axis)} (`{axis}`) | {ax.get('score', '-')} / 5 | {_md_cell(ax.get('anchor', ''))} |"
            )
        lines.append("")

    stylo = style_profile.get("stylometry") or {}
    slop_base = style_profile.get("slop_baseline") or {}
    if stylo.get("self_distance_band") or slop_base:
        sband = stylo.get("self_distance_band") or {}
        lines.extend([
            "### 法医文风指纹与原著 AI-Slop 豁免基线",
            "",
        ])
        if sband:
            lines.append(
                f"- **Hellinger-Cosine 自相似带**（{stylo.get('feature_dims', 0)} 维去主题特征）："
                f"作者章节留一法中位距离 `{sband.get('median', '-')}` · P90 `{sband.get('p90', '-')}` · "
                f"理想上限 `{sband.get('ideal_ceiling', '-')}` · 合格上限 `{sband.get('acceptable_ceiling', '-')}`"
            )
        if slop_base:
            cr = slop_base.get("category_rates_per_1k") or {}
            lines.append(
                f"- **原著 AI-Slop 基线**（合计 `{slop_base.get('total_rate_per_1k', 0)}`/千字）："
                f"微表情模板 `{cr.get('micro_expression_cliche', 0)}` · 翻译腔 `{cr.get('translation_and_essay_slop', 0)}` · "
                f"对称排比 `{cr.get('structural_symmetry_slop', 0)}` · 升华尾句 `{cr.get('abstract_moralizing_ending', 0)}` · "
                f"节拍均质 `{cr.get('rhythm_flatness', 0)}` · 二阶套路 `{cr.get('second_order_ai_slop', 0)}`/千字"
            )
        lines.append("")

    lines.append("### 机制因果诊断")
    lines.append("")
    for key, heading in _RHYTHM_LABELS:
        lines.append(f"#### {heading}")
        lines.append(rdiag[key])
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 三、整段风格锚点与可执行行文机制卡（L3）",
        "",
        "### 整段综合风格锚点范文（Style Anchors）",
        "",
    ])
    aaudit = val_sum.get("anchor_audit") or {}
    if aaudit:
        lines.append(
            f"> **范文防传话自检**：文风距离 `{aaudit.get('stylometry_distance', '-')}` "
            f"（`{aaudit.get('stylometry_status', 'unavailable')}`）· "
            f"Anti-Slop 状态 `{aaudit.get('slop_status', 'passed')}`（超标命中 {aaudit.get('slop_excess_hits', 0)} 处）"
        )
        lines.append("")
    for anc in anchors:
        passage_quote_lines = [
            f"> {ln}" if ln.strip() else ">"
            for ln in str(anc.get("passage", "")).strip().splitlines()
        ]
        lines.extend([
            f"#### {anc['id']} · {anc['title']}（场景：`{anc['scene_mode']}`｜{anc['scenario']}）",
            "",
            *passage_quote_lines,
            "",
            f"- **自校准注解**：{anc['self_calibration_note']}",
            "",
        ])

    lines.append("### 可执行行文机制卡")
    lines.append("")
    for card in cards:
        lines.extend([
            f"#### {card['id']}：{card['name']}（迁移性：{card['transferability'].upper()} / 置信度：{card['confidence'].upper()}）",
            f"- **行文机理**：{card['mechanism']}",
            f"- **服务契约**：{card['serves_contract']}",
            f"- **触发信号**：{card['trigger']}",
            f"- **关联指标**：`{', '.join(card['metric_anchors'])}`",
            "- **操作步骤**：",
        ])
        for idx, step in enumerate(card["protocol"], 1):
            lines.append(f"  {idx}. {step}")
        fm = card["failure_mode"]
        lines.extend([
            f"- **失效边界**：禁用场景：{fm['forbidden_scene']}｜退化成因：{fm['degradation_cause']}｜规避动作：{fm['mitigation']}",
            "- **已核验语料锚点**：",
        ])
        for ev in card["evidence_summary"]:
            lines.append(f"  - [{ev['window_id']} · {ev['era']}]（{ev['verification_status']}）— {ev['note']}")
        demo = card["isomorphic_demo"]
        lines.extend([
            f"- **同构示范（{demo['scenario']}）**：",
            f"  - **正例**：{demo['positive']}",
            f"  - **反例**：{demo['negative']}",
            f"  - **差异诊断**：{demo['contrast_note']}",
            "",
        ])

    lines.extend([
        "---",
        "",
        "## 四、宏观叙事心智与场景语法（L4）",
        "",
    ])
    for key, heading in _MIND_LABELS:
        lines.append(f"### {heading}")
        lines.append(mind[key])
        lines.append("")

    lines.extend([
        "### 场景语法切换表",
        "",
        "| 场景模式 | 句段节拍切换 | 对话与标签切换 | 描写聚焦 | 禁用动作 |",
        "|---|---|---|---|---|",
    ])
    for mode in SCENE_MODES:
        item = sg[mode]
        lines.append(
            f"| {_SCENE_LABELS[mode]} (`{mode}`) | {_md_cell(item['rhythm_shift'])} | {_md_cell(item['dialogue_shift'])} | {_md_cell(item['focus'])} | {_md_cell(item['avoid'])} |"
        )
    lines.append("")

    if vrules:
        lines.extend([
            "### 角色话术原型规则",
            "",
        ])
        for vr in vrules:
            lines.append(
                f"- **{vr['archetype']}**：{vr['tone_rule']}｜标签与起句：{vr['tag_and_opener_rule']}｜避讳：{vr['taboo']}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _unlink_if_exists(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def _audit_style_anchors(
    profile: Dict[str, Any],
    survey: Dict[str, Any],
) -> Dict[str, Any]:
    """Audit Agent-written style_anchors against author stylometry and anti-slop baseline."""
    anchors = profile.get("style_anchors") if isinstance(profile.get("style_anchors"), list) else []
    passages = [
        str(item.get("passage", "")).strip()
        for item in anchors
        if isinstance(item, dict) and str(item.get("passage", "")).strip()
    ]
    if not passages:
        return {
            "stylometry_distance": None,
            "stylometry_status": "unavailable",
            "slop_status": "passed",
            "slop_excess_hits": 0,
            "slop_flagged_categories": [],
            "top_overused": [],
            "top_underused": [],
        }
    combined = "\n\n".join(passages)
    stylo_fp = survey.get("stylometry") or {}
    stylo_cmp = compare_to_author_fingerprint(combined, stylo_fp, top_k=3) if stylo_fp else {
        "distance": None, "status": "unavailable", "top_overused": [], "top_underused": [],
    }
    slop_res = lint_against_baseline(combined, survey.get("slop_baseline"))
    return {
        "stylometry_distance": stylo_cmp.get("distance"),
        "stylometry_status": stylo_cmp.get("status", "unavailable"),
        "slop_status": slop_res.get("status", "passed"),
        "slop_excess_hits": slop_res.get("excess_hits", 0),
        "slop_flagged_categories": [
            {"category": f["category"], "label": f["label"], "hits": f["hits"]}
            for f in slop_res.get("flagged_categories", [])
        ],
        "top_overused": stylo_cmp.get("top_overused", []),
        "top_underused": stylo_cmp.get("top_underused", []),
    }


def build_artifacts(
    survey: Dict[str, Any],
    profile: Dict[str, Any],
    windows_by_id: Dict[str, Dict[str, Any]],
    sampled_text: str,
    out_dir: Path,
    raw_mode: bool = False,
    strict_anchors: bool = False,
) -> Dict[str, Any]:
    """Validate profile.json, verify evidence, audit privacy/anchors, and render v13 artifacts."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    pub_md_path = out_path / "style_profile.md"
    pub_json_path = out_path / "style_profile.json"
    ledger_path = out_path / "private" / "evidence_ledger.json"
    errors_path = out_path / "errors.json"

    errors, warnings = validate_profile(profile, survey)
    cards_input = profile.get("craft_cards") if isinstance(profile.get("craft_cards"), list) else []

    anchor_audit = _audit_style_anchors(profile, survey)
    if anchor_audit["slop_status"] == "failed":
        msg = (
            f"style_anchors 范文触发中文小说 AI-Slop 超标（超标命中 {anchor_audit['slop_excess_hits']} 处），"
            "请按原著手感重写锚点范文"
        )
        if strict_anchors:
            errors.append(msg)
        else:
            warnings.append(msg)
    elif anchor_audit["slop_status"] == "advisory":
        warnings.append(
            f"style_anchors 存在轻微 AI-Slop 倾向（超标命中 {anchor_audit['slop_excess_hits']} 处），建议精修消除"
        )

    if anchor_audit["stylometry_status"] == "failed":
        msg = (
            f"style_anchors 综合文风距离偏离原著自相似带（D_HC={anchor_audit['stylometry_distance']}），"
            "存在传话失真风险"
        )
        if strict_anchors:
            errors.append(msg)
        else:
            warnings.append(msg)
    elif anchor_audit["stylometry_status"] == "advisory":
        warnings.append(
            f"style_anchors 文风距离处于容差边缘（D_HC={anchor_audit['stylometry_distance']}），建议贴合原著虚词与句法分布"
        )

    verified_cards: List[Dict[str, Any]] = []
    evidence_summary: Dict[str, Any] = {
        "verified": 0, "relocated": 0, "rejected": 0,
        "cross_era_satisfied": False, "cross_era_required": False,
    }
    dict_cards = [c for c in cards_input if isinstance(c, dict)]
    if dict_cards:
        verified_cards, evidence_summary, ev_errors, ev_warnings = verify_all_cards_evidence(
            cards=dict_cards,
            windows_by_id=windows_by_id,
            sampled_text=sampled_text,
            era_spans=survey.get("era_spans", []),
            is_fallback=bool((survey.get("sampling") or {}).get("is_fallback", False)),
        )
        errors.extend(ev_errors)
        warnings.extend(ev_warnings)

    watchlist = survey.get("watchlist", [])
    mapping = profile.get("desensitization_map") or {}
    private_warnings: List[str] = []
    if not raw_mode:
        map_errors, map_warnings = validate_desensitization_map(mapping, watchlist)
        errors.extend(map_errors)
        # Keep unmapped-watchlist warnings out of public validation_summary so raw proper nouns never trigger self-leaks.
        private_warnings.extend(map_warnings)

        ref_chunks = [w.get("text", "") for w in windows_by_id.values() if w.get("text")]
        if sampled_text:
            ref_chunks.extend(build_regular_metric_slices(sampled_text, slice_chars=3000, max_slices=60))
        for anc in (profile.get("style_anchors") or []):
            if not isinstance(anc, dict):
                continue
            ptxt = str(anc.get("passage", "")).strip()
            if ptxt:
                orig = check_demo_originality(ptxt, ref_chunks)
                if orig["is_copy_risk"]:
                    errors.append(
                        f"style_anchors[{anc.get('id', '?')}].passage 疑似复现原文（{orig['reason']}）"
                    )
        for card in cards_input:
            if not isinstance(card, dict):
                continue
            demo = card.get("isomorphic_demo") or {}
            if isinstance(demo, dict):
                for field in ("positive", "negative"):
                    txt = str(demo.get(field, "")).strip()
                    if txt:
                        orig = check_demo_originality(txt, ref_chunks)
                        if orig["is_copy_risk"]:
                            errors.append(
                                f"技法卡 {card.get('id', '?')} 的 isomorphic_demo.{field} "
                                f"疑似复现原文（{orig['reason']}）"
                            )

    if errors:
        _unlink_if_exists(pub_md_path)
        _unlink_if_exists(pub_json_path)
        err_payload = {"status": "failed", "errors": errors, "warnings": warnings + private_warnings}
        atomic_write_json(errors_path, err_payload)
        return {
            "status": "failed",
            "errors": errors,
            "warnings": warnings + private_warnings,
            "errors_path": str(errors_path),
            "files": {},
        }

    meta_in = survey.get("meta", {})
    sampling = survey.get("sampling", {})
    author_name = str(meta_in.get("author_name", ""))
    work_title = str(meta_in.get("work_title", ""))
    work_id = str(meta_in.get("work_id") or compute_work_id(author_name, work_title))

    quality = assess_quality(
        profile=profile,
        windows_by_id=windows_by_id,
        era_count=int(sampling.get("era_count", 1)),
        is_fallback=bool(sampling.get("is_fallback", False)),
    )
    for w_msg in warnings:
        if "style_anchors" in w_msg and w_msg not in quality["notes"]:
            quality["notes"].append(w_msg)
    if quality["notes"] and quality["status"] == "passed":
        quality["status"] = "advisory"
    reading_cov_summary = summarize_reading_coverage(profile, survey)

    public_cards: List[Dict[str, Any]] = []
    for card in verified_cards:
        ev_sum = [
            {
                "window_id": ref["window_id"],
                "era_id": ref["era_id"],
                "era": ref["era"],
                "verification_status": ref["verification_status"],
                "note": ref["note"],
            }
            for ref in card.get("evidence_refs", [])
            if ref.get("verification_status") in ("verified", "relocated")
        ]
        public_cards.append({
            "id": card["id"],
            "name": card["name"],
            "mechanism": card["mechanism"],
            "serves_contract": card["serves_contract"],
            "trigger": card["trigger"],
            "protocol": list(card["protocol"]),
            "failure_mode": dict(card["failure_mode"]),
            "metric_anchors": list(card["metric_anchors"]),
            "verified_eras": list(card.get("verified_eras", [])),
            "evidence_summary": ev_sum,
            "isomorphic_demo": dict(card["isomorphic_demo"]),
            "transferability": card["transferability"],
            "confidence": card["confidence"],
        })

    public_meta: Dict[str, Any] = {
        "work_id": work_id,
        "schema_version": SCHEMA_VERSION,
        "skill_version": VERSION,
        "artifact_policy": "raw" if raw_mode else "public_sanitized",
        "sample_range_desc": sampling.get("sample_range_desc", ""),
        "coverage_pct": sampling.get("coverage_pct", 0.0),
        "era_count": sampling.get("era_count", 1),
        "is_fallback": bool(sampling.get("is_fallback", False)),
    }
    if raw_mode:
        public_meta["author_name"] = author_name
        public_meta["work_title"] = work_title

    effective_watchlist = list(watchlist)
    if not raw_mode:
        seen_terms = {str(item.get("term", "")).strip() for item in watchlist if item.get("term")}
        for raw_term in mapping.keys():
            term_s = str(raw_term).strip()
            if len(term_s) >= 2 and term_s not in seen_terms:
                seen_terms.add(term_s)
                effective_watchlist.append({"term": term_s, "suggested_type": "user_mapped_term"})

    public_json: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "meta": public_meta,
        "contract": profile["contract"],
        "prose_texture": profile["prose_texture"],
        "metrics": survey["metrics"] if raw_mode else _sanitize_metrics(survey["metrics"], effective_watchlist),
        "cross_era": survey.get("cross_era", {}),
        "natural_bands": survey.get("natural_bands", {}),
        "stylometry": survey.get("stylometry", {}),
        "slop_baseline": survey.get("slop_baseline", {}),
        "structural_skeletons": survey.get("structural_skeletons", []),
        "voiceprint": _build_public_voiceprint(survey["metrics"], mapping, watchlist, raw_mode),
        "rhythm_diagnosis": profile["rhythm_diagnosis"],
        "style_anchors": profile["style_anchors"],
        "craft_cards": public_cards,
        "narrative_mind": profile["narrative_mind"],
        "scene_grammar": profile["scene_grammar"],
        "voiceprint_rules": profile["voiceprint_rules"],
        "validation_summary": {
            "status": "passed",
            "evidence": evidence_summary,
            "quality": quality,
            "anchor_audit": anchor_audit,
            "reading_coverage": reading_cov_summary,
            "warnings": warnings,
        },
    }

    public_md = _render_markdown(public_json)

    # Final recursive public-artifact leak audit (fail-closed) including user-mapped source terms
    if not raw_mode:
        leaks = scan_public_json(public_json, effective_watchlist) + scan_public_text(public_md, effective_watchlist)
        if leaks:
            leak_errors = [leak["reason"] for leak in leaks]
            _unlink_if_exists(pub_md_path)
            _unlink_if_exists(pub_json_path)
            err_payload = {"status": "failed", "errors": leak_errors, "warnings": warnings + private_warnings}
            atomic_write_json(errors_path, err_payload)
            return {
                "status": "failed",
                "errors": leak_errors,
                "warnings": warnings + private_warnings,
                "errors_path": str(errors_path),
                "files": {},
            }

    private_ledger = {
        "schema_version": SCHEMA_VERSION,
        "artifact_policy": "private_raw_evidence",
        "meta": {
            "work_id": work_id,
            "author_name": author_name,
            "work_title": work_title,
        },
        "watchlist": watchlist,
        "desensitization_map": mapping,
        "private_warnings": private_warnings,
        "reading_coverage": profile.get("reading_coverage", []),
        "verified_cards_raw_evidence": [
            {
                "id": card["id"],
                "name": card["name"],
                "evidence_refs": card["evidence_refs"],
            }
            for card in verified_cards
        ],
    }

    atomic_write_text(pub_md_path, public_md)
    atomic_write_json(pub_json_path, public_json)
    atomic_write_json(ledger_path, private_ledger)
    _unlink_if_exists(errors_path)

    return {
        "status": "passed",
        "warnings": warnings,
        "quality": quality,
        "style_profile": public_json,
        "files": {
            "style_profile_md": str(pub_md_path),
            "style_profile_json": str(pub_json_path),
            "evidence_ledger_json": str(ledger_path),
        },
    }
