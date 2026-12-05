"""Figurenkarten: je Figur ein Referenzbild unter `assets/figures/` (Phase 7.3).

Die Karten werden nach Dateiname einer Figur zugeordnet (`peter.png` gehoert zu Peter und
seinen Aliasen aus der Namensdatei). `generate_illustration.py` haengt sie als `--image`
an ein Kapitelbild, wenn die Figur in der Vignette vorkommt, und sagt dem Modell in einem
Satz, welches Bild zu welcher Figur gehoert. Aktiv mit `--figure-cards` oder
`higgsfield.figure_cards: true` in `book.yaml`.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

import yaml

from lib.illustration_vignette import _candidates, look_for, person_entries

CARDS_DIRNAME = "figures"
STAGES_FILE = "stages.yaml"
CARD_SUFFIXES = (".png", ".jpg", ".jpeg")
MAX_CARDS = 3  # Referenztest: drei Karten je Bild; mehr Referenzen verwaessern die Gesichter
REFERENCE_NOTE = (
    "Gesichter der Figuren folgen den Referenzbildern: {order}. "
    "Kleidung und Alter richten sich nach der Szene. "
    "Karten, Briefe und Schilder sind unbeschriftete Flächen."
)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def cards_dir(book_root: Path) -> Path:
    return book_root / "assets" / CARDS_DIRNAME


def list_cards(book_root: Path) -> dict[str, Path]:
    """Dateiname ohne Endung -> Pfad (PNG vor JPG, wenn beides da ist)."""
    folder = cards_dir(book_root)
    cards: dict[str, Path] = {}
    if not folder.is_dir():
        return cards
    for suffix in reversed(CARD_SUFFIXES):
        for path in sorted(folder.glob(f"*{suffix}")):
            cards[path.stem.lower()] = path
    return cards


def _chapter_key(value: Any) -> str:
    text = str(value or "").strip()
    return text.zfill(3) if text.isdigit() else text


def load_stages(book_root: Path) -> dict[str, dict[str, str]]:
    """Lebensabschnitte: Karte (Dateiname ohne Endung) -> {figure, from, to}.

    `assets/figures/stages.yaml`, z. B. `peter-jung: {figure: Peter, from: "001", to: "003"}`.
    Eine Karte mit Eintrag gilt nur in ihrem Kapitelbereich und ersetzt dort die
    Karte ohne Eintrag derselben Figur. Ohne Datei gibt es keine Lebensabschnitte.
    """
    path = cards_dir(book_root) / STAGES_FILE
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    stages: dict[str, dict[str, str]] = {}
    for stem, item in data.items() if isinstance(data, dict) else []:
        if isinstance(item, dict) and item.get("figure"):
            stages[str(stem).lower()] = {
                "figure": slug(item["figure"]),
                "from": _chapter_key(item.get("from")),
                "to": _chapter_key(item.get("to")),
            }
    return stages


def stage_applies(stage: dict[str, str], chapter: str | None) -> bool:
    key = _chapter_key(chapter)
    if not key:
        return False
    return (not stage["from"] or key >= stage["from"]) and (not stage["to"] or key <= stage["to"])


def select_cards(
    book_root: Path,
    entries: Iterable[dict[str, Any]] | None,
    figure_names: Iterable[str],
    limit: int = MAX_CARDS,
    chapter: str | None = None,
) -> list[tuple[str, Path]]:
    """Karten fuer die Figuren eines Bildes, in Reihenfolge der Figuren, ohne Doppelte.

    Mit `chapter` ersetzt die Lebensabschnitts-Karte (stages.yaml) die allgemeine der Figur.
    """
    cards = list_cards(book_root)
    if not cards:
        return []
    stages = load_stages(book_root)
    by_figure: dict[str, Path] = {stem: path for stem, path in cards.items() if stem not in stages}
    for stem, path in cards.items():
        stage = stages.get(stem)
        if stage and stage_applies(stage, chapter):
            by_figure[stage["figure"]] = path
    cards = by_figure
    table: dict[str, str] = {name.replace("-", " "): str(path) for name, path in cards.items()}
    for entry in person_entries(entries):
        names = _candidates(entry)
        path = next((cards[slug(n)] for n in names if slug(n) in cards), None)
        if path is not None:
            for name in names:
                table.setdefault(name.lower(), str(path))
    chosen: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for figure in figure_names:
        hit = look_for(table, figure)
        if hit and hit not in seen:
            seen.add(hit)
            chosen.append((figure, Path(hit)))
        if len(chosen) >= limit:
            break
    return chosen


def reference_note(names: list[str], first_image: int = 1) -> str:
    """Satz fuer den Prompt; `first_image` ist die Nummer der ersten Karte unter allen --image."""
    order = ", ".join(f"Bild {index} ist {name}" for index, name in enumerate(names, start=first_image))
    return REFERENCE_NOTE.format(order=order)
