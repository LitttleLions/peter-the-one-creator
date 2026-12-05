import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import figure_cards as cli  # noqa: E402
import generate_illustration as gi  # noqa: E402
from lib.book_project import write_yaml  # noqa: E402
from lib.figure_cards import list_cards, reference_note, select_cards, slug  # noqa: E402
from lib.illustration_vignette import Figure, Vignette  # noqa: E402

ENTRIES = [
    {"target": "Peter", "aliases": ["Pjotr"], "type": "person", "visual": "lockig"},
    {"target": "Sofja", "type": "person", "visual": "volles Gesicht"},
    {"target": "Alexei", "type": "person", "visual": "spitzes Kinn"},
    {"target": "Moskau", "type": "place"},
]


def touch(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")


class SelectCardsTests(unittest.TestCase):
    def test_cards_follow_figure_order_without_duplicates_and_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            touch(root / "assets" / "figures", "peter.png", "sofja.jpg", "alexei.png")
            chosen = select_cards(root, ENTRIES, ["Sofja", "Pjotr", "Peter", "Alexei", "Niemand"], limit=3)
            self.assertEqual([name for name, _ in chosen], ["Sofja", "Pjotr", "Alexei"])
            self.assertEqual([p.name for _, p in chosen], ["sofja.jpg", "peter.png", "alexei.png"])

    def test_figure_without_card_and_missing_folder_give_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(select_cards(root, ENTRIES, ["Peter"]), [])
            touch(root / "assets" / "figures", "peter.png")
            self.assertEqual(select_cards(root, ENTRIES, ["Sofja"]), [])

    def test_reference_note_numbers_images_from_offset(self):
        note = reference_note(["Peter", "Sofja"], 2)
        self.assertIn("Gesichter der Figuren folgen den Referenzbildern: Bild 2 ist Peter, Bild 3 ist Sofja.", note)
        self.assertIn("Kleidung und Alter richten sich nach der Szene.", note)
        self.assertIn("unbeschriftete Flächen", note)

    def test_png_wins_over_jpg_for_same_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            touch(root / "assets" / "figures", "peter.jpg", "peter.png")
            self.assertEqual(list_cards(root)["peter"].suffix, ".png")


class StageTests(unittest.TestCase):
    def make(self, root: Path) -> None:
        folder = root / "assets" / "figures"
        touch(folder, "peter.png", "peter-jung.png", "sofja.png")
        (folder / "stages.yaml").write_text(
            "peter-jung:\n  figure: Peter\n  from: '001'\n  to: '003'\n", encoding="utf-8"
        )

    def test_stage_card_replaces_general_card_only_in_its_chapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make(root)
            names = ["Peter", "Sofja"]
            for chapter, expected in (("002", "peter-jung.png"), ("003", "peter-jung.png"),
                                      ("004", "peter.png"), ("18", "peter.png"), (None, "peter.png")):
                chosen = dict(select_cards(root, ENTRIES, names, chapter=chapter))
                self.assertEqual(chosen["Peter"].name, expected, chapter)
                self.assertEqual(chosen["Sofja"].name, "sofja.png")

    def test_only_staged_card_never_used_without_matching_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            touch(root / "assets" / "figures", "peter-jung.png")
            (root / "assets" / "figures" / "stages.yaml").write_text(
                "peter-jung: {figure: Peter, from: '001', to: '003'}\n", encoding="utf-8"
            )
            self.assertEqual(select_cards(root, ENTRIES, ["Peter"], chapter="007"), [])
            self.assertEqual(select_cards(root, ENTRIES, ["Peter"], chapter="001")[0][1].name, "peter-jung.png")


class AdoptTests(unittest.TestCase):
    def test_adopt_copies_only_missing_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "book"
            base = Path(tmp) / "test"
            touch(base / "portraits", "peter.png", "sofja.png")
            touch(root / "assets" / "figures", "peter.png")
            copied = cli.adopt_test_portraits(root, base)
            self.assertEqual([p.name for p in copied], ["sofja.png"])


class ExecutableTests(unittest.TestCase):
    def test_env_override_wins_when_file_exists(self):
        import os
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "hf.exe"
            binary.write_bytes(b"x")
            with patch.dict(os.environ, {"HIGGSFIELD_BIN": str(binary)}):
                self.assertEqual(gi.higgsfield_executable(), str(binary))
            with patch.dict(os.environ, {"HIGGSFIELD_BIN": str(Path(tmp) / "fehlt.exe")}):
                self.assertNotEqual(gi.higgsfield_executable(), str(Path(tmp) / "fehlt.exe"))


class PromptIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old_root = gi.REPO_ROOT
        gi.REPO_ROOT = self.root
        self.addCleanup(lambda: setattr(gi, "REPO_ROOT", self.old_root))
        self.book_root = self.root / "books" / "b"
        write_yaml(self.book_root / "book.yaml", {
            "id": "b", "title": "B", "author": "A", "source_path": "source/b.rtf", "source_lang": "ru",
            "target_lang": "de", "style_mode": "stil-01", "names_file": "books/b/names.yaml",
            "higgsfield": {"figure_cards": True},
        })
        (self.book_root / "names.yaml").write_text("", encoding="utf-8")
        scene = self.book_root / "work" / "scenes" / "de" / "stil-01" / "001" / "scene-01.md"
        scene.parent.mkdir(parents=True)
        scene.write_text("Peter und Sofja standen am Ufer.", encoding="utf-8")
        touch(self.book_root / "assets" / "figures", "peter.png", "sofja.png")

    def vignette(self):
        return Vignette(
            chapter="001", moment="Peter und Sofja am Ufer", figures=[Figure(name="Peter"), Figure(name="Sofja")],
            props=[], composition="medium shot", source="heuristic", text_sha256="x",
        )

    def test_vignette_prompt_names_cards_after_figures(self):
        book = {"id": "b", "book_root": "books/b"}
        request = gi.IllustrationRequest(
            book_id="b", chapter_id="001", scene_number=None, style="stil-01", kind="chapter",
            model="gpt_image_2_6", moodboard="", images=(), no_reference=False, aspect_ratio="3:4",
            quality="1k", overwrite=False,
        )
        prompt = gi.build_vignette_prompt(book, request, self.vignette(), ["Peter", "Sofja"], 1)
        self.assertIn("Bild 1 ist Peter, Bild 2 ist Sofja", prompt)
        self.assertLess(prompt.index("Figuren:"), prompt.index("Bild 1 ist Peter"))
        plain = gi.build_vignette_prompt(book, request, self.vignette())
        self.assertNotIn("Referenzbildern", plain)


if __name__ == "__main__":
    unittest.main()
