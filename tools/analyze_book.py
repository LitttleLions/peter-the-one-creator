"""
analyze_book.py - Buch-Analyse fuer die Editions-Module
=======================================================

Zieht je Kapitel Figuren, Orte, Begriffe und Beziehungen aus den DE-Szenen,
fuehrt sie zu `books/<id>/work/bible/book_bible.json` zusammen und kann
`names.yaml` daraus ergaenzen (erst Plan, dann Anwenden).

    python tools/analyze_book.py --book aelita --provider none            # Heuristik, kostenlos
    python tools/analyze_book.py --book aelita --provider openrouter --dry-run
    python tools/analyze_book.py --book aelita --provider openrouter --chapter 001
    python tools/analyze_book.py --book aelita --names plan
    python tools/analyze_book.py --book aelita --names apply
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

from lib.book_analysis import (  # noqa: E402
    AnalysisError,
    PROVIDERS,
    analyze_book,
    apply_names_sync,
    chapter_ids,
    bible_path,
    load_bible,
    plan_names_sync,
    set_character_status,
)
from lib.atomic_json import write_json_atomic  # noqa: E402
from lib.book_project import find_book as find_book_project  # noqa: E402
from lib.name_registry import load_names, write_names  # noqa: E402
from lib.output_paths import book_output_root  # noqa: E402
from lib.rf_characters import render_plan  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Buch-Analyse (Bible) und names.yaml-Abgleich")
    parser.add_argument("--book", required=True, help="Buch-ID")
    parser.add_argument("--style", help="Stil (Default: style_mode des Buchs)")
    parser.add_argument("--chapter", help="nur dieses Kapitel (z. B. 001)")
    parser.add_argument("--from", dest="start", help="erstes Kapitel eines Bereichs")
    parser.add_argument("--to", dest="end", help="letztes Kapitel eines Bereichs")
    parser.add_argument("--provider", default="auto", choices=PROVIDERS, help="auto (Cache, sonst Heuristik), none (Heuristik), openrouter (LLM)")
    parser.add_argument("--model", help="OpenRouter-Modell")
    parser.add_argument("--dry-run", action="store_true", help="nichts schreiben, keine API-Aufrufe; zeigt Plan und Schaetzung")
    parser.add_argument("--overwrite", action="store_true", help="vorhandene Kapitel-Analysen neu erzeugen")
    parser.add_argument("--characters", choices=("list", "approve", "reject"), help="Figuren der Bible auflisten oder freigeben/ablehnen (nur freigegebene kommen ins Personenverzeichnis)")
    parser.add_argument("--ids", help="Figuren-IDs, mit Komma getrennt (fuer --characters approve|reject)")
    parser.add_argument("--all", action="store_true", dest="all_proposed", help="mit --characters approve: alle noch nicht entschiedenen Figuren freigeben")
    parser.add_argument("--names", choices=("plan", "apply"), help="names.yaml aus der Bible ergaenzen: plan zeigt, apply schreibt")
    return parser.parse_args(argv)


def select_chapters(all_ids: list[str], args: argparse.Namespace) -> list[str] | None:
    if args.chapter:
        return [args.chapter]
    if args.start or args.end:
        low = args.start or all_ids[0]
        high = args.end or all_ids[-1]
        return [c for c in all_ids if low <= c <= high]
    return None


def run_characters(book: dict, args: argparse.Namespace) -> int:
    path = bible_path(book_output_root(REPO_ROOT, book))
    bible = load_bible(book_output_root(REPO_ROOT, book))
    if args.characters == "list":
        for char in bible.get("characters") or []:
            print(f"{char.get('status', 'proposed'):<9} {char['id']:<28} {char['first_chapter']}  {char['name']} - {char.get('role_at_intro') or '(keine Rolle)'}")
        return 0
    ids = [part.strip() for part in (args.ids or "").split(",") if part.strip()]
    if args.characters == "reject" and args.all_proposed:
        print("--all gilt nur fuer approve.", file=sys.stderr)
        return 1
    if not ids and not args.all_proposed:
        print("Bitte --ids oder (bei approve) --all angeben.", file=sys.stderr)
        return 1
    status = "approved" if args.characters == "approve" else "rejected"
    changed = set_character_status(bible, ids, status, all_proposed=args.all_proposed and status == "approved")
    write_json_atomic(path, bible)
    print(f"{len(changed)} Figur(en) auf {status} gesetzt." + (": " + ", ".join(changed) if changed else ""))
    return 0


def run_names(book: dict, args: argparse.Namespace) -> int:
    names_file = book.get("names_file")
    if not names_file:
        print("Buch hat keine names_file.", file=sys.stderr)
        return 1
    path = REPO_ROOT / str(names_file)
    entries = load_names(path)
    bible = load_bible(book_output_root(REPO_ROOT, book))
    same_language = str(book.get("source_lang") or "") == str(book.get("target_lang") or "")
    actions = plan_names_sync(entries, bible, same_language=same_language)
    print(render_plan(actions) if actions else "Nichts zu ergaenzen.")
    if args.names == "plan" or not actions:
        if actions:
            print("\nNur Plan. Mit --names apply schreiben.")
        return 0
    write_names(path, apply_names_sync(entries, actions))
    print(f"\n{len(actions)} Aenderung(en) in {path} geschrieben.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        book = find_book_project(REPO_ROOT, args.book)
    except Exception as exc:  # find_book nennt aehnliche IDs in der Meldung
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    style = args.style or str(book.get("style_mode") or "")
    if not style:
        print("Kein Stil angegeben und kein style_mode im Buch.", file=sys.stderr)
        return 1
    if args.characters:
        try:
            return run_characters(book, args)
        except AnalysisError as exc:
            print(f"Fehler: {exc}", file=sys.stderr)
            return 1
    if args.names:
        try:
            return run_names(book, args)
        except AnalysisError as exc:
            print(f"Fehler: {exc}", file=sys.stderr)
            return 1

    output_root = book_output_root(REPO_ROOT, book)
    all_ids = chapter_ids(output_root, style)
    if not all_ids:
        print(f"Keine DE-Szenen fuer Stil {style} gefunden.", file=sys.stderr)
        return 1
    try:
        report = analyze_book(
            repo_root=REPO_ROOT,
            book=book,
            style=style,
            chapters=select_chapters(all_ids, args),
            provider=args.provider,
            model=args.model,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
            log=print,
        )
    except AnalysisError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1

    counts: dict[str, int] = {}
    for row in report["chapters"]:
        counts[row["action"]] = counts.get(row["action"], 0) + 1
    print(("Trockenlauf: " if args.dry_run else "") + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    if args.dry_run and counts.get("openrouter"):
        print(f"Geschaetzte Eingabe: ca. {report['estimated_input_tokens']} Tokens ({counts['openrouter']} Aufrufe plus Retry).")
    if report["stale"]:
        print("Veraltet (Text geaendert, Analyse nicht ueberschrieben): " + ", ".join(report["stale"]))
    if report.get("bible"):
        print(f"Bible: {report['bible']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
