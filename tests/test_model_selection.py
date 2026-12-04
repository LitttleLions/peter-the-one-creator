from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import model_selection as ms  # noqa: E402


class SelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_leer(self) -> None:
        v = ms.view(self.root, "aelita")
        self.assertEqual((v["shortlist"], v["book"]), ([], {}))
        self.assertEqual(v["effective"], {"analyze": "", "footnotes": "", "context": ""})

    def test_rangfolge_buch_vor_standard_vor_leer(self) -> None:
        ms.update_selection(self.root, shortlist=["a/eins", "b/zwei"], defaults={"context": "a/eins", "analyze": "a/eins"})
        v = ms.update_selection(self.root, book_id="aelita", book={"context": "b/zwei"})
        self.assertEqual(v["effective"], {"analyze": "a/eins", "footnotes": "", "context": "b/zwei"})
        other = ms.view(self.root, "anderes")
        self.assertEqual(other["effective"]["context"], "a/eins")
        # Buchwahl zuruecksetzen = leerer String
        v = ms.update_selection(self.root, book_id="aelita", book={"context": ""})
        self.assertEqual(v["effective"]["context"], "a/eins")

    def test_entfernen_aus_kurzliste_raeumt_auf(self) -> None:
        ms.update_selection(self.root, shortlist=["a/eins", "b/zwei"], defaults={"context": "b/zwei"})
        ms.update_selection(self.root, book_id="x", book={"analyze": "b/zwei"})
        v = ms.update_selection(self.root, shortlist=["a/eins"], book_id="x")
        self.assertEqual((v["defaults"]["context"], v["book"], v["effective"]["analyze"]), ("", {}, ""))

    def test_fehler(self) -> None:
        with self.assertRaises(ms.SelectionError):
            ms.update_selection(self.root, shortlist=["../boese"])
        with self.assertRaises(ms.SelectionError):
            ms.update_selection(self.root, shortlist=[f"a/m{i}" for i in range(ms.MAX_SHORTLIST + 1)])
        ms.update_selection(self.root, shortlist=["a/eins"])
        with self.assertRaises(ms.SelectionError):
            ms.update_selection(self.root, defaults={"context": "a/andere"})
        with self.assertRaises(ms.SelectionError):
            ms.update_selection(self.root, defaults={"unbekannt": "a/eins"})
        with self.assertRaises(ms.SelectionError):
            ms.update_selection(self.root, book={"context": "a/eins"})

    def test_doppelte_und_kaputte_datei(self) -> None:
        v = ms.update_selection(self.root, shortlist=["a/eins", "a/eins"])
        self.assertEqual(v["shortlist"], ["a/eins"])
        ms.selection_path(self.root).write_text("{kaputt", encoding="utf-8")
        self.assertEqual(ms.view(self.root)["shortlist"], [])


if __name__ == "__main__":
    unittest.main()
