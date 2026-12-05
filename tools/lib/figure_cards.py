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

from lib.illustration_vignette import _candidates, look_for, person_entries

CARDS_DIRNAME = "figures"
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


def select_cards(
    book_root: Path,
    entries: Iterable[dict[str, Any]] | None,
    figure_names: Iterable[str],
    limit: int = MAX_CARDS,
) -> list[tuple[str, Path]]:
    """Karten fuer die Figuren eines Bildes, in Reihenfolge der Figuren, ohne Doppelte."""
    cards = list_cards(book_root)
    if not cards:
        return []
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
