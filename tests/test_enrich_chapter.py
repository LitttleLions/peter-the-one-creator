from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import enrich_chapter  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.book_project import write_yaml  # noqa: E402

TEXT = "Los stand am Tor.\n\nEr sah drei Werst weit zur Petrowski-Insel.\n\nGussew kam mit einer Papyrossa."


class FakeClient:
    last_usage = {"total_tokens": 5}

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, system, user, temperature=0.4, max_tokens=4000, model=None):  # noqa: ANN001
        self.calls += 1
        return json.dumps({"footnotes": [{"scene": 1, "paragraph": 2, "phrase": "Werst", "note": "Wegemaß, etwa 1,07 km.", "type": "unit"}]})


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        book_root = self.root / "books" / "b"
        write_yaml(
            book_root / "book.yaml",
            {"id": "b", "title": "B", "author": "A", "source_path": "source/x.md",
             "source_lang": "de", "target_lang": "de", "style_mode": "stil"},
        )
        for number in ("001", "002"):
            scene = book_root / "work" / "scenes" / "de" / "stil" / number
            scene.mkdir(parents=True)
            (scene / "scene-01.md").write_text(TEXT + "\n", encoding="utf-8")
        self.enrichment = book_root / "work" / "enrichment" / "stil"
        self.client = FakeClient()
        patcher = patch.object(ef.OpenRouterClient, "from_env", classmethod(lambda cls, **kw: self.client))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with patch.object(enrich_chapter, "REPO_ROOT", self.root), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = enrich_chapter.main(["--book", "b", *argv])
            except SystemExit as exc:  # argparse
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_json_schreibt_nichts_und_nennt_kosten(self) -> None:
        code, out, _ = self.run_cli("--provider", "openrouter", "--dry-run", "--json")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["estimate"]["calls"], 2)
        self.assertTrue(report["estimate"]["price_known"])
        self.assertGreater(report["estimate"]["usd_max"], report["estimate"]["usd"])
        self.assertEqual(self.client.calls, 0)
        self.assertFalse(self.enrichment.exists())

    def test_dry_run_text_zeigt_schaetzung(self) -> None:
        _, out, _ = self.run_cli("--provider", "openrouter", "--dry-run")
        self.assertIn("Schätzung", out)
        self.assertIn("USD", out)

    def test_bereich_und_cache(self) -> None:
        self.assertEqual(self.run_cli("--provider", "openrouter", "--from", "001", "--to", "001")[0], 0)
        self.assertEqual(self.client.calls, 1)
        self.assertTrue((self.enrichment / "001.json").exists())
        self.assertFalse((self.enrichment / "002.json").exists())
        self.run_cli("--provider", "openrouter")
        self.assertEqual(self.client.calls, 2)  # 001 aus dem Cache

    def test_status_freigeben_ablehnen_und_auflisten(self) -> None:
        self.run_cli("--provider", "openrouter", "--chapter", "001")
        code, out, _ = self.run_cli("--status", "list", "--chapter", "001")
        self.assertIn("proposed", out)
        self.assertIn("fn_001_01", out)
        code, out, _ = self.run_cli("--status", "approve", "--ids", "fn_001_01")
        self.assertEqual(code, 0)
        data = json.loads((self.enrichment / "001.json").read_text(encoding="utf-8"))
        self.assertEqual(data["footnotes"][0]["status"], "approved")
        self.assertEqual(self.run_cli("--status", "reject", "--ids", "fn_001_01")[0], 0)
        self.assertEqual(self.run_cli("--status", "approve", "--ids", "fn_001_99", "--chapter", "001")[0], 1)

    def test_status_alle_freigeben_braucht_noten_mit_text(self) -> None:
        self.run_cli("--provider", "openrouter", "--chapter", "001")
        code, out, _ = self.run_cli("--status", "approve", "--all", "--chapter", "001")
        self.assertEqual(code, 0)
        self.assertIn("1 Note(n) gesetzt", out)

    def test_status_ohne_ids_ist_fehler(self) -> None:
        self.assertEqual(self.run_cli("--status", "approve")[0], 1)

    def test_status_und_erzeugung_nicht_kombinierbar(self) -> None:
        self.assertEqual(self.run_cli("--status", "list", "--provider", "openrouter")[0], 2)
        self.assertEqual(self.run_cli("--check", "--dry-run")[0], 2)
        self.assertEqual(self.run_cli("--json")[0], 2)

    def test_check_meldet_veralteten_text_mit_exit_0(self) -> None:
        self.run_cli("--provider", "openrouter", "--chapter", "001")
        scene = self.root / "books" / "b" / "work" / "scenes" / "de" / "stil" / "001" / "scene-01.md"
        scene.write_text(TEXT.replace("drei Werst", "drei Meilen") + "\n", encoding="utf-8")
        code, out, _ = self.run_cli("--check")
        self.assertEqual(code, 0)
        self.assertIn("veraltet", out)
        self.assertIn("fn_001_01", out)

    def test_kaputte_datei_ist_fehler_und_bleibt_unveraendert(self) -> None:
        self.enrichment.mkdir(parents=True)
        (self.enrichment / "001.json").write_text("{kaputt", encoding="utf-8")
        code, _, err = self.run_cli("--provider", "openrouter", "--chapter", "001")
        self.assertEqual(code, 1)
        self.assertIn("unlesbar", err)
        self.assertEqual((self.enrichment / "001.json").read_text(encoding="utf-8"), "{kaputt")

    def test_unbekannte_intensitaet_wird_abgelehnt(self) -> None:
        self.assertEqual(self.run_cli("--intensity", "extrem")[0], 2)


if __name__ == "__main__":
    unittest.main()
