# -*- coding: utf-8 -*-
"""Topic-debiased pure-stdlib Chinese forensic stylometry (Hellinger-Cosine Delta)."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .io_corpus import filter_noise, split_sentences, strip_chapter_headings

FW2_TERMS: Tuple[str, ...] = (
    "不是", "而是", "不过", "只是", "但是", "然而", "可是", "却也",
    "倒是", "居然", "竟然", "原来", "仿佛", "似乎", "宛若", "犹如",
    "如同", "未尝", "颇为", "终究", "毕竟", "未免", "大抵", "无非",
    "而已", "罢了", "于是", "随即", "紧接着", "与此同时", "其实", "虽然",
    "尽管", "哪怕", "只要", "只有", "如果", "若是", "倘若", "既然",
    "因为", "所以", "而且", "并且", "甚至", "反而", "究竟", "难道",
)

FW1_CHARS: Tuple[str, ...] = tuple(
    "的了着过地得把被将向往从在于与和跟同却倒便就才竟又也还仍再更最很颇甚略微只仅都皆乃亦岂何呢吗吧啊呀"
)

_PUNC_TOKEN_SPEC: Tuple[Tuple[str, str], ...] = (
    ("COM", "逗号"),
    ("PER", "句号"),
    ("EXC", "感叹号"),
    ("QST", "问号"),
    ("SEM", "分号"),
    ("COL", "冒号"),
    ("ENU", "顿号"),
    ("ELL", "省略号"),
    ("DSH", "破折号"),
    ("QOP", "开引号"),
    ("QCL", "闭引号"),
)
PUNC_TOKENS: Tuple[str, ...] = tuple(k for k, _ in _PUNC_TOKEN_SPEC)
_PUNC_NAME_MAP: Dict[str, str] = dict(_PUNC_TOKEN_SPEC)

PUNC_BIGRAMS: Tuple[str, ...] = (
    "COM>COM", "COM>PER", "PER>QOP", "QCL>PER", "QCL>QOP",
    "COL>QOP", "COM>QOP", "PER>PER", "QST>QCL", "EXC>QCL",
    "PER>DSH", "COM>DSH", "ELL>QCL", "QCL>COM", "COM>SEM",
    "PER>COM", "QCL>QST",
)

_SLEN_BUCKETS: Tuple[Tuple[int, str], ...] = (
    (5, "极短句(1-5字)"),
    (10, "短句(6-10字)"),
    (15, "中短句(11-15字)"),
    (22, "常中句(16-22字)"),
    (30, "中长句(23-30字)"),
    (42, "长句(31-42字)"),
    (60, "超长句(43-60字)"),
    (10**9, "极长句(61+字)"),
)

_BLOCK_WEIGHTS: Dict[str, float] = {
    "fw2": 0.25,
    "fw1": 0.30,
    "punc": 0.25,
    "slen": 0.20,
}

_FW2_RE = re.compile("|".join(sorted((re.escape(t) for t in FW2_TERMS), key=len, reverse=True)))
_FW1_SET = frozenset(FW1_CHARS)
_PUNC_STREAM_RE = re.compile(r'…+|\.{3,}|—+|--+|[，,。！!？?；;：:、“「『”」』"]')
_ASCII_OPEN_Q = '"'


def _map_punc_token(tok: str, ascii_quote_open: bool) -> Tuple[str, bool]:
    if tok.startswith("…") or tok.startswith("..."):
        return "ELL", ascii_quote_open
    if tok.startswith("—") or tok.startswith("--"):
        return "DSH", ascii_quote_open
    if tok in ("，", ","):
        return "COM", ascii_quote_open
    if tok == "。":
        return "PER", ascii_quote_open
    if tok in ("！", "!"):
        return "EXC", ascii_quote_open
    if tok in ("？", "?"):
        return "QST", ascii_quote_open
    if tok in ("；", ";"):
        return "SEM", ascii_quote_open
    if tok in ("：", ":"):
        return "COL", ascii_quote_open
    if tok == "、":
        return "ENU", ascii_quote_open
    if tok in ("“", "「", "『"):
        return "QOP", ascii_quote_open
    if tok in ("”", "」", "』"):
        return "QCL", ascii_quote_open
    if tok == _ASCII_OPEN_Q:
        return ("QOP" if not ascii_quote_open else "QCL"), (not ascii_quote_open)
    return "COM", ascii_quote_open


def feature_label(key: str) -> str:
    """Convert an internal feature key into a human-readable Chinese label."""
    if key.startswith("fw2:"):
        return f"虚词「{key[4:]}」"
    if key.startswith("fw1:"):
        return f"功能字「{key[4:]}」"
    if key.startswith("punc:"):
        code = key[5:]
        return _PUNC_NAME_MAP.get(code, code)
    if key.startswith("punc2:"):
        pair = key[6:]
        left, _, right = pair.partition(">")
        l_name = _PUNC_NAME_MAP.get(left, left)
        r_name = _PUNC_NAME_MAP.get(right, right)
        return f"标点转移[{l_name}→{r_name}]"
    if key == "slen:burstiness":
        return "相邻句长跃变率(Burstiness)"
    if key == "slen:stability":
        return "相邻句长平稳度"
    if key.startswith("slen:b"):
        try:
            idx = int(key[6:])
            return _SLEN_BUCKETS[idx][1]
        except (ValueError, IndexError):
            return key
    return key


def _bucket_index(slen: int) -> int:
    for idx, (ceiling, _) in enumerate(_SLEN_BUCKETS):
        if slen <= ceiling:
            return idx
    return len(_SLEN_BUCKETS) - 1


def extract_style_counts(text: str, pre_cleaned: bool = True) -> Dict[str, Any]:
    """Extract raw stylometric counts before normalization (aggregatable for LOO)."""
    if pre_cleaned:
        clean = text
    else:
        clean, _, _ = filter_noise(text)
    clean = strip_chapter_headings(clean)
    total_chars = len(re.sub(r"\s+", "", clean))

    fw2_counts: Counter[str] = Counter()
    if clean:
        for m in _FW2_RE.finditer(clean):
            fw2_counts[m.group(0)] += 1

    fw1_counts: Counter[str] = Counter()
    for ch in clean:
        if ch in _FW1_SET:
            fw1_counts[ch] += 1

    punc_stream: List[str] = []
    ascii_open = False
    for m in _PUNC_STREAM_RE.finditer(clean):
        code, ascii_open = _map_punc_token(m.group(0), ascii_open)
        punc_stream.append(code)

    punc1_counts: Counter[str] = Counter(punc_stream)
    punc2_counts: Counter[str] = Counter()
    allowed_bigrams = frozenset(PUNC_BIGRAMS)
    for i in range(len(punc_stream) - 1):
        bg = f"{punc_stream[i]}>{punc_stream[i + 1]}"
        if bg in allowed_bigrams:
            punc2_counts[bg] += 1

    sents = split_sentences(clean)
    slen_buckets = [0] * len(_SLEN_BUCKETS)
    sent_lens = [len(s) for s in sents]
    for slen in sent_lens:
        slen_buckets[_bucket_index(slen)] += 1

    burst_diff_sum = 0.0
    for i in range(len(sent_lens) - 1):
        burst_diff_sum += abs(sent_lens[i + 1] - sent_lens[i])

    return {
        "total_chars": total_chars,
        "total_sents": len(sent_lens),
        "sent_len_sum": sum(sent_lens),
        "burst_diff_sum": burst_diff_sum,
        "fw2": {t: int(fw2_counts.get(t, 0)) for t in FW2_TERMS},
        "fw1": {c: int(fw1_counts.get(c, 0)) for c in FW1_CHARS},
        "punc1": {p: int(punc1_counts.get(p, 0)) for p in PUNC_TOKENS},
        "punc2": {bg: int(punc2_counts.get(bg, 0)) for bg in PUNC_BIGRAMS},
        "slen_buckets": slen_buckets,
    }


def merge_style_counts(counts_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Sum multiple count dicts cleanly (used for Leave-One-Out complement)."""
    merged = {
        "total_chars": 0,
        "total_sents": 0,
        "sent_len_sum": 0,
        "burst_diff_sum": 0.0,
        "fw2": {t: 0 for t in FW2_TERMS},
        "fw1": {c: 0 for c in FW1_CHARS},
        "punc1": {p: 0 for p in PUNC_TOKENS},
        "punc2": {bg: 0 for bg in PUNC_BIGRAMS},
        "slen_buckets": [0] * len(_SLEN_BUCKETS),
    }
    for item in counts_list:
        merged["total_chars"] += int(item.get("total_chars", 0))
        merged["total_sents"] += int(item.get("total_sents", 0))
        merged["sent_len_sum"] += int(item.get("sent_len_sum", 0))
        merged["burst_diff_sum"] += float(item.get("burst_diff_sum", 0.0))
        for k, v in (item.get("fw2") or {}).items():
            if k in merged["fw2"]:
                merged["fw2"][k] += int(v)
        for k, v in (item.get("fw1") or {}).items():
            if k in merged["fw1"]:
                merged["fw1"][k] += int(v)
        for k, v in (item.get("punc1") or {}).items():
            if k in merged["punc1"]:
                merged["punc1"][k] += int(v)
        for k, v in (item.get("punc2") or {}).items():
            if k in merged["punc2"]:
                merged["punc2"][k] += int(v)
        buckets = item.get("slen_buckets") or []
        for idx in range(min(len(buckets), len(_SLEN_BUCKETS))):
            merged["slen_buckets"][idx] += int(buckets[idx])
    return merged


def counts_to_style_vector(
    counts: Dict[str, Any],
    block_weights: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Convert raw counts into block-balanced probability vector with short-text FW2 shrinkage."""
    total_chars = max(int(counts.get("total_chars", 0)), 1)
    k1000 = 1000.0 / total_chars
    total_sents = int(counts.get("total_sents", 0))
    sent_len_sum = int(counts.get("sent_len_sum", 0))

    raw_rates: Dict[str, float] = {}
    blocks: Dict[str, Dict[str, float]] = {"fw2": {}, "fw1": {}, "punc": {}, "slen": {}}

    # Block 1: FW2
    fw2_raw = {f"fw2:{t}": float(counts["fw2"].get(t, 0)) for t in FW2_TERMS}
    fw2_sum = sum(fw2_raw.values())
    if fw2_sum > 0:
        for k, v in fw2_raw.items():
            blocks["fw2"][k] = v / fw2_sum
    for k, v in fw2_raw.items():
        raw_rates[k] = round(v * k1000, 3)

    # Block 2: FW1
    fw1_raw = {f"fw1:{c}": float(counts["fw1"].get(c, 0)) for c in FW1_CHARS}
    fw1_sum = sum(fw1_raw.values())
    if fw1_sum > 0:
        for k, v in fw1_raw.items():
            blocks["fw1"][k] = v / fw1_sum
    for k, v in fw1_raw.items():
        raw_rates[k] = round(v * k1000, 3)

    # Block 3: Punctuation (single + bigrams weighted cleanly inside block)
    p1_raw = {f"punc:{p}": float(counts["punc1"].get(p, 0)) for p in PUNC_TOKENS}
    p2_raw = {f"punc2:{bg}": float(counts["punc2"].get(bg, 0)) for bg in PUNC_BIGRAMS}
    p_all_raw = {**p1_raw, **p2_raw}
    p1_sum = sum(p1_raw.values())
    p2_sum = sum(p2_raw.values())
    if p1_sum > 0 and p2_sum > 0:
        for k, v in p1_raw.items():
            blocks["punc"][k] = 0.65 * (v / p1_sum)
        for k, v in p2_raw.items():
            blocks["punc"][k] = 0.35 * (v / p2_sum)
    elif p1_sum > 0:
        for k, v in p1_raw.items():
            blocks["punc"][k] = v / p1_sum
    for k, v in p_all_raw.items():
        raw_rates[k] = round(v * k1000, 3)

    # Block 4: Sentence-length distribution + normalized burstiness/stability pair
    buckets = counts.get("slen_buckets") or [0] * len(_SLEN_BUCKETS)
    mean_slen = (sent_len_sum / total_sents) if total_sents > 0 else 0.0
    if total_sents >= 2 and mean_slen > 0:
        avg_diff = float(counts.get("burst_diff_sum", 0.0)) / (total_sents - 1)
        burstiness = min(2.0, max(0.0, avg_diff / mean_slen))
    else:
        burstiness = 0.0

    b_sum = sum(buckets)
    if b_sum > 0:
        b_norm = burstiness / 2.0
        for idx, cnt in enumerate(buckets):
            key = f"slen:b{idx}"
            pct = cnt / b_sum
            blocks["slen"][key] = 0.85 * pct
            raw_rates[key] = round(pct * 100.0, 2)
        blocks["slen"]["slen:burstiness"] = 0.15 * b_norm
        blocks["slen"]["slen:stability"] = 0.15 * (1.0 - b_norm)
    else:
        for idx in range(len(_SLEN_BUCKETS)):
            raw_rates[f"slen:b{idx}"] = 0.0
    raw_rates["slen:burstiness"] = round(burstiness, 3)

    if block_weights is not None:
        base_weights = dict(block_weights)
    else:
        base_weights = dict(_BLOCK_WEIGHTS)
        # Shrink FW2 weight smoothly on short passages to avoid 1-word sparsity blowups
        if fw2_sum < 10:
            base_weights["fw2"] = _BLOCK_WEIGHTS["fw2"] * (fw2_sum / 10.0)

    active_weight = sum(base_weights.get(b, 0.0) for b, vec in blocks.items() if vec and base_weights.get(b, 0.0) > 0.0)
    effective_weights: Dict[str, float] = {b: 0.0 for b in _BLOCK_WEIGHTS}
    vector: Dict[str, float] = {}
    if active_weight > 0:
        for bname, bvec in blocks.items():
            bw = base_weights.get(bname, 0.0)
            if not bvec or bw <= 0.0:
                continue
            scale = bw / active_weight
            effective_weights[bname] = round(scale, 6)
            for k, val in bvec.items():
                if val > 0:
                    vector[k] = round(val * scale, 7)

    vsum = sum(vector.values())
    if vsum > 0:
        vector = {k: round(v / vsum, 7) for k, v in vector.items()}

    return {
        "vector": vector,
        "raw_rates_per_1k": raw_rates,
        "effective_block_weights": effective_weights,
        "fw2_count": int(fw2_sum),
        "chars": int(counts.get("total_chars", 0)),
        "sentences": total_sents,
    }


def _reweight_vector(vec: Dict[str, float], target_weights: Dict[str, float]) -> Dict[str, float]:
    """Reweight an existing style vector to match block weights (eliminates short-text norm mismatch)."""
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
    active_w = sum(target_weights.get(b, 0.0) for b, g in grouped.items() if g and target_weights.get(b, 0.0) > 0.0)
    if active_w <= 0:
        return vec
    for b, g in grouped.items():
        bw = target_weights.get(b, 0.0)
        if not g or bw <= 0.0:
            continue
        gsum = sum(g.values())
        if gsum <= 0:
            continue
        scale = (bw / active_w) / gsum
        for k, val in g.items():
            out[k] = round(val * scale, 7)
    osum = sum(out.values())
    if osum > 0:
        out = {k: round(v / osum, 7) for k, v in out.items()}
    return out


def extract_style_vector(text: str, pre_cleaned: bool = True) -> Dict[str, Any]:
    """Extract normalized topic-debiased stylometric vector from prose."""
    return counts_to_style_vector(extract_style_counts(text, pre_cleaned=pre_cleaned))


def hellinger_cosine_distance(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
    """Compute Cosine Distance in Hellinger (sqrt-frequency) space in [0.0, 1.0]."""
    if not vec_a or not vec_b:
        return 1.0
    keys = set(vec_a.keys()) | set(vec_b.keys())
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for k in keys:
        va = math.sqrt(max(0.0, float(vec_a.get(k, 0.0))))
        vb = math.sqrt(max(0.0, float(vec_b.get(k, 0.0))))
        dot += va * vb
        norm_a += va * va
        norm_b += vb * vb
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    if denom <= 0.0:
        return 1.0
    sim = max(0.0, min(1.0, dot / denom))
    return round(1.0 - sim, 4)


def _shared_block_weights(w_a: Dict[str, float], w_b: Dict[str, float]) -> Dict[str, float]:
    """Compute common minimum block weights so sparse-vs-dense vectors never suffer norm inflation."""
    return {
        b: min(float(w_a.get(b, 0.0)), float(w_b.get(b, 0.0)))
        for b in _BLOCK_WEIGHTS
    }


def _infer_block_weights(vec: Dict[str, float]) -> Dict[str, float]:
    sums: Dict[str, float] = {b: 0.0 for b in _BLOCK_WEIGHTS}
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


def build_author_stylometry_fingerprint(
    sampled_text: str,
    regular_slices: List[str],
) -> Dict[str, Any]:
    """Build global stylometric fingerprint plus Leave-One-Out self-similarity ceiling."""
    full_vec = extract_style_vector(sampled_text, pre_cleaned=True)

    slice_counts = [
        extract_style_counts(seg, pre_cleaned=True)
        for seg in (regular_slices or [])
        if len(seg.strip()) >= 200
    ]

    loo_dists: List[float] = []
    if len(slice_counts) >= 3:
        for idx, cur_c in enumerate(slice_counts):
            rest_c = merge_style_counts([c for j, c in enumerate(slice_counts) if j != idx])
            cur_info = counts_to_style_vector(cur_c)
            rest_info = counts_to_style_vector(rest_c)
            common_w = _shared_block_weights(cur_info["effective_block_weights"], rest_info["effective_block_weights"])
            cur_v = _reweight_vector(cur_info["vector"], common_w)
            rest_v = _reweight_vector(rest_info["vector"], common_w)
            loo_dists.append(hellinger_cosine_distance(cur_v, rest_v))
        loo_dists.sort()

    if loo_dists:
        p25 = round(_percentile(loo_dists, 0.25), 4)
        med = round(_percentile(loo_dists, 0.50), 4)
        p75 = round(_percentile(loo_dists, 0.75), 4)
        p90 = round(_percentile(loo_dists, 0.90), 4)
    else:
        p25, med, p75, p90 = 0.06, 0.09, 0.12, 0.15

    # Floor thresholds keep synthetic/uniform test corpora from rejecting cross-genre trials.
    ideal_ceiling = round(max(0.14, p75 * 1.25), 4)
    acceptable_ceiling = round(max(0.22, p90 * 1.35), 4)
    hard_fail_ceiling = round(max(0.32, p90 * 1.80), 4)

    return {
        "method": "hellinger_cosine_delta",
        "feature_dims": len(FW2_TERMS) + len(FW1_CHARS) + len(PUNC_TOKENS) + len(PUNC_BIGRAMS) + len(_SLEN_BUCKETS) + 1,
        "vector": full_vec["vector"],
        "raw_rates_per_1k": full_vec["raw_rates_per_1k"],
        "self_distance_band": {
            "slice_count": len(loo_dists),
            "p25": p25,
            "median": med,
            "p75": p75,
            "p90": p90,
            "ideal_ceiling": ideal_ceiling,
            "acceptable_ceiling": acceptable_ceiling,
            "hard_fail_ceiling": hard_fail_ceiling,
        },
    }


def compare_to_author_fingerprint(
    candidate_text: str,
    fingerprint: Dict[str, Any],
    top_k: int = 5,
) -> Dict[str, Any]:
    """Measure Hellinger-Cosine distance of candidate prose against author fingerprint and attribute drift."""
    ref_vec = (fingerprint or {}).get("vector") or {}
    ref_rates = (fingerprint or {}).get("raw_rates_per_1k") or {}
    band = (fingerprint or {}).get("self_distance_band") or {}

    if not ref_vec or not (candidate_text or "").strip():
        return {
            "available": False,
            "distance": None,
            "status": "unavailable",
            "self_distance_band": band,
            "top_overused": [],
            "top_underused": [],
        }

    cand_info = extract_style_vector(candidate_text, pre_cleaned=False)
    cand_rates = cand_info["raw_rates_per_1k"]
    ref_bw = _infer_block_weights(ref_vec)
    common_w = _shared_block_weights(ref_bw, cand_info["effective_block_weights"])
    eff_ref_vec = _reweight_vector(ref_vec, common_w)
    cand_vec = _reweight_vector(cand_info["vector"], common_w)
    dist = hellinger_cosine_distance(eff_ref_vec, cand_vec)

    ideal = float(band.get("ideal_ceiling", 0.14))
    acceptable = float(band.get("acceptable_ceiling", 0.22))
    hard_fail = float(band.get("hard_fail_ceiling", 0.32))

    if dist <= ideal:
        status = "excellent"
    elif dist <= acceptable:
        status = "passed"
    elif dist <= hard_fail:
        status = "advisory"
    else:
        status = "failed"

    overused: List[Dict[str, Any]] = []
    underused: List[Dict[str, Any]] = []
    all_keys = set(eff_ref_vec.keys()) | set(cand_vec.keys())
    for k in all_keys:
        if k in ("slen:burstiness", "slen:stability"):
            continue
        rv = float(eff_ref_vec.get(k, 0.0))
        cv = float(cand_vec.get(k, 0.0))
        # Hellinger difference^2 captures structural divergence regardless of frequency scale
        contrib = (math.sqrt(max(0.0, cv)) - math.sqrt(max(0.0, rv))) ** 2
        if contrib < 1e-4:
            continue
        ref_r = float(ref_rates.get(k, 0.0))
        cand_r = float(cand_rates.get(k, 0.0))
        ratio = round(cand_r / max(ref_r, 0.05), 2) if cv > rv else round((cand_r + 0.01) / max(ref_r, 0.05), 2)
        entry = {
            "feature": k,
            "label": feature_label(k),
            "ref_rate": round(ref_r, 2),
            "cand_rate": round(cand_r, 2),
            "ratio": ratio,
            "contribution": round(contrib, 5),
        }
        if cv > rv:
            overused.append(entry)
        else:
            underused.append(entry)

    overused.sort(key=lambda x: (-x["contribution"], x["feature"]))
    underused.sort(key=lambda x: (-x["contribution"], x["feature"]))

    return {
        "available": True,
        "distance": dist,
        "status": status,
        "self_distance_band": band,
        "top_overused": overused[:top_k],
        "top_underused": underused[:top_k],
    }


__all__ = [
    "FW2_TERMS",
    "FW1_CHARS",
    "PUNC_TOKENS",
    "PUNC_BIGRAMS",
    "feature_label",
    "extract_style_counts",
    "merge_style_counts",
    "counts_to_style_vector",
    "extract_style_vector",
    "hellinger_cosine_distance",
    "build_author_stylometry_fingerprint",
    "compare_to_author_fingerprint",
]
