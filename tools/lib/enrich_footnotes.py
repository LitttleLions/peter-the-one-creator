"""Fussnoten (Editions-Modul `footnotes`).

Zusatzdaten liegen getrennt vom Text in `work/enrichment/<stil>/NNN.json`;
Originaltext und `work/scenes/` werden nie veraendert. Eine Note kommt nur mit
`status: approved` ins Buch und wird erst beim Export eingehaengt.

Ablauf: Kapitel -> LLM (oder Kandidaten aus der Buch-Bibel ohne API) ->
Validator (Phrase genau einmal im Absatz, <= 40 Woerter, Typ, kein Begriff
doppelt) -> JSON mit `status: proposed` -> Freigabe -> Export.
"""
from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from lib.illustration_vignette import VignetteError, _extract_json, text_digest
from lib.openrouter_client import OpenRouterClient, OpenRouterError
from lib.output_paths import book_output_root, find_scene_translations

ENRICHMENT_VERSION = 1
DEFAULT_MODEL = "google/gemini-2.5-flash-lite"
PROVIDERS = ("auto", "none", "openrouter")
FOOTNOTE_TYPES = ("foreign", "archaic", "history", "culture", "unit")
STATUSES = ("proposed", "approved", "rejected")
MAX_NOTE_WORDS = 40
MAX_PHRASE_CHARS = 60
INTENSITY_RATES = {"light": 1, "medium": 3, "dense": 6}  # Noten je 1000 Woerter


class EnrichError(RuntimeError):
    """Fehler bei der Anreicherung."""


def normalize_provider(value: str | None) -> str:
    provider = (value or "auto").strip().lower()
    if provider not in PROVIDERS:
        raise EnrichError(f"Unbekannter Provider: {value!r}. Erlaubt: {', '.join(PROVIDERS)}.")
    return provider


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# ---------------------------------------------------------------------------
# Absaetze und Obergrenze
# ---------------------------------------------------------------------------


def scene_paragraphs(text: str) -> list[str]:
    """Absaetze einer (bereinigten) Szene, an Leerzeilen getrennt. Zaehlung ab 1."""
    return [part.strip() for part in re.split(r"\n\s*\n", (text or "").strip()) if part.strip()]


def note_cap(words: int, intensity: str) -> int:
    if intensity not in INTENSITY_RATES:
        raise EnrichError(
            f"Unbekannte Intensitaet {intensity!r}. Erlaubt: {', '.join(INTENSITY_RATES)}."
        )
    rate = INTENSITY_RATES[intensity]
    return max(rate, round(words * rate / 1000))


def count_words(scenes: dict[int, list[str]]) -> int:
    return sum(len(p.split()) for paragraphs in scenes.values() for p in paragraphs)


# ---------------------------------------------------------------------------
# Datenmodell
# ---------------------------------------------------------------------------


@dataclass
class EnrichmentFile:
    chapter: str
    style: str
    text_sha256: str
    source: str  # openrouter | heuristic | manual
    model: str | None = None
    intensity: str = ""
    footnotes: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": ENRICHMENT_VERSION,
            "chapter": self.chapter,
            "style": self.style,
            "text_sha256": self.text_sha256,
            "source": self.source,
            "model": self.model,
            "intensity": self.intensity,
            "generated_at": _now(),
            "footnotes": self.footnotes,
            "usage": self.usage,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnrichmentFile":
        return cls(
            chapter=str(data.get("chapter") or ""),
            style=str(data.get("style") or ""),
            text_sha256=str(data.get("text_sha256") or ""),
            source=str(data.get("source") or "manual"),
            model=data.get("model"),
            intensity=str(data.get("intensity") or ""),
            footnotes=list(data.get("footnotes") or []),
            usage=dict(data.get("usage") or {}),
            warnings=list(data.get("warnings") or []),
        )


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def _label(item: dict[str, Any]) -> str:
    return f"S{item.get('scene')} A{item.get('paragraph')} '{item.get('phrase')}'"


def validate_footnotes(
    items: Iterable[Any],
    scenes: dict[int, list[str]],
    *,
    cap: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Prueft Roh-Eintraege. Gibt (gueltige, nach Stelle sortiert; Fehlermeldungen) zurueck."""
    errors: list[str] = []
    accepted: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    spans: dict[tuple[int, int], list[tuple[int, int]]] = {}
    seen: set[str] = set()

    for raw in items:
        if not isinstance(raw, dict):
            errors.append(f"Eintrag ist kein Objekt: {raw!r}")
            continue
        try:
            scene = int(raw.get("scene"))
            paragraph = int(raw.get("paragraph"))
        except (TypeError, ValueError):
            errors.append(f"Szene/Absatz fehlt oder ist keine Zahl: {_label(raw)}")
            continue
        phrase = _clean(raw.get("phrase"))
        note = _clean(raw.get("note"))
        kind = _clean(raw.get("type")).lower()
        item = {"scene": scene, "paragraph": paragraph, "phrase": phrase, "note": note, "type": kind}
        if kind not in FOOTNOTE_TYPES:
            errors.append(f"Typ fehlt oder ungültig (erlaubt: {', '.join(FOOTNOTE_TYPES)}): {_label(item)}")
            continue
        if not note:
            errors.append(f"Note ist leer: {_label(item)}")
            continue
        if len(note.split()) > MAX_NOTE_WORDS:
            errors.append(f"Note länger als {MAX_NOTE_WORDS} Wörter: {_label(item)}")
            continue
        if not phrase or len(phrase) > MAX_PHRASE_CHARS:
            errors.append(f"Phrase leer oder länger als {MAX_PHRASE_CHARS} Zeichen: {_label(item)}")
            continue
        if scene not in scenes or not 1 <= paragraph <= len(scenes[scene]):
            errors.append(f"Szene oder Absatz unbekannt: {_label(item)}")
            continue
        text = scenes[scene][paragraph - 1]
        found = text.count(phrase)
        if found == 0:
            errors.append(f"Phrase steht nicht im Absatz: {_label(item)}")
            continue
        if found > 1:
            errors.append(f"Phrase kommt mehrfach im Absatz vor (eindeutig wählen): {_label(item)}")
            continue
        start = text.index(phrase)
        span = (start, start + len(phrase))
        if any(span[0] < other[1] and other[0] < span[1] for other in spans.get((scene, paragraph), [])):
            errors.append(f"Phrase überlappt eine andere Note im Absatz: {_label(item)}")
            continue
        key = phrase.casefold()
        if key in seen:
            errors.append(f"Begriff doppelt: {_label(item)}")
            continue
        seen.add(key)
        spans.setdefault((scene, paragraph), []).append(span)
        accepted.append(((scene, paragraph, start), item))

    accepted.sort(key=lambda pair: pair[0])
    valid = [item for _, item in accepted]
    if len(valid) > cap:
        for item in valid[cap:]:
            errors.append(f"Über der Obergrenze ({cap}) verworfen: {_label(item)}")
        valid = valid[:cap]
    return valid, errors


def number_footnotes(chapter_id: str, valid: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"id": f"fn_{chapter_id}_{index:02d}", **item, "status": "proposed"}
        for index, item in enumerate(valid, start=1)
    ]


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------


def set_footnote_status(
    enrichment: EnrichmentFile,
    ids: list[str] | None,
    status: str,
    *,
    all_proposed: bool = False,
) -> list[str]:
    if status not in STATUSES:
        raise EnrichError(f"Unbekannter Status: {status!r}")
    by_id = {note["id"]: note for note in enrichment.footnotes}
    unknown = [i for i in ids or [] if i not in by_id]
    if unknown:
        raise EnrichError("Unbekannte Noten-IDs: " + ", ".join(unknown))
    targets = list(ids or [])
    if all_proposed:
        targets += [nid for nid, note in by_id.items() if note.get("status", "proposed") == "proposed"]
    changed: list[str] = []
    for nid in dict.fromkeys(targets):
        note = by_id[nid]
        if status == "approved" and (not _clean(note.get("note")) or note.get("type") not in FOOTNOTE_TYPES):
            raise EnrichError(f"{nid} hat keine Note oder keinen gültigen Typ und kann nicht freigegeben werden.")
        if note.get("status") != status:
            note["status"] = status
            changed.append(nid)
    return changed


def carry_over_status(new: EnrichmentFile, old: EnrichmentFile) -> None:
    """Freigabe/Ablehnung aus einer alten Datei uebernehmen (gleiche Stelle und Phrase)."""
    earlier = {(n["scene"], n["paragraph"], n["phrase"]): n for n in old.footnotes}
    for note in new.footnotes:
        before = earlier.get((note["scene"], note["paragraph"], note["phrase"]))
        if not before:
            continue
        if before.get("status") == "rejected":
            note["status"] = "rejected"
        elif before.get("status") == "approved" and before.get("note") == note["note"]:
            note["status"] = "approved"


# ---------------------------------------------------------------------------
# Pruefregeln (nur WARNING)
# ---------------------------------------------------------------------------


def check_enrichment(
    enrichment: EnrichmentFile,
    scenes: dict[int, list[str]],
    *,
    current_sha: str | None = None,
) -> list[str]:
    warnings: list[str] = []
    if current_sha and enrichment.text_sha256 and enrichment.text_sha256 != current_sha:
        warnings.append(f"Kapitel {enrichment.chapter}: Text seit der Anreicherung geändert, Datei veraltet.")
    for note in enrichment.footnotes:
        nid = note.get("id", "?")
        if not _clean(note.get("note")):
            warnings.append(f"{nid}: Note ist leer.")
        elif len(_clean(note["note"]).split()) > MAX_NOTE_WORDS:
            warnings.append(f"{nid}: Note länger als {MAX_NOTE_WORDS} Wörter.")
        if note.get("type") not in FOOTNOTE_TYPES:
            warnings.append(f"{nid}: Typ fehlt oder ungültig.")
        scene = scenes.get(int(note.get("scene") or 0))
        paragraph = int(note.get("paragraph") or 0)
        if scene is None or not 1 <= paragraph <= len(scene) or scene[paragraph - 1].count(note.get("phrase", "")) != 1:
            warnings.append(f"{nid}: Phrase '{note.get('phrase')}' steht nicht mehr genau einmal im Absatz.")
    return warnings


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "Du bist Lektor einer kommentierten Klassiker-Ausgabe. Zu einem Kapitel "
    "schreibst du knappe Fußnoten, die einem heutigen Leser helfen. Du erfindest "
    "nichts: Wenn du eine Erklärung nicht sicher belegen kannst, schreibst du "
    "keine Note. Antworte ausschließlich mit einem JSON-Objekt."
)


def _numbered_text(scenes: dict[int, list[str]]) -> str:
    return "\n".join(
        f"[S{scene} A{number}] {text}"
        for scene, paragraphs in sorted(scenes.items())
        for number, text in enumerate(paragraphs, start=1)
    )


def _user_prompt(
    *,
    chapter_id: str,
    scenes: dict[int, list[str]],
    cap: int,
    known_terms: list[str],
    errors: list[str] | None = None,
) -> str:
    known = (
        "Diese Begriffe wurden in früheren Kapiteln bereits erklärt; schreibe dazu keine Note: "
        + ", ".join(known_terms)
        if known_terms
        else "Es gibt noch keine bereits erklärten Begriffe."
    )
    retry = ""
    if errors:
        retry = (
            "\nDeine letzte Antwort enthielt ungültige Einträge. Liefere NUR korrigierte Ersatz-Einträge "
            "(oder keine), nicht die bereits gültigen:\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\n"
        )
    return f"""Kapitel {chapter_id}. Schreibe höchstens {cap} Fußnoten.{retry}

Welche Stellen eine Note verdienen (vier Kategorien):
- foreign: Fremdsprachiges (kurze Übersetzung)
- archaic: veraltete Wörter und Regionalismen, alte Maße und Währungen mit heutiger Einordnung (unit für Maße und Währungen)
- history: historische Personen, Orte, Ereignisse (höchstens 1-2 Sätze)
- culture: Bildungs- und Kulturanspielungen, soweit für die Szene nötig

Verbote:
- Keine Wörterbuchbegriffe, die jeder kennt.
- Keine Spoiler: Der Leser kennt nur dieses Kapitel und die davor, nichts Späteres.
- Keine Aufsätze: höchstens {MAX_NOTE_WORDS} Wörter je Note (zähle nach).
- Nichts erfinden; im Zweifel keine Note.
- "phrase" muss WÖRTLICH und genau EINMAL im genannten Absatz stehen, möglichst kurz (ein bis drei Wörter).
- Keine zwei Noten zum selben Begriff, keine überlappenden Phrasen.
{known}

Antworte mit genau diesem JSON ("scene" und "paragraph" aus den Markierungen [S.. A..]):
{{"footnotes": [{{"scene": 1, "paragraph": 4, "phrase": "Werst", "note": "Russisches Wegemaß, etwa 1,07 km.", "type": "unit"}}]}}

Kapiteltext (Absätze markiert):
{_numbered_text(scenes)}
"""


def _parse_items(raw: str) -> list[Any]:
    data = _extract_json(raw)
    items = data.get("footnotes") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise VignetteError("JSON ohne Liste 'footnotes'.")
    return items


def build_llm_footnotes(
    *,
    chapter_id: str,
    style: str,
    scenes: dict[int, list[str]],
    text_sha: str,
    model: str | None,
    intensity: str,
    client: Any | None = None,
    known_terms: list[str] | None = None,
    retries: int = 1,
) -> EnrichmentFile:
    model_name = model or DEFAULT_MODEL
    cap = note_cap(count_words(scenes), intensity)
    if client is None:
        try:
            client = OpenRouterClient.from_env(model_override=model_name)
        except OpenRouterError as exc:
            raise EnrichError(str(exc)) from exc
    terms = list(known_terms or [])
    usage: dict[str, Any] = {}

    def ask(errors: list[str] | None) -> list[Any] | str:
        nonlocal usage
        try:
            raw = client.chat(
                system=_SYSTEM_PROMPT,
                user=_user_prompt(chapter_id=chapter_id, scenes=scenes, cap=cap, known_terms=terms, errors=errors),
                temperature=0.2,
                max_tokens=3000,
            )
        except OpenRouterError as exc:
            raise EnrichError(f"Kapitel {chapter_id}: {exc}") from exc
        used = dict(getattr(client, "last_usage", None) or {})
        for key, value in used.items():
            if isinstance(value, (int, float)):
                usage[key] = usage.get(key, 0) + value
        try:
            return _parse_items(raw)
        except VignetteError as exc:
            return f"Antwort ist kein JSON mit 'footnotes' ({str(exc)[:120]})"

    items = ask(None)
    errors: list[str] = []
    collected: list[Any] = []
    if isinstance(items, str):
        errors.append(items)
    else:
        collected = list(items)
    valid, item_errors = validate_footnotes(collected, scenes, cap=cap)
    errors.extend(item_errors)
    attempt = 0
    while any("Obergrenze" not in e for e in errors) and attempt < retries:
        attempt += 1
        more = ask([e for e in errors if "Obergrenze" not in e])
        if isinstance(more, str):
            errors = [more]
            continue
        collected = [*valid, *more]
        valid, errors = validate_footnotes(collected, scenes, cap=cap)
    if isinstance(items, str) and not valid and errors and errors[0].startswith("Antwort ist kein JSON"):
        raise EnrichError(f"Kapitel {chapter_id}: {errors[0]}")
    return EnrichmentFile(
        chapter=chapter_id,
        style=style,
        text_sha256=text_sha,
        source="openrouter",
        model=model_name,
        intensity=intensity,
        footnotes=number_footnotes(chapter_id, valid),
        usage=usage,
        warnings=errors,
    )


def build_candidates(
    *,
    chapter_id: str,
    style: str,
    scenes: dict[int, list[str]],
    text_sha: str,
    bible: dict[str, Any] | None,
) -> EnrichmentFile:
    """Kandidaten ohne API: Begriffe der Buch-Bibel, die in diesem Kapitel erstmals auftreten."""
    found: list[dict[str, Any]] = []
    for term in (bible or {}).get("terms") or []:
        if str(term.get("first_chapter")) != chapter_id:
            continue
        phrase = _clean(term.get("term"))
        for scene, paragraphs in sorted(scenes.items()):
            hit = next(
                (n for n, text in enumerate(paragraphs, start=1) if phrase and text.count(phrase) == 1), None
            )
            if hit:
                kind = term.get("kind") if term.get("kind") in FOOTNOTE_TYPES else "culture"
                found.append({"scene": scene, "paragraph": hit, "phrase": phrase, "note": "", "type": kind})
                break
    found.sort(key=lambda i: (i["scene"], i["paragraph"], i["phrase"]))
    return EnrichmentFile(
        chapter=chapter_id,
        style=style,
        text_sha256=text_sha,
        source="heuristic",
        footnotes=number_footnotes(chapter_id, found),
    )


# ---------------------------------------------------------------------------
# Einhaengen beim Export
# ---------------------------------------------------------------------------

_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def superscript(number: int) -> str:
    return str(number).translate(_SUPERSCRIPT)


def enrichment_dir(output_root: Path, style: str) -> Path:
    return output_root / "enrichment" / style


def enrichment_path(output_root: Path, style: str, chapter_id: str) -> Path:
    return enrichment_dir(output_root, style) / f"{chapter_id}.json"


def load_enrichment(path: Path) -> EnrichmentFile | None:
    if not path.exists():
        return None
    try:
        return EnrichmentFile.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return None


@dataclass
class FootnotePlan:
    applied: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def _notes(self, chapter_id: str, scene_no: int | None = None) -> list[dict[str, Any]]:
        return [
            n for n in self.applied
            if n["chapter"] == chapter_id and (scene_no is None or n["scene"] == scene_no)
        ]

    def _apply(self, chapter_id: str, scene_no: int, text: str, marker: Callable[[dict[str, Any]], str]) -> str:
        notes = self._notes(chapter_id, scene_no)
        if not notes:
            return text
        parts = re.split(r"(\n\s*\n)", text)
        number = 0
        for index in range(0, len(parts), 2):
            if not parts[index].strip():
                continue
            number += 1
            here = [n for n in notes if n["paragraph"] == number]
            for note in sorted(here, key=lambda n: parts[index].find(n["phrase"]), reverse=True):
                position = parts[index].find(note["phrase"])
                end = position + len(note["phrase"])
                parts[index] = parts[index][:end] + marker(note) + parts[index][end:]
        return "".join(parts)

    def apply_markdown(self, chapter_id: str, scene_no: int, text: str) -> str:
        return self._apply(chapter_id, scene_no, text, lambda n: f"[^{n['id']}]")

    def apply_html(self, chapter_id: str, scene_no: int, text: str) -> str:
        return self._apply(
            chapter_id,
            scene_no,
            text,
            lambda n: (
                f'<sup class="noteref"><a href="#fn-{n["id"]}" id="fnref-{n["id"]}">{n["number"]}</a></sup>'
            ),
        )

    def apply_plain(self, chapter_id: str, scene_no: int, text: str) -> str:
        return self._apply(chapter_id, scene_no, text, lambda n: superscript(n["number"]))

    def definitions_markdown(self, chapter_id: str) -> list[str]:
        lines: list[str] = []
        for note in self._notes(chapter_id):
            lines.extend([f"[^{note['id']}]: {note['note']}", ""])
        return lines

    def notes_html(self, chapter_id: str, heading: str) -> list[str]:
        notes = self._notes(chapter_id)
        if not notes:
            return []
        lines = [
            '<section class="chapter-notes">',
            f"<h2>{html.escape(heading)}</h2>",
            f'<ol start="{notes[0]["number"]}">',
        ]
        for note in notes:
            lines.append(f'<li id="fn-{note["id"]}">{html.escape(note["note"])}</li>')
        lines.extend(["</ol>", "</section>"])
        return lines

    def plain_notes(self, chapter_id: str) -> list[str]:
        return [f"{n['number']}  {n['note']}" for n in self._notes(chapter_id)]

    def glossary_rows(self) -> list[tuple[str, str]]:
        return sorted(((n["phrase"], n["note"]) for n in self.applied), key=lambda row: row[0].casefold())


def build_footnote_plan(base_dir: Path, style: str, chapters: Iterable[Any]) -> FootnotePlan:
    """Freigegebene Noten fuer die Kapitel des Exports; buchweit nummeriert und eindeutig."""
    plan = FootnotePlan()
    seen: set[str] = set()
    counter = 0
    for chapter in chapters:
        enrichment = load_enrichment(enrichment_path(base_dir / "work", style, chapter.chapter_id))
        if enrichment is None:
            continue
        paragraphs = {scene.number: scene_paragraphs(scene.text) for scene in chapter.scenes}
        taken: dict[tuple[int, int], list[tuple[int, int]]] = {}
        ordered = sorted(
            (n for n in enrichment.footnotes if n.get("status") == "approved"),
            key=lambda n: (
                n.get("scene", 0),
                n.get("paragraph", 0),
                (paragraphs.get(n.get("scene"), [""] * 99)[n.get("paragraph", 1) - 1].find(n.get("phrase", ""))
                 if 1 <= n.get("paragraph", 0) <= len(paragraphs.get(n.get("scene"), [])) else 0),
            ),
        )
        for note in ordered:
            scene_paragraph = paragraphs.get(note["scene"], [])
            paragraph = note["paragraph"]
            text = scene_paragraph[paragraph - 1] if 1 <= paragraph <= len(scene_paragraph) else ""
            if not note.get("note", "").strip() or text.count(note["phrase"]) != 1:
                plan.warnings.append(
                    f"{note['id']}: Phrase '{note['phrase']}' nicht mehr genau einmal im Absatz, übersprungen."
                )
                continue
            start = text.index(note["phrase"])
            span = (start, start + len(note["phrase"]))
            if any(span[0] < o[1] and o[0] < span[1] for o in taken.get((note["scene"], paragraph), [])):
                plan.warnings.append(f"{note['id']}: überlappt eine andere Note, übersprungen.")
                continue
            key = note["phrase"].casefold()
            if key in seen:
                plan.warnings.append(f"{note['id']}: Begriff '{note['phrase']}' doppelt im Buch, übersprungen.")
                continue
            seen.add(key)
            taken.setdefault((note["scene"], paragraph), []).append(span)
            counter += 1
            plan.applied.append({**note, "chapter": chapter.chapter_id, "number": counter})
    plan.applied.sort(key=lambda n: n["number"])
    return plan


# ---------------------------------------------------------------------------
# Lauf (CLI und Dashboard)
# ---------------------------------------------------------------------------


def read_scenes(output_root: Path, style: str, chapter_id: str) -> dict[int, list[str]]:
    from export_manuscript import clean_scene_markdown  # lazy: export importiert dieses Modul

    scenes: dict[int, list[str]] = {}
    for number, path in sorted(find_scene_translations(output_root, chapter_id, style).items()):
        paragraphs = scene_paragraphs(clean_scene_markdown(path.read_text(encoding="utf-8")))
        if paragraphs:
            scenes[number] = paragraphs
    return scenes


def _scenes_digest(scenes: dict[int, list[str]]) -> str:
    return text_digest("\n\n".join("\n\n".join(p) for _, p in sorted(scenes.items())))


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_bible(output_root: Path) -> dict[str, Any] | None:
    path = output_root / "bible" / "book_bible.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def enrich_chapters(
    *,
    repo_root: Path,
    book: dict[str, Any],
    style: str,
    chapters: list[str],
    provider: str = "auto",
    model: str | None = None,
    intensity: str = "medium",
    overwrite: bool = False,
    dry_run: bool = False,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    provider = normalize_provider(provider)
    say = log or (lambda _m: None)
    output_root = book_output_root(repo_root, book)
    bible = _load_bible(output_root)
    rows: list[dict[str, Any]] = []
    written = 0
    estimated_chars = 0

    for chapter_id in chapters:
        scenes = read_scenes(output_root, style, chapter_id)
        if not scenes:
            rows.append({"chapter": chapter_id, "action": "ohne-text"})
            continue
        words = count_words(scenes)
        cap = note_cap(words, intensity)
        path = enrichment_path(output_root, style, chapter_id)
        old = load_enrichment(path)
        # Vorhandene KI-Noten werden nie von der Heuristik oder ohne --overwrite ersetzt.
        replace = overwrite or (old is not None and old.source == "heuristic" and provider == "openrouter")
        if old is not None and not replace:
            rows.append({"chapter": chapter_id, "action": "cache", "words": words, "cap": cap})
            continue
        action = "openrouter" if provider == "openrouter" else "heuristic"
        rows.append({"chapter": chapter_id, "action": action, "words": words, "cap": cap})
        if action == "openrouter":
            estimated_chars += sum(len(p) for ps in scenes.values() for p in ps)
        if dry_run:
            continue
        say(f"Kapitel {chapter_id}: {action}")
        digest = _scenes_digest(scenes)
        if action == "openrouter":
            known = [
                t["term"]
                for t in (bible or {}).get("terms") or []
                if str(t.get("first_chapter")) < chapter_id
            ]
            result = build_llm_footnotes(
                chapter_id=chapter_id, style=style, scenes=scenes, text_sha=digest, model=model,
                intensity=intensity, client=client, known_terms=known,
            )
        else:
            result = build_candidates(chapter_id=chapter_id, style=style, scenes=scenes, text_sha=digest, bible=bible)
        if old is not None:
            carry_over_status(result, old)
        _write_json(path, result.to_dict())
        written += 1
        for warning in result.warnings:
            say(f"  Hinweis: {warning}")

    return {
        "book_id": book.get("id"),
        "style": style,
        "provider": provider,
        "intensity": intensity,
        "dry_run": dry_run,
        "chapters": rows,
        "written": written,
        "estimated_input_tokens": estimated_chars // 4 + 700 * sum(1 for r in rows if r["action"] == "openrouter"),
    }
