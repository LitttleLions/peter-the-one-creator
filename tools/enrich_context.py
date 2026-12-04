"""
enrich_context.py - Kontextseiten fuer das Editions-Modul `context_page`
=======================================================================

Erzeugt je Kapitel eine Kontextseite (drei Absaetze, 1100-1450 Zeichen) nach
`work/enrichment/<stil>/context/NNN.json` (Status `proposed`). Nur freigegebene
Seiten (`approved`) kommen beim Export vor das Kapitel. Vorhandene Dateien
bleiben ohne --overwrite unberuehrt; freigegebene oder bearbeitete Seiten
bleiben auch mit --overwrite erhalten.

    python tools/enrich_context.py --book aelita --chapter 003 --dry-run
    python tools/enrich_context.py --book aelita --from 001 --to 003
    python tools/enrich_context.py --book aelita --status list
    python tools/enrich_context.py --book aelita --status approve --chapter 003
    python tools/enrich_context.py --book aelita --check

Die Erzeugung ist kostenpflichtig: vorher mit --dry-run die Kosten ansehen.
Das Zeit-Zitat (Modul `epigraph`) kommt NICHT aus der KI, sondern aus der
kuratierten Datei `work/mottos.yaml`.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from lib.book_analysis import chapter_ids  # noqa: E402
from lib.book_project import find_book as find_book_project  # noqa: E402
from lib.cost_estimate import format_estimate  # noqa: E402
from lib.edition_extras import (  # noqa: E402
    CONTEXT_MAX_CHARS,
    CONTEXT_MIN_CHARS,
    ExtrasError,
    check_extras,
    context_dir,
    context_length,
    context_path,
    enrich_context,
    enrich_mottos,
    load_context,
    save_context,
    set_context_status,
)
from lib.enrich_footnotes import EnrichError, chapter_key  # noqa: E402
from lib.output_paths import book_output_root  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Kontextseiten je Kapitel erzeugen, pruefen und freigeben")
    parser.add_argument("--book", required=True, help="Buch-ID")
    parser.add_argument("--style", help="Stil (Default: style_mode des Buchs)")
    parser.add_argument("--chapter", help="nur dieses Kapitel (z. B. 003)")
    parser.add_argument("--from", dest="start", help="erstes Kapitel eines Bereichs")
    parser.add_argument("--to", dest="end", help="letztes Kapitel eines Bereichs")
    parser.add_argument("--model", help="OpenRouter-Modell")
    parser.add_argument("--dry-run", action="store_true", help="nichts schreiben, keine API-Aufrufe; zeigt Plan und Kostenschaetzung")
    parser.add_argument("--json", action="store_true", dest="as_json", help="mit --dry-run: Bericht als JSON")
    parser.add_argument("--overwrite", action="store_true", help="vorhandene Dateien neu erzeugen (freigegebene/bearbeitete bleiben)")
    parser.add_argument("--status", choices=("list", "approve", "reject"), help="Seiten auflisten, freigeben oder ablehnen")
    parser.add_argument("--check", action="store_true", help="Pruefregeln anzeigen (nur Hinweise, Exit-Code 0)")
    parser.add_argument(
        "--mottos", action="store_true",
        help="statt Kontextseiten zeittypische Zeit-Zitate vorschlagen (work/mottos.yaml, Status proposed)",
    )
    args = parser.parse_args(argv)
    generating = args.dry_run or args.overwrite or args.model
    if args.mottos and (args.status or args.check):
        parser.error("--mottos gilt nur zum Erzeugen (Freigabe der Zitate im Dashboard)")
    if (args.status or args.check) and generating:
        parser.error("--status/--check lassen sich nicht mit Erzeugungs-Optionen kombinieren")
    if args.status and args.check:
        parser.error("--status und --check nicht gemeinsam")
    if args.as_json and not args.dry_run:
        parser.error("--json gilt nur mit --dry-run")
    return args


def select_chapters(all_ids: list[str], args: argparse.Namespace) -> list[str]:
    if args.chapter:
        return [args.chapter]
    if args.start or args.end:
        low = chapter_key(args.start) if args.start else None
        high = chapter_key(args.end) if args.end else None
        return [
            c for c in all_ids
            if (low is None or chapter_key(c) >= low) and (high is None or chapter_key(c) <= high)
        ]
    return list(all_ids)


def existing_chapters(output_root: Path, style: str) -> list[str]:
    folder = context_dir(output_root, style)
    return sorted((p.stem for p in folder.glob("*.json")), key=chapter_key) if folder.exists() else []


def run_status(output_root: Path, style: str, args: argparse.Namespace) -> int:
    chapters = select_chapters(existing_chapters(output_root, style), args)
    if args.status != "list" and not (args.chapter or args.start or args.end):
        print("Bitte --chapter oder --from/--to angeben (Freigabe nie blind fuer das ganze Buch).", file=sys.stderr)
        return 1
    changed = 0
    failed = 0
    for chapter_id in chapters:
        path = context_path(output_root, style, chapter_id)
        page = load_context(path)
        if page is None:
            continue
        if args.status == "list":
            print(f"{page.status:<9} {chapter_id:<5} {context_length(page.paragraphs):>5} Zeichen  {page.source}")
            continue
        try:
            set_context_status(page, "approved" if args.status == "approve" else "rejected")
        except ExtrasError as exc:
            print(f"Fehler: {exc}", file=sys.stderr)
            failed += 1
            continue
        save_context(path, page)
        changed += 1
        print(f"Kapitel {chapter_id} -> {page.status}")
    if args.status != "list":
        print(f"{changed} Seite(n) gesetzt.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    book = find_book_project(REPO_ROOT, args.book)
    style = args.style or str(book.get("style_mode") or "")
    if not style:
        print("Kein Stil angegeben und kein style_mode im Buch.", file=sys.stderr)
        return 1
    output_root = book_output_root(REPO_ROOT, book)
    try:
        if args.status:
            return run_status(output_root, style, args)
        all_ids = chapter_ids(output_root, style)
        if not all_ids:
            print(f"Keine DE-Szenen fuer Stil {style} gefunden.", file=sys.stderr)
            return 1
        if args.check:
            problems = check_extras(output_root, style, select_chapters(all_ids, args))
            for problem in problems:
                print(f"Hinweis: {problem}")
            print(f"{len(problems)} Hinweis(e). Soll: {CONTEXT_MIN_CHARS}-{CONTEXT_MAX_CHARS} Zeichen je Seite.")
            return 0
        run = enrich_mottos if args.mottos else enrich_context
        report = run(
            repo_root=REPO_ROOT, book=book, style=style, chapters=select_chapters(all_ids, args),
            model=args.model, overwrite=args.overwrite, dry_run=args.dry_run,
            log=(lambda _m: None) if args.as_json else print,
        )
    except (EnrichError, ExtrasError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    counts: dict[str, int] = {}
    for row in report["chapters"]:
        counts[row["action"]] = counts.get(row["action"], 0) + 1
    print(("Trockenlauf: " if args.dry_run else "") + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    if counts.get("openrouter"):
        print("Schätzung: " + format_estimate(report["estimate"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
