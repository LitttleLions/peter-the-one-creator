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

from lib.atomic_json import write_json_atomic
from lib.cost_estimate import CHARS_PER_TOKEN, build_estimate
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
MAX_PHRASE_WORDS = 4
DEFAULT_NOTES_HEADING = "Anmerkungen"
DEFAULT_GLOSSARY_HEADING = "Glossar"
MAX_OUTPUT_TOKENS = 6000  # max_tokens je Aufruf in build_llm_footnotes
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


# Unsichere Formulierungen verraten eine geratene Erklaerung; solche Noten fallen weg.
_HEDGE = re.compile(
    r"(?<!\w)(fiktiv\w*|vermutlich|möglicherweise|wahrscheinlich|angeblich|vielleicht|der Autor|des Autors)(?!\w)",
    re.IGNORECASE,
)


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Phrase nur als ganzes Wort (bzw. ganze Wortfolge): 'Wer' trifft nicht 'Werst'."""
    left = r"(?<!\w)" if phrase[:1].isalnum() or phrase[:1] == "_" else ""
    right = r"(?!\w)" if phrase[-1:].isalnum() or phrase[-1:] == "_" else ""
    return re.compile(left + re.escape(phrase) + right)


def phrase_starts(text: str, phrase: str) -> list[int]:
    if not phrase:
        return []
    return [m.start() for m in phrase_pattern(phrase).finditer(text)]


def chapter_key(chapter_id: str) -> tuple[int, str]:
    """Kapitel-ID numerisch sortierbar ('9' < '10', '003a' nach '003')."""
    match = re.match(r"(\d+)(.*)$", str(chapter_id))
    return (int(match.group(1)), match.group(2)) if match else (10**9, str(chapter_id))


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
    blocked_names: Iterable[str] = (),
) -> tuple[list[dict[str, Any]], list[str]]:
    """Prueft Roh-Eintraege. Gibt (gueltige, nach Stelle sortiert; Fehlermeldungen) zurueck.

    `blocked_names`: Namen der Buchfiguren; eine Phrase, die einen davon enthaelt, bekommt keine Note.
    """
    errors: list[str] = []
    blocked = [n.casefold() for n in blocked_names if len(_clean(n)) >= 3]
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
        if not phrase or len(phrase) > MAX_PHRASE_CHARS or len(phrase.split()) > MAX_PHRASE_WORDS:
            errors.append(
                f"Phrase leer oder länger als {MAX_PHRASE_WORDS} Wörter/{MAX_PHRASE_CHARS} Zeichen: {_label(item)}"
            )
            continue
        if _HEDGE.search(note):
            errors.append(f"Note klingt spekulativ (nur belegbare Erklärungen): {_label(item)}")
            continue
        if any(phrase_starts(phrase.casefold(), name) for name in blocked):
            errors.append(f"Phrase enthält den Namen einer Buchfigur, dazu gibt es keine Note: {_label(item)}")
            continue
        if scene not in scenes or not 1 <= paragraph <= len(scenes[scene]):
            errors.append(f"Szene oder Absatz unbekannt: {_label(item)}")
            continue
        text = scenes[scene][paragraph - 1]
        starts = phrase_starts(text, phrase)
        if not starts:
            errors.append(f"Phrase steht nicht im Absatz: {_label(item)}")
            continue
        if len(starts) > 1:
            errors.append(f"Phrase kommt mehrfach im Absatz vor (eindeutig wählen): {_label(item)}")
            continue
        start = starts[0]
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


def preserve_protected(new: EnrichmentFile, old: EnrichmentFile, scenes: dict[int, list[str]], *, cap: int) -> None:
    """Freigegebene oder von Hand bearbeitete Noten bleiben bei einer Neuerzeugung erhalten.

    Sie gelten nur, solange ihre Phrase im Text noch genau einmal an Wortgrenzen steht;
    bei Konflikten (Überlappung, doppelter Begriff) gewinnt die geschützte Note. Neue
    Vorschläge füllen nur den Rest bis zur Obergrenze auf.
    """
    protected = [
        n for n in old.footnotes
        if (n.get("status") == "approved" or n.get("edited")) and n.get("status") != "rejected"
    ]
    if not protected:
        return
    kept, _ = validate_footnotes(protected, scenes, cap=10**6)
    if not kept:
        return
    by_place = {(n["scene"], n["paragraph"], n["phrase"]): n for n in protected}
    kept_keys = {(n["scene"], n["paragraph"], n["phrase"]) for n in kept}
    fresh = [
        {k: n[k] for k in ("scene", "paragraph", "phrase", "note", "type")} for n in new.footnotes
        if (n["scene"], n["paragraph"], n["phrase"]) not in kept_keys
    ]
    valid, _ = validate_footnotes([*kept, *fresh], scenes, cap=10**6)
    room = max(0, cap - len(kept))
    result: list[dict[str, Any]] = []
    for note in valid:
        key = (note["scene"], note["paragraph"], note["phrase"])
        if key in kept_keys:
            result.append(note)
        elif room > 0:
            result.append(note)
            room -= 1
    previous = {(n["scene"], n["paragraph"], n["phrase"]): n for n in new.footnotes}
    numbered = number_footnotes(new.chapter, result)
    for note in numbered:
        key = (note["scene"], note["paragraph"], note["phrase"])
        if key in by_place and key in kept_keys:
            original = by_place[key]
            note["status"] = original.get("status", "proposed")
            if original.get("edited"):
                note["edited"] = True
        elif key in previous and previous[key].get("status") in STATUSES:
            note["status"] = previous[key]["status"]
    new.footnotes = numbered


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
        if _HEDGE.search(_clean(note.get("note"))):
            warnings.append(f"{nid}: Note klingt spekulativ, bitte prüfen.")
        scene = scenes.get(int(note.get("scene") or 0))
        paragraph = int(note.get("paragraph") or 0)
        if scene is None or not 1 <= paragraph <= len(scene) or len(phrase_starts(scene[paragraph - 1], note.get("phrase", ""))) != 1:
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
    blocked_names: list[str] | None = None,
) -> str:
    known = (
        "Diese Begriffe wurden in früheren Kapiteln bereits erklärt; schreibe dazu keine Note: "
        + ", ".join(known_terms)
        if known_terms
        else "Es gibt noch keine bereits erklärten Begriffe."
    )
    figures = (
        "Figuren dieses Buches (zu ihnen schreibst du NIE eine Note, auch nicht zu Namen, die sie enthalten): "
        + ", ".join(blocked_names)
        if blocked_names
        else "Zu Figuren des Buches schreibst du nie eine Note."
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
- Keine Wörterbuchbegriffe, die jeder kennt (Kleidungsstücke, Krankheiten, Alltagsgegenstände, Planeten, Himmelsrichtungen).
- Nur Erklärungen, die du sicher weißt. Keine Vermutungen, keine Wörter wie "vermutlich", "möglicherweise", "fiktiv"; nichts über den Autor oder das Buch selbst.
- Keine Note zu Figuren, Spitznamen oder Namen von Figuren der Handlung; keine Namensdeutungen.
- Eine Note erklärt die Phrase selbst, nicht den Satz drumherum.
- Keine Spoiler: Der Leser kennt nur dieses Kapitel und die davor, nichts Späteres.
- Keine Aufsätze: höchstens {MAX_NOTE_WORDS} Wörter je Note (zähle nach).
- Nichts erfinden; im Zweifel keine Note.
- "phrase" muss WÖRTLICH und genau EINMAL im genannten Absatz stehen, möglichst kurz (ein bis drei Wörter, nie mehr als vier).
- Lieber weniger Noten als schwache: Höchstzahl ist eine Obergrenze, kein Ziel. Ohne sichere Erklärung: leere Liste.
- Keine zwei Noten zum selben Begriff, keine überlappenden Phrasen.
{known}
{figures}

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
    blocked_names: list[str] | None = None,
    retries: int = 1,
) -> EnrichmentFile:
    model_name = model or DEFAULT_MODEL
    cap = note_cap(count_words(scenes), intensity)
    if client is None:
        try:
            client = OpenRouterClient.for_structured(model_name)
        except OpenRouterError as exc:
            raise EnrichError(str(exc)) from exc
    terms = list(known_terms or [])
    names = list(blocked_names or [])
    usage: dict[str, Any] = {}

    def ask(errors: list[str] | None) -> list[Any] | str:
        nonlocal usage
        try:
            raw = client.chat(
                system=_SYSTEM_PROMPT,
                user=_user_prompt(chapter_id=chapter_id, scenes=scenes, cap=cap, known_terms=terms, errors=errors, blocked_names=names),
                temperature=0.2,
                max_tokens=MAX_OUTPUT_TOKENS,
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
    valid, item_errors = validate_footnotes(collected, scenes, cap=cap, blocked_names=names)
    errors.extend(item_errors)
    attempt = 0
    while any("Obergrenze" not in e for e in errors) and attempt < retries:
        attempt += 1
        more = ask([e for e in errors if "Obergrenze" not in e])
        if isinstance(more, str):
            errors = [more]
            continue
        collected = [*valid, *more]
        valid, errors = validate_footnotes(collected, scenes, cap=cap, blocked_names=names)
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
                (n for n, text in enumerate(paragraphs, start=1) if len(phrase_starts(text, phrase)) == 1), None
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
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_PH_OPEN, _PH_CLOSE = "", ""  # Private-Use-Zeichen, kommen in Buchtext nicht vor
_MD_SPECIAL = re.compile(r"([\\*_\[\]<>`#^~|$@&])")


def md_escape(text: str) -> str:
    """Notentext ist Klartext: Zeichen mit Markdown-Bedeutung werden maskiert."""
    return _MD_SPECIAL.sub(r"\\\1", text)


_md_escape = md_escape


def superscript(number: int) -> str:
    return str(number).translate(_SUPERSCRIPT)


def enrichment_dir(output_root: Path, style: str) -> Path:
    return output_root / "enrichment" / style


def enrichment_path(output_root: Path, style: str, chapter_id: str) -> Path:
    return enrichment_dir(output_root, style) / f"{chapter_id}.json"


def load_enrichment(path: Path) -> EnrichmentFile | None:
    """None nur, wenn die Datei fehlt. Eine unlesbare Datei ist ein Fehler, damit keine Freigaben still verloren gehen."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EnrichError(f"Datei unlesbar ({path.name}): {exc}. Bitte prüfen oder aus der Sicherung wiederherstellen.") from exc
    if not isinstance(data, dict):
        raise EnrichError(f"Datei unlesbar ({path.name}): kein JSON-Objekt.")
    return EnrichmentFile.from_dict(data)


@dataclass
class FootnotePlan:
    applied: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    stale_chapters: list[str] = field(default_factory=list)
    skipped: int = 0
    open_notes: int = 0  # noch nicht freigegeben (Status proposed), stehen nicht im Buch
    open_chapters: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.applied)

    def summary(self) -> dict[str, Any]:
        """Fuer das Export-Manifest."""
        return {
            "applied": len(self.applied),
            "skipped": self.skipped,
            "open": self.open_notes,
            "open_chapters": list(self.open_chapters),
            "stale_chapters": list(self.stale_chapters),
            "warnings": list(self.warnings),
        }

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
            located = [(phrase_starts(parts[index], n["phrase"]), n) for n in here]
            located = [(starts[0], n) for starts, n in located if starts]
            for position, note in sorted(located, key=lambda pair: pair[0], reverse=True):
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

    def apply_placeholders(self, chapter_id: str, scene_no: int, text: str) -> str:
        """Marker als Platzhalter: ueberstehen Markdown-Umwandlung und HTML-Maskierung; danach `resolve_html`."""
        return self._apply(chapter_id, scene_no, text, lambda n: f"{_PH_OPEN}{n['id']}{_PH_CLOSE}")

    def resolve_html(self, fragment: str) -> str:
        by_id = {n["id"]: n for n in self.applied}

        def replace(match: re.Match[str]) -> str:
            note = by_id.get(match.group(1))
            if note is None:
                return ""
            return (
                f'<sup class="noteref"><a href="#fn-{note["id"]}" id="fnref-{note["id"]}">{note["number"]}</a></sup>'
            )

        return re.sub(f"{_PH_OPEN}(.+?){_PH_CLOSE}", replace, fragment)

    def apply_plain(self, chapter_id: str, scene_no: int, text: str) -> str:
        return self._apply(chapter_id, scene_no, text, lambda n: superscript(n["number"]))

    def definitions_markdown(self, chapter_id: str) -> list[str]:
        lines: list[str] = []
        for note in self._notes(chapter_id):
            lines.extend([f"[^{note['id']}]: {_md_escape(note['note'])}", ""])
        return lines

    def notes_html(self, chapter_id: str, heading: str) -> list[str]:
        notes = self._notes(chapter_id)
        if not notes:
            return []
        lines = [
            '<section class="chapter-notes">',
            # kein h*-Tag: sonst entsteht je Kapitel ein PDF-Lesezeichen und eine Ueberschriftenebene zu viel
            f'<p class="chapter-notes-title">{html.escape(heading)}</p>',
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


def build_footnote_plan(output_root: Path, style: str, chapters: Iterable[Any]) -> FootnotePlan:
    """Freigegebene Noten fuer die Kapitel des Exports; buchweit nummeriert und eindeutig.

    `output_root` ist das Arbeitsverzeichnis des Buchs (`book_output_root`), das
    `enrichment/<stil>/` enthaelt. Eine unlesbare Datei wird als Warnung gemeldet.
    """
    plan = FootnotePlan()
    seen: set[str] = set()
    counter = 0
    for chapter in chapters:
        try:
            enrichment = load_enrichment(enrichment_path(output_root, style, chapter.chapter_id))
        except EnrichError as exc:
            plan.warnings.append(f"Kapitel {chapter.chapter_id}: {exc} Keine Fußnoten für dieses Kapitel.")
            continue
        if enrichment is None:
            continue
        waiting = sum(1 for n in enrichment.footnotes if (n.get("status") or "proposed") == "proposed")
        if waiting:
            plan.open_notes += waiting
            plan.open_chapters.append(chapter.chapter_id)
        paragraphs = {scene.number: scene_paragraphs(scene.text) for scene in chapter.scenes}
        if enrichment.text_sha256 and enrichment.text_sha256 != _scenes_digest(paragraphs):
            plan.stale_chapters.append(chapter.chapter_id)
            plan.warnings.append(
                f"Kapitel {chapter.chapter_id}: Text seit der Anreicherung geändert; "
                "jede freigegebene Note wird einzeln geprüft (neu erzeugen mit enrich_chapter.py --overwrite)."
            )
        taken: dict[tuple[int, int], list[tuple[int, int]]] = {}

        def position(n: dict[str, Any]) -> int:
            lines = paragraphs.get(n.get("scene"), [])
            if 1 <= n.get("paragraph", 0) <= len(lines):
                starts = phrase_starts(lines[n["paragraph"] - 1], n.get("phrase", ""))
                return starts[0] if starts else 0
            return 0

        ordered = sorted(
            (n for n in enrichment.footnotes if n.get("status") == "approved"),
            key=lambda n: (n.get("scene", 0), n.get("paragraph", 0), position(n)),
        )
        for note in ordered:
            scene_paragraph = paragraphs.get(note["scene"], [])
            paragraph = note["paragraph"]
            text = scene_paragraph[paragraph - 1] if 1 <= paragraph <= len(scene_paragraph) else ""
            starts = phrase_starts(text, note["phrase"])
            if not note.get("note", "").strip() or len(starts) != 1:
                plan.skipped += 1
                plan.warnings.append(
                    f"{note['id']}: Phrase '{note['phrase']}' nicht mehr genau einmal im Absatz, übersprungen."
                )
                continue
            start = starts[0]
            span = (start, start + len(note["phrase"]))
            if any(span[0] < o[1] and o[0] < span[1] for o in taken.get((note["scene"], paragraph), [])):
                plan.skipped += 1
                plan.warnings.append(f"{note['id']}: überlappt eine andere Note, übersprungen.")
                continue
            key = note["phrase"].casefold()
            if key in seen:
                plan.skipped += 1
                plan.warnings.append(f"{note['id']}: Begriff '{note['phrase']}' doppelt im Buch, übersprungen.")
                continue
            if note.get("type") != "foreign" and _CYRILLIC.search(note["note"]):
                # nur Hinweis: fremdsprachige Noten (type foreign) duerfen Originalschrift zitieren
                plan.warnings.append(f"{note['id']}: Note enthält kyrillische Zeichen (bleibt im Buch, bitte prüfen).")
            seen.add(key)
            taken.setdefault((note["scene"], paragraph), []).append(span)
            counter += 1
            plan.applied.append({**note, "chapter": chapter.chapter_id, "number": counter})
    plan.applied.sort(key=lambda n: n["number"])
    if plan.open_notes:
        shown = ", ".join(plan.open_chapters[:6]) + (" …" if len(plan.open_chapters) > 6 else "")
        plan.warnings.append(
            f"{plan.open_notes} Noten warten noch auf Freigabe und stehen nicht im Buch (Kapitel {shown})."
        )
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


_write_json = write_json_atomic


def save_enrichment(path: Path, enrichment: EnrichmentFile) -> None:
    write_json_atomic(path, enrichment.to_dict())


def character_names(bible: dict[str, Any] | None) -> list[str]:
    """Namen und Kosenamen der Figuren (nicht abgelehnte); zu ihnen gibt es keine Fussnote."""
    names: list[str] = []
    for char in (bible or {}).get("characters") or []:
        if char.get("status") == "rejected":
            continue
        names.extend([str(char.get("name") or ""), *[str(a) for a in char.get("aliases") or []]])
    return list(dict.fromkeys(n.strip() for n in names if len(n.strip()) >= 3))


def earlier_terms(output_root: Path, style: str, chapter_id: str, bible: dict[str, Any] | None) -> list[str]:
    """Begriffe, die in frueheren Kapiteln schon erklaert sind (Bibel und nicht abgelehnte Noten)."""
    here = chapter_key(chapter_id)
    terms = [
        str(t["term"]) for t in (bible or {}).get("terms") or []
        if t.get("term") and chapter_key(str(t.get("first_chapter"))) < here
    ]
    folder = enrichment_dir(output_root, style)
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        if chapter_key(path.stem) >= here:
            continue
        try:
            other = load_enrichment(path)
        except EnrichError:
            continue
        for note in (other.footnotes if other else []):
            if note.get("status") != "rejected" and note.get("phrase"):
                terms.append(str(note["phrase"]))
    return list(dict.fromkeys(terms))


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
            known = earlier_terms(output_root, style, chapter_id, bible)
            result = build_llm_footnotes(
                chapter_id=chapter_id, style=style, scenes=scenes, text_sha=digest, model=model,
                intensity=intensity, client=client, known_terms=known, blocked_names=character_names(bible),
            )
        else:
            result = build_candidates(chapter_id=chapter_id, style=style, scenes=scenes, text_sha=digest, bible=bible)
        if old is not None:
            carry_over_status(result, old)
            preserve_protected(result, old, scenes, cap=cap)
        save_enrichment(path, result)
        written += 1
        for warning in result.warnings:
            say(f"  Hinweis: {warning}")

    llm_rows = [r for r in rows if r["action"] == "openrouter"]
    input_tokens = estimated_chars // CHARS_PER_TOKEN + 700 * len(llm_rows)
    # Ausgabe: JSON je Note (ca. 90 Tokens) plus Rahmen, je Aufruf hoechstens max_tokens
    output_tokens = sum(min(MAX_OUTPUT_TOKENS, 90 * r["cap"] + 60) for r in llm_rows)
    return {
        "book_id": book.get("id"),
        "style": style,
        "provider": provider,
        "intensity": intensity,
        "dry_run": dry_run,
        "chapters": rows,
        "written": written,
        "estimated_input_tokens": input_tokens,
        "estimate": build_estimate(
            model=(model or DEFAULT_MODEL) if llm_rows else None,
            calls=len(llm_rows), input_tokens=input_tokens, output_tokens=output_tokens,
        ),
    }
