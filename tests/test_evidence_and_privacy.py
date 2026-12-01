# -*- coding: utf-8 -*-
"""Tests for evidence verification, multi-era coverage, dedup, privacy, and copy detection."""
from __future__ import annotations

import copy
import unittest

from aps_core.evidence import verify_all_cards_evidence, verify_quote_in_corpus
from aps_core.privacy import (
    apply_desensitization,
    check_copy_risk,
    check_demo_originality,
    count_term,
    extract_watchlist,
    scan_public_json,
    scan_public_text,
)
from tests._fixtures import build_in_memory_survey, make_valid_profile


class EvidenceAndPrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = build_in_memory_survey()
        cls.survey = data["survey"]
        cls.windows_by_id = data["windows_by_id"]
        cls.sampled_text = data["sampled_text"]

    def test_quote_verification_relocation_and_era_rederivation(self):
        era_spans = self.survey["era_spans"]
        wids = sorted(self.windows_by_id.keys())
        last_wid = wids[-1]
        first_wid = wids[0]

        res = verify_quote_in_corpus(
            quote="他压低帽檐。转身。拔出短刀。半步前跨。第1步踩稳。",
            window_id=last_wid,
            windows_by_id=self.windows_by_id,
            sampled_text=self.sampled_text,
            era_spans=era_spans,
        )
        self.assertEqual(res["status"], "relocated")
        self.assertEqual(res["actual_era_id"], "ERA_1")

        self.assertEqual(
            verify_quote_in_corpus("他转身", first_wid, self.windows_by_id, self.sampled_text, era_spans)["status"],
            "rejected_too_short",
        )
        self.assertEqual(
            verify_quote_in_corpus("字" * 85, first_wid, self.windows_by_id, self.sampled_text, era_spans)["status"],
            "rejected_too_long",
        )

    def test_cross_era_and_three_era_global_coverage_and_no_duplicate_quotes(self):
        wids = sorted(self.windows_by_id.keys())
        first_wid = wids[0]
        last_wid = wids[-1]

        # 1) All cards limited to only ERA_1 + ERA_5 (2 eras < 3 required) -> blocked!
        two_era_profile = copy.deepcopy(make_valid_profile(self.windows_by_id))
        two_era_profile["craft_cards"][1]["evidence_refs"][1] = {
            "window_id": first_wid,
            "quote": "第1回他没有再解释，反手扣住窗框，借力翻上墙头",
            "era_id": "ERA_1",
            "note": "开篇翻墙动作段落。",
        }
        two_era_profile["craft_cards"][2]["evidence_refs"][0] = {
            "window_id": last_wid,
            "quote": "第15盏火折子亮了一瞬——灯油早已被人换成了冷水",
            "era_id": "ERA_5",
            "note": "尾期破折号突转物证。",
        }
        _cards, summary, errors, _ = verify_all_cards_evidence(
            cards=two_era_profile["craft_cards"],
            windows_by_id=self.windows_by_id,
            sampled_text=self.sampled_text,
            era_spans=self.survey["era_spans"],
            is_fallback=False,
        )
        self.assertEqual(len(summary["global_eras_covered"]), 2)
        self.assertTrue(any("全书跨期覆盖不足" in e for e in errors))

        # 2) Reusing exact same normalized quote across two cards -> blocked!
        dup_profile = copy.deepcopy(make_valid_profile(self.windows_by_id))
        dup_profile["craft_cards"][1]["evidence_refs"][0]["quote"] = dup_profile["craft_cards"][0]["evidence_refs"][0]["quote"]
        _c2, _s2, err_dup, _ = verify_all_cards_evidence(
            cards=dup_profile["craft_cards"],
            windows_by_id=self.windows_by_id,
            sampled_text=self.sampled_text,
            era_spans=self.survey["era_spans"],
            is_fallback=False,
        )
        self.assertTrue(any("重复引用了同一条原文证据" in e for e in err_dup))

    def test_watchlist_harvests_quoted_terms_and_ascii_word_boundary(self):
        self.assertEqual(count_term("scope=full_corpus", "corpus"), 0)
        self.assertEqual(count_term("title is corpus here", "corpus"), 1)

        watchlist = self.survey["watchlist"]
        quoted_terms = {w["term"] for w in watchlist if w["suggested_type"] == "quoted_term"}
        self.assertIn("守夜人", quoted_terms)

        # Also check explicit extract_watchlist call
        wl2 = extract_watchlist("", [], "作者甲", "书名乙", quoted_term_counts={"占卜家": 5, "偶发词": 1})
        terms2 = {w["term"] for w in wl2}
        self.assertIn("占卜家", terms2)
        self.assertNotIn("偶发词", terms2)

        leaks_json = scan_public_json(
            {"contract": {"positioning": "沈砚与守夜人在风雪镇夜行中的打斗"}, "meta": {"work_id": "WORK_123456"}},
            watchlist,
        )
        terms = {lk["term"] for lk in leaks_json}
        self.assertIn("沈砚", terms)
        self.assertIn("守夜人", terms)
        self.assertIn("风雪镇夜行", terms)

        leaks_md = scan_public_text("这是林墨的常用写法", watchlist)
        self.assertEqual(len(leaks_md), 1)
        self.assertEqual(apply_desensitization("沈砚对顾清说", {"沈砚": "主角", "顾清": "协作者"}), "主角对协作者说")

    def test_per_window_copy_risk_and_demo_originality(self):
        ref_windows = [w["text"] for w in self.windows_by_id.values()]
        late_excerpt = ref_windows[-1][:120]
        copy_res = check_copy_risk(late_excerpt + "附加句。" * 20, ref_windows)
        self.assertTrue(copy_res["is_copy_risk"])

        demo_res = check_demo_originality(
            "院里的石阶湿滑如一柄长刀的冷背，踩上去微微发沉。",
            ref_windows,
        )
        self.assertTrue(demo_res["is_copy_risk"])

    def test_copy_risk_after_4500_chars_and_outside_window_relocation(self):
        ref_windows = [w["text"] for w in self.windows_by_id.values()]
        # Append 120 chars verbatim reference AFTER char 5000 (past legacy 4500-char DP limit)
        filler = ("风雪吹过长街，青石板上落了半寸新雪，铁匠熄灭炉火回家。" * 220)[:5200]
        copied_tail = "".join(ref_windows[0].splitlines()[:6])
        res_late = check_copy_risk(filler + copied_tail, ref_windows)
        self.assertTrue(res_late["is_copy_risk"])
        self.assertGreaterEqual(res_late["longest_match"], 40)

        # Quote outside declared windows must NOT preserve false window_id as 'verified'
        unique_outside = "沈砚低声道：“这是独立于任何精读窗口之外的第999号暗号。”"
        augmented_sampled = self.sampled_text + "\n第99章 外章\n" + unique_outside + "\n"
        ev = verify_quote_in_corpus(
            window_id="W01",
            quote=unique_outside,
            windows_by_id=self.windows_by_id,
            sampled_text=augmented_sampled,
            era_spans=self.survey["era_spans"],
        )
        self.assertEqual(ev["status"], "relocated")
        self.assertNotEqual(ev["window_id"], "W01")


if __name__ == "__main__":
    unittest.main()
