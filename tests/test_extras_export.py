from __future__ import annotations

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import export_manuscript as export  # noqa: E402
from lib import edition_extras as ex  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.edition import load_edition  # noqa: E402

TEXT = "Los stand am Tor.\n\nEr sah drei Werst weit."


def para(n: int, length: int = 400) -> str:
    base = f"Absatz {n} erzählt von der Zeit & ihren <Dingen>. "
    return (base * (length // len(base) + 1))[: length - 1] + "."


PARAS = [para(1), para(2), para(3)]


def chapter(cid: str = "001") -> export.ChapterExport:
    return export.ChapterExport(
        chapter_id=cid, title=f"Kapitel {int(cid)}", scenes=[export.SceneExport(number=1, text=TEXT)],
        missing=[], ru_count=1, de_count=1,
    )


def meta_with(context: bool = True, epigraph: bool = True) -> dict:
    return {
        "title": "Aelita",
        "front_matter": {
            "cover_in_body": False, "description_page": False, "title_page": False, "imprint_page": False,
            "summary_page": False, "author_bio_page": False, "toc_page": False, "imprint": False,
        },
        "edition": load_edition({"modules": {
            "context_page": {"enabled": context}, "epigraph": {"enabled": epigraph},
        }}),
    }


def write_data(root: Path, status: str = "approved") -> None:
    page = ex.ContextPage(
        chapter="001", style="s", text_sha256=ef._scenes_digest({1: ef.scene_paragraphs(TEXT)}),
        source="manual", paragraphs=PARAS, status=status,
    )
    ex.save_context(ex.context_path(root, "s", "001"), page)
    ex.mottos_path(root).write_text(yaml.safe_dump({"mottos": [{
        "chapter": "001", "text": "Zitat <eins> & *zwei*", "source": "Quelle", "year": 1900, "public_domain": "gemeinfrei",
    }]}, allow_unicode=True), encoding="utf-8")


def plan_for(root: Path, meta: dict, scope: str = "book", chapters=None):
    with contextlib.redirect_stderr(io.StringIO()):
        return export.extras_for_export(meta, root, "s", chapters or [chapter()], scope)


class GatingTests(unittest.TestCase):
    def test_module_aus_gibt_nichts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_data(root)
            self.assertIsNone(plan_for(root, meta_with(False, False)))
            self.assertIsNone(plan_for(root, meta_with(False, False), scope="chapter"))

    def test_kapitelexport_bekommt_die_extras_seines_kapitels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_data(root)
            plan = plan_for(root, meta_with(), scope="chapter")
            other = plan_for(root, meta_with(), scope="chapter", chapters=[chapter("002")])
        self.assertEqual((len(plan.context), len(plan.mottos)), (1, 1))
        self.assertFalse(other)

    def test_nur_ein_modul(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_data(root)
            only_context = plan_for(root, meta_with(True, False))
            only_motto = plan_for(root, meta_with(False, True))
        self.assertEqual((len(only_context.context), len(only_context.mottos)), (1, 0))
        self.assertEqual((len(only_motto.context), len(only_motto.mottos)), (0, 1))

    def test_unfreigegeben_ist_falsch_und_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_data(root, status="proposed")
            plan = plan_for(root, meta_with(True, False))
        self.assertFalse(plan)
        self.assertEqual(plan.summary()["context_pages"], 0)

    def test_eigene_ueberschrift(self) -> None:
        meta = meta_with()
        meta["front_matter"]["context_heading"] = "Zeitfenster"
        self.assertEqual(export.context_heading(meta), "Zeitfenster")
        self.assertEqual(export.context_heading(meta_with()), "Im Spiegel der Zeit")


class RenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write_data(self.root)
        self.meta = meta_with()
        self.plan = plan_for(self.root, self.meta)

    def md(self, plan) -> str:
        return export.render_export_markdown(
            [chapter(), chapter("002")], meta=self.meta, style="s", scope="book", partial=False,
            cover_ref=None, markdown_path=self.root / "work" / "e.md", extras=plan,
        )

    def test_markdown_zitat_vor_text_kontextseite_am_kapitelende(self) -> None:
        text = self.md(self.plan)
        self.assertLess(text.index("{#kapitel-001}"), text.index("::: {.epigraph}"))
        self.assertLess(text.index("::: {.epigraph}"), text.index("Los stand am Tor."))
        self.assertLess(text.index("Los stand am Tor."), text.index("::: {.context-page}"))
        self.assertEqual(text.count("::: {.context-page}"), 1)  # Kapitel 002 hat keine
        self.assertIn("\\*zwei\\*", text)
        self.assertIn("[Im Spiegel der Zeit]{.context-title}", text)

    def test_ohne_plan_unveraendert(self) -> None:
        self.assertEqual(self.md(None), self.md(ex.ExtrasPlan()))
        self.assertNotIn("context-page", self.md(None))

    def test_pdf_html_mit_css_nur_wenn_plan(self) -> None:
        def render(plan) -> str:
            return export.render_pdf_html(
                [chapter()], meta=self.meta, style="s", scope="book", partial=False,
                cover_path=self.root / "c.jpg", html_path=self.root / "work" / "e.html",
                css_path=self.root / "work" / "e.css", include_cover=False, extras=plan,
            )
        out = render(self.plan)
        self.assertIn('<aside class="context-page">', out)
        self.assertIn("&lt;eins&gt;", out)
        self.assertIn("&lt;Dingen&gt;", out)
        self.assertIn(".context-page {", out)  # eingebettetes CSS
        self.assertLess(out.index('class="chapter-heading"'), out.index('class="epigraph"'))
        self.assertLess(out.index('class="scene-text"'), out.index('class="context-page"'))
        plain = render(None)
        self.assertNotIn("context-page", plain)
        self.assertNotIn("<style>", plain)

    def test_docx_rahmen_und_seitenumbruch(self) -> None:
        from docx import Document

        out = self.root / "x.docx"
        export.write_docx(out, [chapter()], self.meta, style="s", scope="book", partial=False,
                          cover_path=self.root / "c.jpg", extras=self.plan)
        doc = Document(str(out))
        texts = [p.text for p in doc.paragraphs]
        self.assertIn("IM SPIEGEL DER ZEIT", texts)
        self.assertTrue(any(t.startswith("Zeitfenster. ") for t in texts))
        self.assertTrue(any("Zitat <eins>" in t for t in texts))
        xml = doc.element.xml
        self.assertIn("w:pBdr", xml)
        self.assertLess(texts.index("Los stand am Tor."), texts.index("IM SPIEGEL DER ZEIT"))
        out2 = self.root / "y.docx"
        export.write_docx(out2, [chapter()], self.meta, style="s", scope="book", partial=False,
                          cover_path=self.root / "c.jpg")
        self.assertNotIn("w:pBdr", Document(str(out2)).element.xml)

    def test_epub_css_nur_mit_plan_und_fussnotenabstand(self) -> None:
        css_on = export.write_epub_css(self.root / "on.css", extras=True).read_text(encoding="utf-8")
        css_off = export.write_epub_css(self.root / "off.css").read_text(encoding="utf-8")
        self.assertIn(".context-page", css_on)
        self.assertNotIn(".context-page", css_off)
        self.assertIn("a.footnote-ref sup", css_off)
        self.assertIn("margin: 0 0.12em 0 0.18em", export.write_pdf_css(self.root / "p.css").read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("pandoc") or export.find_pandoc(), "Pandoc nicht installiert")
class EpubTests(unittest.TestCase):
    def test_epub_enthaelt_bloecke_hinter_der_ueberschrift(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_data(root)
            meta = meta_with()
            plan = plan_for(root, meta)
            work = root / "work"
            work.mkdir()
            cover = work / "cover.jpg"
            Image.new("RGB", (60, 90), "white").save(cover)
            md_path = work / "book.md"
            md_path.write_text(export.render_export_markdown(
                [chapter()], meta=meta, style="s", scope="book", partial=False,
                cover_ref=export.markdown_image_path(cover, md_path), markdown_path=md_path, extras=plan,
            ), encoding="utf-8")
            epub = root / "book.epub"
            export.write_epub(epub, md_path, cover, meta, extras=True)
            errors, _ = export.check_epub(epub)
            with zipfile.ZipFile(epub) as archive:
                chapter_xhtml = [
                    archive.read(n).decode("utf-8") for n in archive.namelist()
                    if n.endswith(".xhtml") and "Los stand am Tor" in archive.read(n).decode("utf-8")
                ]
        self.assertEqual(errors, [])
        self.assertEqual(len(chapter_xhtml), 1)
        page = chapter_xhtml[0]
        self.assertIn('class="epigraph"', page)
        self.assertIn('class="context-page"', page)
        self.assertIn("Im Spiegel der Zeit", page)
        self.assertLess(page.index("Kapitel 1"), page.index('class="context-page"'))
        self.assertLess(page.index("Los stand am Tor"), page.index('class="context-page"'))


class EpubSplitTests(unittest.TestCase):
    """Mit Buchgruppen (Kapitel = H2) muss an H2 geteilt werden, sonst stehen die Noten am Buchende."""

    def split_level(self, meta: dict) -> str:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "e.md").write_text("# x\n", encoding="utf-8")
            result = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(export, "find_pandoc", return_value="pandoc"), \
                    mock.patch.object(export.subprocess, "run", return_value=result) as run:
                export.write_epub(root / "e.epub", root / "e.md", root / "c.jpg", meta)
        return next(a for a in run.call_args[0][0] if a.startswith("--split-level="))

    def test_gruppen_teilen_an_h2(self) -> None:
        self.assertEqual(self.split_level({"structure_groups": [{"id": "a"}]}), "--split-level=2")

    def test_ohne_gruppen_an_h1(self) -> None:
        self.assertEqual(self.split_level({}), "--split-level=1")


if __name__ == "__main__":
    unittest.main()
