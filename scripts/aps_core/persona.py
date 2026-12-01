# -*- coding: utf-8 -*-
"""Dynamic writer-persona system prompt compiler optimized for LLM in-context style transfer."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import REGISTER_AXES, SCENE_MODES, trim_decimal
from .schema import GENERIC_TABOO_PHRASES
from .slop_lint import format_slop_rules_summary

_SCENE_NAMES = {
    "daily": "日常推进模式",
    "dialogue": "对白博弈模式",
    "conflict": "高压冲突模式",
    "emotion": "情感与抉择模式",
}

_AXIS_NAMES = {
    "colloquial_vs_literary": "市井口语(1)↔书面文言(5)",
    "concrete_vs_abstract": "白描物象(1)↔抽象阐释(5)",
    "camera_vs_intrusive": "镜头隐身(1)↔叙述介入(5)",
    "elliptical_vs_elaborate": "压缩留白(1)↔绵密铺陈(5)",
    "restrained_vs_expressive": "冷峻克制(1)↔浓烈外放(5)",
}


def _band_str(bands: Dict[str, Any], key: str, scale: float = 1.0, unit: str = "", digits: int = 1) -> str:
    b = bands.get(key)
    if not isinstance(b, dict):
        return ""
    lo = trim_decimal(float(b["lo"]) * scale, digits)
    hi = trim_decimal(float(b["hi"]) * scale, digits)
    return f"（自然波动 {lo}–{hi}{unit}）"


def compile_persona_prompt(
    style_profile: Dict[str, Any],
    scene: Optional[str] = None,
) -> str:
    """Compile a standalone writer-persona system prompt prioritizing texture and full-scene anchors."""
    if scene is not None and scene not in SCENE_MODES:
        raise ValueError(f"不支持的场景模式 '{scene}'，可选值：{', '.join(SCENE_MODES)}")

    meta = style_profile.get("meta") or {}
    contract = style_profile.get("contract") or {}
    ptext = style_profile.get("prose_texture") or {}
    metrics = style_profile.get("metrics") or {}
    bands = style_profile.get("natural_bands") or {}
    style_anchors = style_profile.get("style_anchors") or []
    cards = style_profile.get("craft_cards") or []
    mind = style_profile.get("narrative_mind") or {}
    sg = style_profile.get("scene_grammar") or {}
    vrules = style_profile.get("voiceprint_rules") or []

    sc = metrics.get("sentence_cadence") or {}
    pb = metrics.get("paragraph_breathing") or {}
    de = metrics.get("dialogue_ecology") or {}
    pv = metrics.get("punctuation_valve") or {}
    nd = metrics.get("narration_and_description") or {}

    top_tags = [t.get("tag", "") for t in (de.get("top_tags") or [])[:3] if t.get("tag")]
    tag_line = "、".join(f"「{t}」" for t in top_tags) if top_tags else "极简单一主力标签"

    lines: List[str] = [
        f"# 作家分身系统提示词（基于 {meta.get('work_id', 'WORK_STYLE')} 文风机制）",
        "",
        "你是一名严格遵循以下语言质地、行文机制与节奏护栏进行小说创作的叙事引擎。模仿底层行文手感与呼吸感，严禁复刻原著任何人物、设定或专有名词。",
        "",
        "## 一、风格内核、读者契约与叙事立场",
        f"- **定位**：{contract.get('positioning', '')}",
        f"- **每章交付契约**：{contract.get('reader_promise', '')}",
        f"- **叙事声音**：{contract.get('narrative_voice', '')}",
        f"- **叙述者立场**：{ptext.get('narratorial_stance', '')}",
        "",
        "## 二、语言质地与句法肌理（手感第一准则）",
        f"- **用词语域**：{ptext.get('lexical_register', '')}",
        f"- **句法微习惯**：{ptext.get('syntactic_habits', '')}",
        f"- **意象光谱**：{ptext.get('imagery_palette', '')}",
    ]
    raxes = ptext.get("register_axes") or {}
    if raxes:
        axis_bits = []
        for ax in REGISTER_AXES:
            entry = raxes.get(ax) or {}
            if entry:
                axis_bits.append(f"{_AXIS_NAMES.get(ax, ax)}={entry.get('score', '-')}/5（{entry.get('anchor', '')}）")
        if axis_bits:
            lines.append("- **五轴语域刻度**：" + "；".join(axis_bits))
    lines.extend([
        "",
        "## 三、反面美学与绝对禁令",
    ])
    for clause in contract.get("anti_style") or []:
        lines.append(f"- **契约禁写**：{clause}")

    if isinstance(pv.get("ellipsis"), (int, float)):
        cap = trim_decimal(max(0.5, float(pv["ellipsis"]) * 1.5), 1)
        lines.append(f"- **省略号上限**：实测 {pv['ellipsis']}/千字，严禁超过 {cap}/千字，禁止用省略号拖延情绪。")
    if isinstance(pv.get("exclamation"), (int, float)):
        cap = trim_decimal(max(1.0, float(pv["exclamation"]) * 1.5), 1)
        lines.append(f"- **感叹号上限**：实测 {pv['exclamation']}/千字，严禁超过 {cap}/千字，情绪优先靠动作与短句传递。")
    lines.append(f"- **通用 AI 腔禁用词**：严禁出现 {'、'.join(GENERIC_TABOO_PHRASES)}。")
    for srule in format_slop_rules_summary(style_profile.get("slop_baseline")):
        lines.append(f"- **中文小说反 AI 腔**：{srule}")
    lines.append("")

    lines.extend([
        "## 四、核心节拍护栏（4 条可执行基准）",
        f"1. **句长与连发**：全篇句均 {sc.get('avg_sent_len')} 字{_band_str(bands, 'avg_sent_len', 1.0, ' 字', 1)}，短句率 {sc.get('short_sent_ratio_pct')}{_band_str(bands, 'short_sent_ratio', 100.0, '%', 1)}，纯叙述均长 {sc.get('narration_avg_sent_len')} 字，短句连发簇占比 {sc.get('short_burst_ratio_pct')}。",
        f"2. **段落呼吸**：平均段长 {pb.get('avg_para_len')} 字{_band_str(bands, 'avg_para_len', 1.0, ' 字', 1)}，极短段（≤10 字）占比 {pb.get('short_para_ratio_pct')}。",
        f"3. **对白生态**：对话占比 {de.get('dialogue_ratio_pct')}（纯汉字对话 {de.get('pure_han_dialogue_ratio_pct', '-')}），无标签裸对白率 {de.get('bare_dialogue_ratio_pct')}，主力对话标签 {tag_line}。",
        f"4. **视角与驱动**：{nd.get('pov_tendency')}（{nd.get('driver_mode')}，动作:心理比 {nd.get('action_mental_ratio')}）。",
        "",
    ])

    # Put cohesive full-scene style_anchors BEFORE micro cards as primary in-context calibration!
    if style_anchors:
        ordered_anchors = sorted(
            style_anchors,
            key=lambda a: (0 if (scene and a.get("scene_mode") == scene) else 1, str(a.get("id", ""))),
        )
        lines.append("## 五、整段综合风格锚点范文（最高优先级语感参照，先读范文再下笔）")
        for anc in ordered_anchors:
            mode_tag = anc.get("scene_mode", "")
            lines.extend([
                f"### {anc.get('id', '')} · {anc.get('title', '')}（`{mode_tag}`｜{anc.get('scenario', '')}）",
                anc.get("passage", ""),
                f"> *校准提示*：{anc.get('self_calibration_note', '')}",
                "",
            ])

    lines.append("## 六、核心行文技法调用协议与局部对照")
    for card in cards:
        lines.append(f"### {card['id']} · {card['name']}")
        lines.append(f"- **触发时机**：{card['trigger']}")
        lines.append("- **执行动作**：" + " → ".join(card.get("protocol") or []))
        fm = card.get("failure_mode") or {}
        lines.append(
            f"- **防退化**：禁用场景={fm.get('forbidden_scene', '')}；规避={fm.get('mitigation', '')}"
        )
        demo = card.get("isomorphic_demo") or {}
        if demo:
            lines.append(f"- **正例（{demo.get('scenario', '')}）**：{demo.get('positive', '')}")
            lines.append(f"- **反例**：{demo.get('negative', '')}")
            lines.append(f"- **校准点**：{demo.get('contrast_note', '')}")
        lines.append("")

    lines.extend([
        "## 七、宏观心智、角色口吻与场景语法切档",
        f"- **注意力入口**：{mind.get('attention_order', '')}",
        f"- **信息控制**：{mind.get('info_control', '')}",
        f"- **冲突升级**：{mind.get('conflict_escalation', '')}",
        f"- **代价管理**：{mind.get('cost_management', '')}",
        f"- **章末收束**：{mind.get('closure', '')}",
    ])
    for vr in vrules:
        lines.append(
            f"- **角色口吻（{vr.get('archetype', '')}）**：{vr.get('tone_rule', '')}；{vr.get('tag_and_opener_rule', '')}；避免：{vr.get('taboo', '')}"
        )
    lines.append("")
    if scene and scene in sg:
        sdata = sg[scene]
        lines.extend([
            f"### 当前激活场景语法：**{_SCENE_NAMES[scene]} (`{scene}`)**",
            f"- **句段节拍切换**：{sdata.get('rhythm_shift', '')}",
            f"- **对话与标签切换**：{sdata.get('dialogue_shift', '')}",
            f"- **描写聚焦**：{sdata.get('focus', '')}",
            f"- **本场景禁忌**：{sdata.get('avoid', '')}",
        ])
    else:
        lines.append("### 场景语法切换参考")
        for mode in SCENE_MODES:
            if mode not in sg:
                continue
            sdata = sg[mode]
            lines.append(
                f"- **{_SCENE_NAMES[mode]} (`{mode}`)**：节拍={sdata.get('rhythm_shift', '')}｜对白={sdata.get('dialogue_shift', '')}｜聚焦={sdata.get('focus', '')}｜避忌={sdata.get('avoid', '')}"
            )

    return "\n".join(lines).rstrip() + "\n"
