"""Grundlagen fuer die Stufenanzeige „Edition vorbereiten“ (Phase 5).

- Job-Sperre pro Buch: Analyse, Fussnoten und Export schreiben in dieselben
  Dateien und duerfen nicht parallel laufen.
- Synchrone Kostenschaetzung fuer Analyse und Fussnoten (Dry-Run, kein Netzwerk).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from lib import dashboard_jobs
from lib.models_live import is_safe_model_id
from lib.book_analysis import (
    DEFAULT_MODEL as ANALYZE_DEFAULT_MODEL,
    AnalysisError,
    _load_cached,
    _paragraphs_digest,
    analyze_book,
    bible_path,
    chapter_analysis_path,
    chapter_ids,
    chapter_paragraphs,
    plan_names_sync,
)
from lib.cost_estimate import build_estimate, format_estimate
from lib.place_map import build_place_map
from lib.relation_map import build_relation_map
from lib.edition import EditionConfigError, load_edition, read_edition_raw
from lib.edition_extras import (
    ExtrasError,
    context_overview,
    enrich_context,
    enrich_mottos,
    load_mottos,
)
from lib.enrich_footnotes import (
    EnrichError,
    _scenes_digest,
    chapter_key,
    enrich_chapters,
    enrichment_path,
    load_enrichment,
    read_scenes,
)
from lib.name_registry import load_names
from lib.output_paths import book_output_root

# Diese Job-Arten schreiben in Bibel, Kapitel-Caches, Anreicherung oder Exportordner.
LOCKED_KINDS = frozenset({"analyze_book", "enrich", "enrich_context", "export"})
STEPS = ("analyze", "footnotes", "context", "mottos")

_SAFE_STYLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_SAFE_CHAPTER = re.compile(r"^\d{1,4}[a-z]?$")

# Ausgabe je Analyse-Aufruf: Bibel-JSON eines Kapitels, Obergrenze max_tokens=3000
ANALYZE_OUTPUT_TOKENS = 1500


class PipelineError(ValueError):
    """Ungueltige Anfrage (wird im Backend zu HTTP 400)."""


def running_book_job(
    repo_root: Path,
    book_id: str,
    kinds: frozenset[str] | set[str] = LOCKED_KINDS,
) -> dict[str, Any] | None:
    """Liefert den laufenden Job des Buchs (aus `kinds`), sonst `None`.

    Beendete oder verwaiste Jobs zaehlen nicht (refresh_job prueft den Prozess).
    """
    for job in dashboard_jobs.list_jobs(repo_root):
        if str(job.get("book_id") or "") != book_id or str(job.get("kind") or "") not in kinds:
            continue
        status = str(job.get("status") or "")
        if status in dashboard_jobs.TERMINAL_STATUSES:
            continue
        refreshed, running = dashboard_jobs.refresh_job(job, repo_root)
        if refreshed and (
            running or str(refreshed.get("status") or "") not in dashboard_jobs.TERMINAL_STATUSES
        ):
            return refreshed
    return None


def _check_style(style: str) -> str:
    if not _SAFE_STYLE.match(style or ""):
        raise PipelineError(f"Ungueltiger Stil: {style!r}")
    return style


def _check_chapter(value: str | None, field: str) -> str:
    if not _SAFE_CHAPTER.match(value or ""):
        raise PipelineError(f"Ungueltiges Kapitel fuer {field}: {value!r} (erwartet z. B. 003)")
    return str(value)


def select_scope(
    all_ids: list[str],
    scope: str,
    chapter: str | None,
    start: str | None,
    end: str | None,
) -> list[str]:
    """Kapitelauswahl fuer `book`, `chapter` oder `range`; Reihenfolge wie `all_ids`."""
    if scope == "book":
        return list(all_ids)
    if scope == "chapter":
        key = chapter_key(_check_chapter(chapter, "chapter"))
        return [c for c in all_ids if chapter_key(c) == key]
    if scope == "range":
        low = chapter_key(_check_chapter(start, "start_chapter"))
        high = chapter_key(_check_chapter(end, "end_chapter")) if end else None
        return [c for c in all_ids if chapter_key(c) >= low and (high is None or chapter_key(c) <= high)]
    raise PipelineError(f"Unbekannter Scope: {scope!r} (erlaubt: book, chapter, range)")


def estimate_step(
    *,
    repo_root: Path,
    book: dict[str, Any],
    step: str,
    style: str,
    provider: str = "openrouter",
    model: str | None = None,
    intensity: str = "medium",
    scope: str = "book",
    chapter: str | None = None,
    start_chapter: str | None = None,
    end_chapter: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Dry-Run fuer `analyze` oder `footnotes`: Aktionen je Kapitel und Kostenrichtwert.

    Schreibt nichts und ruft kein Modell auf. `calls == 0` heisst: nichts zu bezahlen
    (alles im Cache oder lokale Heuristik).
    """
    if step not in STEPS:
        raise PipelineError(f"Unbekannte Stufe: {step!r} (erlaubt: {', '.join(STEPS)})")
    _check_style(style)
    if model and not is_safe_model_id(model):
        raise PipelineError(f"Ungueltige Modell-ID: {model!r}")
    output_root = book_output_root(repo_root, book)
    all_ids = chapter_ids(output_root, style)
    if not all_ids:
        raise PipelineError(f"Keine DE-Szenen fuer Stil {style} gefunden.")
    chapters = select_scope(all_ids, scope, chapter, start_chapter, end_chapter)
    if not chapters:
        raise PipelineError("Die Auswahl enthaelt kein Kapitel mit Text.")

    try:
        if step == "analyze":
            report = analyze_book(
                repo_root=repo_root,
                book=book,
                style=style,
                chapters=chapters,
                provider=provider,
                model=model,
                overwrite=overwrite,
                dry_run=True,
            )
            calls = sum(1 for row in report["chapters"] if row["action"] == "openrouter")
            estimate = build_estimate(
                model=(model or ANALYZE_DEFAULT_MODEL) if calls else None,
                calls=calls,
                input_tokens=int(report["estimated_input_tokens"]),
                output_tokens=calls * ANALYZE_OUTPUT_TOKENS,
            )
        elif step == "context":
            report = enrich_context(
                repo_root=repo_root, book=book, style=style, chapters=chapters, model=model,
                overwrite=overwrite, dry_run=True,
            )
            estimate = report["estimate"]
        elif step == "mottos":
            report = enrich_mottos(
                repo_root=repo_root, book=book, style=style, chapters=chapters, model=model,
                overwrite=overwrite, dry_run=True,
            )
            estimate = report["estimate"]
        else:
            report = enrich_chapters(
                repo_root=repo_root,
                book=book,
                style=style,
                chapters=chapters,
                provider=provider,
                model=model,
                intensity=intensity,
                overwrite=overwrite,
                dry_run=True,
            )
            estimate = report["estimate"]
    except (AnalysisError, EnrichError, ExtrasError) as exc:
        raise PipelineError(str(exc)) from exc

    counts: dict[str, int] = {}
    for row in report["chapters"]:
        counts[row["action"]] = counts.get(row["action"], 0) + 1
    has_calls = bool(estimate and estimate.get("calls"))
    return {
        "step": step,
        "style": style,
        "provider": provider,
        "chapters": len(chapters),
        "counts": counts,
        "stale": list(report.get("stale") or []),
        "paid": has_calls,
        "estimate": estimate if has_calls else None,
        "text": format_estimate(estimate) if has_calls else "Kein bezahlter Aufruf noetig.",
    }


# ---------------------------------------------------------------------------
# Stufenzustand (aus den Dateien berechnet, ohne eigenen Speicher)
# ---------------------------------------------------------------------------

STAGE_TITLES = {
    "profile": "Profil",
    "analysis": "Analyse",
    "characters": "Figuren prüfen",
    "names": "Namen",
    "footnotes": "Fußnoten",
    "notes_review": "Noten prüfen",
    "context": "Kontextseiten",
    "mottos": "Zeit-Zitate",
    "export": "Export",
}


def _stage(stage_id: str, number: int, state: str, summary: str, **details: Any) -> dict[str, Any]:
    return {
        "id": stage_id,
        "number": number,
        "title": STAGE_TITLES[stage_id],
        "state": state,  # done | todo | blocked | stale | skipped
        "summary": summary,
        **details,
    }


def _load_edition_modules(root: Path, book_id: str) -> tuple[bool, dict[str, Any]]:
    from lib.book_project import book_project

    path = book_project(root, book_id).export_config_path()
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    raw = read_edition_raw(text)
    try:
        return raw is not None, load_edition(raw)["modules"]
    except EditionConfigError:
        return raw is not None, load_edition(None)["modules"]


def _read_bible(output_root: Path) -> tuple[dict[str, Any] | None, str | None]:
    import json

    path = bible_path(output_root)
    if not path.exists():
        return None, None
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"Buch-Bibel unlesbar: {exc}"


def edition_stages(*, repo_root: Path, book: dict[str, Any], style: str) -> dict[str, Any]:
    """Zustand der neun Stufen. Reines Lesen; Dateien sind die Wahrheit."""
    _check_style(style)
    book_id = str(book.get("id") or "")
    output_root = book_output_root(repo_root, book)
    chapters = chapter_ids(output_root, style)
    total = len(chapters)
    configured, modules = _load_edition_modules(repo_root, book_id)
    footnotes_on = bool(modules["footnotes"]["enabled"])
    active = sorted(name for name, opts in modules.items() if opts.get("enabled"))

    stages: list[dict[str, Any]] = []
    stages.append(_stage(
        "profile", 1, "done" if configured else "todo",
        ("Module: " + ", ".join(active)) if active else "Keine Module aktiv",
        configured=configured, active_modules=active,
    ))

    # Stufe 2: Analyse
    analyzed, stale_analysis, sources, problems = 0, [], {}, []
    for chapter_id in chapters:
        path = chapter_analysis_path(output_root, chapter_id)
        try:
            cached = _load_cached(path)
        except AnalysisError as exc:
            problems.append(str(exc))
            continue
        if cached is None:
            continue
        analyzed += 1
        sources[cached.source] = sources.get(cached.source, 0) + 1
        if cached.text_sha256 != _paragraphs_digest(chapter_paragraphs(output_root, style, chapter_id)):
            stale_analysis.append(chapter_id)
    bible, bible_error = _read_bible(output_root)
    if bible_error:
        problems.append(bible_error)
    if total == 0:
        state, summary = "blocked", f"Keine DE-Szenen für Stil {style} gefunden."
    elif problems:
        state, summary = "blocked", problems[0]
    elif analyzed == 0:
        state, summary = "todo", f"0 von {total} Kapiteln analysiert."
    elif stale_analysis:
        state, summary = "stale", f"{len(stale_analysis)} Kapitel mit geändertem Text: " + ", ".join(stale_analysis)
    elif analyzed < total or bible is None:
        state, summary = "todo", f"{analyzed} von {total} Kapiteln analysiert."
    else:
        state, summary = "done", f"{analyzed} von {total} Kapiteln analysiert."
    stages.append(_stage(
        "analysis", 2, state, summary,
        chapters_total=total, chapters_analyzed=analyzed, stale_chapters=stale_analysis,
        sources=sources, problems=problems,
    ))
    analysis_ok = state in {"done", "stale"} and bible is not None

    # Stufe 3: Figuren
    characters = (bible or {}).get("characters") or []
    by_status = {"proposed": 0, "approved": 0, "rejected": 0}
    for char in characters:
        status = str(char.get("status") or "proposed")
        by_status[status] = by_status.get(status, 0) + 1
    if bible is None:
        state, summary = "blocked", "Erst die Analyse ausführen."
    elif by_status["proposed"]:
        state, summary = "todo", f"{by_status['proposed']} von {len(characters)} Figuren warten auf Prüfung."
    else:
        state, summary = "done", f"{by_status['approved']} freigegeben, {by_status['rejected']} abgelehnt."
    stages.append(_stage("characters", 3, state, summary, characters=len(characters), **by_status))
    characters_done = state == "done"

    # Stufe 4: Namen
    names_state, names_summary, pending = "blocked", "Erst die Figuren prüfen.", 0
    names_file = book.get("names_file")
    if bible is None:
        names_summary = "Erst die Analyse ausführen."
    elif not names_file:
        names_summary = "Das Buch hat keine Namensdatei."
    elif characters_done:
        same = str(book.get("source_lang") or "") == str(book.get("target_lang") or "")
        pending = len(plan_names_sync(load_names(repo_root / str(names_file)), bible, same_language=same))
        names_state = "todo" if pending else "done"
        names_summary = f"{pending} Ergänzung(en) für die Namensliste." if pending else "Namensliste ist auf dem Stand der Bibel."
    stages.append(_stage("names", 4, names_state, names_summary, pending=pending))

    # Stufen 5 und 6: Fußnoten
    if not footnotes_on:
        stages.append(_stage("footnotes", 5, "skipped", "Modul „Fußnoten“ ist aus."))
        stages.append(_stage("notes_review", 6, "skipped", "Modul „Fußnoten“ ist aus."))
        note_counts = {"proposed": 0, "approved": 0, "rejected": 0}
        have_notes = 0
        chapters_without_approved = 0
    else:
        have_notes, stale_notes, note_problems, chapters_with_open = 0, [], [], 0
        chapters_without_approved = 0
        note_counts = {"proposed": 0, "approved": 0, "rejected": 0}
        for chapter_id in chapters:
            try:
                data = load_enrichment(enrichment_path(output_root, style, chapter_id))
            except EnrichError as exc:
                note_problems.append(str(exc))
                continue
            if data is None:
                continue
            have_notes += 1
            open_here = 0
            approved_here = 0
            for note in data.footnotes:
                status = str(note.get("status") or "proposed")
                note_counts[status] = note_counts.get(status, 0) + 1
                open_here += status == "proposed"
                approved_here += status == "approved"
            chapters_with_open += bool(open_here)
            chapters_without_approved += not approved_here
            if data.text_sha256 != _scenes_digest(read_scenes(output_root, style, chapter_id)):
                stale_notes.append(chapter_id)
        if note_problems:
            state, summary = "blocked", note_problems[0]
        elif not analysis_ok:
            state, summary = "blocked", "Erst die Analyse ausführen."
        elif have_notes == 0:
            state, summary = "todo", f"0 von {total} Kapiteln mit Fußnoten-Vorschlägen."
        elif stale_notes:
            state, summary = "stale", f"{len(stale_notes)} Kapitel mit geändertem Text: " + ", ".join(stale_notes)
        elif have_notes < total:
            state, summary = "todo", f"{have_notes} von {total} Kapiteln mit Vorschlägen."
        else:
            state, summary = "done", f"{have_notes} von {total} Kapiteln mit Vorschlägen."
        stages.append(_stage(
            "footnotes", 5, state, summary,
            chapters_total=total, chapters_with_notes=have_notes, stale_chapters=stale_notes, problems=note_problems,
        ))
        if have_notes == 0:
            review_state, review_summary = "blocked", "Erst Vorschläge erzeugen."
        elif note_counts["proposed"]:
            review_state = "todo"
            review_summary = (
                f"{note_counts['proposed']} Noten in {chapters_with_open} Kapiteln warten auf Prüfung "
                f"({note_counts['approved']} freigegeben, {note_counts['rejected']} abgelehnt, im ganzen Buch)."
            )
        else:
            review_state, review_summary = "done", f"{note_counts['approved']} freigegeben, {note_counts['rejected']} abgelehnt."
        stages.append(_stage("notes_review", 6, review_state, review_summary, **note_counts))

    # Stufe 7: Kontextseiten (Modul context_page)
    context_on = bool(modules["context_page"]["enabled"])
    context_counts = {"proposed": 0, "approved": 0, "rejected": 0}
    if not context_on:
        stages.append(_stage("context", 7, "skipped", "Modul „Kontextseite“ ist aus."))
    else:
        rows = context_overview(output_root, style)
        have = [r for r in rows if r.get("has_file")]
        problems_ctx = [r["problem"] for r in rows if r.get("problem")]
        stale_ctx = [r["chapter"] for r in have if r.get("stale")]
        invalid_ctx = [r["chapter"] for r in have if not r.get("valid") and r.get("status") != "rejected"]
        for row in have:
            context_counts[row["status"]] = context_counts.get(row["status"], 0) + 1
        if problems_ctx:
            state, summary = "blocked", problems_ctx[0]
        elif not have:
            state, summary = "todo", f"0 von {total} Kapiteln mit Kontextseite."
        elif stale_ctx:
            state, summary = "stale", f"{len(stale_ctx)} Kapitel mit geändertem Text: " + ", ".join(stale_ctx)
        elif len(have) < total or context_counts["proposed"] or invalid_ctx:
            state = "todo"
            summary = (
                f"{len(have)} von {total} Kapiteln mit Seite; {context_counts['approved']} freigegeben, "
                f"{context_counts['proposed']} warten auf Prüfung."
            )
        else:
            state = "done"
            summary = f"{context_counts['approved']} freigegeben, {context_counts['rejected']} abgelehnt."
        stages.append(_stage(
            "context", 7, state, summary,
            chapters_total=total, chapters_with_pages=len(have), stale_chapters=stale_ctx,
            invalid_chapters=invalid_ctx, problems=problems_ctx, **context_counts,
        ))

    # Stufe 8: Zeit-Zitate (Modul epigraph; Datei work/mottos.yaml, von Hand gepflegt)
    epigraph_on = bool(modules["epigraph"]["enabled"])
    motto_set = load_mottos(output_root) if epigraph_on else None
    if motto_set is None:
        stages.append(_stage("mottos", 8, "skipped", "Modul „Zeit-Zitat“ ist aus."))
    else:
        valid = len(motto_set.entries)
        if motto_set.warnings:
            state, summary = "todo", motto_set.warnings[0]
        elif valid == 0 and not motto_set.pending:
            state, summary = "todo", "Noch kein Zitat: per KI vorschlagen (zeittypisch) oder mit Beleg von Hand eintragen."
        elif motto_set.pending:
            state, summary = "todo", f"{valid} freigegeben, {len(motto_set.pending)} Vorschläge warten auf Freigabe."
        else:
            state, summary = "done", f"{valid} Zitat(e) für {valid} Kapitel."
        stages.append(_stage(
            "mottos", 8, state, summary, valid=valid, pending=len(motto_set.pending),
            warnings=list(motto_set.warnings),
        ))

    # Stufe 9: Export (immer möglich; Warnungen statt Sperre)
    warnings: list[str] = []
    if context_on and context_counts["approved"] == 0:
        warnings.append("Modul „Kontextseite“ ist aktiv, aber keine Seite ist freigegeben.")
    if motto_set is not None and not motto_set.entries:
        warnings.append("Modul „Zeit-Zitat“ ist aktiv, aber kein gültiges Zitat vorhanden.")
    if footnotes_on and note_counts["approved"] == 0:
        warnings.append("Modul „Fußnoten“ ist aktiv, aber keine Note ist freigegeben.")
    elif footnotes_on and note_counts["proposed"]:
        warnings.append(
            f"Modul „Fußnoten“: nur {note_counts['approved']} von {sum(note_counts.values())} Noten freigegeben; "
            f"{chapters_without_approved} von {have_notes} Kapiteln ohne freigegebene Note, "
            f"{note_counts['proposed']} Noten stehen nicht im Buch."
        )
    if modules["cast_list"]["enabled"] and by_status["approved"] == 0:
        warnings.append("Modul „Personenverzeichnis“ ist aktiv, aber keine Figur ist freigegeben.")
    if modules["character_cards"]["enabled"] and not any(
        c.get("main") and str(c.get("status") or "proposed") == "approved" for c in characters
    ):
        warnings.append("Modul „Figurenkarten“ ist aktiv, aber keine freigegebene Hauptfigur ist markiert.")
    if modules["relation_map"]["enabled"]:
        relation_warnings = build_relation_map(bible).warnings or (
            [] if bible is not None else ["Keine Buch-Bibel vorhanden."]
        )
        warnings.extend(f"Modul „Beziehungskarte“: {w}" for w in relation_warnings)
    if modules["map"]["enabled"]:
        place_warnings = build_place_map(bible).warnings or (
            [] if bible is not None else ["Keine Buch-Bibel vorhanden."]
        )
        warnings.extend(f"Modul „Schauplatz-Karte“: {w}" for w in place_warnings)
    stages.append(_stage(
        "export", 9, "todo",
        warnings[0] if warnings else "Bereit für den Export.",
        warnings=warnings, approved_notes=note_counts["approved"], approved_characters=by_status["approved"],
    ))

    busy = running_book_job(repo_root, book_id)
    return {
        "book_id": book_id,
        "style": style,
        "busy": {"job_id": busy.get("job_id"), "kind": busy.get("kind")} if busy else None,
        "stages": stages,
    }
