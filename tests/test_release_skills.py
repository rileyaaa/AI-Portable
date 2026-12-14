"""Exercise clean customer skill sources without running any code pulled from a guide."""
from io import BytesIO
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

import yaml


ROOT = Path(__file__).absolute().parents[1]
GUIDES = ROOT / "ci/ai-release/skills"
NATIVE = {"browser-debug", "course-assistant", "mumu-adb", "pdf-library",
          "portable-ssh", "windows-desktop"}
OFFICE = {"docx", "pptx", "xlsx", "pdf"}


class CleanSkillTests(unittest.TestCase):
    def test_original_guides_and_synthetic_personal_override(self):
        spec = importlib.util.spec_from_file_location("skills", ROOT / "tool/antigravity-skills.py")
        skills = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(skills)
        self.assertEqual({p.name for p in GUIDES.iterdir()}, OFFICE)
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "移动 [clean]"
            source = package / "home/skills"
            for name in NATIVE | OFFICE:
                guide = (GUIDES if name in OFFICE else ROOT / "home/skills") / name / "SKILL.md"
                body = guide.read_text(encoding="utf-8")
                self.assertEqual(yaml.safe_load(body.split("---\n", 2)[1])["name"], name)
                if name in OFFICE:
                    self.assertIn("$env:ANTIGRAVITY_PORTABLE_ROOT", body)
                    # Google adapters translate Codex-only variable examples to
                    # $root. Dual-client checks must remain unchanged by that step.
                    self.assertEqual(body.replace("$env:CODEX_INSTALL_DIR", "$root"), body)
                    self.assertIn("GetEnvironmentVariable('CODEX_INSTALL_DIR', 'Process')", body)
                    self.assertIn("$codexRoot -and $env:ANTIGRAVITY_PORTABLE_ROOT", body)
                    self.assertNotIn("scripts/", body)
                (source / name).mkdir(parents=True)
                shutil.copyfile(guide, source / name / "SKILL.md")
            guides = skills.discover(source)
            self.assertEqual(set(guides), (NATIVE | OFFICE) - {"mumu-adb"})
            self.assertTrue(all(guides.values()))
            profile = package / "antigravity/home"
            target = profile / ".gemini/config/skills"
            personal = target / "antigravity-docx/SKILL.md"
            personal.parent.mkdir(parents=True)
            personal.write_bytes(b"My own guide")
            for _ in range(2):
                skills.sync(package, profile)
                self.assertEqual(personal.read_bytes(), b"My own guide")
                self.assertEqual(len(list(target.glob("*/SKILL.md"))), 9)

    def test_docx(self):
        from docx import Document
        f = BytesIO()
        doc = Document()
        doc.add_heading("Chapter 1", level=1)
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "表格"
        doc.save(f)
        reopened = Document(f)
        self.assertEqual(reopened.paragraphs[0].text, "Chapter 1")
        self.assertEqual(reopened.tables[0].cell(0, 0).text, "表格")

    def test_pptx(self):
        from pptx import Presentation
        f = BytesIO()
        slides = Presentation()
        slides.slides.add_slide(slides.slide_layouts[0]).shapes.title.text = "测试"
        slides.save(f)
        reopened = Presentation(f)
        self.assertEqual(len(reopened.slides), 1)
        self.assertEqual(reopened.slides[0].shapes.title.text, "测试")

    def test_xlsx(self):
        from openpyxl import load_workbook
        from xlsxwriter import Workbook
        f = BytesIO()
        with Workbook(f, {"in_memory": True}) as book:
            sheet = book.add_worksheet("合计")
            sheet.write_string("A1", "=not a formula")
            sheet.write_formula("A2", "=2+3", None, 5)
        self.assertEqual(load_workbook(f)["合计"]["A1"].data_type, "s")
        self.assertEqual(load_workbook(f)["合计"]["A2"].value, "=2+3")
        self.assertEqual(load_workbook(f, data_only=True)["合计"]["A2"].value, 5)

    def test_pdf(self):
        import pymupdf
        with pymupdf.open() as original:
            original.new_page().insert_text((50, 60), "sample")
            with pymupdf.open() as dest:
                dest.insert_pdf(original)
                data = dest.tobytes()
        with pymupdf.open(stream=data, filetype="pdf") as check:
            self.assertEqual(check.page_count, 1)
            self.assertEqual(check[0].get_text().strip(), "sample")
            self.assertGreater(check[0].get_pixmap().width, 0)


if __name__ == "__main__":
    unittest.main()
