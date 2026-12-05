import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import figure_reference_test as frt  # noqa: E402


class CommandTests(unittest.TestCase):
    def test_command_uses_chosen_model_size_and_quality(self):
        command = frt.build_command("hf", "ein Prompt")
        self.assertEqual(command[:4], ["hf", "generate", "create", "gpt_image_2_6"])
        self.assertEqual(command[command.index("--resolution") + 1], "1k")
        self.assertEqual(command[command.index("--quality") + 1], "medium")
        self.assertEqual(command[command.index("--aspect_ratio") + 1], "3:4")
        self.assertNotIn("--image", command)
        self.assertEqual(command[-2:], ["--wait", "--json"])

    def test_references_become_one_image_flag_each(self):
        command = frt.build_command("hf", "p", [Path("a.png"), Path("b.png")])
        self.assertEqual([command[i + 1] for i, v in enumerate(command) if v == "--image"], ["a.png", "b.png"])

    def test_image_suffix(self):
        self.assertEqual(frt.image_suffix(b"\x89PNG\r\n\x1a\nxx"), ".png")
        self.assertEqual(frt.image_suffix(b"\xff\xd8\xff"), ".jpg")


class SheetTests(unittest.TestCase):
    def test_existing_images_are_never_regenerated_and_sheet_lists_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "portraits").mkdir()
            (base / "portraits" / "peter.png").write_bytes(b"x")
            self.assertEqual(frt.generate_image("unused", base / "portraits" / "peter", "p"), base / "portraits" / "peter.png")
            page = frt.sheet_html(base, ["Peter", "Sofja"], ("002",))
            self.assertIn("portraits/peter.png", page)
            self.assertIn("Sofja: fehlt", page)
            self.assertIn("nur Text: fehlt", page)

    def test_chapters_stage_requires_portraits(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = {"id": "x"}
            original = frt.figure_looks_for
            frt.figure_looks_for = lambda _book: [("Peter", "a")]
            try:
                with self.assertRaises(SystemExit):
                    frt.stage_chapters("hf", book, Path(tmp))
            finally:
                frt.figure_looks_for = original


if __name__ == "__main__":
    unittest.main()
