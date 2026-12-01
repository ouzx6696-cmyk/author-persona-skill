# -*- coding: utf-8 -*-
"""Export desensitized style_profile.json to standalone Writer Skill or Fanqie Style Pack."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import REGISTER_AXES, SCENE_MODES, VERSION, atomic_write_json, atomic_write_text, trim_decimal
from .calibrate import BLIND_REVIEW_RUBRIC
from .metrics import CALIBRATION_METRIC_PATHS, dig_metric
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


def _md_cell(val: Any) -> str:
    return str(val or "").replace("|", "｜").replace("\n", " ").strip()


def _guard_public_profile(style_profile: Dict[str, Any]) -> None:
    if not isinstance(style_profile, dict):
        raise ValueError("style_profile 必须是 JSON 对象")
    for req in ("meta", "contract", "prose_texture", "style_anchors", "craft_cards"):
        if req not in style_profile or not style_profile.get(req):
            raise ValueError(f"style_profile 缺少必要字段 '{req}'，请先运行 aps.py build")
    policy = str((style_profile.get("meta") or {}).get("artifact_policy", "")).strip().lower()
    if policy == "raw":
        raise ValueError("禁止从 raw 未脱敏档案导出公开写作 Skill 或风格包，请先使用脱敏 mode 运行 build")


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
        'compatibility: "Python 3.10+ (stdlib only)"',
        "metadata:",
        f'  version: "{VERSION}"',
        "---",
        "",
        f"# {title} · 专属作家写作 Skill",
        "",
        "严格遵循目标文风的语域、句法节拍、对白生态与反面美学进行小说起草与润色，严禁滑向一阶或二阶 AI 腔。",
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
        "3. **定量自检**：每完成一章，执行内嵌零依赖校准尺（含 Top-K 漂移归因、6 簇 Anti-Slop 定位与修改指令）：",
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
            f"| {_SCENE_NAMES.get(mode, mode)} | {_md_cell(item.get('rhythm_shift', ''))} | "
            f"{_md_cell(item.get('dialogue_shift', ''))} | {_md_cell(item.get('focus', ''))} | {_md_cell(item.get('avoid', ''))} |"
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


_CHECKER_TEMPLATE = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone pure-stdlib writer style checker generated by Author Persona Skill v__VERSION__."""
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

EMBEDDED_PROFILE: Dict[str, Any] = json.loads(__EMBEDDED_JSON__)

FW2_TERMS = (
    "不是", "而是", "不过", "只是", "但是", "然而", "可是", "却也",
    "倒是", "居然", "竟然", "原来", "仿佛", "似乎", "宛若", "犹如",
    "如同", "未尝", "颇为", "终究", "毕竟", "未免", "大抵", "无非",
    "而已", "罢了", "于是", "随即", "紧接着", "与此同时", "其实", "虽然",
    "尽管", "哪怕", "只要", "只有", "如果", "若是", "倘若", "既然",
    "因为", "所以", "而且", "并且", "甚至", "反而", "究竟", "难道",
)
FW1_CHARS = tuple("的了着过地得把被将向往从在于与和跟同却倒便就才竟又也还仍再更最很颇甚略微只仅都皆乃亦岂何呢吗吧啊呀")
PUNC_TOKEN_SPEC = (
    ("COM", "逗号"), ("PER", "句号"), ("EXC", "感叹号"), ("QST", "问号"),
    ("SEM", "分号"), ("COL", "冒号"), ("ENU", "顿号"), ("ELL", "省略号"),
    ("DSH", "破折号"), ("QOP", "开引号"), ("QCL", "闭引号"),
)
PUNC_TOKENS = tuple(k for k, _ in PUNC_TOKEN_SPEC)
_PUNC_NAME_MAP = dict(PUNC_TOKEN_SPEC)
PUNC_BIGRAMS = (
    "COM>COM", "COM>PER", "PER>QOP", "QCL>PER", "QCL>QOP",
    "COL>QOP", "COM>QOP", "PER>PER", "QST>QCL", "EXC>QCL",
    "PER>DSH", "COM>DSH", "ELL>QCL", "QCL>COM", "COM>SEM",
    "PER>COM", "QCL>QST",
)
_SLEN_BUCKETS = (
    (5, "极短句(1-5字)"), (10, "短句(6-10字)"), (15, "中短句(11-15字)"),
    (22, "常中句(16-22字)"), (30, "中长句(23-30字)"), (42, "长句(31-42字)"),
    (60, "超长句(43-60字)"), (10**9, "极长句(61+字)"),
)
_BLOCK_WEIGHTS = {"fw2": 0.25, "fw1": 0.30, "punc": 0.25, "slen": 0.20}

_VOLUME_RE = re.compile(r"^\s*第[0-9零〇一二两三四五六七八九十百千万]+卷(?:[\s:：].*)?$")
_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:"
    r"第[0-9零〇一二两三四五六七八九十百千万]+[章节回折篇]|"
    r"序章|楔子|尾声|终章|番外[0-9零〇一二两三四五六七八九十百千万]*|"
    r"(?:Chapter|ACT|Volume|Book)\s+[0-9IVXLCDM]+"
    r")(?:[\s:：].*)?$",
    re.I,
)
_SCENE_SPLIT_RE = re.compile(r"^\s*(?:-{3,}|={3,}|#{1,6}\s*场景[^\n]*)\s*$", re.M)
_PLATFORM_NOISE_PATTERNS = (
    re.compile(r"^\s*(?:PS|ps|Ps|作者有话说|作者的话|题外话|求月票|求推荐票|求订阅|求收藏|求追读|求打赏|感谢[书友打赏]|本书首发|版权所有|未完待续).*$"),
    re.compile(r"^\s*(?:最新章节|加入书签|投票推荐|上一章|下一章|返回目录|章节目录|本章完|全文完|（全书完）|\(全书完\)).*$", re.I),
    re.compile(r".*https?://\S+.*", re.I),
    re.compile(r".*(?:www\.\S+|bbs\.\S+).*$", re.I),
)
_DIVIDER_RE = re.compile(r"^\s*[-=_*~]{4,}\s*$")
_CORRUPT_RE = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")
_SENT_SPLIT_RE = re.compile(r"[。！？!?]+[”」』\"’']*|\n+")
_SENT_CONTENT_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_FW2_RE = re.compile("|".join(sorted((re.escape(t) for t in FW2_TERMS), key=len, reverse=True)))
_FW1_SET = frozenset(FW1_CHARS)
_PUNC_STREAM_RE = re.compile(r'…+|\.{3,}|—+|--+|[，,。！!？?；;：:、“「『”」』"]')

# Strict paired quotes & dialogue/concept-quote parity with aps_core.dialogue
_QUOTE_RE = re.compile(r'“([^”\n]{1,2000})”|「([^」\n]{1,2000})」|『([^』\n]{1,2000})』|"([^"\n]{1,2000})"')
_INNER_PUNCT_RE = re.compile(r"[，。！？…?!,.;；：:]")
_TAG_WHITELIST = sorted({
    "道", "说", "问", "答", "喊", "笑", "喝", "叹", "骂", "吼", "嘟囔", "嘀咕", "自语", "心道",
    "沉吟", "冷笑", "轻语", "怒吼", "低语", "轻声", "点头", "摇头", "皱眉", "抱拳", "拱手", "呵斥",
    "赞道", "叹道", "笑道", "怒道", "奇道", "喜道", "喝道", "骂道", "叫道", "问道", "答道", "说道",
    "嗔道", "冷声道", "淡笑道", "沉声道", "失声道", "惊呼道", "喃喃道", "大喝道", "娇笑道", "冷笑道",
}, key=len, reverse=True)
_TAG_BLACKLIST = sorted({
    "写道", "报道", "知道", "味道", "管道", "频道", "古道", "王道", "霸道", "地道", "公道", "索道",
    "门道", "大道", "通道", "世道", "乐道", "头头是道", "微不足道", "津津乐道", "瞎说", "胡说",
    "传说", "听听说说", "解说", "评说", "小说", "话说", "按理说", "一般来说", "虽说", "假说", "学说",
    "听说", "可说", "不用说", "别说", "好说", "难说", "明说", "细说", "直说",
}, key=len, reverse=True)

# Explicit rhetoric parity with aps_core.rhetoric
_STRONG_SIMILE = (
    "宛如", "宛若", "犹如", "如同", "恰似", "恍若", "恍如", "仿若",
    "好似", "就像", "像是", "仿佛", "恰如", "浑如", "似的",
)
_RU_IDIOM_TAIL = r"(?:一(?:[^\u4e00-\u9fa5]|$|[日贯体味致般律成])|既往|往日|往前|往昔|往常|从(?:前|来))"
_BARE_RU_RE = re.compile(r"(?<![不譬例诸无比])如(?![果何是此例下上前今后今同实愿期次许旧常初二了着过说])(?!" + _RU_IDIOM_TAIL + r")(?=[一这那每]{0,2}[\u4e00-\u9fa5]{1,12})")
_BARE_XIANG_RE = re.compile(r"(?<![不好图摄录影偶神活])像(?=[一这那每]{0,2}[\u4e00-\u9fa5]{1,12})")
_SIMILE_SENT_SPLIT = re.compile(r"[。！？\n]")
_NEGATION_GUARD = re.compile(r"(?:不像|哪里像|怎么像|谁像)")

# 6-cluster anti-slop parity with aps_core.slop_lint
SLOP_META = {
    "micro_expression_cliche": (
        "微表情与肢体 AI 模板",
        1.2,
        "删去「眼中闪过一丝/嘴角勾起一抹/微微一愣/指尖微微颤抖」等现成模板，改用具体物理动作与视野落点。",
        re.compile(r"(?:(?:眼中|眸中|眼底|眼神中?)闪过一丝|嘴角(?:微不可察地)?勾起一抹|唇角(?:微不可察地)?勾起一抹|唇角微扬|空气仿佛凝固|时间仿佛静止|喉结(?:上下|轻轻|微微)?滚动|指节(?:因用力而)?泛白|瞳孔(?:骤缩|猛缩|剧烈收缩)|心头(?:猛地)?一震|呼吸(?:微微|猛地)?一滞|深吸了?一口气|轻轻地?叹了?一口气|眉头(?:微微|轻轻)?一?蹙|微微一[愣怔颤]|指尖微微颤抖|嘴唇微张|大吃一惊|难以言喻|不可思议地|下意识地|不由得(?:深深|微微)?感到)"),
    ),
    "translation_and_essay_slop": (
        "翻译腔与说明文套话",
        1.0,
        "清除「总而言之/值得注意的是/仿佛……一般/空气中弥漫着」等论文或译制腔衔接词。",
        re.compile(r"(?:总而言之|综上所述|值得注意的是|由此可见|我们可以看到|从这个角度来看|需要指出的是|值得一提的是|必须承认的是|换句话说|某种程度上|毫无疑问|在这一刻|空气中弥漫着|泛起一丝涟漪|划破夜空|无声地诉说着|仿佛[^。！？\n]{1,14}一般|宛如[^。！？\n]{1,14}似的)"),
    ),
    "structural_symmetry_slop": (
        "对称句式与机械排比",
        1.5,
        "打散「不是……而是……/与其……不如……」及连续三句同构句首，改回单向线性推进。",
        re.compile(r"(?:不是[^，。！？\n]{2,18}，?而是|与其说[^，。！？\n]{2,18}，?不如说|既[^，。！？\n]{1,12}，又[^，。！？\n]{1,12}|不仅[^，。！？\n]{2,16}，而且)"),
    ),
    "abstract_moralizing_ending": (
        "抽象情绪总结与升华尾句",
        1.0,
        "砍掉段末「一切都不同了/命运的齿轮/不安与疑惑」式替读者总结意义的句子，留于具体动作或声响。",
        re.compile(r"(?:命运的齿轮|一切都(?:不同了|不一样了|变了|改变了|不再一样)|这不仅仅是一[场次个]|某种说不清的|莫名的(?:情绪|不安|恐惧|失落)|仿佛预示着|注定不会平静|悄然发生[了着]改变|挫败与无力|不安与疑惑|不知该如何是好)"),
    ),
    "rhythm_flatness": (
        "节拍器均质化长句连排",
        0.8,
        "打破连续 6 句以上的 15–30 字等长均匀播报腔，穿插 10 字以内短动作句或错落分句。",
        None,
    ),
    "second_order_ai_slop": (
        "二阶 AI 套路（伪钩子/上帝视角/冷意象）",
        1.0,
        "清除「风暴即将拉开序幕/大战一触即发/两人并不知道/空气安静了两秒」式预告片伪钩子与全知剧透。",
        re.compile(r"(?:(?:更大的)?风暴即将拉开序幕|大战[，,]?一触即发|真正的挑战才刚刚开始|故事才刚刚开始|两人并不知道|他们不知道的是|要知道，|与此同时，(?:千|万)里之外|空气安静了两秒|茶已经凉了|寒潭波澜|坚冰悄然融化)"),
    ),
}

_METRIC_SPEC = (
    ("avg_sent_len", "平均句长", "字", 0.15, False, "hard"),
    ("short_sent_ratio", "短句率", "%", 0.10, True, "hard"),
    ("avg_para_len", "平均段长", "字", 0.25, False, "hard"),
    ("dialogue_ratio", "对话占比", "%", 0.10, True, "advisory"),
    ("bare_dialogue_ratio", "无标签对白率", "%", 0.15, True, "advisory"),
    ("metaphor_density", "比喻密度", "/千字", 0.35, False, "advisory"),
)


def _strip_scene_delimiters(text: str) -> str:
    return _SCENE_SPLIT_RE.sub("", text).strip()


def _filter_noise_text(text: str) -> str:
    if not text:
        return ""
    norm = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    kept: List[str] = []
    for line in norm.splitlines(keepends=True):
        st = line.strip()
        if not st:
            kept.append(line)
            continue
        if _CORRUPT_RE.search(line):
            cleaned = _CORRUPT_RE.sub("", line)
            if len(cleaned.strip()) < 2:
                continue
            line = cleaned
            st = line.strip()
        if _DIVIDER_RE.match(st):
            continue
        if any(pat.match(st) for pat in _PLATFORM_NOISE_PATTERNS):
            continue
        kept.append(line)
    return "".join(kept)


def _strip_headings(text: str) -> str:
    if not text:
        return ""
    kept: List[str] = []
    for line in text.splitlines(keepends=True):
        st = line.strip()
        if st and (_VOLUME_RE.match(st) or _HEADING_RE.match(st)):
            continue
        kept.append(line)
    return "".join(kept)


def _clean_prose(text: str) -> str:
    return _strip_headings(_filter_noise_text(_strip_scene_delimiters(text)))


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENT_SPLIT_RE.split(text) if s.strip() and _SENT_CONTENT_RE.search(s)]


def _feature_label(key: str) -> str:
    if key.startswith("fw2:"):
        return f"虚词「{key[4:]}」"
    if key.startswith("fw1:"):
        return f"功能字「{key[4:]}」"
    if key.startswith("punc:"):
        return _PUNC_NAME_MAP.get(key[5:], key[5:])
    if key.startswith("punc2:"):
        left, _, right = key[6:].partition(">")
        return f"标点转移[{_PUNC_NAME_MAP.get(left, left)}→{_PUNC_NAME_MAP.get(right, right)}]"
    if key == "slen:burstiness":
        return "相邻句长跃变率(Burstiness)"
    if key == "slen:stability":
        return "相邻句长平稳度"
    if key.startswith("slen:b"):
        try:
            return _SLEN_BUCKETS[int(key[6:])][1]
        except (ValueError, IndexError):
            return key
    return key


def _has_tag_near(win: str) -> bool:
    masked = win
    for bad in _TAG_BLACKLIST:
        if bad in masked:
            masked = masked.replace(bad, " " * len(bad))
    return any(tag in masked for tag in _TAG_WHITELIST)


def _extract_basic_metrics(text: str) -> Dict[str, float]:
    clean = _clean_prose(text)
    chars = max(len(clean), 1)
    sents = _split_sentences(clean)
    n_sent = max(len(sents), 1)
    sent_lens = [len(s) for s in sents]
    paras = [p.strip() for p in clean.splitlines() if p.strip()]
    n_para = max(len(paras), 1)

    dlg_chars = 0
    total_q = 0
    bare_q = 0
    dlg_spans: List[Tuple[int, int]] = []
    for m in _QUOTE_RE.finditer(clean):
        inner = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or "").strip()
        if not inner:
            continue
        ls = clean.rfind("\n", 0, m.start()) + 1
        le = clean.find("\n", m.end())
        if le == -1:
            le = len(clean)
        left_inline = clean[ls : m.start()].strip()
        right_inline = clean[m.end() : le].strip()
        left_w = clean[max(ls, m.start() - 12) : m.start()].strip()
        right_w = clean[m.end() : min(le, m.end() + 12)].strip()
        has_tag = _has_tag_near(left_w) or _has_tag_near(right_w)
        if len(inner) <= 5 and not _INNER_PUNCT_RE.search(inner) and left_inline and right_inline and not has_tag:
            continue
        total_q += 1
        dlg_chars += len(inner)
        dlg_spans.append((m.start(), m.end()))
        if not has_tag:
            bare_q += 1

    total_han = len(_HAN_RE.findall(clean))
    if dlg_spans:
        buf = list(clean)
        for sp, ep in dlg_spans:
            for idx in range(sp, ep):
                buf[idx] = " "
        narr_han = len(_HAN_RE.findall("".join(buf)))
    else:
        narr_han = total_han
    pure_han_dlg = round(max(0, total_han - narr_han) / max(total_han, 1), 4)

    similes = 0
    for raw_s in _SIMILE_SENT_SPLIT.split(clean):
        s = raw_s.strip().strip("，、；：")
        if not (8 <= len(s) <= 80):
            continue
        if _NEGATION_GUARD.search(s):
            s = _NEGATION_GUARD.sub("", s)
        if any(mk in s for mk in _STRONG_SIMILE) or _BARE_RU_RE.search(s) or _BARE_XIANG_RE.search(s):
            similes += 1

    return {
        "avg_sent_len": round(sum(sent_lens) / n_sent, 1),
        "short_sent_ratio": round(sum(1 for x in sent_lens if x <= 10) / n_sent, 4),
        "avg_para_len": round(sum(len(p) for p in paras) / n_para, 1),
        "dialogue_ratio": round(dlg_chars / chars, 4),
        "pure_han_dialogue_ratio": pure_han_dlg,
        "bare_dialogue_ratio": round(bare_q / max(total_q, 1), 4),
        "metaphor_density": round(similes * 1000.0 / chars, 2),
    }


def _reweight_vector(vec: Dict[str, float], target_weights: Dict[str, float]) -> Dict[str, float]:
    grouped: Dict[str, Dict[str, float]] = {"fw2": {}, "fw1": {}, "punc": {}, "slen": {}}
    for k, val in vec.items():
        if val <= 0:
            continue
        if k.startswith("fw2:"):
            grouped["fw2"][k] = val
        elif k.startswith("fw1:"):
            grouped["fw1"][k] = val
        elif k.startswith("punc"):
            grouped["punc"][k] = val
        elif k.startswith("slen:"):
            grouped["slen"][k] = val
    out: Dict[str, float] = {}
    aw = sum(target_weights.get(b, 0.0) for b, g in grouped.items() if g and target_weights.get(b, 0.0) > 0.0)
    if aw <= 0:
        return vec
    for b, g in grouped.items():
        bw = target_weights.get(b, 0.0)
        if not g or bw <= 0.0:
            continue
        gsum = sum(g.values())
        if gsum <= 0:
            continue
        scale = (bw / aw) / gsum
        for k, val in g.items():
            out[k] = round(val * scale, 7)
    osum = sum(out.values())
    return {k: round(v / osum, 7) for k, v in out.items()} if osum > 0 else out


def _extract_style_vector(text: str) -> Dict[str, Any]:
    clean = _clean_prose(text)
    total_chars = max(len(re.sub(r"\s+", "", clean)), 1)
    k1000 = 1000.0 / total_chars
    fw2_c = Counter(m.group(0) for m in _FW2_RE.finditer(clean))
    fw1_c = Counter(ch for ch in clean if ch in _FW1_SET)
    pstream: List[str] = []
    qopen = False
    for m in _PUNC_STREAM_RE.finditer(clean):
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
    p2_c = Counter(f"{pstream[i]}>{pstream[i+1]}" for i in range(len(pstream) - 1))

    sents = _split_sentences(clean)
    slens = [len(s) for s in sents]
    buckets = [0] * len(_SLEN_BUCKETS)
    for sl in slens:
        for i, (ceil, _) in enumerate(_SLEN_BUCKETS):
            if sl <= ceil:
                buckets[i] += 1
                break

    raw_rates: Dict[str, float] = {}
    for t in FW2_TERMS:
        raw_rates[f"fw2:{t}"] = round(fw2_c.get(t, 0) * k1000, 3)
    for c in FW1_CHARS:
        raw_rates[f"fw1:{c}"] = round(fw1_c.get(c, 0) * k1000, 3)
    for p in PUNC_TOKENS:
        raw_rates[f"punc:{p}"] = round(p1_c.get(p, 0) * k1000, 3)
    for bg in PUNC_BIGRAMS:
        raw_rates[f"punc2:{bg}"] = round(p2_c.get(bg, 0) * k1000, 3)

    blocks: Dict[str, Dict[str, float]] = {"fw2": {}, "fw1": {}, "punc": {}, "slen": {}}
    s_fw2 = sum(fw2_c.get(t, 0) for t in FW2_TERMS)
    if s_fw2:
        for t in FW2_TERMS:
            if fw2_c.get(t):
                blocks["fw2"][f"fw2:{t}"] = fw2_c[t] / s_fw2
    s_fw1 = sum(fw1_c.get(c, 0) for c in FW1_CHARS)
    if s_fw1:
        for c in FW1_CHARS:
            if fw1_c.get(c):
                blocks["fw1"][f"fw1:{c}"] = fw1_c[c] / s_fw1
    s_p1 = sum(p1_c.get(p, 0) for p in PUNC_TOKENS)
    s_p2 = sum(p2_c.get(bg, 0) for bg in PUNC_BIGRAMS)
    if s_p1 and s_p2:
        for p in PUNC_TOKENS:
            if p1_c.get(p):
                blocks["punc"][f"punc:{p}"] = 0.65 * p1_c[p] / s_p1
        for bg in PUNC_BIGRAMS:
            if p2_c.get(bg):
                blocks["punc"][f"punc2:{bg}"] = 0.35 * p2_c[bg] / s_p2
    elif s_p1:
        for p in PUNC_TOKENS:
            if p1_c.get(p):
                blocks["punc"][f"punc:{p}"] = p1_c[p] / s_p1

    s_b = sum(buckets)
    if s_b:
        mean_sl = sum(slens) / max(len(slens), 1)
        b_diff = sum(abs(slens[i + 1] - slens[i]) for i in range(len(slens) - 1)) / max(len(slens) - 1, 1)
        burst = min(2.0, b_diff / mean_sl) if (len(slens) >= 2 and mean_sl > 0) else 0.0
        b_norm = burst / 2.0
        for i, cnt in enumerate(buckets):
            raw_rates[f"slen:b{i}"] = round((cnt / s_b) * 100.0, 2)
            if cnt:
                blocks["slen"][f"slen:b{i}"] = 0.85 * cnt / s_b
        blocks["slen"]["slen:burstiness"] = 0.15 * b_norm
        blocks["slen"]["slen:stability"] = 0.15 * (1.0 - b_norm)
    else:
        for i in range(len(_SLEN_BUCKETS)):
            raw_rates[f"slen:b{i}"] = 0.0

    base_w = dict(_BLOCK_WEIGHTS)
    if s_fw2 < 10:
        base_w["fw2"] = _BLOCK_WEIGHTS["fw2"] * (s_fw2 / 10.0)
    aw = sum(base_w[b] for b, bv in blocks.items() if bv and base_w[b] > 0)
    eff_w = {b: 0.0 for b in _BLOCK_WEIGHTS}
    vec: Dict[str, float] = {}
    if aw > 0:
        for b, bv in blocks.items():
            if not bv or base_w[b] <= 0:
                continue
            sc = base_w[b] / aw
            eff_w[b] = round(sc, 6)
            for k, val in bv.items():
                if val > 0:
                    vec[k] = round(val * sc, 7)
    vsum = sum(vec.values())
    if vsum > 0:
        vec = {k: round(v / vsum, 7) for k, v in vec.items()}
    return {"vector": vec, "raw_rates_per_1k": raw_rates, "effective_block_weights": eff_w, "fw2_count": int(s_fw2)}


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


def _shared_block_weights(wa: Dict[str, float], wb: Dict[str, float]) -> Dict[str, float]:
    return {b: min(float(wa.get(b, 0.0)), float(wb.get(b, 0.0))) for b in _BLOCK_WEIGHTS}


def _infer_block_weights(vec: Dict[str, float]) -> Dict[str, float]:
    sums = {b: 0.0 for b in _BLOCK_WEIGHTS}
    for k, val in (vec or {}).items():
        if val <= 0:
            continue
        if k.startswith("fw2:"):
            sums["fw2"] += float(val)
        elif k.startswith("fw1:"):
            sums["fw1"] += float(val)
        elif k.startswith("punc"):
            sums["punc"] += float(val)
        elif k.startswith("slen:"):
            sums["slen"] += float(val)
    return sums


def check_draft(draft_text: str, strict_stylometry: bool = False) -> Dict[str, Any]:
    stylo_fp = EMBEDDED_PROFILE.get("stylometry") or {}
    ref_vec = stylo_fp.get("vector") or {}
    ref_rates = stylo_fp.get("raw_rates_per_1k") or {}
    band = stylo_fp.get("self_distance_band") or {}

    cand_info = _extract_style_vector(draft_text)
    cand_rates = cand_info["raw_rates_per_1k"]
    if ref_vec:
        common_w = _shared_block_weights(_infer_block_weights(ref_vec), cand_info["effective_block_weights"])
        eff_ref = _reweight_vector(ref_vec, common_w)
        cand_vec = _reweight_vector(cand_info["vector"], common_w)
        dist = _hellinger_cosine(eff_ref, cand_vec)
    else:
        eff_ref = ref_vec
        cand_vec = cand_info["vector"]
        dist = None

    st_status = "unavailable"
    overused: List[Dict[str, Any]] = []
    underused: List[Dict[str, Any]] = []
    if dist is not None:
        if dist <= float(band.get("ideal_ceiling", 0.14)):
            st_status = "excellent"
        elif dist <= float(band.get("acceptable_ceiling", 0.22)):
            st_status = "passed"
        elif dist <= float(band.get("hard_fail_ceiling", 0.32)):
            st_status = "advisory"
        else:
            st_status = "failed"
        for k in (set(eff_ref) | set(cand_vec)):
            if k in ("slen:burstiness", "slen:stability"):
                continue
            rv, cv = float(eff_ref.get(k, 0.0)), float(cand_vec.get(k, 0.0))
            contrib = (math.sqrt(max(0.0, cv)) - math.sqrt(max(0.0, rv))) ** 2
            if contrib < 1e-4:
                continue
            rr, cr = float(ref_rates.get(k, 0.0)), float(cand_rates.get(k, 0.0))
            ratio = round(cr / max(rr, 0.05), 2) if cv > rv else round((cr + 0.01) / max(rr, 0.05), 2)
            entry = {"feature": k, "label": _feature_label(k), "ref_rate": round(rr, 2), "cand_rate": round(cr, 2), "ratio": ratio, "contribution": round(contrib, 5)}
            (overused if cv > rv else underused).append(entry)
        overused.sort(key=lambda x: (-x["contribution"], x["feature"]))
        underused.sort(key=lambda x: (-x["contribution"], x["feature"]))

    actual = _extract_basic_metrics(draft_text)
    targets = EMBEDDED_PROFILE.get("metric_targets") or {}
    bands = EMBEDDED_PROFILE.get("natural_bands") or {}
    rhythm_rows: List[Dict[str, Any]] = []
    hard_fail = False
    for key, label, unit, dtol, is_pp, tier in _METRIC_SPEC:
        ref_v = float(targets.get(key, 0.0))
        act_v = float(actual.get(key, 0.0))
        floor = _floor_half_width(key, ref_v)
        if key in bands and isinstance(bands[key], dict):
            lo = min(float(bands[key]["lo"]), max(0.0, ref_v - floor))
            hi = max(float(bands[key]["hi"]), ref_v + floor)
        elif is_pp:
            lo = max(0.0, ref_v - dtol)
            hi = min(1.0, ref_v + dtol)
        elif key == "metaphor_density" and ref_v < 1.5:
            lo = max(0.0, ref_v - 1.2)
            hi = ref_v + 1.2
        else:
            hw = max(floor, abs(ref_v) * dtol)
            lo = max(0.0, ref_v - hw)
            hi = ref_v + hw
        ok = lo <= act_v <= hi
        status = "passed" if ok else ("failed" if tier == "hard" else "advisory")
        if status == "failed":
            hard_fail = True
        scale = 100.0 if is_pp else 1.0
        rhythm_rows.append({
            "key": key,
            "metric": label,
            "tier": tier,
            "reference": f"{round(ref_v * scale, 1)}{unit}",
            "draft": f"{round(act_v * scale, 1)}{unit}",
            "threshold": f"[{round(lo * scale, 1)}, {round(hi * scale, 1)}]{unit}",
            "status": status,
        })

    clean = _clean_prose(draft_text)
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    chars = max(len(re.sub(r"\s+", "", clean)), 1)
    k1000 = 1000.0 / chars
    base_rates = (EMBEDDED_PROFILE.get("slop_baseline") or {}).get("category_rates_per_1k") or {}

    raw_cat_hits: Dict[str, List[Dict[str, Any]]] = {c: [] for c in SLOP_META}
    for cat, (_lbl, _flr, _adv, pat) in SLOP_META.items():
        if cat == "abstract_moralizing_ending":
            for ln_no, ln in enumerate(lines, 1):
                sents = _split_sentences(ln)
                if sents:
                    m = pat.search(sents[-1])
                    if m:
                        raw_cat_hits[cat].append({"line": ln_no, "match": m.group(0), "context": sents[-1][-30:]})
        elif pat is not None:
            for ln_no, ln in enumerate(lines, 1):
                for m in pat.finditer(ln):
                    raw_cat_hits[cat].append({"line": ln_no, "match": m.group(0), "context": ln[max(0, m.start() - 8) : m.end() + 12]})

    # Parallel 4-char openers
    sents_ln = [(ln_no, st) for ln_no, ln in enumerate(lines, 1) for st in _split_sentences(ln) if len(st) >= 6]
    run = 1
    for i in range(1, len(sents_ln)):
        if sents_ln[i - 1][1][:4] == sents_ln[i][1][:4]:
            run += 1
            if run == 3:
                raw_cat_hits["structural_symmetry_slop"].append({"line": sents_ln[i][0], "match": f"连续3句「{sents_ln[i][1][:4]}…」", "context": sents_ln[i][1][:28]})
        else:
            run = 1

    # Rhythm flatness (6-sent uniform window + global CV)
    sents_len = [(ln_no, st, len(st)) for ln_no, ln in enumerate(lines, 1) for st in _split_sentences(ln)]
    if len(sents_len) >= 6:
        lens = [x[2] for x in sents_len]
        idx = 0
        while idx <= len(lens) - 6:
            w = lens[idx : idx + 6]
            if all(15 <= v <= 30 for v in w) and statistics.pstdev(w) < 3.2:
                raw_cat_hits["rhythm_flatness"].append({"line": sents_len[idx][0], "match": f"连续6句均长{round(sum(w)/6.0,1)}字低方差", "context": sents_len[idx][1][:28]})
                idx += 6
            else:
                idx += 1
        if not raw_cat_hits["rhythm_flatness"] and len(lens) >= 12:
            m_s = sum(lens) / len(lens)
            if m_s >= 15.0 and (statistics.pstdev(lens) / m_s) < 0.22:
                raw_cat_hits["rhythm_flatness"].append({"line": sents_len[0][0], "match": f"全篇句长过度均质(CV={statistics.pstdev(lens)/m_s:.2f})", "context": sents_len[0][1][:28]})

    total_slop_hits = sum(len(v) for v in raw_cat_hits.values())
    slop_flags: List[Dict[str, Any]] = []
    exempted_categories: List[Dict[str, Any]] = []
    slop_samples: List[Dict[str, Any]] = []
    excess_hits = 0
    for cat, (label, floor, advice, _pat) in SLOP_META.items():
        items = raw_cat_hits[cat]
        hits = len(items)
        if hits == 0:
            continue
        rate = round(hits * k1000, 3)
        base_r = float(base_rates.get(cat, 0.0))
        allowed = max(float(floor), base_r * 2.0)
        if rate <= allowed:
            if base_r > 0.3:
                exempted_categories.append({"category": cat, "label": label, "hits": hits, "rate_per_1k": round(rate, 2), "author_base_rate": round(base_r, 2), "allowed_rate": round(allowed, 2)})
            continue
        if not (hits == 1 and chars < 800 and total_slop_hits <= 1 and cat != "translation_and_essay_slop"):
            ex = max(1, hits - int(allowed / k1000))
            excess_hits += ex
            slop_flags.append({"category": cat, "label": label, "hits": hits, "excess_hits": ex, "rate_per_1k": round(rate, 2), "advice": advice, "samples": items[:3]})
            for sp in items[:3]:
                slop_samples.append({"category": cat, "label": label, **sp})

    excess_rate = round(excess_hits * k1000, 3)
    slop_status = "passed" if excess_hits == 0 else ("failed" if excess_hits >= 3 and excess_rate >= 2.5 else "advisory")

    directives: List[str] = []
    for sf in slop_flags[:2]:
        loc = f"（第{sf['samples'][0]['line']}行「{sf['samples'][0]['match']}」）" if sf["samples"] else ""
        directives.append(f"[去AI腔·{sf['label']}] 命中 {sf['hits']} 处{loc} — {sf['advice']}")
    for r in rhythm_rows:
        if r["status"] == "failed":
            directives.append(f"[硬节拍·{r['metric']}] 当前 {r['draft']} 偏离允许区间 {r['threshold']}（基准 {r['reference']}）")
    if st_status in ("advisory", "failed"):
        if overused:
            directives.append("[过度溢出] 压低：" + "、".join(f"{x['label']}({x['ratio']}x)" for x in overused[:3]))
        if underused:
            directives.append("[骨架缺失] 补回：" + "、".join(f"{x['label']}(当前{x['cand_rate']} vs {x['ref_rate']})" for x in underused[:3]))

    stylo_failed = st_status == "failed" or (strict_stylometry and st_status == "advisory")
    passed = (not hard_fail) and (not stylo_failed) and (slop_status != "failed")
    return {
        "status": "passed" if passed else "failed",
        "title": EMBEDDED_PROFILE.get("title", ""),
        "stylometry_distance": dist,
        "stylometry_status": st_status,
        "pure_han_dialogue_ratio": actual["pure_han_dialogue_ratio"],
        "top_overused": overused[:4],
        "top_underused": underused[:4],
        "slop_status": slop_status,
        "slop_excess_hits": excess_hits,
        "slop_flags": slop_flags,
        "exempted_categories": exempted_categories,
        "slop_samples": slop_samples[:8],
        "rhythm": rhythm_rows,
        "revision_directives": directives[:6],
    }


def _read_draft_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            if "\ufffd" in text:
                continue
            return text.replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace").lstrip("\ufeff")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone writer style checker")
    parser.add_argument("draft", help="待检测章节文本路径 (.txt/.md)")
    parser.add_argument("--strict-stylometry", action="store_true", help="将文风距离 advisory 边缘也判为失败")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    args = parser.parse_args(argv)
    try:
        text = _read_draft_file(Path(args.draft))
    except OSError as exc:
        print(f"error: 无法读取待检文稿 {args.draft}: {exc}", file=sys.stderr)
        return 1
    res = check_draft(text, strict_stylometry=bool(args.strict_stylometry))
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[{res['status'].upper()}] {res['title']} | D_HC={res['stylometry_distance']} ({res['stylometry_status']}) | AI-Slop={res['slop_status']} (超标 {res['slop_excess_hits']})")
        for row in res["rhythm"]:
            print(f"  - {row['metric']} ({row['tier']}): 基准 {row['reference']} vs 草稿 {row['draft']} ({row['threshold']}) -> {row['status']}")
        for d in res["revision_directives"]:
            print(f"  > {d}")
    return 0 if res["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
'''


def _build_embedded_checker_source(style_profile: Dict[str, Any], title: str) -> str:
    """Build a 100% standalone, zero-dependency Python style checker script aligned with aps_core."""
    ref_metrics = style_profile.get("metrics") or {}
    metric_targets = {
        key: float(dig_metric(ref_metrics, path) or 0.0)
        for key, path in CALIBRATION_METRIC_PATHS.items()
    }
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
    return (
        _CHECKER_TEMPLATE
        .replace("__VERSION__", VERSION)
        .replace("__EMBEDDED_JSON__", embedded_repr)
    )


def export_writer_skill(
    style_profile: Dict[str, Any],
    out_dir: Path,
    skill_name: Optional[str] = None,
    display_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Compile a validated desensitized style_profile.json into an installable Writer Skill folder."""
    _guard_public_profile(style_profile)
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


def _fmt_num(val: Any, suffix: str = "") -> str:
    if val is None or val == "":
        return "-"
    return f"{val}{suffix}"


def _render_fanqie_style_md(style_profile: Dict[str, Any], title: str) -> str:
    """Render 设定/风格.md matching fanqie-novel-studio/assets/templates/style.md schema."""
    contract = style_profile.get("contract") or {}
    ptext = style_profile.get("prose_texture") or {}
    metrics = style_profile.get("metrics") or {}
    nd = metrics.get("narration_and_description") or {}
    sc = metrics.get("sentence_cadence") or {}
    pb = metrics.get("paragraph_breathing") or {}
    de = metrics.get("dialogue_ecology") or {}
    er = metrics.get("explicit_rhetoric") or {}
    vrules = style_profile.get("voiceprint_rules") or []
    anchors = style_profile.get("style_anchors") or []
    sg = style_profile.get("scene_grammar") or {}
    slop_base = style_profile.get("slop_baseline") or {}

    voice_summary = "；".join(
        f"{vr.get('archetype', '')}（{vr.get('tone_rule', '')}；避忌：{vr.get('taboo', '')}）"
        for vr in vrules[:4]
    ) or "见声纹规则"

    raxes = ptext.get("register_axes") or {}
    axis_str = " ｜ ".join(
        f"{_AXIS_LABELS.get(ax, ax)}={raxes[ax].get('score', '-')}/5"
        for ax in REGISTER_AXES
        if isinstance(raxes.get(ax), dict)
    )

    pref_parts = [str(p).strip() for p in (contract.get("positioning"), contract.get("reader_promise"), contract.get("narrative_voice")) if p]
    pref_line = "；".join(pref_parts) if pref_parts else "遵循本书既有核心卖点与叙述口吻"
    anti_list = [str(x).strip() for x in (contract.get("anti_style") or []) if str(x).strip()]
    anti_line = "；".join(anti_list) if anti_list else "保持自然口语呼吸，避免模板化说教与 AI 腔"

    dlg_pct = de.get("pure_han_dialogue_ratio_pct") or de.get("dialogue_ratio_pct") or "-"

    lines: List[str] = [
        f"# 本书风格（接入 {title}）",
        "",
        f"- 视角与叙事距离：{nd.get('pov_tendency', '-')}（{nd.get('pov_stability', '-')}）；{contract.get('narrative_voice', '')}；{ptext.get('narratorial_stance', '')}",
        f"- 叙述声音、句法、段落节奏：句均 {_fmt_num(sc.get('avg_sent_len'), ' 字')}（短句率 {_fmt_num(sc.get('short_sent_ratio_pct'))}，短句簇 {_fmt_num(sc.get('short_burst_ratio_pct'))}），段均 {_fmt_num(pb.get('avg_para_len'), ' 字')}，对话 {_fmt_num(dlg_pct)}（无标签 {_fmt_num(de.get('bare_dialogue_ratio_pct'))}）。用词：{ptext.get('lexical_register', '')} 句法：{ptext.get('syntactic_habits', '')}" + (f" 五轴：{axis_str}。" if axis_str else ""),
        f"- 人物称谓与对白差异：{voice_summary}",
        f"- 心理、动作、环境和修辞的取舍：{nd.get('driver_mode', '-')}（动作:心理 {_fmt_num(nd.get('action_mental_ratio'))}），比喻 {_fmt_num(er.get('metaphor_density'), '/千字')}；意象：{ptext.get('imagery_palette', '')}",
        "- 代表性原文样段与来源章号：已严格脱敏，下附全新合成场景锚点范文（见下方）。",
        f"- 作者确定的偏好：{pref_line}",
        f"- 反面禁区（Anti-Style）：{anti_line}",
        "",
    ]

    slop_rules = format_slop_rules_summary(slop_base)
    if slop_rules:
        lines.extend(["## 反 AI 腔与原著豁免基线", ""])
        for sr in slop_rules:
            lines.append(f"- {sr}")
        lines.append("")

    if sg:
        lines.extend([
            "## 四模式场景语法切换表",
            "",
            "| 场景模式 | 句段节拍切换 | 对话与标签切换 | 描写聚焦 | 禁用动作 |",
            "|---|---|---|---|---|",
        ])
        for mode in SCENE_MODES:
            item = sg.get(mode) or {}
            lines.append(
                f"| {_SCENE_NAMES.get(mode, mode)} | {_md_cell(item.get('rhythm_shift', ''))} | "
                f"{_md_cell(item.get('dialogue_shift', ''))} | {_md_cell(item.get('focus', ''))} | {_md_cell(item.get('avoid', ''))} |"
            )
        lines.append("")

    lines.extend([
        "## 整段脱敏风格锚点（写作前校准语感，严禁抄袭）",
        "",
    ])
    for anc in anchors:
        lines.extend([
            f"### {anc.get('id', '')} · {anc.get('title', '')}（`{anc.get('scene_mode', '')}`）",
            "",
            str(anc.get("passage", "")).strip(),
            "",
            f"> 自校准要点：{anc.get('self_calibration_note', '')}",
            "",
        ])
    return "\n".join(lines).rstrip() + "\n"


def _render_fanqie_borrow_md(style_profile: Dict[str, Any], work_id: str) -> str:
    """Render 参考/借用.md matching fanqie-novel-studio/assets/templates/borrow.md schema."""
    lines: List[str] = [
        "# 本书借用",
        f"<!-- 由 author-persona-skill v{VERSION} 基于 {work_id} 导出；T 开头为机制记录。 -->",
        "",
        "## 机制与取舍记录",
        "| ID | 来源与位置 | 读者原期待 → 核心撬动机制 | 适用条件与失效边界 | 取舍对比（至少两方案：得到/牺牲/改选条件） |",
        "|---|---|---|---|---|",
    ]
    for idx, card in enumerate(style_profile.get("craft_cards") or [], 1):
        tid = f"T{idx:04d}"
        eras = "/".join(card.get("verified_eras") or []) or "跨期已核验"
        fm = card.get("failure_mode") or {}
        demo = card.get("isomorphic_demo") or {}
        src = f"{work_id}·技法卡{card.get('id', '')}（{eras}）"
        lever = f"契约[{card.get('serves_contract', '')}] → {card.get('name', '')}：{card.get('mechanism', '')}"
        cond = f"触发={card.get('trigger', '')}；禁用={fm.get('forbidden_scene', '')}；防退化={fm.get('mitigation', '')}"
        tradeoff = (
            f"方案A(采用本卡)：得{card.get('serves_contract', '')}，失「{fm.get('degradation_cause', '节奏失衡风险')}」；"
            f"方案B(常规平铺)：得稳定保守，失辨识度（参见：{demo.get('contrast_note', '')}）；"
            f"若遇{fm.get('forbidden_scene', '非适配场景')}改选B"
        )
        # Escape any pipe chars so Markdown table stays valid
        cells = [tid, src, lever, cond, tradeoff]
        cells = [str(c).replace("|", "｜").replace("\n", " ").strip() for c in cells]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend([
        "",
        "## 本书应用与复盘",
        "| 引用 ID | 本书要解决的问题 | 新人物所求、规则与对手筹码 | 计划场面 | 正文实际效果 |",
        "|---|---|---|---|---|",
        "",
    ])
    return "\n".join(lines).rstrip() + "\n"


def export_fanqie_style_pack(
    style_profile: Dict[str, Any],
    out_dir: Path,
    display_title: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Export a composable Fanqie Novel Studio style pack (设定/风格.md, 参考/借用.md, 设定/style_gate.json)."""
    _guard_public_profile(style_profile)
    stylometry = style_profile.get("stylometry") or {}
    if not isinstance(stylometry, dict) or not stylometry.get("vector"):
        raise ValueError("style_profile 缺少 stylometry.vector，无法生成可供 novel.py style-drift 校验的 style_gate.json")

    meta = style_profile.get("meta") or {}
    work_id = str(meta.get("work_id") or "WORK_STYLE")
    title = (display_title or work_id).strip()

    ref_metrics = style_profile.get("metrics") or {}
    metric_targets = {
        key: float(dig_metric(ref_metrics, path) or 0.0)
        for key, path in CALIBRATION_METRIC_PATHS.items()
    }
    de = ref_metrics.get("dialogue_ecology") or {}
    if "pure_han_dialogue_ratio" in de:
        metric_targets["pure_han_dialogue_ratio"] = float(de.get("pure_han_dialogue_ratio") or 0.0)

    ptext = style_profile.get("prose_texture") or {}
    style_gate = {
        "schema": "aps-style-gate/v1",
        "source_aps_version": VERSION,
        "schema_version": style_profile.get("schema_version", ""),
        "work_id": work_id,
        "display_title": title,
        "contract": style_profile.get("contract") or {},
        "prose_texture": {
            "lexical_register": ptext.get("lexical_register", ""),
            "syntactic_habits": ptext.get("syntactic_habits", ""),
            "narratorial_stance": ptext.get("narratorial_stance", ""),
            "imagery_palette": ptext.get("imagery_palette", ""),
        },
        "register_axes": ptext.get("register_axes") or {},
        "scene_grammar": style_profile.get("scene_grammar") or {},
        "voiceprint_rules": style_profile.get("voiceprint_rules") or [],
        "structural_skeletons": style_profile.get("structural_skeletons") or [],
        "metric_targets": metric_targets,
        "natural_bands": style_profile.get("natural_bands") or {},
        "stylometry": stylometry,
        "slop_baseline": style_profile.get("slop_baseline") or {},
    }

    root = Path(out_dir)
    style_md_path = root / "设定" / "风格.md"
    borrow_md_path = root / "参考" / "借用.md"
    gate_json_path = root / "设定" / "style_gate.json"

    if not force:
        existing_guarded = [
            p for p in (style_md_path, borrow_md_path)
            if p.is_file() and p.read_text(encoding="utf-8", errors="ignore").strip()
        ]
        if existing_guarded:
            joined = ", ".join(str(p.relative_to(root)) for p in existing_guarded)
            raise ValueError(f"目标作品目录已存在非空文件（{joined}），为防覆盖作者手写复盘记录请加 --force 确认")

    atomic_write_text(style_md_path, _render_fanqie_style_md(style_profile, title))
    atomic_write_text(borrow_md_path, _render_fanqie_borrow_md(style_profile, work_id))
    atomic_write_json(gate_json_path, style_gate)

    return {
        "status": "exported",
        "format": "fanqie",
        "work_id": work_id,
        "out_dir": str(root),
        "files": {
            "style_md": str(style_md_path),
            "borrow_md": str(borrow_md_path),
            "style_gate_json": str(gate_json_path),
        },
    }


__all__ = ["export_writer_skill", "export_fanqie_style_pack"]
