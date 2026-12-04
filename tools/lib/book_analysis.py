"""Buch-Analyse: Figuren, Orte, Begriffe und Beziehungen je Kapitel, im Code zu
einer Buch-Bibel zusammengefuehrt (`work/bible/book_bible.json`).

Muster wie `illustration_vignette`: JSON-Cache je Kapitel mit `text_sha256`,
Provider `auto|none|openrouter`, Heuristik ohne API. Das LLM liefert nur
Kapitel-Extrakte; Zusammenfuehren, Erstauftritt und Dedupe passieren
deterministisch im Code. Originaltext und `work/scenes/` werden nie veraendert.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from lib.atomic_json import write_json_atomic
from lib.illustration_vignette import (
    VignetteError,
    _extract_json,
    count_mentions,
    entry_label,
    paragraphs,
    text_digest,
)
from lib.name_registry import compact_name_lines, load_names
from lib.openrouter_client import OpenRouterClient, OpenRouterError
from lib.output_paths import book_output_root, find_scene_translations
from lib.rf_characters import Action

BIBLE_VERSION = 1
CHAPTER_VERSION = 1
DEFAULT_MODEL = "google/gemini-2.5-flash-lite"
PROVIDERS = ("auto", "none", "openrouter")

MAX_CHARACTERS = 12
MAX_PLACES = 8
MAX_TERMS = 10
MAX_RELATIONS = 10
MAX_EVIDENCE = 3
MAX_ROLE_CHARS = 140
MAX_APPEARANCE_CHARS = 140
MAX_QUOTE_CHARS = 160
MAX_GROUP_CHARS = 40
MAX_BIBLE_EVIDENCE = 5
MAP_MOVEMENT_PLACES = 3
TERM_KINDS = ("unit", "foreign", "archaic", "history", "culture", "other")

STATUSES = ("proposed", "approved", "rejected")
NEW_CHARACTER = "ki-neu"
VISUAL = "ki-visual"


class AnalysisError(RuntimeError):
    """Fehler bei Kapitel-Analyse oder Buch-Bibel."""


def normalize_provider(value: str | None) -> str:
    provider = (value or "auto").strip().lower()
    if provider not in PROVIDERS:
        raise AnalysisError(
            f"Unbekannter Analyse-Provider: {value!r}. Erlaubt: {', '.join(PROVIDERS)}."
        )
    return provider


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: Any, limit: int | None = None) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].rstrip() if limit else text


def _clip(value: Any, limit: int) -> str:
    """Kuerzt an der Wortgrenze mit Auslassungszeichen (kein halbes Wort im Buch)."""
    text = _clean(value)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:–-") + "…"


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip().casefold()


def _slug(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.replace("ß", "ss"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"


# ---------------------------------------------------------------------------
# Datenmodell je Kapitel
# ---------------------------------------------------------------------------


@dataclass
class ChapterAnalysis:
    chapter: str
    style: str
    text_sha256: str
    source: str  # openrouter | heuristic | manual
    model: str | None = None
    characters: list[dict[str, Any]] = field(default_factory=list)
    places: list[dict[str, Any]] = field(default_factory=list)
    terms: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CHAPTER_VERSION,
            "chapter": self.chapter,
            "style": self.style,
            "text_sha256": self.text_sha256,
            "source": self.source,
            "model": self.model,
            "characters": self.characters,
            "places": self.places,
            "terms": self.terms,
            "relations": self.relations,
            "usage": self.usage,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChapterAnalysis":
        return cls(
            chapter=str(data.get("chapter") or ""),
            style=str(data.get("style") or ""),
            text_sha256=str(data.get("text_sha256") or ""),
            source=str(data.get("source") or "manual"),
            model=data.get("model"),
            characters=list(data.get("characters") or []),
            places=list(data.get("places") or []),
            terms=list(data.get("terms") or []),
            relations=list(data.get("relations") or []),
            usage=dict(data.get("usage") or {}),
        )


# ---------------------------------------------------------------------------
# Pruefen der LLM-Antwort
# ---------------------------------------------------------------------------


def _paragraph(paragraph_list: list[str], number: Any) -> str:
    try:
        index = int(number) - 1
    except (TypeError, ValueError):
        return ""
    return paragraph_list[index] if 0 <= index < len(paragraph_list) else ""


def _is_function_label(name: Any, role: Any) -> bool:
    """True, wenn der "Name" nur ein Berufswort ist ("Arbeiter" / "Arbeiter in der Werkstatt")."""
    words = re.findall(r"\w+", _clean(role))
    return bool(words) and _norm(_clean(name)) == words[0].casefold()


def _parse_evidence(value: Any, paragraph_list: list[str]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        quote = _clean(item.get("quote"), MAX_QUOTE_CHARS)
        paragraph = _paragraph(paragraph_list, item.get("paragraph"))
        # Nur woertliche Belege: kein Raten, wenn die Stelle nicht passt.
        if quote and paragraph and quote in re.sub(r"\s+", " ", paragraph):
            result.append({"paragraph": int(item["paragraph"]), "quote": quote})
        if len(result) >= MAX_EVIDENCE:
            break
    return result


def parse_chapter_payload(
    data: Any,
    *,
    paragraph_list: list[str],
    chapter_id: str,
    style: str,
    source: str,
    model: str | None,
    text_sha: str,
) -> ChapterAnalysis:
    if not isinstance(data, dict):
        raise AnalysisError("Analyse-Antwort ist kein JSON-Objekt.")

    characters: list[dict[str, Any]] = []
    for item in data.get("characters") or []:
        if not isinstance(item, dict) or not _clean(item.get("name")):
            continue
        evidence = _parse_evidence(item.get("evidence"), paragraph_list)
        if _is_function_label(item["name"], item.get("role_at_intro")):
            continue
        aliases = [
            _clean(alias, 60)
            for alias in (item.get("aliases") or [])
            if _clean(alias)
        ]
        characters.append(
            {
                "name": _clean(item["name"], 80),
                "aliases": aliases[:6],
                "group": _clean(item.get("group"), MAX_GROUP_CHARS),
                "role_at_intro": _clip(item.get("role_at_intro"), MAX_ROLE_CHARS),
                "appearance": _clip(item.get("appearance"), MAX_APPEARANCE_CHARS) if evidence else "",
                "evidence": evidence,
            }
        )
        if len(characters) >= MAX_CHARACTERS:
            break

    known = {}
    for char in characters:
        for name in [char["name"], *char["aliases"]]:
            known.setdefault(_norm(name), char["name"])

    places: list[dict[str, Any]] = []
    for item in data.get("places") or []:
        if isinstance(item, dict) and _clean(item.get("name")):
            places.append({"name": _clean(item["name"], 80), "movement": bool(item.get("movement"))})
        if len(places) >= MAX_PLACES:
            break

    terms: list[dict[str, Any]] = []
    for item in data.get("terms") or []:
        if not isinstance(item, dict):
            continue
        term = _clean(item.get("term"), 60)
        paragraph = _paragraph(paragraph_list, item.get("paragraph"))
        if not term or term.casefold() not in paragraph.casefold():
            continue
        kind = _clean(item.get("kind")).lower()
        terms.append(
            {
                "term": term,
                "kind": kind if kind in TERM_KINDS else "other",
                "paragraph": int(item["paragraph"]),
            }
        )
        if len(terms) >= MAX_TERMS:
            break

    relations: list[dict[str, Any]] = []
    for item in data.get("relations") or []:
        if not isinstance(item, dict):
            continue
        start = known.get(_norm(_clean(item.get("from"))))
        end = known.get(_norm(_clean(item.get("to"))))
        rel_type = _clean(item.get("type"), 40)
        if start and end and start != end and rel_type:
            relations.append({"from": start, "to": end, "type": rel_type})
        if len(relations) >= MAX_RELATIONS:
            break

    return ChapterAnalysis(
        chapter=chapter_id,
        style=style,
        text_sha256=text_sha,
        source=source,
        model=model,
        characters=characters,
        places=places,
        terms=terms,
        relations=relations,
    )


# ---------------------------------------------------------------------------
# Heuristik ohne API
# ---------------------------------------------------------------------------


def _entry_candidates(entry: dict[str, Any]) -> list[str]:
    values = [entry.get("target"), entry.get("source"), *(entry.get("aliases") or [])]
    seen: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def _entry_type(entry: dict[str, Any]) -> str:
    return str(entry.get("type") or "person").strip().lower()


def _mention_stats(paragraph_list: list[str], entry: dict[str, Any]) -> tuple[int, int]:
    """(Treffer, erster Absatz 1-basiert; 0 = nie)."""
    total, first = 0, 0
    for number, paragraph in enumerate(paragraph_list, start=1):
        hits = max((count_mentions(paragraph, name) for name in _entry_candidates(entry)), default=0)
        if hits:
            total += hits
            first = first or number
    return total, first


def build_heuristic_chapter(
    *,
    paragraph_list: list[str],
    entries: Iterable[dict[str, Any]] | None,
    chapter_id: str,
    style: str,
    text_sha: str,
) -> ChapterAnalysis:
    characters: list[dict[str, Any]] = []
    places: list[dict[str, Any]] = []
    terms: list[dict[str, Any]] = []
    for entry in entries or []:
        kind = _entry_type(entry)
        total, first = _mention_stats(paragraph_list, entry)
        if not total:
            continue
        label = entry_label(entry)
        if kind == "person":
            aliases = [a for a in _entry_candidates(entry) if a != label]
            characters.append(
                {
                    "name": label,
                    "aliases": aliases,
                    "group": "",
                    "role_at_intro": "",
                    "appearance": "",
                    "evidence": [],
                    "mentions": total,
                    "first_paragraph": first,
                }
            )
        elif kind == "place":
            places.append({"name": label, "movement": False, "mentions": total})
        elif kind == "term":
            terms.append({"term": label, "kind": "other", "paragraph": first, "mentions": total})
    return ChapterAnalysis(
        chapter=chapter_id,
        style=style,
        text_sha256=text_sha,
        source="heuristic",
        characters=characters,
        places=places,
        terms=terms,
    )


# ---------------------------------------------------------------------------
# LLM-Extraktion
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "Du bist Lektor und Registerbearbeiter für Romane. Aus einem Kapitel "
    "ziehst du Figuren, Orte, erklärungsbedürftige Begriffe und Beziehungen. "
    "Du erfindest nichts: Alles muss im Kapiteltext stehen. Antworte "
    "ausschließlich mit einem JSON-Objekt."
)


def _user_prompt(
    *,
    chapter_id: str,
    paragraph_list: list[str],
    entries: list[dict[str, Any]],
    error: str | None = None,
) -> str:
    numbered = "\n".join(f"[{n}] {p}" for n, p in enumerate(paragraph_list, start=1))
    glossary = "\n".join(compact_name_lines(entries, limit=120)) or "- (keine)"
    retry = f"\nDeine letzte Antwort war unbrauchbar ({error}). Antworte nur mit dem JSON.\n" if error else ""
    return f"""Kapitel {chapter_id}.{retry}

Regeln:
1. "characters": höchstens {MAX_CHARACTERS}, nur Personen und personenhafte Wesen mit Eigennamen, die in der Handlung auftreten oder handeln. Keine Funktionsbezeichnungen wie Arbeiter, Soldat, Junge, Marsianer, Wirt: wer keinen Namen trägt, gehört nicht hinein. Keine Tiere, Gestirne, Monde, Gegenstände oder Götter-/Sagenfiguren, die nur in erzählten Sagen, Legenden, Liedern oder Geschichtsabrissen vorkommen. "name" in der Schreibweise des Glossars. "aliases": im Text vorkommende Kurz- oder Kosenamen.
2. "role_at_intro": eine kurze Nominalphrase ohne ganzen Satz (höchstens {MAX_ROLE_CHARS} Zeichen, besser unter 90), z. B. "Ingenieur und Erfinder des Raumschiffs" oder "Rotarmist und Kriegsveteran", mit dem, was der Leser in DIESEM Kapitel über die Figur weiß. Keine Spoiler, nichts Späteres.
3. "appearance" nur, wenn der Text das Aussehen beschreibt (höchstens {MAX_APPEARANCE_CHARS} Zeichen), und dann "evidence" mit "paragraph" (Absatznummer) und "quote" (WÖRTLICHES Zitat aus genau diesem Absatz, höchstens {MAX_QUOTE_CHARS} Zeichen). Ohne Beleg kein Aussehen.
4. "group": kurze Gruppenbezeichnung (z. B. Familie, Mannschaft, Hof) oder "".
5. "places": höchstens {MAX_PLACES}; nur benannte Orte (keine Orte wie Zimmer oder Park ohne Namen, keine Orte unter "terms"); "movement" true, wenn die Figuren dorthin reisen oder der Ort die Handlung bewegt.
6. "terms": höchstens {MAX_TERMS}; nur Begriffe, die ein heutiger Leser nicht kennt (alte Maße, Fremdwörter, historische Begriffe, zeitgebundene Gegenstände). Keine Orte, keine Personennamen, keine allgemein bekannten Wörter. "term" steht wörtlich im Absatz; "kind" eines von {", ".join(TERM_KINDS)}; "paragraph" die Absatznummer.
7. "relations": höchstens {MAX_RELATIONS}; nur dauerhafte, für die Handlung tragende Beziehungen (Familie, Liebe, Dienst, Feindschaft), keine Gesprächssituationen und kein bloßes "kennt". Jede Beziehung einmal, in einer Richtung. "from" und "to" sind Namen aus "characters"; "type" ein bis zwei Wörter (z. B. liebt, dient, Bruder von).

Antworte mit genau diesem JSON:
{{"characters": [{{"name": "...", "aliases": [], "group": "", "role_at_intro": "...", "appearance": "", "evidence": [{{"paragraph": 1, "quote": "..."}}]}}], "places": [{{"name": "...", "movement": false}}], "terms": [{{"term": "...", "kind": "unit", "paragraph": 1}}], "relations": [{{"from": "...", "to": "...", "type": "..."}}]}}

Glossar (Schreibweisen):
{glossary}

Kapiteltext (Absätze nummeriert):
{numbered}
"""


def build_llm_chapter(
    *,
    paragraph_list: list[str],
    entries: Iterable[dict[str, Any]] | None,
    chapter_id: str,
    style: str,
    text_sha: str,
    model: str | None = None,
    client: Any | None = None,
    retries: int = 1,
) -> ChapterAnalysis:
    model_name = model or DEFAULT_MODEL
    if client is None:
        try:
            client = OpenRouterClient.for_structured(model_name)
        except OpenRouterError as exc:
            raise AnalysisError(str(exc)) from exc
    entry_list = list(entries or [])
    error: str | None = None
    usage: dict[str, Any] = {}
    for _attempt in range(retries + 1):
        try:
            raw = client.chat(
                system=_SYSTEM_PROMPT,
                user=_user_prompt(
                    chapter_id=chapter_id,
                    paragraph_list=paragraph_list,
                    entries=entry_list,
                    error=error,
                ),
                temperature=0.2,
                max_tokens=3000,
            )
        except OpenRouterError as exc:
            raise AnalysisError(f"Analyse Kapitel {chapter_id} fehlgeschlagen: {exc}") from exc
        usage = dict(getattr(client, "last_usage", None) or {})
        try:
            data = _extract_json(raw)
        except VignetteError as exc:
            error = str(exc)[:200]
            continue
        result = parse_chapter_payload(
            data,
            paragraph_list=paragraph_list,
            chapter_id=chapter_id,
            style=style,
            source="openrouter",
            model=model_name,
            text_sha=text_sha,
        )
        result.usage = usage
        return result
    raise AnalysisError(f"Kapitel {chapter_id}: LLM-Antwort ohne gültiges JSON ({error}).")


# ---------------------------------------------------------------------------
# Zusammenfuehren (deterministisch)
# ---------------------------------------------------------------------------


def _alias_index(entries: Iterable[dict[str, Any]] | None, kinds: tuple[str, ...]) -> dict[str, str]:
    index: dict[str, str] = {}
    for entry in entries or []:
        if _entry_type(entry) not in kinds:
            continue
        label = entry_label(entry)
        for name in [label, *_entry_candidates(entry)]:
            index.setdefault(_norm(name), label)
    return index


def merge_bible(
    *,
    book_id: str,
    style: str,
    analyses: dict[str, ChapterAnalysis],
    entries: Iterable[dict[str, Any]] | None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry_list = list(entries or [])
    earlier = {c.get("id"): c for c in (previous or {}).get("characters") or []}
    person_index = _alias_index(entry_list, ("person",))
    place_index = _alias_index(entry_list, ("place",))

    def indexed_person(name: str, aliases: list[str]) -> str | None:
        for candidate in [name, *aliases]:
            hit = person_index.get(_norm(candidate))
            if hit:
                return hit
        return None

    # Vollnamen (mehrere Woerter) des ganzen Buchs: ein einzelner Name, der in
    # genau einem davon als Wort vorkommt, ist dieselbe Figur ("Skyles").
    full_names: dict[str, str] = {}
    for analysis in analyses.values():
        for item in analysis.characters:
            label = indexed_person(item["name"], list(item.get("aliases") or [])) or item["name"]
            if " " in label.strip():
                full_names.setdefault(_norm(label), label)

    # Ein Alias, der genau dem Namen einer anderen Figur entspricht, macht beide
    # zu einer ("Icha" mit Alias "Ichoschka" und eigener Eintrag "Ichoschka").
    primary = {_norm(label) for label in full_names.values()}
    primary.update(_norm(item["name"]) for a in analyses.values() for item in a.characters)
    alias_target: dict[str, str] = {}
    for chapter_id in sorted(analyses):
        for item in analyses[chapter_id].characters:
            label = indexed_person(item["name"], list(item.get("aliases") or [])) or item["name"]
            if _norm(label) in alias_target:
                continue
            for alias in item.get("aliases") or []:
                key = _norm(alias)
                if key in primary and key != _norm(label) and key not in alias_target:
                    alias_target[key] = label

    def resolve_person(name: str, aliases: list[str]) -> str:
        hit = indexed_person(name, aliases)
        if hit:
            return hit
        if _norm(name) in alias_target:
            return alias_target[_norm(name)]
        if " " not in name.strip():
            matches = [
                full
                for full in full_names.values()
                if _norm(name) in _norm(full).split()
            ]
            if len(matches) == 1:
                return matches[0]
        return name

    characters: dict[str, dict[str, Any]] = {}
    places: dict[str, dict[str, Any]] = {}
    terms: dict[str, dict[str, Any]] = {}
    relations: dict[tuple[str, ...], dict[str, Any]] = {}
    chapters: dict[str, Any] = {}
    name_to_label: dict[str, str] = {}

    for chapter_id in sorted(analyses):
        analysis = analyses[chapter_id]
        chapters[chapter_id] = {
            "text_sha256": analysis.text_sha256,
            "source": analysis.source,
            "model": analysis.model,
        }
        for item in analysis.characters:
            if _is_function_label(item["name"], item.get("role_at_intro")):
                continue  # auch fuer aeltere Caches ohne diesen Filter
            label = resolve_person(item["name"], list(item.get("aliases") or []))
            for alias in [item["name"], *(item.get("aliases") or [])]:
                name_to_label.setdefault(_norm(alias), label)
            record = characters.get(_norm(label))
            if record is None:
                record = {
                    "id": _slug(label),
                    "name": label,
                    "aliases": [],
                    "group": "",
                    "first_chapter": chapter_id,
                    "role_at_intro": "",
                    "appearance": "",
                    "appearance_evidence": [],
                    "status": "proposed",
                }
                characters[_norm(label)] = record
            for alias in [item["name"], *(item.get("aliases") or [])]:
                if alias != label and alias not in record["aliases"]:
                    record["aliases"].append(alias)
            # Stand der Einfuehrung: das erste nicht leere Kapitel gewinnt.
            if not record["role_at_intro"] and item.get("role_at_intro"):
                record["role_at_intro"] = item["role_at_intro"]
            if not record["group"] and item.get("group"):
                record["group"] = item["group"]
            if item.get("evidence") and len(record["appearance_evidence"]) < MAX_BIBLE_EVIDENCE:
                if not record["appearance"] and item.get("appearance"):
                    record["appearance"] = item["appearance"]
                for evidence in item["evidence"]:
                    if len(record["appearance_evidence"]) < MAX_BIBLE_EVIDENCE:
                        record["appearance_evidence"].append({"chapter": chapter_id, **evidence})
        for item in analysis.places:
            label = place_index.get(_norm(item["name"]), item["name"])
            record = places.setdefault(
                _norm(label),
                {"id": _slug(label), "name": label, "first_chapter": chapter_id, "movement": False},
            )
            record["movement"] = bool(record["movement"] or item.get("movement"))
        for item in analysis.terms:
            key = _norm(item["term"])
            if key not in terms:
                terms[key] = {
                    "id": _slug(item["term"]),
                    "term": item["term"],
                    "first_chapter": chapter_id,
                    "first_paragraph": item.get("paragraph"),
                    "kind": item.get("kind", "other"),
                }
        for item in analysis.relations:
            start = name_to_label.get(_norm(item["from"]), item["from"])
            end = name_to_label.get(_norm(item["to"]), item["to"])
            start_id = characters.get(_norm(start), {}).get("id") or _slug(start)
            end_id = characters.get(_norm(end), {}).get("id") or _slug(end)
            # Gegenkanten gleicher Art ("A kennt B", "B kennt A") sind eine Kante.
            key = (*sorted((start_id, end_id)), _norm(item["type"]))
            relations.setdefault(
                key,
                {"from": start_id, "to": end_id, "type": item["type"], "chapter": chapter_id},
            )

    # Freigaben aus der alten Bibel uebernehmen: Ablehnung bleibt, eine Freigabe
    # gilt nur, solange sich die Rolle nicht geaendert hat.
    for record in characters.values():
        old = earlier.get(record["id"])
        if not old:
            continue
        if old.get("status") == "rejected":
            record["status"] = "rejected"
        elif old.get("status") == "approved" and old.get("role_at_intro") == record["role_at_intro"]:
            record["status"] = "approved"
        # Von Hand gesetzt (Dashboard): bleibt bei jeder neuen Analyse erhalten.
        if old.get("main"):
            record["main"] = True
        if str(old.get("cast_text") or "").strip():
            record["cast_text"] = old["cast_text"]

    # Figuren, die in der neuen Analyse unter anderer ID auftauchen oder fehlen, verlieren ihre
    # Handpflege nicht: erst ueber Name oder Alias zuordnen, sonst als verwaist behalten.
    by_name: dict[str, dict[str, Any]] = {}
    for record in characters.values():
        for label in [record["name"], *record["aliases"]]:
            by_name.setdefault(_norm(label), record)
    new_ids = {record["id"] for record in characters.values()}
    orphans: list[dict[str, Any]] = []
    for old_id, old in earlier.items():
        if old_id in new_ids or not isinstance(old, dict):
            continue
        cared_for = old.get("status") in {"approved", "rejected"} or old.get("main") or str(old.get("cast_text") or "").strip()
        if not cared_for:
            continue
        labels = [str(old.get("name") or ""), *[str(a) for a in old.get("aliases") or []]]
        target = next((by_name[_norm(label)] for label in labels if label and _norm(label) in by_name), None)
        if target is not None:
            if old.get("status") == "rejected":
                target["status"] = "rejected"
            elif old.get("status") == "approved" and old.get("role_at_intro") == target["role_at_intro"]:
                target["status"] = "approved"
            if old.get("main"):
                target["main"] = True
            if str(old.get("cast_text") or "").strip():
                target["cast_text"] = old["cast_text"]
        elif old_id:
            orphans.append({**old, "orphaned": True})

    # Orte und Figuren sind keine erklaerungsbeduerftigen Begriffe.
    taken = set(characters) | set(places)
    for record in characters.values():
        taken.update(_norm(alias) for alias in record["aliases"])
    terms = {key: term for key, term in terms.items() if key not in taken}

    sort_key: Callable[[dict[str, Any]], tuple[str, str]] = lambda r: (r["first_chapter"], r["name" if "name" in r else "term"])  # noqa: E731
    place_list = sorted(places.values(), key=sort_key)
    return {
        "version": BIBLE_VERSION,
        "book_id": book_id,
        "style": style,
        "generated_at": _now(),
        "chapters": chapters,
        "characters": sorted([*characters.values(), *orphans], key=sort_key),
        "places": place_list,
        "terms": sorted(terms.values(), key=sort_key),
        "relations": sorted(relations.values(), key=lambda r: (r["chapter"], r["from"], r["to"], r["type"])),
        "map_recommended": sum(1 for p in place_list if p["movement"]) >= MAP_MOVEMENT_PLACES,
    }


# ---------------------------------------------------------------------------
# Abgleich mit names.yaml (Plan zeigen, dann anwenden)
# ---------------------------------------------------------------------------


def plan_names_sync(
    entries: list[dict[str, Any]],
    bible: dict[str, Any],
    *,
    same_language: bool,
) -> list[Action]:
    """Plan fuer names.yaml aus der Bibel. Aendert nichts.

    Neue Figuren kommen als `draft`. Ein `visual` wird nur gefuellt, wenn es
    leer ist und ein Textbeleg vorliegt; Vorhandenes bleibt unberuehrt.
    """
    index: dict[str, int] = {}
    for position, entry in enumerate(entries):
        if _entry_type(entry) != "person":
            continue
        for name in [entry_label(entry), *_entry_candidates(entry)]:
            index.setdefault(_norm(name), position)
    actions: list[Action] = []
    for char in bible.get("characters") or []:
        if char.get("status") == "rejected":
            continue
        names = [char["name"], *(char.get("aliases") or [])]
        position = next((index[_norm(n)] for n in names if _norm(n) in index), None)
        if position is None:
            fields: dict[str, Any] = {
                "source": char["name"],
                "target": char["name"] if same_language else "",
                "aliases": list(char.get("aliases") or []),
                "type": "person",
                "status": "draft",
            }
            if char.get("role_at_intro"):
                fields["note"] = f"Buch-Analyse: {char['role_at_intro']}"
            if char.get("appearance"):
                fields["visual"] = char["appearance"]
            actions.append(Action(NEW_CHARACTER, char["id"], char["name"], "neuer Eintrag (draft), erstes Auftreten Kapitel " + str(char.get("first_chapter")), None, fields))
            continue
        if char.get("appearance") and char.get("appearance_evidence") and not _clean(entries[position].get("visual")):
            quote = char["appearance_evidence"][0]
            detail = f"visual aus Kapitel {quote['chapter']} Absatz {quote['paragraph']}: \"{quote['quote']}\""
            actions.append(Action(VISUAL, char["id"], char["name"], detail, position, {"visual": char["appearance"]}))
    return actions


def set_character_status(
    bible: dict[str, Any],
    ids: list[str] | None,
    status: str,
    *,
    all_proposed: bool = False,
) -> list[str]:
    """Setzt den Status von Figuren (nach id); gibt die geaenderten ids zurueck."""
    if status not in STATUSES:
        raise AnalysisError(f"Unbekannter Status: {status!r}")
    characters = {c["id"]: c for c in bible.get("characters") or []}
    unknown = [i for i in ids or [] if i not in characters]
    if unknown:
        raise AnalysisError("Unbekannte Figuren-IDs: " + ", ".join(unknown))
    targets = list(ids or [])
    if all_proposed:
        targets += [cid for cid, c in characters.items() if c.get("status", "proposed") == "proposed"]
    changed: list[str] = []
    for cid in dict.fromkeys(targets):
        if characters[cid].get("status") != status:
            characters[cid]["status"] = status
            changed.append(cid)
    return changed


def apply_names_sync(entries: list[dict[str, Any]], actions: list[Action]) -> list[dict[str, Any]]:
    """Wendet einen Plan aus `plan_names_sync` auf eine Kopie der Eintraege an."""
    result = [dict(entry) for entry in entries]
    for action in actions:
        if action.kind == NEW_CHARACTER:
            result.append(dict(action.fields))
        elif action.kind == VISUAL and action.entry_index is not None:
            # Nie ein vorhandenes visual ueberschreiben, auch nicht bei veraltetem Plan.
            if not _clean(result[action.entry_index].get("visual")):
                result[action.entry_index]["visual"] = action.fields["visual"]
    return result


# ---------------------------------------------------------------------------
# Ablage und Lauf
# ---------------------------------------------------------------------------


def bible_dir(output_root: Path) -> Path:
    return output_root / "bible"


def bible_path(output_root: Path) -> Path:
    return bible_dir(output_root) / "book_bible.json"


def chapter_analysis_path(output_root: Path, chapter_id: str) -> Path:
    return bible_dir(output_root) / "chapters" / f"{chapter_id}.json"


def chapter_ids(output_root: Path, style: str) -> list[str]:
    root = output_root / "scenes" / "de" / style
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and any(p.glob("scene-*.md")))


def chapter_paragraphs(output_root: Path, style: str, chapter_id: str) -> list[str]:
    texts = []
    for _number, path in sorted(find_scene_translations(output_root, chapter_id, style).items()):
        texts.append(path.read_text(encoding="utf-8"))
    return paragraphs("\n\n".join(texts))


def _paragraphs_digest(paragraph_list: list[str]) -> str:
    return text_digest("\n\n".join(paragraph_list))


def _load_cached(path: Path) -> ChapterAnalysis | None:
    """None nur, wenn die Datei fehlt; eine unlesbare Datei bricht ab, statt still neu (und kostenpflichtig) zu analysieren."""
    if not path.exists():
        return None
    try:
        return ChapterAnalysis.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        raise AnalysisError(f"Kapitel-Analyse unlesbar ({path.name}): {exc}. Datei prüfen oder löschen.") from exc


_write_json = write_json_atomic


def _requested_source(provider: str) -> str | None:
    return {"openrouter": "openrouter", "none": "heuristic"}.get(provider)


def analyze_book(
    *,
    repo_root: Path,
    book: dict[str, Any],
    style: str,
    chapters: list[str] | None = None,
    provider: str = "auto",
    model: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Analysiert Kapitel (mit Cache), fuehrt die Bibel zusammen, schreibt sie.

    Bei `dry_run` wird weder geschrieben noch ein API-Aufruf gemacht; der
    Bericht nennt je Kapitel die geplante Aktion und die Textmenge.
    """
    provider = normalize_provider(provider)
    say = log or (lambda _msg: None)
    output_root = book_output_root(repo_root, book)
    names_file = book.get("names_file")
    entries = list(load_names(repo_root / str(names_file)) or []) if names_file else []
    wanted = chapters or chapter_ids(output_root, style)
    requested = _requested_source(provider)

    rows: list[dict[str, Any]] = []
    analyses: dict[str, ChapterAnalysis] = {}
    stale: list[str] = []
    written = 0
    estimated_chars = 0

    for chapter_id in wanted:
        paragraph_list = chapter_paragraphs(output_root, style, chapter_id)
        if not paragraph_list:
            rows.append({"chapter": chapter_id, "action": "ohne-text"})
            continue
        digest = _paragraphs_digest(paragraph_list)
        chars = sum(len(p) for p in paragraph_list)
        path = chapter_analysis_path(output_root, chapter_id)
        cached = _load_cached(path)
        # Eine vorhandene Analyse bleibt immer erhalten. Ersetzt wird sie nur durch eine
        # bessere (Heuristik -> KI) oder mit --overwrite; nie still durch die Heuristik.
        usable = cached is not None and not (requested == "openrouter" and cached.source != "openrouter")
        if usable and cached.text_sha256 != digest:
            stale.append(chapter_id)
        if usable and not overwrite:
            analyses[chapter_id] = cached
            rows.append({"chapter": chapter_id, "action": "cache", "chars": chars})
            continue
        action = "openrouter" if provider == "openrouter" else "heuristic"
        rows.append({"chapter": chapter_id, "action": action, "chars": chars})
        if action == "openrouter":
            estimated_chars += chars
        if dry_run:
            continue
        say(f"Kapitel {chapter_id}: {action}")
        if action == "openrouter":
            analysis = build_llm_chapter(
                paragraph_list=paragraph_list,
                entries=entries,
                chapter_id=chapter_id,
                style=style,
                text_sha=digest,
                model=model,
                client=client,
            )
        else:
            analysis = build_heuristic_chapter(
                paragraph_list=paragraph_list,
                entries=entries,
                chapter_id=chapter_id,
                style=style,
                text_sha=digest,
            )
        _write_json(path, analysis.to_dict())
        analyses[chapter_id] = analysis
        written += 1

    report: dict[str, Any] = {
        "book_id": book.get("id"),
        "style": style,
        "provider": provider,
        "dry_run": dry_run,
        "chapters": rows,
        "stale": stale,
        "written": written,
        # grobe Schaetzung: ca. 4 Zeichen je Token, plus Prompt-Rahmen und Glossar
        "estimated_input_tokens": estimated_chars // 4 + 600 * sum(1 for r in rows if r["action"] == "openrouter"),
    }
    if dry_run:
        return report
    if analyses:
        # Die Bibel entsteht immer aus allen vorhandenen Kapitel-Analysen: eine Teil-Analyse
        # (--chapter, --from/--to) darf weder Figuren noch Freigaben der uebrigen Kapitel verlieren.
        for other in chapter_ids(output_root, style):
            if other not in analyses:
                cached_other = _load_cached(chapter_analysis_path(output_root, other))
                if cached_other is not None:
                    analyses[other] = cached_other
        previous = None
        if bible_path(output_root).exists():
            try:
                previous = json.loads(bible_path(output_root).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise AnalysisError(
                    f"Buch-Bibel unlesbar ({bible_path(output_root).name}): {exc}. "
                    "Nicht überschrieben, damit keine Freigaben verloren gehen."
                ) from exc
        bible = merge_bible(
            book_id=str(book.get("id")), style=style, analyses=analyses, entries=entries, previous=previous
        )
        _write_json(bible_path(output_root), bible)
        report["bible"] = str(bible_path(output_root))
    return report


def load_bible(output_root: Path) -> dict[str, Any]:
    path = bible_path(output_root)
    if not path.exists():
        raise AnalysisError(f"Keine Buch-Bibel gefunden ({path}). Zuerst analyze_book.py ausführen.")
    return json.loads(path.read_text(encoding="utf-8"))
