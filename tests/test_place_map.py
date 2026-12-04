from __future__ import annotations

import base64
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import place_map as pm  # noqa: E402


def place(pid: str, name: str, chapter: str | None, movement: bool = True) -> dict:
    return {"id": pid, "name": name, "first_chapter": chapter, "movement": movement}


def bible(places: list[dict], recommended: bool = True) -> dict:
    return {"places": places, "map_recommended": recommended}


SMALL = bible([
    place("moskau", "Moskau", "001"),
    place("park", "Park", "001", movement=False),
    place("kreml", "Kreml & <Turm>", "001"),
    place("poltawa", "Poltawa", "003"),
    place("ohne", "Irgendwo", None),
])


class AuswahlTests(unittest.TestCase):
    def test_nur_ortswechsel_mit_kapitel_in_der_grafik(self) -> None:
        result = pm.build_place_map(SMALL)
        self.assertEqual([p.id for p in result.shown], ["moskau", "kreml", "poltawa"])
        self.assertEqual([p.id for p in result.listed], ["moskau", "kreml", "poltawa", "ohne"])  # Ort ohne Kapitel am Listenende
        self.assertTrue(any("ohne erstes Kapitel" in w for w in result.warnings))

    def test_zu_wenige_orte(self) -> None:
        result = pm.build_place_map(bible([place("a", "A", "001"), place("b", "B", "002")]))
        self.assertEqual(result.shown, [])
        self.assertTrue(result.warnings)
        self.assertEqual(pm.build_place_map(None).shown, [])

    def test_wenig_ortswechsel_warnt_rendert_aber(self) -> None:
        result = pm.build_place_map(bible([place(c, c.upper(), "001") for c in "abc"], recommended=False))
        self.assertEqual(len(result.shown), 3)
        self.assertTrue(any("Wenig Ortswechsel" in w for w in result.warnings))

    def test_kappung_verteilt_ueber_kapitel(self) -> None:
        # Kapitel 1 hat 10 Orte, Kapitel 2 bis 5 je einen: die Kappung darf die spaeten Kapitel nicht verlieren.
        places = [place(f"a{i}", f"Ort A{i}", "001") for i in range(10)]
        places += [place(f"k{c}", f"Ort K{c}", f"00{c}") for c in range(2, 6)]
        result = pm.build_place_map(bible(places), max_places=6)
        self.assertEqual(len(result.shown), 6)
        self.assertEqual({p.chapter for p in result.shown}, {1, 2, 3, 4, 5})
        self.assertEqual(result.hidden, 8)
        self.assertEqual(len(result.listed), 14)
        self.assertEqual(result.shown, sorted(result.shown, key=lambda p: (p.chapter, p.index)))

    def test_kapitel_werden_numerisch_sortiert(self) -> None:
        result = pm.build_place_map(bible([place("z", "Zehn", "010"), place("a", "Neun", "009"), place("e", "Eins", "001")]))
        self.assertEqual([p.chapter for p in result.shown], [1, 9, 10])

    def test_aehnliche_namen_warnen(self) -> None:
        result = pm.build_place_map(bible([place("n1", "Narwa", "001"), place("n2", "Narva", "002"), place("x", "Kreml", "003")]))
        self.assertTrue(any("Narwa / Narva" in w for w in result.warnings))
        self.assertEqual(len(result.shown), 3)  # nicht zusammengefuehrt

    def test_doppelte_ids_nur_einmal(self) -> None:
        result = pm.build_place_map(bible([place("a", "A", "001"), place("a", "A", "002"), place("b", "B", "002"), place("c", "C", "003")]))
        self.assertEqual([p.id for p in result.shown], ["a", "b", "c"])


class LayoutTests(unittest.TestCase):
    def test_serpentine(self) -> None:
        result = pm.build_place_map(bible([place(str(i), f"Ort{i}", f"{i:03d}") for i in range(1, 8)]))
        xs = [p.x for p in result.shown]
        self.assertEqual(xs[0] < xs[1] < xs[2], True)  # Zeile 1 nach rechts
        self.assertEqual(xs[3] > xs[4] > xs[5], True)  # Zeile 2 zurueck
        self.assertEqual(xs[2], xs[3])  # Zeilenwechsel in derselben Spalte
        self.assertEqual(xs[5], xs[6])

    def test_alle_kaestchen_im_bild(self) -> None:
        result = pm.build_place_map(bible([place(str(i), f"Ort{i}", f"{i:03d}") for i in range(1, 40)]))
        self.assertLessEqual(len(result.shown), pm.MAX_PLACES)
        for p in result.shown:
            self.assertTrue(0 <= p.x and p.x + pm.BOX_W <= pm.WIDTH and p.y + pm.BOX_H <= result.height)


class AusgabeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.map = pm.build_place_map(SMALL)

    def test_deterministisch(self) -> None:
        self.assertEqual(pm.place_svg(self.map), pm.place_svg(pm.build_place_map(json.loads(json.dumps(SMALL)))))

    def test_svg_wohlgeformt_escaped_utf8(self) -> None:
        svg = pm.place_svg_file(self.map)
        root = ET.fromstring(svg.encode("utf-8"))
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("Kreml &amp; &lt;Turm&gt;", svg)
        self.assertNotIn("-0.0", svg)
        self.assertIn("ab Kap. 3", svg)
        self.assertIn('role="img"', svg)

    def test_langer_name_wird_umbrochen_oder_gekuerzt(self) -> None:
        self.assertEqual(pm._wrap("Stadt der Hundert Goldenen Tore")[0], "Stadt der")
        self.assertTrue(pm._wrap("Dreifaltigkeitskloster")[0].endswith("…"))
        self.assertEqual(pm._wrap("Moskau"), ["Moskau"])

    def test_hinweis_und_liste_in_allen_formaten(self) -> None:
        markdown = "\n".join(pm.place_markdown(self.map))
        match = re.search(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", markdown)
        self.assertIn(b"<svg", base64.b64decode(match.group(1)))
        self.assertIn("nicht maßstabsgetreu", markdown)
        self.assertIn("Irgendwo – ohne Kapitel", markdown)
        html_text = "\n".join(pm.place_html(self.map, "Orte & Wege"))
        self.assertIn("<h1>Orte &amp; Wege</h1>", html_text)
        self.assertIn("<svg", html_text)
        self.assertIn("Poltawa – ab Kapitel 3", html_text)
        self.assertEqual(pm.place_html(pm.PlaceMap()), [])
        self.assertEqual(pm.place_markdown(pm.PlaceMap()), [])

    def test_hidden_zeile_in_der_grafik(self) -> None:
        places = [place(f"a{i}", f"Ort {i}", "001") for i in range(30)]
        svg = pm.place_svg(pm.build_place_map(bible(places), max_places=6))
        self.assertIn("+24 weitere, siehe Liste", svg)

    def test_laden_aus_datei(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(pm.load_place_map({"_base_dir": tmp}).warnings)
            path = Path(tmp) / "work" / "bible"
            path.mkdir(parents=True)
            (path / "book_bible.json").write_text(json.dumps(SMALL), encoding="utf-8")
            self.assertTrue(pm.load_place_map({"_base_dir": tmp}).shown)

    def test_png_falls_verfuegbar(self) -> None:
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF nicht installiert")
        png = pm.place_png(self.map, dpi=72)
        self.assertTrue(png and png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
