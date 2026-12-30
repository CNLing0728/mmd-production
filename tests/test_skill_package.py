#!/usr/bin/env python3
"""检查 skill 目录结构、frontmatter、资源引用、代码围栏和 CSV 列数。"""
from __future__ import annotations

import csv
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class SkillPackageTests(unittest.TestCase):
    def test_frontmatter_and_resources(self) -> None:
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---", 2)[1]
        self.assertRegex(front, r"(?m)^name: mmd-production\s*$")
        description = re.search(r"(?m)^description: (.+)$", front)
        self.assertIsNotNone(description)
        self.assertLess(len(description.group(1)), 1024)
        for rel in (
            "references/cloth-follow.md", "scripts/cloth_follow.py", "scripts/cloth_compare.py",
            "templates/cloth-zones.json", "scripts/cloth_shape.py",
            "templates/cloth-follow.json", "templates/cloth-anchor.json", "tests/test_cloth_follow.py",
            "references/native-mmd.md", "references/modeling.md",
            "references/rendering.md", "references/blender-pipeline.md",
            "references/troubleshooting.md", "references/sources.md",
            "references/ai-execution.md", "scripts/mmd_audit.py",
            "scripts/mmd_agent.py", "tests/test_mmd_audit.py",
            "tests/test_mmd_agent.py", "tests/test_interop.py", "tests/test_merged_tools.py",
            "tests/test_codex.py", "tests/test_vmd_edit.py", "tests/test_delivery.py",
            "scripts/blender_common.py", "scripts/blender_review.py", "scripts/blender_stage.py",
            "scripts/mmd_probe.py", "scripts/vmd_keys.py", "agents/openai.yaml",
            "references/assets.md", "references/blender.md", "references/tools.md",
            "references/output.md", "references/vmd.md", "templates/run-report.json",
            "references/practical-handbook.md", "references/motion-direction.md",
            "references/pmx-bone-reference.md", "references/advanced-rendering-presets.md",
            "references/advanced-blender-npr-bridge.md",
            "references/advanced-engines-web.md", "references/advanced-ai-restyle.md",
            "scripts/vmd_toolkit.py", "scripts/pmx_inspector.py",
            "scripts/vmd_edit.py", "scripts/mmd_delivery.py",
            "scripts/hair_rig.py", "scripts/hair_motion.py", "scripts/vmd_hair.py",
            "scripts/hair_editor.py", "scripts/hair_mesh.py", "tests/test_hair.py",
            "references/hair.md", "references/game-rigging.md",
            "scripts/blender_rig_audit.py", "references/rig-audit.md", "examples/rig-lab.html",
            "tests/test_hair_controls.py", "tests/test_hair_mesh.py", "tests/test_rig_audit.py",
            "scripts/mmd_tools.ps1", "scripts/blender_mmd_pipeline.py",
            "examples/web_babylon_mmd_template.html", "examples/README.md",
            "templates/project-brief.md", "templates/asset-manifest.csv",
            "templates/shotlist.csv", "templates/credits-and-licenses.md",
        ):
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_request_boundaries_are_explicit(self):
        doc=(ROOT/"SKILL.md").read_text(encoding="utf8")
        intro=doc.split("---",2)[1]
        for scope in ("三维人形","Blender/FBX","统计学 MMD","普通二维分镜"):
            self.assertIn(scope,intro)
        for tokens in (("只查原因","不改模型"),("只预检 VMD","mmd_probe.py","不写"),
                       ("同材质","左右袖","dominant_bones"),("至少留 2 mm","--min-clearance-mm 2","unknown")):
            self.assertTrue(any(all(t in line for t in tokens) for line in doc.splitlines()),tokens)

    def test_markdown_code_fences_balanced(self) -> None:
        md = [ROOT / "SKILL.md", *sorted((ROOT / "references").glob("*.md")),
              *sorted((ROOT / "templates").glob("*.md"))]
        for path in md:
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("```") % 2, 0, str(path))
            self.assertEqual(text.count("~~~") % 2, 0, str(path))
            self.assertNotIn("\ufffd", text, str(path))

    def test_csv_shapes(self) -> None:
        for name, expected_rows, expected_cols in (
            ("asset-manifest.csv", 8, 13), ("shotlist.csv", 6, 13)
        ):
            path = ROOT / "templates" / name
            with path.open(encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(len(rows), expected_rows, name)
            self.assertTrue(all(len(row) == expected_cols for row in rows), name)

    def test_source_provenance_and_merged_references(self) -> None:
        source = (ROOT / "references" / "sources.md").read_text(encoding="utf-8")
        for url in ("https://github.com/MMD-Blender/blender_mmd_tools/",
                    "https://sites.google.com/view/vpvp/", "https://github.com/dskjal/OpenMMD/"):
            self.assertIn(url, source)
        for path in ("practical-handbook.md", "ai-execution.md", "troubleshooting.md"):
            self.assertIn(f"]({path})", source)
            self.assertTrue((ROOT / "references" / path).is_file())

    def test_empty_report(self) -> None:
        report = json.loads((ROOT / "templates/run-report.json").read_text(encoding="utf-8"))
        self.assertEqual("partial", report["status"])
        self.assertEqual([], report["evidence"])
        self.assertEqual([], report["deliverables"])
        self.assertTrue(all(v is None for v in report["versions"].values()))

    def test_relative_markdown_links_exist(self) -> None:
        md_files = [ROOT / "SKILL.md", *sorted((ROOT / "references").glob("*.md")),
                    ROOT / "examples" / "README.md", *sorted((ROOT / "templates").glob("*.md"))]
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for path in md_files:
            text = path.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                target = target.strip()
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                clean = target.split("#", 1)[0].split("?", 1)[0]
                if not clean:
                    continue
                resolved = (path.parent / clean).resolve()
                self.assertTrue(resolved.is_relative_to(ROOT), target)
                self.assertTrue(resolved.exists(), f"{path.name}: broken local link {target}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
