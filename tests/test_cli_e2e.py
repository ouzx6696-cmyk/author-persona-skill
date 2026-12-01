# -*- coding: utf-8 -*-
"""End-to-end CLI tests (v13.1 6-phase workflow, export-pack, baseline convergence) & Skill hygiene."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APS_CLI = ROOT / "scripts" / "aps.py"


def _run_aps(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-W", "error::SyntaxWarning", str(APS_CLI), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class CliEndToEndTests(unittest.TestCase):
    def test_full_five_phase_cli_workflow_with_baseline(self):
        from tests._fixtures import (
            AUTHOR_NAME,
            WORK_TITLE,
            generate_synthetic_novel,
            make_matching_trial_text,
            make_unstyled_baseline_trial,
            make_valid_profile,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            corpus_path = tdir / "novel.txt"
            corpus_path.write_text(generate_synthetic_novel(num_chapters=15), encoding="utf-8")
            work_dir = tdir / "work"
            out_dir = tdir / "out"

            # Phase 1: survey
            p1 = _run_aps(
                "survey", str(corpus_path),
                "--work-dir", str(work_dir),
                "--author", AUTHOR_NAME,
                "--title", WORK_TITLE,
                "--json",
                cwd=tdir,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            survey_summary = json.loads(p1.stdout)
            self.assertEqual(survey_summary["status"], "ok")
            survey = json.loads((work_dir / "survey.json").read_text(encoding="utf-8"))
            self.assertEqual(survey["survey_schema_version"], "13.0")
            self.assertIn("prose_texture_signals", survey["metrics"])
            self.assertIn("stylometry", survey)
            self.assertIn("slop_baseline", survey)
            self.assertGreaterEqual(len(survey.get("structural_skeletons") or []), 1)

            # Phase 2: slice (including monologue/opening focuses)
            p2 = _run_aps("slice", str(work_dir), "--focus", "monologue", "--limit", "2", "--json", cwd=tdir)
            self.assertEqual(p2.returncode, 0, p2.stderr)
            slices = json.loads(p2.stdout)
            self.assertEqual(len(slices), 2)
            self.assertEqual(slices[0]["focus"], "monologue")

            # Phase 3 + 4: write v13.0 profile.json & build
            windows_by_id = {
                w["window_id"]: {**w, "text": Path(w["file"]).read_text(encoding="utf-8")}
                for w in survey["windows"]
            }
            profile_path = work_dir / "profile.json"
            profile_path.write_text(
                json.dumps(make_valid_profile(windows_by_id), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            p4 = _run_aps(
                "build", str(work_dir),
                "--profile", str(profile_path),
                "--out-dir", str(out_dir),
                cwd=tdir,
            )
            self.assertEqual(p4.returncode, 0, p4.stderr)
            self.assertTrue((out_dir / "style_profile.md").exists())
            self.assertTrue((out_dir / "style_profile.json").exists())
            self.assertTrue((out_dir / "private" / "evidence_ledger.json").exists())

            # Phase 5a: persona
            persona_path = out_dir / "persona.md"
            p5a = _run_aps(
                "persona", str(out_dir / "style_profile.json"),
                "--scene", "dialogue",
                "--out", str(persona_path),
                cwd=tdir,
            )
            self.assertEqual(p5a.returncode, 0, p5a.stderr)
            persona_txt = persona_path.read_text(encoding="utf-8")
            self.assertIn("对白博弈模式", persona_txt)
            self.assertIn("整段综合风格锚点范文", persona_txt)

            # Phase 5b: calibrate with --baseline
            trial_path = tdir / "trial.txt"
            trial_path.write_text(make_matching_trial_text(), encoding="utf-8")
            baseline_path = tdir / "baseline.txt"
            baseline_path.write_text(make_unstyled_baseline_trial(), encoding="utf-8")
            cal_json = out_dir / "cal.json"
            p5b = _run_aps(
                "calibrate",
                "--profile-json", str(out_dir / "style_profile.json"),
                "--trial", str(trial_path),
                "--baseline", str(baseline_path),
                "--work-dir", str(work_dir),
                "--out", str(cal_json),
                cwd=tdir,
            )
            self.assertEqual(p5b.returncode, 0, p5b.stderr + "\n" + p5b.stdout)
            cal_data = json.loads(cal_json.read_text(encoding="utf-8"))
            self.assertEqual(cal_data["status"], "passed")
            self.assertGreaterEqual(cal_data["baseline_summary"]["closer_count"], 3)
            self.assertTrue(cal_data["stylometry_audit"]["available"])

            # Phase 5b Round 2 with --prev
            cal_r2 = out_dir / "cal_r2.json"
            p5b2 = _run_aps(
                "calibrate",
                "--profile-json", str(out_dir / "style_profile.json"),
                "--trial", str(trial_path),
                "--prev", str(cal_json),
                "--work-dir", str(work_dir),
                "--out", str(cal_r2),
                cwd=tdir,
            )
            self.assertEqual(p5b2.returncode, 0, p5b2.stderr)
            cal_r2_data = json.loads(cal_r2.read_text(encoding="utf-8"))
            self.assertIsNotNone(cal_r2_data["convergence_delta"])

            # Phase 6: export-skill
            skill_out = tdir / "cold-tactical-writer"
            p6 = _run_aps(
                "export-skill",
                str(out_dir / "style_profile.json"),
                "--out-dir", str(skill_out),
                "--name", "cold-tactical-writer",
                "--title", "冷硬战术派",
                "--json",
                cwd=tdir,
            )
            self.assertEqual(p6.returncode, 0, p6.stderr)
            exp_info = json.loads(p6.stdout)
            self.assertEqual(exp_info["status"], "exported")
            self.assertTrue((skill_out / "SKILL.md").exists())
            self.assertTrue((skill_out / "scripts" / "check_style.py").exists())

            # Phase 6b: export-pack --format fanqie (+ overwrite guard & --force)
            pack_out = tdir / "fanqie_pack"
            p6b = _run_aps(
                "export-pack",
                str(out_dir / "style_profile.json"),
                "--format", "fanqie",
                "--out-dir", str(pack_out),
                "--title", "冷硬战术流",
                "--json",
                cwd=tdir,
            )
            self.assertEqual(p6b.returncode, 0, p6b.stderr)
            self.assertTrue((pack_out / "设定" / "style_gate.json").exists())

            p6b_dup = _run_aps(
                "export-pack",
                str(out_dir / "style_profile.json"),
                "--format", "fanqie",
                "--out-dir", str(pack_out),
                cwd=tdir,
            )
            self.assertEqual(p6b_dup.returncode, 1)

            # Invalid --limit on slice fails cleanly
            p_bad_slice = _run_aps("slice", str(work_dir), "--limit", "0", cwd=tdir)
            self.assertEqual(p_bad_slice.returncode, 1)

            # Negative CLI exit code on invalid profile
            bad_profile = work_dir / "bad_profile.json"
            bad_profile.write_text('{"schema_version": "13.0"}', encoding="utf-8")
            p_bad = _run_aps(
                "build", str(work_dir),
                "--profile", str(bad_profile),
                "--out-dir", str(tdir / "bad_out"),
                cwd=tdir,
            )
            self.assertEqual(p_bad.returncode, 1)

    def test_skill_specification_and_repository_hygiene(self):
        skill_md = ROOT / "SKILL.md"
        self.assertTrue(skill_md.exists())
        text = skill_md.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 160)
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: author-persona-skill", text)
        self.assertIn("description:", text)

        for target in re.findall(r"\]\((\./[^)]+)\)", text):
            resolved = (ROOT / target).resolve()
            self.assertTrue(resolved.exists(), f"Broken SKILL.md link: {target}")

        for obsolete in ("libs", "manifest.yaml", "pyproject.toml", "build_backend.py", "__init__.py"):
            self.assertFalse((ROOT / obsolete).exists(), f"Legacy path still present: {obsolete}")


if __name__ == "__main__":
    unittest.main()
