from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import edition_review as er  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.book_analysis import bible_path  # noqa: E402
from tests.test_edition_pipeline import PipelineTestCase  # noqa: E402


def note(nid="fn_001_01", phrase="Werst", text="Russisches Wegemaß, etwa 1,07 km.", status="proposed", paragraph=2):
    return {"id": nid, "scene": 1, "paragraph": paragraph, "phrase": phrase, "note": text,
            "type": "unit", "status": status}


class CharacterReviewTests(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_bible([
            {"id": "a", "name": "Gussew", "aliases": [], "status": "proposed", "first_chapter": "001",
             "role_at_intro": "Rotarmist"},
            {"id": "b", "name": "Anna", "aliases": [], "status": "proposed", "first_chapter": "001",
             "appearance": "blond"},
            {"id": "c", "name": "Fremder", "aliases": [], "status": "proposed", "first_chapter": "002"},
        ])

    def test_ansicht_mit_warnmarken(self) -> None:
        view = er.characters_view(self.out)
        self.assertEqual(view["counts"]["proposed"], 3)
        warnings = {c["id"]: c["warnings"] for c in view["characters"]}
        self.assertEqual(warnings["a"], [])
        self.assertIn("Aussehen ohne Textbeleg", warnings["b"])
        self.assertIn("Kein Rollenhinweis", warnings["c"])

    def test_status_setzen_und_rest_freigeben(self) -> None:
        view = er.characters_view(self.out)
        result = er.update_characters(self.out, revision=view["revision"], statuses={"c": "rejected"}, approve_rest=True)
        self.assertEqual(result["counts"], {"proposed": 0, "approved": 2, "rejected": 1})
        self.assertNotEqual(result["revision"], view["revision"])

    def test_hauptfigur_und_listentext_pflegen(self) -> None:
        view = er.characters_view(self.out)
        result = er.update_characters(
            self.out, revision=view["revision"],
            edits={"a": {"main": True}, "b": {"cast_text": "  Junge   Frau.  "}},
        )
        rows = {c["id"]: c for c in result["characters"]}
        self.assertTrue(rows["a"]["main"])
        self.assertIn("Hauptfigur ohne eigenen Text fürs Personenverzeichnis", rows["a"]["warnings"])
        self.assertEqual(rows["b"]["cast_text"], "Junge Frau.")
        self.assertFalse(rows["b"]["main"])
        again = er.update_characters(
            self.out, revision=result["revision"], edits={"a": {"main": False, "cast_text": ""}, "b": {"cast_text": ""}}
        )
        rows = {c["id"]: c for c in again["characters"]}
        self.assertEqual((rows["a"]["main"], rows["b"]["cast_text"]), (False, ""))
        stored = json.loads(bible_path(self.out).read_text(encoding="utf-8"))["characters"]
        self.assertTrue(all("main" not in c and "cast_text" not in c for c in stored))

    def test_listentext_validierung_schreibt_nichts(self) -> None:
        view = er.characters_view(self.out)
        before = bible_path(self.out).read_bytes()
        with self.assertRaises(er.ReviewError):
            er.update_characters(self.out, revision=view["revision"], edits={"a": {"cast_text": "x" * 200}})
        with self.assertRaises(er.ReviewError):
            er.update_characters(self.out, revision=view["revision"], edits={"zzz": {"main": True}})
        self.assertEqual(bible_path(self.out).read_bytes(), before)

    def test_veraltete_revision_wird_abgelehnt_ohne_zu_schreiben(self) -> None:
        view = er.characters_view(self.out)
        er.update_characters(self.out, revision=view["revision"], statuses={"a": "approved"})
        before = bible_path(self.out).read_bytes()
        with self.assertRaises(er.ConflictError):
            er.update_characters(self.out, revision=view["revision"], statuses={"a": "rejected"})
        self.assertEqual(bible_path(self.out).read_bytes(), before)

    def test_unbekannte_id_und_status(self) -> None:
        revision = er.characters_view(self.out)["revision"]
        with self.assertRaises(er.ReviewError):
            er.update_characters(self.out, revision=revision, statuses={"zzz": "approved"})
        with self.assertRaises(er.ReviewError):
            er.update_characters(self.out, revision=revision, statuses={"a": "vielleicht"})

    def test_ohne_bibel(self) -> None:
        bible_path(self.out).unlink()
        with self.assertRaises(er.ReviewError):
            er.characters_view(self.out)


class NamesPlanTests(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_bible([
            {"id": "b", "name": "Anna", "aliases": [], "status": "approved", "first_chapter": "001"},
        ])
        self.names = self.root / "books" / "sample" / "names.yaml"

    def test_plan_und_anwenden(self) -> None:
        plan = er.names_plan(self.root, self.book, self.out)
        self.assertEqual([a["name"] for a in plan["actions"]], ["Anna"])
        result = er.names_apply(self.root, self.book, self.out, plan["plan_hash"])
        self.assertEqual(result["applied"], 1)
        entries = yaml.safe_load(self.names.read_text(encoding="utf-8"))["entries"]
        self.assertEqual([e["source"] for e in entries], ["Anna"])
        self.assertTrue(self.names.with_name("names.yaml.bak").exists())
        self.assertEqual(er.names_plan(self.root, self.book, self.out)["actions"], [])

    def test_veralteter_plan(self) -> None:
        plan = er.names_plan(self.root, self.book, self.out)
        self.names.write_text(yaml.safe_dump({"entries": [{"source": "X", "target": "X", "type": "place"}]}), encoding="utf-8")
        with self.assertRaises(er.ConflictError):
            er.names_apply(self.root, self.book, self.out, plan["plan_hash"])
        self.assertNotIn("Anna", self.names.read_text(encoding="utf-8"))

    def test_falscher_hash(self) -> None:
        with self.assertRaises(er.ConflictError):
            er.names_apply(self.root, self.book, self.out, "falsch")


class NotesReviewTests(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_bible([{"id": "a", "name": "Gussew", "aliases": [], "status": "approved", "first_chapter": "001"}])
        self.write_notes("001", [
            note(),
            note("fn_001_02", phrase="Moskau", text="Hauptstadt Russlands.", paragraph=3),
        ])

    def view(self) -> dict:
        return er.notes_view(self.out, "stil", "001")

    def test_ansicht_mit_kontext(self) -> None:
        view = self.view()
        self.assertEqual(view["counts"]["proposed"], 2)
        self.assertFalse(view["stale"])
        self.assertIn("drei Werst", view["footnotes"][0]["context"])

    def test_uebersicht(self) -> None:
        rows = er.notes_overview(self.out, "stil")
        self.assertEqual([r["chapter"] for r in rows], ["001", "002"])
        self.assertEqual(rows[0]["proposed"], 2)
        self.assertFalse(rows[1]["has_file"])

    def test_alle_noten_buchweit_mit_kapitel_und_revision(self) -> None:
        data = er.notes_all(self.out, "stil")
        self.assertEqual([c["chapter"] for c in data["chapters"]], ["001"])
        self.assertTrue(data["chapters"][0]["revision"])
        self.assertEqual([n["id"] for n in data["notes"]], ["fn_001_01", "fn_001_02"])
        self.assertTrue(all(n["chapter"] == "001" and "context" in n for n in data["notes"]))

    def test_freigeben_ablehnen_und_bearbeiten(self) -> None:
        view = self.view()
        result = er.update_notes(self.out, "stil", "001", revision=view["revision"], changes=[
            {"id": "fn_001_01", "status": "approved", "note": "Altes russisches Längenmaß, etwa 1,07 km."},
            {"id": "fn_001_02", "status": "rejected"},
        ])
        first = result["footnotes"][0]
        self.assertEqual(first["status"], "approved")
        self.assertTrue(first["edited"])
        self.assertEqual(result["counts"], {"proposed": 0, "approved": 1, "rejected": 1})
        # Datei auf der Platte stimmt mit der Ansicht überein
        stored = json.loads(ef.enrichment_path(self.out, "stil", "001").read_text(encoding="utf-8"))
        self.assertTrue(stored["footnotes"][0]["edited"])

    def test_unveraenderter_text_setzt_edited_nicht(self) -> None:
        view = self.view()
        result = er.update_notes(self.out, "stil", "001", revision=view["revision"], changes=[
            {"id": "fn_001_01", "note": "Russisches Wegemaß, etwa 1,07 km."},
        ])
        self.assertNotIn("edited", result["footnotes"][0])

    def test_validator_blockiert_spekulative_freigabe_und_schreibt_nichts(self) -> None:
        view = self.view()
        before = ef.enrichment_path(self.out, "stil", "001").read_bytes()
        with self.assertRaises(er.ReviewError) as caught:
            er.update_notes(self.out, "stil", "001", revision=view["revision"], changes=[
                {"id": "fn_001_01", "status": "approved", "note": "Vermutlich ein Längenmaß."},
            ])
        self.assertIn("spekulativ", str(caught.exception))
        self.assertEqual(ef.enrichment_path(self.out, "stil", "001").read_bytes(), before)

    def test_figurenname_in_phrase_blockiert(self) -> None:
        self.write_notes("001", [note("fn_001_01", phrase="Los", text="Ein Name.", paragraph=1)])
        view = self.view()
        self.write_bible([{"id": "l", "name": "Los", "aliases": [], "status": "approved", "first_chapter": "001"}])
        with self.assertRaises(er.ReviewError):
            er.update_notes(self.out, "stil", "001", revision=view["revision"],
                            changes=[{"id": "fn_001_01", "status": "approved"}])

    def test_alle_uebrigen_freigeben_prueft_nur_neue(self) -> None:
        view = self.view()
        result = er.update_notes(self.out, "stil", "001", revision=view["revision"], approve_rest=True)
        self.assertEqual(result["counts"]["approved"], 2)

    def test_ungueltige_eingaben(self) -> None:
        revision = self.view()["revision"]
        bad = [
            [{"id": "nope", "status": "approved"}],
            [{"id": "fn_001_01", "status": "vielleicht"}],
            [{"id": "fn_001_01", "type": "magie"}],
            [{"id": "fn_001_01", "note": ""}],
        ]
        for changes in bad:
            with self.assertRaises(er.ReviewError, msg=str(changes)):
                er.update_notes(self.out, "stil", "001", revision=revision,
                                changes=changes + ([{"id": "fn_001_01", "status": "approved"}] if "note" in changes[0] else []))

    def test_veraltete_revision(self) -> None:
        view = self.view()
        er.update_notes(self.out, "stil", "001", revision=view["revision"], changes=[{"id": "fn_001_02", "status": "rejected"}])
        with self.assertRaises(er.ConflictError):
            er.update_notes(self.out, "stil", "001", revision=view["revision"], changes=[{"id": "fn_001_02", "status": "approved"}])

    def test_pfadschutz_und_fehlende_datei(self) -> None:
        for chapter in ("../001", "999", "002"):
            with self.assertRaises(er.ReviewError, msg=chapter):
                er.notes_view(self.out, "stil", chapter)
        with self.assertRaises(er.ReviewError):
            er.notes_view(self.out, "../x", "001")
        with self.assertRaises(er.ReviewError):
            er.update_notes(self.out, "stil", "../001", revision="")

    def test_veraltetes_kapitel_wird_markiert(self) -> None:
        self.write_notes("001", [note()], sha="alt")
        self.assertTrue(self.view()["stale"])
        self.assertTrue(er.notes_overview(self.out, "stil")[0]["stale"])

    def test_kaputte_datei_wird_gemeldet(self) -> None:
        ef.enrichment_path(self.out, "stil", "001").write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(er.ReviewError):
            self.view()
        self.assertIn("problem", er.notes_overview(self.out, "stil")[0])


if __name__ == "__main__":
    unittest.main()
