"""Kontextseite und Zeit-Zitat (Editions-Module `context_page` und `epigraph`).

Beides sind Zusatztexte, die NIE im Szenentext stehen: Sie liegen unter
`work/enrichment/<stil>/context/NNN.json` bzw. in `work/mottos.yaml` und werden
erst beim Export vor das Kapitel gesetzt.

Kontextseite: drei Absaetze (Zeitfenster, Genauer hingeschaut, Zum Weiterdenken),
zusammen 1100-1450 Zeichen. Die KI liefert nur Vorschlaege (`proposed`); nur
`approved` kommt ins Buch.

Zeit-Zitat: steht in `work/mottos.yaml`. Zwei Arten von Eintraegen:
- belegt: Kapitel, Text, Quelle, Jahr, Gemeinfrei-Beleg (von Hand gepflegt);
- zeittypisch (`kind: typical`): von der KI vorgeschlagen, darf erfunden sein und soll die
  Zeit erklaeren. Gedruckt nur nach Freigabe (`status: approved`), mit dem Vermerk
  "zeittypisch, nicht als Quelle belegt". Eintraege ohne vollstaendige Angaben werden nicht gedruckt.
"""
from __future__ import annotations

import html
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from lib.atomic_json import write_json_atomic
from lib.cost_estimate import CHARS_PER_TOKEN, build_estimate
from lib.enrich_footnotes import (
    EnrichError,
    _scenes_digest,
    enrichment_dir,
    md_escape,
    read_scenes,
    scene_paragraphs,
)
from lib.illustration_vignette import VignetteError, _extract_json
from lib.openrouter_client import OpenRouterClient, OpenRouterError
from lib.output_paths import book_output_root

CONTEXT_VERSION = 1
CONTEXT_STATUSES = ("proposed", "approved", "rejected")
CONTEXT_MODEL = "google/gemini-3.5-flash-lite"  # gemessen: haelt die 1100-1450 Zeichen (2.5-flash-lite: 1870)
CONTEXT_LABELS = ("Zeitfenster", "Genauer hingeschaut", "Zum Weiterdenken")
CONTEXT_MIN_CHARS = 1100
CONTEXT_MAX_CHARS = 1450
CONTEXT_MIN_PARAGRAPH = 150
CONTEXT_HEADING = "Im Spiegel der Zeit"
CONTEXT_MAX_OUTPUT_TOKENS = 3000  # 1500 reichte nicht immer: Gemini verbrauchte es teils vor der Antwort (finish_reason=length)
MOTTO_MAX_CHARS = 300
MOTTOS_FILE = "mottos.yaml"
MOTTO_KIND_TYPICAL = "typical"
MOTTO_TYPICAL_LABEL = "zeittypisch, nicht als Quelle belegt"
MOTTO_STATUSES = ("proposed", "approved", "rejected")
MOTTO_MAX_SOURCE = 120
MOTTO_INPUT_CHARS = 6000  # So viel Kapiteltext reicht der KI fuer ein Zitat
MOTTO_MAX_OUTPUT_TOKENS = 400
_CYRILLIC = re.compile("[\u0400-\u04ff]")
_CHAPTER_ID = re.compile(r"^[0-9]{1,4}[a-z]?$")


class ExtrasError(RuntimeError):
    """Fehler bei Kontextseite oder Zeit-Zitat."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# ---------------------------------------------------------------------------
# Kontextseite: Datenmodell und Validator
# ---------------------------------------------------------------------------


def context_dir(output_root: Path, style: str) -> Path:
    return enrichment_dir(output_root, style) / "context"


def context_path(output_root: Path, style: str, chapter_id: str) -> Path:
    return context_dir(output_root, style) / f"{chapter_id}.json"


@dataclass
class ContextPage:
    chapter: str
    style: str
    text_sha256: str
    source: str  # openrouter | manual
    paragraphs: list[str] = field(default_factory=list)
    status: str = "proposed"
    edited: bool = False
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    topic: str = ""  # Kurzthema fuer die Wiederholungssperre in spaeteren Kapiteln

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CONTEXT_VERSION,
            "chapter": self.chapter,
            "style": self.style,
            "text_sha256": self.text_sha256,
            "source": self.source,
            "model": self.model,
            "status": self.status,
            "edited": self.edited,
            "generated_at": _now(),
            "paragraphs": self.paragraphs,
            "topic": self.topic,
            "usage": self.usage,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ContextPage":
        return cls(
            chapter=str(data.get("chapter") or ""),
            style=str(data.get("style") or ""),
            text_sha256=str(data.get("text_sha256") or ""),
            source=str(data.get("source") or "manual"),
            paragraphs=[str(p) for p in data.get("paragraphs") or []],
            status=str(data.get("status") or "proposed"),
            edited=bool(data.get("edited")),
            model=data.get("model"),
            usage=dict(data.get("usage") or {}),
            warnings=list(data.get("warnings") or []),
            topic=_clean(data.get("topic")),
        )


def load_context(path: Path) -> ContextPage | None:
    """None nur, wenn die Datei fehlt; eine unlesbare Datei ist ein Fehler (keine Freigabe geht still verloren)."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExtrasError(f"Datei unlesbar ({path.name}): {exc}. Bitte prüfen oder aus der Sicherung wiederherstellen.") from exc
    if not isinstance(data, dict):
        raise ExtrasError(f"Datei unlesbar ({path.name}): kein JSON-Objekt.")
    return ContextPage.from_dict(data)


def save_context(path: Path, page: ContextPage) -> None:
    write_json_atomic(path, page.to_dict())


def context_length(paragraphs: list[str]) -> int:
    """Zeichen inklusive Leerzeichen, ohne die Trennung zwischen den Absaetzen."""
    return sum(len(p) for p in paragraphs)


def validate_context(paragraphs: list[str]) -> list[str]:
    """Fehlermeldungen; leer = gueltig."""
    errors: list[str] = []
    if len(paragraphs) != len(CONTEXT_LABELS):
        errors.append(f"Es müssen genau {len(CONTEXT_LABELS)} Absätze sein, gefunden: {len(paragraphs)}.")
        return errors
    for label, text in zip(CONTEXT_LABELS, paragraphs):
        if len(text.strip()) < CONTEXT_MIN_PARAGRAPH:
            errors.append(f"Absatz '{label}' ist zu kurz ({len(text.strip())} Zeichen, mindestens {CONTEXT_MIN_PARAGRAPH}).")
        if "\n" in text.strip():
            errors.append(f"Absatz '{label}' enthält einen Zeilenumbruch.")
    total = context_length(paragraphs)
    if total < CONTEXT_MIN_CHARS:
        errors.append(f"Zu kurz: {total} Zeichen, verlangt sind {CONTEXT_MIN_CHARS} bis {CONTEXT_MAX_CHARS}.")
    elif total > CONTEXT_MAX_CHARS:
        errors.append(f"Zu lang: {total} Zeichen, verlangt sind {CONTEXT_MIN_CHARS} bis {CONTEXT_MAX_CHARS}.")
    return errors


def normalize_paragraphs(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    return [_clean(item) for item in items if _clean(item)]


# ---------------------------------------------------------------------------
# Kontextseite: KI
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "Du bist Lektor einer kommentierten Klassiker-Ausgabe. Zu einem Kapitel schreibst du eine "
    "kurze Kontextseite für heutige Leser. Du erfindest nichts: Du schreibst nur, was du sicher "
    "weißt, und erfindest keine Zitate, Zahlen oder Quellen. Antworte ausschließlich mit einem JSON-Objekt."
)


def _user_prompt(
    *, chapter_id: str, chapter_text: str, title: str, author: str, errors: list[str] | None = None,
    covered: list[str] | None = None, used_openers: list[str] | None = None,
) -> str:
    retry = ""
    if errors:
        retry = (
            "\nDeine letzte Antwort war ungültig oder wiederholt andere Kapitel. "
            "Schreibe die gesamte Kontextseite neu und behebe:\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\n"
        )
    memory = ""
    if covered:
        memory += (
            "\nSchon behandelt in früheren Kapiteln (nicht wiederholen, auch nicht umformuliert; suche etwas Neues):\n"
            + "\n".join(f"- {line}" for line in covered)
            + "\n"
        )
    if used_openers:
        memory += (
            "\nDiese Satzanfänge stehen schon auf anderen Kontextseiten; beginne keinen Satz so: "
            + "; ".join(f"„{o} …“" for o in used_openers)
            + "\n"
        )
    book = f"„{title}“" + (f" von {author}" if author else "")
    return f"""Buch: {book}. Kapitel {chapter_id}.{retry}{memory}

Schreibe eine Kontextseite aus genau drei Absätzen. Die Überschriften setzt der Satz selbst, schreibe nur den Fließtext:
1. {CONTEXT_LABELS[0]}: Nur das, was in der Welt rund um dieses Kapitel gerade neu oder anders ist (ein konkretes Jahr, Ereignis oder Zustand). Den allgemeinen Hintergrund des Buches setzen frühere Kapitel voraus; wiederhole ihn nicht und erzähle die Handlung nicht nach.
2. {CONTEXT_LABELS[1]}: Eine einzelne Einzelheit aus diesem Kapitel (Gegenstand, Brauch, Anspielung, Wissenschaft der Zeit) und was sie damals bedeutete.
3. {CONTEXT_LABELS[2]}: Ein Gedanke oder eine Frage an den heutigen Leser zu einem Thema des Kapitels, in jeder Kontextseite in anderer Form (Beobachtung, Vergleich, Gegenfrage); nicht mit „Der heutige Leser kann sich fragen“ beginnen.

Regeln:
- Umfang: zusammen {CONTEXT_MIN_CHARS} bis {CONTEXT_MAX_CHARS} Zeichen inklusive Leerzeichen. Jeder Absatz hat 370 bis 480 Zeichen (etwa 55 bis 70 Wörter, vier bis fünf Sätze), nicht mehr. Zähle nach.
- Nur gut belegte Tatsachen. Keine Vermutungen, keine wörtlichen Zitate Dritter, keine Zahlen oder Jahreszahlen, die du nicht sicher kennst.
- Keine Spoiler: Der Leser kennt nur dieses Kapitel und die davor. Keine Vorhersagen, wie die Handlung weitergeht.
- Sachlich, im Präsens oder Präteritum, kein "ich", keine Anrede des Lesers im Imperativ, keine Aufzählungen, keine Markdown-Formatierung.
- Erkläre Figuren und Handlung nicht nach; es geht um die Welt hinter dem Text.

Antworte mit genau diesem JSON ("topic" ist ein Kurzthema von höchstens 140 Zeichen: der behandelte Zeitabschnitt und die Einzelheit aus Absatz 2):
{{"paragraphs": ["Absatz 1", "Absatz 2", "Absatz 3"], "topic": "Kurzthema"}}

Kapiteltext:
{chapter_text}
"""


def _parse_paragraphs(raw: str) -> list[str]:
    data = _extract_json(raw)
    items = data.get("paragraphs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise VignetteError("JSON ohne Liste 'paragraphs'.")
    return normalize_paragraphs(items)


def _parse_topic(raw: str) -> str:
    try:
        data = _extract_json(raw)
    except VignetteError:
        return ""
    return _clean(data.get("topic"))[:160] if isinstance(data, dict) else ""


# ---------------------------------------------------------------------------
# Kontextseite: Wiederholungssperre (Gedaechtnis fuer die KI, Aehnlichkeitscheck)
# ---------------------------------------------------------------------------

SIMILAR_NGRAM = 5
SIMILAR_SHARE = 0.10  # Anteil gleicher Fuenf-Wort-Folgen, ab dem eine Seite als aehnlich gilt
OPENER_WORDS = 3
MAX_COVERED = 24
MAX_OPENERS = 12


def _words(paragraphs: list[str]) -> list[str]:
    return re.findall(r"\w+", " ".join(paragraphs).lower())


def _ngrams(paragraphs: list[str], n: int = SIMILAR_NGRAM) -> set[tuple[str, ...]]:
    words = _words(paragraphs)
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def _sentences(paragraphs: list[str]) -> list[str]:
    return [s.strip() for p in paragraphs for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()]


def _openers(paragraphs: list[str]) -> dict[str, str]:
    """Kleingeschriebener Satzanfang (erste Woerter) -> Schreibweise im Text; nur Saetze mit mehr als OPENER_WORDS + 1 Woertern."""
    found: dict[str, str] = {}
    for sentence in _sentences(paragraphs):
        words = re.findall(r"\w+", sentence)
        if len(words) > OPENER_WORDS + 1:
            shown = " ".join(words[:OPENER_WORDS])
            found.setdefault(shown.lower(), shown)
    return found


def context_similarity(paragraphs: list[str], others: dict[str, list[str]]) -> list[str]:
    """Hinweise, wo diese Seite einer anderen Kontextseite des Buchs ähnelt (nur Warnungen, kein Fehler).

    `others`: Kapitel -> Absaetze der anderen Seiten. Gemessen werden gleiche Satzanfaenge und gleiche
    Fuenf-Wort-Folgen; beides trifft Textbausteine, die jede Seite neu verwendet.
    """
    findings: list[str] = []
    mine = _openers(paragraphs)
    shared: dict[str, list[str]] = {}
    for chapter, other in sorted(others.items()):
        for key in mine.keys() & _openers(other).keys():
            shared.setdefault(key, []).append(chapter)
    for key, chapters in sorted(shared.items(), key=lambda item: (-len(item[1]), item[0]))[:3]:
        findings.append(f"Satzanfang „{mine[key]} …“ steht auch in Kapitel {', '.join(chapters[:4])}.")
    grams = _ngrams(paragraphs)
    for chapter, other in sorted(others.items()):
        theirs = _ngrams(other)
        if grams and theirs:
            share = len(grams & theirs) / min(len(grams), len(theirs))
            if share >= SIMILAR_SHARE:
                findings.append(f"Ähnelt Kapitel {chapter}: {round(share * 100)} % gleiche Wortfolgen.")
    return findings


def _first_sentence(text: str, limit: int) -> str:
    sentence = _sentences([text])[:1]
    cut = sentence[0] if sentence else text
    return cut if len(cut) <= limit else cut[: limit - 1].rstrip() + "…"


def covered_line(page: ContextPage) -> str:
    """Eine Zeile fuer das Gedaechtnis im Prompt: gespeichertes Kurzthema, sonst aus den Absaetzen abgeleitet."""
    if page.topic:
        return f"Kapitel {page.chapter}: {page.topic}"
    parts = [_first_sentence(p, 150) for p in page.paragraphs[:2]]
    return f"Kapitel {page.chapter}: " + " / ".join(parts)


def load_other_pages(output_root: Path, style: str, chapter_id: str) -> dict[str, ContextPage]:
    """Alle anderen vorhandenen, nicht abgelehnten Kontextseiten des Buchs (unlesbare werden uebergangen)."""
    pages: dict[str, ContextPage] = {}
    folder = context_dir(output_root, style)
    if not folder.is_dir():
        return pages
    for path in sorted(folder.glob("*.json")):
        if path.stem == chapter_id:
            continue
        try:
            page = load_context(path)
        except ExtrasError:
            continue
        if page is not None and page.status != "rejected" and page.paragraphs:
            pages[path.stem] = page
    return pages


def memory_for(chapter_id: str, others: dict[str, ContextPage]) -> tuple[list[str], list[str]]:
    """(schon behandelt, verbrauchte Satzanfaenge). Behandelt werden nur fruehere Kapitel: spaetere kennt der Leser noch nicht."""
    def number(value: str) -> int:
        match = re.search(r"\d+", value)
        return int(match.group(0)) if match else 0

    earlier = [page for key, page in sorted(others.items()) if number(key) < number(chapter_id)]
    covered = [covered_line(page) for page in earlier][-MAX_COVERED:]
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    starts: set[str] = set()  # Absatzanfaenge sind die Stellen, an denen Textbausteine entstehen
    for page in others.values():
        for key, text in _openers(page.paragraphs).items():
            counts[key] = counts.get(key, 0) + 1
            shown.setdefault(key, text)
        for paragraph in page.paragraphs:
            words = re.findall(r"\w+", paragraph)
            if len(words) > OPENER_WORDS + 1:
                starts.add(" ".join(words[:OPENER_WORDS]).lower())
    wanted = [k for k in counts if counts[k] >= 2 or k in starts]
    top = sorted(wanted, key=lambda k: (-counts[k], k))[:MAX_OPENERS]
    return covered, [shown[k] for k in top]


def build_llm_context(
    *,
    chapter_id: str,
    style: str,
    chapter_text: str,
    text_sha: str,
    model: str | None,
    title: str = "",
    author: str = "",
    client: Any | None = None,
    retries: int = 2,
    covered: list[str] | None = None,
    used_openers: list[str] | None = None,
    others: dict[str, list[str]] | None = None,
) -> ContextPage:
    """Kontextseite per KI; bei Verstoessen gegen den Validator eine Wiederholung mit den Fehlern.

    Bleibt nach dem Retry ein Verstoss, wird der Vorschlag trotzdem gespeichert (mit Warnungen),
    damit der Nutzer ihn von Hand kuerzen oder verlaengern kann; freigegeben wird er nur, wenn er gueltig ist.
    `covered`/`used_openers` sind das Gedaechtnis aus frueheren Seiten; `others` (Kapitel -> Absaetze) dient dem
    Aehnlichkeitscheck, dessen Funde einen Retry ausloesen, aber nie als Fehler gespeichert werden (Anzeige live im Dashboard).
    """
    model_name = model or CONTEXT_MODEL
    if client is None:
        try:
            client = OpenRouterClient.for_structured(model_name)
        except OpenRouterError as exc:
            raise EnrichError(str(exc)) from exc
    usage: dict[str, Any] = {}
    paragraphs: list[str] = []
    errors: list[str] = []  # Verstoesse gegen den Validator (werden gespeichert)
    problems: list[str] = []  # Validator plus Aehnlichkeit (nur fuer den Retry)
    topic = ""
    for attempt in range(retries + 1):
        try:
            raw = client.chat(
                system=_SYSTEM_PROMPT,
                user=_user_prompt(
                    chapter_id=chapter_id, chapter_text=chapter_text, title=title, author=author,
                    errors=problems or None, covered=covered, used_openers=used_openers,
                ),
                temperature=0.4,
                max_tokens=CONTEXT_MAX_OUTPUT_TOKENS,
            )
        except OpenRouterError as exc:
            raise EnrichError(f"Kapitel {chapter_id}: {exc}") from exc
        for key, value in dict(getattr(client, "last_usage", None) or {}).items():
            if isinstance(value, (int, float)):
                usage[key] = usage.get(key, 0) + value
        try:
            paragraphs = _parse_paragraphs(raw)
        except VignetteError as exc:
            errors = [f"Antwort ist kein JSON mit 'paragraphs' ({str(exc)[:120]})"]
            problems = list(errors)
            paragraphs = []
            continue
        topic = _parse_topic(raw)
        errors = validate_context(paragraphs)
        problems = errors + (context_similarity(paragraphs, others) if others else [])
        if not problems:
            break
    if not paragraphs:
        raise EnrichError(f"Kapitel {chapter_id}: {errors[0] if errors else 'keine Antwort'}")
    return ContextPage(
        chapter=chapter_id, style=style, text_sha256=text_sha, source="openrouter", model=model_name,
        paragraphs=paragraphs, usage=usage, warnings=errors, topic=topic,
    )


def _chapter_text(scenes: dict[int, list[str]]) -> str:
    return "\n\n".join("\n\n".join(paragraphs) for _, paragraphs in sorted(scenes.items()))


def enrich_context(
    *,
    repo_root: Path,
    book: dict[str, Any],
    style: str,
    chapters: list[str],
    model: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Kontextseiten-Vorschlaege fuer Kapitel; mit `dry_run` nur Plan und Kostenschaetzung (kein Aufruf).

    Vorhandene Dateien bleiben ohne `overwrite` unberuehrt. Auch mit `overwrite` werden freigegebene
    oder von Hand bearbeitete Seiten nie ersetzt (Aktion `geschuetzt`).
    """
    say = log or (lambda _m: None)
    output_root = book_output_root(repo_root, book)
    rows: list[dict[str, Any]] = []
    written = 0
    estimated_chars = 0
    for chapter_id in chapters:
        scenes = read_scenes(output_root, style, chapter_id)
        if not scenes:
            rows.append({"chapter": chapter_id, "action": "ohne-text"})
            continue
        path = context_path(output_root, style, chapter_id)
        old = load_context(path)
        if old is not None and not overwrite:
            rows.append({"chapter": chapter_id, "action": "cache"})
            continue
        if old is not None and (old.status == "approved" or old.edited):
            rows.append({"chapter": chapter_id, "action": "geschuetzt"})
            continue
        text = _chapter_text(scenes)
        rows.append({"chapter": chapter_id, "action": "openrouter", "chars": len(text)})
        estimated_chars += len(text)
        if dry_run:
            continue
        say(f"Kapitel {chapter_id}: openrouter")
        # Kapitel laufen der Reihe nach; jede frisch gespeicherte Seite gehoert zum Gedaechtnis der naechsten.
        others = load_other_pages(output_root, style, chapter_id)
        covered, used_openers = memory_for(chapter_id, others)
        page = build_llm_context(
            chapter_id=chapter_id, style=style, chapter_text=text, text_sha=_scenes_digest(scenes),
            model=model, title=str(book.get("title") or ""), author=str(book.get("author") or ""), client=client,
            covered=covered, used_openers=used_openers,
            others={key: other.paragraphs for key, other in others.items()},
        )
        save_context(path, page)
        written += 1
        for warning in page.warnings + context_similarity(page.paragraphs, {k: o.paragraphs for k, o in others.items()}):
            say(f"  Hinweis: {warning}")
    llm_rows = [r for r in rows if r["action"] == "openrouter"]
    input_tokens = estimated_chars // CHARS_PER_TOKEN + 1400 * len(llm_rows)  # Anweisung plus Gedaechtnis frueherer Seiten
    output_tokens = 650 * len(llm_rows)
    return {
        "book_id": book.get("id"),
        "style": style,
        "dry_run": dry_run,
        "chapters": rows,
        "written": written,
        "estimated_input_tokens": input_tokens,
        "estimate": build_estimate(
            model=(model or CONTEXT_MODEL) if llm_rows else None,
            calls=len(llm_rows), input_tokens=input_tokens, output_tokens=output_tokens,
        ),
    }


# ---------------------------------------------------------------------------
# Zeit-Zitat: kuratierte Datei
# ---------------------------------------------------------------------------


def mottos_path(output_root: Path) -> Path:
    return output_root / MOTTOS_FILE


@dataclass
class MottoSet:
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)  # Kapitel -> gedruckter Eintrag
    pending: dict[str, dict[str, Any]] = field(default_factory=dict)  # zeittypisch, noch nicht freigegeben
    warnings: list[str] = field(default_factory=list)


def validate_motto(item: Any, *, this_year: int | None = None) -> tuple[dict[str, Any] | None, list[str]]:
    """Ein Eintrag der mottos.yaml. Ohne vollstaendige Angaben (inkl. Gemeinfrei-Beleg) kein Zitat."""
    if not isinstance(item, dict):
        return None, ["Eintrag ist kein Mapping."]
    errors: list[str] = []
    chapter = _clean(item.get("chapter"))
    text = _clean(item.get("text"))
    source = _clean(item.get("source"))
    proof = _clean(item.get("public_domain"))
    year = item.get("year")
    if _clean(item.get("kind")) == MOTTO_KIND_TYPICAL:
        return _validate_typical(item, chapter, text, source)
    if not _CHAPTER_ID.match(chapter):
        errors.append(f"Kapitel {chapter!r} ist ungültig.")
    if not text:
        errors.append("Text fehlt.")
    elif len(text) > MOTTO_MAX_CHARS:
        errors.append(f"Text zu lang ({len(text)} Zeichen, höchstens {MOTTO_MAX_CHARS}).")
    if not source:
        errors.append("Quelle fehlt.")
    limit = this_year or datetime.now(timezone.utc).year
    if isinstance(year, bool) or not isinstance(year, int) or not 1 <= year <= limit:
        errors.append("Jahr fehlt oder ist ungültig.")
    if not proof:
        errors.append("Beleg für Gemeinfreiheit fehlt (Feld public_domain).")
    if errors:
        return None, errors
    return {"chapter": chapter, "text": text, "source": source, "year": year, "public_domain": proof}, []


def _validate_typical(item: dict[str, Any], chapter: str, text: str, source: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Zeittypisches Zitat: darf erfunden sein, braucht aber Text und eine freie Zuschreibung ohne Belegpflicht."""
    errors: list[str] = []
    status = _clean(item.get("status")) or "proposed"
    if not _CHAPTER_ID.match(chapter):
        errors.append(f"Kapitel {chapter!r} ist ungültig.")
    if not text:
        errors.append("Text fehlt.")
    elif len(text) > MOTTO_MAX_CHARS:
        errors.append(f"Text zu lang ({len(text)} Zeichen, höchstens {MOTTO_MAX_CHARS}).")
    if not source:
        errors.append("Zuschreibung fehlt (z. B. „Stimme eines Moskauer Kaufmanns, um 1700“).")
    elif len(source) > MOTTO_MAX_SOURCE:
        errors.append(f"Zuschreibung zu lang ({len(source)} Zeichen, höchstens {MOTTO_MAX_SOURCE}).")
    if _CYRILLIC.search(text) or _CYRILLIC.search(source):
        errors.append("Kyrillische Zeichen sind nicht erlaubt (Zitat muss deutsch sein).")
    if status not in MOTTO_STATUSES:
        errors.append(f"Ungültiger Status: {status!r}.")
    if errors:
        return None, errors
    entry: dict[str, Any] = {
        "chapter": chapter, "text": text, "source": source, "kind": MOTTO_KIND_TYPICAL, "status": status,
    }
    if item.get("edited"):
        entry["edited"] = True
    if _clean(item.get("model")):
        entry["model"] = _clean(item.get("model"))
    return entry, []


def load_mottos(output_root: Path) -> MottoSet:
    """Gueltige Zitate je Kapitel; ungueltige Eintraege werden nicht gedruckt und als Warnung gemeldet."""
    result = MottoSet()
    path = mottos_path(output_root)
    if not path.exists():
        return result
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        result.warnings.append(f"{MOTTOS_FILE} unlesbar ({exc}); keine Zeit-Zitate.")
        return result
    items = data.get("mottos") if isinstance(data, dict) else None
    if not isinstance(items, list):
        result.warnings.append(f"{MOTTOS_FILE}: erwartet wird eine Liste 'mottos'; keine Zeit-Zitate.")
        return result
    for index, item in enumerate(items, start=1):
        entry, errors = validate_motto(item)
        label = f"{MOTTOS_FILE} Eintrag {index}"
        if entry is None:
            result.warnings.append(f"{label}: {' '.join(errors)} Wird nicht gedruckt.")
            continue
        if entry["chapter"] in result.entries or entry["chapter"] in result.pending:
            result.warnings.append(f"{label}: Kapitel {entry['chapter']} hat schon ein Zitat, übersprungen.")
            continue
        if entry.get("kind") == MOTTO_KIND_TYPICAL and entry.get("status") != "approved":
            result.pending[entry["chapter"]] = entry  # Vorschlag oder abgelehnt: wird nicht gedruckt, ist aber kein Fehler
            continue
        result.entries[entry["chapter"]] = entry
    return result


def save_mottos(output_root: Path, entries: list[dict[str, Any]]) -> None:
    """Alle Eintraege pruefen und atomar schreiben; ein ungueltiger Eintrag bricht das Speichern ab."""
    clean: list[dict[str, Any]] = []
    for index, item in enumerate(entries, start=1):
        entry, errors = validate_motto(item)
        if entry is None:
            raise ExtrasError(f"Zitat {index}: {' '.join(errors)}")
        clean.append(entry)
    chapters = [e["chapter"] for e in clean]
    dupes = sorted({c for c in chapters if chapters.count(c) > 1})
    if dupes:
        raise ExtrasError(f"Pro Kapitel ist nur ein Zitat möglich (doppelt: {', '.join(dupes)}).")
    path = mottos_path(output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))  # Handpflege (Zusatzfelder) nicht endgueltig verlieren
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        yaml.safe_dump({"mottos": clean}, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8"
    )
    tmp.replace(path)


# ---------------------------------------------------------------------------
# Zeit-Zitat: KI-Vorschlag (zeittypisch, darf erfunden sein)
# ---------------------------------------------------------------------------

_MOTTO_SYSTEM = (
    "Du bist Lektor einer kommentierten Klassiker-Ausgabe. Zu einem Kapitel schreibst du ein kurzes, "
    "zeittypisches Zitat, das heutigen Lesern die Zeit und Welt des Kapitels erklaert. Das Zitat darf "
    "erfunden sein; es wird als \"zeittypisch, nicht als Quelle belegt\" gekennzeichnet. "
    "Antworte ausschliesslich mit einem JSON-Objekt."
)


def _motto_prompt(*, chapter_id: str, chapter_text: str, title: str, author: str, errors: list[str] | None = None) -> str:
    retry = ""
    if errors:
        retry = "\nDeine letzte Antwort war ungueltig. Behebe:\n" + "\n".join(f"- {e}" for e in errors) + "\n"
    book = f"„{title}“" + (f" von {author}" if author else "")
    return f"""Buch: {book}. Kapitel {chapter_id}.{retry}

Schreibe ein zeittypisches Zitat (Wort einer Zeitgenossin oder eines Zeitgenossen, Sprichwort, Brief- oder Predigtsatz), das die Zeit, Stimmung oder Lebenswelt dieses Kapitels erklaert.

Regeln:
- Deutsch, ein bis zwei Saetze, hoechstens 260 Zeichen. Keine kyrillischen Zeichen.
- Es darf erfunden sein. Schreibe es aber so, wie ein Mensch dieser Zeit und dieses Milieus es gesagt haben koennte.
- Schreibe es keiner realen, namentlich genannten Person zu. Die Zuschreibung ist allgemein: Stand, Ort, ungefaehre Zeit, z. B. "Stimme eines Moskauer Kaufmanns, um 1700" (hoechstens 100 Zeichen).
- Keine Spoiler: der Leser kennt nur dieses Kapitel und die davor.
- Keine Anfuehrungszeichen im Text, keine Markdown-Formatierung.

Antworte mit genau diesem JSON:
{{"text": "Das Zitat", "source": "Zuschreibung"}}

Kapiteltext (Anfang):
{chapter_text[:MOTTO_INPUT_CHARS]}
"""


def build_llm_motto(
    *,
    chapter_id: str,
    chapter_text: str,
    model: str | None,
    title: str = "",
    author: str = "",
    client: Any | None = None,
    retries: int = 1,
) -> dict[str, Any]:
    """Ein zeittypisches Zitat als Eintrag (`status: proposed`); bei Verstoessen eine Wiederholung."""
    model_name = model or CONTEXT_MODEL
    if client is None:
        try:
            client = OpenRouterClient.for_structured(model_name)
        except OpenRouterError as exc:
            raise EnrichError(str(exc)) from exc
    errors: list[str] = []
    for _ in range(retries + 1):
        try:
            raw = client.chat(
                system=_MOTTO_SYSTEM,
                user=_motto_prompt(
                    chapter_id=chapter_id, chapter_text=chapter_text, title=title, author=author, errors=errors or None
                ),
                temperature=0.7,
                max_tokens=MOTTO_MAX_OUTPUT_TOKENS,
            )
        except OpenRouterError as exc:
            raise EnrichError(f"Kapitel {chapter_id}: {exc}") from exc
        try:
            data = _extract_json(raw)
        except VignetteError as exc:
            errors = [f"Antwort ist kein JSON ({str(exc)[:100]})"]
            continue
        if not isinstance(data, dict):
            errors = ["Antwort ist kein JSON-Objekt."]
            continue
        entry, errors = validate_motto({
            "chapter": chapter_id, "text": str(data.get("text") or "").strip("„“\"' "),
            "source": data.get("source"), "kind": MOTTO_KIND_TYPICAL, "status": "proposed", "model": model_name,
        })
        if entry is not None:
            return entry
    raise EnrichError(f"Kapitel {chapter_id}: {errors[0] if errors else 'keine Antwort'}")


def _read_motto_items(output_root: Path) -> list[Any]:
    path = mottos_path(output_root)
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ExtrasError(f"{MOTTOS_FILE} ist unlesbar ({exc}). Erst die Datei reparieren, nicht überschreiben.") from exc
    items = data.get("mottos") if isinstance(data, dict) else None
    if not isinstance(items, list):
        if data:
            raise ExtrasError(f"{MOTTOS_FILE} hat nicht die erwartete Form (Liste 'mottos'). Erst die Datei reparieren.")
        return []
    return items


def _write_motto_items(output_root: Path, items: list[Any]) -> None:
    """Schreibt die Liste unveraendert (auch fremde, evtl. unvollstaendige Eintraege), mit Sicherung."""
    path = mottos_path(output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump({"mottos": items}, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8")
    tmp.replace(path)


def enrich_mottos(
    *,
    repo_root: Path,
    book: dict[str, Any],
    style: str,
    chapters: list[str],
    model: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Zeittypische Zitat-Vorschlaege (je Kapitel einer); mit `dry_run` nur Plan und Kostenschaetzung.

    Vorhandene Eintraege bleiben ohne `overwrite` unberuehrt. Auch mit `overwrite` werden belegte,
    freigegebene und von Hand bearbeitete Eintraege nie ersetzt (Aktion `geschuetzt`).
    """
    say = log or (lambda _m: None)
    output_root = book_output_root(repo_root, book)
    items = _read_motto_items(output_root)
    by_chapter = {
        _clean(item.get("chapter")): index for index, item in enumerate(items) if isinstance(item, dict)
    }
    rows: list[dict[str, Any]] = []
    estimated_chars = 0
    pending: list[tuple[str, str]] = []
    for chapter_id in chapters:
        scenes = read_scenes(output_root, style, chapter_id)
        if not scenes:
            rows.append({"chapter": chapter_id, "action": "ohne-text"})
            continue
        index = by_chapter.get(chapter_id)
        if index is not None and not overwrite:
            rows.append({"chapter": chapter_id, "action": "cache"})
            continue
        if index is not None:
            old = items[index]
            if old.get("kind") != MOTTO_KIND_TYPICAL or old.get("status") == "approved" or old.get("edited"):
                rows.append({"chapter": chapter_id, "action": "geschuetzt"})
                continue
        text = _chapter_text(scenes)[:MOTTO_INPUT_CHARS]
        rows.append({"chapter": chapter_id, "action": "openrouter", "chars": len(text)})
        estimated_chars += len(text)
        pending.append((chapter_id, text))
    written = 0
    if not dry_run:
        for chapter_id, text in pending:
            say(f"Kapitel {chapter_id}: openrouter")
            entry = build_llm_motto(
                chapter_id=chapter_id, chapter_text=text, model=model,
                title=str(book.get("title") or ""), author=str(book.get("author") or ""), client=client,
            )
            # Datei je Kapitel frisch lesen: parallele Handpflege geht nicht verloren, ein Abbruch behaelt die fertigen.
            fresh = _read_motto_items(output_root)
            slot = next(
                (i for i, item in enumerate(fresh) if isinstance(item, dict) and _clean(item.get("chapter")) == chapter_id),
                None,
            )
            if slot is None:
                fresh.append(entry)
            elif fresh[slot].get("kind") == MOTTO_KIND_TYPICAL and fresh[slot].get("status") != "approved" and not fresh[slot].get("edited"):
                fresh[slot] = entry
            else:
                say(f"  Kapitel {chapter_id}: inzwischen belegt oder freigegeben, Vorschlag verworfen.")
                continue
            _write_motto_items(output_root, fresh)
            written += 1
    input_tokens = estimated_chars // CHARS_PER_TOKEN + 450 * len(pending)
    output_tokens = 120 * len(pending)
    return {
        "book_id": book.get("id"),
        "style": style,
        "dry_run": dry_run,
        "chapters": rows,
        "written": written,
        "estimated_input_tokens": input_tokens,
        "estimate": build_estimate(
            model=(model or CONTEXT_MODEL) if pending else None,
            calls=len(pending), input_tokens=input_tokens, output_tokens=output_tokens,
        ),
    }


# ---------------------------------------------------------------------------
# Plan fuer den Export
# ---------------------------------------------------------------------------


def _quote(text: str) -> str:
    return f"„{text}“"


def _motto_source(entry: dict[str, Any]) -> str:
    if entry.get("kind") == MOTTO_KIND_TYPICAL:
        return f"{entry['source']} ({MOTTO_TYPICAL_LABEL})"
    return f"{entry['source']}, {entry['year']}"


@dataclass
class ExtrasPlan:
    context: dict[str, list[str]] = field(default_factory=dict)  # Kapitel -> 3 Absaetze
    mottos: dict[str, dict[str, Any]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    stale_chapters: list[str] = field(default_factory=list)
    heading: str = CONTEXT_HEADING

    def __bool__(self) -> bool:
        return bool(self.context or self.mottos)

    @property
    def has_context(self) -> bool:
        return bool(self.context)

    @property
    def has_mottos(self) -> bool:
        return bool(self.mottos)

    def summary(self) -> dict[str, Any]:
        """Fuer das Export-Manifest."""
        return {
            "context_pages": len(self.context),
            "epigraphs": len(self.mottos),
            "stale_chapters": list(self.stale_chapters),
            "warnings": list(self.warnings),
        }

    def has_opener(self, chapter_id: str) -> bool:
        return chapter_id in self.context or chapter_id in self.mottos

    # --- Markdown (EPUB ueber Pandoc, fenced divs) ---

    def markdown(self, chapter_id: str) -> list[str]:
        lines: list[str] = []
        motto = self.mottos.get(chapter_id)
        if motto:
            lines.extend([
                "::: {.epigraph}", "", md_escape(_quote(motto["text"])), "",
                f"[— {md_escape(_motto_source(motto))}]{{.epigraph-source}}", "", ":::", "",
            ])
        return lines

    def context_markdown(self, chapter_id: str) -> list[str]:
        """Kontextseite am Kapitelende."""
        lines: list[str] = []
        paragraphs = self.context.get(chapter_id)
        if paragraphs:
            lines.extend(["::: {.context-page}", "", f"[{md_escape(self.heading)}]{{.context-title}}", ""])
            for label, text in zip(CONTEXT_LABELS, paragraphs):
                lines.extend([f"**{md_escape(label)}.** {md_escape(text)}", ""])
            lines.extend([":::", ""])
        return lines

    # --- HTML (PDF/Paperback) ---

    def html(self, chapter_id: str) -> list[str]:
        lines: list[str] = []
        motto = self.mottos.get(chapter_id)
        if motto:
            lines.extend([
                '<div class="epigraph">',
                f'<p class="epigraph-text">{html.escape(_quote(motto["text"]))}</p>',
                f'<p class="epigraph-source">— {html.escape(_motto_source(motto))}</p>',
                "</div>",
            ])
        return lines

    def context_html(self, chapter_id: str) -> list[str]:
        """Kontextseite am Kapitelende."""
        lines: list[str] = []
        paragraphs = self.context.get(chapter_id)
        if paragraphs:
            lines.extend(['<aside class="context-page">', f'<p class="context-title">{html.escape(self.heading)}</p>'])
            for label, text in zip(CONTEXT_LABELS, paragraphs):
                lines.append(f"<p><strong>{html.escape(label)}.</strong> {html.escape(text)}</p>")
            lines.append("</aside>")
        return lines

    # --- DOCX ---

    def motto_plain(self, chapter_id: str) -> tuple[str, str] | None:
        motto = self.mottos.get(chapter_id)
        return (_quote(motto["text"]), f"— {_motto_source(motto)}") if motto else None

    def context_plain(self, chapter_id: str) -> list[tuple[str, str]] | None:
        """(Label, Text) je Absatz; None ohne Kontextseite."""
        paragraphs = self.context.get(chapter_id)
        return list(zip(CONTEXT_LABELS, paragraphs)) if paragraphs else None


def extras_css() -> str:
    """Typografie fuer PDF, Taschenbuch und EPUB. Serifenlos und gerahmt: erkennbar nicht Teil des Originals."""
    return """.epigraph { margin: 1.4em auto 1.6em; max-width: 26em; text-align: center; font-style: italic; }
.epigraph p { text-indent: 0; margin: 0; }
.epigraph .epigraph-source, .epigraph-source { display: block; font-style: normal; font-size: 0.85em; margin-top: 0.5em; }
.context-page { margin: 1.6em 0 1.4em; padding: 0.9em 1.2em; border: 0.6pt solid #777; font-family: Arial, Helvetica, sans-serif;
  font-size: 0.82em; line-height: 1.4; text-align: left; break-inside: avoid; page-break-inside: avoid;
  break-before: page; page-break-before: always; }
.context-page p { text-indent: 0; margin: 0 0 0.6em; }
.context-page p:last-child { margin-bottom: 0; }
.context-title { display: block; text-align: center; font-weight: bold; text-transform: uppercase; letter-spacing: 0.08em; font-size: 0.95em;
  margin-bottom: 0.8em; }
"""


def build_extras_plan(
    output_root: Path,
    style: str,
    chapters: list[Any],
    *,
    context: bool,
    epigraph: bool,
    heading: str = CONTEXT_HEADING,
) -> ExtrasPlan:
    """Freigegebene Kontextseiten und gueltige Zitate fuer die Kapitel des Exports.

    Eine Warnung entsteht bei veraltetem Text (Seite bleibt, da freigegeben), bei Seiten, die den
    Validator nicht mehr bestehen (werden nicht gedruckt), und bei ungueltigen Zitat-Eintraegen.
    Der Export bricht dadurch nie ab.
    """
    plan = ExtrasPlan(heading=heading)
    ids = [chapter.chapter_id for chapter in chapters]
    if context:
        for chapter in chapters:
            try:
                page = load_context(context_path(output_root, style, chapter.chapter_id))
            except ExtrasError as exc:
                plan.warnings.append(f"Kapitel {chapter.chapter_id}: {exc} Keine Kontextseite für dieses Kapitel.")
                continue
            if page is None or page.status != "approved":
                continue
            errors = validate_context(page.paragraphs)
            if errors:
                plan.warnings.append(
                    f"Kapitel {chapter.chapter_id}: freigegebene Kontextseite ist ungültig ({errors[0]}) "
                    "und wird nicht gedruckt."
                )
                continue
            paragraphs = {scene.number: scene_paragraphs(scene.text) for scene in chapter.scenes}
            if page.text_sha256 and page.text_sha256 != _scenes_digest(paragraphs):
                plan.stale_chapters.append(chapter.chapter_id)
                plan.warnings.append(
                    f"Kapitel {chapter.chapter_id}: Text seit der Kontextseite geändert; "
                    "bitte prüfen, ob sie noch passt."
                )
            plan.context[chapter.chapter_id] = page.paragraphs
    if epigraph:
        motto_set = load_mottos(output_root)
        plan.warnings.extend(motto_set.warnings)
        for chapter_id, entry in motto_set.entries.items():
            if chapter_id in ids:
                plan.mottos[chapter_id] = entry
    return plan


# ---------------------------------------------------------------------------
# Status (CLI und Dashboard)
# ---------------------------------------------------------------------------


def set_context_status(page: ContextPage, status: str) -> None:
    """Status setzen; Freigabe nur fuer eine gueltige Seite."""
    if status not in CONTEXT_STATUSES:
        raise ExtrasError(f"Ungültiger Status: {status!r}")
    if status == "approved":
        errors = validate_context(page.paragraphs)
        if errors:
            raise ExtrasError(f"Kapitel {page.chapter}: nicht freigebbar. {errors[0]}")
    page.status = status


def check_extras(output_root: Path, style: str, chapters: list[str]) -> list[str]:
    """Probleme fuer `--check`: unlesbare Dateien, ungueltige Seiten, veraltete Seiten, ungueltige Zitate."""
    problems: list[str] = []
    for chapter_id in chapters:
        try:
            page = load_context(context_path(output_root, style, chapter_id))
        except ExtrasError as exc:
            problems.append(str(exc))
            continue
        if page is None:
            continue
        if page.status != "rejected":
            problems.extend(f"Kapitel {chapter_id}: {e}" for e in validate_context(page.paragraphs)[:1])
        scenes = read_scenes(output_root, style, chapter_id)
        if page.text_sha256 and scenes and page.text_sha256 != _scenes_digest(scenes):
            problems.append(f"Kapitel {chapter_id}: Text seit der Kontextseite geändert.")
    problems.extend(load_mottos(output_root).warnings)
    return problems


# ---------------------------------------------------------------------------
# Dashboard: Pruefen, Bearbeiten, Freigeben (mit Datei-Revision wie bei den Noten)
# ---------------------------------------------------------------------------


def _review():
    from lib import edition_review as review  # lazy: vermeidet Kreisimporte beim Import des Exports

    return review


def context_overview(output_root: Path, style: str) -> list[dict[str, Any]]:
    review = _review()
    review._check_style(style)
    from lib.book_analysis import chapter_ids

    rows = []
    all_pages = {**load_other_pages(output_root, style, "")}
    for chapter in chapter_ids(output_root, style):
        row: dict[str, Any] = {"chapter": chapter, "has_file": False}
        try:
            page = load_context(context_path(output_root, style, chapter))
        except ExtrasError as exc:
            rows.append({**row, "problem": str(exc)})
            continue
        if page is not None:
            scenes = read_scenes(output_root, style, chapter)
            row.update({
                "has_file": True,
                "status": page.status,
                "source": page.source,
                "chars": context_length(page.paragraphs),
                "valid": not validate_context(page.paragraphs),
                "stale": bool(page.text_sha256 and scenes and page.text_sha256 != _scenes_digest(scenes)),
                "similar": context_similarity(
                    page.paragraphs, {k: o.paragraphs for k, o in all_pages.items() if k != chapter}
                ),
            })
        rows.append(row)
    return rows


def context_all(output_root: Path, style: str) -> dict[str, Any]:
    """Alle vorhandenen Kontextseiten des Buchs (für die Listenfreigabe)."""
    review = _review()
    review._check_style(style)
    from lib.book_analysis import chapter_ids

    pages = []
    for chapter in chapter_ids(output_root, style):
        try:
            if load_context(context_path(output_root, style, chapter)) is None:
                continue
            pages.append(context_view(output_root, style, chapter))
        except (ExtrasError, review.ReviewError):
            continue
    return {"style": style, "pages": pages}


def context_view(output_root: Path, style: str, chapter: str) -> dict[str, Any]:
    review = _review()
    review._check_chapter(output_root, style, chapter)
    path = context_path(output_root, style, chapter)
    try:
        page = load_context(path)
    except ExtrasError as exc:
        raise review.ReviewError(str(exc)) from exc
    if page is None:
        raise review.ReviewError(f"Für Kapitel {chapter} gibt es noch keine Kontextseite.")
    scenes = read_scenes(output_root, style, chapter)
    first = next((p for _, paragraphs in sorted(scenes.items()) for p in paragraphs), "")
    return {
        "chapter": chapter,
        "style": style,
        "revision": review.file_revision(path),
        "status": page.status,
        "source": page.source,
        "model": page.model,
        "edited": page.edited,
        "stale": bool(page.text_sha256 and scenes and page.text_sha256 != _scenes_digest(scenes)),
        "labels": list(CONTEXT_LABELS),
        "paragraphs": page.paragraphs,
        "chars": context_length(page.paragraphs),
        "min_chars": CONTEXT_MIN_CHARS,
        "max_chars": CONTEXT_MAX_CHARS,
        "errors": validate_context(page.paragraphs),
        "warnings": page.warnings,
        "similar": context_similarity(
            page.paragraphs,
            {k: o.paragraphs for k, o in load_other_pages(output_root, style, chapter).items()},
        ),
        "chapter_start": first[:400],
    }


def update_context_page(
    output_root: Path,
    style: str,
    chapter: str,
    *,
    revision: str,
    paragraphs: list[str] | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Text bearbeiten und/oder Status setzen. Ein Entwurf darf ausserhalb der Laenge gespeichert werden;
    freigegeben (oder freigegeben bleiben) kann nur eine gueltige Seite. Fehler speichern nichts."""
    review = _review()
    review._check_chapter(output_root, style, chapter)
    path = context_path(output_root, style, chapter)
    review._check_revision(path, revision)
    try:
        page = load_context(path)
    except ExtrasError as exc:
        raise review.ReviewError(str(exc)) from exc
    if page is None:
        if paragraphs is None:
            raise review.ReviewError(f"Für Kapitel {chapter} gibt es noch keine Kontextseite.")
        scenes = read_scenes(output_root, style, chapter)
        page = ContextPage(chapter=chapter, style=style, text_sha256=_scenes_digest(scenes), source="manual")
    if paragraphs is not None:
        cleaned = normalize_paragraphs(paragraphs)
        if cleaned != page.paragraphs:
            page.paragraphs = cleaned
            page.edited = True
            page.warnings = []
    try:
        if status is not None:
            set_context_status(page, status)
        elif page.status == "approved":
            set_context_status(page, "approved")  # bearbeitete freigegebene Seite muss gueltig bleiben
    except ExtrasError as exc:
        raise review.ReviewError(str(exc)) from exc
    save_context(path, page)
    return context_view(output_root, style, chapter)


def mottos_view(output_root: Path) -> dict[str, Any]:
    review = _review()
    path = mottos_path(output_root)
    items: list[Any] = []
    warnings: list[str] = []
    if path.exists():
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            raw = data.get("mottos") if isinstance(data, dict) else None
            items = [i for i in raw if isinstance(i, dict)] if isinstance(raw, list) else []
        except (OSError, yaml.YAMLError) as exc:
            warnings.append(f"{MOTTOS_FILE} unlesbar: {exc}")
    loaded = load_mottos(output_root)
    return {
        "revision": review.file_revision(path),
        "entries": items,
        "valid_chapters": sorted(loaded.entries),
        "pending_chapters": sorted(loaded.pending),
        "warnings": warnings + loaded.warnings,
        "max_chars": MOTTO_MAX_CHARS,
        "max_source": MOTTO_MAX_SOURCE,
        "typical_label": MOTTO_TYPICAL_LABEL,
    }


def update_mottos(output_root: Path, *, revision: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    review = _review()
    path = mottos_path(output_root)
    review._check_revision(path, revision)
    if path.exists():
        # Eine kaputte, von Hand gepflegte Datei zeigt die Oberflaeche leer; Speichern wuerde sie ersetzen.
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise review.ReviewError(f"{MOTTOS_FILE} ist unlesbar ({exc}). Erst die Datei reparieren, nicht überschreiben.") from exc
        if not isinstance(data, dict) or (data and not isinstance(data.get("mottos"), list)):
            raise review.ReviewError(f"{MOTTOS_FILE} hat nicht die erwartete Form (Liste 'mottos'). Erst die Datei reparieren.")
    try:
        save_mottos(output_root, entries)
    except ExtrasError as exc:
        raise review.ReviewError(str(exc)) from exc
    return mottos_view(output_root)
