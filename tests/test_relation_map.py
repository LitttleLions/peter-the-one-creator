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

from lib import relation_map as rm  # noqa: E402


def char(cid: str, name: str, first: str = "001", status: str = "approved", **extra) -> dict:
    return {"id": cid, "name": name, "aliases": [], "first_chapter": first, "status": status, **extra}


BIBLE = {
    "characters": [
        char("peter", "Peter", main=True),
        char("alexei", "Alexei"),
        char("iwan", "Iwan Artemjitsch", group="Familie A"),
        char("wassili", "Wassili", group="Familie A"),
        char("sofja", "Sofja & <Co>", first="002"),
        char("spaet", "Spätling", first="009"),
        char("fremd", "Fremder", status="proposed"),
    ],
    "relations": [
        {"from": "peter", "to": "alexei", "type": "Vater von", "chapter": "001"},
        {"from": "peter", "to": "iwan", "type": "Feind", "chapter": "001"},
        {"from": "iwan", "to": "wassili", "type": "Leibeigener", "chapter": "001"},
        {"from": "wassili", "to": "iwan", "type": "dient", "chapter": "001"},
        {"from": "sofja", "to": "wassili", "type": "liebt", "chapter": "002"},
        {"from": "peter", "to": "fremd", "type": "Freund", "chapter": "001"},
        {"from": "peter", "to": "spaet", "type": "kennt", "chapter": "009"},
        {"from": "alexei", "to": "sofja", "type": "kennt", "chapter": "009"},  # Spoiler: erst nach beiden Auftritten bekannt?
    ],
}


class AuswahlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.map = rm.build_relation_map(BIBLE)

    def test_nur_freigegebene_figuren(self) -> None:
        ids = {n.id for n in self.map.nodes}
        self.assertNotIn("fremd", ids)
        self.assertEqual(ids, {"peter", "alexei", "iwan", "wassili", "sofja", "spaet"})

    def test_spoilerfilter_nach_spaeterem_erstauftritt(self) -> None:
        # alexei(001)-sofja(002): bekannt in 009 > 002 -> weg
        pairs = {frozenset((e.a, e.b)) for e in self.map.edges}
        self.assertNotIn(frozenset(("alexei", "sofja")), pairs)
        # peter(001)-spaet(009): bekannt in 009 <= 009 -> bleibt
        self.assertIn(frozenset(("peter", "spaet")), pairs)

    def test_zentrum_ist_hauptfigur(self) -> None:
        self.assertEqual([n.id for n in self.map.nodes if n.center], ["peter"])

    def test_zentrum_ohne_main_nach_anteil(self) -> None:
        bible = json.loads(json.dumps(BIBLE))
        bible["characters"][0].pop("main")
        centers = [n.id for n in rm.build_relation_map(bible).nodes if n.center]
        self.assertEqual(sorted(centers), ["iwan", "peter"])  # je 3 von 6 Beziehungen, hoechstens zwei
        self.assertLessEqual(len(centers), rm.MAX_CENTERS)

    def test_paare_zusammengefasst(self) -> None:
        edge = next(e for e in self.map.edges if {e.a, e.b} == {"iwan", "wassili"})
        self.assertEqual(edge.label, "Leibeigener · dient")
        self.assertFalse(edge.directed)  # gegenlaeufig

    def test_richtung_und_gestrichelt(self) -> None:
        feind = next(e for e in self.map.edges if {e.a, e.b} == {"peter", "iwan"})
        self.assertTrue(feind.dashed)
        self.assertFalse(feind.directed)  # symmetrisch
        vater = next(e for e in self.map.edges if {e.a, e.b} == {"peter", "alexei"})
        self.assertTrue(vater.directed)
        self.assertEqual(vater.label, "Vater")

    def test_max_nodes_und_zu_wenig(self) -> None:
        small = rm.build_relation_map(BIBLE, max_nodes=3)
        self.assertLessEqual(len(small.nodes), 3)
        sparse = rm.build_relation_map({"characters": BIBLE["characters"][:2], "relations": BIBLE["relations"][:1]})
        self.assertEqual(sparse.nodes, [])
        self.assertTrue(sparse.warnings)
        self.assertEqual(rm.build_relation_map(None).nodes, [])

    def test_kurzform_der_typen(self) -> None:
        self.assertEqual(rm.short_type("Vater von"), "Vater")
        self.assertEqual(rm.short_type("sucht Reisegefährten und mehr"), "sucht Reisegefä…")
        self.assertLessEqual(len(rm.short_type("x" * 40)), rm.LABEL_MAX_CHARS)


class AusgabeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.map = rm.build_relation_map(BIBLE)

    def test_deterministisch(self) -> None:
        again = rm.build_relation_map(json.loads(json.dumps(BIBLE)))
        self.assertEqual(rm.relation_svg(self.map), rm.relation_svg(again))

    def test_svg_ist_wohlgeformt_und_escaped(self) -> None:
        svg = rm.relation_svg_file(self.map)
        root = ET.fromstring(svg.encode("utf-8"))
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("Sofja &amp; &lt;Co&gt;", svg)
        self.assertNotIn("<Co>", svg)
        self.assertNotIn("-0.0", svg)
        self.assertIn("role=\"img\"", svg)
        self.assertIn("Beziehungskarte:", svg)

    def test_kein_label_ueberlappt_knoten(self) -> None:
        by_id = {n.id: n for n in self.map.nodes}
        placed = rm._place_labels(self.map)
        for _, _, rect in placed.values():
            for node in by_id.values():
                r = rm._node_radius(node)
                self.assertFalse(rm._overlap(rect, (node.x - r, node.y - r, node.x + r, node.y + r), margin=0))

    def test_alle_knoten_in_der_zeichenflaeche(self) -> None:
        for node in self.map.nodes:
            self.assertTrue(0 < node.x < rm.WIDTH and 0 < node.y < rm.HEIGHT)

    def test_markdown_mit_eingebetteter_svg(self) -> None:
        lines = rm.relation_markdown(self.map)
        self.assertTrue(lines[0].startswith("# Beziehungskarte"))
        match = re.search(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", "\n".join(lines))
        self.assertIsNotNone(match)
        self.assertIn(b"<svg", base64.b64decode(match.group(1)))
        self.assertTrue(any("Peter ist Vater von Alexei" in line for line in lines))

    def test_html_mit_inline_svg_und_textliste(self) -> None:
        text = "\n".join(rm.relation_html(self.map, "Karte & Co"))
        self.assertIn("<h1>Karte &amp; Co</h1>", text)
        self.assertIn("<svg", text)
        self.assertIn('class="relation-line"', text)
        self.assertEqual(rm.relation_html(rm.RelationMap()), [])

    def test_laden_aus_bibel_datei(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(rm.load_relation_map({"_base_dir": tmp}).warnings)
            path = Path(tmp) / "work" / "bible"
            path.mkdir(parents=True)
            (path / "book_bible.json").write_text(json.dumps(BIBLE), encoding="utf-8")
            self.assertTrue(rm.load_relation_map({"_base_dir": tmp}).nodes)

    def test_png_falls_verfuegbar(self) -> None:
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF nicht installiert")
        png = rm.relation_png(self.map, dpi=72)
        self.assertTrue(png and png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
