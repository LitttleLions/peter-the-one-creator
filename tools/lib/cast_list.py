"""Personenverzeichnis (Editions-Modul `cast_list`).

Quelle ist die Buch-Bibel (`work/bible/book_bible.json`): je Figur ein Satz
zur Rolle beim ersten Auftreten (`role_at_intro`), also spoilerfrei. Ohne
Bibel faellt der Renderer auf `names.yaml` zurueck, nutzt dort aber nur
Notizen, die der Eintrag mit `spoiler_free: true` freigibt.

Der Text der Szenen wird nie veraendert; das Verzeichnis wird erst beim
Export eingehaengt.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.name_registry import load_names

DEFAULT_HEADING = "Personenverzeichnis"
ANCHOR = "personenverzeichnis"
OTHER_GROUP = "Weitere Figuren"
MAIN_GROUP = "Hauptfiguren"


@dataclass
class CastItem:
    name: str
    aliases: list[str]
    role: str


@dataclass
class CastGroup:
    name: str
    items: list[CastItem] = field(default_factory=list)


@dataclass
class CastList:
    groups: list[CastGroup] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


MAX_ALIASES = 2


def _aliases(name: str, aliases: Any) -> list[str]:
    """Kose- und Kurznamen; Beinamen ("kahler Begleiter") und Aufzaehlungen fallen weg."""
    result: list[str] = []
    for alias in aliases or []:
        text = _clean(alias)
        if (
            text
            and text[0].isupper()
            and len(text.split()) <= 2
            and text.casefold() != name.casefold()
            and text not in result
        ):
            result.append(text)
    return result[:MAX_ALIASES]


def _group(groups: dict[str, list[tuple[str, CastItem]]], name: str, chapter: str, item: CastItem) -> None:
    groups.setdefault(name, []).append((chapter, item))


def _from_bible(bible: dict[str, Any]) -> CastList:
    cast = CastList()
    grouped: dict[str, list[tuple[str, CastItem]]] = {}
    without_role: list[str] = []
    pending = 0
    for char in bible.get("characters") or []:
        name = _clean(char.get("name"))
        # Von Hand gepflegter Text hat Vorrang vor dem spoilerfreien Satz zum ersten Auftreten.
        role = _clean(char.get("cast_text")) or _clean(char.get("role_at_intro"))
        if not name:
            continue
        status = char.get("status") or "proposed"
        if status == "rejected":
            continue
        if status != "approved":
            pending += 1
            continue
        if not role:
            without_role.append(name)
            continue
        item = CastItem(name, _aliases(name, char.get("aliases")), role)
        group = MAIN_GROUP if char.get("main") else _clean(char.get("group"))
        _group(grouped, group, str(char.get("first_chapter") or ""), item)
    if without_role:
        cast.warnings.append(
            "Figuren ohne Rolle im Personenverzeichnis ausgelassen: " + ", ".join(without_role)
        )
    if pending:
        cast.warnings.append(
            f"{pending} Figuren noch nicht freigegeben und ausgelassen "
            "(prüfen mit tools/analyze_book.py --characters list, freigeben mit --characters approve)."
        )
    return _finish(cast, grouped)


def _from_names(entries: list[dict[str, Any]]) -> CastList:
    cast = CastList()
    items: list[tuple[str, CastItem]] = []
    skipped: list[str] = []
    for entry in entries:
        if str(entry.get("type") or "person").strip().lower() != "person":
            continue
        name = _clean(entry.get("target") or entry.get("source"))
        note = _clean(entry.get("note"))
        if not name:
            continue
        if entry.get("spoiler_free") is True and note:
            items.append(("", CastItem(name, _aliases(name, entry.get("aliases")), note)))
        else:
            skipped.append(name)
    if skipped:
        cast.warnings.append(
            "Eintrag ohne spoilerfreie Notiz (spoiler_free: true) ausgelassen: " + ", ".join(skipped)
        )
    return _finish(cast, {"": items} if items else {})


def _finish(cast: CastList, grouped: dict[str, list[tuple[str, CastItem]]]) -> CastList:
    named = {k: v for k, v in grouped.items() if k}
    first = lambda pairs: min((chapter or "~" for chapter, _ in pairs), default="~")  # noqa: E731
    # Hauptfiguren stehen immer zuerst, danach die Gruppen nach erstem Auftreten.
    order = sorted(named, key=lambda key: (key != MAIN_GROUP, first(named[key]), key))
    for key in order:
        pairs = sorted(named[key], key=lambda pair: (pair[0] or "~", pair[1].name))
        cast.groups.append(CastGroup(key, [item for _, item in pairs]))
    if "" in grouped:
        pairs = sorted(grouped[""], key=lambda pair: (pair[0] or "~", pair[1].name))
        cast.groups.append(CastGroup(OTHER_GROUP if named else "", [item for _, item in pairs]))
    return cast


def build_cast(bible: dict[str, Any] | None, entries: list[dict[str, Any]] | None) -> CastList:
    """Gruppierte Liste. Bibel hat Vorrang; ohne Bibel gilt `names.yaml`."""
    if bible and bible.get("characters"):
        return _from_bible(bible)
    cast = _from_names(list(entries or []))
    if not cast.groups:
        cast.warnings.append("Keine Figuren fuer das Personenverzeichnis gefunden.")
    return cast


def load_cast(meta: dict[str, Any]) -> CastList:
    base = Path(str(meta.get("_base_dir") or "."))
    bible_path = base / "work" / "bible" / "book_bible.json"
    bible: dict[str, Any] | None = None
    if bible_path.exists():
        bible = json.loads(bible_path.read_text(encoding="utf-8"))
    entries = load_names(base / "names.yaml")
    cast = build_cast(bible, entries)
    if bible is None:
        cast.warnings.insert(
            0, "Keine Buch-Bibel gefunden; zuerst tools/analyze_book.py ausfuehren (Rollen fehlen sonst)."
        )
    return cast


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

_MD_SPECIAL = re.compile(r"([\\*_\[\]<>`#])")


def _md(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text)


def _line_text(item: CastItem) -> tuple[str, str]:
    known = f", genannt {', '.join(item.aliases)}" if item.aliases else ""
    return known, f" – {item.role}"


def cast_markdown(cast: CastList, heading: str = DEFAULT_HEADING) -> list[str]:
    if not cast.groups:
        return []
    lines = [f"# {_md(heading)} {{#{ANCHOR}}}", "", "::: {.cast-list}", ""]
    for group in cast.groups:
        if group.name:
            lines.extend(["::: {.cast-group}", "", _md(group.name), "", ":::", ""])
        for item in group.items:
            known, role = _line_text(item)
            lines.extend([f"[{_md(item.name)}]{{.cast-name}}{_md(known)}{_md(role)}", ""])
    lines.extend([":::", ""])
    return lines


def cast_html(cast: CastList, heading: str = DEFAULT_HEADING) -> list[str]:
    if not cast.groups:
        return []
    lines = [
        f'<section class="frontmatter-page castpage" id="{ANCHOR}">',
        f"<h1>{html.escape(heading)}</h1>",
        '<div class="cast-list">',
    ]
    for group in cast.groups:
        if group.name:
            lines.append(f'<p class="cast-group">{html.escape(group.name)}</p>')
        for item in group.items:
            known, role = _line_text(item)
            lines.append(
                f'<p class="cast-item"><span class="cast-name">{html.escape(item.name)}</span>'
                f"{html.escape(known)}{html.escape(role)}</p>"
            )
    lines.extend(["</div>", "</section>"])
    return lines


def cast_plain_rows(cast: CastList) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for group in cast.groups:
        if group.name:
            rows.append(("group", group.name))
        for item in group.items:
            known, role = _line_text(item)
            rows.append(("person", f"{item.name}{known}{role}"))
    return rows
