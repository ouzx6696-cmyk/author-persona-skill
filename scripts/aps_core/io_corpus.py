# -*- coding: utf-8 -*-
"""Corpus ingestion: strict encoding detection, noise filtering, and chapter indexing."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

CANDIDATE_ENCODINGS = ("utf-8", "gb18030", "gbk", "big5")
_BOMS = (
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
    (b"\xef\xbb\xbf", "utf-8-sig"),
)

PLATFORM_PATTERNS = (
    re.compile(
        r"^\s*(?:PS|ps|Ps|作者有话说|作者说|求月票|求推荐|求收藏|求订阅|"
        r"月票|推荐票|加更|打赏|感谢|盟主|舵主|堂主|打赏补更|起点中文网|17K|纵横|晋江|番茄)[：: -].*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:最新章节|加入书签|投票推荐|上一章|下一章|返回目录|章节目录|本章完|全文完|（全书完）|\(全书完\)).*$",
        re.IGNORECASE,
    ),
    re.compile(r".*https?://\S+.*", re.IGNORECASE),
    re.compile(r".*(?:www\.\S+|bbs\.\S+).*$", re.IGNORECASE),
)

STRUCTURAL_DIVIDERS = re.compile(r"^\s*[-=_*~]{4,}\s*$")
CORRUPTED_CHARS = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")

VOLUME_PATTERN = re.compile(
    r"^\s*第[0-9零〇一二两三四五六七八九十百千万]+卷(?:[\s:：].*)?$", re.MULTILINE
)
_VOLUME_PREFIX_RE = re.compile(r"\s*(第[0-9零〇一二两三四五六七八九十百千万]+卷)")

CHAPTER_PATTERNS = (
    re.compile(
        r"^\s*(?:第[0-9零〇一二两三四五六七八九十百千万]+[章节回折篇]|"
        r"序章|楔子|尾声|终章|番外[0-9零〇一二两三四五六七八九十百千万]*)(?:[\s:：].*)?$",
        re.MULTILINE,
    ),
    re.compile(
        r"^\s*(?:Chapter|ACT|Volume|Book)\s+[0-9IVXLCDM]+(?:[\s:：].*)?$",
        re.IGNORECASE | re.MULTILINE,
    ),
)


def _validate_decoded_text(text: str, encoding: str) -> None:
    """Reject byte-decoding results that are clearly binary or corrupted."""
    if "\ufffd" in text:
        raise UnicodeError(f"replacement character detected after {encoding} decoding")
    if "\x00" in text and not encoding.startswith(("utf-16", "utf-32")):
        raise UnicodeError(f"NUL characters detected after {encoding} decoding")
    control_count = sum(1 for ch in text if ord(ch) < 32 and ch not in "\n\r\t\f")
    if control_count > max(2, len(text) // 1000):
        raise UnicodeError(f"too many control characters after {encoding} decoding")


def read_text_file(file_path: Path | str) -> Tuple[str, str]:
    """Read a text corpus with strict BOM-aware encoding detection (no lossy latin-1)."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    raw_bytes = path.read_bytes()
    for bom, enc in _BOMS:
        if raw_bytes.startswith(bom):
            text = raw_bytes.decode(enc)
            _validate_decoded_text(text, enc)
            return text.replace("\r\n", "\n").replace("\r", "\n"), enc

    errors: List[str] = []
    for enc in CANDIDATE_ENCODINGS:
        try:
            text = raw_bytes.decode(enc)
            _validate_decoded_text(text, enc)
            return text.replace("\r\n", "\n").replace("\r", "\n"), enc
        except UnicodeError as exc:
            errors.append(f"{enc}: {exc}")

    raise UnicodeError(
        f"Unable to decode text file safely: {path}. Tried {', '.join(CANDIDATE_ENCODINGS)}; "
        + "; ".join(errors[:3])
    )


def filter_noise(text: str) -> Tuple[str, float, Dict[str, Any]]:
    """Filter platform notes, watermarks, dividers, and control characters."""
    if not text:
        return "", 0.0, {
            "raw_chars": 0,
            "clean_chars": 0,
            "removed_chars": 0,
            "removed_lines": 0,
            "noise_ratio": 0.0,
            "noise_ratio_pct": "0.00%",
            "categories": {},
        }

    raw_chars = len(text)
    lines = text.splitlines(keepends=True)
    clean_lines: List[str] = []
    removed_chars = 0
    removed_lines = 0
    categories = {
        "platform_notes": 0,
        "watermarks": 0,
        "structural_dividers": 0,
        "corrupted_lines": 0,
    }

    for line in lines:
        stripped = line.strip()
        if not stripped:
            clean_lines.append(line)
            continue

        if CORRUPTED_CHARS.search(line):
            cleaned_line = CORRUPTED_CHARS.sub("", line)
            if len(cleaned_line.strip()) < 2:
                removed_chars += len(line)
                removed_lines += 1
                categories["corrupted_lines"] += 1
                continue
            removed_chars += len(line) - len(cleaned_line)
            line = cleaned_line
            stripped = line.strip()

        if STRUCTURAL_DIVIDERS.match(stripped):
            removed_chars += len(line)
            removed_lines += 1
            categories["structural_dividers"] += 1
            continue

        matched_noise = False
        for pat in PLATFORM_PATTERNS:
            if pat.match(stripped):
                matched_noise = True
                removed_chars += len(line)
                removed_lines += 1
                if any(k in stripped for k in ("PS", "ps", "Ps", "作者", "票", "打赏")):
                    categories["platform_notes"] += 1
                else:
                    categories["watermarks"] += 1
                break

        if not matched_noise:
            clean_lines.append(line)

    clean_text = "".join(clean_lines)
    clean_chars = len(clean_text)
    noise_ratio = (removed_chars / raw_chars) if raw_chars > 0 else 0.0
    stats = {
        "raw_chars": raw_chars,
        "clean_chars": clean_chars,
        "removed_chars": removed_chars,
        "removed_lines": removed_lines,
        "noise_ratio": round(noise_ratio, 4),
        "noise_ratio_pct": f"{noise_ratio * 100:.2f}%",
        "categories": categories,
    }
    return clean_text, noise_ratio, stats


def build_chapter_index(
    text: str,
    fallback_chunk_size: int = 4000,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Scan text to locate chapter boundaries or fall back to equal partitioning."""
    matches: List[Tuple[int, str]] = []
    for pat in CHAPTER_PATTERNS:
        for match in pat.finditer(text):
            matches.append((match.start(), match.group().strip()))
    matches.sort(key=lambda item: item[0])

    deduped: List[Tuple[int, str]] = []
    seen_pos = set()
    for pos, title in matches:
        if pos not in seen_pos:
            deduped.append((pos, title))
            seen_pos.add(pos)

    volume_spans: List[Tuple[int, str]] = [
        (m.start(), m.group().strip()) for m in VOLUME_PATTERN.finditer(text)
    ]
    volume_spans.sort(key=lambda item: item[0])

    def _volume_for(pos: int) -> str:
        cur = ""
        for vpos, vtitle in volume_spans:
            if vpos < pos:
                cur = vtitle
            else:
                break
        if cur:
            mm = _VOLUME_PREFIX_RE.match(cur)
            if mm:
                return mm.group(1)
        return cur

    total_len = len(text)
    chapters: List[Dict[str, Any]] = []

    if len(deduped) >= 2:
        for idx, (start_pos, title) in enumerate(deduped):
            end_pos = deduped[idx + 1][0] if idx + 1 < len(deduped) else total_len
            chapters.append({
                "index": idx + 1,
                "chapter_idx": idx,
                "chapter_no": idx + 1,
                "chapter_id": f"C{idx + 1:04d}",
                "title": title,
                "volume": _volume_for(start_pos),
                "start": start_pos,
                "end": end_pos,
                "length": end_pos - start_pos,
            })
        return chapters, False

    start = 0
    idx = 1
    while start < total_len:
        end = min(start + fallback_chunk_size, total_len)
        chapters.append({
            "index": idx,
            "chapter_idx": idx - 1,
            "chapter_no": idx,
            "chapter_id": f"C{idx:04d}",
            "title": f"分段_{idx:03d}",
            "volume": "",
            "start": start,
            "end": end,
            "length": end - start,
        })
        start = end
        idx += 1

    return chapters, True


def strip_chapter_headings(text: str) -> str:
    """Remove standalone volume and chapter heading lines before style measurement.

    Never mutate raw sampled_text or reading windows with this — only invoke inside
    metric computation so chapter offsets and quote positions remain exact.
    """
    if not text:
        return ""
    kept: List[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            kept.append(line)
            continue
        if VOLUME_PATTERN.match(stripped) or any(pat.match(stripped) for pat in CHAPTER_PATTERNS):
            continue
        kept.append(line)
    return "".join(kept)


def mask_chapter_headings(text: str) -> str:
    """Replace heading line characters with spaces of equal length to preserve character offsets."""
    if not text:
        return ""
    out: List[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped and (VOLUME_PATTERN.match(stripped) or any(pat.match(stripped) for pat in CHAPTER_PATTERNS)):
            if line.endswith("\n"):
                out.append(" " * (len(line) - 1) + "\n")
            else:
                out.append(" " * len(line))
        else:
            out.append(line)
    return "".join(out)


_SENT_SPLIT_RE = re.compile(r"[。！？!?]+[”」』\"’']*|\n+")
_SENT_CONTENT_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")


def split_sentences(text: str) -> List[str]:
    """Split Chinese prose into sentences without leaving lone closing quotes as 1-char sentences."""
    if not text:
        return []
    out: List[str] = []
    for raw in _SENT_SPLIT_RE.split(text):
        st = raw.strip()
        if st and _SENT_CONTENT_RE.search(st):
            out.append(st)
    return out

