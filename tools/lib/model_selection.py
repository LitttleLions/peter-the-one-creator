"""Modellauswahl: Kurzliste, Standard je Thema und Wahl je Buch (nach dem Vorbild von NovelWriter).

Aus der Live-Liste (`models_live`) waehlt man einmal eine kurze Auswahl. Fuer jedes Thema
(Analyse, Fussnoten, Kontextseiten) gibt es einen Standard; je Buch kann man abweichen.
Alles liegt persoenlich in `var/model-selection.json` (nicht im Repository).
Rangfolge: Wahl des Buchs, dann Standard des Themas, sonst leer (= Standard des Schritts).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from lib.atomic_json import write_json_atomic
from lib.models_live import is_safe_model_id

TOPICS = ("analyze", "footnotes", "context")
MAX_SHORTLIST = 8


class SelectionError(ValueError):
    """Ungueltige Modellauswahl."""


def selection_path(repo_root: Path) -> Path:
    return repo_root / "var" / "model-selection.json"


def _clean(data: Any) -> dict[str, Any]:
    """Tolerant lesen: kaputte oder fremde Eintraege fallen weg, nichts wirft."""
    data = data if isinstance(data, dict) else {}
    shortlist: list[str] = []
    for item in data.get("shortlist") or []:
        if isinstance(item, str) and is_safe_model_id(item) and item not in shortlist:
            shortlist.append(item)
    shortlist = shortlist[:MAX_SHORTLIST]

    def pick(value: Any) -> str:
        return value if isinstance(value, str) and value in shortlist else ""

    defaults = data.get("defaults") if isinstance(data.get("defaults"), dict) else {}
    books: dict[str, dict[str, str]] = {}
    raw_books = data.get("books") if isinstance(data.get("books"), dict) else {}
    for book_id, choices in raw_books.items():
        if isinstance(choices, dict):
            kept = {t: pick(choices.get(t)) for t in TOPICS if pick(choices.get(t))}
            if kept:
                books[str(book_id)] = kept
    return {"shortlist": shortlist, "defaults": {t: pick(defaults.get(t)) for t in TOPICS}, "books": books}


def load_selection(repo_root: Path) -> dict[str, Any]:
    path = selection_path(repo_root)
    try:
        return _clean(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return _clean({})


def effective_models(selection: dict[str, Any], book_id: str | None) -> dict[str, str]:
    book = selection["books"].get(book_id or "", {})
    return {t: book.get(t) or selection["defaults"].get(t) or "" for t in TOPICS}


def view(repo_root: Path, book_id: str | None = None) -> dict[str, Any]:
    selection = load_selection(repo_root)
    return {
        "shortlist": selection["shortlist"],
        "defaults": selection["defaults"],
        "book": selection["books"].get(book_id or "", {}) if book_id else {},
        "effective": effective_models(selection, book_id),
        "max_shortlist": MAX_SHORTLIST,
    }


def update_selection(
    repo_root: Path,
    *,
    shortlist: list[str] | None = None,
    defaults: dict[str, str] | None = None,
    book_id: str | None = None,
    book: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Aendert nur, was uebergeben wird. Fremde Ids und Ueberlaenge sind Fehler; Waehlen ausserhalb der Kurzliste ebenso."""
    selection = load_selection(repo_root)
    if shortlist is not None:
        bad = [m for m in shortlist if not is_safe_model_id(m)]
        if bad:
            raise SelectionError(f"Ungueltige Modell-ID: {bad[0]!r}")
        unique = list(dict.fromkeys(shortlist))
        if len(unique) > MAX_SHORTLIST:
            raise SelectionError(f"Die Auswahl darf hoechstens {MAX_SHORTLIST} Modelle enthalten.")
        selection["shortlist"] = unique

    def checked(choices: dict[str, str], what: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for topic, model in choices.items():
            if topic not in TOPICS:
                raise SelectionError(f"Unbekanntes Thema: {topic!r}")
            if model and model not in selection["shortlist"]:
                raise SelectionError(f"{what}: {model!r} steht nicht in der Auswahl.")
            out[topic] = model
        return out

    if defaults is not None:
        selection["defaults"] = {**selection["defaults"], **checked(defaults, "Standard")}
    if book is not None:
        if not book_id:
            raise SelectionError("book_id fehlt.")
        merged = {**selection["books"].get(book_id, {}), **checked(book, "Buchwahl")}
        selection["books"][book_id] = {t: m for t, m in merged.items() if m}
    cleaned = _clean(selection)  # entfernt Verweise auf Modelle, die aus der Kurzliste geflogen sind
    write_json_atomic(selection_path(repo_root), cleaned)
    return view(repo_root, book_id)
