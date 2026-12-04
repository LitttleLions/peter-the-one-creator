"""Figurenkarten (Editions-Modul `character_cards`).

Je Hauptfigur (Bibel-Feld `main: true`, Status `approved`) eine Karte mit
Name, Kurzname, Rollensatz, erstem Auftritt und wenigen Beziehungen. Quelle
ist die Buch-Bibel (`work/bible/book_bible.json`); es gibt keinen KI-Aufruf.

Spoilerschutz: Beziehungen erscheinen nur, wenn sie spaetestens im Kapitel
des ersten Auftritts der Figur bekannt waren und die andere Figur freigegeben
ist. Der Text der Szenen wird nie veraendert.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_HEADING = "Figurenkarten"
ANCHOR = "figurenkarten"
MAX_RELATIONS = 4
ABSTRACT_SUFFIXES = ("schaft", "keit", "heit", "ung")


@dataclass
class FigureCard:
    name: str
    aliases: list[str]
    role: str
    first_chapter: int | None
    relations: list[str] = field(default_factory=list)


@dataclass
class CardSet:
    cards: list[FigureCard] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _chapter_number(value: Any) -> int | None:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group(0)) if match else None


def relation_sentence(from_name: str, rel_type: str, to_name: str) -> str:
    """Kurzer deutscher Satz zu einer Kante; Kantentypen sind frei formuliert."""
    kind = _clean(rel_type)
    if not kind:
        return f"{from_name} und {to_name}"
    if kind[0].islower():
        # Verb ("dient", "liebt") direkt, Wendung ("verheiratet mit") mit "ist".
        return f"{from_name} {kind} {to_name}" if " " not in kind else f"{from_name} ist {kind} {to_name}"
    if kind.lower().endswith(ABSTRACT_SUFFIXES):
        return f"{from_name} und {to_name}: {kind}"
    if kind.endswith((" von", " mit", " zu")):
        return f"{from_name} ist {kind} {to_name}"
    return f"{from_name} ist {kind} von {to_name}"


def build_cards(bible: dict[str, Any] | None) -> CardSet:
    result = CardSet()
    if not bible:
        return result
    approved = {
        str(c.get("id")): c
        for c in bible.get("characters") or []
        if (c.get("status") or "proposed") == "approved" and _clean(c.get("name"))
    }
    relations = bible.get("relations") or []
    without_role: list[str] = []
    for char in approved.values():
        if not char.get("main"):
            continue
        name = _clean(char.get("name"))
        role = _clean(char.get("cast_text")) or _clean(char.get("role_at_intro"))
        if not role:
            without_role.append(name)
            continue
        first = _chapter_number(char.get("first_chapter"))
        sentences: list[str] = []
        for rel in relations:
            if str(rel.get("from")) != str(char.get("id")) and str(rel.get("to")) != str(char.get("id")):
                continue
            known = _chapter_number(rel.get("chapter"))
            if first is not None and known is not None and known > first:
                continue
            a, b = approved.get(str(rel.get("from"))), approved.get(str(rel.get("to")))
            if not a or not b:
                continue
            sentence = relation_sentence(_clean(a.get("name")), str(rel.get("type") or ""), _clean(b.get("name")))
            if sentence not in sentences:
                sentences.append(sentence)
        aliases = [
            alias
            for alias in (_clean(x) for x in char.get("aliases") or [])
            if alias and alias[0].isupper() and len(alias.split()) <= 2 and alias.casefold() != name.casefold()
        ][:2]
        result.cards.append(FigureCard(name, aliases, role, first, sentences[:MAX_RELATIONS]))
    if without_role:
        result.warnings.append("Hauptfiguren ohne Rolle ausgelassen: " + ", ".join(without_role))
    if not result.cards and not without_role:
        result.warnings.append("Keine freigegebene Hauptfigur (Bibel-Feld main) fuer Figurenkarten gefunden.")
    result.cards.sort(key=lambda card: (card.first_chapter if card.first_chapter is not None else 10**6, card.name))
    return result


def load_cards(meta: dict[str, Any]) -> CardSet:
    base = Path(str(meta.get("_base_dir") or "."))
    path = base / "work" / "bible" / "book_bible.json"
    if not path.exists():
        card_set = CardSet()
        card_set.warnings.append("Keine Buch-Bibel gefunden; zuerst tools/analyze_book.py ausfuehren.")
        return card_set
    return build_cards(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

_MD_SPECIAL = re.compile(r"([\\*_\[\]<>`#])")


def _md(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text)


def _meta_line(card: FigureCard) -> str:
    parts = []
    if card.aliases:
        parts.append("genannt " + ", ".join(card.aliases))
    if card.first_chapter is not None:
        parts.append(f"erster Auftritt in Kapitel {card.first_chapter}")
    return "; ".join(parts)


def cards_markdown(card_set: CardSet, heading: str = DEFAULT_HEADING) -> list[str]:
    if not card_set.cards:
        return []
    lines = [f"# {_md(heading)} {{#{ANCHOR}}}", ""]
    for card in card_set.cards:
        lines.extend(["::: {.figure-card}", "", f"[{_md(card.name)}]{{.figure-name}}", ""])
        meta = _meta_line(card)
        if meta:
            lines.extend([f"[{_md(meta)}]{{.figure-meta}}", ""])
        lines.extend([_md(card.role), ""])
        for relation in card.relations:
            lines.extend([f"[{_md(relation)}]{{.figure-relation}}", ""])
        lines.extend([":::", ""])
    return lines


def cards_html(card_set: CardSet, heading: str = DEFAULT_HEADING) -> list[str]:
    if not card_set.cards:
        return []
    lines = [
        f'<section class="frontmatter-page cardspage" id="{ANCHOR}">',
        f"<h1>{html.escape(heading)}</h1>",
    ]
    for card in card_set.cards:
        lines.append('<div class="figure-card">')
        lines.append(f'<p class="figure-name">{html.escape(card.name)}</p>')
        meta = _meta_line(card)
        if meta:
            lines.append(f'<p class="figure-meta">{html.escape(meta)}</p>')
        lines.append(f'<p class="figure-role">{html.escape(card.role)}</p>')
        for relation in card.relations:
            lines.append(f'<p class="figure-relation">{html.escape(relation)}</p>')
        lines.append("</div>")
    lines.append("</section>")
    return lines


def cards_plain_rows(card_set: CardSet) -> list[tuple[str, str]]:
    """(Art, Text) fuer DOCX: name, meta, role, relation."""
    rows: list[tuple[str, str]] = []
    for card in card_set.cards:
        rows.append(("name", card.name))
        meta = _meta_line(card)
        if meta:
            rows.append(("meta", meta))
        rows.append(("role", card.role))
        rows.extend(("relation", relation) for relation in card.relations)
    return rows


CARDS_CSS_EPUB = """
.figure-card {
  margin: 0 0 1.3em;
  padding: 0.6em 0.9em;
  border-left: 2pt solid #bbb;
  page-break-inside: avoid;
}

.figure-card p {
  margin: 0 0 0.3em;
  text-indent: 0;
  text-align: left;
  hyphens: none;
  line-height: 1.35;
}

.figure-name { font-weight: bold; font-size: 1.05em; }
.figure-meta { font-size: 0.82em; color: #56515f; }
.figure-relation { font-size: 0.88em; margin-left: 1em; }
"""

CARDS_CSS_PRINT = """
.cardspage { text-align: left; hyphens: none; }
.cardspage .figure-card { margin: 0 0 4mm; padding-left: 3mm; border-left: 0.6pt solid #888; break-inside: avoid; }
.cardspage .figure-card p { margin: 0 0 0.8mm; text-indent: 0; text-align: left; line-height: 1.3; }
.figure-name { font-weight: 600; }
.figure-meta { font-size: 0.85em; color: #444; }
.figure-relation { font-size: 0.9em; margin-left: 3mm; }
"""
