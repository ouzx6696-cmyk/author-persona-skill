# -*- coding: utf-8 -*-
"""Tests for v13 Hellinger-Cosine stylometry, author-aware slop lint, delexicalized skeletons, and export-skill."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aps_core.calibrate import run_calibration
from aps_core.privacy import scan_public_json, scan_public_text
from aps_core.renderer import build_artifacts
from aps_core.sampler import extract_structural_skeletons
from aps_core.skill_exporter import export_fanqie_style_pack, export_writer_skill
from aps_core.slop_lint import analyze_slop, build_slop_baseline, lint_against_baseline
from aps_core.stylometry import (
    build_author_stylometry_fingerprint,
    compare_to_author_fingerprint,
    extract_style_vector,
    hellinger_cosine_distance,
)
from tests._fixtures import (
    AUTHOR_NAME,
    WORK_TITLE,
    build_in_memory_survey,
    make_heavy_slop_trial,
    make_matching_trial_text,
    make_unstyled_baseline_trial,
    make_valid_profile,
)


class StylometrySlopAndExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = build_in_memory_survey()
        cls.survey = data["survey"]
        cls.windows_by_id = data["windows_by_id"]
        cls.sampled_text = data["sampled_text"]
        with tempfile.TemporaryDirectory() as tmp:
            built = build_artifacts(
                survey=cls.survey,
                profile=make_valid_profile(cls.windows_by_id),
                windows_by_id=cls.windows_by_id,
                sampled_text=cls.sampled_text,
                out_dir=Path(tmp),
            )
            assert built["status"] == "passed", built
            cls.style_profile = built["style_profile"]

    def test_hellinger_cosine_and_self_distance_band(self):
        v1 = extract_style_vector(self.sampled_text)["vector"]
        self.assertEqual(hellinger_cosine_distance(v1, v1), 0.0)
        # Feature keys must be strictly topic-free functional/structural tokens
        for k in v1.keys():
            self.assertNotIn("沈砚", k)
            self.assertNotIn("九霄", k)

        stylo = self.survey["stylometry"]
        self.assertGreater(stylo["self_distance_band"]["slice_count"], 2)

        match_cmp = compare_to_author_fingerprint(make_matching_trial_text(), stylo)
        base_cmp = compare_to_author_fingerprint(make_unstyled_baseline_trial(), stylo)
        self.assertTrue(match_cmp["available"])
        self.assertTrue(base_cmp["available"])
        self.assertLess(match_cmp["distance"], base_cmp["distance"])
        self.assertTrue(len(base_cmp["top_overused"]) > 0 or len(base_cmp["top_underused"]) > 0)

    def test_slop_linter_and_author_baseline_exemption(self):
        heavy = make_heavy_slop_trial()
        raw_slop = analyze_slop(heavy)
        self.assertGreater(raw_slop["categories"]["micro_expression_cliche"]["hits"], 0)
        self.assertGreater(raw_slop["categories"]["translation_and_essay_slop"]["hits"], 0)
        self.assertGreater(raw_slop["categories"]["structural_symmetry_slop"]["hits"], 0)
        self.assertGreater(raw_slop["categories"]["abstract_moralizing_ending"]["hits"], 0)

        # Quote-ended moralizing ending & second-order slop caught; 3-char protagonist name NOT false-flagged
        q_slop = analyze_slop('他说道：“一切都不同了。”\n两人并不知道，更大的风暴即将拉开序幕。')
        self.assertGreater(q_slop["categories"]["abstract_moralizing_ending"]["hits"], 0)
        self.assertGreater(q_slop["categories"]["second_order_ai_slop"]["hits"], 0)
        name_openers = analyze_slop("克莱恩推开木门。\n克莱恩走向壁炉。\n克莱恩拿起手杖。")
        self.assertEqual(name_openers["categories"]["structural_symmetry_slop"]["hits"], 0)

        against_clean_author = lint_against_baseline(heavy, self.survey["slop_baseline"])
        self.assertEqual(against_clean_author["status"], "failed")
        self.assertGreaterEqual(against_clean_author["excess_hits"], 3)

        # Author-aware exemption: if source author naturally writes high micro-expression density,
        # a trial matching that author's baseline rate is exempted rather than falsely flagged.
        cliche_source = (
            "她嘴角勾起一抹冷笑，眼中闪过一丝决断。\n"
            "他压低帽檐，推开木门迈入雨夜。\n"
        ) * 20
        author_base = build_slop_baseline(cliche_source)
        self.assertGreater(author_base["category_rates_per_1k"]["micro_expression_cliche"], 10.0)

        matching_cliche_draft = (
            "少年嘴角勾起一抹弧度，眼中闪过一丝微光。\n"
            "他拎起铜灯，沿着石阶走入巷口。\n"
        ) * 18
        exempted = lint_against_baseline(matching_cliche_draft, author_base)
        self.assertEqual(exempted["status"], "passed")
        self.assertTrue(
            any(ex["category"] == "micro_expression_cliche" for ex in exempted["exempted_categories"])
        )

    def test_delexicalized_skeletons_zero_leak(self):
        skels = extract_structural_skeletons(self.sampled_text, self.survey["sampled_chapters"])
        self.assertGreaterEqual(len(skels), 2)
        for sk in skels:
            self.assertIn("[", sk["skeleton_text"])
        leaks = scan_public_json(skels, self.survey["watchlist"])
        self.assertEqual(leaks, [])

    def test_export_writer_skill_and_standalone_checker(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            skill_dir = tdir / "my-tactical-writer"
            res = export_writer_skill(
                style_profile=self.style_profile,
                out_dir=skill_dir,
                skill_name="my-tactical-writer",
                display_title="冷硬战术派文风",
            )
            self.assertEqual(res["status"], "exported")

            skill_md = skill_dir / "SKILL.md"
            skill_text = skill_md.read_text(encoding="utf-8")
            self.assertLessEqual(len(skill_text.splitlines()), 130)
            self.assertTrue(skill_text.startswith("---\n"))
            self.assertIn("name: my-tactical-writer", skill_text)

            # Verify relative links inside exported SKILL.md
            for rel in re.findall(r"\]\((\./[^)]+)\)", skill_text):
                self.assertTrue((skill_dir / rel).resolve().exists(), f"Missing exported link: {rel}")

            # Verify zero proper-noun leaks across every exported file
            for fp in res["files"].values():
                content = Path(fp).read_text(encoding="utf-8")
                self.assertEqual(scan_public_text(content, self.survey["watchlist"]), [], f"Leak in {fp}")
                for forbidden in (AUTHOR_NAME, WORK_TITLE, "沈砚", "顾清"):
                    self.assertNotIn(forbidden, content)

            # Run standalone check_style.py inside an isolated empty cwd with PYTHONPATH cleared!
            checker_py = skill_dir / "scripts" / "check_style.py"
            iso_cwd = tdir / "isolated_runner"
            iso_cwd.mkdir()
            good_draft = iso_cwd / "good.txt"
            good_draft.write_text(make_matching_trial_text(), encoding="utf-8")
            bad_draft = iso_cwd / "bad.txt"
            bad_draft.write_text(make_heavy_slop_trial(), encoding="utf-8")

            clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

            p_good = subprocess.run(
                [sys.executable, "-W", "error::SyntaxWarning", str(checker_py), str(good_draft), "--json"],
                cwd=str(iso_cwd),
                env=clean_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(p_good.returncode, 0, p_good.stderr + "\n" + p_good.stdout)
            good_json = json.loads(p_good.stdout)
            self.assertEqual(good_json["status"], "passed")

            # Verify check_style.py parity with aps_core.calibrate & attribution output
            cal_good = run_calibration(make_matching_trial_text(), self.style_profile)
            self.assertAlmostEqual(
                good_json["stylometry_distance"],
                cal_good["stylometry_audit"]["distance"],
                places=3,
            )
            self.assertIn("top_overused", good_json)
            self.assertIn("revision_directives", good_json)

            p_bad = subprocess.run(
                [sys.executable, "-W", "error::SyntaxWarning", str(checker_py), str(bad_draft), "--json"],
                cwd=str(iso_cwd),
                env=clean_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(p_bad.returncode, 1, p_bad.stdout)
            bad_json = json.loads(p_bad.stdout)
            self.assertEqual(bad_json["status"], "failed")
            self.assertEqual(bad_json["slop_status"], "failed")
            self.assertGreater(len(bad_json["slop_samples"]), 0)
            self.assertGreater(len(bad_json["revision_directives"]), 0)

            # Verify export_fanqie_style_pack & raw guard
            pack_dir = tdir / "fanqie_pack"
            pack_res = export_fanqie_style_pack(self.style_profile, pack_dir, display_title="冷硬战术派")
            self.assertEqual(pack_res["status"], "exported")
            self.assertTrue((pack_dir / "设定" / "风格.md").is_file())
            self.assertTrue((pack_dir / "参考" / "借用.md").is_file())
            gate = json.loads((pack_dir / "设定" / "style_gate.json").read_text(encoding="utf-8"))
            self.assertEqual(gate["schema"], "aps-style-gate/v1")

            raw_profile = {**self.style_profile, "meta": {**self.style_profile["meta"], "artifact_policy": "raw"}}
            with self.assertRaises(ValueError):
                export_writer_skill(raw_profile, tdir / "should_fail")

            # Verify overwrite guard on export_fanqie_style_pack (without force raises, with force succeeds)
            with self.assertRaises(ValueError):
                export_fanqie_style_pack(self.style_profile, pack_dir, display_title="覆盖测试")
            pack_forced = export_fanqie_style_pack(self.style_profile, pack_dir, display_title="覆盖成功", force=True)
            self.assertEqual(pack_forced["status"], "exported")
            self.assertIn("voiceprint_rules", gate)

            # Verify check_style.py does not strip prose starting with "第1回他..." and decodes UTF-8-BOM + noise
            bom_prose = iso_cwd / "bom.md"
            bom_prose.write_text(
                "\ufeff# 第一章 开端\nPS：求月票，本书每日稳定更新，请大家投票支持。\n"
                + ("第1回他没有再解释，反手扣住窗框，借力翻上墙头。\n他压低帽檐。转身。拔刀。\n" * 8),
                encoding="utf-8",
            )
            p_bom = subprocess.run(
                [sys.executable, "-W", "error::SyntaxWarning", str(checker_py), str(bom_prose), "--json"],
                cwd=str(iso_cwd),
                env=clean_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            bom_json = json.loads(p_bom.stdout)
            self.assertIn("pure_han_dialogue_ratio", bom_json)
            self.assertIn("threshold", bom_json["rhythm"][0])
            # "第1回他没有再解释..." must NOT be deleted by _strip_headings, and PS noise must be filtered!
            self.assertGreater(float(bom_json["rhythm"][0]["draft"].rstrip("字")), 5.0)
            self.assertEqual(bom_json["slop_excess_hits"], 0)

    def test_sparse_fw2_symmetric_block_weights_zero_distance(self):
        sparse_seg = "他推开木门。院里风很冷。她拿起茶杯又放下。雨滴落在青石板上。" * 8
        fp = build_author_stylometry_fingerprint(sparse_seg, [sparse_seg, sparse_seg, sparse_seg])
        self.assertEqual(fp["self_distance_band"]["p90"], 0.0)
        # Repeating identical sparse segment 15x must still measure exact 0.0000 distance
        cmp_res = compare_to_author_fingerprint(sparse_seg * 15, fp)
        self.assertEqual(cmp_res["distance"], 0.0)


if __name__ == "__main__":
    unittest.main()
