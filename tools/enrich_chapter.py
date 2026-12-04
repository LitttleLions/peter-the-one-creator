"""
enrich_chapter.py - Fussnoten fuer die Editions-Module
======================================================

Erzeugt Fussnoten-Vorschlaege je Kapitel nach `work/enrichment/<stil>/NNN.json`
(Status `proposed`). Nur freigegebene Noten (`approved`) kommen beim Export ins
Buch; der Originaltext bleibt unveraendert. Vorhandene Dateien werden nicht
angefasst (ohne --overwrite); freigegebene oder bearbeitete Noten bleiben auch
bei --overwrite erhalten.

    python tools/enrich_chapter.py --book aelita --chapter 003 --provider openrouter --dry-run
    python tools/enrich_chapter.py --book aelita --from 001 --to 003 --provider openrouter
    python tools/enrich_chapter.py --book aelita --provider none            # Kandidaten aus der Bible, ohne API
    python tools/enrich_chapter.py --book aelita --status list --chapter 003
    python tools/enrich_chapter.py --book aelita --status approve --chapter 003 --all
    python tools/enrich_chapter.py --book aelita --status reject --ids fn_003_02
    python tools/enrich_chapter.py --book aelita --check

provider: auto = Cache, sonst Kandidaten aus der Bible; none = Kandidaten aus der
Bible (ohne Notentext, nicht freigebbar); openrouter = KI (kostenpflichtig,
vorher mit --dry-run die Kosten ansehen).
"""
from __future__ import annotations

import argparse
import io
import json
import re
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
from lib.enrich_footnotes import (  # noqa: E402
    INTENSITY_RATES,
    PROVIDERS,
    EnrichError,
    _scenes_digest,
    check_enrichment,
    chapter_key,
    enrich_chapters,
    enrichment_dir,
    enrichment_path,
    load_enrichment,
    read_scenes,
    save_enrichment,
    set_footnote_status,
)
from lib.output_paths import book_output_root  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
_ID_CHAPTER = re.compile(r"^fn_(.+)_\d+$")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fussnoten je Kapitel erzeugen, pruefen und freigeben")
    parser.add_argument("--book", required=True, help="Buch-ID")
    parser.add_argument("--style", help="Stil (Default: style_mode des Buchs)")
    parser.add_argument("--chapter", help="nur dieses Kapitel (z. B. 003)")
    parser.add_argument("--from", dest="start", help="erstes Kapitel eines Bereichs")
    parser.add_argument("--to", dest="end", help="letztes Kapitel eines Bereichs")
    parser.add_argument("--provider", default="auto", choices=PROVIDERS, help="auto (Cache, sonst Bible-Kandidaten), none (Bible-Kandidaten), openrouter (KI)")
    parser.add_argument("--model", help="OpenRouter-Modell")
    parser.add_argument("--intensity", choices=tuple(INTENSITY_RATES), help="Dichte (Default: edition.modules.footnotes.intensity aus export.yaml)")
    parser.add_argument("--dry-run", action="store_true", help="nichts schreiben, keine API-Aufrufe; zeigt Plan und Kostenschaetzung")
    parser.add_argument("--json", action="store_true", dest="as_json", help="mit --dry-run: Bericht als JSON")
    parser.add_argument("--overwrite", action="store_true", help="vorhandene Dateien neu erzeugen (freigegebene/bearbeitete Noten bleiben)")
    parser.add_argument("--status", choices=("list", "approve", "reject"), help="Noten auflisten, freigeben oder ablehnen")
    parser.add_argument("--ids", help="Noten-IDs, mit Komma getrennt (fn_<Kapitel>_<nn>)")
    parser.add_argument("--all", action="store_true", dest="all_proposed", help="mit --status approve: alle noch nicht entschiedenen Noten freigeben")
    parser.add_argument("--check", action="store_true", help="Pruefregeln anzeigen (nur Hinweise, Exit-Code 0)")
    args = parser.parse_args(argv)
    generating = args.dry_run or args.overwrite or args.provider != "auto" or args.model or args.intensity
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


def default_intensity(book: dict) -> str:
    try:
        from export_manuscript import load_export_config

        return str(load_export_config(book)["edition"]["modules"]["footnotes"]["intensity"])
    except Exception:  # noqa: BLE001 - ohne lesbare export.yaml gilt die Standarddichte
        return "medium"


def existing_chapters(output_root: Path, style: str) -> list[str]:
    folder = enrichment_dir(output_root, style)
    return sorted((p.stem for p in folder.glob("*.json")), key=chapter_key) if folder.exists() else []


def run_status(output_root: Path, style: str, args: argparse.Namespace) -> int:
    ids = [part.strip() for part in (args.ids or "").split(",") if part.strip()]
    if args.status != "list":
        if not ids and not args.all_proposed:
            print("Bitte --ids oder (bei approve) --all angeben.", file=sys.stderr)
            return 1
        if args.status == "reject" and args.all_proposed:
            print("--all gilt nur fuer approve.", file=sys.stderr)
            return 1
    chapters = existing_chapters(output_root, style)
    if ids and not args.chapter and not (args.start or args.end):
        chapters = sorted({m.group(1) for i in ids if (m := _ID_CHAPTER.match(i))}, key=chapter_key)
    else:
        chapters = select_chapters(chapters, args)
    remaining = set(ids)
    changed_total = 0
    for chapter_id in chapters:
        path = enrichment_path(output_root, style, chapter_id)
        enrichment = load_enrichment(path)
        if enrichment is None:
            continue
        if args.status == "list":
            for note in enrichment.footnotes:
                text = note.get("note") or "(keine Note)"
                print(f"{note.get('status', 'proposed'):<9} {note['id']:<12} S{note['scene']} A{note['paragraph']:<3} {note['type']:<8} {note['phrase']} - {text}")
            continue
        mine = [i for i in ids if i in {n["id"] for n in enrichment.footnotes}]
        remaining -= set(mine)
        if not mine and not args.all_proposed:
            continue
        status = "approved" if args.status == "approve" else "rejected"
        changed = set_footnote_status(enrichment, mine, status, all_proposed=args.all_proposed)
        if changed:
            save_enrichment(path, enrichment)
            changed_total += len(changed)
            print(f"Kapitel {chapter_id}: {', '.join(changed)} -> {status}")
    if remaining:
        print("Unbekannte Noten-IDs: " + ", ".join(sorted(remaining)), file=sys.stderr)
        return 1
    if args.status != "list":
        print(f"{changed_total} Note(n) gesetzt.")
    return 0


def run_check(output_root: Path, style: str, args: argparse.Namespace) -> int:
    total = 0
    for chapter_id in select_chapters(existing_chapters(output_root, style), args):
        enrichment = load_enrichment(enrichment_path(output_root, style, chapter_id))
        if enrichment is None:
            continue
        scenes = read_scenes(output_root, style, chapter_id)
        for warning in check_enrichment(enrichment, scenes, current_sha=_scenes_digest(scenes)):
            print(f"Hinweis: {warning}")
            total += 1
    print(f"{total} Hinweis(e).")
    return 0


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
        if args.check:
            return run_check(output_root, style, args)

        all_ids = chapter_ids(output_root, style)
        if not all_ids:
            print(f"Keine DE-Szenen fuer Stil {style} gefunden.", file=sys.stderr)
            return 1
        intensity = args.intensity or default_intensity(book)
        report = enrich_chapters(
            repo_root=REPO_ROOT, book=book, style=style, chapters=select_chapters(all_ids, args),
            provider=args.provider, model=args.model, intensity=intensity,
            overwrite=args.overwrite, dry_run=args.dry_run, log=(lambda _m: None) if args.as_json else print,
        )
    except EnrichError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    counts: dict[str, int] = {}
    for row in report["chapters"]:
        counts[row["action"]] = counts.get(row["action"], 0) + 1
    print(("Trockenlauf: " if args.dry_run else "") + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) + f" (Intensität {intensity})")
    if counts.get("openrouter"):
        print("Schätzung: " + format_estimate(report["estimate"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
