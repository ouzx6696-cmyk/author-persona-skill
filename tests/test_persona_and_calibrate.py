# -*- coding: utf-8 -*-
"""Tests for texture-first persona compiler and tiered + baseline contrastive calibration."""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from aps_core.calibrate import render_calibration_markdown, run_calibration
from aps_core.persona import compile_persona_prompt
from aps_core.renderer import build_artifacts
from tests._fixtures import (
    build_in_memory_survey,
    make_heavy_slop_trial,
    make_matching_trial_text,
    make_unstyled_baseline_trial,
    make_valid_profile,
)


class PersonaAndCalibrateTests(unittest.TestCase):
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

    def test_persona_prioritizes_texture_and_scene_matched_style_anchors(self):
        prompt = compile_persona_prompt(self.style_profile, scene="conflict")
        self.assertIn("语言质地与句法肌理", prompt)
        self.assertIn("整段综合风格锚点范文", prompt)
        self.assertIn("货架坍塌高压突围", prompt)
        self.assertIn("高压冲突模式", prompt)
        # Conflict anchor SA2 should appear before daily anchor SA1 when --scene conflict
        self.assertLess(prompt.index("SA2"), prompt.index("SA1"))
        self.assertNotIn("林澈", prompt)
        self.assertNotIn("苏芜", prompt)

        # Prompt should also include 5-axis register & Chinese anti-slop clauses
        self.assertIn("五轴语域刻度", prompt)
        self.assertIn("中文小说反 AI 腔", prompt)

        with self.assertRaises(ValueError):
            compile_persona_prompt(self.style_profile, scene="invalid_scene")

    def test_tiered_calibration_baseline_convergence_and_blind_rubric(self):
        ref_windows = [w["text"] for w in self.windows_by_id.values()]
        good_trial = make_matching_trial_text()
        baseline_trial = make_unstyled_baseline_trial()

        res_ok = run_calibration(
            good_trial,
            self.style_profile,
            reference_windows=ref_windows,
            baseline_text=baseline_trial,
        )
        self.assertEqual(res_ok["status"], "passed", res_ok["reasons"])
        self.assertFalse(res_ok["copy_check"]["is_copy_risk"])
        self.assertIsNotNone(res_ok["baseline_comparison"])
        self.assertGreaterEqual(res_ok["baseline_summary"]["closer_count"], 3)
        self.assertEqual(len(res_ok["diagnostic_checklist"]["blind_review_rubric"]), 5)
        self.assertTrue(res_ok["stylometry_audit"]["available"])
        self.assertIn(res_ok["stylometry_audit"]["status"], ("excellent", "passed"))
        self.assertEqual(res_ok["slop_audit"]["status"], "passed")
        self.assertTrue(res_ok["stylometry_audit"].get("converged_vs_baseline"))

        statuses = {c["status"] for c in res_ok["craft_card_checks"]}
        self.assertTrue(statuses <= {"marker_detected", "marker_missing", "deformed", "manual_review_needed"})

        md = render_calibration_markdown(res_ok)
        self.assertIn("PASSED", md)
        self.assertIn("对比基线收敛度", md)
        self.assertIn("五维盲测核查清单", md)
        self.assertIn("法医文风距离", md)

        # Heavy slop trial fails calibration and yields surgical revision_directives + prev convergence
        slop_trial = make_heavy_slop_trial()
        res_slop = run_calibration(slop_trial, self.style_profile, reference_windows=ref_windows)
        self.assertEqual(res_slop["status"], "failed")
        self.assertEqual(res_slop["slop_audit"]["status"], "failed")
        self.assertGreaterEqual(len(res_slop["revision_directives"]), 2)

        # Simulated Round 2 (clean matching trial) against Round 1 (slop_trial) shows monotonic convergence
        res_r2 = run_calibration(
            good_trial,
            self.style_profile,
            reference_windows=ref_windows,
            prev_report=res_slop,
        )
        self.assertEqual(res_r2["status"], "passed")
        self.assertIsNotNone(res_r2["convergence_delta"])
        self.assertTrue(res_r2["convergence_delta"]["converged"])

        # Advisory-tier metric (metaphor_density) outside band emits advisory WITHOUT failing status
        strict_advisory_profile = copy.deepcopy(self.style_profile)
        strict_advisory_profile["natural_bands"] = {}
        strict_advisory_profile["metrics"]["explicit_rhetoric"]["metaphor_density"] = 0.0
        res_adv = run_calibration(good_trial, strict_advisory_profile, reference_windows=ref_windows)
        self.assertEqual(res_adv["status"], "passed", res_adv["reasons"])
        self.assertTrue(any(r["status"] == "advisory" for r in res_adv["rhythm_comparison"]))

        # Hard-tier failure (single short scene / extreme long sentences) fails
        res_short = run_calibration("太短的一段试写。", self.style_profile, reference_windows=ref_windows)
        self.assertEqual(res_short["status"], "failed")
        self.assertFalse(res_short["scene_contract"]["passed"])

        # Copying from Era 5 window triggers copy risk failure
        copied_trial = (
            f"# 场景1：日常\n{ref_windows[-1][:950]}\n---\n"
            f"# 场景2：冲突\n{ref_windows[0][:950]}"
        )
        res_copy = run_calibration(copied_trial, self.style_profile, reference_windows=ref_windows)
        self.assertEqual(res_copy["status"], "failed")
        self.assertTrue(res_copy["copy_check"]["is_copy_risk"])

        # --require-beat-baseline fails cleanly when baseline is omitted OR tied/beaten (incl. b_dist == 0.0)
        res_no_base = run_calibration(good_trial, self.style_profile, require_beat_baseline=True)
        self.assertEqual(res_no_base["status"], "failed")
        self.assertTrue(any("未提供有效" in r for r in res_no_base["reasons"]))

        # Test losing against equal/tighter baseline
        res_lost_base = run_calibration(
            good_trial,
            self.style_profile,
            baseline_text=good_trial,
            require_beat_baseline=True,
        )
        self.assertEqual(res_lost_base["status"], "failed")
        self.assertIs(res_lost_base["stylometry_audit"]["converged_vs_baseline"], False)

        # --single-scene does not split on internal '---' dividers & heading+'---' creates no 0-char ghost scene
        single_with_div = f"{make_matching_trial_text()[:480]}\n---\n{make_matching_trial_text()[:480]}"
        res_single = run_calibration(single_with_div, self.style_profile, single_scene=True)
        self.assertEqual(res_single["scene_contract"]["scene_count"], 1)
        self.assertTrue(res_single["scene_contract"]["passed"], res_single["scene_contract"])


if __name__ == "__main__":
    unittest.main()
