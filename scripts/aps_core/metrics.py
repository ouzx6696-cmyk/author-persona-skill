# -*- coding: utf-8 -*-
"""High-SNR 7-dimension quantitative style analyzer, cross-era matrix, and natural bands."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .dialogue import DialogueAnalyzer, strip_dialogues
from .io_corpus import filter_noise, mask_chapter_headings, split_sentences, strip_chapter_headings
from .rhetoric import count_parallelisms, count_rhetorical_questions, count_similes

_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_CLAUSE_SPLIT_RE = re.compile(r"[，；、,;]")
_FOUR_CHAR_RUN_RE = re.compile(r"(?<![\u4e00-\u9fa5])[\u4e00-\u9fa5]{4}(?![\u4e00-\u9fa5])")
_LITERARY_PARTICLE_RE = re.compile(
    r"(?:颇为|倒也|便即|竟是|岂料|旋即|然则|乃至|不觉|良久|须臾|罢了|而已|未尝|何妨|大抵|端地|却也|亦是|无非)"
)
_COLLOQUIAL_PARTICLE_RE = re.compile(
    r"(?:咋|啥|嘛|呗|咧|咱|玩意|家伙|居然|简直|好家伙|扯淡|得了吧|磨蹭|瞎说|嘀咕|折腾|甭管|估摸)"
)
_MODAL_ENDING_RE = re.compile(r"[呢吧啊呀嘛罢耳矣][。！？!?]?$")

_CONTENT_FUNC_CHARS = set("的了吗是在有和就个也这那都很到上过得着不为他她它说我你它们之其把被向从对于")
_CONTENT_STOPWORDS = frozenset({
    "一个", "什么", "自己", "没有", "这个", "那个", "知道", "现在", "起来", "下来",
    "出来", "时候", "已经", "不是", "就是", "还是", "一下", "一声", "有些", "一点",
    "这么", "那么", "怎么", "如果", "因为", "但是", "不过", "可以", "不能", "不会",
    "东西", "地方", "问题", "事情", "样子", "声音", "目光", "身体", "脸上", "心中",
})

_SCENE_CUE_PATTERNS = (
    re.compile(r"(?:次日|数日后|数月后|翌日|清晨|深夜|午后|傍晚|与此同时|同一时间|另一边|转眼间|不知不觉|时光飞逝)"),
    re.compile(r"(?:回到|来到|走进|离开|跨入|步入|行至|遁入|出现在)"),
)

_ACTION_VERBS = (
    "走", "跑", "跳", "冲", "杀", "斩", "拔", "握", "拍", "击", "退", "进", "闪", "跨",
    "劈", "砸", "刺", "踏", "抓", "挥", "甩", "跃", "撕", "咬", "探", "震", "掠", "飞",
    "拿", "放", "站", "坐", "推", "拉", "拖", "抱", "跪", "爬", "举", "压", "踢", "挡",
    "点头", "摇头", "转身", "回头", "伸手", "抬头", "低头", "起身",
)

_MENTAL_VERBS = (
    "想", "思索", "暗想", "心想", "暗道", "回忆", "琢磨", "沉思", "惊疑", "犹疑", "盘算",
    "察觉", "感受", "领会", "明白", "恍然", "不解", "暗忖", "料定", "震惊", "骇然",
    "觉得", "认为", "猜到", "疑惑", "迟疑", "犹豫", "心念", "暗自", "寻思",
)

_ENV_WORDS = (
    "风", "雨", "雷", "云", "雾", "光", "影", "山", "水", "林", "石", "树", "月", "日",
    "星", "夜", "殿", "阁", "峰", "海", "江", "河", "天", "大地", "泥地", "雪地", "寒", "热", "冷", "暖",
)

_SENSORY_WORDS = (
    # 光影与色彩（冷硬 + 温润/日常）
    "漆黑", "猩红", "苍白", "幽蓝", "赤红", "银白", "暖黄", "微光", "柔光", "斑驳", "泛黄", "澄澈", "昏黄", "透亮",
    # 听觉
    "刺耳", "低鸣", "沙哑", "嗡鸣", "清脆", "沉闷", "轰鸣", "沙沙", "噼啪", "细碎", "悠长", "喧闹", "寂静",
    # 触觉与温度
    "冰凉", "炽热", "滚烫", "阴冷", "微凉", "温热", "潮湿", "湿滑", "干涩", "酥麻", "微颤", "松软", "粗糙", "坚硬", "粘稠",
    # 嗅觉与味觉
    "血腥", "苦涩", "甘甜", "腥甜", "焦糊", "刺鼻", "清香", "清冽", "咸湿", "醇厚", "呛人", "铁锈", "微酸", "油腻",
)

_ACTION_RE = re.compile("|".join(sorted((re.escape(w) for w in _ACTION_VERBS), key=len, reverse=True)))
_MENTAL_RE = re.compile("|".join(sorted((re.escape(w) for w in _MENTAL_VERBS), key=len, reverse=True)))
_ENV_RE = re.compile("|".join(sorted((re.escape(w) for w in _ENV_WORDS), key=len, reverse=True)))
_SENSORY_RE = re.compile("|".join(sorted((re.escape(w) for w in _SENSORY_WORDS), key=len, reverse=True)))
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fa5]{2,}")

_SENT_BRACKETS: Tuple[Tuple[Optional[float], str], ...] = (
    (18.0, "极短 (高频快节奏/碎片推进)"),
    (25.0 + 1e-9, "中短 (清晰利落/动势平稳)"),
    (35.0 + 1e-9, "中长 (稳健叙事/适度铺陈)"),
    (None, "长句 (绵密复杂/深度描摹)"),
)

MATRIX_DIMENSIONS: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("平均句长", ("sentence_cadence", "avg_sent_len"), "字"),
    ("短句率", ("sentence_cadence", "short_sent_ratio_pct"), "%"),
    ("平均段长", ("paragraph_breathing", "avg_para_len"), "字"),
    ("对话占比", ("dialogue_ecology", "dialogue_ratio_pct"), "%"),
    ("无标签对白率", ("dialogue_ecology", "bare_dialogue_ratio_pct"), "%"),
    ("比喻密度", ("explicit_rhetoric", "metaphor_density"), "/千字"),
)

CALIBRATION_METRIC_PATHS: Dict[str, Tuple[str, ...]] = {
    "avg_sent_len": ("sentence_cadence", "avg_sent_len"),
    "short_sent_ratio": ("sentence_cadence", "short_sent_ratio"),
    "avg_para_len": ("paragraph_breathing", "avg_para_len"),
    "dialogue_ratio": ("dialogue_ecology", "dialogue_ratio"),
    "bare_dialogue_ratio": ("dialogue_ecology", "bare_dialogue_ratio"),
    "metaphor_density": ("explicit_rhetoric", "metaphor_density"),
}

VALID_METRIC_PREFIXES = frozenset({
    "text_summary",
    "sentence_cadence",
    "paragraph_breathing",
    "dialogue_ecology",
    "punctuation_valve",
    "narration_and_description",
    "explicit_rhetoric",
    "prose_texture_signals",
    "cross_era",
})

_STABLE_CV = 0.10
_DIRECTIONALITY_MIN = 0.50


def sent_len_bracket(avg_sent_len: Optional[float]) -> str:
    if avg_sent_len is None:
        return "无数据"
    for ceiling, label in _SENT_BRACKETS:
        if ceiling is None or avg_sent_len < ceiling:
            return label
    return "无数据"


def _percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def median_mad_band(values: List[float], k: float = 3.0) -> Dict[str, float]:
    """Robust tolerance band: median ± k * MAD."""
    if not values:
        return {"median": 0.0, "mad": 0.0, "lo": 0.0, "hi": 0.0}
    s = sorted(float(v) for v in values)
    n = len(s)
    med = s[n // 2] if n % 2 == 1 else (s[n // 2 - 1] + s[n // 2]) / 2.0
    devs = sorted(abs(v - med) for v in s)
    mad = devs[n // 2] if n % 2 == 1 else (devs[n // 2 - 1] + devs[n // 2]) / 2.0
    if mad == 0:
        mad = abs(med) * 0.05 or 0.5
    return {
        "median": round(med, 4),
        "mad": round(mad, 4),
        "lo": round(max(0.0, med - k * mad), 4),
        "hi": round(med + k * mad, 4),
    }


def _short_burst_ratio(sentence_lens: List[int], max_len: int = 12, min_run: int = 3) -> float:
    """Share of sentences participating in runs of >=3 consecutive short sentences."""
    if not sentence_lens:
        return 0.0
    burst_count = 0
    run_len = 0
    for slen in sentence_lens:
        if slen <= max_len:
            run_len += 1
        else:
            if run_len >= min_run:
                burst_count += run_len
            run_len = 0
    if run_len >= min_run:
        burst_count += run_len
    return round(burst_count / len(sentence_lens), 4)


def _split_sentences(text: str) -> List[str]:
    return split_sentences(text)


def _extract_content_clusters(
    clean_text: str,
    dialogue_data: Dict[str, Any],
    total_chars: int,
    limit: int = 10,
) -> Dict[str, int]:
    """Overlap-suppressed top 2-3 char CJK motif words (excluding stopwords and speaker names)."""
    if not clean_text or total_chars < 40:
        return {}
    speaker_names = {
        str(sp.get("name", "")).strip()
        for sp in (dialogue_data.get("high_confidence_speakers") or [])
        if str(sp.get("name", "")).strip()
    } | {
        str(n).strip()
        for n in (dialogue_data.get("low_confidence_candidates") or [])
        if str(n).strip()
    }
    speaker_names = {n for n in speaker_names if len(n) >= 2}

    def _is_name(w: str) -> bool:
        return any(name in w or w in name for name in speaker_names)

    word_freq: Counter[str] = Counter()
    for run_m in _CJK_RUN_RE.finditer(clean_text):
        run = run_m.group(0)
        rlen = len(run)
        for n in (2, 3):
            if rlen >= n:
                for idx in range(rlen - n + 1):
                    word_freq[run[idx : idx + n]] += 1
    min_freq = max(3, total_chars // 4000)
    covered = bytearray(len(clean_text))
    clusters: Dict[str, int] = {}
    for word, freq in sorted(word_freq.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[:400]:
        if freq < min_freq or len(clusters) >= limit:
            break
        if word in _CONTENT_STOPWORDS or any(c in _CONTENT_FUNC_CHARS for c in word):
            continue
        if _is_name(word):
            continue
        positions = [m.start() for m in re.finditer(re.escape(word), clean_text)]
        if positions and (sum(covered[p] for p in positions) / len(positions)) > 0.7:
            continue
        for pos in positions:
            covered[pos : pos + len(word)] = b"\x01" * len(word)
        clusters[word] = freq
    return clusters


def analyze_text(
    raw_text: str,
    chapters_meta: Optional[List[Dict[str, Any]]] = None,
    pre_cleaned: bool = False,
) -> Dict[str, Any]:
    """Compute the 7 high-SNR quantitative dimensions on novel prose (headings stripped)."""
    if pre_cleaned:
        raw_clean = raw_text
        noise_stats = {"noise_ratio": 0.0, "noise_ratio_pct": "0.00%"}
    else:
        raw_clean, _nr, noise_stats = filter_noise(raw_text)

    eff_chapters = chapters_meta
    if eff_chapters is None:
        starts = [
            m.start()
            for m in re.finditer(
                r"^\s*(?:第[0-9零〇一二两三四五六七八九十百千万]+[章节回卷折篇]|序章|楔子|尾声|终章)",
                raw_clean,
                re.MULTILINE,
            )
        ]
        if len(starts) >= 2:
            eff_chapters = [
                {"start": starts[i], "end": starts[i + 1] if i + 1 < len(starts) else len(raw_clean)}
                for i in range(len(starts))
            ]

    # Run dialogue extraction on heading-masked text so chapters_meta offsets
    # stay aligned while quoted chapter titles cannot pollute dialogue stats.
    dialogue_data = DialogueAnalyzer().extract_dialogues(mask_chapter_headings(raw_clean), eff_chapters)
    clean_text = strip_chapter_headings(raw_clean)

    total_chars = len(clean_text)
    if total_chars == 0:
        return _empty_metrics(noise_stats)

    dialogue_ratio = dialogue_data["dialogue_chars"] / total_chars
    dialogue_data["dialogue_ratio"] = round(dialogue_ratio, 4)
    dialogue_data["dialogue_ratio_pct"] = f"{dialogue_ratio * 100:.2f}%"

    # 1. Separate pure narration from dialogue spans
    narration_text = strip_dialogues(clean_text)
    narration_chars = len(re.sub(r"\s+", "", narration_text))
    total_han_chars = len(_HAN_RE.findall(clean_text))
    narr_han_chars = len(_HAN_RE.findall(narration_text))
    dlg_han_chars = max(0, total_han_chars - narr_han_chars)
    pure_han_dlg_ratio = round(dlg_han_chars / max(total_han_chars, 1), 4)
    dialogue_data["pure_han_dialogue_ratio"] = pure_han_dlg_ratio
    dialogue_data["pure_han_dialogue_ratio_pct"] = f"{pure_han_dlg_ratio * 100:.2f}%"

    # 2. Sentence cadence (all vs pure narration)
    all_sentences = _split_sentences(clean_text)
    n_sent = max(len(all_sentences), 1)
    sent_lens = [len(s) for s in all_sentences]
    sorted_lens = sorted(float(x) for x in sent_lens)
    avg_sent_len = round(sum(sent_lens) / n_sent, 1)
    median_sent_len = round(_percentile(sorted_lens, 0.5), 1)
    p10_sent_len = round(_percentile(sorted_lens, 0.1), 1)
    p90_sent_len = round(_percentile(sorted_lens, 0.9), 1)
    iqr_sent_len = round(_percentile(sorted_lens, 0.75) - _percentile(sorted_lens, 0.25), 1)
    short_sent_ratio = round(sum(1 for x in sent_lens if x <= 10) / n_sent, 4)
    long_sent_ratio = round(sum(1 for x in sent_lens if x >= 50) / n_sent, 4)
    burst_ratio = _short_burst_ratio(sent_lens)

    narr_sentences = _split_sentences(narration_text)
    n_narr_sent = max(len(narr_sentences), 1)
    narr_lens = [len(s) for s in narr_sentences]
    sorted_narr = sorted(float(x) for x in narr_lens)
    narr_avg = round(sum(narr_lens) / n_narr_sent, 1) if narr_lens else 0.0
    narr_med = round(_percentile(sorted_narr, 0.5), 1) if narr_lens else 0.0
    narr_short_ratio = round(sum(1 for x in narr_lens if x <= 10) / n_narr_sent, 4) if narr_lens else 0.0

    # 3. Paragraph breathing
    paragraphs = [p.strip() for p in clean_text.splitlines() if p.strip()]
    n_para = max(len(paragraphs), 1)
    para_lens = [len(p) for p in paragraphs]
    sorted_para = sorted(float(x) for x in para_lens)
    avg_para_len = round(sum(para_lens) / n_para, 1)
    median_para_len = round(_percentile(sorted_para, 0.5), 1)
    short_para_ratio = round(sum(1 for x in para_lens if x <= 10) / n_para, 4)
    long_para_ratio = round(sum(1 for x in para_lens if x >= 150) / n_para, 4)

    scene_cues = sum(len(pat.findall(clean_text)) for pat in _SCENE_CUE_PATTERNS)
    k_factor = 1000.0 / max(total_chars, 1)
    scene_switch_density = round(scene_cues * k_factor, 2)

    # 4. Punctuation valve (per 1000 chars; multi-char ellipsis/dash counted per occurrence)
    punc_counts = {
        "comma": len(re.findall(r"[，,]", clean_text)),
        "period": len(re.findall(r"。", clean_text)),
        "exclamation": len(re.findall(r"[！!]", clean_text)),
        "question": len(re.findall(r"[？?]", clean_text)),
        "ellipsis": len(re.findall(r"…+|\.{3,}", clean_text)),
        "colon": len(re.findall(r"[：:]", clean_text)),
        "dash": len(re.findall(r"—+|--+", clean_text)),
    }
    punc_density = {k: round(v * k_factor, 2) for k, v in punc_counts.items()}
    comma_period_ratio = round(punc_counts["comma"] / max(punc_counts["period"], 1), 2)
    emotion_punc_count = punc_counts["exclamation"] + punc_counts["question"]
    emotion_punc_density = round(emotion_punc_count * k_factor, 2)
    emotion_to_period_ratio = round(emotion_punc_count / max(punc_counts["period"], 1), 3)

    # 5. Narration POV & Description mode (strictly on dialogue-stripped narration!)
    pov_text = narration_text.replace("其他", "").replace("其它", "")
    third_p_count = sum(pov_text.count(p) for p in ("他", "她", "它"))
    first_p_count = sum(pov_text.count(p) for p in ("我", "俺", "咱", "在下"))
    pov_total = third_p_count + first_p_count
    third_p_ratio = round(third_p_count / pov_total, 4) if pov_total else 0.0
    if pov_total == 0:
        pov_tendency = "无显著人称代词"
        pov_stability = "无数据"
    else:
        if third_p_ratio >= 0.65:
            pov_tendency = "第三人称主导"
        elif third_p_ratio <= 0.35:
            pov_tendency = "第一人称主导"
        else:
            pov_tendency = "混合视角"
        pov_stability = "稳定" if max(third_p_ratio, 1.0 - third_p_ratio) > 0.75 else "波动"

    action_count = 0
    mental_count = 0
    env_count = 0
    sensory_hits = 0
    for sent in narr_sentences:
        a = len(_ACTION_RE.findall(sent))
        m = len(_MENTAL_RE.findall(sent))
        e = len(_ENV_RE.findall(sent))
        sensory_hits += len(_SENSORY_RE.findall(sent))
        if e > max(a, m) and e >= 2:
            env_count += 1
            continue
        best = max(a, m, e)
        if best == 0:
            continue
        if a >= m and a >= e:
            action_count += 1
        elif m >= e:
            mental_count += 1
        else:
            env_count += 1

    action_mental_ratio = round(action_count / max(mental_count, 1), 2)
    sensory_density = round(sensory_hits * (1000.0 / max(len(narration_text), 1)), 2)
    if action_mental_ratio >= 3.0:
        driver_mode = "强动作/事件驱动"
    elif action_mental_ratio >= 1.2:
        driver_mode = "平衡驱动"
    else:
        driver_mode = "内心/心理驱动"

    # 6. Explicit rhetoric
    metaphor_density = round(count_similes(clean_text) * k_factor, 2)
    rhetorical_q_density = round(count_rhetorical_questions(clean_text) * k_factor, 2)
    parallelism_density = round(count_parallelisms(clean_text) * k_factor, 2)

    # 7. Prose texture signals (lexical register & syntactic clause density)
    four_char_density = round(len(_FOUR_CHAR_RUN_RE.findall(clean_text)) * k_factor, 2)
    literary_density = round(len(_LITERARY_PARTICLE_RE.findall(clean_text)) * k_factor, 2)
    colloquial_density = round(len(_COLLOQUIAL_PARTICLE_RE.findall(clean_text)) * k_factor, 2)
    modal_endings = sum(1 for s in all_sentences if _MODAL_ENDING_RE.search(s))
    modal_ending_density = round(modal_endings * k_factor, 2)
    long_comma_ratio = round(
        sum(1 for s in all_sentences if (s.count("，") + s.count(",")) >= 4) / n_sent, 4
    )
    avg_clauses_per_sent = round(
        sum(len([c for c in _CLAUSE_SPLIT_RE.split(s) if c.strip()]) for s in all_sentences) / n_sent, 2
    )
    content_clusters = _extract_content_clusters(clean_text, dialogue_data, total_chars)

    return {
        "text_summary": {
            "total_chars": total_chars,
            "narration_chars": narration_chars,
            "dialogue_chars": dialogue_data["dialogue_chars"],
            "total_paragraphs": len(paragraphs),
            "total_sentences": len(all_sentences),
            "narration_sentences": len(narr_sentences),
            "noise_ratio": noise_stats.get("noise_ratio", 0.0),
            "noise_ratio_pct": noise_stats.get("noise_ratio_pct", "0.00%"),
        },
        "sentence_cadence": {
            "avg_sent_len": avg_sent_len,
            "median_sent_len": median_sent_len,
            "p10_sent_len": p10_sent_len,
            "p90_sent_len": p90_sent_len,
            "iqr_sent_len": iqr_sent_len,
            "short_sent_ratio": short_sent_ratio,
            "short_sent_ratio_pct": f"{short_sent_ratio * 100:.1f}%",
            "long_sent_ratio": long_sent_ratio,
            "long_sent_ratio_pct": f"{long_sent_ratio * 100:.1f}%",
            "short_burst_ratio": burst_ratio,
            "short_burst_ratio_pct": f"{burst_ratio * 100:.1f}%",
            "sent_len_bracket": sent_len_bracket(avg_sent_len),
            "narration_avg_sent_len": narr_avg,
            "narration_median_sent_len": narr_med,
            "narration_short_sent_ratio": narr_short_ratio,
            "narration_short_sent_ratio_pct": f"{narr_short_ratio * 100:.1f}%",
        },
        "paragraph_breathing": {
            "avg_para_len": avg_para_len,
            "median_para_len": median_para_len,
            "short_para_ratio": short_para_ratio,
            "short_para_ratio_pct": f"{short_para_ratio * 100:.1f}%",
            "long_para_ratio": long_para_ratio,
            "long_para_ratio_pct": f"{long_para_ratio * 100:.1f}%",
            "scene_switch_density": scene_switch_density,
        },
        "dialogue_ecology": dialogue_data,
        "punctuation_valve": {
            **punc_density,
            "comma_period_ratio": comma_period_ratio,
            "emotion_punc_density": emotion_punc_density,
            "emotion_to_period_ratio": emotion_to_period_ratio,
        },
        "narration_and_description": {
            "pov_tendency": pov_tendency,
            "pov_stability": pov_stability,
            "third_person_count": third_p_count,
            "first_person_count": first_p_count,
            "third_person_ratio": third_p_ratio,
            "action_count": action_count,
            "mental_count": mental_count,
            "env_count": env_count,
            "action_mental_ratio": action_mental_ratio,
            "sensory_density": sensory_density,
            "driver_mode": driver_mode,
        },
        "explicit_rhetoric": {
            "metaphor_density": metaphor_density,
            "rhetorical_question_density": rhetorical_q_density,
            "parallelism_density": parallelism_density,
        },
        "prose_texture_signals": {
            "four_char_phrase_density": four_char_density,
            "literary_particle_density": literary_density,
            "colloquial_particle_density": colloquial_density,
            "modal_ending_density": modal_ending_density,
            "long_comma_chain_ratio": long_comma_ratio,
            "long_comma_chain_ratio_pct": f"{long_comma_ratio * 100:.1f}%",
            "avg_clauses_per_sent": avg_clauses_per_sent,
            "top_content_clusters": content_clusters,
        },
    }


def _empty_metrics(noise_stats: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "text_summary": {
            "total_chars": 0,
            "narration_chars": 0,
            "dialogue_chars": 0,
            "total_paragraphs": 0,
            "total_sentences": 0,
            "narration_sentences": 0,
            "noise_ratio": noise_stats.get("noise_ratio", 0.0),
            "noise_ratio_pct": noise_stats.get("noise_ratio_pct", "0.00%"),
        },
        "sentence_cadence": {
            "avg_sent_len": 0.0, "median_sent_len": 0.0,
            "p10_sent_len": 0.0, "p90_sent_len": 0.0, "iqr_sent_len": 0.0,
            "short_sent_ratio": 0.0, "short_sent_ratio_pct": "0.0%",
            "long_sent_ratio": 0.0, "long_sent_ratio_pct": "0.0%",
            "short_burst_ratio": 0.0, "short_burst_ratio_pct": "0.0%",
            "sent_len_bracket": "无数据",
            "narration_avg_sent_len": 0.0, "narration_median_sent_len": 0.0,
            "narration_short_sent_ratio": 0.0, "narration_short_sent_ratio_pct": "0.0%",
        },
        "paragraph_breathing": {
            "avg_para_len": 0.0, "median_para_len": 0.0,
            "short_para_ratio": 0.0, "short_para_ratio_pct": "0.0%",
            "long_para_ratio": 0.0, "long_para_ratio_pct": "0.0%",
            "scene_switch_density": 0.0,
        },
        "dialogue_ecology": {
            "total_quotes": 0, "dialogue_chars": 0,
            "dialogue_ratio": 0.0, "dialogue_ratio_pct": "0.00%",
            "pure_han_dialogue_ratio": 0.0, "pure_han_dialogue_ratio_pct": "0.00%",
            "avg_quote_len": 0.0,
            "bare_dialogue_count": 0, "bare_dialogue_ratio": 0.0, "bare_dialogue_ratio_pct": "0.0%",
            "concept_quote_count": 0, "quoted_term_counts": {},
            "tag_frequencies": {}, "top_tags": [], "dao_shuo_ratio": 0.0,
            "high_confidence_speakers": [], "low_confidence_candidates": [],
        },
        "punctuation_valve": {
            "comma": 0.0, "period": 0.0, "exclamation": 0.0, "question": 0.0,
            "ellipsis": 0.0, "colon": 0.0, "dash": 0.0,
            "comma_period_ratio": 0.0, "emotion_punc_density": 0.0, "emotion_to_period_ratio": 0.0,
        },
        "narration_and_description": {
            "pov_tendency": "无显著人称代词", "pov_stability": "无数据",
            "third_person_count": 0, "first_person_count": 0, "third_person_ratio": 0.0,
            "action_count": 0, "mental_count": 0, "env_count": 0,
            "action_mental_ratio": 0.0, "sensory_density": 0.0, "driver_mode": "无数据",
        },
        "explicit_rhetoric": {
            "metaphor_density": 0.0, "rhetorical_question_density": 0.0, "parallelism_density": 0.0,
        },
        "prose_texture_signals": {
            "four_char_phrase_density": 0.0,
            "literary_particle_density": 0.0,
            "colloquial_particle_density": 0.0,
            "modal_ending_density": 0.0,
            "long_comma_chain_ratio": 0.0,
            "long_comma_chain_ratio_pct": "0.0%",
            "avg_clauses_per_sent": 0.0,
            "top_content_clusters": {},
        },
    }


def dig_metric(source: Dict[str, Any], path: Tuple[str, ...]) -> Any:
    current: Any = source
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _to_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        value = value.strip().rstrip("%")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def classify_trend(values: List[float]) -> str:
    """Classify trajectory across eras: 上升 / 下降 / 波动 / 稳定 / 数据不足."""
    if len(values) < 2:
        return "数据不足"
    baseline = sum(values) / len(values)
    if baseline == 0:
        return "稳定" if all(v == 0 for v in values) else "波动"
    spread = (max(values) - min(values)) / abs(baseline)
    if spread <= _STABLE_CV:
        return "稳定"
    net = values[-1] - values[0]
    path = sum(abs(values[i + 1] - values[i]) for i in range(len(values) - 1))
    if path and abs(net) / path >= _DIRECTIONALITY_MIN:
        return "上升" if net > 0 else "下降"
    return "波动"


def build_cross_era_matrix(era_window_metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build 6-dimension cross-era matrix with trend labels."""
    windows = [w for w in (era_window_metrics or []) if isinstance(w, dict)]
    if not windows:
        return {"eras": [], "dimensions": [], "era_count": 0, "note": "未取得分期指标"}

    eras = [str(w.get("era", "未分期")) for w in windows]
    dimensions: List[Dict[str, Any]] = []
    for name, path, unit in MATRIX_DIMENSIONS:
        values: List[Optional[float]] = [_to_float(dig_metric(w, path)) for w in windows]
        present = [v for v in values if v is not None]
        entry: Dict[str, Any] = {"dimension": name, "unit": unit, "values": values}
        if present:
            entry["mean"] = round(sum(present) / len(present), 3)
            entry["trend"] = classify_trend(present)
        else:
            entry["mean"] = None
            entry["trend"] = "数据不足"
        dimensions.append(entry)

    return {"eras": eras, "dimensions": dimensions, "era_count": len(eras)}


def derive_natural_bands(
    window_metrics: List[Dict[str, Any]],
    k: float = 3.0,
) -> Dict[str, Dict[str, float]]:
    """Derive author-specific median ± k*MAD bands from individual reading windows."""
    if not window_metrics or len(window_metrics) < 3:
        return {}
    bands: Dict[str, Dict[str, float]] = {}
    for key, path in CALIBRATION_METRIC_PATHS.items():
        vals: List[float] = []
        for win in window_metrics:
            val = _to_float(dig_metric(win, path))
            if val is not None:
                vals.append(val)
        if len(vals) >= 3:
            bands[key] = median_mad_band(vals, k=k)
    return bands


def is_valid_metric_anchor(anchor: str, metrics: Optional[Dict[str, Any]] = None) -> bool:
    """Validate whether a metric anchor string resolves to a real v13 metric path."""
    if not isinstance(anchor, str) or not anchor.strip():
        return False
    parts = [p.strip() for p in anchor.strip().split(".") if p.strip()]
    if not parts or parts[0] not in VALID_METRIC_PREFIXES:
        return False
    if parts[0] == "cross_era":
        return parts == ["cross_era"] or (len(parts) == 2 and parts[1] in ("eras", "dimensions", "era_count"))
    if metrics is None:
        return len(parts) >= 2
    val = dig_metric(metrics, tuple(parts))
    return val is not None
