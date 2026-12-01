# -*- coding: utf-8 -*-
"""Tests for io_corpus and sampler (headings, Arc-Block sampling, regular slices, 8 focus modes)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aps_core.io_corpus import build_chapter_index, filter_noise, read_text_file, strip_chapter_headings
from aps_core.sampler import (
    build_reading_windows,
    build_regular_metric_slices,
    create_reading_plan,
    slice_corpus,
)
from tests._fixtures import generate_synthetic_novel


class IoCorpusTests(unittest.TestCase):
    def test_encoding_detection_utf8_bom_gbk_and_binary_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            p_utf8 = tdir / "u8.txt"
            p_utf8.write_text("第一章 测试\n正文内容。", encoding="utf-8")
            txt, enc = read_text_file(p_utf8)
            self.assertEqual(enc, "utf-8")
            self.assertIn("正文内容", txt)

            p_bom = tdir / "bom.txt"
            p_bom.write_bytes(b"\xef\xbb\xbf" + "第一章 带BOM".encode("utf-8"))
            txt_bom, enc_bom = read_text_file(p_bom)
            self.assertEqual(enc_bom, "utf-8-sig")
            self.assertTrue(txt_bom.startswith("第一章"))

            p_gbk = tdir / "gbk.txt"
            p_gbk.write_bytes("第二章 中文编码测试\n他推开门。".encode("gbk"))
            txt_gbk, enc_gbk = read_text_file(p_gbk)
            self.assertIn(enc_gbk, ("gb18030", "gbk"))
            self.assertIn("中文编码测试", txt_gbk)

            p_bin = tdir / "bad.bin"
            p_bin.write_bytes(b"\x00\x01\x02\xff\xfe\xfd\x80\x81")
            with self.assertRaises(UnicodeError):
                read_text_file(p_bin)

    def test_noise_filter_chapter_index_and_strip_headings(self):
        raw = generate_synthetic_novel(num_chapters=12)
        clean, ratio, stats = filter_noise(raw)
        self.assertGreater(ratio, 0.0)
        self.assertNotIn("求月票", clean)
        self.assertNotIn("本章完", clean)
        self.assertGreater(stats["categories"]["platform_notes"], 0)
        self.assertGreater(stats["categories"]["watermarks"], 0)

        chapters, is_fallback = build_chapter_index(clean)
        self.assertFalse(is_fallback)
        self.assertEqual(len(chapters), 12)
        self.assertEqual(chapters[0]["chapter_id"], "C0001")

        body_only = strip_chapter_headings(clean)
        self.assertNotIn("第1章 山风穿巷", body_only)
        self.assertIn("第1夜他推开木门", body_only)

    def test_fallback_virtual_chapters(self):
        plain = "他走在夜色里，风声不断。\n" * 400
        chapters, is_fallback = build_chapter_index(plain, fallback_chunk_size=1200)
        self.assertTrue(is_fallback)
        self.assertGreaterEqual(len(chapters), 2)
        self.assertTrue(chapters[0]["title"].startswith("分段_"))


class SamplerTests(unittest.TestCase):
    def test_arc_block_sampling_regular_slices_and_eight_focuses(self):
        # 30 chapters with tight budget -> triggers Arc-Block sampling
        raw = generate_synthetic_novel(num_chapters=30)
        clean, _, _ = filter_noise(raw)
        chapters, is_fallback = build_chapter_index(clean)
        plan = create_reading_plan(clean, chapters, budget_chars=30000, is_fallback=is_fallback)
        self.assertEqual(plan["era_count"], 5)
        sampled_idxs = [c["chapter_idx"] for c in plan["sampled_chapters"]]
        # Verify contiguous chapters exist inside sampled blocks (e.g. 0 and 1 adjacent)
        self.assertIn(0, sampled_idxs)
        self.assertIn(1, sampled_idxs)

        windows = build_reading_windows(plan["sampled_text"], plan["sampled_chapters"], target_windows=8)
        self.assertGreaterEqual(len(windows), 5)
        self.assertLessEqual(len(windows), 10)
        self.assertEqual(windows[0]["window_id"], "W01")

        reg_slices = build_regular_metric_slices(plan["sampled_text"], slice_chars=2500, max_slices=10)
        self.assertGreaterEqual(len(reg_slices), 3)

        for focus in (
            "dialogue", "action", "ending", "opening",
            "simile", "short_burst", "long_sentence", "monologue",
        ):
            slices = slice_corpus(
                plan["sampled_text"],
                plan["sampled_chapters"],
                focus=focus,
                limit=2,
            )
            self.assertGreaterEqual(len(slices), 1, f"focus={focus} returned empty")
            self.assertEqual(slices[0]["focus"], focus)

        era3_slices = slice_corpus(
            plan["sampled_text"],
            plan["sampled_chapters"],
            era_id="ERA_3",
            limit=2,
        )
        self.assertTrue(all(s["era_id"] == "ERA_3" for s in era3_slices))


if __name__ == "__main__":
    unittest.main()
