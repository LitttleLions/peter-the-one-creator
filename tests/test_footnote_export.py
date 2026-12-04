from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import export_manuscript as export  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.edition import load_edition  # noqa: E402

TEXT = "Los stand am Tor.\n\nEr sah drei Werst weit zur Petrowski-Insel.\n\nGussew kam mit einer Papyrossa."


def make_chapter(text: str = TEXT) -> export.ChapterExport:
    return export.ChapterExport(
        chapter_id="001", title="Kapitel 1",
        scenes=[export.SceneExport(number=1, text=text)], missing=[], ru_count=1, de_count=1,
    )


def meta_with(enabled: bool = True, glossary: bool = False) -> dict:
    return {
        "title": "Aelita",
        "front_matter": {
            "cover_in_body": False, "description_page": False, "title_page": False, "imprint_page": False,
            "summary_page": False, "author_bio_page": False, "toc_page": False, "imprint": False,
        },
        "edition": load_edition({"modules": {"footnotes": {"enabled": enabled, "glossary": glossary}}}),
    }


def write_enrichment(root: Path, notes: list[dict], style: str = "s") -> None:
    folder = root / "enrichment" / style
    folder.mkdir(parents=True, exist_ok=True)
    enrichment = ef.EnrichmentFile(chapter="001", style=style, text_sha256="x", source="openrouter", footnotes=notes)
    (folder / "001.json").write_text(json.dumps(enrichment.to_dict()), encoding="utf-8")


def approved_notes() -> list[dict]:
    scenes = {1: ef.scene_paragraphs(TEXT)}
    valid, _ = ef.validate_footnotes(
        [
            {"scene": 1, "paragraph": 2, "phrase": "Werst", "note": "Wegemaß, etwa 1,07 km. Mit <b> & * Zeichen.", "type": "unit"},
            {"scene": 1, "paragraph": 3, "phrase": "Papyrossa", "note": "Russische Zigarette mit Pappmundstück.", "type": "culture"},
        ],
        scenes, cap=9,
    )
    notes = ef.number_footnotes("001", valid)
    notes[0]["status"] = "approved"
    return notes  # zweite bleibt proposed


class PlanForExportTests(unittest.TestCase):
    def plan(self, root: Path, enabled: bool = True):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            plan = export.footnote_plan_for_export(meta_with(enabled), root, "s", [make_chapter()])
        return plan, err.getvalue()

    def test_modul_aus_gibt_nichts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            write_enrichment(Path(tmp), approved_notes())
            plan, _ = self.plan(Path(tmp), enabled=False)
        self.assertIsNone(plan)

    def test_ohne_freigabe_gibt_nichts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            notes = approved_notes()
            notes[0]["status"] = "proposed"
            write_enrichment(Path(tmp), notes)
            plan, _ = self.plan(Path(tmp))
        self.assertIsNone(plan)

    def test_nur_freigegebene_und_warnung_bei_veraltetem_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            write_enrichment(Path(tmp), approved_notes())
            plan, err = self.plan(Path(tmp))
            self.assertEqual([n["phrase"] for n in plan.applied], ["Werst"])
            self.assertEqual(err, "")
            err2 = io.StringIO()
            with contextlib.redirect_stderr(err2):
                gone = export.footnote_plan_for_export(meta_with(), Path(tmp), "s", [make_chapter(TEXT.replace("Werst", "Meilen"))])
        self.assertIsNone(gone)
        self.assertIn("Hinweis Fußnoten", err2.getvalue())


class MarkdownTests(unittest.TestCase):
    def md(self, root: Path, plan) -> str:
        return export.render_export_markdown(
            [make_chapter()], meta=meta_with(), style="s", scope="book", partial=False,
            cover_ref=None, markdown_path=root / "work" / "export.md", footnotes=plan,
        )

    def test_marker_und_definition_am_kapitelende(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_enrichment(root, approved_notes())
            plan = export.footnote_plan_for_export(meta_with(), root, "s", [make_chapter()])
            text = self.md(root, plan)
        self.assertIn("drei Werst[^fn_001_01] weit", text)
        self.assertNotIn("Papyrossa[^", text)
        self.assertIn(r"[^fn_001_01]: Wegemaß, etwa 1,07 km. Mit \<b\> \& \* Zeichen.", text)
        self.assertLess(text.index("Papyrossa."), text.index("[^fn_001_01]:"))

    def test_ohne_plan_ist_die_ausgabe_unveraendert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.md(root, None), self.md(root, ef.FootnotePlan()))
            self.assertNotIn("[^", self.md(root, None))


class PdfHtmlTests(unittest.TestCase):
    def html(self, root: Path, plan, chapters=None) -> str:
        return export.render_pdf_html(
            chapters or [make_chapter()], meta=meta_with(), style="s", scope="book", partial=False,
            cover_path=root / "cover.jpg", html_path=root / "work" / "e.html", css_path=root / "work" / "e.css",
            include_cover=False, footnotes=plan,
        )

    def plan(self, root: Path):
        write_enrichment(root, approved_notes())
        return export.footnote_plan_for_export(meta_with(), root, "s", [make_chapter()])

    def test_noten_am_kapitelende_im_kapitel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            text = self.html(root, self.plan(root))
        self.assertIn('Werst<sup class="noteref"><a href="#fn-fn_001_01" id="fnref-fn_001_01">1</a></sup>', text)
        self.assertNotIn("Papyrossa<sup", text)
        notes = text.index('<section class="chapter-notes">')
        self.assertGreater(notes, text.index("Papyrossa."))
        self.assertEqual(text.count("</section>", notes), 2)  # Notenblock und Kapitel schliessen danach
        self.assertLess(notes, text.rindex("</section>"))
        self.assertIn('<ol start="1">', text)
        self.assertIn('<li id="fn-fn_001_01">Wegemaß, etwa 1,07 km. Mit &lt;b&gt; &amp; * Zeichen.</li>', text)
        self.assertIn('<p class="chapter-notes-title">Anmerkungen</p>', text)
        self.assertNotRegex(text, r"<h\d[^>]*>Anmerkungen")

    def test_ohne_plan_keine_noten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = self.html(Path(tmp), None)
        self.assertNotIn("chapter-notes", text.replace(".chapter-notes", ""))
        self.assertNotIn("noteref", text)

    def test_marker_ueberleben_den_markdown_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self.plan(root)
            with unittest.mock.patch.dict(sys.modules, {"markdown": None}):
                text = self.html(root, plan)
        self.assertIn('<sup class="noteref"><a href="#fn-fn_001_01"', text)
        self.assertNotIn("&lt;sup", text)

    def test_css_kennt_noten_in_a5_und_paperback(self) -> None:
        from lib.print_css import build_paperback_css
        from lib.print_spec import PrintSpec

        with tempfile.TemporaryDirectory() as tmp:
            a5 = export.write_pdf_css(Path(tmp) / "a5.css").read_text(encoding="utf-8")
            paperback = build_paperback_css(PrintSpec.from_dict({}, REPO_ROOT), Path(tmp) / "p.css", 80)
        for css in (a5, paperback):
            self.assertIn(".chapter-notes", css)
            self.assertIn("sup.noteref", css)


class DocxTests(unittest.TestCase):
    def texts(self, root: Path, plan) -> list[str]:
        from docx import Document

        out = root / "out.docx"
        export.write_docx(
            out, [make_chapter()], meta_with(), style="s", scope="book", partial=False,
            cover_path=root / "cover.jpg", footnotes=plan,
        )
        return [p.text for p in Document(str(out)).paragraphs]

    def test_hochgestellte_ziffer_und_liste_am_kapitelende(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_enrichment(root, approved_notes())
            plan = export.footnote_plan_for_export(meta_with(), root, "s", [make_chapter()])
            texts = self.texts(root, plan)
        joined = "\n".join(texts)
        self.assertIn("drei Werst¹ weit", joined)
        self.assertNotIn("Papyrossa¹", joined)
        self.assertEqual(texts[-1][:2], "1 ")
        self.assertIn("Wegemaß, etwa 1,07 km.", texts[-1])
        self.assertEqual(texts[-2], "Anmerkungen")

    def test_ohne_plan_keine_noten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            texts = self.texts(Path(tmp), None)
        self.assertNotIn("Anmerkungen", "\n".join(texts))


@unittest.skipUnless(shutil.which("pandoc") or export.find_pandoc(), "Pandoc nicht installiert")
class EpubTests(unittest.TestCase):
    def test_epub_hat_echte_fussnoten(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_enrichment(root, approved_notes())
            chapters = [make_chapter()]
            plan = export.footnote_plan_for_export(meta_with(), root, "s", chapters)
            work = root / "work"
            work.mkdir()
            cover = work / "cover.jpg"
            Image.new("RGB", (60, 90), "white").save(cover)
            md_path = work / "book.md"
            md_path.write_text(
                export.render_export_markdown(
                    chapters, meta=meta_with(), style="s", scope="book", partial=False,
                    cover_ref=export.markdown_image_path(cover, md_path), markdown_path=md_path, footnotes=plan,
                ),
                encoding="utf-8",
            )
            epub = root / "book.epub"
            export.write_epub(epub, md_path, cover, meta_with())
            errors, _warnings = export.check_epub(epub)
            with zipfile.ZipFile(epub) as archive:
                xhtml = "\n".join(
                    archive.read(name).decode("utf-8") for name in archive.namelist() if name.endswith(".xhtml")
                )
        self.assertEqual(errors, [])
        self.assertIn('epub:type="noteref"', xhtml)
        self.assertIn("Wegemaß, etwa 1,07 km.", xhtml)
        self.assertIn("&lt;b&gt;", xhtml)  # maskiert, kein HTML im Buch
        self.assertNotIn("Zigarette mit Pappmundstück", xhtml)  # nicht freigegeben


if __name__ == "__main__":
    unittest.main()
