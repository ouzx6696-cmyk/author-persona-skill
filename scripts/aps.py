#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Author Persona Skill v13.1.0 unified CLI (survey / slice / build / persona / calibrate / export-skill / export-pack)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from aps_core import (  # noqa: E402
    ERA_ORDER,
    SCENE_MODES,
    SURVEY_SCHEMA_VERSION,
    VERSION,
    atomic_write_json,
    atomic_write_text,
)
from aps_core.calibrate import render_calibration_markdown, run_calibration  # noqa: E402
from aps_core.io_corpus import build_chapter_index, filter_noise, read_text_file  # noqa: E402
from aps_core.metrics import analyze_text, build_cross_era_matrix, derive_natural_bands  # noqa: E402
from aps_core.persona import compile_persona_prompt  # noqa: E402
from aps_core.privacy import compute_work_id, extract_watchlist  # noqa: E402
from aps_core.renderer import build_artifacts  # noqa: E402
from aps_core.sampler import (  # noqa: E402
    build_reading_windows,
    build_regular_metric_slices,
    create_reading_plan,
    extract_structural_skeletons,
    slice_corpus,
)
from aps_core.skill_exporter import export_fanqie_style_pack, export_writer_skill  # noqa: E402
from aps_core.slop_lint import build_slop_baseline  # noqa: E402
from aps_core.stylometry import build_author_stylometry_fingerprint  # noqa: E402


def _cmd_survey(args: argparse.Namespace) -> int:
    if args.budget <= 0:
        raise ValueError("--budget 必须为正整数")
    if args.windows <= 0:
        raise ValueError("--windows 必须为正整数")

    corpus_path = Path(args.corpus)
    work_dir = Path(args.work_dir)
    raw_text, encoding = read_text_file(corpus_path)
    clean_text, noise_ratio, noise_stats = filter_noise(raw_text)
    if len(clean_text.strip()) < 50:
        raise ValueError("语料为空或降噪后无有效正文，无法测绘")

    work_title = args.title or corpus_path.stem
    author_name = args.author or ""
    work_id = compute_work_id(author_name, work_title)

    chapters, is_fallback = build_chapter_index(clean_text)
    plan = create_reading_plan(
        text=clean_text,
        chapters=chapters,
        budget_chars=args.budget,
        is_fallback=is_fallback,
    )
    sampled_text = plan["sampled_text"]
    sampled_chapters = plan["sampled_chapters"]

    metrics = analyze_text(sampled_text, chapters_meta=sampled_chapters, pre_cleaned=True)
    metrics["text_summary"]["noise_ratio"] = noise_ratio
    metrics["text_summary"]["noise_ratio_pct"] = noise_stats["noise_ratio_pct"]
    metrics["text_summary"]["full_clean_chars"] = len(clean_text)

    windows = build_reading_windows(
        sampled_text=sampled_text,
        sampled_chapters=sampled_chapters,
        target_windows=args.windows,
    )

    # 1) Cross-era matrix uses ALL sampled chapters grouped by era (never 1-2 windows).
    era_texts: Dict[str, List[str]] = {}
    for ch in sampled_chapters:
        chunk = sampled_text[ch["start"] : ch["end"]]
        if chunk.strip():
            era_texts.setdefault(ch["era"], []).append(chunk)

    era_window_metrics: List[Dict[str, Any]] = []
    for ch_era in list(ERA_ORDER) + [e for e in era_texts if e not in ERA_ORDER]:
        if ch_era not in era_texts:
            continue
        combined = "\n".join(era_texts[ch_era])
        if len(combined.strip()) < 150:
            continue
        em = analyze_text(combined, pre_cleaned=True)
        em["era"] = ch_era
        era_window_metrics.append(em)

    # 2) Natural bands use evenly-spaced regular slices (not contrast-cherrypicked windows).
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
        sampled_text=sampled_text,
        speakers=speakers,
        author_name=author_name,
        work_title=work_title,
        quoted_term_counts=dlg_eco.get("quoted_term_counts"),
    )

    era_spans = [
        {
            "start": ch.get("start", 0),
            "end": ch.get("end", 0),
            "era": ch.get("era", "未分期"),
            "era_id": ch.get("era_id", ""),
            "chapter_id": ch.get("chapter_id", ""),
            "chapter_idx": ch.get("chapter_idx", 0),
        }
        for ch in sorted(sampled_chapters, key=lambda c: c.get("start", 0))
    ]

    windows_dir = work_dir / "windows"
    windows_dir.mkdir(parents=True, exist_ok=True)
    for old_wf in windows_dir.glob("W*.txt"):
        try:
            old_wf.unlink()
        except OSError:
            pass
    window_index: List[Dict[str, Any]] = []
    for win in windows:
        wfile = windows_dir / f"{win['window_id']}.txt"
        atomic_write_text(wfile, win["text"])
        window_index.append({
            "window_id": win["window_id"],
            "file": str(wfile),
            "era_id": win["era_id"],
            "era": win["era"],
            "chapter_id": win["chapter_id"],
            "chapter_title": win["chapter_title"],
            "start": win["start"],
            "end": win["end"],
            "chars": win["chars"],
            "scene_hint": win["scene_hint"],
        })

    atomic_write_text(work_dir / "sampled_corpus.txt", sampled_text)

    survey_payload: Dict[str, Any] = {
        "survey_schema_version": SURVEY_SCHEMA_VERSION,
        "skill_version": VERSION,
        "meta": {
            "work_id": work_id,
            "author_name": author_name,
            "work_title": work_title,
            "encoding": encoding,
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
        "sampled_chapters": [
            {
                "chapter_id": c["chapter_id"],
                "chapter_idx": c["chapter_idx"],
                "title": c["title"],
                "volume": c.get("volume", ""),
                "era_id": c["era_id"],
                "era": c["era"],
                "start": c["start"],
                "end": c["end"],
            }
            for c in sampled_chapters
        ],
        "windows": window_index,
        "metrics": metrics,
        "cross_era": cross_era,
        "natural_bands": natural_bands,
        "stylometry": stylometry_fp,
        "slop_baseline": slop_baseline,
        "structural_skeletons": structural_skeletons,
        "watchlist": watchlist,
    }
    survey_path = work_dir / "survey.json"
    atomic_write_json(survey_path, survey_payload)

    if args.json:
        print(json.dumps({
            "status": "ok",
            "survey_path": str(survey_path),
            "work_id": work_id,
            "windows_count": len(window_index),
            "watchlist_count": len(watchlist),
            "skeleton_count": len(structural_skeletons),
            "stylometry_self_median": (stylometry_fp.get("self_distance_band") or {}).get("median"),
        }, ensure_ascii=False, indent=2))
    else:
        sc = metrics["sentence_cadence"]
        de = metrics["dialogue_ecology"]
        sband = stylometry_fp.get("self_distance_band") or {}
        print(f"[OK] 测绘完成: {work_id} -> {survey_path}")
        print(f"    - 章节数: {len(chapters)}（采样覆盖 {plan['coverage_pct']}%，时期数 {plan['era_count']}）")
        print(f"    - 句法/对白: 均长 {sc['avg_sent_len']} 字 | 短句率 {sc['short_sent_ratio_pct']} | 对话 {de['dialogue_ratio_pct']} | 无标签对白 {de['bare_dialogue_ratio_pct']}")
        print(f"    - 法医文风带: {stylometry_fp['feature_dims']} 维 · 作者自距离中位 {sband.get('median')} / 合格上限 {sband.get('acceptable_ceiling')} | 去实词骨架 {len(structural_skeletons)} 条")
        print(f"    - 精读窗口: {len(window_index)} 个（{windows_dir}）")
        print(f"    - 专名警戒池: {len(watchlist)} 项（注意：survey.json 与 windows/ 属私有工作目录，严禁直接公开）")
    return 0


def _load_work_dir(work_dir: Path) -> tuple[Dict[str, Any], str, Dict[str, Dict[str, Any]]]:
    survey_path = work_dir / "survey.json"
    sampled_path = work_dir / "sampled_corpus.txt"
    if not survey_path.exists() or not sampled_path.exists():
        raise FileNotFoundError(f"无效的 work-dir '{work_dir}'：缺少 survey.json 或 sampled_corpus.txt")

    survey = json.loads(survey_path.read_text(encoding="utf-8"))
    sampled_text = sampled_path.read_text(encoding="utf-8")
    windows_by_id: Dict[str, Dict[str, Any]] = {}
    for wmeta in survey.get("windows", []):
        wid = str(wmeta["window_id"])
        wfile = Path(wmeta["file"])
        if not wfile.exists():
            wfile = work_dir / "windows" / f"{wid}.txt"
        wtext = wfile.read_text(encoding="utf-8") if wfile.exists() else ""
        windows_by_id[wid] = {**wmeta, "text": wtext}
    return survey, sampled_text, windows_by_id


def _cmd_slice(args: argparse.Namespace) -> int:
    if args.limit <= 0:
        raise ValueError("--limit 必须为正整数")
    if args.chars <= 0:
        raise ValueError("--chars 必须为正整数")
    work_dir = Path(args.work_dir)
    survey, sampled_text, _ = _load_work_dir(work_dir)
    slices = slice_corpus(
        sampled_text=sampled_text,
        sampled_chapters=survey.get("sampled_chapters", []),
        era_id=args.era,
        chapter_id=args.chapter,
        focus=args.focus,
        limit=args.limit,
        window_chars=args.chars,
    )
    if args.json:
        print(json.dumps(slices, ensure_ascii=False, indent=2))
    else:
        if not slices:
            print("[!] 未匹配到符合条件的片段。")
            return 0
        for item in slices:
            print(f"=== {item['slice_id']} | {item['era_id']} ({item['era']}) | {item['chapter_id']} {item['chapter_title']} | focus={item['focus']} score={item['score']} ===")
            print(item["text"].strip())
            print()
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    survey, sampled_text, windows_by_id = _load_work_dir(work_dir)
    profile_path = Path(args.profile)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir) if args.out_dir else (work_dir / "output")

    res = build_artifacts(
        survey=survey,
        profile=profile,
        windows_by_id=windows_by_id,
        sampled_text=sampled_text,
        out_dir=out_dir,
        raw_mode=bool(args.raw),
        strict_anchors=bool(args.strict_anchors),
    )
    if res["status"] != "passed":
        print(f"[X] build 校验失败（已落盘错误清单：{res['errors_path']}）：", file=sys.stderr)
        for err in res["errors"]:
            print(f"    - {err}", file=sys.stderr)
        return 1

    aa = (res["style_profile"].get("validation_summary") or {}).get("anchor_audit") or {}
    print(f"[OK] 报告构建通过（质量自评：{res['quality']['status']} | 锚点文风 D_HC={aa.get('stylometry_distance', '-')} / Slop={aa.get('slop_status', '-')}）")
    print(f"    - 公开 Markdown: {res['files']['style_profile_md']}")
    print(f"    - 公开 JSON: {res['files']['style_profile_json']}")
    print(f"    - 私有证据台账: {res['files']['evidence_ledger_json']}")
    for note in res["quality"].get("notes", []):
        print(f"    [advisory] {note}")
    for warn in res.get("warnings", [])[:5]:
        print(f"    [warn] {warn}")
    return 0


def _cmd_persona(args: argparse.Namespace) -> int:
    style_profile = json.loads(Path(args.profile_json).read_text(encoding="utf-8"))
    prompt = compile_persona_prompt(style_profile=style_profile, scene=args.scene)
    if args.out:
        out_path = Path(args.out)
        atomic_write_text(out_path, prompt)
        print(f"[OK] 作家分身系统提示词已生成: {out_path}")
    else:
        print(prompt)
    return 0


def _cmd_calibrate(args: argparse.Namespace) -> int:
    style_profile = json.loads(Path(args.profile_json).read_text(encoding="utf-8"))
    trial_text, _ = read_text_file(args.trial)

    ref_windows: List[str] = []
    if args.work_dir:
        wpath = Path(args.work_dir)
        survey_file = wpath / "survey.json"
        if survey_file.exists():
            try:
                sdata = json.loads(survey_file.read_text(encoding="utf-8"))
                for wmeta in sdata.get("windows") or []:
                    wf = Path(wmeta.get("file", ""))
                    if not wf.exists():
                        wf = wpath / "windows" / f"{wmeta.get('window_id', '')}.txt"
                    if wf.exists():
                        ref_windows.append(wf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        if not ref_windows:
            wdir = wpath / "windows"
            if wdir.exists():
                for wf in sorted(wdir.glob("W*.txt")):
                    ref_windows.append(wf.read_text(encoding="utf-8"))
        sampled_file = wpath / "sampled_corpus.txt"
        if sampled_file.exists():
            sampled_raw = sampled_file.read_text(encoding="utf-8")
            ref_windows.extend(build_regular_metric_slices(sampled_raw, slice_chars=3000, max_slices=60))

    baseline_text = None
    if getattr(args, "baseline", None):
        baseline_text, _ = read_text_file(args.baseline)

    prev_report = None
    if getattr(args, "prev", None):
        prev_report = json.loads(Path(args.prev).read_text(encoding="utf-8"))

    res = run_calibration(
        trial_text=trial_text,
        style_profile=style_profile,
        reference_windows=ref_windows or None,
        baseline_text=baseline_text,
        prev_report=prev_report,
        strict_stylometry=bool(getattr(args, "strict_stylometry", False)),
        single_scene=bool(getattr(args, "single_scene", False)),
        require_beat_baseline=bool(getattr(args, "require_beat_baseline", False)),
    )
    md = render_calibration_markdown(res)
    if args.out:
        atomic_write_json(Path(args.out), res)
    if args.md_out:
        atomic_write_text(Path(args.md_out), md)
    print(md)
    return 0 if res["status"] == "passed" else 1


def _cmd_export_skill(args: argparse.Namespace) -> int:
    style_profile = json.loads(Path(args.profile_json).read_text(encoding="utf-8"))
    res = export_writer_skill(
        style_profile=style_profile,
        out_dir=Path(args.out_dir),
        skill_name=args.name,
        display_title=args.title,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 独立作家写作 Skill 已导出：{res['skill_name']} -> {res['out_dir']}")
        for key, path in res["files"].items():
            print(f"    - {key}: {path}")
    return 0


def _cmd_export_pack(args: argparse.Namespace) -> int:
    style_profile = json.loads(Path(args.profile_json).read_text(encoding="utf-8"))
    if args.format != "fanqie":
        raise ValueError(f"暂不支持的风格包格式: {args.format}")
    res = export_fanqie_style_pack(
        style_profile=style_profile,
        out_dir=Path(args.out_dir),
        display_title=args.title,
        force=bool(getattr(args, "force", False)),
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 番茄工作室风格包已导出 ({res['work_id']}) -> {res['out_dir']}")
        for key, path in res["files"].items():
            print(f"    - {key}: {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aps",
        description=f"Author Persona Skill v{VERSION} — Agent-Native 文风解构与保真闭环工具",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", help="原子操作子命令")

    p_survey = sub.add_parser("survey", help="Phase 1: 语料清洗、五时期测绘、七维计量、134维法医指纹带与去实词骨架提取")
    p_survey.add_argument("corpus", help="小说语料文件路径 (.txt)")
    p_survey.add_argument("--work-dir", required=True, help="工作目录（存放 survey.json 与 windows/）")
    p_survey.add_argument("--author", default="", help="原作者名（仅进专名警戒与私有台账）")
    p_survey.add_argument("--title", default="", help="作品标题（仅进专名警戒与私有台账）")
    p_survey.add_argument("--budget", type=int, default=150000, help="采样总字符软预算（默认 150000）")
    p_survey.add_argument("--windows", type=int, default=8, help="精读窗口数（默认 8）")
    p_survey.add_argument("--json", action="store_true", help="输出 JSON 摘要")

    p_slice = sub.add_parser("slice", help="Phase 2: 按时期/章节/风格焦点定向拉取语料切片")
    p_slice.add_argument("work_dir", help="Phase 1 产出的工作目录")
    p_slice.add_argument("--era", default=None, help="过滤时期 ID（如 ERA_1..ERA_5）")
    p_slice.add_argument("--chapter", default=None, help="过滤章节 ID（如 C0003）")
    p_slice.add_argument(
        "--focus",
        choices=("dialogue", "action", "ending", "opening", "simile", "short_burst", "long_sentence", "monologue"),
        default=None,
        help="风格焦点：dialogue / action / ending / opening / simile / short_burst / long_sentence / monologue",
    )
    p_slice.add_argument("--limit", type=int, default=3, help="返回片段数量（默认 3）")
    p_slice.add_argument("--chars", type=int, default=1800, help="每片段约字符数（默认 1800）")
    p_slice.add_argument("--json", action="store_true", help="输出 JSON 格式")

    p_build = sub.add_parser("build", help="Phase 4: 校验 profile.json、回验原文证据、防传话自检、脱敏终检与渲染")
    p_build.add_argument("work_dir", help="Phase 1 产出的工作目录")
    p_build.add_argument("--profile", required=True, help="Agent 撰写的 profile.json 路径")
    p_build.add_argument("--out-dir", default=None, help="输出目录（默认 <work-dir>/output）")
    p_build.add_argument("--raw", action="store_true", help="关闭脱敏（仅限私有分析）")
    p_build.add_argument("--strict-anchors", action="store_true", help="将 style_anchors 的 AI-Slop 与文风偏离升级为阻断级门禁")

    p_persona = sub.add_parser("persona", help="Phase 5a: 由 style_profile.json 编译作家分身系统提示词")
    p_persona.add_argument("profile_json", help="build 产出的 style_profile.json 路径")
    p_persona.add_argument("--scene", choices=SCENE_MODES, default=None, help="可选场景语法强化模式")
    p_persona.add_argument("--out", default=None, help="保存路径（省略则打印到 stdout）")

    p_cal = sub.add_parser("calibrate", help="Phase 5b: 多场景试写保真闭环校准（含法医文风距离、Anti-Slop 与跨轮收敛）")
    p_cal.add_argument("--profile-json", required=True, help="style_profile.json 路径")
    p_cal.add_argument("--trial", required=True, help="试写文本路径")
    p_cal.add_argument("--baseline", default=None, help="可选：无风格普通基线试写文本路径（用于 A/B 收敛对比）")
    p_cal.add_argument("--prev", default=None, help="可选：上一轮 calibrate 输出 JSON（用于验证精修单调收敛）")
    p_cal.add_argument("--work-dir", default=None, help="工作目录（提供时自动加载 windows/ 与 sampled_corpus.txt 做全量防复制检测）")
    p_cal.add_argument("--strict-stylometry", action="store_true", help="将法医文风距离 advisory 边缘也视为失败")
    p_cal.add_argument("--single-scene", "--held-out", dest="single_scene", action="store_true", help="留出单章梗概盲写模式（允许 1 个 >=600 字场景）")
    p_cal.add_argument("--require-beat-baseline", action="store_true", help="要求试写 D_HC 必须严格优于 --baseline 无风格基线")
    p_cal.add_argument("--out", default=None, help="保存校准结果 JSON 路径")
    p_cal.add_argument("--md-out", default=None, help="保存校准报告 Markdown 路径")

    p_exp = sub.add_parser("export-skill", help="Phase 6a: 将脱敏 style_profile.json 编译导出为独立可安装作家写作 Skill")
    p_exp.add_argument("profile_json", help="build 产出的 style_profile.json 路径")
    p_exp.add_argument("--out-dir", required=True, help="导出 Skill 目标目录（建议 <slug>-writer）")
    p_exp.add_argument("--name", default=None, help="Skill 名称 slug（2-49 位小写字母/数字/连字符，默认 <work_id>-writer）")
    p_exp.add_argument("--title", default=None, help="Skill 显示标题（切勿填入原作者真实姓名）")
    p_exp.add_argument("--json", action="store_true", help="输出 JSON 格式")

    p_pack = sub.add_parser("export-pack", help="Phase 6b: 将脱敏 style_profile.json 导出为下游工作室风格包（支持 --format fanqie）")
    p_pack.add_argument("profile_json", help="build 产出的 style_profile.json 路径")
    p_pack.add_argument("--format", choices=("fanqie",), default="fanqie", help="目标工作流格式（默认 fanqie）")
    p_pack.add_argument("--out-dir", required=True, help="目标作品根目录（生成 设定/风格.md、参考/借用.md 与 设定/style_gate.json）")
    p_pack.add_argument("--title", default=None, help="风格显示名（切勿填入原作者真实姓名）")
    p_pack.add_argument("--force", action="store_true", help="允许覆盖目标目录中已有的 设定/风格.md 与 参考/借用.md")
    p_pack.add_argument("--json", action="store_true", help="输出 JSON 格式")

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    handlers = {
        "survey": _cmd_survey,
        "slice": _cmd_slice,
        "build": _cmd_build,
        "persona": _cmd_persona,
        "calibrate": _cmd_calibrate,
        "export-skill": _cmd_export_skill,
        "export-pack": _cmd_export_pack,
    }
    try:
        return handlers[args.command](args)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        print(f"aps error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"aps internal error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
