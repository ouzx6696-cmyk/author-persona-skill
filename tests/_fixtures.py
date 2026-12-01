# -*- coding: utf-8 -*-
"""Shared synthetic corpus, valid v13.0 profile builder, and trial/baseline fixtures."""
from __future__ import annotations

import re
from typing import Any, Dict, List

from aps_core import ERA_ORDER, SURVEY_SCHEMA_VERSION, VERSION
from aps_core.io_corpus import build_chapter_index, filter_noise
from aps_core.metrics import analyze_text, build_cross_era_matrix, derive_natural_bands
from aps_core.privacy import compute_work_id, extract_watchlist
from aps_core.sampler import (
    build_reading_windows,
    build_regular_metric_slices,
    create_reading_plan,
    extract_structural_skeletons,
)
from aps_core.slop_lint import build_slop_baseline
from aps_core.stylometry import build_author_stylometry_fingerprint

AUTHOR_NAME = "林墨"
WORK_TITLE = "风雪镇夜行"


def generate_synthetic_novel(num_chapters: int = 15) -> str:
    """Build a multi-era Chinese novel corpus with distinct speakers, concept quotes, and noise."""
    chapters: List[str] = []
    for idx in range(1, num_chapters + 1):
        blocks = [
            f"第{idx}章 山风穿巷第{idx}回",
            "PS：求月票，本书每日稳定更新，请大家投票支持。",
            f"第{idx}夜他推开木门，门轴发出干涩的摩擦声。院里的石阶湿滑如一柄长刀的冷背，踩上去微微发沉。",
            f"他压低帽檐。转身。拔出短刀。半步前跨。第{idx}步踩稳。",
            f"他想起自己成为“守夜人”之后走过的第{idx}条暗巷，心想此事未尝没有转机，却也颇为棘手。",
            "夜风掠过瓦檐，像一只无形的手掀开帐角，露出半截残碑。他蹲下身，指尖抹去碑面上的浮灰。",
            f'沈砚道："第{idx}处暗记还在，我早就说过，我不会让那帮人轻易带走《九霄寒剑诀》。"',
            f'顾清问道："难道我昨晚看错了？第{idx}巷口明明有马蹄声，我怎么能放心。"',
            f'“第{idx}号货栈的灯熄了。”',
            '“什么时候熄的？”',
            '“半刻钟前。没人出来。”',
            f"他没有接话，只是把《青石镇志》塞进怀里，抬眼望向屋脊。屋脊上的黑影宛若蹲伏的寒鸦，一动不动。",
            f"第{idx}盏火折子亮了一瞬——灯油早已被人换成了冷水，芯子发出嘶的一声便灭了。",
            f'沈砚冷笑道："先看清楚锁眼再动手，别把第{idx}道门栓弄断了。"',
            f'顾清摇头道："先看清楚再说吧，第{idx}座库房的机关可比外头复杂得多。"',
            f"第{idx}回他没有再解释，反手扣住窗框，借力翻上墙头。瓦片在脚下碎裂，掉进积水里溅起一圈浑浊的波纹。",
            f"远处的更鼓敲了三下，寒风吹过第{idx}条长街，把最后一点马蹄余响卷进暗巷深处。",
            "本章完",
        ]
        body = "\n".join(blocks + blocks[2:-1])
        chapters.append(body)
    return "\n\n".join(chapters)


def build_in_memory_survey(
    author_name: str = AUTHOR_NAME,
    work_title: str = WORK_TITLE,
    num_chapters: int = 15,
    budget_chars: int = 150000,
) -> Dict[str, Any]:
    """Run the Phase 1 v13.0 survey pipeline in memory for unit tests."""
    raw = generate_synthetic_novel(num_chapters=num_chapters)
    clean_text, noise_ratio, noise_stats = filter_noise(raw)
    chapters, is_fallback = build_chapter_index(clean_text)
    plan = create_reading_plan(clean_text, chapters, budget_chars=budget_chars, is_fallback=is_fallback)
    sampled_text = plan["sampled_text"]
    sampled_chapters = plan["sampled_chapters"]

    metrics = analyze_text(sampled_text, chapters_meta=sampled_chapters, pre_cleaned=True)
    metrics["text_summary"]["noise_ratio"] = noise_ratio
    metrics["text_summary"]["noise_ratio_pct"] = noise_stats["noise_ratio_pct"]
    windows = build_reading_windows(sampled_text, sampled_chapters, target_windows=8)

    era_texts: Dict[str, List[str]] = {}
    for ch in sampled_chapters:
        seg = sampled_text[ch["start"] : ch["end"]]
        if seg.strip():
            era_texts.setdefault(ch["era"], []).append(seg)

    era_window_metrics = []
    for era_lbl in list(ERA_ORDER) + [e for e in era_texts if e not in ERA_ORDER]:
        if era_lbl not in era_texts:
            continue
        em = analyze_text("\n".join(era_texts[era_lbl]), pre_cleaned=True)
        em["era"] = era_lbl
        era_window_metrics.append(em)

    regular_slices = build_regular_metric_slices(sampled_text)
    regular_metrics = [analyze_text(seg, pre_cleaned=True) for seg in regular_slices]

    cross_era = build_cross_era_matrix(era_window_metrics)
    natural_bands = derive_natural_bands(regular_metrics)
    stylometry_fp = build_author_stylometry_fingerprint(sampled_text, regular_slices)
    slop_baseline = build_slop_baseline(sampled_text)
    structural_skeletons = extract_structural_skeletons(sampled_text, sampled_chapters)
    dlg_eco = metrics.get("dialogue_ecology") or {}
    speakers = dlg_eco.get("high_confidence_speakers") or []
    watchlist = extract_watchlist(
        sampled_text,
        speakers,
        author_name,
        work_title,
        quoted_term_counts=dlg_eco.get("quoted_term_counts"),
    )

    era_spans = [
        {
            "start": c["start"],
            "end": c["end"],
            "era": c["era"],
            "era_id": c["era_id"],
            "chapter_id": c["chapter_id"],
            "chapter_idx": c["chapter_idx"],
        }
        for c in sampled_chapters
    ]
    windows_by_id = {w["window_id"]: w for w in windows}
    survey = {
        "survey_schema_version": SURVEY_SCHEMA_VERSION,
        "skill_version": VERSION,
        "meta": {
            "work_id": compute_work_id(author_name, work_title),
            "author_name": author_name,
            "work_title": work_title,
            "encoding": "utf-8",
            "total_chapters": len(chapters),
        },
        "sampling": {
            "sample_range_desc": plan["sample_range_desc"],
            "coverage_pct": plan["coverage_pct"],
            "era_count": plan["era_count"],
            "era_ranges": plan["era_ranges"],
            "is_fallback": is_fallback,
        },
        "era_spans": era_spans,
        "sampled_chapters": sampled_chapters,
        "windows": windows,
        "metrics": metrics,
        "cross_era": cross_era,
        "natural_bands": natural_bands,
        "stylometry": stylometry_fp,
        "slop_baseline": slop_baseline,
        "structural_skeletons": structural_skeletons,
        "watchlist": watchlist,
    }
    return {"survey": survey, "windows_by_id": windows_by_id, "sampled_text": sampled_text}


def _find_line_in_window(win: Dict[str, Any], pattern: str) -> str:
    for line in win["text"].splitlines():
        if re.search(pattern, line):
            s = line.strip()
            if 6 <= len(s) <= 80:
                return s
            m = re.search(pattern, s)
            if m:
                start = max(0, m.start() - 10)
                return s[start : start + 45].strip()
    raise AssertionError(f"Pattern {pattern!r} not found in {win['window_id']}")


def make_valid_profile(windows_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Create a 100% compliant, desensitized v13.0 profile anchored across >=3 eras."""
    wids = sorted(windows_by_id.keys())
    w_first = windows_by_id[wids[0]]
    w_mid = windows_by_id[wids[len(wids) // 2]]
    w_last = windows_by_id[wids[-1]]
    reading_cov = [
        {
            "window_id": wid,
            "observation": f"精读 {wid} 窗口确认短句动作推进、无标签对白占比与破折号冷折转写法一致。",
        }
        for wid in wids
    ]

    return {
        "schema_version": "13.0",
        "contract": {
            "positioning": "冷硬战术推进流悬疑动作叙事，依托物理细节与短对白博弈推进剧情",
            "reader_promise": "每场交互必有物理阻滞或局势反转，以动作结果代替空洞情绪总结",
            "narrative_voice": "紧贴核心行动者的第三人称限知视角，叙述者克制抒情形容词，只报动作与感官事实",
            "anti_style": [
                "严禁在近身攻防或险情应对中插入长篇心理独白",
                "严禁滥用省略号与感叹号拖延句尾情绪",
                "严禁连续三段出现无动作落点的纯环境抒情",
            ],
        },
        "prose_texture": {
            "lexical_register": "现代冷硬动作口语为主，混搭极少量书面虚词（如未尝、颇为），动词多取单双音节具体物理词而避免抽象形容词堆砌。",
            "syntactic_habits": "以主谓宾短顺叙句切分物理过程，偶尔以半句破折号直接把意外物证钉在句尾，极少出现四层以上的嵌套定语长句。",
            "narratorial_stance": "零介入冷峻旁观立场，叙述者不替角色总结情绪，也不做全知道德说教，只报感官落点与现场风险。",
            "imagery_palette": "冷硬器物、石阶、铁锁、冷水、残灯与暗巷声响，低饱和触觉与听觉意象主导。",
            "register_axes": {
                "colloquial_vs_literary": {"score": 2, "anchor": "冷硬动作口语底色下偶见少量轻度书面虚词"},
                "concrete_vs_abstract": {"score": 1, "anchor": "通篇以器物、锁眼、石阶与动作落点白描推进"},
                "camera_vs_intrusive": {"score": 1, "anchor": "第三人称贴身镜头旁观，极少插手点评人物心理"},
                "elliptical_vs_elaborate": {"score": 2, "anchor": "高比例无标签短对白与十字短句簇留白推进"},
                "restrained_vs_expressive": {"score": 1, "anchor": "低感叹低省略号，意外转折用破折号冷硬落地"},
            },
        },
        "rhythm_diagnosis": {
            "sentence_cadence": "「中短句基线叠加短句簇脉冲」：全篇句长落在中短区间，常规观察句与连续四句以上的十宇内短句簇交替出现，纯叙述句长未被对白拉歪，保持了干脆利落的物理推进节奏。",
            "paragraph_breathing": "「单句成段定格与紧促换场」：平均段长偏短且极短段占比较高，动作落点与破折号转折经常独立成段，消除大块说明文堆积，在页面上制造持续的纵向推进速度。",
            "dialogue_ecology": "「高比例无标签裸对白与极简标签」：对话占比适中但无标签裸对白比例显著，双人快切轮次省略冗余说话人提示，其余标签高度集中于道与问，确保现场交锋节奏紧凑。",
            "punctuation_valve": "「低感叹克制与破折号突转」：逗号句号比紧凑，感叹号与省略号密度受控，张力主要依靠反问句与破折号引出的反向事实来制造冷落差，避免情绪外泄式喧哗。",
            "narration_and_description": "「纯叙述第三人称稳定限知与强动作外化」：剥离对白后叙述人称高度稳定于第三人称，动作主导句远超心理描写句，心理活动全部转译为肢体微动作与触觉温度。",
            "rhetoric_and_evolution": "「功能化单句白描比喻与全书稳态」：比喻多以冷硬器物或气象单句点染后即刻切回动作，跨期对比显示句段节拍与对白比例在五个时期中保持高度稳定。",
        },
        "style_anchors": [
            {
                "id": "SA1",
                "scene_mode": "daily",
                "title": "冷库夜查与无标签暗账试探",
                "scenario": "两名检修员深夜核对停航货轮冷库封条与值班记录",
                "passage": (
                    "老周拉开铁皮偏门，门轴干涩地响了一声，屋里飘出干草混着机油的潮味。头顶那盏白炽灯垂在半空，灯罩积了半指厚的灰，把光线压成一圈发黄的圆。\n"
                    "他把湿雨衣挂在铁钉上，拿起柜台上的蓝皮账本翻了两页，指尖停在红笔圈出的数字上。\n"
                    "「昨天下午谁进过西仓？」\n"
                    "“陈师傅去修过排水阀。”阿宁站在秤台边擦扳手，头也没抬，“修了不到一刻钟。”\n"
                    "「排水阀在东墙根。」老周把账本合上，纸页拍在木台上发出闷响，「西仓的新铜锁是今早刚换的。」\n"
                    "阿宁擦扳手的手停了半秒，随即把布团塞进裤袋，走到门口顺手拉上了插销。"
                ),
                "self_calibration_note": "先写门轴声、气味与光线死角，中间采用无标签双人快切加动作重锚，末句用拉插销动作收束而不做心理交代。",
            },
            {
                "id": "SA2",
                "scene_mode": "conflict",
                "title": "货架坍塌高压突围",
                "scenario": "冷藏库货架突然断裂时的突发闪避与封门受阻",
                "passage": (
                    "二号冷架顶端的角铁突然发出一声脆裂。\n"
                    "老周抬头。蹬地。反手扯住阿宁的后衣领。\n"
                    "两人刚滚进立柱内侧的窄缝，整排木箱便砸在刚才站过的水泥地上。冻鱼滚了一地，塑料筐劈成几截，碎冰溅到脚踝上生疼。\n"
                    "灰尘还没落定，头顶又晃了一下，半根断掉的铁钩正悬在横梁边缘。\n"
                    "「走东角安全门！」老周咽下嘴里的土腥味，把扳手别回腰间，「别碰左边电箱。」\n"
                    "他反手托住铁门把手往外一撞——门闩早已被积雪冻死在铁环里，掌心震得发麻，整扇门纹丝不动。"
                ),
                "self_calibration_note": "严格执行高压冲突短句簇切分，全程剔除程度副词与内心活动，末尾以破折号引出门闩冻死的冷落差物理结果。",
            },
        ],
        "craft_cards": [
            {
                "id": "C01",
                "name": "及物动词短句簇切分",
                "mechanism": "连续使用三到四句十字以内的单主语动作短句切分突发过程，全用及物动词加具体物件收尾，制造急促打击节拍。",
                "serves_contract": "让读者在险情发生时获得紧迫的镜头推拉感与硬核物理因果体验",
                "trigger": "人物遭遇突发阻碍、近身躲避或强行破局的动作瞬间",
                "protocol": [
                    "删去动作前后的程度副词与内心猜疑句",
                    "连续写出三句以内含单一及物动词加受事的短句",
                    "簇尾必须落在一个可见的物理结果或环境声响上",
                ],
                "failure_mode": {
                    "forbidden_scene": "慢节奏茶室谈判或长线情报复盘",
                    "degradation_cause": "整章连续使用短句簇会退化成单调电报体导致阅读疲惫",
                    "mitigation": "短句簇结束后立即接一段二十字以上的中长观察句拉回呼吸",
                },
                "metric_anchors": ["sentence_cadence.short_sent_ratio", "sentence_cadence.short_burst_ratio"],
                "evidence_refs": [
                    {
                        "window_id": w_first["window_id"],
                        "quote": _find_line_in_window(w_first, r"他压低帽檐。转身。"),
                        "era_id": w_first["era_id"],
                        "note": "开头窗口连续短句切分行动步骤，完全剔除副词修饰。",
                    },
                    {
                        "window_id": w_last["window_id"],
                        "quote": _find_line_in_window(w_last, r"反手扣住窗框"),
                        "era_id": w_last["era_id"],
                        "note": "结尾窗口延续零副词及物动词连缀写法，直接推进位移结果。",
                    },
                ],
                "isomorphic_demo": {
                    "scenario": "暴雨夜货车司机在盘山公路检查熄火引擎",
                    "positive": "老赵扯开引擎盖。探身。拔出油尺。指尖一抹，全是乳白色水沫。远光灯闪了两下，雨刷卡在半空不动了。",
                    "negative": "老赵心里猛地一沉，慌忙紧张地打开了沉重的引擎盖，仔细地看了一眼油尺，惊骇地发现事情恐怕糟透了。",
                    "contrast_note": "正例用四句短句动作链落于水沫与雨刷卡死；反例堆砌副词与心理独白，节奏松散。",
                },
                "transferability": "high",
                "confidence": "high",
            },
            {
                "id": "C02",
                "name": "无标签双人快切对白",
                "mechanism": "在两人试探或核实线索时连续三轮省略说话人标签，仅靠短问短答与单行动作换行重锚发言者。",
                "serves_contract": "维持双人交锋的现场紧迫感与高信息密度推拉",
                "trigger": "双人核对突发情报或密闭空间试探虚实时",
                "protocol": [
                    "首轮对白明确两人位置与起手提问者",
                    "后续二至四轮直接输出独立成行的引号短台词，不加道或说",
                    "转折前插一句物理动作单独成段重锚视角",
                ],
                "failure_mode": {
                    "forbidden_scene": "四人以上同时开口的多方议事场面",
                    "degradation_cause": "超过四轮无标签且无动作提示会导致读者混淆说话人",
                    "mitigation": "每三轮无标签对白必须插入一次物理动作或单字标签锚定",
                },
                "metric_anchors": ["dialogue_ecology.bare_dialogue_ratio"],
                "evidence_refs": [
                    {
                        "window_id": w_first["window_id"],
                        "quote": _find_line_in_window(w_first, r"号货栈的灯熄了"),
                        "era_id": w_first["era_id"],
                        "note": "开篇即使用无标签独立短台词切入状态报告，压缩句外冗余。",
                    },
                    {
                        "window_id": w_mid["window_id"],
                        "quote": _find_line_in_window(w_mid, r"号货栈的灯熄了"),
                        "era_id": w_mid["era_id"],
                        "note": "中段同样沿用裸对白极简陈述，不加任何说话人修饰标签。",
                    },
                ],
                "isomorphic_demo": {
                    "scenario": "图书馆闭馆前两名管理员核对遗失古籍编号",
                    "positive": "陈姐把借阅卡拍在台面上。「三排架少了两本。」“上午还有人还过。”「登记簿是空的。」阿宁推了推眼镜，伸手拉开最底层的铁抽屉。“钥匙不在我这儿。”",
                    "negative": "陈姐皱着眉头不悦地问：“三排架怎么少了两本？”阿宁连忙解释道：“上午明明还有人还过呀。”陈姐冷声驳斥道：“可是登记簿上明明是空的！”",
                    "contrast_note": "正例省略中间三轮标签并用开抽屉动作重锚；反例连用装饰标签拖慢交互。",
                },
                "transferability": "high",
                "confidence": "high",
            },
            {
                "id": "C03",
                "name": "破折号冷事实突转收束",
                "mechanism": "前半句给出常规预期或勘验动作，以破折号直接接入反常物理事实并用句号冷硬落地。",
                "serves_contract": "以克制的冷落差制造悬念余味，代替廉价情绪感叹",
                "trigger": "勘验物证、开启容器或场景收尾反转判断时",
                "protocol": [
                    "前半句白描人物执行的常规验证动作",
                    "插入一个破折号引出与预期完全相反的物证细节",
                    "句末一律落句号或短问号，禁止接感叹号",
                ],
                "failure_mode": {
                    "forbidden_scene": "纯规则说明或连续解释背景设定的段落",
                    "degradation_cause": "高频重复破折号反转会让读者摸透结构套路而失效",
                    "mitigation": "控制在每千字一至两次关键节点，其余转折用句号切换",
                },
                "metric_anchors": ["punctuation_valve.dash", "punctuation_valve.exclamation"],
                "evidence_refs": [
                    {
                        "window_id": w_mid["window_id"],
                        "quote": _find_line_in_window(w_mid, r"盏火折子亮了一瞬"),
                        "era_id": w_mid["era_id"],
                        "note": "用破折号将点亮预期直接折转为冷水物证，句末冷收。",
                    },
                    {
                        "window_id": w_last["window_id"],
                        "quote": _find_line_in_window(w_last, r"远处的更鼓敲了三下"),
                        "era_id": w_last["era_id"],
                        "note": "尾期场景末句以具体声响消散收束，不使用感叹号抒情。",
                    },
                ],
                "isomorphic_demo": {
                    "scenario": "化验员深夜核对冷库密封样本盒封条",
                    "positive": "周工揭开铝盖，照例把探针伸进内槽——里面躺着的根本不是冻样，而是一团湿透的旧纱布。",
                    "negative": "周工揭开铝盖把探针伸进内槽，却大吃一惊地发现里面竟然是一团湿透的旧纱布！天哪，样本去哪儿了……",
                    "contrast_note": "正例靠破折号切出旧纱布事实即止；反例用感叹号与省略号追问，泄掉冷峻感。",
                },
                "transferability": "high",
                "confidence": "high",
            },
            {
                "id": "C04",
                "name": "单句冷硬器物比喻与语域克制",
                "mechanism": "在动作叙述间隙用单句把触觉或视觉压力比喻为冷硬器物，搭配低修饰口语词格，不拆出独立抒情段。",
                "serves_contract": "在不拖慢叙事呼吸的前提下增强环境压迫质感",
                "trigger": "人物踏入高风险空间或观察敌对潜伏对象时",
                "protocol": [
                    "锚定一个当前正在承受的物理触觉或视野对象",
                    "用如或宛若映射到冷硬器物，单句控制在二十字内",
                    "下一句立刻切回人物蹲伏、移动或戒备动作",
                ],
                "failure_mode": {
                    "forbidden_scene": "高速贴身搏杀的连续交换招式阶段",
                    "degradation_cause": "同一场景连用多个比喻会使行文滑向散文化拖沓",
                    "mitigation": "相邻两段内只用一次显式比喻且立刻接动作句",
                },
                "metric_anchors": [
                    "explicit_rhetoric.metaphor_density",
                    "prose_texture_signals.literary_particle_density",
                ],
                "evidence_refs": [
                    {
                        "window_id": w_first["window_id"],
                        "quote": _find_line_in_window(w_first, r"院里的石阶湿滑如一柄长刀"),
                        "era_id": w_first["era_id"],
                        "note": "以长刀冷背喻指湿滑石阶，立刻接踩踏体感并转入行动。",
                    },
                    {
                        "window_id": w_last["window_id"],
                        "quote": _find_line_in_window(w_last, r"心想此事未尝没有转机"),
                        "era_id": w_last["era_id"],
                        "note": "尾期仅在窄缝间隙点缀轻量书面虚词后迅速切回现场观察。",
                    },
                ],
                "isomorphic_demo": {
                    "scenario": "巡逻队员手电扫过废弃锅炉房积水地面",
                    "positive": "强光扫过铁梯，锈蚀的扶手宛若一条冻僵的铁蛇横在半空。小陆收紧肩带，顺着干墙根侧身摸了过去。",
                    "negative": "强光扫过铁梯，锈蚀的扶手宛若冻僵的铁蛇，又好像某种被遗忘的远古巨兽骨架，散发着令人不安的沧桑气息。",
                    "contrast_note": "正例单句定格后立即衔接摸进动作；反例连续叠喻并落入抽象感想。",
                },
                "transferability": "mid",
                "confidence": "high",
            },
        ],
        "narrative_mind": {
            "attention_order": "主角进入场景首先确认物理门锁、地面湿滑度与视线死角，其次才锁定人物与器物位置。",
            "info_control": "核心线索通过暗记、封条异常与半截对白分批抛出，从不借旁白一次讲透前因后果。",
            "conflict_escalation": "压力由环境异常试探逐步升级至物证被毁与物理退路受阻，迫使人物当场行动破局。",
            "cost_management": "每次勘验或突围都伴随灯油失效、瓦片碎裂或暴露行踪的现实消耗，不存在无代价过关。",
            "closure": "场景末句常落于声音消散或物理动作定格，保留未解答的空间风险而不作抒情感慨。",
            "long_arc": f"从 [{w_first['window_id']}] 开篇暗记试探到 [{w_mid['window_id']}] 中段对峙，再到 [{w_last['window_id']}] 屋脊撤离，全篇句段与裸对白机制保持连贯推进。",
            "adaptation_boundary": "适合冷硬悬疑、战术武侠、生存探案题材；不适合大段心理抒情与慢节奏日常治愈。",
        },
        "scene_grammar": {
            "daily": {
                "rhythm_shift": "句长放宽至 18–24 字中短句，减少短句簇连发",
                "dialogue_shift": "使用常规标签，对话占比控制在 25% 左右",
                "focus": "空间物证与环境细节交代",
                "avoid": "无缘由的短句电报体制造假紧张",
            },
            "dialogue": {
                "rhythm_shift": "短句与单句换行占比提高，减少大段叙述夹杂",
                "dialogue_shift": "提高无标签裸对白比例，仅在切换处补极简动作",
                "focus": "言外试探与动作重锚",
                "avoid": "禁止使用装饰性情绪标签修饰对白",
            },
            "conflict": {
                "rhythm_shift": "全面启用 10 字以内短句簇，单句成段推进",
                "dialogue_shift": "台词压到 10 字内短喝，标签极简",
                "focus": "及物动词链与不可逆物理结果",
                "avoid": "禁止插入心理独白或回忆闪回",
            },
            "emotion": {
                "rhythm_shift": "中句观察配合极短定格句形成呼吸差",
                "dialogue_shift": "用半截未尽台词和停顿动作替代直白倾诉",
                "focus": "手部细微动作与冷热感官细节",
                "avoid": "禁止连用感叹号与省略号抒情",
            },
        },
        "voiceprint_rules": [
            {
                "archetype": "果决主视角",
                "tone_rule": "陈述型主导，平均台词短促精炼，下判断多用短祈使句",
                "tag_and_opener_rule": "常用道或冷声标签，起句多用先看或直接点明位置",
                "taboo": "不说废话解释动机，不连用叹词感叹",
            },
            {
                "archetype": "多疑协作者",
                "tone_rule": "疑问型为主，台词略长且多以反问核实边界条件",
                "tag_and_opener_rule": "常用问道与摇头标签，起句偏重难道或先看清楚",
                "taboo": "不轻易做出空洞保证，不脱离现场细节空谈",
            },
        ],
        "desensitization_map": {
            "沈砚": "果决主视角",
            "顾清": "多疑协作者",
            "九霄寒剑诀": "核心典籍",
            "青石镇志": "地方旧档",
            "守夜人": "特殊巡检称谓",
        },
        "reading_coverage": reading_cov,
    }


def make_matching_trial_text() -> str:
    """Create a 3-scene >=800-char-each trial text matching the corpus cadence."""
    scene1_unit = (
        "老周推开冷库铁门，门封条边缘翘起半寸，院外的石阶湿滑如一柄冷铁板，踩上去微微发沉。\n"
        "他压低帽檐。转身。拔出测温针。半步前跨。\n"
        "冷风从排风管口漏下来，吹得塑料帘扑簌作响，露出半截冻裂的铜管。\n"
        "他蹲下身，指尖擦掉表盘上的白霜，冰凉的铁壳透出沉重寒意。\n"
        '老周道："三号冷柜的温度不对，我早就说过，不会让冻样出事。"\n'
        '阿宁问道："难道夜班巡检没记进台账？我怎么能把记录交出去？"\n'
        '“台账本不在值班室。”\n'
        '“什么时候不见的？”\n'
        '“换班前。门锁没撬。”\n'
        '老周冷笑道："先看清楚锁眼再动手，别把配电箱的插销弄断。"\n'
        '阿宁摇头道："先看清楚再说吧，里面的线头比外头复杂得多。"\n'
        "他没有再答话，把铜钥匙塞回裤袋，抬眼望向顶棚横梁。铁架上的阴影犹如蹲伏的乌鸦，一动不动。\n"
        "应急灯亮了一瞬——主电源早已被人切成了备用档，灯管发出嘶的一声便灭了。\n"
        "远处的货场传来两声沉闷的铁门撞击声，冷雾贴着地砖缓缓漫进门缝。\n"
    )
    scene1 = "# 场景1：日常勘验\n" + (scene1_unit * 3)

    scene2_unit = (
        "值班室的灯泡晃了两下，桌上的茶杯已经凉透。老周把手电筒横放在登记簿中间，水面晃动得像一面碎镜子。\n"
        "墙壁上的水渍蜿蜒下来，如同一条褪色的旧伤疤贴在灰墙表面。\n"
        '老周道："钥匙一直在你口袋里，今天下午没有别人进过偏门。"\n'
        '“上午我去过二楼仓库。”\n'
        '“二楼不用三号铜匙。”\n'
        '“那只是顺路送货。”\n'
        '阿宁问道："难道门卫老孙没看见我回来？他明明一直坐在岗亭里！"\n'
        '老周沉声道："先看清楚监控时间轴，老孙十一点半就去偏房睡了。"\n'
        '阿宁笑道："先看清楚也没用，走廊监控上周就已经彻底坏掉了。"\n'
        "他抬眼看住对方的肩线，没有再继续往下追问。灯影落在墙皮上，宛若半张撕开的旧图纸，边角微卷。\n"
        "门外忽然传来铁桶滚落的闷响，紧接着金属挡板撞在水泥柱上发出刺耳回声，两人同时停住动作。\n"
        "走廊尽头的穿堂风卷着湿气扑面而来，桌角的几张单据被吹得哗啦翻动。\n"
    )
    scene2 = "# 场景2：对白交锋\n" + (scene2_unit * 3)

    scene3_unit = (
        "货架顶端的铁箱晃了一瞬。老周推开木椅。侧身。扑向墙角。\n"
        "半箱冻肉砸在刚才站过的水泥地上，塑料筐啪地裂成两半，油污顺着地漏斜坡迅速淌向门外。\n"
        "他借着铁架反蹬一步，抓起防滑绳绕过横梁，绳索绷紧得如同一根拉满的钢弦，掌心勒出红印。\n"
        "冷气管道在头顶发出低沉的嗡鸣，宛若一头蛰伏的巨兽贴着铁皮喘息。\n"
        '老周喝道："堵住东侧楼梯口，别让那个穿雨衣的家伙溜掉！"\n'
        '阿宁问道："要不要通知保安室拉下所有卷帘门，拦住货场？"\n'
        '“来不及了。”\n'
        '“那怎么办？”\n'
        '“先锁东门。”\n'
        '老周说道："先看住配电箱总闸，别让他把照明电线全部剪断。"\n'
        '阿宁答道："我已经挡住楼梯拐角了，他绝对冲不过来！"\n'
        "他冲出通道，一把拉下总闸铁柄。巷口的积水映着微弱灯影，像一面破损的铜镜晃个不停。\n"
        "卷帘门轰隆降落，卡在离地半尺的砖块上——门外空空荡荡，只有一辆熄火的平板车斜停在雨帘里。\n"
    )
    scene3 = "# 场景3：冲突拦截\n" + (scene3_unit * 3)

    return f"{scene1}\n---\n{scene2}\n---\n{scene3}"


def make_unstyled_baseline_trial() -> str:
    """Create a generic verbose AI-prose baseline trial (slow long sentences, zero short-burst rhythm)."""
    para1 = (
        "夜色已经悄然笼罩了整座港口仓库的每一个角落，老周站在那扇沉重而潮湿的冷库铁门前面，"
        "默默地凝视着门框边缘已经略微翘起的那一小段红色封条，心中不禁涌起了一股难以言喻的不安与疑惑，总觉得今晚的值班恐怕不会像往常那样顺利平静。"
        "他轻轻地叹了一口气，随即缓缓地伸出右手拉开了那扇在寒风中吱呀作响的铁门，迎面吹来的刺骨冷风让他下意识地裹紧了身上那件略显单薄的工作服，心想这究竟是怎么一回事呢。"
        "站在旁边的阿宁也显得格外紧张，犹豫了许久才低声安慰他说也许只是普通的设备老化故障而已，没必要过分担心，总而言之大家还是先检查一下温控记录再作打算吧。"
    )
    para2 = (
        "值班室里面明亮却略显惨白的灯光静静地照在宽大的木制办公桌上，两人面对面地坐了下来，各自心中都在仔细地盘算着下午发生过的每一处微不足道的细节与可疑之处。"
        "老周沉思了片刻，觉得事情的真相绝对不可能像表面上看起来那么简单，于是耐心地开口向阿宁解释了今天下午二楼仓库偏门钥匙交接过程中的种种漏洞与反常之处。"
        "阿宁听完之后同样露出了十分困惑与惊讶的神色，连连点头表示自己当时只是顺路去帮货场清点了几箱刚卸下来的冷冻海鲜，实在想不通为什么门卫老孙竟然没有在登记簿上留下任何记录。"
    )
    para3 = (
        "就在两人反复推敲这些线索而始终找不到确切答案的时候，隔壁货架顶端突然传出了一阵令人心惊胆战的金属断裂声响，紧接着沉重的货箱轰然倾倒了下来。"
        "老周大吃一惊，连忙抓起手边的防滑工具绳向通道外面快速跑去，同时在心里暗暗祈祷千万不要让那个穿雨衣的可疑身影趁乱逃出港口大门之外。"
        "当他气喘吁吁地赶到东侧卷帘门前面的时候，却只能遗憾地看着茫茫雨夜之中逐渐远去的车灯轮廓，不由得深深感到一阵挫败与无力。"
    )
    return (
        f"# 场景1：日常勘验\n{para1}\n{para1}\n---\n"
        f"# 场景2：对白交锋\n{para2}\n{para2}\n---\n"
        f"# 场景3：冲突拦截\n{para3}\n{para3}"
    )


def make_heavy_slop_trial() -> str:
    """Create a synthetic trial loaded with Chinese fiction AI-slop templates."""
    slop_block1 = (
        "老周嘴角勾起一抹冷笑，眼中闪过一丝不易察觉的寒芒，空气仿佛凝固在这一刻。\n"
        "他深吸一口气，喉结微微滚动，指节泛白地握紧手里的钥匙，大吃一惊地看着门锁。\n"
        "不是他不愿意相信对方，而是眼前的证据太清晰；与其说这是一场失窃，不如说这是一场蓄谋。\n"
        "总而言之，值得注意的是，在这一刻一切都不同了，命运的齿轮开始缓缓转动。\n"
    )
    slop_block2 = (
        "阿宁眉头微蹙，眼底闪过一丝莫名的不安与疑惑，轻轻叹了一口气。\n"
        "唇角微扬的瞬间，呼吸微微一滞，心头猛地一震，仿佛时间仿佛静止一般。\n"
        "总而言之，我们可以看到这不仅仅是一场简单的盘点，而是注定不会平静的序幕。\n"
    )
    return (
        f"# 场景1：日常勘验\n{slop_block1 * 4}\n---\n"
        f"# 场景2：对白交锋\n{slop_block2 * 5}"
    )
