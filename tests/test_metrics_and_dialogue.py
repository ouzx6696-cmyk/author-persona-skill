# -*- coding: utf-8 -*-
"""Tests for 7-dim metrics, strict quotes, concept-quote filtering, heading strip, and texture."""
from __future__ import annotations

import unittest

from aps_core.dialogue import DialogueAnalyzer, iter_quotes, strip_dialogues
from aps_core.metrics import analyze_text, build_cross_era_matrix, classify_trend, derive_natural_bands
from aps_core.rhetoric import count_similes, is_simile_sentence


class MetricsAndDialogueTests(unittest.TestCase):
    def test_strict_paired_quotes_and_concept_quote_filtering(self):
        # Nested quotes stay intact under strict pairing; short mid-sentence concept quote excluded from dialogue.
        text = (
            "第一章 概念引号测试\n"
            "他成为“占卜家”之后，便不再轻易相信“愚者”留下的口信。\n"
            '沈砚道："他说「别动」的时候，手里正握着钥匙。"\n'
            '“有。”\n'
            '“在哪？”\n'
        )
        raw_pairs = iter_quotes(text)
        self.assertEqual(len(raw_pairs), 5)
        self.assertIn("他说「别动」的时候", raw_pairs[2][2])

        res = DialogueAnalyzer().extract_dialogues(text)
        self.assertEqual(res["concept_quote_count"], 2)
        self.assertEqual(res["total_quotes"], 3)
        self.assertEqual(res["bare_dialogue_count"], 2)
        self.assertEqual(res["quoted_term_counts"].get("占卜家"), 1)

        # strip_dialogues preserves inline concept quotes in narration!
        stripped = strip_dialogues(text)
        self.assertIn("“占卜家”", stripped)
        self.assertNotIn("他说「别动」的时候", stripped)

    def test_headings_stripped_and_narration_pov_not_polluted(self):
        text = (
            "第1章 我是谁\n"
            '他推开木门，环顾四周。\n'
            '沈砚道："我早就说过，我不会走，我一定要留在这里！"\n'
            '他又向前走了一步，伸手扶住门框。\n'
            '顾清问道："我以为你已经忘了，我难道没提醒过你？"\n'
            '他摇了摇头，把桌上的油灯拧暗。\n'
        ) * 4
        metrics = analyze_text(text)
        nd = metrics["narration_and_description"]
        self.assertEqual(nd["pov_tendency"], "第三人称主导")
        self.assertEqual(nd["first_person_count"], 0)
        self.assertGreater(nd["third_person_count"], 0)
        # Heading "第1章 我是谁" was stripped before counting sentences/paragraphs
        self.assertEqual(metrics["text_summary"]["total_paragraphs"], 20)

    def test_prose_texture_signals_and_pure_stdlib_voiceprints(self):
        text = (
            "第一章 试探\n"
            "他心想此事未尝没有转机，却也颇为棘手，良久才迈开大步，风尘仆仆地赶回老宅。\n"
            "这玩意怎么这么磨蹭，难道大家啥都不知道吗，简直让人摸不着头脑呢。\n"
            "老宅院里青苔斑驳，门前石碑风化严重，走廊转角昏黄黯淡，四周一片寂静，让人心里直打鼓。\n"
            '沈砚道："先看锁眼，先看清楚再碰。"\n'
            '顾清问道："难道这里也有暗桩？"\n'
            '“有。”\n'
            "第二章 余波\n"
            '沈砚道："先看脚印，先看方向再追。"\n'
            '沈砚冷笑道："先看结果再说。"\n'
            '顾清问道："难道我们还要等？"\n'
            '顾清问道："难道没人守门？"\n'
        )
        metrics = analyze_text(text)
        pts = metrics["prose_texture_signals"]
        self.assertGreater(pts["four_char_phrase_density"], 0.0)
        self.assertGreater(pts["literary_particle_density"], 0.0)
        self.assertGreater(pts["colloquial_particle_density"], 0.0)
        self.assertGreater(pts["modal_ending_density"], 0.0)
        self.assertGreater(pts["long_comma_chain_ratio"], 0.0)
        self.assertGreater(pts["avg_clauses_per_sent"], 1.5)

        speakers = {sp["name"]: sp for sp in metrics["dialogue_ecology"]["high_confidence_speakers"]}
        self.assertIn("沈砚", speakers)
        self.assertIn("顾清", speakers)
        self.assertEqual(speakers["顾清"]["tone_type"], "疑问型")
        self.assertIn("先看", speakers["沈砚"]["opening_words"])

    def test_closing_quote_sentence_split_no_env_di_and_blacklist_masking(self):
        # Closing quote should NOT create 1-char orphan "”" sentences
        text = '“有。”\n“在哪？”\n他说道：“好，先走。”\n'
        m = analyze_text(text)
        self.assertEqual(m["text_summary"]["total_sentences"], 3)
        self.assertGreater(m["dialogue_ecology"]["pure_han_dialogue_ratio"], 0.2)

        # Grammatical particle "地" must NOT inflate env_count; "知道" before "说道" must NOT abort tag detection
        adv_text = '他慢慢地、轻轻地、缓缓地推开木门。\n他早就知道，轻声说道：“别动。”\n'
        m2 = analyze_text(adv_text)
        self.assertEqual(m2["narration_and_description"]["env_count"], 0)
        self.assertIn("说道", m2["dialogue_ecology"]["tag_frequencies"])

    def test_simile_guards_and_cross_era_matrix(self):
        self.assertFalse(is_simile_sentence("如果明天天气不好，我们就留下来"))
        self.assertFalse(is_simile_sentence("他十年如一日地练习基本功"))
        self.assertTrue(is_simile_sentence("院里的石阶湿滑如一柄长刀的冷背"))
        self.assertEqual(count_similes("如果下雨就不出门。石阶湿滑如一柄长刀的冷背。"), 1)

        self.assertEqual(classify_trend([1.0, 9.0, 1.0, 9.0]), "波动")
        self.assertEqual(classify_trend([10.0, 15.0, 20.0, 25.0]), "上升")
        self.assertEqual(classify_trend([25.0, 20.0, 15.0, 10.0]), "下降")
        self.assertEqual(classify_trend([20.0, 20.5, 19.8, 20.2]), "稳定")

        windows = [
            analyze_text("他推开门。风很冷。她问：\"是谁？\"\n"),
            analyze_text("他拔出刀。转身。刺出。墙角有影如长蛇。\n"),
            analyze_text("夜色沉沉。\"走吧。\"他点头道：\"快走。\"\n"),
        ]
        bands = derive_natural_bands(windows)
        self.assertIn("avg_sent_len", bands)
        self.assertIn("bare_dialogue_ratio", bands)

        windows[0]["era"] = "开头 (Begin)"
        windows[1]["era"] = "成熟 (Mature)"
        windows[2]["era"] = "结尾 (Ending)"
        matrix = build_cross_era_matrix(windows)
        self.assertEqual(matrix["era_count"], 3)
        self.assertEqual(len(matrix["dimensions"]), 6)

    def test_quoted_heading_clause_speaker_and_longest_first_mental_verbs(self):
        # Quoted chapter heading must NOT be counted as dialogue
        quoted_heading = "第1章 “血色黄昏”\n\n他推开铁门走进院子。\n"
        qm = analyze_text(quoted_heading)
        self.assertEqual(qm["dialogue_ecology"]["dialogue_ratio"], 0.0)
        self.assertEqual(qm["dialogue_ecology"]["pure_han_dialogue_ratio"], 0.0)

        # Clause-preceded speaker extraction (needs >=2 occurrences for candidate listing)
        dlg_text = (
            "他点点头，沈砚道：“走吧。”\n"
            "他放下茶杯，沈砚道：“别急。”\n"
            "“别动。”老周道：“快走。”\n"
        )
        dlg = DialogueAnalyzer().extract_dialogues(dlg_text)
        sp_names = {sp["name"] for sp in dlg["high_confidence_speakers"]} | set(dlg["low_confidence_candidates"])
        self.assertIn("沈砚", sp_names)
        self.assertIn("老周", sp_names)

        # Longest-first mental verb matching: "心想" must count as 1 (tying action "推" -> ratio=1.0 instead of 0.0)
        am_text = "他推开木门心想不对。\n"
        am = analyze_text(am_text)
        self.assertEqual(am["narration_and_description"]["action_mental_ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
