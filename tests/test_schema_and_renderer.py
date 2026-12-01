# -*- coding: utf-8 -*-
"""Tests for v13.0 schema validation, prose_texture, register_axes, style_anchors, renderer, and leak audit."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from aps_core.renderer import build_artifacts
from aps_core.schema import validate_profile
from tests._fixtures import AUTHOR_NAME, WORK_TITLE, build_in_memory_survey, make_valid_profile


class SchemaAndRendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = build_in_memory_survey()
        cls.survey = data["survey"]
        cls.windows_by_id = data["windows_by_id"]
        cls.sampled_text = data["sampled_text"]

    def test_valid_v13_0_profile_renders_public_and_private_ledger(self):
        profile = make_valid_profile(self.windows_by_id)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            res = build_artifacts(
                survey=self.survey,
                profile=profile,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=out_dir,
            )
            self.assertEqual(res["status"], "passed", res.get("errors"))
            pub_md = Path(res["files"]["style_profile_md"]).read_text(encoding="utf-8")
            pub_json = json.loads(Path(res["files"]["style_profile_json"]).read_text(encoding="utf-8"))
            ledger = json.loads(Path(res["files"]["evidence_ledger_json"]).read_text(encoding="utf-8"))

            self.assertEqual(pub_json["schema_version"], "13.0")
            self.assertEqual(pub_json["meta"]["artifact_policy"], "public_sanitized")
            self.assertNotIn("author_name", pub_json["meta"])
            self.assertNotIn("high_confidence_speakers", pub_json["metrics"]["dialogue_ecology"])
            self.assertNotIn("quoted_term_counts", pub_json["metrics"]["dialogue_ecology"])

            # v13: register_axes, stylometry, slop_baseline, structural_skeletons, anchor_audit, reading_coverage
            self.assertIn("prose_texture", pub_json)
            self.assertIn("register_axes", pub_json["prose_texture"])
            self.assertIn("stylometry", pub_json)
            self.assertIn("slop_baseline", pub_json)
            self.assertIn("structural_skeletons", pub_json)
            self.assertIn("anchor_audit", pub_json["validation_summary"])
            self.assertEqual(
                pub_json["validation_summary"]["reading_coverage"]["covered_windows"],
                len(self.windows_by_id),
            )
            self.assertNotIn("reading_coverage", pub_json)
            self.assertIn("reading_coverage", ledger)
            self.assertEqual(len(pub_json["style_anchors"]), 2)
            self.assertIn("prose_texture_signals", pub_json["metrics"])
            clusters = pub_json["metrics"]["prose_texture_signals"]["top_content_clusters"]
            self.assertNotIn("守夜人", clusters)

            archetypes = {vp["archetype"] for vp in pub_json["voiceprint"]}
            self.assertIn("果决主视角", archetypes)
            self.assertNotIn("沈砚", archetypes)

            # Public markdown renders style_anchors, prose_texture, and isomorphic_demo, with zero leaks
            self.assertIn("冷库夜查与无标签暗账试探", pub_md)
            self.assertIn("老赵扯开引擎盖", pub_md)
            for forbidden in (AUTHOR_NAME, WORK_TITLE, "沈砚", "顾清", "九霄寒剑诀", "守夜人"):
                self.assertNotIn(forbidden, pub_md)

            self.assertEqual(ledger["artifact_policy"], "private_raw_evidence")
            self.assertEqual(ledger["meta"]["author_name"], AUTHOR_NAME)

    def test_negative_gates_block_missing_texture_bad_anchors_and_leaks(self):
        bad_plot = make_valid_profile(self.windows_by_id)
        bad_plot["craft_cards"][0]["name"] = "宗门秘境升级套路"
        bad_plot["craft_cards"][0]["mechanism"] = "主角通过不断打脸反派和争夺秘境宝藏来提升修为等级。"
        bad_plot["craft_cards"][0]["protocol"] = [
            "进入秘境寻找天材地宝",
            "打败阻碍自己的宗门天才",
            "突破境界离开秘境",
        ]
        errs, _ = validate_profile(bad_plot, self.survey)
        self.assertTrue(any("行文层机制词" in e for e in errs))

        bad_anchor = make_valid_profile(self.windows_by_id)
        bad_anchor["craft_cards"][0]["metric_anchors"] = ["fake_module.nonexistent_metric"]
        errs2, _ = validate_profile(bad_anchor, self.survey)
        self.assertTrue(any("metric_anchor" in e for e in errs2))

        # Missing prose_texture & single-mode style_anchors
        bad_texture = make_valid_profile(self.windows_by_id)
        del bad_texture["prose_texture"]
        bad_texture["style_anchors"][1]["scene_mode"] = "daily"
        bad_texture["style_anchors"][0]["passage"] = "太短了。"
        errs3, _ = validate_profile(bad_texture, self.survey)
        self.assertTrue(any("prose_texture" in e for e in errs3))
        self.assertTrue(any("不同的 scene_mode" in e for e in errs3))
        self.assertTrue(any("passage 长度不足" in e for e in errs3))

        # Leak in style_anchors triggers fail-closed deletion of public files
        leaky = copy.deepcopy(make_valid_profile(self.windows_by_id))
        leaky["style_anchors"][0]["passage"] = leaky["style_anchors"][0]["passage"].replace("老周", "沈砚")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "style_profile.md").write_text("stale", encoding="utf-8")
            (out_dir / "style_profile.json").write_text("{}", encoding="utf-8")

            res = build_artifacts(
                survey=self.survey,
                profile=leaky,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=out_dir,
            )
            self.assertEqual(res["status"], "failed")
            self.assertFalse((out_dir / "style_profile.md").exists())
            self.assertFalse((out_dir / "style_profile.json").exists())
            self.assertTrue((out_dir / "errors.json").exists())

        # style_anchor copying corpus text directly is blocked by originality gate
        copied_anchor = copy.deepcopy(make_valid_profile(self.windows_by_id))
        copied_anchor["style_anchors"][0]["passage"] = self.windows_by_id[sorted(self.windows_by_id)[0]]["text"][:260]
        with tempfile.TemporaryDirectory() as tmp:
            res_copy = build_artifacts(
                survey=self.survey,
                profile=copied_anchor,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
            )
            self.assertEqual(res_copy["status"], "failed")
            self.assertTrue(any("疑似复现原文" in e for e in res_copy["errors"]))

    def test_v13_register_axes_reading_coverage_privacy_and_strict_anchors(self):
        # 1) Missing register_axes and insufficient reading_coverage are blocked
        bad_reg = copy.deepcopy(make_valid_profile(self.windows_by_id))
        del bad_reg["prose_texture"]["register_axes"]
        bad_reg["reading_coverage"] = bad_reg["reading_coverage"][:1]
        errs, _ = validate_profile(bad_reg, self.survey)
        self.assertTrue(any("register_axes" in e for e in errs))
        self.assertTrue(any("覆盖窗口不足" in e for e in errs))

        # 2) Private observation mentioning source character stays inside ledger ONLY
        prof_with_private_note = copy.deepcopy(make_valid_profile(self.windows_by_id))
        prof_with_private_note["reading_coverage"][0]["observation"] = (
            "精读发现沈砚在本窗口多次使用无标签短句对白并扣紧门栓细节。"
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = build_artifacts(
                survey=self.survey,
                profile=prof_with_private_note,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
            )
            self.assertEqual(res["status"], "passed", res.get("errors"))
            pub_md = Path(res["files"]["style_profile_md"]).read_text(encoding="utf-8")
            ledger = json.loads(Path(res["files"]["evidence_ledger_json"]).read_text(encoding="utf-8"))
            self.assertNotIn("沈砚", pub_md)
            self.assertIn("沈砚", ledger["reading_coverage"][0]["observation"])

        # 3) --strict-anchors blocks style_anchors polluted with heavy AI-slop
        slop_anchor_prof = copy.deepcopy(make_valid_profile(self.windows_by_id))
        slop_anchor_prof["style_anchors"][0]["passage"] = (
            "老周嘴角勾起一抹冷笑，眼中闪过一丝寒芒，空气仿佛凝固在这一刻。他深吸一口气，喉结微微滚动，指节泛白地握紧手里的钥匙。"
            "不是他不愿意相信对方，而是眼前的证据太清晰；与其说这是一场失窃，不如说这是一场蓄谋。"
            "总而言之，值得注意的是，在这一刻一切都不同了，命运的齿轮开始转动。"
        )
        with tempfile.TemporaryDirectory() as tmp:
            res_strict = build_artifacts(
                survey=self.survey,
                profile=slop_anchor_prof,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
                strict_anchors=True,
            )
            self.assertEqual(res_strict["status"], "failed")
            self.assertTrue(any("AI-Slop" in e for e in res_strict["errors"]))

        # 4) --strict-anchors PASSES on the clean valid profile (short-text FW2 shrinkage prevents blowup)
        with tempfile.TemporaryDirectory() as tmp:
            res_clean_strict = build_artifacts(
                survey=self.survey,
                profile=make_valid_profile(self.windows_by_id),
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
                strict_anchors=True,
            )
            self.assertEqual(res_clean_strict["status"], "passed", res_clean_strict.get("errors"))

        # 5) Omitting an unused watchlist term from desensitization_map does NOT cause self-inflicted warning leak
        omit_unused = copy.deepcopy(make_valid_profile(self.windows_by_id))
        omit_unused["desensitization_map"].pop("青石镇志", None)
        with tempfile.TemporaryDirectory() as tmp:
            res_omit = build_artifacts(
                survey=self.survey,
                profile=omit_unused,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
            )
            self.assertEqual(res_omit["status"], "passed", res_omit.get("errors"))

        # 6) Custom user-mapped term leaked in public prose is blocked by fail-closed audit
        leak_mapped = copy.deepcopy(make_valid_profile(self.windows_by_id))
        leak_mapped["desensitization_map"]["青云宗"] = "某宗门"
        leak_mapped["rhythm_diagnosis"]["sentence_cadence"] += " 提及青云宗旧事。"
        with tempfile.TemporaryDirectory() as tmp:
            res_lm = build_artifacts(
                survey=self.survey,
                profile=leak_mapped,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
            )
            self.assertEqual(res_lm["status"], "failed")
            self.assertTrue(any("青云宗" in e for e in res_lm["errors"]))

        # 7) Boilerplate duplicated observations across reading_coverage & same-card duplicate quotes blocked
        dup_obs = copy.deepcopy(make_valid_profile(self.windows_by_id))
        for item in dup_obs["reading_coverage"]:
            item["observation"] = "完全相同的一段占位精读观察文本。"
        dup_obs["craft_cards"][0]["evidence_refs"][1]["quote"] = dup_obs["craft_cards"][0]["evidence_refs"][0]["quote"]
        with tempfile.TemporaryDirectory() as tmp:
            res_dup = build_artifacts(
                survey=self.survey,
                profile=dup_obs,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out",
            )
            self.assertEqual(res_dup["status"], "failed")
            self.assertTrue(any("重复套话" in e for e in res_dup["errors"]))
            self.assertTrue(any("内部重复引用" in e for e in res_dup["errors"]))

        # 8) Public profile sanitizes proper-noun prefix clusters, handles non-dict craft_cards cleanly,
        #    renders second_order_ai_slop & multi-paragraph blockquotes properly.
        with tempfile.TemporaryDirectory() as tmp:
            clean_res = build_artifacts(
                survey=self.survey,
                profile=make_valid_profile(self.windows_by_id),
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out_ok",
            )
            self.assertEqual(clean_res["status"], "passed", clean_res.get("errors"))
            pub_md = Path(clean_res["files"]["style_profile_md"]).read_text(encoding="utf-8")
            clusters = clean_res["style_profile"]["metrics"]["prose_texture_signals"].get("top_content_clusters", {})
            self.assertFalse(any("九霄寒" in k for k in clusters), f"Leaked prefix cluster: {clusters}")
            self.assertIn("纯汉字对话", pub_md)
            self.assertIn("二阶套路", pub_md)
            for ln in pub_md.splitlines():
                if ln.startswith("#### SA1"):
                    idx = pub_md.splitlines().index(ln)
                    block = pub_md.splitlines()[idx + 2 : idx + 5]
                    self.assertTrue(all(b.startswith(">") for b in block if b.strip()), block)

        bad_card_prof = copy.deepcopy(make_valid_profile(self.windows_by_id))
        bad_card_prof["craft_cards"] = ["not-a-dict"]
        with tempfile.TemporaryDirectory() as tmp:
            res_bad_card = build_artifacts(
                survey=self.survey,
                profile=bad_card_prof,
                windows_by_id=self.windows_by_id,
                sampled_text=self.sampled_text,
                out_dir=Path(tmp) / "out_bad_card",
            )
            self.assertEqual(res_bad_card["status"], "failed")


if __name__ == "__main__":
    unittest.main()
