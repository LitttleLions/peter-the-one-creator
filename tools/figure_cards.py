"""
figure_cards.py
===============

Figurenkarten (Phase 7.3): je Figur ein Referenzbild unter books/<id>/assets/figures/<name>.png.

  --list                      vorhandene Karten und Figuren mit `visual` zeigen
  --adopt-test                Portraits aus work/figure-test/portraits/ als Karten uebernehmen
  --figure NAME [--figure ..] fehlende Karten planen (kostenlos); mit --allow-paid-generation erzeugen

Erzeugung: gleiches Modell und gleiche Einstellungen wie der Referenztest
(gpt_image_2_6, 1k, medium, 3:4). Vorhandene Karten werden nie ueberschrieben.
Aktiv beim Kapitelbild mit `--figure-cards` oder `higgsfield.figure_cards: true`.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import figure_reference_test as frt  # noqa: E402
import generate_illustration as gi  # noqa: E402
from lib.figure_cards import cards_dir, list_cards, slug  # noqa: E402


def adopt_test_portraits(book_root: Path, test_base: Path, neutral: bool = False) -> list[Path]:
    """Kopiert Test-Portraits, fuer die es noch keine Karte gibt."""
    cards = list_cards(book_root)
    copied: list[Path] = []
    folder = test_base / ("portraits-neutral" if neutral else "portraits")
    for source in sorted(folder.glob("*.*")) if folder.is_dir() else []:
        if source.suffix.lower() not in (".png", ".jpg", ".jpeg") or source.stem.lower() in cards:
            continue
        target = cards_dir(book_root) / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied.append(target)
    return copied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--book", required=True)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--adopt-test", action="store_true")
    parser.add_argument(
        "--neutral", action="store_true",
        help="Karten ohne Kostuem (Kopf und Schultern, schlichtes Hemd); gilt fuer --adopt-test und --figure",
    )
    parser.add_argument("--figure", action="append", default=[])
    parser.add_argument("--allow-paid-generation", action="store_true")
    args = parser.parse_args(argv)

    book = gi.find_book_project(gi.REPO_ROOT, args.book)
    book_root = gi.REPO_ROOT / str(book["book_root"])

    if args.adopt_test:
        for path in adopt_test_portraits(book_root, frt.test_dir(book), args.neutral):
            print(f"uebernommen: {path}")
    if args.list or not (args.figure or args.adopt_test):
        cards = list_cards(book_root)
        print(f"Karten ({len(cards)}) in {cards_dir(book_root)}:")
        for name, path in sorted(cards.items()):
            print(f"  {name}: {path.name}")
    missing = [name for name in args.figure if slug(name) not in list_cards(book_root)]
    for name in args.figure:
        if name not in missing:
            print(f"Karte vorhanden, uebersprungen: {name}")
    if not missing:
        return 0

    looks = dict(frt.figure_looks_for(book, tuple(missing)))
    hf = frt.hf_executable()
    credits = frt.credits_per_image(hf)
    print(f"{len(missing)} Karte(n) zu erzeugen: {', '.join(missing)} = {credits * len(missing):g} Credits "
          f"({frt.MODEL}, {frt.SIZE}, {frt.RENDER_QUALITY})")
    if not args.allow_paid_generation:
        for name in missing:
            print(f"- {name}: {frt.portrait_prompt(book, name, looks[name], args.neutral)}")
        print("Nur Plan. Zum Erzeugen --allow-paid-generation setzen.")
        return 0
    for name in missing:
        prompt = frt.portrait_prompt(book, name, looks[name], args.neutral)
        path = frt.generate_image(hf, cards_dir(book_root) / slug(name), prompt)
        print(f"erzeugt: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
