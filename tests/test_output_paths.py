from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib.output_paths import existing_translation_versions, translation_versions_by_chapter  # noqa: E402


class TranslationVersionsTests(unittest.TestCase):
    def test_sammelabfrage_entspricht_einzelabfrage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            assembled = out / "assembled" / "stil"
            chapters = out / "chapters"
            assembled.mkdir(parents=True)
            chapters.mkdir()
            names = [
                (assembled, "001-translation-v2-stil.md"),
                (assembled, "001-translation-v10-stil.md"),
                (assembled, "001-translation-v1.md"),
                (assembled, "002-translation-v1-stil.md"),
                (assembled, "002-translation-v1-anderer.md"),
                (chapters, "001-translation-v3-stil.md"),
                (chapters, "001-translation-v3-anderer.md"),
                (chapters, "001-source.md"),
            ]
            for folder, name in names:
                (folder / name).write_text("x", encoding="utf-8")
            by_chapter = translation_versions_by_chapter(out, "stil")
            for chapter in ("001", "002", "003"):
                self.assertEqual(
                    by_chapter.get(chapter, []),
                    existing_translation_versions(out, chapter, "stil"),
                    chapter,
                )
            self.assertEqual(len(by_chapter["001"]), 4)


if __name__ == "__main__":
    unittest.main()
