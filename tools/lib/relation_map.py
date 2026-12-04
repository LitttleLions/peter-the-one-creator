"""Beziehungskarte (Editions-Modul `relation_map`).

Eine statische SVG-Grafik der wichtigsten Figurenbeziehungen aus der Buch-Bibel
(`work/bible/book_bible.json`), schwarz auf weiss und druckfest. Es gibt keinen
KI-Aufruf und keine Zufallswerte: gleiche Bibel ergibt dieselbe Grafik.

Auswahl: nur freigegebene Figuren (`approved`), hoechstens MAX_NODES Knoten,
Reihenfolge nach Hauptfigur, Zahl der Beziehungen, erstem Auftritt, Name.
Spoilerschutz wie bei den Figurenkarten: eine Beziehung erscheint nur, wenn sie
spaetestens im Kapitel des spaeteren der beiden Erstauftritte bekannt war.

Layout: Hauptfiguren (oder sehr stark verknuepfte Figuren) in der Mitte, alle
anderen auf einer Ellipse, nach Gruppe geordnet. Namen stehen ausserhalb der
Ellipse, Kantenbeschriftungen nur dort, wo sie nichts ueberdecken; die
Textliste unter der Grafik nennt immer alle Beziehungen.
"""
from __future__ import annotations

import base64
import html
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.character_cards import relation_sentence

DEFAULT_HEADING = "Beziehungskarte"
ANCHOR = "beziehungskarte"
MAX_NODES = 14
MIN_NODES = 3
MIN_EDGES = 2
CENTER_SHARE = 0.25  # Anteil aller Kanten, ab dem eine Figur ohne `main` zum Zentrum wird
MAX_CENTERS = 2
LABEL_MAX_CHARS = 16
NAME_LINE_CHARS = 14

WIDTH, HEIGHT = 300, 420
CX, CY = 150.0, 210.0
RX, RY = 75.0, 150.0
NAME_SIZE = 9.0
LABEL_SIZE = 6.5
CHAR_W = 0.55 * 1.15  # geschaetzte Zeichenbreite je Schriftgroesse, mit Reserve fuer andere Schriften

SYMMETRIC = (
    "freund", "feind", "rival", "verheiratet", "bruder", "schwester", "geschwister", "verbuendet",
    "verbündet", "kollege", "kollegin", "partner", "gegner", "ehepartner", "liebes",
)
HOSTILE = ("feind", "rival", "gegner", "konflikt", "hass")
_TRAILING = re.compile(r"\s+(von|mit|zu|der|des)$", re.IGNORECASE)


@dataclass
class Node:
    id: str
    name: str
    lines: list[str]
    first_chapter: int | None
    group: str
    center: bool = False
    degree: int = 0
    x: float = 0.0
    y: float = 0.0


@dataclass
class Edge:
    a: str
    b: str
    label: str
    directed: bool  # Pfeil von a nach b
    dashed: bool
    sentences: list[str] = field(default_factory=list)


@dataclass
class RelationMap:
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def sentences(self) -> list[str]:
        seen: list[str] = []
        for edge in self.edges:
            for sentence in edge.sentences:
                if sentence not in seen:
                    seen.append(sentence)
        return seen

    @property
    def alt(self) -> str:
        centers = [n.name for n in self.nodes if n.center]
        around = f" um {' und '.join(centers)}" if centers else ""
        return f"Beziehungskarte: {len(self.nodes)} Figuren{around}, verbunden durch {len(self.edges)} Beziehungen."


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _chapter_number(value: Any) -> int | None:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group(0)) if match else None


def short_type(rel_type: str) -> str:
    """Kurzform fuer die Kantenbeschriftung: 'Vater von' -> 'Vater', hoechstens LABEL_MAX_CHARS."""
    text = _clean(rel_type)
    text = _TRAILING.sub("", text)
    if len(text) > LABEL_MAX_CHARS:
        text = text[: LABEL_MAX_CHARS - 1].rstrip() + "…"
    return text


def _is_symmetric(rel_type: str) -> bool:
    stem = _clean(rel_type).casefold()
    return stem.startswith(SYMMETRIC)


def _is_hostile(rel_type: str) -> bool:
    return _clean(rel_type).casefold().startswith(HOSTILE)


def _wrap(name: str) -> list[str]:
    if len(name) <= NAME_LINE_CHARS:
        return [name]
    words = name.split(" ")
    first = ""
    for index, word in enumerate(words):
        candidate = f"{first} {word}".strip()
        if len(candidate) > NAME_LINE_CHARS and first:
            rest = " ".join(words[index:])
            if len(rest) > NAME_LINE_CHARS + 4:
                rest = rest[: NAME_LINE_CHARS + 3].rstrip() + "…"
            return [first, rest]
        first = candidate
    return [name[: NAME_LINE_CHARS + 3].rstrip() + "…"]


def _display_name(char: dict[str, Any]) -> str:
    name = _clean(char.get("name"))
    if len(name) <= 18:
        return name
    for alias in (_clean(x) for x in char.get("aliases") or []):
        if alias and alias[0].isupper() and len(alias) <= 18 and len(alias.split()) <= 2:
            return alias
    return name


def build_relation_map(bible: dict[str, Any] | None, max_nodes: int = MAX_NODES) -> RelationMap:
    result = RelationMap()
    if not bible:
        return result
    approved = {
        str(c.get("id")): c
        for c in bible.get("characters") or []
        if (c.get("status") or "proposed") == "approved" and _clean(c.get("name"))
    }

    # Kanten filtern (Spoiler, nur freigegebene Figuren), je ungeordnetem Paar sammeln.
    pairs: dict[frozenset[str], list[dict[str, Any]]] = {}
    for rel in bible.get("relations") or []:
        a, b = str(rel.get("from")), str(rel.get("to"))
        if a == b or a not in approved or b not in approved or not _clean(rel.get("type")):
            continue
        known = _chapter_number(rel.get("chapter"))
        firsts = [_chapter_number(approved[a].get("first_chapter")), _chapter_number(approved[b].get("first_chapter"))]
        if known is not None and all(f is not None for f in firsts) and known > max(firsts):  # type: ignore[type-var]
            continue
        pairs.setdefault(frozenset((a, b)), []).append(rel)

    degree: dict[str, int] = {}
    for key, rels in pairs.items():
        for cid in key:
            degree[cid] = degree.get(cid, 0) + len(rels)
    if not degree:
        result.warnings.append("Keine Beziehungen zwischen freigegebenen Figuren fuer die Beziehungskarte gefunden.")
        return result

    def sort_key(cid: str) -> tuple:
        char = approved[cid]
        first = _chapter_number(char.get("first_chapter"))
        return (0 if char.get("main") else 1, -degree[cid], first if first is not None else 10**6, _clean(char.get("name")), cid)

    chosen = sorted(degree, key=sort_key)[: max(max_nodes, 0)]
    chosen_set = set(chosen)
    edges_in = {key: rels for key, rels in pairs.items() if key <= chosen_set}
    connected = {cid for key in edges_in for cid in key}
    chosen = [cid for cid in chosen if cid in connected]
    edge_count = sum(len(rels) for rels in edges_in.values())
    if len(chosen) < MIN_NODES or edge_count < MIN_EDGES:
        result.warnings.append(
            f"Zu wenige Beziehungen fuer eine Beziehungskarte ({len(chosen)} Figuren, {edge_count} Beziehungen; "
            f"gebraucht: {MIN_NODES} und {MIN_EDGES})."
        )
        return result

    local_degree = {cid: sum(len(r) for k, r in edges_in.items() if cid in k) for cid in chosen}
    centers = [cid for cid in chosen if approved[cid].get("main")][:MAX_CENTERS]
    if not centers:
        centers = [cid for cid in chosen if local_degree[cid] / edge_count >= CENTER_SHARE][:MAX_CENTERS]

    for cid in chosen:
        char = approved[cid]
        result.nodes.append(Node(
            id=cid, name=_display_name(char), lines=_wrap(_display_name(char)),
            first_chapter=_chapter_number(char.get("first_chapter")), group=_clean(char.get("group")),
            center=cid in centers, degree=local_degree[cid],
        ))
    for key in sorted(edges_in, key=lambda k: sorted(k)):
        rels = edges_in[key]
        first = rels[0]
        a, b = str(first.get("from")), str(first.get("to"))
        labels: list[str] = []
        sentences: list[str] = []
        for rel in rels:
            label = short_type(str(rel.get("type") or ""))
            if label and label not in labels:
                labels.append(label)
            sentence = relation_sentence(
                _clean(approved[str(rel.get("from"))].get("name")), str(rel.get("type") or ""),
                _clean(approved[str(rel.get("to"))].get("name")),
            )
            if sentence not in sentences:
                sentences.append(sentence)
        text = " · ".join(labels[:2]) + (f" +{len(labels) - 2}" if len(labels) > 2 else "")
        types = [str(rel.get("type") or "") for rel in rels]
        same_way = all((str(r.get("from")), str(r.get("to"))) == (a, b) for r in rels)
        directed = same_way and not any(_is_symmetric(t) for t in types)
        result.edges.append(Edge(a, b, text, directed, any(_is_hostile(t) for t in types), sentences))
    _layout(result)
    return result


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1


def _overlap(a: Rect, b: Rect, margin: float = 1.0) -> bool:
    return not (a[2] + margin <= b[0] or b[2] + margin <= a[0] or a[3] + margin <= b[1] or b[3] + margin <= a[1])


def _name_box(node: Node) -> tuple[Rect, str, float, float]:
    """Rechteck des Namens, text-anchor, x und erste Grundlinie."""
    width = max(len(line) for line in node.lines) * NAME_SIZE * CHAR_W
    height = len(node.lines) * (NAME_SIZE + 1.5)
    if node.center:
        x, y0 = node.x, node.y + 9.0
        return (x - width / 2, y0, x + width / 2, y0 + height), "middle", x, y0 + NAME_SIZE
    dx, dy = node.x - CX, node.y - CY
    norm = math.hypot(dx / RX, dy / RY) or 1.0
    cos, sin = dx / RX / norm, dy / RY / norm
    if cos > 0.3:
        x = node.x + 7
        return (x, node.y - height / 2, x + width, node.y + height / 2), "start", x, node.y - height / 2 + NAME_SIZE
    if cos < -0.3:
        x = node.x - 7
        return (x - width, node.y - height / 2, x, node.y + height / 2), "end", x, node.y - height / 2 + NAME_SIZE
    if sin < 0:
        y1 = node.y - 7
        return (node.x - width / 2, y1 - height, node.x + width / 2, y1), "middle", node.x, y1 - height + NAME_SIZE
    y0 = node.y + 7
    return (node.x - width / 2, y0, node.x + width / 2, y0 + height), "middle", node.x, y0 + NAME_SIZE


def _layout(rel_map: RelationMap) -> None:
    centers = [n for n in rel_map.nodes if n.center]
    ring = [n for n in rel_map.nodes if not n.center]
    if len(centers) == 1:
        centers[0].x, centers[0].y = CX, CY
    elif len(centers) == 2:
        centers[0].x, centers[0].y = CX - 42, CY
        centers[1].x, centers[1].y = CX + 42, CY
    ring.sort(key=lambda n: (1 if not n.group else 0, n.group, n.first_chapter if n.first_chapter is not None else 10**6, n.name, n.id))
    count = len(ring)
    for index, node in enumerate(ring):
        angle = -math.pi / 2 + 2 * math.pi * index / count
        node.x, node.y = CX + RX * math.cos(angle), CY + RY * math.sin(angle)


def _node_radius(node: Node) -> float:
    return 6.0 if node.center else 3.5


def _place_labels(rel_map: RelationMap) -> dict[int, tuple[float, float, Rect]]:
    """Index der Kante -> (x, y, Rechteck) fuer Kanten, deren Beschriftung ohne Kollision passt."""
    by_id = {n.id: n for n in rel_map.nodes}
    obstacles: list[Rect] = []
    for node in rel_map.nodes:
        r = _node_radius(node)
        obstacles.append((node.x - r, node.y - r, node.x + r, node.y + r))
        obstacles.append(_name_box(node)[0])
    placed: dict[int, tuple[float, float, Rect]] = {}
    # Kurze Kanten zuerst: dort ist der Platz knapp.
    order = sorted(range(len(rel_map.edges)), key=lambda i: (
        math.hypot(by_id[rel_map.edges[i].a].x - by_id[rel_map.edges[i].b].x, by_id[rel_map.edges[i].a].y - by_id[rel_map.edges[i].b].y), i))
    for index in order:
        edge = rel_map.edges[index]
        if not edge.label:
            continue
        a, b = by_id[edge.a], by_id[edge.b]
        width = len(edge.label) * LABEL_SIZE * CHAR_W + 2
        height = LABEL_SIZE + 2.5
        for t in (0.5, 0.4, 0.6, 0.3, 0.7):
            x, y = a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t
            rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            if rect[0] < 1 or rect[2] > WIDTH - 1 or rect[1] < 1 or rect[3] > HEIGHT - 1:
                continue
            if any(_overlap(rect, other) for other in obstacles):
                continue
            placed[index] = (x, y, rect)
            obstacles.append(rect)
            break
    return placed


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

def _f(value: float) -> str:
    text = f"{value + 0.0:.1f}"
    return "0.0" if text == "-0.0" else text


def relation_svg(rel_map: RelationMap, font_family: str | None = None, fixed_size: bool = False) -> str:
    if not rel_map.nodes:
        return ""
    by_id = {n.id: n for n in rel_map.nodes}
    labels = _place_labels(rel_map)
    esc = lambda text: html.escape(text, quote=True)  # noqa: E731
    family = f' font-family="{esc(font_family)}"' if font_family else ""
    size = f'width="{WIDTH}" height="{HEIGHT}"' if fixed_size else 'width="100%"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" {size} role="img" '
        f'aria-labelledby="rm-title rm-desc"{family}>',
        f'<title id="rm-title">{esc(DEFAULT_HEADING)}</title>',
        f'<desc id="rm-desc">{esc(rel_map.alt)}</desc>',
        f'<rect x="0" y="0" width="{WIDTH}" height="{HEIGHT}" fill="#fff"/>',
    ]
    for edge in rel_map.edges:
        a, b = by_id[edge.a], by_id[edge.b]
        width = "1" if a.center or b.center else "0.75"
        dash = ' stroke-dasharray="3 2"' if edge.dashed else ""
        out.append(f'<line x1="{_f(a.x)}" y1="{_f(a.y)}" x2="{_f(b.x)}" y2="{_f(b.y)}" stroke="#000" stroke-width="{width}"{dash}/>')
        if edge.directed:
            length = math.hypot(b.x - a.x, b.y - a.y) or 1.0
            ux, uy = (b.x - a.x) / length, (b.y - a.y) / length
            tip = (b.x - ux * (_node_radius(b) + 0.5), b.y - uy * (_node_radius(b) + 0.5))
            base = (tip[0] - ux * 5.0, tip[1] - uy * 5.0)
            left = (base[0] - uy * 2.2, base[1] + ux * 2.2)
            right = (base[0] + uy * 2.2, base[1] - ux * 2.2)
            out.append(
                f'<polygon points="{_f(tip[0])},{_f(tip[1])} {_f(left[0])},{_f(left[1])} {_f(right[0])},{_f(right[1])}" fill="#000"/>'
            )
    for index, edge in enumerate(rel_map.edges):
        if index not in labels:
            continue
        x, y, rect = labels[index]
        out.append(
            f'<rect x="{_f(rect[0])}" y="{_f(rect[1])}" width="{_f(rect[2] - rect[0])}" height="{_f(rect[3] - rect[1])}" fill="#fff"/>'
        )
        out.append(
            f'<text x="{_f(x)}" y="{_f(y + LABEL_SIZE * 0.35)}" font-size="{LABEL_SIZE}" text-anchor="middle" fill="#000">{esc(edge.label)}</text>'
        )
    for node in rel_map.nodes:
        fill = "#000" if node.center else "#fff"
        out.append(f'<circle cx="{_f(node.x)}" cy="{_f(node.y)}" r="{_f(_node_radius(node))}" fill="{fill}" stroke="#000" stroke-width="0.75"/>')
        box, anchor, x, y = _name_box(node)
        if node.center:
            out.append(
                f'<rect x="{_f(box[0] - 1)}" y="{_f(box[1])}" width="{_f(box[2] - box[0] + 2)}" height="{_f(box[3] - box[1])}" fill="#fff"/>'
            )
        weight = ' font-weight="bold"' if node.center else ""
        spans = "".join(
            f'<tspan x="{_f(x)}" y="{_f(y + i * (NAME_SIZE + 1.5))}">{esc(line)}</tspan>' for i, line in enumerate(node.lines)
        )
        out.append(f'<text font-size="{NAME_SIZE}" text-anchor="{anchor}" fill="#000"{weight}>{spans}</text>')
    out.append("</svg>")
    return "\n".join(out)


def relation_svg_file(rel_map: RelationMap, fixed_size: bool = False) -> str:
    """Eigenstaendige SVG-Datei (UTF-8, Serifenschrift, da eingebettete Buchschriften in <img> nicht greifen)."""
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + relation_svg(rel_map, font_family="serif", fixed_size=fixed_size) +"\n"


def relation_png(rel_map: RelationMap, dpi: int = 300) -> bytes | None:
    """PNG fuer DOCX (siehe svg_to_png)."""
    if not rel_map.nodes:
        return None
    return svg_to_png(relation_svg_file(rel_map, fixed_size=True), dpi)


def svg_to_png(svg: str, dpi: int = 300) -> bytes | None:
    """SVG (mit festen width/height) als PNG. PyMuPDF falls vorhanden, sonst None (Aufrufer laesst die Grafik weg)."""
    try:
        import pymupdf  # type: ignore[import-not-found]
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore[import-not-found,no-redef]
        except ImportError:
            return None
    try:
        doc = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
        return doc[0].get_pixmap(dpi=dpi).tobytes("png")
    except Exception:  # noqa: BLE001 - Grafik ist optional, die Textliste bleibt
        return None


def _md(text: str) -> str:
    return re.sub(r"([\\*_\[\]<>`#])", r"\\\1", text)


def relation_markdown(rel_map: RelationMap, heading: str = DEFAULT_HEADING) -> list[str]:
    if not rel_map.nodes:
        return []
    encoded = base64.b64encode(relation_svg_file(rel_map).encode("utf-8")).decode("ascii")
    lines = [
        f"# {_md(heading)} {{#{ANCHOR}}}", "",
        f"![{_md(rel_map.alt)}](data:image/svg+xml;base64,{encoded}){{width=100%}}", "",
    ]
    for sentence in rel_map.sentences:
        lines.extend([f"[{_md(sentence)}]{{.relation-line}}", ""])
    return lines


def relation_html(rel_map: RelationMap, heading: str = DEFAULT_HEADING) -> list[str]:
    if not rel_map.nodes:
        return []
    lines = [
        f'<section class="frontmatter-page relationpage" id="{ANCHOR}">',
        f"<h1>{html.escape(heading)}</h1>",
        '<div class="relation-figure">',
        relation_svg(rel_map),
        "</div>",
    ]
    for sentence in rel_map.sentences:
        lines.append(f'<p class="relation-line">{html.escape(sentence)}</p>')
    lines.append("</section>")
    return lines


def load_relation_map(meta: dict[str, Any], max_nodes: int = MAX_NODES) -> RelationMap:
    base = Path(str(meta.get("_base_dir") or "."))
    path = base / "work" / "bible" / "book_bible.json"
    if not path.exists():
        rel_map = RelationMap()
        rel_map.warnings.append("Keine Buch-Bibel gefunden; zuerst tools/analyze_book.py ausfuehren.")
        return rel_map
    return build_relation_map(json.loads(path.read_text(encoding="utf-8")), max_nodes)


RELATION_CSS_EPUB = """
.relation-line { font-size: 0.82em; margin: 0 0 0.25em; text-indent: 0; text-align: left; hyphens: none; }
"""

RELATION_CSS_PRINT = """
.relationpage { text-align: left; hyphens: none; }
.relationpage .relation-figure { break-inside: avoid; margin: 0 0 4mm; }
.relationpage .relation-figure svg { display: block; width: 100%; height: auto; max-height: 150mm; }
.relation-line { font-size: 0.78em; margin: 0 0 0.6mm; text-indent: 0; text-align: left; line-height: 1.25; }
"""
