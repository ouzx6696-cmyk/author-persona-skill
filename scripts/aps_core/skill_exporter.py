# -*- coding: utf-8 -*-
"""Export a desensitized style_profile.json as a standalone downstream writer Skill package."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import REGISTER_AXES, SCENE_MODES, VERSION, atomic_write_text, trim_decimal
from .calibrate import BLIND_REVIEW_RUBRIC
from .metrics import CALIBRATION_METRIC_PATHS
from .slop_lint import format_slop_rules_summary

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")

_AXIS_LABELS: Dict[str, str] = {
    "colloquial_vs_literary": "市井口语(1) ↔ 书面文言(5)",
    "concrete_vs_abstract": "白描物象(1) ↔ 抽象阐释(5)",
    "camera_vs_intrusive": "镜头隐身(1) ↔ 叙述介入(5)",
    "elliptical_vs_elaborate": "压缩留白(1) ↔ 绵密铺陈(5)",
    "restrained_vs_expressive": "冷峻克制(1) ↔ 浓烈外放(5)",
}

_SCENE_NAMES: Dict[str, str] = {
    "daily": "日常推进 (`daily`)",
    "dialogue": "对白博弈 (`dialogue`)",
    "conflict": "高压冲突 (`conflict`)",
    "emotion": "情感抉择 (`emotion`)",
}


def _default_skill_slug(work_id: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", str(work_id or "style").lower()).strip("-")
    slug = f"{cleaned}-writer" if cleaned else "author-writer"
    return slug[:48].rstrip("-")


def _render_skill_md(
    slug: str,
    title: str,
    style_profile: Dict[str, Any],
) -> str:
    contract = style_profile.get("contract") or {}
    ptext = style_profile.get("prose_texture") or {}
    metrics = style_profile.get("metrics") or {}
    bands = style_profile.get("natural_bands") or {}
    stylo_band = (style_profile.get("stylometry") or {}).get("self_distance_band") or {}

    sc = metrics.get("sentence_cadence") or {}
    pb = metrics.get("paragraph_breathing") or {}
    de = metrics.get("dialogue_ecology") or {}
    nd = metrics.get("narration_and_description") or {}
    top_tags = "、".join(
        f"「{t.get('tag', '')}」" for t in (de.get("top_tags") or [])[:3] if t.get("tag")
    ) or "极简主力标签"

    desc = (
        f"Standalone Chinese fiction writer skill calibrated to {title} "
        f"({contract.get('positioning', '')}). Use when drafting, continuing, or polishing "
        f"chapters that must strictly preserve this author's syntax, rhythm, dialogue ecology, and prose texture."
    ).replace("\n", " ").strip()

    def _band_hint(key: str, scale: float = 1.0, unit: str = "") -> str:
        b = bands.get(key)
        if not isinstance(b, dict):
            return ""
        return f"（带 [{trim_decimal(float(b['lo']) * scale, 1)}, {trim_decimal(float(b['hi']) * scale, 1)}]{unit}）"

    lines: List[str] = [
        "---",
        f"name: {slug}",
        "description: >-",
        f"  {desc}",
        "---",
        "",
        f"# {title} · 专属作家写作 Skill",
        "",
        "严格遵循目标文风的语域、句法节拍、对白生态与反面美学进行小说起草与润色，严禁滑向通用 AI 散文腔。",
        "",
        "## 核心契约与语言质地",
        "",
        f"- **定位**：{contract.get('positioning', '')}",
        f"- **每章交付**：{contract.get('reader_promise', '')}",
        f"- **叙事声音**：{contract.get('narrative_voice', '')}",
        f"- **用词语域**：{ptext.get('lexical_register', '')}",
        f"- **句法微习惯**：{ptext.get('syntactic_habits', '')}",
        f"- **叙述立场**：{ptext.get('narratorial_stance', '')}",
        f"- **意象光谱**：{ptext.get('imagery_palette', '')}",
    ]
    raxes = ptext.get("register_axes") or {}
    if raxes:
        ax_summary = " ｜ ".join(
            f"{_AXIS_LABELS.get(ax, ax)}={raxes[ax].get('score', '-')}/5"
            for ax in REGISTER_AXES
            if isinstance(raxes.get(ax), dict)
        )
        lines.append(f"- **五轴语域**：{ax_summary}")
    lines.append("")

    lines.extend([
        "## 硬节拍护栏与绝对禁令",
        "",
        f"1. **句法节拍**：句均 {sc.get('avg_sent_len')} 字{_band_hint('avg_sent_len', 1.0, '字')}，短句率 {sc.get('short_sent_ratio_pct')}{_band_hint('short_sent_ratio', 100.0, '%')}，短句簇 {sc.get('short_burst_ratio_pct')}。",
        f"2. **段落呼吸**：段均 {pb.get('avg_para_len')} 字{_band_hint('avg_para_len', 1.0, '字')}，极短段 {pb.get('short_para_ratio_pct')}。",
        f"3. **对白生态**：对话占比 {de.get('dialogue_ratio_pct')}，无标签对白 {de.get('bare_dialogue_ratio_pct')}，主力标签 {top_tags}。",
        f"4. **视角与驱动**：{nd.get('pov_tendency')} · {nd.get('driver_mode')}（动作:心理 {nd.get('action_mental_ratio')}）。",
    ])
    if stylo_band:
        lines.append(
            f"5. **法医文风距离上限**：Hellinger-Cosine `D_HC` 理想 `≤{stylo_band.get('ideal_ceiling', '-')}`，合格 `≤{stylo_band.get('acceptable_ceiling', '-')}`。"
        )
    for clause in contract.get("anti_style") or []:
        lines.append(f"- **契约禁写**：{clause}")
    lines.append("")

    lines.extend([
        "## 起草 → 自检 → 精修工作流",
        "",
        "1. **下笔前读锚点**：必读 [整段风格锚点](./references/style-anchors.md)，建立全段连贯语感，再按场景查阅 [场景与声纹](./references/scene-and-voice.md)。",
        "2. **起草与技法路由**：遇突发动作/对白/转折时按触发信号调用 [行文机制卡](./references/craft-cards.md) 中的单条技法（切勿整章堆砌同一卡）。",
        "3. **定量自检**：每完成一章，执行内嵌零依赖校准尺：",
        "",
        "```bash",
        "python ./scripts/check_style.py <chapter.txt>",
        "```",
        "",
        "4. **Critic-Refiner 定向精修**：若返回非零或出现漂移归因 / AI-Slop 命中，结合 [反 AI 腔清单](./references/anti-slop-checklist.md) 仅做局部改写并复跑校验（最多 2 轮）。",
        "",
        "## 按需参考",
        "",
        "| 参考模块 | 用途 | 路径 |",
        "|---|---|---|",
        "| 风格锚点与节奏骨架 | 2–3 段全场景范文与去实词句群骨架 | [references/style-anchors.md](./references/style-anchors.md) |",
        "| 核心行文机制卡 | 操作步骤、失效边界与正反同构示范 | [references/craft-cards.md](./references/craft-cards.md) |",
        "| 叙事心智与场景切档 | 宏观注意力入口、四类场景切换与角色声纹 | [references/scene-and-voice.md](./references/scene-and-voice.md) |",
        "| 反 AI 腔与五维盲测 | 按该作家基线定制的禁写测试与编辑自查 | [references/anti-slop-checklist.md](./references/anti-slop-checklist.md) |",
    ])
    return "\n".join(lines).rstrip() + "\n"


def _render_style_anchors_md(style_profile: Dict[str, Any]) -> str:
    lines: List[str] = ["# 整段综合风格锚点与节奏骨架", ""]
    for anc in style_profile.get("style_anchors") or []:
        lines.extend([
            f"## {anc.get('id', '')} · {anc.get('title', '')}（`{anc.get('scene_mode', '')}`）",
            f"- **场景设定**：{anc.get('scenario', '')}",
            "",
            str(anc.get("passage", "")).strip(),
            "",
            f"> **自校准提示**：{anc.get('self_calibration_note', '')}",
            "",
        ])
    skeletons = style_profile.get("structural_skeletons") or []
    if skeletons:
        lines.extend(["---", "", "## 去实词句段节奏骨架（结构参照）", ""])
        for sk in skeletons:
            lines.extend([
                f"### {sk.get('skeleton_id', '')} · 焦点 `{sk.get('focus', '')}`（段落长度 {sk.get('para_len_seq', [])}）",
                "```text",
                str(sk.get("skeleton_text", "")).strip(),
                "```",
                "",
            ])
    return "\n".join(lines).rstrip() + "\n"


def _render_craft_cards_md(style_profile: Dict[str, Any]) -> str:
    lines: List[str] = ["# 可执行行文机制卡", ""]
    for card in style_profile.get("craft_cards") or []:
        lines.extend([
            f"## {card.get('id', '')}：{card.get('name', '')}",
            f"- **行文机理**：{card.get('mechanism', '')}",
            f"- **触发信号**：{card.get('trigger', '')}",
            f"- **服务契约**：{card.get('serves_contract', '')}",
            "- **操作步骤**：",
        ])
        for idx, step in enumerate(card.get("protocol") or [], 1):
            lines.append(f"  {idx}. {step}")
        fm = card.get("failure_mode") or {}
        lines.append(
            f"- **失效边界**：禁用场景={fm.get('forbidden_scene', '')}｜退化成因={fm.get('degradation_cause', '')}｜规避={fm.get('mitigation', '')}"
        )
        demo = card.get("isomorphic_demo") or {}
        if demo:
            lines.extend([
                f"- **同构正反例（{demo.get('scenario', '')}）**：",
                f"  - 正例：{demo.get('positive', '')}",
                f"  - 反例：{demo.get('negative', '')}",
                f"  - 差异：{demo.get('contrast_note', '')}",
            ])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_scene_and_voice_md(style_profile: Dict[str, Any]) -> str:
    mind = style_profile.get("narrative_mind") or {}
    sg = style_profile.get("scene_grammar") or {}
    vrules = style_profile.get("voiceprint_rules") or []
    lines: List[str] = [
        "# 宏观叙事心智、场景语法与声纹规则",
        "",
        "## 宏观叙事心智",
        "",
        f"- **注意力入口**：{mind.get('attention_order', '')}",
        f"- **信息控制**：{mind.get('info_control', '')}",
        f"- **冲突加压**：{mind.get('conflict_escalation', '')}",
        f"- **代价管理**：{mind.get('cost_management', '')}",
        f"- **场景收束**：{mind.get('closure', '')}",
        f"- **长线演进**：{mind.get('long_arc', '')}",
        f"- **题材边界**：{mind.get('adaptation_boundary', '')}",
        "",
        "## 场景语法切档表",
        "",
        "| 场景模式 | 句段节拍切换 | 对话与标签切换 | 描写聚焦 | 禁用动作 |",
        "|---|---|---|---|---|",
    ]
    for mode in SCENE_MODES:
        item = sg.get(mode) or {}
        lines.append(
            f"| {_SCENE_NAMES.get(mode, mode)} | {item.get('rhythm_shift', '')} | "
            f"{item.get('dialogue_shift', '')} | {item.get('focus', '')} | {item.get('avoid', '')} |"
        )
    lines.extend(["", "## 角色话术声纹原型", ""])
    for vr in vrules:
        lines.append(
            f"- **{vr.get('archetype', '')}**：{vr.get('tone_rule', '')}｜{vr.get('tag_and_opener_rule', '')}｜避忌：{vr.get('taboo', '')}"
        )
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_anti_slop_checklist_md(style_profile: Dict[str, Any]) -> str:
    contract = style_profile.get("contract") or {}
    slop_base = style_profile.get("slop_baseline") or {}
    lines: List[str] = [
        "# 反 AI 腔与五维编辑测试清单",
        "",
        "## 作家反面美学（契约禁写）",
        "",
    ]
    for clause in contract.get("anti_style") or []:
        lines.append(f"- {clause}")
    lines.extend(["", "## 中文小说结构化反 AI 腔规则（已适配原著豁免基线）", ""])
    for rule in format_slop_rules_summary(slop_base):
        lines.append(f"- {rule}")
    lines.extend(["", "## 成稿五维编辑核查测试", ""])
    for idx, item in enumerate(BLIND_REVIEW_RUBRIC, 1):
        lines.append(f"{idx}. **{item['dimension']}**：{item['check_question']}")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _build_embedded_checker_source(style_profile: Dict[str, Any], title: str) -> str:
    """Build a 100% standalone, zero-dependency Python style checker script."""
    ref_metrics = style_profile.get("metrics") or {}
    metric_targets: Dict[str, float] = {}
    for key, path in CALIBRATION_METRIC_PATHS.items():
        cur: Any = ref_metrics
        for p in path:
            cur = cur.get(p) if isinstance(cur, dict) else None
        metric_targets[key] = float(cur or 0.0)

    payload = {
        "title": title,
        "skill_version": VERSION,
        "work_id": (style_profile.get("meta") or {}).get("work_id", ""),
        "metric_targets": metric_targets,
        "natural_bands": style_profile.get("natural_bands") or {},
        "stylometry": style_profile.get("stylometry") or {},
        "slop_baseline": style_profile.get("slop_baseline") or {},
    }
    embedded_repr = repr(json.dumps(payload, ensure_ascii=False))

    return f'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone pure-stdlib writer style checker generated by Author Persona Skill v{VERSION}."""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

EMBEDDED_PROFILE: Dict[str, Any] = json.loads({embedded_repr})

FW2_TERMS = (
    "不是", "而是", "不过", "只是", "但是", "然而", "可是", "却也",
    "倒是", "居然", "竟然", "原来", "仿佛", "似乎", "宛若", "犹如",
    "如同", "未尝", "颇为", "终究", "毕竟", "未免", "大抵", "无非",
    "而已", "罢了", "于是", "随即", "紧接着", "与此同时", "其实", "虽然",
    "尽管", "哪怕", "只要", "只有", "如果", "若是", "倘若", "既然",
    "因为", "所以", "而且", "并且", "甚至", "反而", "究竟", "难道",
)
FW1_CHARS = tuple("的了着过地得把被将向往从在于与和跟同却倒便就才竟又也还仍再更最很颇甚略微只仅都皆乃亦岂何呢吗吧啊呀")
PUNC_TOKENS = ("COM", "PER", "EXC", "QST", "SEM", "COL", "ENU", "ELL", "DSH", "QOP", "QCL")
PUNC_BIGRAMS = (
    "COM>COM", "COM>PER", "PER>QOP", "QCL>PER", "QCL>QOP",
    "COL>QOP", "COM>QOP", "PER>PER", "QST>QCL", "EXC>QCL",
    "PER>DSH", "COM>DSH", "ELL>QCL", "QCL>COM", "COM>SEM",
    "PER>COM", "QCL>QST",
)
_SLEN_CEILINGS = (5, 10, 15, 22, 30, 42, 60, 10**9)
_BLOCK_WEIGHTS = {{"fw2": 0.25, "fw1": 0.30, "punc": 0.25, "slen": 0.20}}
_HEADING_RE = re.compile(r"^\\s*(?:第[一二三四五六七八九十百千万零〇\\d]+[章回节卷集部]|Chapter\\s+\\d+)[^\\n]*$", re.I | re.M)
_SENT_RE = re.compile(r"[。！？\\n]+")
_FW2_RE = re.compile("|".join(sorted((re.escape(t) for t in FW2_TERMS), key=len, reverse=True)))
_FW1_SET = frozenset(FW1_CHARS)
_PUNC_RE = re.compile(r'…+|\\.{{3,}}|—+|--+|[，,。！!？?；;：:、“「『”」』"]')
_SIMILE_RE = re.compile(r"(?:宛若|犹如|如同|宛如|好似|仿佛|就像|仿佛是)")
_QUOTE_RE = re.compile(r'(“[^“”\\n]{{1,500}}”|「[^「」\\n]{{1,500}}」|『[^『』\\n]{{1,500}}』|"[^"\\n]{{1,500}}")')
_INLINE_TAG_RE = re.compile(r"(?:道|说|问|答|笑|喝|叹|叫|喊|骂|念|低声|冷声|沉声|开口)\\s*[:：]?\\s*$")

SLOP_RULES = {{
    "micro_expression_cliche": (
        "微表情与肢体 AI 模板",
        1.2,
        re.compile(r"(?:(?:眼中|眸中|眼底|眼神中?)闪过一丝|嘴角(?:微不可察地)?勾起一抹|唇角(?:微不可察地)?勾起一抹|唇角微扬|空气仿佛凝固|时间仿佛静止|喉结(?:上下|轻轻|微微)?滚动|指节(?:因用力而)?泛白|瞳孔(?:骤缩|猛缩|剧烈收缩)|心头(?:猛地)?一震|呼吸(?:微微|猛地)?一滞|深吸了?一口气|轻轻地?叹了?一口气|眉头(?:微微|轻轻)?一?蹙|大吃一惊|难以言喻|不可思议地|下意识地|不由得(?:深深|微微)?感到)"),
    ),
    "translation_and_essay_slop": (
        "翻译腔与说明文套话",
        1.0,
        re.compile(r"(?:总而言之|综上所述|值得注意的是|由此可见|我们可以看到|从这个角度来看|需要指出的是|值得一提的是|必须承认的是|换句话说|某种程度上|毫无疑问|在这一刻|仿佛[^。！？\\n]{{1,14}}一般|宛如[^。！？\\n]{{1,14}}似的)"),
    ),
    "structural_symmetry_slop": (
        "对称句式与机械排比",
        1.5,
        re.compile(r"(?:不是[^，。！？\\n]{{2,18}}，而是|与其说[^，。！？\\n]{{2,18}}，不如说|既[^，。！？\\n]{{1,12}}，又[^，。！？\\n]{{1,12}}|不仅[^，。！？\\n]{{2,16}}，而且)"),
    ),
    "abstract_moralizing_ending": (
        "抽象情绪总结与升华尾句",
        1.0,
        re.compile(r"(?:命运的齿轮|一切都(?:不同了|不一样了|变了|改变了|不再一样)|这不仅仅是一[场次个]|某种说不清的|莫名的(?:情绪|不安|恐惧|失落)|仿佛预示着|注定不会平静|拉开了序幕|悄然发生[了着]改变|挫败与无力|不安与疑惑)"),
    ),
}}

_METRIC_SPEC = (
    ("avg_sent_len", "平均句长", "字", 0.15, False, "hard"),
    ("short_sent_ratio", "短句率", "%", 0.10, True, "hard"),
    ("avg_para_len", "平均段长", "字", 0.25, False, "hard"),
    ("dialogue_ratio", "对话占比", "%", 0.10, True, "advisory"),
    ("bare_dialogue_ratio", "无标签对白率", "%", 0.15, True, "advisory"),
    ("metaphor_density", "比喻密度", "/千字", 0.35, False, "advisory"),
)


def _strip_headings(text: str) -> str:
    return _HEADING_RE.sub("", text)


def _extract_basic_metrics(text: str) -> Dict[str, float]:
    clean = _strip_headings(text)
    chars = max(len(clean), 1)
    sents = [s.strip() for s in _SENT_RE.split(clean) if s.strip()]
    n_sent = max(len(sents), 1)
    sent_lens = [len(s) for s in sents]
    paras = [p.strip() for p in clean.splitlines() if p.strip()]
    n_para = max(len(paras), 1)

    dlg_chars = 0
    total_q = 0
    bare_q = 0
    for m in _QUOTE_RE.finditer(clean):
        qtext = m.group(0)
        inner = qtext[1:-1]
        if not inner.strip():
            continue
        ls = clean.rfind("\\n", 0, m.start()) + 1
        le = clean.find("\\n", m.end())
        line = clean[ls : (len(clean) if le == -1 else le)].strip()
        is_whole_line = line == qtext.strip()
        if len(inner) <= 8 and not is_whole_line and not re.search(r"[，。！？；：、,.!?;:]", inner):
            continue
        total_q += 1
        dlg_chars += len(inner)
        before = clean[max(0, m.start() - 18) : m.start()]
        after = clean[m.end() : min(len(clean), m.end() + 18)]
        if is_whole_line and not _INLINE_TAG_RE.search(before) and not re.match(r"^\\s*(?:他|她|它|我|[\\u4e00-\\u9fa5]{{1,4}})?\\s*(?:道|说|问|答)", after):
            bare_q += 1

    similes = len(_SIMILE_RE.findall(clean))
    return {{
        "avg_sent_len": round(sum(sent_lens) / n_sent, 1),
        "short_sent_ratio": round(sum(1 for x in sent_lens if x <= 10) / n_sent, 4),
        "avg_para_len": round(sum(len(p) for p in paras) / n_para, 1),
        "dialogue_ratio": round(dlg_chars / chars, 4),
        "bare_dialogue_ratio": round(bare_q / max(total_q, 1), 4),
        "metaphor_density": round(similes * 1000.0 / chars, 2),
    }}


def _extract_style_vector(text: str) -> Dict[str, float]:
    clean = _strip_headings(text)
    fw2_c = Counter(m.group(0) for m in _FW2_RE.finditer(clean))
    fw1_c = Counter(ch for ch in clean if ch in _FW1_SET)
    pstream: List[str] = []
    qopen = False
    for m in _PUNC_RE.finditer(clean):
        tok = m.group(0)
        if tok.startswith("…") or tok.startswith("..."):
            pstream.append("ELL")
        elif tok.startswith("—") or tok.startswith("--"):
            pstream.append("DSH")
        elif tok in ("，", ","):
            pstream.append("COM")
        elif tok == "。":
            pstream.append("PER")
        elif tok in ("！", "!"):
            pstream.append("EXC")
        elif tok in ("？", "?"):
            pstream.append("QST")
        elif tok in ("；", ";"):
            pstream.append("SEM")
        elif tok in ("：", ":"):
            pstream.append("COL")
        elif tok == "、":
            pstream.append("ENU")
        elif tok in ("“", "「", "『"):
            pstream.append("QOP")
        elif tok in ("”", "」", "』"):
            pstream.append("QCL")
        elif tok == '"':
            pstream.append("QOP" if not qopen else "QCL")
            qopen = not qopen
    p1_c = Counter(pstream)
    p2_c = Counter(f"{{pstream[i]}}>{{pstream[i+1]}}" for i in range(len(pstream) - 1))

    sents = [s.strip() for s in _SENT_RE.split(clean) if s.strip()]
    slens = [len(s) for s in sents]
    buckets = [0] * len(_SLEN_CEILINGS)
    for sl in slens:
        for i, ceil in enumerate(_SLEN_CEILINGS):
            if sl <= ceil:
                buckets[i] += 1
                break

    blocks: Dict[str, Dict[str, float]] = {{"fw2": {{}}, "fw1": {{}}, "punc": {{}}, "slen": {{}}}}
    s_fw2 = sum(fw2_c.get(t, 0) for t in FW2_TERMS)
    if s_fw2:
        for t in FW2_TERMS:
            if fw2_c.get(t):
                blocks["fw2"][f"fw2:{{t}}"] = fw2_c[t] / s_fw2
    s_fw1 = sum(fw1_c.get(c, 0) for c in FW1_CHARS)
    if s_fw1:
        for c in FW1_CHARS:
            if fw1_c.get(c):
                blocks["fw1"][f"fw1:{{c}}"] = fw1_c[c] / s_fw1
    s_p1 = sum(p1_c.get(p, 0) for p in PUNC_TOKENS)
    s_p2 = sum(p2_c.get(bg, 0) for bg in PUNC_BIGRAMS)
    if s_p1 and s_p2:
        for p in PUNC_TOKENS:
            if p1_c.get(p):
                blocks["punc"][f"punc:{{p}}"] = 0.65 * p1_c[p] / s_p1
        for bg in PUNC_BIGRAMS:
            if p2_c.get(bg):
                blocks["punc"][f"punc2:{{bg}}"] = 0.35 * p2_c[bg] / s_p2
    elif s_p1:
        for p in PUNC_TOKENS:
            if p1_c.get(p):
                blocks["punc"][f"punc:{{p}}"] = p1_c[p] / s_p1

    s_b = sum(buckets)
    if s_b:
        mean_sl = sum(slens) / max(len(slens), 1)
        b_diff = sum(abs(slens[i + 1] - slens[i]) for i in range(len(slens) - 1)) / max(len(slens) - 1, 1)
        burst = min(2.0, b_diff / mean_sl) if (len(slens) >= 2 and mean_sl > 0) else 0.0
        for i, cnt in enumerate(buckets):
            if cnt:
                blocks["slen"][f"slen:b{{i}}"] = 0.85 * cnt / s_b
        blocks["slen"]["slen:burstiness"] = 0.15 * (burst / 2.0)

    aw = sum(_BLOCK_WEIGHTS[b] for b, bv in blocks.items() if bv)
    vec: Dict[str, float] = {{}}
    if aw > 0:
        for b, bv in blocks.items():
            if not bv:
                continue
            sc = _BLOCK_WEIGHTS[b] / aw
            for k, val in bv.items():
                vec[k] = val * sc
    return vec


def _hellinger_cosine(va: Dict[str, float], vb: Dict[str, float]) -> float:
    if not va or not vb:
        return 1.0
    keys = set(va) | set(vb)
    dot = sum(math.sqrt(max(0.0, va.get(k, 0.0))) * math.sqrt(max(0.0, vb.get(k, 0.0))) for k in keys)
    na = math.sqrt(sum(max(0.0, v) for v in va.values()))
    nb = math.sqrt(sum(max(0.0, v) for v in vb.values()))
    if na <= 0 or nb <= 0:
        return 1.0
    return round(1.0 - max(0.0, min(1.0, dot / (na * nb))), 4)


def check_draft(draft_text: str) -> Dict[str, Any]:
    ref_vec = (EMBEDDED_PROFILE.get("stylometry") or {{}}).get("vector") or {{}}
    band = (EMBEDDED_PROFILE.get("stylometry") or {{}}).get("self_distance_band") or {{}}
    cand_vec = _extract_style_vector(draft_text)
    dist = _hellinger_cosine(ref_vec, cand_vec) if ref_vec else None

    st_status = "unavailable"
    if dist is not None:
        if dist <= float(band.get("ideal_ceiling", 0.14)):
            st_status = "excellent"
        elif dist <= float(band.get("acceptable_ceiling", 0.22)):
            st_status = "passed"
        elif dist <= float(band.get("hard_fail_ceiling", 0.32)):
            st_status = "advisory"
        else:
            st_status = "failed"

    actual = _extract_basic_metrics(draft_text)
    targets = EMBEDDED_PROFILE.get("metric_targets") or {{}}
    bands = EMBEDDED_PROFILE.get("natural_bands") or {{}}
    rhythm_rows: List[Dict[str, Any]] = []
    hard_fail = False
    for key, label, unit, dtol, is_pp, tier in _METRIC_SPEC:
        ref_v = float(targets.get(key, 0.0))
        act_v = float(actual.get(key, 0.0))
        if key in bands and isinstance(bands[key], dict):
            floor = max(2.0, ref_v * 0.12) if key == "avg_sent_len" else (max(4.0, ref_v * 0.20) if key == "avg_para_len" else 0.10)
            lo = min(float(bands[key]["lo"]), max(0.0, ref_v - floor))
            hi = max(float(bands[key]["hi"]), ref_v + floor)
            ok = lo <= act_v <= hi
        elif is_pp:
            ok = abs(act_v - ref_v) <= dtol
        elif key == "metaphor_density" and ref_v < 1.5:
            ok = abs(act_v - ref_v) <= 1.2
        else:
            ok = abs(act_v - ref_v) <= max(2.0, abs(ref_v) * dtol)
        status = "passed" if ok else ("failed" if tier == "hard" else "advisory")
        if status == "failed":
            hard_fail = True
        scale = 100.0 if is_pp else 1.0
        rhythm_rows.append({{
            "metric": label,
            "tier": tier,
            "reference": f"{{round(ref_v * scale, 1)}}{{unit}}",
            "draft": f"{{round(act_v * scale, 1)}}{{unit}}",
            "status": status,
        }})

    clean = _strip_headings(draft_text)
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    chars = max(len(re.sub(r"\\s+", "", clean)), 1)
    k1000 = 1000.0 / chars
    base_rates = (EMBEDDED_PROFILE.get("slop_baseline") or {{}}).get("category_rates_per_1k") or {{}}
    slop_flags: List[Dict[str, Any]] = []
    excess_hits = 0
    for cat, (label, floor, pat) in SLOP_RULES.items():
        hits = 0
        for ln in lines:
            hits += len(pat.findall(ln))
        if hits == 0:
            continue
        rate = hits * k1000
        allowed = max(floor, float(base_rates.get(cat, 0.0)) * 2.0)
        if rate > allowed and not (hits == 1 and chars < 800 and cat != "translation_and_essay_slop"):
            ex = max(1, hits - int(allowed / k1000))
            excess_hits += ex
            slop_flags.append({{"category": cat, "label": label, "hits": hits, "rate_per_1k": round(rate, 2)}})

    sents = [len(s.strip()) for s in _SENT_RE.split(clean) if s.strip()]
    if len(sents) >= 12:
        mean_s = sum(sents) / len(sents)
        if mean_s >= 15.0 and (statistics.pstdev(sents) / mean_s) < 0.22:
            excess_hits += 1
            slop_flags.append({{"category": "rhythm_flatness", "label": "节拍器均质化长句连排", "hits": 1, "rate_per_1k": round(k1000, 2)}})

    slop_status = "passed" if excess_hits == 0 else ("failed" if excess_hits >= 3 and (excess_hits * k1000) >= 2.5 else "advisory")
    passed = (not hard_fail) and (st_status != "failed") and (slop_status != "failed")
    return {{
        "status": "passed" if passed else "failed",
        "title": EMBEDDED_PROFILE.get("title", ""),
        "stylometry_distance": dist,
        "stylometry_status": st_status,
        "slop_status": slop_status,
        "slop_excess_hits": excess_hits,
        "slop_flags": slop_flags,
        "rhythm": rhythm_rows,
    }}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone writer style checker")
    parser.add_argument("draft", help="待检测章节文本路径 (.txt/.md)")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    args = parser.parse_args(argv)
    text = Path(args.draft).read_text(encoding="utf-8", errors="replace")
    res = check_draft(text)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[{{res['status'].upper()}}] {{res['title']}} | D_HC={{res['stylometry_distance']}} ({{res['stylometry_status']}}) | AI-Slop={{res['slop_status']}} (超标 {{res['slop_excess_hits']}})")
        for row in res["rhythm"]:
            print(f"  - {{row['metric']}} ({{row['tier']}}): 基准 {{row['reference']}} vs 草稿 {{row['draft']}} -> {{row['status']}}")
        for sf in res["slop_flags"]:
            print(f"  ! AI-Slop [{{sf['label']}}]: 命中 {{sf['hits']}} 次 ({{sf['rate_per_1k']}}/千字)")
    return 0 if res["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
'''


def export_writer_skill(
    style_profile: Dict[str, Any],
    out_dir: Path,
    skill_name: Optional[str] = None,
    display_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Compile a validated desensitized style_profile.json into an installable Writer Skill folder."""
    if not isinstance(style_profile, dict):
        raise ValueError("style_profile 必须是 JSON 对象")
    for req in ("meta", "contract", "prose_texture", "style_anchors", "craft_cards"):
        if req not in style_profile or not style_profile.get(req):
            raise ValueError(f"style_profile 缺少必要字段 '{req}'，请先运行 aps.py build")

    work_id = str((style_profile.get("meta") or {}).get("work_id") or "STYLE")
    slug = (skill_name or _default_skill_slug(work_id)).strip().lower()
    if not _SLUG_RE.match(slug):
        raise ValueError(f"skill 名称 '{slug}' 不符合规范（须为 2-49 位小写字母/数字/连字符）")

    title = (display_title or slug).strip()
    root = Path(out_dir)
    refs_dir = root / "references"
    scripts_dir = root / "scripts"
    refs_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    files: Dict[str, str] = {}
    targets = {
        "skill_md": (root / "SKILL.md", _render_skill_md(slug, title, style_profile)),
        "style_anchors_md": (refs_dir / "style-anchors.md", _render_style_anchors_md(style_profile)),
        "craft_cards_md": (refs_dir / "craft-cards.md", _render_craft_cards_md(style_profile)),
        "scene_and_voice_md": (refs_dir / "scene-and-voice.md", _render_scene_and_voice_md(style_profile)),
        "anti_slop_checklist_md": (refs_dir / "anti-slop-checklist.md", _render_anti_slop_checklist_md(style_profile)),
        "check_style_py": (scripts_dir / "check_style.py", _build_embedded_checker_source(style_profile, title)),
    }
    for key, (path, content) in targets.items():
        atomic_write_text(path, content)
        files[key] = str(path)

    return {
        "status": "exported",
        "skill_name": slug,
        "out_dir": str(root),
        "files": files,
    }


__all__ = ["export_writer_skill"]
