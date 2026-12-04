"""Schauplatz-Karte (Editions-Modul `map`).

Eine schematische SVG-Uebersicht der Schauplaetze aus der Buch-Bibel
(`work/bible/book_bible.json`, Feld `places`). Es gibt keine Koordinaten und
keine Orts-Hierarchie in den Daten; deshalb ist das hier ausdruecklich keine
Landkarte: die Orte stehen als Kaestchen in einer Serpentine in der Reihenfolge
ihres ersten Auftretens. Die Karte behauptet weder Lage noch Entfernung noch
Reisewege. Die Textliste darunter nennt immer alle Schauplaetze.

Auswahl: nur Orte mit `movement: true` und bekanntem ersten Kapitel, hoechstens
MAX_PLACES Kaestchen, gleichmaessig ueber die Kapitel verteilt (je Runde der
naechste Ort jedes Kapitels). Schwarz auf Weiss, deterministisch, kein KI-Aufruf.
Wegen Spoilern steht die Karte im Anhang, nicht im Vorspann.
"""
from __future__ import annotations

import base64
import difflib
import html
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_HEADING = "Schauplätze"
ANCHOR = "schauplaetze"
NOTE = "Schematische Übersicht: Schauplätze in der Reihenfolge ihres ersten Auftretens. Keine Landkarte, nicht maßstabsgetreu."
MAX_PLACES = 24
MIN_PLACES = 3
COLUMNS = 3
SIMILAR = 0.8

WIDTH = 300
BOX_W, BOX_H = 84.0, 34.0
PITCH_Y = 48.0
MARGIN_X, MARGIN_Y = 10.0, 8.0
GAP_X = (WIDTH - 2 * MARGIN_X - COLUMNS * BOX_W) / (COLUMNS - 1)
NAME_SIZE = 8.5
SUB_SIZE = 6.5
NAME_LINE_CHARS = 16


@dataclass
class Place:
    id: str
    name: str
    chapter: int | None
    movement: bool
    index: int  # Position in der Bibel, fuer stabile Sortierung
    x: float = 0.0
    y: float = 0.0


@dataclass
class PlaceMap:
    shown: list[Place] = field(default_factory=list)  # Kaestchen der Grafik
    listed: list[Place] = field(default_factory=list)  # alle Orte der Textliste
    hidden: int = 0  # Orte, die nicht als Kaestchen passen
    warnings: list[str] = field(default_factory=list)

    @property
    def height(self) -> float:
        rows = math.ceil(len(self.shown) / COLUMNS)
        return MARGIN_Y + rows * PITCH_Y + (14.0 if self.hidden else 0.0)

    @property
    def sentences(self) -> list[str]:
        return [f"{p.name} – ab Kapitel {p.chapter}" if p.chapter is not None else f"{p.name} – ohne Kapitel" for p in self.listed]

    @property
    def alt(self) -> str:
        return f"Schauplätze: {len(self.listed)} Orte, davon {len(self.shown)} in der Reihenfolge ihres ersten Auftretens gezeigt."


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _chapter_number(value: Any) -> int | None:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group(0)) if match else None


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", "", name.casefold())


def _wrap(name: str) -> list[str]:
    if len(name) <= NAME_LINE_CHARS:
        return [name]
    words = name.split(" ")
    first = ""
    for index, word in enumerate(words):
        candidate = f"{first} {word}".strip()
        if len(candidate) > NAME_LINE_CHARS and first:
            rest = " ".join(words[index:])
            if len(rest) > NAME_LINE_CHARS:
                rest = rest[: NAME_LINE_CHARS - 1].rstrip() + "…"
            return [first, rest]
        first = candidate
    return [name[: NAME_LINE_CHARS - 1].rstrip() + "…"]


def _spread(places: list[Place], limit: int) -> list[Place]:
    """Gleichmaessig ueber die Kapitel: je Runde der naechste Ort jedes Kapitels, bis `limit` erreicht ist."""
    by_chapter: dict[int, list[Place]] = {}
    for place in places:
        by_chapter.setdefault(place.chapter or 0, []).append(place)
    chosen: list[Place] = []
    round_no = 0
    while len(chosen) < limit:
        added = False
        for chapter in sorted(by_chapter):
            if round_no < len(by_chapter[chapter]) and len(chosen) < limit:
                chosen.append(by_chapter[chapter][round_no])
                added = True
        if not added:
            break
        round_no += 1
    return sorted(chosen, key=lambda p: (p.chapter or 0, p.index))


def build_place_map(bible: dict[str, Any] | None, max_places: int = MAX_PLACES) -> PlaceMap:
    result = PlaceMap()
    if not bible:
        return result
    seen: set[str] = set()
    movers: list[Place] = []
    for index, raw in enumerate(bible.get("places") or []):
        name = _clean(raw.get("name"))
        pid = _clean(raw.get("id")) or name
        if not name or pid in seen or not raw.get("movement"):
            continue
        seen.add(pid)
        movers.append(Place(pid, name, _chapter_number(raw.get("first_chapter")), True, index))
    dated = [p for p in movers if p.chapter is not None]
    undated = [p for p in movers if p.chapter is None]
    if len(dated) < MIN_PLACES:
        result.warnings.append(
            f"Zu wenige Schauplaetze mit Ortswechsel und Kapitel ({len(dated)}, gebraucht: {MIN_PLACES}); keine Schauplatz-Karte."
        )
        return result
    if not bible.get("map_recommended"):
        result.warnings.append("Wenig Ortswechsel im Buch: die Schauplatz-Karte bringt wahrscheinlich wenig.")
    dated.sort(key=lambda p: (p.chapter or 0, p.index))
    result.shown = _spread(dated, max(max_places, 0))
    result.hidden = len(dated) - len(result.shown)
    result.listed = dated + undated
    if result.hidden:
        result.warnings.append(f"{len(result.shown)} von {len(dated)} Schauplaetzen als Kaestchen gezeigt; alle stehen in der Liste.")
    if undated:
        result.warnings.append(f"{len(undated)} Schauplaetze ohne erstes Kapitel stehen nur am Ende der Liste.")
    norms = [(p.name, _norm(p.name)) for p in result.listed]
    for i, (name_a, a) in enumerate(norms):
        for name_b, b in norms[i + 1:]:
            if a and b and difflib.SequenceMatcher(None, a, b).ratio() >= SIMILAR:
                result.warnings.append(f"Aehnliche Ortsnamen, vielleicht doppelt: {name_a} / {name_b} (Alias in der Bibel pflegen).")
    _layout(result)
    return result


def _layout(place_map: PlaceMap) -> None:
    for index, place in enumerate(place_map.shown):
        row, col = divmod(index, COLUMNS)
        if row % 2:
            col = COLUMNS - 1 - col  # Serpentine: ungerade Zeilen laufen rueckwaerts
        place.x = MARGIN_X + col * (BOX_W + GAP_X)
        place.y = MARGIN_Y + row * PITCH_Y


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

def _f(value: float) -> str:
    text = f"{value + 0.0:.1f}"
    return "0.0" if text == "-0.0" else text


def _arrow(x1: float, y1: float, x2: float, y2: float) -> list[str]:
    length = math.hypot(x2 - x1, y2 - y1) or 1.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    base = (x2 - ux * 5.0, y2 - uy * 5.0)
    left = (base[0] - uy * 2.2, base[1] + ux * 2.2)
    right = (base[0] + uy * 2.2, base[1] - ux * 2.2)
    return [
        f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(base[0])}" y2="{_f(base[1])}" stroke="#000" stroke-width="0.75"/>',
        f'<polygon points="{_f(x2)},{_f(y2)} {_f(left[0])},{_f(left[1])} {_f(right[0])},{_f(right[1])}" fill="#000"/>',
    ]


def place_svg(place_map: PlaceMap, font_family: str | None = None, fixed_size: bool = False) -> str:
    if not place_map.shown:
        return ""
    esc = lambda text: html.escape(text, quote=True)  # noqa: E731
    height = place_map.height
    family = f' font-family="{esc(font_family)}"' if font_family else ""
    size = f'width="{WIDTH}" height="{_f(height)}"' if fixed_size else 'width="100%"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {_f(height)}" {size} role="img" '
        f'aria-labelledby="pm-title pm-desc"{family}>',
        f'<title id="pm-title">{esc(DEFAULT_HEADING)}</title>',
        f'<desc id="pm-desc">{esc(place_map.alt)}</desc>',
        f'<rect x="0" y="0" width="{WIDTH}" height="{_f(height)}" fill="#fff"/>',
    ]
    shown = place_map.shown
    for a, b in zip(shown, shown[1:]):
        if a.y == b.y:  # gleiche Zeile: waagerecht zum Nachbarn
            forward = b.x > a.x
            x1 = a.x + (BOX_W if forward else 0.0)
            x2 = b.x + (0.0 if forward else BOX_W)
            out.extend(_arrow(x1, a.y + BOX_H / 2, x2, b.y + BOX_H / 2))
        else:  # Zeilenwechsel: senkrecht in derselben Spalte
            out.extend(_arrow(a.x + BOX_W / 2, a.y + BOX_H, b.x + BOX_W / 2, b.y))
    for place in shown:
        out.append(
            f'<rect x="{_f(place.x)}" y="{_f(place.y)}" width="{_f(BOX_W)}" height="{_f(BOX_H)}" rx="2" '
            f'fill="#fff" stroke="#000" stroke-width="0.75"/>'
        )
        lines = _wrap(place.name)
        cx = place.x + BOX_W / 2
        first = place.y + (13.0 if len(lines) == 1 else 11.0)
        spans = "".join(
            f'<tspan x="{_f(cx)}" y="{_f(first + i * (NAME_SIZE + 1.0))}">{esc(line)}</tspan>' for i, line in enumerate(lines)
        )
        out.append(f'<text font-size="{NAME_SIZE}" text-anchor="middle" fill="#000">{spans}</text>')
        out.append(
            f'<text x="{_f(cx)}" y="{_f(place.y + BOX_H - 4.0)}" font-size="{SUB_SIZE}" text-anchor="middle" fill="#000">'
            f"ab Kap. {place.chapter}</text>"
        )
    if place_map.hidden:
        out.append(
            f'<text x="{_f(WIDTH / 2)}" y="{_f(height - 4.0)}" font-size="{SUB_SIZE}" text-anchor="middle" fill="#000">'
            f"+{place_map.hidden} weitere, siehe Liste</text>"
        )
    out.append("</svg>")
    return "\n".join(out)


def place_svg_file(place_map: PlaceMap, fixed_size: bool = False) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + place_svg(place_map, font_family="serif", fixed_size=fixed_size) + "\n"


def place_png(place_map: PlaceMap, dpi: int = 300) -> bytes | None:
    from lib.relation_map import svg_to_png

    if not place_map.shown:
        return None
    return svg_to_png(place_svg_file(place_map, fixed_size=True), dpi)


def _md(text: str) -> str:
    return re.sub(r"([\\*_\[\]<>`#])", r"\\\1", text)


def place_markdown(place_map: PlaceMap, heading: str = DEFAULT_HEADING) -> list[str]:
    if not place_map.shown:
        return []
    encoded = base64.b64encode(place_svg_file(place_map).encode("utf-8")).decode("ascii")
    lines = [
        f"# {_md(heading)} {{#{ANCHOR}}}", "",
        f"![{_md(place_map.alt)}](data:image/svg+xml;base64,{encoded}){{width=100%}}", "",
        f"[{_md(NOTE)}]{{.place-note}}", "",
    ]
    for sentence in place_map.sentences:
        lines.extend([f"[{_md(sentence)}]{{.place-line}}", ""])
    return lines


def place_html(place_map: PlaceMap, heading: str = DEFAULT_HEADING) -> list[str]:
    if not place_map.shown:
        return []
    lines = [
        f'<section class="appendix placepage" id="{ANCHOR}">',
        f"<h1>{html.escape(heading)}</h1>",
        '<div class="place-figure">',
        place_svg(place_map),
        "</div>",
        f'<p class="place-note">{html.escape(NOTE)}</p>',
        '<div class="place-list">',
    ]
    lines.extend(f'<p class="place-line">{html.escape(sentence)}</p>' for sentence in place_map.sentences)
    lines.extend(["</div>", "</section>"])
    return lines


def load_place_map(meta: dict[str, Any], max_places: int = MAX_PLACES) -> PlaceMap:
    base = Path(str(meta.get("_base_dir") or "."))
    path = base / "work" / "bible" / "book_bible.json"
    if not path.exists():
        place_map = PlaceMap()
        place_map.warnings.append("Keine Buch-Bibel gefunden; zuerst tools/analyze_book.py ausfuehren.")
        return place_map
    return build_place_map(json.loads(path.read_text(encoding="utf-8")), max_places)


PLACE_CSS_EPUB = """
.place-note { font-size: 0.8em; font-style: italic; margin: 0 0 0.8em; text-indent: 0; text-align: left; }
.place-line { font-size: 0.82em; margin: 0 0 0.25em; text-indent: 0; text-align: left; hyphens: none; }
"""

PLACE_CSS_PRINT = """
.placepage { text-align: left; hyphens: none; }
.placepage .place-figure { break-inside: avoid; margin: 0 0 3mm; }
.placepage .place-figure svg { display: block; width: 100%; height: auto; max-height: 150mm; }
.place-note { font-size: 0.78em; font-style: italic; margin: 0 0 3mm; text-indent: 0; text-align: left; }
.place-list { columns: 2; column-gap: 6mm; }
.place-line { font-size: 0.78em; margin: 0 0 0.6mm; text-indent: 0; text-align: left; line-height: 1.25; break-inside: avoid; }
"""
