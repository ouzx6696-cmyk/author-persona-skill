# -*- coding: utf-8 -*-
"""Dialogue extraction, bare-dialogue measurement, tag ecology, and pure-stdlib voiceprints."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

TAG_WHITELIST = {
    "道", "说", "问", "答", "喊", "笑", "喝", "叹", "骂", "吼", "嘟囔", "嘀咕", "自语", "心道",
    "沉吟", "冷笑", "轻语", "怒吼", "低语", "轻声", "点头", "摇头", "皱眉", "抱拳", "拱手", "呵斥",
    "赞道", "叹道", "笑道", "怒道", "奇道", "喜道", "喝道", "骂道", "叫道", "问道", "答道", "说道",
    "嗔道", "冷声道", "淡笑道", "沉声道", "失声道", "惊呼道", "喃喃道", "大喝道", "娇笑道", "冷笑道",
}

TAG_BLACKLIST = {
    "写道", "报道", "知道", "味道", "管道", "频道", "古道", "王道", "霸道", "地道", "公道", "索道",
    "门道", "大道", "通道", "世道", "乐道", "头头是道", "微不足道", "津津乐道", "瞎说", "胡说",
    "传说", "听听说说", "解说", "评说", "小说", "话说", "按理说", "一般来说", "虽说", "假说", "学说",
    "听说", "可说", "不用说", "别说", "好说", "难说", "明说", "细说", "直说",
}

NON_NAME_TERMS = {
    "黄河", "长江", "泰山", "昆仑", "华山", "嵩山", "衡山", "恒山", "终南山", "街道", "广场", "房间",
    "大殿", "密室", "森林", "湖泊", "山谷", "洞穴", "城市", "城门", "窗外", "门外", "虚空", "苍穹",
    "天地", "四周", "远处", "附近", "身后", "眼前", "背后", "空中", "地下", "水底", "深渊",
    "汽车", "飞机", "火车", "手机", "电脑", "宝剑", "长枪", "战刀", "铠甲", "戒指", "玉佩", "灵草",
    "丹药", "石头", "木头", "茶杯", "桌子", "椅子", "狂风", "暴雨", "闪电", "雷霆", "光芒", "黑夜",
    "这个", "那个", "一个", "几个", "很多", "所有", "一切", "他们", "她们", "它们", "我们", "你们",
    "自己", "有人", "谁也", "谁都", "何人", "为何", "众人", "大家", "属下", "在下", "老夫", "弟子",
    "后者", "前者", "对方", "此人", "来人", "那人", "这人", "两人", "三人", "四人",
    "毫无疑", "毫无", "显然", "当然", "总之", "此时", "随即", "于是", "接着", "然后",
    "最后", "另外", "此外", "同时", "事实上", "实际上", "要知道", "不得不说", "可以说",
}

PRONOUN_SPEAKER_BLOCKLIST = {"她", "他", "它", "她俩", "他俩"}

SPEAKER_VERB_SUFFIXES = sorted(
    {
        "冷笑", "大笑", "微笑", "苦笑", "惨笑", "狂笑", "淡笑", "沉吟", "点头", "摇头",
        "皱眉", "喃喃", "嘀咕", "嘟囔", "轻声", "低声", "高声", "沉声", "厉声", "缓缓",
        "自语", "沉思", "怒喝", "大喝",
        "叹道", "笑道", "怒道", "问道", "答道", "说道", "喝道", "叫道", "喊道",
        "吩咐", "打断", "反问", "回答", "追问", "接口", "接话", "附和", "安慰", "催促",
        "摊手", "挑眉", "撇嘴", "咬牙",
        "并", "却", "便", "只", "又", "也", "忙", "写", "心", "暗", "微", "应", "接",
        "挑", "抬", "耸", "摊", "咧", "抿", "撇", "瞪", "怒", "喜",
        "苦", "叹", "惊", "急", "问", "答", "回", "想", "点", "摇", "笑", "摆", "说", "道",
    },
    key=lambda x: (-len(x), x),
)

_ADVERB_TAILS = sorted(
    [
        "哈哈大笑", "微微一笑", "沉吟片刻", "沉默片刻", "深吸一口气", "斩钉截铁",
        "毫不犹豫", "开门见山", "胸有成竹", "不动声色", "若无其事", "一本正经",
        "郑重其事", "想了想", "想了下", "点了点头", "点了点", "点点头", "摇了摇头",
        "摇摇头", "顿了顿", "笑了笑", "叹了口气", "松了口气", "皱着眉头", "挑了挑眉",
        "无奈", "严肃", "认真", "平静", "淡定", "冷静", "沉重", "凝重", "诚恳",
        "关切", "关心", "好奇", "疑惑", "诧异", "惊讶", "震惊", "愤怒", "恼怒",
        "不满", "失望", "欣慰", "得意", "兴奋", "激动", "紧张", "焦急", "忧虑",
        "迟疑", "犹豫", "坚决", "果断", "连忙", "急忙", "赶忙", "慌忙", "立即",
        "立刻", "马上", "随即", "忽然", "突然", "渐渐", "缓缓", "慢慢", "轻轻",
        "淡淡", "微微", "低声", "轻声", "沉声", "冷声", "厉声", "高声", "大声",
        "朗声", "柔声", "小声", "开口", "继续", "接着", "然后", "最后", "再次",
        "依旧", "仍然",
    ],
    key=lambda x: (-len(x), x),
)

_SORTED_TAGS = sorted(TAG_WHITELIST, key=lambda t: (-len(t), t))
_NAME_CHARS_RE = re.compile(r"^[\u4e00-\u9fa5A-Za-z·]{2,6}$")
# Strictly match paired quote types within a paragraph so nested quotes stay intact
# and unclosed quotes cannot swallow chapters.
QUOTE_RE = re.compile(
    r'“([^”\n]{1,2000})”|「([^」\n]{1,2000})」|『([^』\n]{1,2000})』|"([^"\n]{1,2000})"'
)
_INNER_PUNCT_RE = re.compile(r"[，。！？…?!,.;；：:]")

_CLAUSE_OPENER_RE = re.compile(r"^[\u4e00-\u9fa5A-Za-z]{2,4}")
_CJK_PHRASE_CHUNK_RE = re.compile(r"[\u4e00-\u9fa5]{2,}")
_PHRASE_STOPWORDS = {
    "我们", "你们", "他们", "她们", "自己", "什么", "怎么", "这个", "那个",
    "没有", "不是", "就是", "已经", "可以", "如果", "因为", "所以", "现在",
}
_PHRASE_FUNC_CHARS = set("的了吗呢吧啊呀哦嘛是在有和就个也这那都很到上过得着")


def iter_quotes(text: str) -> List[Tuple[int, int, str]]:
    """Return (start, end, inner_content) for strictly paired quotes in text."""
    out: List[Tuple[int, int, str]] = []
    for match in QUOTE_RE.finditer(text):
        raw = match.group(1) or match.group(2) or match.group(3) or match.group(4) or ""
        content = raw.strip()
        if content:
            out.append((match.start(), match.end(), content))
    return out


def _mask_tag_blacklist(win: str) -> str:
    masked = win
    for bad in sorted(TAG_BLACKLIST, key=len, reverse=True):
        if bad in masked:
            masked = masked.replace(bad, " " * len(bad))
    return masked


def _has_tag_near(win: str) -> bool:
    return any(tag in _mask_tag_blacklist(win) for tag in _SORTED_TAGS)


def _is_concept_quote(
    text: str,
    start: int,
    end: int,
    inner: str,
    tag_window: int = 12,
    has_tag: Optional[bool] = None,
) -> bool:
    """Detect short mid-sentence quoted terms/concepts (e.g. 成为“占卜家”之后) vs dialogue."""
    if len(inner) > 5 or _INNER_PUNCT_RE.search(inner):
        return False
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    left_inline = text[line_start:start].strip()
    right_inline = text[end:line_end].strip()
    # Must be embedded mid-sentence (text on both left and right on the same line)
    if not left_inline or not right_inline:
        return False
    if has_tag is None:
        left_w = text[max(line_start, start - tag_window) : start].strip()
        right_w = text[end : min(line_end, end + tag_window)].strip()
        has_tag = _has_tag_near(left_w) or _has_tag_near(right_w)
    return not has_tag


def strip_dialogues(text: str) -> str:
    """Replace genuine dialogue spans with spaces while preserving inline concept quotes."""
    if not text:
        return ""
    matches = iter_quotes(text)
    if not matches:
        return text
    parts: List[str] = []
    cursor = 0
    for start, end, content in matches:
        if _is_concept_quote(text, start, end, content):
            continue
        parts.append(text[cursor:start])
        parts.append(" ")
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def strip_adverb_tail(raw: str) -> str:
    """Strip adverbial/particle tails from a speaker candidate."""
    s = raw.strip()
    changed = True
    while changed and len(s) >= 4:
        changed = False
        m = re.match(r"^(.*?)(?:的|地|着)$", s)
        if m and len(m.group(1)) >= 3:
            s = m.group(1)
            changed = True
            continue
        for adv in _ADVERB_TAILS:
            if s.endswith(adv) and len(s) - len(adv) >= 2:
                s = s[: -len(adv)]
                changed = True
                break
    return s


def _accept_speaker_candidate(candidate: str) -> Optional[str]:
    if not (2 <= len(candidate) <= 4):
        return None
    if candidate in NON_NAME_TERMS:
        return None
    if any(c in candidate for c in "的了吗是在有和就个也这那都很到上过得着"):
        return None
    return candidate


def normalize_speaker_name(raw: str) -> str:
    """Clean a raw speaker candidate: strip punctuation debris and trailing verbs."""
    name = raw.strip("“”\"'「」『』…—，。！？!:：;；,、 ")
    changed = True
    while changed and len(name) > 2:
        changed = False
        for suffix in SPEAKER_VERB_SUFFIXES:
            if name.endswith(suffix) and len(name) - len(suffix) >= 2:
                name = name[: -len(suffix)]
                changed = True
                break
    return name


def is_plausible_speaker(name: str) -> bool:
    """Final gate for a normalized speaker name."""
    if not name or name in PRONOUN_SPEAKER_BLOCKLIST or name in NON_NAME_TERMS:
        return False
    if len(name) == 2 and name[0] in "她他它":
        return False
    if any(c in name for c in "的了吗呢吧啊呀哦嘛"):
        return False
    return bool(_NAME_CHARS_RE.match(name))


class DialogueAnalyzer:
    """Analyzes dialogue ratio, bare-dialogue ratio, tag ecology, and speaker habits."""

    def __init__(self, tag_window: int = 12):
        self.tag_window = tag_window

    @staticmethod
    def _classify_tone(quotes: List[str]) -> str:
        total = 0
        q_count = 0
        e_count = 0
        for text in quotes:
            stripped = text.strip()
            if not stripped:
                continue
            total += 1
            last_char = stripped[-1]
            if last_char in ("?", "？"):
                q_count += 1
            elif last_char in ("!", "！"):
                e_count += 1
        if total == 0:
            return "陈述型"
        if q_count / total > 0.30:
            return "疑问型"
        if e_count / total > 0.20:
            return "命令型"
        return "陈述型"

    @staticmethod
    def _extract_openers(quotes: List[str]) -> List[str]:
        """Pure-stdlib repeated clause-opening expressions across a speaker's lines."""
        counter: Counter[str] = Counter()
        for text in quotes:
            stripped = text.strip().lstrip("“”\"'「」『』，、：；…— ")
            m = _CLAUSE_OPENER_RE.match(stripped)
            if not m:
                continue
            token = m.group(0)
            # Check both 2-char stem (e.g. "先看" in "先看锁眼") and short full opener (<=3 chars)
            cands = [token[:2]] if len(token) >= 2 else []
            if 2 < len(token) <= 3:
                cands.append(token)
            for cand in cands:
                if cand in _PHRASE_STOPWORDS or any(c in _PHRASE_FUNC_CHARS for c in cand):
                    continue
                counter[cand] += 1
        if not counter:
            return []
        min_freq = max(2, len(quotes) // 15)
        return [
            word for word, freq in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
            if freq >= min_freq
        ][:6]

    @staticmethod
    def _extract_catchphrases(quotes: List[str]) -> List[str]:
        """Pure-stdlib repeated 2-4 char phrases across a speaker's dialogue lines."""
        if not quotes:
            return []
        doc_freq: Counter[str] = Counter()
        for line in quotes:
            seen_in_line: Set[str] = set()
            for match in _CJK_PHRASE_CHUNK_RE.finditer(line):
                chunk = match.group(0)
                max_n = min(4, len(chunk))
                for n in range(2, max_n + 1):
                    for i in range(len(chunk) - n + 1):
                        gram = chunk[i : i + n]
                        if gram in _PHRASE_STOPWORDS:
                            continue
                        if any(c in _PHRASE_FUNC_CHARS for c in gram):
                            continue
                        seen_in_line.add(gram)
            for gram in seen_in_line:
                doc_freq[gram] += 1

        min_freq = max(2, len(quotes) // 10)
        ranked = sorted(
            ((g, f) for g, f in doc_freq.items() if f >= min_freq),
            key=lambda kv: (-kv[1], -len(kv[0]), kv[0]),
        )
        selected: List[str] = []
        for phrase, _freq in ranked:
            if any(phrase in existing or existing in phrase for existing in selected):
                continue
            selected.append(phrase)
            if len(selected) >= 6:
                break
        return selected

    def _parse_window(self, win: str, side: str = "left") -> Tuple[Optional[str], Optional[str]]:
        masked = _mask_tag_blacklist(win)
        matches: List[Tuple[int, str]] = []
        for tag in _SORTED_TAGS:
            idx = masked.rfind(tag) if side == "left" else masked.find(tag)
            if idx != -1:
                matches.append((idx, tag))
        if not matches:
            return None, None
        if side == "left":
            tag_idx, tag = max(matches, key=lambda item: (item[0] + len(item[1]), len(item[1])))
        else:
            tag_idx, tag = min(matches, key=lambda item: (item[0], -len(item[1])))
        candidate_name = win[:tag_idx].strip()
        candidate_name = re.split(r'[，。！？；：…—“”"「」『』]', candidate_name)[-1].strip()
        candidate_name = re.sub(
            r"^(?:在|向|对|朝|冲|随着|只听|听到|忽听|便听|却见|只见)",
            "",
            candidate_name,
        ).strip()
        speaker = _accept_speaker_candidate(candidate_name)
        if speaker:
            return speaker, tag
        stripped = strip_adverb_tail(candidate_name)
        if stripped != candidate_name:
            speaker = _accept_speaker_candidate(stripped)
            if speaker:
                return speaker, tag
        return None, tag

    @staticmethod
    def _has_any_tag(win: str) -> bool:
        return _has_tag_near(win)

    def extract_dialogues(
        self,
        text: str,
        chapters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Extract dialogue quotes, bare-dialogue ratio, tag stats, and speaker voiceprints."""
        total_chars = max(len(text), 1)
        quote_matches = iter_quotes(text)

        chap_boundaries: List[Tuple[int, int, int]] = []
        if chapters:
            for idx, ch in enumerate(chapters):
                chap_boundaries.append((idx, ch.get("start", 0), ch.get("end", len(text))))
        else:
            chapter_starts = [
                m.start()
                for m in re.finditer(
                    r"^\s*(?:第[0-9零〇一二两三四五六七八九十百千万]+[章节回卷折篇]|序章|楔子|尾声|终章)",
                    text,
                    re.MULTILINE,
                )
            ]
            if len(chapter_starts) >= 2:
                for i, sp in enumerate(chapter_starts):
                    ep = chapter_starts[i + 1] if i + 1 < len(chapter_starts) else len(text)
                    chap_boundaries.append((i, sp, ep))

        def _chapter_idx(pos: int) -> int:
            if not chap_boundaries:
                return pos // 1000
            for c_idx, sp, ep in chap_boundaries:
                if sp <= pos < ep:
                    return c_idx
            if pos < chap_boundaries[0][1]:
                return chap_boundaries[0][0]
            return chap_boundaries[-1][0]

        raw_quotes: List[str] = []
        dialogue_chars = 0
        tag_counts: Counter[str] = Counter()
        speaker_occurrences: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        speaker_chapters: Dict[str, Set[int]] = defaultdict(set)
        bare_dialogue_count = 0
        concept_quote_count = 0
        quoted_term_counts: Counter[str] = Counter()

        for start_pos, end_pos, quote_text in quote_matches:
            line_start = text.rfind("\n", 0, start_pos) + 1
            line_end = text.find("\n", end_pos)
            if line_end == -1:
                line_end = len(text)

            left_window = text[max(line_start, start_pos - self.tag_window) : start_pos].strip()
            right_window = text[end_pos : min(line_end, end_pos + self.tag_window)].strip()

            detected_speaker: Optional[str] = None
            detected_tag: Optional[str] = None

            sp_l, tg_l = self._parse_window(left_window, side="left")
            if tg_l:
                detected_speaker, detected_tag = sp_l, tg_l
            else:
                sp_r, tg_r = self._parse_window(right_window, side="right")
                if tg_r:
                    detected_speaker, detected_tag = sp_r, tg_r

            has_tag = bool(detected_tag) or self._has_any_tag(left_window) or self._has_any_tag(right_window)
            if _is_concept_quote(text, start_pos, end_pos, quote_text, self.tag_window, has_tag=has_tag):
                concept_quote_count += 1
                if len(quote_text) >= 2:
                    quoted_term_counts[quote_text] += 1
                continue

            raw_quotes.append(quote_text)
            dialogue_chars += len(quote_text)
            c_idx = _chapter_idx(start_pos)

            if detected_tag:
                tag_counts[detected_tag] += 1
            else:
                if not has_tag:
                    bare_dialogue_count += 1

            if detected_speaker:
                norm = normalize_speaker_name(detected_speaker)
                if is_plausible_speaker(norm):
                    speaker_occurrences[norm].append({
                        "text": quote_text,
                        "tag": detected_tag,
                        "chapter": c_idx,
                    })
                    speaker_chapters[norm].add(c_idx)

        dialogue_ratio = dialogue_chars / total_chars
        avg_quote_len = round(dialogue_chars / len(raw_quotes), 1) if raw_quotes else 0.0
        total_quotes = len(raw_quotes)
        bare_dialogue_ratio = (bare_dialogue_count / total_quotes) if total_quotes > 0 else 0.0

        dao_count = sum(v for k, v in tag_counts.items() if "道" in k)
        shuo_count = sum(v for k, v in tag_counts.items() if "说" in k)
        dao_shuo_ratio = round(dao_count / max(shuo_count, 1), 2)

        high_conf: List[Dict[str, Any]] = []
        low_conf: List[str] = []
        single_chapter_mode = len(chap_boundaries) <= 1

        for sp_name, occs in sorted(
            speaker_occurrences.items(),
            key=lambda kv: (-len(kv[1]), kv[0]),
        ):
            chap_spread = len(speaker_chapters[sp_name])
            min_occ = 4 if single_chapter_mode else 3
            if len(occs) >= min_occ and (chap_spread >= 2 or single_chapter_mode):
                quotes_list = [o["text"] for o in occs]
                sp_tags = Counter(o["tag"] for o in occs if o["tag"])
                avg_len = round(sum(len(q) for q in quotes_list) / len(quotes_list), 1)
                high_conf.append({
                    "name": sp_name,
                    "occurrences": len(occs),
                    "chapter_spread": chap_spread,
                    "avg_speech_len": avg_len,
                    "tone_type": self._classify_tone(quotes_list),
                    "common_tags": [t for t, _ in sp_tags.most_common(3)],
                    "opening_words": self._extract_openers(quotes_list),
                    "catchphrases": self._extract_catchphrases(quotes_list),
                })
            elif len(occs) >= 2:
                low_conf.append(sp_name)

        top_tags = [
            {"tag": tag, "count": count}
            for tag, count in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ]

        return {
            "total_quotes": total_quotes,
            "dialogue_chars": dialogue_chars,
            "dialogue_ratio": round(dialogue_ratio, 4),
            "dialogue_ratio_pct": f"{dialogue_ratio * 100:.2f}%",
            "avg_quote_len": avg_quote_len,
            "bare_dialogue_count": bare_dialogue_count,
            "bare_dialogue_ratio": round(bare_dialogue_ratio, 4),
            "bare_dialogue_ratio_pct": f"{bare_dialogue_ratio * 100:.1f}%",
            "concept_quote_count": concept_quote_count,
            "quoted_term_counts": dict(sorted(quoted_term_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "tag_frequencies": dict(sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "top_tags": top_tags,
            "dao_shuo_ratio": dao_shuo_ratio,
            "high_confidence_speakers": high_conf,
            "low_confidence_candidates": low_conf,
        }
