from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient

from webapp.backend.main import create_app


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


class BackendApiTests(unittest.TestCase):
    def make_repo(self) -> Path:
        root = Path(self.tmp.name)
        book_root = root / "books" / "sample"
        write_yaml(
            book_root / "book.yaml",
            {
                "id": "sample",
                "title": "Sample Book",
                "author": "Author",
                "source_path": "source/sample.rtf",
                "source_lang": "ru",
                "target_lang": "de",
                "style_mode": "stil",
            },
        )
        work = book_root / "work"
        (work / "chapters").mkdir(parents=True)
        (work / "scenes" / "ru" / "001").mkdir(parents=True)
        (work / "scenes" / "ru" / "002").mkdir(parents=True)
        (work / "scenes" / "de" / "stil" / "001").mkdir(parents=True)
        (book_root / "styles").mkdir(parents=True)
        (root / "config").mkdir(parents=True)
        (work / "chapters" / "001-source.md").write_text("source 1", encoding="utf-8")
        (work / "chapters" / "002-source.md").write_text("source 2", encoding="utf-8")
        (work / "scenes" / "ru" / "001" / "scene-01.md").write_text("ru1", encoding="utf-8")
        (work / "scenes" / "ru" / "002" / "scene-01.md").write_text("ru2", encoding="utf-8")
        (work / "scenes" / "de" / "stil" / "001" / "scene-01.md").write_text("de1", encoding="utf-8")
        (book_root / "styles" / "stil.md").write_text("# Stil\n", encoding="utf-8")
        (book_root / "status" / "logs").mkdir(parents=True)
        (book_root / "status" / "logs" / "001.log.md").write_text("status log\nline 2", encoding="utf-8")
        (root / "var" / "dashboard-jobs").mkdir(parents=True)
        (root / "var" / "dashboard-jobs" / "20260101-000000-export-sample-stil.log").write_text("job log\nline 2", encoding="utf-8")
        (root / "var" / "dashboard-jobs" / "20260101-000000-export-other-stil.log").write_text("fremd", encoding="utf-8")
        write_yaml(
            book_root / "names.yaml",
            {
                "entries": [
                    {
                        "source": "Пётр",
                        "target": "Peter",
                        "aliases": ["Petr"],
                        "type": "person",
                        "status": "approved",
                        "note": "Zar",
                    }
                ]
            },
        )
        write_yaml(
            root / "config" / "models.yaml",
            {
                "models": [
                    {
                        "id": "anthropic/claude-sonnet-4.6",
                        "name": "Claude Sonnet 4.6",
                        "provider": "Anthropic",
                    }
                ]
            },
        )
        return root

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo_root = self.make_repo()
        self.client = TestClient(create_app(self.repo_root))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_health(self) -> None:
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_books_summary(self) -> None:
        response = self.client.get("/api/books")

        self.assertEqual(response.status_code, 200)
        books = response.json()["books"]
        self.assertEqual(len(books), 1)
        self.assertEqual(books[0]["id"], "sample")
        self.assertEqual(books[0]["chapters"], 2)
        self.assertEqual(books[0]["missing_scenes"], 1)

    def test_book_detail_and_404(self) -> None:
        response = self.client.get("/api/books/sample")
        missing = self.client.get("/api/books/missing")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["book"]["title"], "Sample Book")
        self.assertEqual(missing.status_code, 404)

    def test_chapters_for_selected_style(self) -> None:
        response = self.client.get("/api/books/sample/chapters?style=stil")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["style"], "stil")
        by_id = {row["Kapitel"]: row for row in body["chapters"]}
        self.assertEqual(by_id["001"]["RU"], 1)
        self.assertEqual(by_id["001"]["DE"], 1)
        self.assertEqual(by_id["002"]["Fehlt"], 1)

    def test_styles_and_models(self) -> None:
        styles = self.client.get("/api/books/sample/styles")
        models = self.client.get("/api/models")

        self.assertEqual(styles.status_code, 200)
        self.assertEqual(styles.json()["default_style"], "stil")
        self.assertEqual(styles.json()["styles"][0]["id"], "stil")
        self.assertEqual(models.status_code, 200)
        self.assertEqual(models.json()["models"][0]["id"], "anthropic/claude-sonnet-4.6")

    def test_live_models_endpoint(self) -> None:
        payload = {"models": [{"id": "google/neu"}], "fetched_at": 1.0, "source": "live", "error": None}
        with patch("webapp.backend.main.live_models", return_value=payload) as mocked:
            ok = self.client.get("/api/models/live?refresh=true")
        self.assertEqual((ok.status_code, ok.json()["models"][0]["id"]), (200, "google/neu"))
        self.assertTrue(mocked.call_args.kwargs["refresh"])
        from lib.models_live import ModelsLiveError

        with patch("webapp.backend.main.live_models", side_effect=ModelsLiveError("kein Schluessel")):
            bad = self.client.get("/api/models/live")
        self.assertEqual((bad.status_code, bad.json()["detail"]), (502, "kein Schluessel"))

    def test_modellauswahl_kurzliste_standard_und_buchwahl(self) -> None:
        empty = self.client.get("/api/model-selection?book_id=sample").json()
        self.assertEqual((empty["shortlist"], empty["effective"]["context"]), ([], ""))
        self.assertEqual(sorted(empty["builtin"]), ["analyze", "context", "footnotes"])
        self.assertTrue(all("/" in model for model in empty["builtin"].values()))
        put = self.client.put("/api/model-selection", json={"shortlist": ["a/eins", "b/zwei"], "defaults": {"context": "a/eins"}})
        self.assertEqual(put.status_code, 200)
        book = self.client.put("/api/model-selection", json={"book_id": "sample", "book": {"context": "b/zwei"}}).json()
        self.assertEqual((book["effective"]["context"], book["book"]), ("b/zwei", {"context": "b/zwei"}))
        self.assertEqual(self.client.get("/api/model-selection").json()["effective"]["context"], "a/eins")
        self.assertEqual(self.client.put("/api/model-selection", json={"defaults": {"context": "x/fremd"}}).status_code, 400)
        self.assertEqual(self.client.get("/api/model-selection?book_id=gibtsnicht").status_code, 404)

    def test_ungueltige_modell_id_wird_abgelehnt(self) -> None:
        response = self.client.post(
            "/api/books/sample/edition/estimate",
            json={"step": "context", "style": "stil", "scope": "book", "model": "../boese id"},
        )
        self.assertGreaterEqual(response.status_code, 400)

    def test_names(self) -> None:
        response = self.client.get("/api/books/sample/names")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["book_id"], "sample")
        self.assertEqual(body["names"][0]["source"], "Пётр")
        self.assertEqual(body["names"][0]["target"], "Peter")
        self.assertEqual(body["names"][0]["aliases"], "Petr")

    def test_illustration_setting_roundtrip(self) -> None:
        empty = self.client.get("/api/books/sample")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()["summary"].get("illustration_setting") or "", "")

        response = self.client.put(
            "/api/books/sample/illustration-setting",
            json={
                "illustration_setting": (
                    "Imperial Russia, painterly literary illustration, "
                    "atmospheric light, clear central figure."
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["saved"])
        self.assertIn("painterly literary illustration", body["illustration_setting"])
        self.assertIn(
            "painterly literary illustration",
            body["summary"]["illustration_setting"],
        )

        yaml_text = (self.repo_root / "books" / "sample" / "book.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("illustration_setting: >-", yaml_text)
        self.assertIn("painterly literary illustration", yaml_text)

        too_long = self.client.put(
            "/api/books/sample/illustration-setting",
            json={"illustration_setting": "x" * 4001},
        )
        self.assertEqual(too_long.status_code, 400)

    def test_gitignore_settings_toggle(self) -> None:
        initial = self.client.get("/api/books/sample/gitignore")
        self.assertEqual(initial.status_code, 200)
        body = initial.json()
        self.assertTrue(body["large_assets"])
        self.assertIn("/assets/master/", body["patterns"])
        self.assertEqual(body["gitignore_path"], "books/sample/.gitignore")
        # Ohne verwalteten Abschnitt ist der Zustand "abweichend".
        self.assertEqual(body["state"], "abweichend")

        off = self.client.put(
            "/api/books/sample/gitignore", json={"large_assets": False}
        )
        self.assertEqual(off.status_code, 200)
        off_body = off.json()
        self.assertTrue(off_body["saved"])
        self.assertFalse(off_body["large_assets"])
        self.assertEqual(off_body["patterns"], [])
        self.assertEqual(off_body["state"], "ok")

        book_yaml = self.repo_root / "books" / "sample" / "book.yaml"
        yaml_text = book_yaml.read_text(encoding="utf-8")
        self.assertIn("gitignore:", yaml_text)
        self.assertIn("large_assets: false", yaml_text)
        # Der Illustration-Setting-Block darf nicht beschaedigt werden.
        self.assertIn("Sample Book", yaml_text)

        gitignore = self.repo_root / "books" / "sample" / ".gitignore"
        self.assertTrue(gitignore.is_file())
        self.assertIn("Kein Ausschluss", gitignore.read_text(encoding="utf-8"))

        on = self.client.put(
            "/api/books/sample/gitignore", json={"large_assets": True}
        )
        self.assertEqual(on.status_code, 200)
        self.assertTrue(on.json()["large_assets"])
        self.assertIn("/assets/master/", on.json()["patterns"])
        self.assertEqual(on.json()["state"], "ok")

    def test_gitignore_settings_keeps_foreign_lines(self) -> None:
        gitignore = self.repo_root / "books" / "sample" / ".gitignore"
        gitignore.parent.mkdir(parents=True, exist_ok=True)
        gitignore.write_text("eigene-regel/\n", encoding="utf-8")

        self.client.put("/api/books/sample/gitignore", json={"large_assets": True})
        text = gitignore.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("eigene-regel/"))
        self.assertIn("/assets/master/", text)

        # Erneutes Speichern haengt keinen zweiten Abschnitt an.
        self.client.put("/api/books/sample/gitignore", json={"large_assets": True})
        again = gitignore.read_text(encoding="utf-8")
        self.assertEqual(text.count("/assets/master/"), 1)
        self.assertEqual(text, again)

    def test_gitignore_settings_404_for_unknown_book(self) -> None:
        response = self.client.get("/api/books/missing/gitignore")
        self.assertEqual(response.status_code, 404)

    def test_logs_list_and_detail(self) -> None:
        response = self.client.get("/api/logs?book_id=sample")

        self.assertEqual(response.status_code, 200)
        logs = response.json()["logs"]
        sources = {item["source"] for item in logs}
        self.assertIn("dashboard-job", sources)
        self.assertIn("book-status", sources)
        names = {item["name"] for item in logs}
        self.assertIn("20260101-000000-export-sample-stil.log", names)
        self.assertNotIn("20260101-000000-export-other-stil.log", names)

        detail = self.client.get(f"/api/logs/{logs[0]['id']}?lines=1")

        self.assertEqual(detail.status_code, 200)
        body = detail.json()
        self.assertIn("line 2", body["content"])
        self.assertTrue(body["truncated"])

    def test_jobs_list(self) -> None:
        jobs_dir = self.repo_root / "var" / "dashboard-jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        (jobs_dir / "job-1.json").write_text(
            json.dumps({
                "job_id": "job-1",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "kind": "review",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-1.log",
            }),
            encoding="utf-8",
        )

        response = self.client.get("/api/jobs")

        self.assertEqual(response.status_code, 200)
        jobs = response.json()["jobs"]
        self.assertEqual(jobs[0]["job_id"], "job-1")
        self.assertFalse(jobs[0]["running"])
        self.assertEqual(jobs[0]["progress"], {"done": None, "total": None})

    def test_job_detail_includes_log_tail_and_progress(self) -> None:
        jobs_dir = self.repo_root / "var" / "dashboard-jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        (jobs_dir / "job-2.log").write_text(
            "\n".join([
                "start",
                "[1/3] Kapitel 001",
                "[2/3] Kapitel 002",
            ]),
            encoding="utf-8",
        )
        (jobs_dir / "job-2.json").write_text(
            json.dumps({
                "job_id": "job-2",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "kind": "review",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-2.log",
            }),
            encoding="utf-8",
        )

        response = self.client.get("/api/jobs/job-2?log_lines=2")
        missing = self.client.get("/api/jobs/missing")

        self.assertEqual(response.status_code, 200)
        job = response.json()["job"]
        self.assertEqual(job["job_id"], "job-2")
        self.assertEqual(job["progress"], {"done": 2, "total": 3})
        self.assertNotIn("start", job["log_tail"])
        self.assertIn("[2/3] Kapitel 002", job["log_tail"])
        self.assertEqual(missing.status_code, 404)

    def test_stop_non_running_job_returns_current_detail(self) -> None:
        jobs_dir = self.repo_root / "var" / "dashboard-jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        (jobs_dir / "job-3.json").write_text(
            json.dumps({
                "job_id": "job-3",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "kind": "review",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-3.log",
            }),
            encoding="utf-8",
        )

        response = self.client.post("/api/jobs/job-3/stop")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["stopped"])
        self.assertEqual(body["job"]["job_id"], "job-3")
        self.assertEqual(body["message"], "Job laeuft nicht.")

    def test_action_plan_translate_batch(self) -> None:
        response = self.client.post(
            "/api/actions/plan",
            json={
                "action": "translate_batch",
                "book_id": "sample",
                "style": "stil",
                "provider": "ollama",
                "ollama_model": "gemma4:latest",
                "scope": "Bereich",
                "start_chapter": "001",
                "end_chapter": "002",
                "chunk_char_limit": 9000,
                "dry_run": True,
                "assemble_after": True,
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["action"], "translate_batch")
        self.assertEqual(body["command"][0], "tools/translate_batch.py")
        self.assertIn("--from", body["command"])
        self.assertIn("--to", body["command"])
        self.assertIn("--dry-run", body["command"])
        self.assertIn("--assemble-after", body["command"])

    def test_action_plan_init_book_does_not_require_existing_book(self) -> None:
        response = self.client.post(
            "/api/actions/plan",
            json={
                "action": "init_book",
                "source": "books/Author - Title.rtf",
                "title": "Title",
                "author": "Author",
                "style": "stil",
                "source_lang": "pl",
                "target_lang": "de",
                "ruleset_apply": True,
            },
        )

        self.assertEqual(response.status_code, 200)
        command = response.json()["command"]
        self.assertEqual(command[0], "tools/init_book.py")
        self.assertIn("--ruleset-apply", command)
        self.assertIn("pl", command)

    def test_action_plan_rejects_unknown_action_and_missing_book(self) -> None:
        unknown = self.client.post(
            "/api/actions/plan",
            json={"action": "unknown", "book_id": "sample"},
        )
        missing_book = self.client.post(
            "/api/actions/plan",
            json={
                "action": "extract_scenes",
                "book_id": "missing",
                "chapter": "001",
            },
        )

        self.assertEqual(unknown.status_code, 400)
        self.assertIn("Unbekannte Action", unknown.json()["detail"])
        self.assertEqual(missing_book.status_code, 404)

    def test_action_plan_analyze_book(self) -> None:
        response = self.client.post(
            "/api/actions/plan",
            json={
                "action": "analyze_book",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "scope": "chapter",
                "chapter": "001",
                "dry_run": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        command = response.json()["command"]
        self.assertEqual(command[0], "tools/analyze_book.py")
        self.assertIn("--dry-run", command)
        self.assertEqual(command[command.index("--chapter") + 1], "001")

    def test_action_plan_enrich_und_pfadschutz(self) -> None:
        ok = self.client.post(
            "/api/actions/plan",
            json={"action": "enrich", "book_id": "sample", "style": "stil", "provider": "openrouter",
                  "scope": "chapter", "chapter": "003", "intensity": "light", "dry_run": True},
        )
        self.assertEqual(ok.status_code, 200)
        command = ok.json()["command"]
        self.assertEqual(command[0], "tools/enrich_chapter.py")
        self.assertEqual(command[command.index("--chapter") + 1], "003")
        for payload in (
            {"style": "../x"},
            {"scope": "chapter", "chapter": "../003"},
            {"provider": "openrouter"},  # ohne Kostenfreigabe
        ):
            body = {"action": "enrich", "book_id": "sample", "style": "stil", "provider": "none", **payload}
            self.assertEqual(self.client.post("/api/actions/plan", json=body).status_code, 400, payload)

    def test_job_start_enrich_braucht_kostenfreigabe(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-en", "status": "running", "book_id": "sample", "style": "stil",
                "provider": "openrouter", "kind": "enrich", "started_at": "2026-12-04T12:00:00",
                "log_path": "var/dashboard-jobs/job-en.log",
            }
            body = {"action": "enrich", "book_id": "sample", "style": "stil", "provider": "openrouter"}
            refused = self.client.post("/api/jobs", json=body)
            allowed = self.client.post("/api/jobs", json={**body, "allow_paid_llm": True})
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(start_job.call_args.kwargs["kind"], "enrich")

    def test_job_start_allows_analyze_book(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-an",
                "status": "running",
                "book_id": "sample",
                "style": "stil",
                "provider": "none",
                "kind": "analyze_book",
                "started_at": "2026-12-03T12:00:00",
                "log_path": "var/dashboard-jobs/job-an.log",
            }
            response = self.client.post(
                "/api/jobs",
                json={"action": "analyze_book", "book_id": "sample", "style": "stil", "provider": "none"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["job"]["kind"], "analyze_book")
        self.assertEqual(start_job.call_args.kwargs["kind"], "analyze_book")
        self.assertEqual(start_job.call_args.kwargs["provider"], "none")

    def test_job_start_allows_translate_batch(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-start",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "ollama",
                "kind": "batch",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-start.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "translate_batch",
                    "book_id": "sample",
                    "style": "stil",
                    "provider": "ollama",
                    "ollama_model": "gemma4:latest",
                    "scope": "Aktuelles Kapitel",
                    "chapter": "001",
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["job_id"], "job-start")
        self.assertEqual(body["job"]["kind"], "batch")
        self.assertEqual(body["command"][0], "tools/translate_batch.py")
        start_job.assert_called_once()
        self.assertEqual(start_job.call_args.kwargs["kind"], "batch")
        self.assertEqual(start_job.call_args.kwargs["provider"], "ollama")

    def test_job_start_allows_translate_chapter_scene(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-translate",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "kind": "translate",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-translate.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "translate_chapter",
                    "book_id": "sample",
                    "style": "stil",
                    "provider": "openrouter",
                    "model": "anthropic/claude-sonnet-4.6",
                    "chapter": "001",
                    "scene": "01",
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["job_id"], "job-translate")
        self.assertIn("--scene", body["command"])
        self.assertEqual(start_job.call_args.kwargs["kind"], "translate")

    def test_job_start_allows_review(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-review",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "review:none",
                "kind": "review",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-review.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "review",
                    "book_id": "sample",
                    "style": "stil",
                    "scope": "Aktuelles Kapitel",
                    "chapter": "001",
                    "llm": "none",
                    "fail_on_errors": True,
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["job_id"], "job-review")
        self.assertEqual(body["job"]["provider"], "review:none")
        self.assertIn("--fail-on-errors", body["command"])
        self.assertEqual(start_job.call_args.kwargs["kind"], "review")

    def test_job_start_allows_export(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-export",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "export:pdf",
                "kind": "export",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-export.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "export",
                    "book_id": "sample",
                    "style": "stil",
                    "scope": "chapter",
                    "chapter": "001",
                    "export_format": "pdf",
                    "allow_partial": True,
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["job_id"], "job-export")
        self.assertEqual(body["job"]["provider"], "export:pdf")
        self.assertIn("--allow-partial", body["command"])
        self.assertEqual(start_job.call_args.kwargs["kind"], "export")

    def test_job_start_allows_paperback_export(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-paperback",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "export:paperback",
                "kind": "export",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-paperback.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "export",
                    "book_id": "sample",
                    "style": "stil",
                    "scope": "book",
                    "export_format": "paperback",
                    "allow_review_errors": True,
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["provider"], "export:paperback")
        self.assertIn("--format", body["command"])
        self.assertIn("paperback", body["command"])
        self.assertIn("--allow-review-errors", body["command"])

    def test_job_start_allows_paperback_complete_export(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-complete",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "export:paperback-complete",
                "kind": "export",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-complete.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "export",
                    "book_id": "sample",
                    "style": "stil",
                    "scope": "book",
                    "export_format": "paperback-complete",
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["provider"], "export:paperback-complete")
        self.assertIn("paperback-complete", body["command"])

    def test_job_start_forwards_print_options(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-print-opts",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "export:paperback",
                "kind": "export",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-print-opts.log",
                "trim_size": "6x9",
                "layout_profile": "classic",
                "illustration_mode": "inline",
            }

            response = self.client.post(
                "/api/jobs",
                json={
                    "action": "export",
                    "book_id": "sample",
                    "style": "stil",
                    "scope": "book",
                    "export_format": "paperback",
                    "trim_size": "6x9",
                    "layout_profile": "classic",
                    "illustration_mode": "inline",
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("--trim-size", body["command"])
        self.assertIn("6x9", body["command"])
        self.assertIn("--illustration-mode", body["command"])
        self.assertEqual(start_job.call_args.kwargs["extra"]["trim_size"], "6x9")

    def test_job_start_allows_build_shelf_website(self) -> None:
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-shelf",
                "status": "completed",
                "book_id": "website",
                "style": "",
                "provider": "build",
                "kind": "build_shelf_website",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-shelf.log",
            }

            response = self.client.post(
                "/api/jobs",
                json={"action": "build_shelf_website"},
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job"]["job_id"], "job-shelf")
        self.assertEqual(body["command"], ["tools/build_shelf_website.py"])
        self.assertEqual(start_job.call_args.kwargs["kind"], "build_shelf_website")
        self.assertEqual(start_job.call_args.kwargs["book_id"], "website")

    def test_website_settings_round_trip(self) -> None:
        export_path = self.repo_root / "books" / "sample" / "export.yaml"
        export_path.write_text(
            "\n".join([
                "book:",
                "  title: Sample Book",
                "  author: Author",
                "website:",
                "  enabled: false",
                "  amazon_url: ''",
                "  sort_order: 5",
                "",
            ]),
            encoding="utf-8",
        )
        covers = self.repo_root / "books" / "sample" / "assets" / "covers"
        covers.mkdir(parents=True)
        (covers / "cover.png").write_bytes(b"png")

        listed = self.client.get("/api/website/books")
        self.assertEqual(listed.status_code, 200)
        listed_body = listed.json()
        self.assertEqual(listed_body["enabled_count"], 0)
        self.assertEqual(listed_body["books"][0]["id"], "sample")
        self.assertFalse(listed_body["books"][0]["enabled"])
        self.assertTrue(listed_body["books"][0]["has_cover"])

        got = self.client.get("/api/books/sample/website")
        self.assertEqual(got.status_code, 200)
        self.assertFalse(got.json()["enabled"])
        self.assertEqual(got.json()["sort_order"], 5)

        saved = self.client.put(
            "/api/books/sample/website",
            json={
                "enabled": True,
                "amazon_url": "https://www.amazon.de/dp/example",
                "sort_order": 12,
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["enabled"])
        self.assertEqual(saved.json()["amazon_url"], "https://www.amazon.de/dp/example")
        self.assertEqual(saved.json()["sort_order"], 12)

        text = export_path.read_text(encoding="utf-8")
        self.assertIn("enabled: true", text)
        self.assertIn("amazon_url: https://www.amazon.de/dp/example", text)
        self.assertIn("sort_order: 12", text)
        self.assertIn("book:", text)

        enabled_only = self.client.get("/api/website/books?enabled_only=true")
        self.assertEqual(enabled_only.status_code, 200)
        self.assertEqual(enabled_only.json()["enabled_count"], 1)
        self.assertTrue(enabled_only.json()["books"][0]["has_amazon"])

    def test_edition_round_trip_erhaelt_kommentare(self) -> None:
        export_path = self.repo_root / "books" / "sample" / "export.yaml"
        export_path.write_text(
            "# Kopfkommentar\nbook:\n  title: Sample Book  # Titel\nwebsite:\n  enabled: false\n",
            encoding="utf-8",
        )
        got = self.client.get("/api/books/sample/edition")
        self.assertEqual(got.status_code, 200)
        body = got.json()
        self.assertTrue(body["modules"]["chapter_image"]["enabled"])
        self.assertFalse(body["modules"]["footnotes"]["enabled"])
        self.assertIn("klassiker-standard", body["profiles"])

        stale = self.client.put(
            "/api/books/sample/edition",
            json={"revision": "veraltet", "profile": None, "modules": {"footnotes": {"enabled": True}}},
        )
        self.assertEqual(stale.status_code, 409)
        self.assertNotIn("footnotes", export_path.read_text(encoding="utf-8"))

        saved = self.client.put(
            "/api/books/sample/edition",
            json={
                "revision": body["revision"],
                "profile": None,
                "modules": {"footnotes": {"enabled": True, "intensity": "light"}},
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertNotEqual(saved.json()["revision"], body["revision"])
        self.assertTrue(saved.json()["saved"])
        self.assertTrue(saved.json()["modules"]["footnotes"]["enabled"])
        self.assertEqual(saved.json()["modules"]["footnotes"]["intensity"], "light")

        text = export_path.read_text(encoding="utf-8")
        self.assertIn("# Kopfkommentar", text)
        self.assertIn("title: Sample Book  # Titel", text)
        self.assertIn("website:\n  enabled: false", text)
        again = self.client.get("/api/books/sample/edition").json()
        self.assertEqual(again["modules"]["footnotes"]["intensity"], "light")

    def test_edition_rejects_unknown_module(self) -> None:
        response = self.client.put(
            "/api/books/sample/edition",
            json={"revision": self.client.get("/api/books/sample/edition").json()["revision"],
                  "profile": None, "modules": {"wetter": {"enabled": True}}},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("wetter", response.json()["detail"])

    def test_edition_speichern_waehrend_job_ist_gesperrt(self) -> None:
        revision = self.client.get("/api/books/sample/edition").json()["revision"]
        with patch("webapp.backend.main.running_book_job", return_value={"kind": "enrich", "job_id": "j"}):
            response = self.client.put(
                "/api/books/sample/edition", json={"revision": revision, "profile": None, "modules": {}}
            )
        self.assertEqual(response.status_code, 409)

    def test_edition_unknown_book_404(self) -> None:
        self.assertEqual(self.client.get("/api/books/nope/edition").status_code, 404)

    def test_website_rejects_bad_amazon_url(self) -> None:
        response = self.client.put(
            "/api/books/sample/website",
            json={"enabled": True, "amazon_url": "not-a-url", "sort_order": 1},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("amazon_url", response.json()["detail"])

    def _write_job(self, job_id: str, kind: str, status: str, book_id: str = "sample") -> None:
        jobs_dir = self.repo_root / "var" / "dashboard-jobs"
        (jobs_dir / f"{job_id}.json").write_text(
            json.dumps({
                "job_id": job_id, "book_id": book_id, "style": "stil", "provider": "none",
                "kind": kind, "status": status, "pid": 4242,
                "log_path": f"var/dashboard-jobs/{job_id}.log", "started_at": "2026-12-04T12:00:00",
            }),
            encoding="utf-8",
        )

    def test_job_start_sperrt_buch_bei_laufendem_job(self) -> None:
        self._write_job("job-run", "analyze_book", "running")
        body = {"action": "enrich", "book_id": "sample", "style": "stil", "provider": "none"}
        with patch("lib.dashboard_jobs.process_running", return_value=True), patch(
            "webapp.backend.main.dashboard_jobs.start_job"
        ) as start_job:
            busy = self.client.post("/api/jobs", json=body)
            self.assertEqual(busy.status_code, 409)
            start_job.assert_not_called()
            export = self.client.post(
                "/api/jobs",
                json={
                    "action": "export", "book_id": "sample", "style": "stil", "scope": "chapter",
                    "chapter": "001", "export_format": "pdf", "allow_partial": True,
                },
            )
            self.assertEqual(export.status_code, 409)

    def test_job_start_sperre_ignoriert_beendete_und_andere_arten(self) -> None:
        self._write_job("job-done", "analyze_book", "completed")
        self._write_job("job-tr", "translate", "running")
        body = {"action": "enrich", "book_id": "sample", "style": "stil", "provider": "none"}
        with patch("lib.dashboard_jobs.process_running", return_value=True), patch(
            "webapp.backend.main.dashboard_jobs.start_job"
        ) as start_job:
            start_job.return_value = {
                "job_id": "job-new", "status": "running", "book_id": "sample", "style": "stil",
                "provider": "none", "kind": "enrich", "started_at": "2026-12-04T12:00:00",
                "log_path": "var/dashboard-jobs/job-new.log",
            }
            response = self.client.post("/api/jobs", json=body)
        self.assertEqual(response.status_code, 200)

    def test_edition_estimate_nennt_kosten_ohne_netzwerk(self) -> None:
        with patch("lib.enrich_footnotes.OpenRouterClient", side_effect=AssertionError("Netzwerk")), patch(
            "lib.book_analysis.OpenRouterClient", side_effect=AssertionError("Netzwerk")
        ):
            analyze = self.client.post(
                "/api/books/sample/edition/estimate",
                json={"step": "analyze", "style": "stil", "provider": "openrouter"},
            )
            notes = self.client.post(
                "/api/books/sample/edition/estimate",
                json={"step": "footnotes", "style": "stil", "provider": "openrouter"},
            )
        self.assertEqual(analyze.status_code, 200, analyze.text)
        self.assertEqual(analyze.json()["estimate"]["calls"], 1)
        self.assertTrue(analyze.json()["paid"])
        self.assertEqual(notes.status_code, 200, notes.text)
        self.assertEqual(notes.json()["counts"], {"openrouter": 1})
        # Dry-Run schreibt nichts
        work = self.repo_root / "books" / "sample" / "work"
        self.assertFalse((work / "enrichment").exists())
        self.assertFalse((work / "bible").exists())

    def test_edition_stages_endpoint(self) -> None:
        response = self.client.get("/api/books/sample/edition/stages")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual([s["id"] for s in body["stages"]][0], "profile")
        self.assertEqual(len(body["stages"]), 9)
        self.assertIsNone(body["busy"])
        self.assertEqual(self.client.get("/api/books/sample/edition/stages?style=../x").status_code, 400)
        self.assertEqual(self.client.get("/api/books/nope/edition/stages").status_code, 404)

    def _prepare_review_data(self) -> Path:
        work = self.repo_root / "books" / "sample" / "work"
        (work / "scenes" / "de" / "stil" / "001" / "scene-01.md").write_text(
            "Los stand am Tor.\n\nEr sah drei Werst weit.", encoding="utf-8"
        )
        (work / "bible").mkdir(parents=True)
        (work / "bible" / "book_bible.json").write_text(json.dumps({"characters": [
            {"id": "anna", "name": "Anna", "aliases": [], "status": "proposed", "first_chapter": "001"},
            {"id": "boris", "name": "Boris", "aliases": [], "status": "proposed", "first_chapter": "001"},
        ], "terms": [], "places": []}), encoding="utf-8")
        enrichment = work / "enrichment" / "stil"
        enrichment.mkdir(parents=True)
        from lib import enrich_footnotes as ef

        scenes = {1: ["Los stand am Tor.", "Er sah drei Werst weit."]}
        ef.save_enrichment(enrichment / "001.json", ef.EnrichmentFile(
            chapter="001", style="stil", text_sha256=ef._scenes_digest(scenes), source="manual",
            footnotes=[{"id": "fn_001_01", "scene": 1, "paragraph": 2, "phrase": "Werst",
                        "note": "Russisches Wegemaß, etwa 1,07 km.", "type": "unit", "status": "proposed"}],
        ))
        return work

    def test_bible_characters_roundtrip_und_konflikt(self) -> None:
        self._prepare_review_data()
        view = self.client.get("/api/books/sample/bible/characters").json()
        self.assertEqual(view["counts"]["proposed"], 2)
        saved = self.client.put(
            "/api/books/sample/bible/characters",
            json={"revision": view["revision"], "statuses": {"boris": "rejected"}, "approve_rest": True},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["counts"], {"proposed": 0, "approved": 1, "rejected": 1})
        stale = self.client.put(
            "/api/books/sample/bible/characters", json={"revision": view["revision"], "statuses": {}}
        )
        self.assertEqual(stale.status_code, 409)
        bad = self.client.put(
            "/api/books/sample/bible/characters",
            json={"revision": saved.json()["revision"], "statuses": {"nope": "approved"}},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.get("/api/books/nope/bible/characters").status_code, 404)

    def test_names_plan_und_apply(self) -> None:
        self._prepare_review_data()
        revision = self.client.get("/api/books/sample/bible/characters").json()["revision"]
        self.client.put("/api/books/sample/bible/characters", json={"revision": revision, "approve_rest": True})
        plan = self.client.get("/api/books/sample/edition/names-plan").json()
        self.assertEqual(sorted(a["name"] for a in plan["actions"]), ["Anna", "Boris"])
        wrong = self.client.post("/api/books/sample/edition/names-apply", json={"plan_hash": "x"})
        self.assertEqual(wrong.status_code, 409)
        done = self.client.post("/api/books/sample/edition/names-apply", json={"plan_hash": plan["plan_hash"]})
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["applied"], 2)
        self.assertEqual(self.client.get("/api/books/sample/edition/names-plan").json()["actions"], [])

    def test_notes_endpoints(self) -> None:
        self._prepare_review_data()
        overview = self.client.get("/api/books/sample/edition/notes").json()
        self.assertEqual(overview["chapters"][0]["proposed"], 1)
        view = self.client.get("/api/books/sample/edition/notes/001").json()
        self.assertIn("Werst", view["footnotes"][0]["context"])
        saved = self.client.put(
            "/api/books/sample/edition/notes/001",
            json={"revision": view["revision"], "changes": [{"id": "fn_001_01", "status": "approved"}]},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["counts"]["approved"], 1)
        stale = self.client.put(
            "/api/books/sample/edition/notes/001",
            json={"revision": view["revision"], "changes": [{"id": "fn_001_01", "status": "rejected"}]},
        )
        self.assertEqual(stale.status_code, 409)
        self.assertIn(self.client.get("/api/books/sample/edition/notes/..%2F001").status_code, (400, 404))
        self.assertEqual(self.client.get("/api/books/sample/edition/notes/002").status_code, 400)
        self.assertEqual(self.client.get("/api/books/sample/edition/notes?style=../x").status_code, 400)

    def test_schreibende_endpunkte_sind_bei_laufendem_job_gesperrt(self) -> None:
        self._prepare_review_data()
        self._write_job("job-run", "enrich", "running")
        view = self.client.get("/api/books/sample/edition/notes/001").json()
        with patch("lib.dashboard_jobs.process_running", return_value=True):
            put_notes = self.client.put(
                "/api/books/sample/edition/notes/001",
                json={"revision": view["revision"], "changes": [{"id": "fn_001_01", "status": "approved"}]},
            )
            put_chars = self.client.put(
                "/api/books/sample/bible/characters", json={"revision": "x", "approve_rest": True}
            )
            apply_names = self.client.post("/api/books/sample/edition/names-apply", json={"plan_hash": "x"})
            reading = self.client.get("/api/books/sample/edition/notes/001")
        self.assertEqual([put_notes.status_code, put_chars.status_code, apply_names.status_code], [409, 409, 409])
        self.assertEqual(reading.status_code, 200)

    CONTEXT_PARAGRAPHS = [("Absatz %d erzählt von der Zeit und ihren Dingen. " % n * 9)[:399] + "." for n in (1, 2, 3)]

    def test_context_und_mottos_endpoints(self) -> None:
        work = self._prepare_review_data()
        from lib import edition_extras as ex

        out = work
        scenes = ex.read_scenes(out, "stil", "001")
        ex.save_context(ex.context_path(out, "stil", "001"), ex.ContextPage(
            chapter="001", style="stil", text_sha256=ex._scenes_digest(scenes), source="manual",
            paragraphs=self.CONTEXT_PARAGRAPHS,
        ))
        overview = self.client.get("/api/books/sample/edition/context").json()
        self.assertEqual(overview["chapters"][0]["status"], "proposed")
        self.assertTrue(overview["chapters"][0]["valid"])
        view = self.client.get("/api/books/sample/edition/context/001").json()
        self.assertEqual(view["labels"][0], "Zeitfenster")
        self.assertEqual(view["errors"], [])
        # zu kurzer Entwurf darf gespeichert, aber nicht freigegeben werden
        short = self.client.put(
            "/api/books/sample/edition/context/001",
            json={"revision": view["revision"], "paragraphs": ["a", "b", "c"]},
        )
        self.assertEqual(short.status_code, 200, short.text)
        self.assertTrue(short.json()["errors"])
        refused = self.client.put(
            "/api/books/sample/edition/context/001",
            json={"revision": short.json()["revision"], "status": "approved"},
        )
        self.assertEqual(refused.status_code, 400)
        fixed = self.client.put(
            "/api/books/sample/edition/context/001",
            json={"revision": short.json()["revision"], "paragraphs": self.CONTEXT_PARAGRAPHS, "status": "approved"},
        )
        self.assertEqual(fixed.status_code, 200, fixed.text)
        self.assertEqual(fixed.json()["status"], "approved")
        self.assertTrue(fixed.json()["edited"])
        stale = self.client.put(
            "/api/books/sample/edition/context/001", json={"revision": view["revision"], "status": "rejected"}
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.client.get("/api/books/sample/edition/context/002").status_code, 400)
        mottos = self.client.get("/api/books/sample/edition/mottos").json()
        self.assertEqual(mottos["entries"], [])
        entry = {"chapter": "001", "text": "Zitat", "source": "Quelle", "year": 1900, "public_domain": "gemeinfrei"}
        saved = self.client.put(
            "/api/books/sample/edition/mottos", json={"revision": mottos["revision"], "entries": [entry]}
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["valid_chapters"], ["001"])
        bad = self.client.put(
            "/api/books/sample/edition/mottos",
            json={"revision": saved.json()["revision"], "entries": [{**entry, "public_domain": ""}]},
        )
        self.assertEqual(bad.status_code, 400)
        old = self.client.put(
            "/api/books/sample/edition/mottos", json={"revision": mottos["revision"], "entries": []}
        )
        self.assertEqual(old.status_code, 409)

    def test_context_estimate_und_job(self) -> None:
        self._prepare_review_data()
        with patch("lib.edition_extras.OpenRouterClient", side_effect=AssertionError("Netzwerk")):
            estimate = self.client.post(
                "/api/books/sample/edition/estimate", json={"step": "context", "style": "stil"}
            )
        self.assertEqual(estimate.status_code, 200, estimate.text)
        self.assertEqual(estimate.json()["estimate"]["calls"], 1)
        self.assertFalse((self.repo_root / "books" / "sample" / "work" / "enrichment" / "stil" / "context").exists())
        body = {"action": "enrich_context", "book_id": "sample", "style": "stil", "scope": "chapter", "chapter": "001"}
        unpaid = self.client.post("/api/jobs", json=body)
        self.assertEqual(unpaid.status_code, 400)  # kostet Geld: ohne allow_paid_llm kein Lauf
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-ctx", "status": "running", "book_id": "sample", "style": "stil",
                "provider": "openrouter", "kind": "enrich_context", "started_at": "2026-12-04T12:00:00",
                "log_path": "var/dashboard-jobs/job-ctx.log",
            }
            ok = self.client.post("/api/jobs", json={**body, "allow_paid_llm": True})
            self._write_job("job-run", "enrich_context", "running")
            with patch("lib.dashboard_jobs.process_running", return_value=True):
                busy = self.client.post("/api/jobs", json={**body, "allow_paid_llm": True})
        self.assertEqual(ok.status_code, 200, ok.text)
        command = start_job.call_args.args[0] if start_job.call_args.args else start_job.call_args.kwargs.get("command")
        self.assertIn("tools/enrich_context.py", command)
        self.assertEqual(busy.status_code, 409)

    def test_zeit_zitate_zeittypisch_estimate_job_und_freigabe(self) -> None:
        self._prepare_review_data()
        with patch("lib.edition_extras.OpenRouterClient", side_effect=AssertionError("Netzwerk")):
            estimate = self.client.post(
                "/api/books/sample/edition/estimate", json={"step": "mottos", "style": "stil"}
            )
        self.assertEqual(estimate.status_code, 200, estimate.text)
        self.assertGreaterEqual(estimate.json()["estimate"]["calls"], 1)
        self.assertFalse((self.repo_root / "books" / "sample" / "work" / "mottos.yaml").exists())
        body = {
            "action": "enrich_context", "book_id": "sample", "style": "stil", "scope": "chapter",
            "chapter": "001", "mottos": True,
        }
        self.assertEqual(self.client.post("/api/jobs", json=body).status_code, 400)  # kostet Geld
        with patch("webapp.backend.main.dashboard_jobs.start_job") as start_job:
            start_job.return_value = {
                "job_id": "job-motto", "status": "running", "book_id": "sample", "style": "stil",
                "provider": "openrouter", "kind": "enrich_context", "started_at": "2026-12-04T12:00:00",
                "log_path": "var/dashboard-jobs/job-motto.log",
            }
            ok = self.client.post("/api/jobs", json={**body, "allow_paid_llm": True})
        self.assertEqual(ok.status_code, 200, ok.text)
        command = start_job.call_args.args[0] if start_job.call_args.args else start_job.call_args.kwargs.get("command")
        self.assertIn("--mottos", command)
        mottos = self.client.get("/api/books/sample/edition/mottos").json()
        typical = {
            "chapter": "001", "text": "Wer kein Holz hat, friert.", "source": "Stimme eines Bauern, um 1690",
            "kind": "typical", "status": "approved",
        }
        saved = self.client.put(
            "/api/books/sample/edition/mottos", json={"revision": mottos["revision"], "entries": [typical]}
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["valid_chapters"], ["001"])

    def test_edition_estimate_heuristik_ist_kostenlos(self) -> None:
        response = self.client.post(
            "/api/books/sample/edition/estimate",
            json={"step": "footnotes", "style": "stil", "provider": "none"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["paid"])
        self.assertIsNone(response.json()["estimate"])

    def test_edition_estimate_validiert_eingaben(self) -> None:
        def post(**changes: object):
            body = {"step": "analyze", "style": "stil", "provider": "openrouter", **changes}
            return self.client.post("/api/books/sample/edition/estimate", json=body)

        self.assertEqual(post(style="../x").status_code, 400)
        self.assertEqual(post(step="export").status_code, 400)
        self.assertEqual(post(scope="chapter", chapter="../1").status_code, 400)
        self.assertEqual(post(scope="chapter", chapter="999").status_code, 400)  # kein Kapitel mit Text
        self.assertEqual(post(provider="foo").status_code, 400)
        missing = self.client.post(
            "/api/books/nope/edition/estimate", json={"step": "analyze", "style": "stil"}
        )
        self.assertEqual(missing.status_code, 404)

    def test_job_start_rejects_dry_run(self) -> None:
        dry_run = self.client.post(
            "/api/jobs",
            json={
                "action": "translate_batch",
                "book_id": "sample",
                "style": "stil",
                "provider": "ollama",
                "scope": "Aktuelles Kapitel",
                "chapter": "001",
                "dry_run": True,
            },
        )

        self.assertEqual(dry_run.status_code, 400)
        self.assertIn("Dry-runs", dry_run.json()["detail"])

    def test_job_events_stream_terminal_job_snapshot(self) -> None:
        jobs_dir = self.repo_root / "var" / "dashboard-jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        (jobs_dir / "job-events.log").write_text(
            "[1/1] Kapitel 001\nSummary: ok",
            encoding="utf-8",
        )
        (jobs_dir / "job-events.json").write_text(
            json.dumps({
                "job_id": "job-events",
                "status": "completed",
                "book_id": "sample",
                "style": "stil",
                "provider": "openrouter",
                "kind": "review",
                "started_at": "2026-06-23T12:00:00",
                "log_path": "var/dashboard-jobs/job-events.log",
            }),
            encoding="utf-8",
        )

        with self.client.stream("GET", "/api/jobs/job-events/events?interval_sec=0.1") as response:
            body = "".join(response.iter_text())

        self.assertEqual(response.status_code, 200)
        self.assertIn("event: job", body)
        self.assertIn('"job_id": "job-events"', body)
        self.assertIn('"done": 1', body)
        self.assertIn("Summary: ok", body)

    def test_job_events_missing_job_returns_404(self) -> None:
        response = self.client.get("/api/jobs/missing/events")

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
