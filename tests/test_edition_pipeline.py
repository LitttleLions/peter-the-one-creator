from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import edition_pipeline as ep  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.book_analysis import (  # noqa: E402
    bible_path,
    chapter_analysis_path,
    chapter_paragraphs,
    _paragraphs_digest,
)
from lib.output_paths import book_output_root  # noqa: E402
from lib.workbench_state import book_by_id  # noqa: E402

SCENE = "Los stand am Tor.\n\nEr sah drei Werst weit zur Insel.\n\nNoch eine Werst bis Moskau."


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


class PipelineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        book_root = self.root / "books" / "sample"
        write_yaml(book_root / "book.yaml", {
            "id": "sample", "title": "Sample", "author": "A", "source_path": "source/s.rtf",
            "source_lang": "ru", "target_lang": "de", "style_mode": "stil",
        })
        write_yaml(book_root / "names.yaml", {"entries": []})
        for chapter in ("001", "002"):
            scene_dir = book_root / "work" / "scenes" / "de" / "stil" / chapter
            scene_dir.mkdir(parents=True)
            (scene_dir / "scene-01.md").write_text(SCENE, encoding="utf-8")
        (self.root / "config").mkdir(exist_ok=True)
        self.book = book_by_id("sample", self.root)
        self.out = book_output_root(self.root, self.book)

    def stages(self) -> dict[str, dict]:
        result = ep.edition_stages(repo_root=self.root, book=self.book, style="stil")
        return {s["id"]: s for s in result["stages"]}

    def set_edition(self, modules: dict) -> None:
        export = self.root / "books" / "sample" / "export.yaml"
        export.write_text(yaml.safe_dump({"edition": {"modules": modules}}), encoding="utf-8")

    def write_analysis(self, chapter: str, sha: str | None = None) -> None:
        paragraphs = chapter_paragraphs(self.out, "stil", chapter)
        path = chapter_analysis_path(self.out, chapter)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "chapter": chapter, "style": "stil", "text_sha256": sha or _paragraphs_digest(paragraphs),
            "source": "heuristic", "characters": [], "terms": [], "places": [],
        }), encoding="utf-8")

    def write_bible(self, characters: list[dict]) -> None:
        path = bible_path(self.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"characters": characters, "terms": [], "places": []}), encoding="utf-8")

    def write_notes(self, chapter: str, notes: list[dict], sha: str | None = None) -> None:
        scenes = ef.read_scenes(self.out, "stil", chapter)
        data = ef.EnrichmentFile(
            chapter=chapter, style="stil", text_sha256=sha or ef._scenes_digest(scenes),
            source="manual", footnotes=notes,
        )
        ef.save_enrichment(ef.enrichment_path(self.out, "stil", chapter), data)


def note_dict(nid: str, status: str) -> dict:
    return {"id": nid, "status": status, "phrase": "Werst"}


class SelectScopeTests(unittest.TestCase):
    IDS = ["001", "002", "003", "003a", "010"]

    def test_scopes(self) -> None:
        self.assertEqual(ep.select_scope(self.IDS, "book", None, None, None), self.IDS)
        self.assertEqual(ep.select_scope(self.IDS, "chapter", "3", None, None), ["003"])
        self.assertEqual(ep.select_scope(self.IDS, "range", None, "002", "003a"), ["002", "003", "003a"])
        self.assertEqual(ep.select_scope(self.IDS, "range", None, "003a", None), ["003a", "010"])

    def test_ungueltige_eingaben(self) -> None:
        for args in (("chapter", "../1", None, None), ("chapter", None, None, None),
                     ("range", None, "x", None), ("alles", None, None, None)):
            with self.assertRaises(ep.PipelineError, msg=str(args)):
                ep.select_scope(self.IDS, *args)


class StagesTests(PipelineTestCase):
    def test_leeres_buch(self) -> None:
        stages = self.stages()
        self.assertEqual(stages["profile"]["state"], "todo")
        self.assertEqual(stages["analysis"]["state"], "todo")
        self.assertEqual(stages["characters"]["state"], "blocked")
        self.assertEqual(stages["names"]["state"], "blocked")
        self.assertEqual(stages["footnotes"]["state"], "skipped")
        self.assertEqual(stages["notes_review"]["state"], "skipped")
        self.assertEqual(stages["export"]["state"], "todo")

    def test_profil_erledigt_sobald_block_vorhanden(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}})
        stages = self.stages()
        self.assertEqual(stages["profile"]["state"], "done")
        self.assertIn("footnotes", stages["profile"]["active_modules"])

    def test_analyse_teilweise_vollstaendig_und_veraltet(self) -> None:
        self.write_analysis("001")
        self.assertEqual(self.stages()["analysis"]["state"], "todo")
        self.write_analysis("002")
        self.write_bible([])
        self.assertEqual(self.stages()["analysis"]["state"], "done")
        self.write_analysis("002", sha="alt")
        stage = self.stages()["analysis"]
        self.assertEqual(stage["state"], "stale")
        self.assertEqual(stage["stale_chapters"], ["002"])

    def test_kaputte_analyse_blockiert_statt_zu_scheitern(self) -> None:
        path = chapter_analysis_path(self.out, "001")
        path.parent.mkdir(parents=True)
        path.write_text("{kaputt", encoding="utf-8")
        stage = self.stages()["analysis"]
        self.assertEqual(stage["state"], "blocked")
        self.assertIn("001.json", stage["summary"])

    def test_figuren_und_namen(self) -> None:
        self.write_analysis("001")
        self.write_analysis("002")
        chars = [
            {"id": "a", "name": "Gussew", "aliases": [], "status": "proposed", "first_chapter": "001"},
            {"id": "b", "name": "Anna", "aliases": [], "status": "approved", "first_chapter": "001"},
        ]
        self.write_bible(chars)
        stages = self.stages()
        self.assertEqual(stages["characters"]["state"], "todo")
        self.assertEqual(stages["characters"]["proposed"], 1)
        self.assertEqual(stages["names"]["state"], "blocked")  # erst Figuren prüfen
        chars[0]["status"] = "rejected"
        self.write_bible(chars)
        stages = self.stages()
        self.assertEqual(stages["characters"]["state"], "done")
        self.assertEqual(stages["names"]["state"], "todo")
        self.assertEqual(stages["names"]["pending"], 1)  # Anna fehlt in names.yaml
        write_yaml(self.root / "books" / "sample" / "names.yaml", {"entries": [
            {"source": "Anna", "target": "Anna", "type": "person", "status": "approved"},
        ]})
        self.assertEqual(self.stages()["names"]["state"], "done")

    def test_fussnoten_stufen(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}})
        self.write_analysis("001")
        self.write_analysis("002")
        self.write_bible([])
        stages = self.stages()
        self.assertEqual(stages["footnotes"]["state"], "todo")
        self.assertEqual(stages["notes_review"]["state"], "blocked")
        note = {"id": "fn_001_01", "status": "proposed", "phrase": "Werst"}
        self.write_notes("001", [note])
        stages = self.stages()
        self.assertEqual(stages["footnotes"]["state"], "todo")  # 1 von 2 Kapiteln
        self.assertEqual(stages["notes_review"]["state"], "todo")
        self.write_notes("002", [])
        self.assertEqual(self.stages()["footnotes"]["state"], "done")
        self.write_notes("001", [{**note, "status": "approved"}])
        stages = self.stages()
        self.assertEqual(stages["notes_review"]["state"], "done")
        self.assertEqual(stages["notes_review"]["approved"], 1)
        self.assertEqual(stages["export"]["warnings"], [])
        self.write_notes("002", [], sha="alt")
        self.assertEqual(self.stages()["footnotes"]["state"], "stale")

    def test_export_warnt_bei_aktivem_modul_ohne_freigaben(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}, "cast_list": {"enabled": True}})
        warnings = self.stages()["export"]["warnings"]
        self.assertEqual(len(warnings), 2)

    def test_export_warnt_bei_teilweise_freigegebenen_fussnoten(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}})
        self.write_analysis("001")
        self.write_analysis("002")
        self.write_bible([])
        self.write_notes("001", [note_dict("fn_001_01", "approved"), note_dict("fn_001_02", "proposed")])
        self.write_notes("002", [note_dict("fn_002_01", "proposed"), note_dict("fn_002_02", "proposed")])
        warnings = self.stages()["export"]["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("nur 1 von 4 Noten freigegeben", warnings[0])
        self.assertIn("1 von 2 Kapiteln ohne freigegebene Note", warnings[0])
        self.assertIn("3 Noten stehen nicht im Buch", warnings[0])

    def test_export_warnt_bei_schauplatzkarte_ohne_genug_orte(self) -> None:
        self.set_edition({"map": {"enabled": True}})
        warnings = self.stages()["export"]["warnings"]
        self.assertTrue(any("Schauplatz-Karte" in w for w in warnings))
        self.assertFalse(any("noch nicht umgesetzt" in w for w in warnings))

    def test_export_warnt_bei_beziehungskarte_ohne_genug_beziehungen(self) -> None:
        self.set_edition({"relation_map": {"enabled": True}})
        warnings = self.stages()["export"]["warnings"]
        self.assertTrue(any("Beziehungskarte" in w for w in warnings))
        self.assertFalse(any("noch nicht umgesetzt" in w for w in warnings))

    def test_kontextseiten_und_zitate_stufen(self) -> None:
        from lib import edition_extras as ex

        stages = self.stages()
        self.assertEqual((stages["context"]["state"], stages["mottos"]["state"]), ("skipped", "skipped"))
        self.set_edition({"context_page": {"enabled": True}, "epigraph": {"enabled": True}})
        stages = self.stages()
        self.assertEqual(stages["context"]["state"], "todo")
        self.assertEqual(stages["mottos"]["state"], "todo")
        self.assertEqual(len(stages["export"]["warnings"]), 2)
        para = ("Satz über die Zeit und ihre Dinge. " * 12)[:399] + "."
        for chapter in ("001", "002"):
            scenes = ef.read_scenes(self.out, "stil", chapter)
            ex.save_context(ex.context_path(self.out, "stil", chapter), ex.ContextPage(
                chapter=chapter, style="stil", text_sha256=ef._scenes_digest(scenes), source="manual",
                paragraphs=[para] * 3, status="approved" if chapter == "001" else "proposed",
            ))
        stages = self.stages()
        self.assertEqual(stages["context"]["state"], "todo")  # 002 wartet auf Prüfung
        self.assertEqual((stages["context"]["approved"], stages["context"]["proposed"]), (1, 1))
        page = ex.load_context(ex.context_path(self.out, "stil", "002"))
        page.status = "rejected"
        ex.save_context(ex.context_path(self.out, "stil", "002"), page)
        self.assertEqual(self.stages()["context"]["state"], "done")
        page.text_sha256 = "alt"
        ex.save_context(ex.context_path(self.out, "stil", "002"), page)
        self.assertEqual(self.stages()["context"]["state"], "stale")
        ex.save_mottos(self.out, [{"chapter": "001", "text": "Z", "source": "Q", "year": 1900, "public_domain": "gemeinfrei"}])
        stages = self.stages()
        self.assertEqual(stages["mottos"]["state"], "done")
        self.assertEqual(stages["export"]["warnings"], [])

    def test_notenzusammenfassung_nennt_kapitel_und_gesamtzahl(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}})
        self.write_analysis("001")
        self.write_analysis("002")
        self.write_bible([])
        self.write_notes("001", [note_dict("fn_001_01", "proposed"), note_dict("fn_001_02", "approved")])
        self.write_notes("002", [note_dict("fn_002_01", "proposed")])
        summary = self.stages()["notes_review"]["summary"]
        self.assertIn("2 Noten in 2 Kapiteln", summary)
        self.assertIn("1 freigegeben", summary)

    def test_stil_wird_validiert(self) -> None:
        with self.assertRaises(ep.PipelineError):
            ep.edition_stages(repo_root=self.root, book=self.book, style="../x")

    def test_schnell_genug(self) -> None:
        self.set_edition({"footnotes": {"enabled": True}})
        start = time.perf_counter()
        self.stages()
        self.assertLess(time.perf_counter() - start, 0.3)


class JobLockTests(PipelineTestCase):
    def write_job(self, job_id: str, kind: str, status: str, book_id: str = "sample") -> None:
        jobs = self.root / "var" / "dashboard-jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        (jobs / f"{job_id}.json").write_text(json.dumps({
            "job_id": job_id, "book_id": book_id, "kind": kind, "status": status, "pid": 4242,
            "log_path": f"var/dashboard-jobs/{job_id}.log", "started_at": "2026-12-04T12:00:00",
        }), encoding="utf-8")

    def test_laufender_job_sperrt_nur_dieses_buch(self) -> None:
        self.write_job("a", "enrich", "running")
        with patch("lib.dashboard_jobs.process_running", return_value=True):
            self.assertEqual(ep.running_book_job(self.root, "sample")["job_id"], "a")
            self.assertIsNone(ep.running_book_job(self.root, "anderes"))

    def test_beendete_verwaiste_und_fremde_jobs_sperren_nicht(self) -> None:
        self.write_job("done", "enrich", "completed")
        self.write_job("tr", "translate", "running")
        self.write_job("ghost", "export", "running")
        with patch("lib.dashboard_jobs.process_running", side_effect=lambda pid: False):
            self.assertIsNone(ep.running_book_job(self.root, "sample"))
        # verwaister Job wurde als stale abgeschlossen, nicht als laufend gemeldet
        stored = json.loads((self.root / "var" / "dashboard-jobs" / "ghost.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["status"], "stale")

    def test_stufen_melden_busy(self) -> None:
        self.write_job("a", "analyze_book", "running")
        with patch("lib.dashboard_jobs.process_running", return_value=True):
            result = ep.edition_stages(repo_root=self.root, book=self.book, style="stil")
        self.assertEqual(result["busy"], {"job_id": "a", "kind": "analyze_book"})


if __name__ == "__main__":
    unittest.main()
