"""Freigabe-Logik der Stufenanzeige: Figuren, Namensliste und Fußnoten.

Alle Schreibzugriffe laufen über eine Datei-Revision (optimistische Sperre):
Wer mit einem veralteten Stand speichert, bekommt `ConflictError` (HTTP 409)
und überschreibt nichts. Geschrieben wird atomar und nur in
`work/bible/` und `work/enrichment/<stil>/`, bzw. die Namensdatei des Buchs.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from lib.atomic_json import write_json_atomic
from lib.book_analysis import (
    STATUSES as CHARACTER_STATUSES,
    AnalysisError,
    apply_names_sync,
    bible_path,
    chapter_ids,
    load_bible,
    plan_names_sync,
    set_character_status,
)
from lib.enrich_footnotes import (
    FOOTNOTE_TYPES,
    STATUSES as NOTE_STATUSES,
    EnrichError,
    _label,
    _scenes_digest,
    character_names,
    count_words,
    enrichment_path,
    load_enrichment,
    read_scenes,
    save_enrichment,
    set_footnote_status,
    validate_footnotes,
)
from lib.name_registry import load_names, write_names

_SAFE_STYLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
CONTEXT_CHARS = 500
MAX_CAST_TEXT = 160


class ReviewError(ValueError):
    """Ungültige Anfrage (HTTP 400)."""


class ConflictError(RuntimeError):
    """Die Datei hat sich seit dem Laden geändert (HTTP 409)."""


def file_revision(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else ""


def _check_revision(path: Path, revision: str | None) -> None:
    if (revision or "") != file_revision(path):
        raise ConflictError("Die Datei wurde zwischenzeitlich geändert. Bitte neu laden.")


# ---------------------------------------------------------------------------
# Figuren (work/bible/book_bible.json)
# ---------------------------------------------------------------------------


def _character_warnings(char: dict[str, Any], bible: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if not str(char.get("role_at_intro") or "").strip():
        warnings.append("Kein Rollenhinweis")
    if char.get("main") and not str(char.get("cast_text") or "").strip():
        warnings.append("Hauptfigur ohne eigenen Text fürs Personenverzeichnis")
    if char.get("appearance") and not char.get("appearance_evidence"):
        warnings.append("Aussehen ohne Textbeleg")
    name = str(char.get("name") or "").casefold()
    others = [*(bible.get("terms") or []), *(bible.get("places") or [])]
    if any(name == str(o.get("term") or o.get("name") or "").casefold() for o in others):
        warnings.append("Name steht auch als Begriff oder Ort in der Bibel")
    if char.get("orphaned"):
        warnings.append("Nicht mehr in der Analyse gefunden (Freigabe und Text bleiben erhalten)")
    return warnings


def characters_view(output_root: Path) -> dict[str, Any]:
    try:
        bible = load_bible(output_root)
    except AnalysisError as exc:
        raise ReviewError(str(exc)) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewError(f"Buch-Bibel unlesbar: {exc}") from exc
    rows = []
    counts = {status: 0 for status in CHARACTER_STATUSES}
    for char in bible.get("characters") or []:
        status = str(char.get("status") or "proposed")
        counts[status] = counts.get(status, 0) + 1
        rows.append({
            "id": char.get("id"),
            "name": char.get("name"),
            "aliases": list(char.get("aliases") or []),
            "first_chapter": char.get("first_chapter"),
            "role_at_intro": char.get("role_at_intro") or "",
            "appearance": char.get("appearance") or "",
            "main": bool(char.get("main")),
            "cast_text": char.get("cast_text") or "",
            "status": status,
            "warnings": _character_warnings(char, bible),
        })
    return {"revision": file_revision(bible_path(output_root)), "counts": counts, "characters": rows}


def update_characters(
    output_root: Path,
    *,
    revision: str,
    statuses: dict[str, str] | None = None,
    approve_rest: bool = False,
    edits: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Setzt Status je ID; `approve_rest` gibt danach alle noch offenen frei.

    `edits` setzt je ID die Handpflege-Felder `main` (Hauptfigur) und `cast_text`
    (Satz fuers Personenverzeichnis, leer = zurueck zum Satz vom ersten Auftreten).
    """
    path = bible_path(output_root)
    _check_revision(path, revision)
    try:
        bible = load_bible(output_root)
        by_id = {str(c.get("id")): c for c in bible.get("characters") or []}
        for char_id, change in (edits or {}).items():
            char = by_id.get(str(char_id))
            if char is None:
                raise ReviewError(f"Unbekannte Figur: {char_id!r}")
            if "main" in change:
                if change["main"]:
                    char["main"] = True
                else:
                    char.pop("main", None)
            if "cast_text" in change:
                text = re.sub(r"\s+", " ", str(change["cast_text"] or "")).strip()
                if len(text) > MAX_CAST_TEXT:
                    raise ReviewError(f"Text für {char.get('name')} ist zu lang ({len(text)} Zeichen, höchstens {MAX_CAST_TEXT}).")
                if text:
                    char["cast_text"] = text
                else:
                    char.pop("cast_text", None)
        for char_id, status in (statuses or {}).items():
            set_character_status(bible, [char_id], status)
        if approve_rest:
            set_character_status(bible, None, "approved", all_proposed=True)
    except AnalysisError as exc:
        raise ReviewError(str(exc)) from exc
    write_json_atomic(path, bible)
    return characters_view(output_root)


# ---------------------------------------------------------------------------
# Namensliste (aus freigegebenen Figuren)
# ---------------------------------------------------------------------------


def _names_file(book: dict[str, Any], repo_root: Path) -> Path:
    raw = book.get("names_file")
    if not raw:
        raise ReviewError("Das Buch hat keine Namensdatei.")
    return repo_root / str(raw)


def _plan_hash(actions: list[Any], names_path: Path, output_root: Path) -> str:
    payload = json.dumps(
        [[a.kind, a.uid, a.name, a.detail, a.entry_index, a.fields] for a in actions],
        ensure_ascii=False, sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8"))
    digest.update(file_revision(names_path).encode())
    digest.update(file_revision(bible_path(output_root)).encode())
    return digest.hexdigest()[:16]


def names_plan(repo_root: Path, book: dict[str, Any], output_root: Path) -> dict[str, Any]:
    path = _names_file(book, repo_root)
    try:
        bible = load_bible(output_root)
    except AnalysisError as exc:
        raise ReviewError(str(exc)) from exc
    same = str(book.get("source_lang") or "") == str(book.get("target_lang") or "")
    actions = plan_names_sync(load_names(path), bible, same_language=same)
    return {
        "plan_hash": _plan_hash(actions, path, output_root),
        "actions": [
            {"kind": a.kind, "id": a.uid, "name": a.name, "detail": a.detail, "fields": a.fields}
            for a in actions
        ],
    }


def names_apply(repo_root: Path, book: dict[str, Any], output_root: Path, plan_hash: str) -> dict[str, Any]:
    """Wendet genau den Plan an, den der Nutzer gesehen hat (Hash), sonst Konflikt.

    Vor dem Schreiben bleibt eine Kopie `<datei>.bak` liegen: `write_names` schreibt die
    Datei neu und würde Kommentare nicht erhalten.
    """
    path = _names_file(book, repo_root)
    try:
        bible = load_bible(output_root)
    except AnalysisError as exc:
        raise ReviewError(str(exc)) from exc
    entries = load_names(path)
    same = str(book.get("source_lang") or "") == str(book.get("target_lang") or "")
    actions = plan_names_sync(entries, bible, same_language=same)
    if plan_hash != _plan_hash(actions, path, output_root):
        raise ConflictError("Der Plan ist veraltet (Bibel oder Namensliste geändert). Bitte neu laden.")
    if not actions:
        return {"applied": 0}
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    write_names(path, apply_names_sync(entries, actions))
    return {"applied": len(actions)}


# ---------------------------------------------------------------------------
# Fußnoten (work/enrichment/<stil>/NNN.json)
# ---------------------------------------------------------------------------


def _check_style(style: str) -> str:
    if not _SAFE_STYLE.match(style or ""):
        raise ReviewError(f"Ungültiger Stil: {style!r}")
    return style


def _check_chapter(output_root: Path, style: str, chapter: str) -> str:
    _check_style(style)
    if chapter not in chapter_ids(output_root, style):
        raise ReviewError(f"Unbekanntes Kapitel: {chapter!r}")
    return chapter


def _note_counts(notes: list[dict[str, Any]]) -> dict[str, int]:
    counts = {status: 0 for status in NOTE_STATUSES}
    for note in notes:
        status = str(note.get("status") or "proposed")
        counts[status] = counts.get(status, 0) + 1
    return counts


def notes_overview(output_root: Path, style: str) -> list[dict[str, Any]]:
    _check_style(style)
    rows = []
    for chapter in chapter_ids(output_root, style):
        row: dict[str, Any] = {"chapter": chapter, "has_file": False}
        try:
            data = load_enrichment(enrichment_path(output_root, style, chapter))
        except EnrichError as exc:
            rows.append({**row, "problem": str(exc)})
            continue
        if data is not None:
            row.update({
                "has_file": True,
                "source": data.source,
                "stale": data.text_sha256 != _scenes_digest(read_scenes(output_root, style, chapter)),
                **_note_counts(data.footnotes),
            })
        rows.append(row)
    return rows


def notes_view(output_root: Path, style: str, chapter: str) -> dict[str, Any]:
    _check_chapter(output_root, style, chapter)
    path = enrichment_path(output_root, style, chapter)
    try:
        data = load_enrichment(path)
    except EnrichError as exc:
        raise ReviewError(str(exc)) from exc
    if data is None:
        raise ReviewError(f"Für Kapitel {chapter} gibt es noch keine Fußnoten-Vorschläge.")
    scenes = read_scenes(output_root, style, chapter)
    notes = []
    for note in data.footnotes:
        try:
            context = scenes[int(note["scene"])][int(note["paragraph"]) - 1][:CONTEXT_CHARS]
        except (KeyError, IndexError, ValueError, TypeError):
            context = ""
        notes.append({**note, "context": context})
    return {
        "chapter": chapter,
        "style": style,
        "revision": file_revision(path),
        "source": data.source,
        "model": data.model,
        "intensity": data.intensity,
        "stale": data.text_sha256 != _scenes_digest(scenes),
        "words": count_words(scenes),
        "warnings": list(data.warnings),
        "counts": _note_counts(data.footnotes),
        "footnotes": notes,
    }


def notes_all(output_root: Path, style: str) -> dict[str, Any]:
    """Alle Noten des Buchs in einer Liste (für die Listenfreigabe), je Kapitel mit Revision."""
    _check_style(style)
    chapters: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    for chapter in chapter_ids(output_root, style):
        path = enrichment_path(output_root, style, chapter)
        try:
            if load_enrichment(path) is None:
                continue
            view = notes_view(output_root, style, chapter)
        except (EnrichError, ReviewError):
            continue
        chapters.append({"chapter": chapter, "revision": view["revision"], "stale": view["stale"]})
        notes.extend({**note, "chapter": chapter} for note in view["footnotes"])
    return {"style": style, "chapters": chapters, "notes": notes}


def _load_blocked_names(output_root: Path) -> list[str]:
    path = bible_path(output_root)
    if not path.exists():
        return []
    try:
        return character_names(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return []


def update_notes(
    output_root: Path,
    style: str,
    chapter: str,
    *,
    revision: str,
    changes: list[dict[str, Any]] | None = None,
    approve_rest: bool = False,
) -> dict[str, Any]:
    """Status, Text und Typ einzelner Noten ändern; `approve_rest` gibt alle offenen frei.

    Ein geänderter Text setzt `edited` (schützt vor Überschreiben bei Neuerzeugung).
    Freigegebene oder bearbeitete Noten müssen den Validator bestehen; sonst wird nichts gespeichert.
    """
    _check_chapter(output_root, style, chapter)
    path = enrichment_path(output_root, style, chapter)
    _check_revision(path, revision)
    try:
        data = load_enrichment(path)
    except EnrichError as exc:
        raise ReviewError(str(exc)) from exc
    if data is None:
        raise ReviewError(f"Für Kapitel {chapter} gibt es noch keine Fußnoten-Vorschläge.")

    by_id = {str(n.get("id")): n for n in data.footnotes}
    to_check: set[str] = set()
    try:
        for change in changes or []:
            note = by_id.get(str(change.get("id")))
            if note is None:
                raise ReviewError(f"Unbekannte Noten-ID: {change.get('id')!r}")
            if "note" in change or "type" in change:
                if "note" in change:
                    text = re.sub(r"\s+", " ", str(change["note"] or "")).strip()
                    if text != note.get("note"):
                        note["note"] = text
                        note["edited"] = True
                if "type" in change:
                    if change["type"] not in FOOTNOTE_TYPES:
                        raise ReviewError(f"Ungültiger Typ: {change['type']!r}")
                    note["type"] = change["type"]
                to_check.add(str(note["id"]))
            if change.get("status") is not None:
                if change["status"] not in NOTE_STATUSES:
                    raise ReviewError(f"Ungültiger Status: {change['status']!r}")
                set_footnote_status(data, [str(note["id"])], change["status"])
                if change["status"] == "approved":
                    to_check.add(str(note["id"]))
        if approve_rest:
            to_check.update(set_footnote_status(data, None, "approved", all_proposed=True))
    except EnrichError as exc:
        raise ReviewError(str(exc)) from exc

    if to_check:
        scenes = read_scenes(output_root, style, chapter)
        live = [n for n in data.footnotes if n.get("status") != "rejected"]
        _, errors = validate_footnotes(
            live, scenes, cap=10**6, blocked_names=_load_blocked_names(output_root)
        )
        labels = [_label(by_id[i]) for i in to_check if i in by_id]
        relevant = [e for e in errors if any(e.endswith(label) for label in labels)]
        if relevant:
            raise ReviewError("; ".join(relevant))
    save_enrichment(path, data)
    return notes_view(output_root, style, chapter)
