from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import export_manuscript as export  # noqa: E402
from lib import cast_list as cl  # noqa: E402
from lib.edition import load_edition  # noqa: E402

BIBLE = {
    "characters": [
        {"id": "gussew", "name": "Alexei Iwanowitsch Gussew", "aliases": ["Gussew"], "group": "Erdenmenschen",
         "first_chapter": "002", "role_at_intro": "Rotarmist und Reisegefährte"},
        {"id": "los", "name": "Mstislaw Sergejewitsch Los", "aliases": ["Los", "Mstislaw"], "group": "Erdenmenschen",
         "first_chapter": "001", "role_at_intro": "Ingenieur und Erfinder"},
        {"id": "aelita", "name": "Aëlita", "aliases": [], "group": "Marsianer", "first_chapter": "012",
         "role_at_intro": "Tochter des Herrschers"},
        {"id": "stumm", "name": "Stummer", "aliases": [], "group": "", "first_chapter": "001", "role_at_intro": ""},
    ]
}


for _char in BIBLE["characters"]:
    _char.setdefault("status", "approved")


class ApprovalTests(unittest.TestCase):
    def test_nur_freigegebene_figuren(self) -> None:
        chars = [dict(c) for c in BIBLE["characters"]]
        chars[0]["status"] = "proposed"  # Gussew
        chars[1]["status"] = "rejected"  # Los
        cast = cl.build_cast({"characters": chars}, [])
        names = [i.name for g in cast.groups for i in g.items]
        self.assertEqual(names, ["Aëlita"])
        self.assertTrue(any("nicht freigegeben" in w and "1" in w for w in cast.warnings))

    def test_fehlender_status_gilt_nicht_als_freigegeben(self) -> None:
        chars = [{k: v for k, v in c.items() if k != "status"} for c in BIBLE["characters"]]
        cast = cl.build_cast({"characters": chars}, [])
        self.assertEqual(cast.groups, [])
        self.assertTrue(any("--characters approve" in w for w in cast.warnings))


class BuildCastTests(unittest.TestCase):
    def test_gruppen_nach_erstem_auftreten_und_figuren_nach_kapitel(self) -> None:
        cast = cl.build_cast(BIBLE, [])
        self.assertEqual([g.name for g in cast.groups], ["Erdenmenschen", "Marsianer"])
        self.assertEqual([i.name for i in cast.groups[0].items], ["Mstislaw Sergejewitsch Los", "Alexei Iwanowitsch Gussew"])

    def test_hauptfiguren_stehen_zuerst_mit_eigenem_text(self) -> None:
        bible = {"characters": [dict(c) for c in BIBLE["characters"]]}
        by_id = {c["id"]: c for c in bible["characters"]}
        by_id["aelita"]["main"] = True
        by_id["aelita"]["cast_text"] = "Titelfigur, Tochter Tuskubs."
        by_id["los"]["main"] = True
        cast = cl.build_cast(bible, [])
        self.assertEqual([g.name for g in cast.groups], ["Hauptfiguren", "Erdenmenschen"])
        main = cast.groups[0].items
        self.assertEqual([i.name for i in main], ["Mstislaw Sergejewitsch Los", "Aëlita"])  # nach erstem Auftreten
        self.assertEqual(main[1].role, "Titelfigur, Tochter Tuskubs.")
        self.assertEqual(main[0].role, "Ingenieur und Erfinder")  # ohne Text: Satz vom ersten Auftreten
        self.assertEqual([i.name for i in cast.groups[1].items], ["Alexei Iwanowitsch Gussew"])

    def test_listentext_ersetzt_rolle_auch_bei_normalen_figuren_und_fuellt_luecke(self) -> None:
        bible = {"characters": [dict(c) for c in BIBLE["characters"]]}
        by_id = {c["id"]: c for c in bible["characters"]}
        by_id["gussew"]["cast_text"] = "Ehemaliger Rotarmist."
        by_id["stumm"]["cast_text"] = "Wortkarger Begleiter."
        cast = cl.build_cast(bible, [])
        names = {i.name: i.role for g in cast.groups for i in g.items}
        self.assertEqual(names["Alexei Iwanowitsch Gussew"], "Ehemaliger Rotarmist.")
        self.assertEqual(names["Stummer"], "Wortkarger Begleiter.")

    def test_figur_ohne_rolle_fehlt_und_wird_gemeldet(self) -> None:
        cast = cl.build_cast(BIBLE, [])
        names = [i.name for g in cast.groups for i in g.items]
        self.assertNotIn("Stummer", names)
        self.assertTrue(any("ohne Rolle" in w for w in cast.warnings))

    def test_kosenamen_ohne_den_namen_selbst(self) -> None:
        cast = cl.build_cast(BIBLE, [])
        los = cast.groups[0].items[0]
        self.assertEqual(los.aliases, ["Los", "Mstislaw"])

    def test_beinamen_und_zu_viele_kosenamen_werden_nicht_gelistet(self) -> None:
        bible = {"characters": [dict(BIBLE["characters"][0], aliases=["Aljoscha", "kahler Begleiter", "aus dem Licht Geborene", "Gussew", "Alexei", "Lexa"])]}
        item = cl.build_cast(bible, []).groups[0].items[0]
        self.assertEqual(item.aliases, ["Aljoscha", "Gussew"])

    def test_ohne_gruppen_eine_namenlose_gruppe(self) -> None:
        bible = {"characters": [dict(BIBLE["characters"][1], group=""), dict(BIBLE["characters"][2], group="")]}
        cast = cl.build_cast(bible, [])
        self.assertEqual([g.name for g in cast.groups], [""])

    def test_gruppenlose_figuren_kommen_zuletzt_unter_weitere(self) -> None:
        bible = {"characters": [dict(BIBLE["characters"][1]), dict(BIBLE["characters"][2], group="")]}
        cast = cl.build_cast(bible, [])
        self.assertEqual([g.name for g in cast.groups], ["Erdenmenschen", "Weitere Figuren"])

    def test_leere_bible_ist_leer_mit_hinweis(self) -> None:
        cast = cl.build_cast({"characters": []}, [])
        self.assertEqual(cast.groups, [])
        self.assertTrue(cast.warnings)


class FallbackTests(unittest.TestCase):
    ENTRIES = [
        {"source": "Los", "target": "Mstislaw Los", "aliases": ["Los"], "type": "person", "note": "Ingenieur.", "spoiler_free": True},
        {"source": "Mörder", "target": "Der Mörder", "aliases": [], "type": "person", "note": "Ist am Ende der Täter."},
        {"source": "Newa", "target": "Newa", "aliases": [], "type": "place", "note": "Fluss", "spoiler_free": True},
    ]

    def test_nur_als_spoilerfrei_markierte_notizen(self) -> None:
        cast = cl.build_cast(None, self.ENTRIES)
        self.assertEqual([(i.name, i.role) for g in cast.groups for i in g.items], [("Mstislaw Los", "Ingenieur.")])
        self.assertTrue(any("Der Mörder" in w for w in cast.warnings))

    def test_bible_hat_vorrang_vor_names(self) -> None:
        cast = cl.build_cast(BIBLE, self.ENTRIES)
        self.assertNotIn("Ingenieur.", [i.role for g in cast.groups for i in g.items])


class RenderTests(unittest.TestCase):
    def cast(self) -> "cl.CastList":
        return cl.build_cast(BIBLE, [])

    def test_markdown(self) -> None:
        lines = cl.cast_markdown(self.cast(), "Personenverzeichnis")
        text = "\n".join(lines)
        self.assertTrue(text.startswith("# Personenverzeichnis {#personenverzeichnis}"))
        self.assertIn("::: {.cast-list}", text)
        self.assertIn("::: {.cast-group}\n\nErdenmenschen\n\n:::", text)
        self.assertIn("[Mstislaw Sergejewitsch Los]{.cast-name}, genannt Los, Mstislaw – Ingenieur und Erfinder", text)
        self.assertLess(text.index("Erdenmenschen"), text.index("Marsianer"))

    def test_markdown_maskiert_sonderzeichen(self) -> None:
        bible = {"characters": [{"id": "x", "name": "A*B_[C]", "aliases": [], "group": "", "first_chapter": "001", "role_at_intro": "sagt <b> & #1", "status": "approved"}]}
        text = "\n".join(cl.cast_markdown(cl.build_cast(bible, []), "P"))
        self.assertIn("A\\*B\\_\\[C\\]", text)
        self.assertIn("sagt \\<b\\> & \\#1", text)

    def test_html(self) -> None:
        text = "\n".join(cl.cast_html(self.cast(), "Personenverzeichnis"))
        self.assertIn('<section class="frontmatter-page castpage" id="personenverzeichnis">', text)
        self.assertIn('<h1>Personenverzeichnis</h1>', text)
        self.assertIn('<p class="cast-group">Erdenmenschen</p>', text)
        self.assertIn('<span class="cast-name">Aëlita</span>', text)

    def test_html_escaped(self) -> None:
        bible = {"characters": [{"id": "x", "name": "A<B>", "aliases": [], "group": "", "first_chapter": "001", "role_at_intro": "x & y", "status": "approved"}]}
        text = "\n".join(cl.cast_html(cl.build_cast(bible, []), "P"))
        self.assertIn("A&lt;B&gt;", text)
        self.assertIn("x &amp; y", text)

    def test_leer_ergibt_keine_zeilen(self) -> None:
        empty = cl.build_cast({"characters": []}, [])
        self.assertEqual(cl.cast_markdown(empty, "P"), [])
        self.assertEqual(cl.cast_html(empty, "P"), [])

    def test_docx_zeilen(self) -> None:
        rows = cl.cast_plain_rows(self.cast())
        self.assertEqual(rows[0], ("group", "Erdenmenschen"))
        self.assertEqual(rows[1][0], "person")
        self.assertIn("Ingenieur und Erfinder", rows[1][1])


class LoadTests(unittest.TestCase):
    def write_book(self, root: Path) -> None:
        (root / "work" / "bible").mkdir(parents=True)
        (root / "work" / "bible" / "book_bible.json").write_text(json.dumps(BIBLE), encoding="utf-8")

    def test_laedt_bible_aus_buchordner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_book(root)
            cast = cl.load_cast({"_base_dir": str(root)})
        self.assertEqual(len(cast.groups), 2)

    def test_ohne_bible_und_names_leer_mit_hinweis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cast = cl.load_cast({"_base_dir": tmp})
        self.assertEqual(cast.groups, [])
        self.assertTrue(any("analyze_book" in w for w in cast.warnings))


def make_chapter() -> "export.ChapterExport":
    return export.ChapterExport(
        chapter_id="001", title="Kapitel 1",
        scenes=[export.SceneExport(number=1, text="Ein Satz.")], missing=[], ru_count=1, de_count=1,
    )


def meta_with(root: Path, enabled: bool) -> dict:
    (root / "work" / "bible").mkdir(parents=True, exist_ok=True)
    (root / "work" / "bible" / "book_bible.json").write_text(json.dumps(BIBLE), encoding="utf-8")
    edition = load_edition({"modules": {"cast_list": {"enabled": enabled}}})
    return {
        "_base_dir": str(root),
        "title": "Aelita",
        "front_matter": {"cover_in_body": False, "description_page": False, "title_page": False, "imprint_page": False, "summary_page": False, "author_bio_page": False, "toc_page": False},
        "edition": edition,
    }


class ExportIntegrationTests(unittest.TestCase):
    def md(self, root: Path, enabled: bool, scope: str = "book") -> str:
        return export.render_export_markdown(
            [make_chapter()], meta=meta_with(root, enabled), style="s", scope=scope, partial=False,
            cover_ref=None, markdown_path=root / "work" / "export.md",
        )

    def test_epub_markdown_nur_wenn_modul_an(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            on = self.md(root, True)
            off = self.md(root, False)
        self.assertIn("{#personenverzeichnis}", on)
        self.assertNotIn("personenverzeichnis", off)
        self.assertLess(on.index("{#personenverzeichnis}"), on.index("Ein Satz."))

    def test_kapitelexport_hat_kein_verzeichnis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotIn("personenverzeichnis", self.md(Path(tmp), True, scope="chapter"))

    def pdf(self, root: Path, enabled: bool) -> str:
        return export.render_pdf_html(
            [make_chapter()], meta=meta_with(root, enabled), style="s", scope="book", partial=False,
            cover_path=root / "cover.jpg", html_path=root / "work" / "e.html", css_path=root / "work" / "e.css",
            include_cover=False,
        )

    def test_pdf_html_nur_wenn_modul_an(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            on = self.pdf(root, True)
            off = self.pdf(root, False)
        self.assertIn('id="personenverzeichnis"', on)
        self.assertNotIn("personenverzeichnis", off)
        self.assertLess(on.index('id="personenverzeichnis"'), on.index("Ein Satz."))

    def test_docx_enthaelt_verzeichnis(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for enabled in (True, False):
                out = root / f"out-{enabled}.docx"
                export.write_docx(
                    out, [make_chapter()], meta_with(root, enabled), style="s", scope="book", partial=False,
                    cover_path=root / "cover.jpg",
                )
            texts = {
                enabled: "\n".join(p.text for p in Document(str(root / f"out-{enabled}.docx")).paragraphs)
                for enabled in (True, False)
            }
        self.assertIn("Personenverzeichnis", texts[True])
        self.assertIn("Ingenieur und Erfinder", texts[True])
        self.assertNotIn("Personenverzeichnis", texts[False])


if __name__ == "__main__":
    unittest.main()
