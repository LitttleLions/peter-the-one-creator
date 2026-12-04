from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import character_cards as cc  # noqa: E402

BIBLE = {
    "characters": [
        {"id": "iwan", "name": "Iwan Artemjitsch", "aliases": ["Iwaschka", "der Alte Bauer Mit Langem Namen"],
         "first_chapter": "001", "role_at_intro": "Bauer und Vater", "status": "approved", "main": True},
        {"id": "alexei", "name": "Alexei", "aliases": [], "first_chapter": "001",
         "role_at_intro": "Sohn des Bauern", "status": "approved", "main": True},
        {"id": "wassili", "name": "Wassili", "aliases": [], "first_chapter": "003",
         "role_at_intro": "Knecht", "status": "approved"},
        {"id": "fremd", "name": "Fremder", "aliases": [], "first_chapter": "001",
         "role_at_intro": "Gast", "status": "proposed"},
        {"id": "stumm", "name": "Stummer", "aliases": [], "first_chapter": "001",
         "role_at_intro": "", "status": "approved", "main": True},
    ],
    "relations": [
        {"from": "iwan", "to": "alexei", "type": "Vater von", "chapter": "001"},
        {"from": "iwan", "to": "wassili", "type": "Leibeigener", "chapter": "001"},
        {"from": "wassili", "to": "iwan", "type": "dient", "chapter": "001"},
        {"from": "iwan", "to": "fremd", "type": "Freund", "chapter": "001"},
        {"from": "alexei", "to": "wassili", "type": "Freundschaft", "chapter": "009"},
    ],
}


class SatzTests(unittest.TestCase):
    def test_saetze_je_kantentyp(self) -> None:
        self.assertEqual(cc.relation_sentence("A", "dient", "B"), "A dient B")
        self.assertEqual(cc.relation_sentence("A", "Vater von", "B"), "A ist Vater von B")
        self.assertEqual(cc.relation_sentence("A", "verheiratet mit", "B"), "A ist verheiratet mit B")
        self.assertEqual(cc.relation_sentence("A", "Freund", "B"), "A ist Freund von B")
        self.assertEqual(cc.relation_sentence("A", "Freundschaft", "B"), "A und B: Freundschaft")


class KartenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cards = cc.build_cards(BIBLE)

    def test_nur_freigegebene_hauptfiguren_mit_rolle(self) -> None:
        self.assertEqual([c.name for c in self.cards.cards], ["Alexei", "Iwan Artemjitsch"])
        self.assertTrue(any("Stummer" in w for w in self.cards.warnings))

    def test_kurznamen_und_erster_auftritt(self) -> None:
        iwan = next(c for c in self.cards.cards if c.name == "Iwan Artemjitsch")
        self.assertEqual(iwan.aliases, ["Iwaschka"])  # Beiname in Kleinschreibung faellt weg
        self.assertEqual(iwan.first_chapter, 1)

    def test_beziehungen_spoilerfrei_und_nur_freigegebene_partner(self) -> None:
        iwan = next(c for c in self.cards.cards if c.name == "Iwan Artemjitsch")
        self.assertIn("Iwan Artemjitsch ist Vater von Alexei", iwan.relations)
        self.assertIn("Wassili dient Iwan Artemjitsch", iwan.relations)
        self.assertFalse(any("Fremder" in r for r in iwan.relations))
        alexei = next(c for c in self.cards.cards if c.name == "Alexei")
        # Kante aus Kapitel 009 ist nach dem ersten Auftritt (Kapitel 1) und bleibt weg.
        self.assertFalse(any("Freundschaft" in r for r in alexei.relations))

    def test_ohne_hauptfigur_nur_hinweis(self) -> None:
        result = cc.build_cards({"characters": [{"id": "a", "name": "A", "status": "approved", "role_at_intro": "x"}]})
        self.assertEqual(result.cards, [])
        self.assertTrue(result.warnings)

    def test_ausgabeformate(self) -> None:
        md = "\n".join(cc.cards_markdown(self.cards, "Figurenkarten"))
        self.assertIn("# Figurenkarten {#figurenkarten}", md)
        self.assertIn("::: {.figure-card}", md)
        self.assertIn("{.figure-name}", md)
        page = "\n".join(cc.cards_html(self.cards, "Figurenkarten"))
        self.assertIn('class="figure-card"', page)
        self.assertIn("Alexei", page)
        rows = cc.cards_plain_rows(self.cards)
        self.assertEqual(rows[0], ("name", "Alexei"))
        self.assertEqual(cc.cards_markdown(cc.CardSet()), [])


class ExportHookTests(unittest.TestCase):
    def test_export_nur_im_buchexport_und_bei_aktivem_modul(self) -> None:
        import json
        import tempfile

        import export_manuscript as export
        from lib.edition import load_edition

        with tempfile.TemporaryDirectory() as tmp:
            bible_dir = Path(tmp) / "work" / "bible"
            bible_dir.mkdir(parents=True)
            (bible_dir / "book_bible.json").write_text(json.dumps(BIBLE), encoding="utf-8")
            meta = {"_base_dir": tmp, "edition": load_edition({"modules": {"character_cards": {"enabled": True}}})}
            self.assertIsNotNone(export.cards_for_export(meta, "book"))
            self.assertIsNone(export.cards_for_export(meta, "chapter"))
            meta["edition"] = load_edition(None)
            self.assertIsNone(export.cards_for_export(meta, "book"))


if __name__ == "__main__":
    unittest.main()
