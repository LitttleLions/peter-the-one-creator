"""
figure_reference_test.py
========================

Phase 7.2 des Editions-Plans: bringen Referenzbilder je Figur den Kapitelbildern
mehr Figurenkonsistenz als reiner Text?

Ablauf (jede Stufe einzeln, bezahlte Stufen nur mit --allow-paid-generation):

  plan       Prompts, Anzahl Bilder und Credits anzeigen (kostenlos, kein Job)
  portraits  je Figur ein Referenzportrait erzeugen
  chapters   je Kapitel ein Bild nur mit Text und eines mit Referenzportraits
  sheet      Vergleichsblatt (HTML) aus den vorhandenen Bildern bauen (kostenlos)

Alles landet unter books/<id>/work/figure-test/. assets/chapter bleibt unberuehrt.
Vorhandene Bilder werden nie ueberschrieben (Wiederaufnahme nach Abbruch moeglich).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).parent))

import generate_illustration as gi  # noqa: E402
from lib.figure_cards import cards_dir, list_cards, reference_note, select_cards  # noqa: E402
from lib.higgsfield_models import size_cli_args  # noqa: E402
from lib.illustration_vignette import figure_looks, look_for  # noqa: E402
from lib.output_paths import book_output_root  # noqa: E402

MODEL = "gpt_image_2_6"
ASPECT = "3:4"
SIZE = "1k"
RENDER_QUALITY = "medium"
FIGURES = ("Peter", "Sofja", "Alexei")
CHAPTERS = ("002", "004", "007", "011")
REFERENCE_NOTE = "Gesichter, Frisur und Kleidung der Figuren folgen den Referenzbildern: {order}."
PORTRAIT_FRAME = (
    "Halbportrait, frontal, ruhiger Blick, neutraler heller Hintergrund, gleichmaessiges Licht, "
    "nur diese eine Person."
)
NEUTRAL_FRAME = (
    "Kopf und Schultern, frontal, ruhiger Blick, schlichtes helles Leinenhemd ohne Schmuck, Orden, "
    "Schaerpe oder Kopfbedeckung, neutraler heller Hintergrund, gleichmaessiges Licht, nur diese eine Person."
)
# Dritter Test: Karten je Lebensabschnitt, dazu ein Unterscheidungsmerkmal je Figur (Stand der Handlung:
# Kapitel 002 = Peter als Junge, ab 004 junger Mann). (Dateiname, Figur, Zusatz, ab Kapitel, bis Kapitel)
STAGE_CARDS = (
    ("peter-jung", "Peter", "Junge von etwa zehn Jahren, kein Bart, dunkles lockiges Haar.", "001", "003"),
    ("peter", "Peter", "Junger Mann Mitte zwanzig, hochgewachsen, dunkles lockiges Haar, schmaler Schnurrbart.", "", ""),
    ("sofja", "Sofja", "Frau Mitte dreissig, dunkles Haar zu einem Knoten im Nacken gesteckt.", "", ""),
    ("alexei", "Alexei", "Junger Mann Anfang zwanzig, glattes hellbraunes Haar, glatt rasiert, schmales Gesicht.", "", ""),
)
VOLTA_HF = (
    Path(os.environ.get("LOCALAPPDATA", ""))
    / "Volta/tools/image/packages/@higgsfield/cli/node_modules/@higgsfield/cli/vendor/hf.exe"
)


def hf_executable() -> str:
    """`hf.exe` direkt aufrufen: der Node-Wrapper `higgsfield.cmd` bricht hier mit spawn UNKNOWN ab."""
    # Kein `which hf`: der Name gehoert auch dem Hugging-Face-Programm.
    for candidate in (os.environ.get("HIGGSFIELD_BIN"), str(VOLTA_HF)):
        if candidate and Path(candidate).exists():
            return candidate
    raise SystemExit("Higgsfield-Programm hf nicht gefunden (Umgebungsvariable HIGGSFIELD_BIN setzen).")


def test_dir(book: dict[str, Any]) -> Path:
    return book_output_root(gi.REPO_ROOT, book) / "figure-test"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def figure_looks_for(book: dict[str, Any], names: tuple[str, ...] = FIGURES) -> list[tuple[str, str]]:
    looks = figure_looks(gi.book_name_entries(book))
    result = []
    for name in names:
        look = look_for(looks, name)
        if not look:
            raise SystemExit(f"Figur {name!r} hat kein `visual` in der Namensdatei.")
        result.append((name, gi.clip_sentences(look, gi.FIGURE_LOOK_LIMIT).rstrip(".")))
    return result


def style_parts(book: dict[str, Any]) -> list[str]:
    world = gi.clip_sentences(gi.load_illustration_world(book), gi.PROMPT_WORLD_LIMIT)
    style = gi.clip_sentences(gi.load_illustration_setting(book), gi.PROMPT_STYLE_LIMIT)
    return [part for part in (world, style) if part]


def _one_line(parts: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(part for part in parts if part)).strip()


def portrait_prompt(book: dict[str, Any], name: str, look: str, neutral: bool = False) -> str:
    """`neutral`: Karte ohne Kostuem (nur Gesicht), damit Kleidung und Alter aus der Szene kommen."""
    return _one_line([f"{name}: {look}.", NEUTRAL_FRAME if neutral else PORTRAIT_FRAME, *style_parts(book)])


def stage_card_prompt(book: dict[str, Any], figure: str, look: str, extra: str) -> str:
    """Kostuemlose Karte mit Lebensabschnitt; `kindlicher Hals` faellt fuer Erwachsene weg."""
    if "Junge" not in extra:
        look = look.replace(", kindlicher Hals", "")
    return _one_line([f"{figure}: {look}.", extra, NEUTRAL_FRAME, *style_parts(book)])


def stage_root(base: Path) -> Path:
    return base / "stage-book"


def chapter_request(book: dict[str, Any], chapter: str) -> gi.IllustrationRequest:
    return gi.IllustrationRequest(
        book_id=str(book["id"]), chapter_id=chapter, scene_number=None,
        style=str(book.get("style_mode") or "stil-01-original"), kind="chapter", model=MODEL,
        moodboard="", images=(), no_reference=True, aspect_ratio=ASPECT, quality=SIZE, overwrite=False,
        render_quality=RENDER_QUALITY, vignette_provider="auto",
    )


def chapter_prompt(
    book: dict[str, Any], chapter: str, figures: list[tuple[str, str]], *, with_references: bool,
    production_note: bool = False, reference_names: list[str] | None = None,
) -> str:
    """`production_note`: Referenzsatz wie im echten Ablauf (lib/figure_cards) statt des Satzes aus dem ersten Test."""
    request = chapter_request(book, chapter)
    _, text = gi.read_scene_text(book, request)
    vignette = gi.resolve_vignette(book, request, text)
    moment = re.sub(r"\s+", " ", (vignette.moment if vignette else "") or "").strip()
    if moment and not moment.endswith((".", "!", "?")):
        moment += "."
    composition = f"Bildausschnitt: {vignette.composition}." if vignette and vignette.composition else ""
    figure_line = "Figuren im Bild: " + "; ".join(f"{name} — {look}" for name, look in figures) + "."
    parts = [moment, figure_line, composition]
    if with_references and production_note:
        parts.append(reference_note(reference_names or [name for name, _ in figures]))
    elif with_references:
        order = ", ".join(f"Bild {index} ist {name}" for index, (name, _) in enumerate(figures, start=1))
        parts.append(REFERENCE_NOTE.format(order=order))
    return _one_line([*parts, *style_parts(book)])


def build_command(hf: str, prompt: str, images: list[Path] | None = None) -> list[str]:
    command = [
        hf, "generate", "create", MODEL, "--prompt", prompt, "--aspect_ratio", ASPECT,
        *size_cli_args(MODEL, SIZE, RENDER_QUALITY),
    ]
    for image in images or []:
        command.extend(["--image", str(image)])
    command.extend(["--wait", "--json"])
    return command


def run_json(command: list[str]) -> Any:
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode != 0:
        raise SystemExit(f"hf endete mit {done.returncode}: {(done.stderr or done.stdout).strip()[:400]}")
    out = done.stdout
    start = min([i for i in (out.find("{"), out.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise SystemExit(f"Keine JSON-Antwort von hf: {out[:300]}")
    return json.loads(out[start:])


def credits_per_image(hf: str) -> float:
    command = [
        hf, "generate", "cost", MODEL, "--prompt", "test", "--aspect_ratio", ASPECT,
        *size_cli_args(MODEL, SIZE, RENDER_QUALITY), "--json",
    ]
    return float(run_json(command)["credits"])


def image_suffix(data: bytes) -> str:
    return ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"


def existing(path_stem: Path) -> Path | None:
    for suffix in (".png", ".jpg"):
        candidate = path_stem.with_suffix(suffix)
        if candidate.exists():
            return candidate
    return None


def generate_image(hf: str, stem: Path, prompt: str, images: list[Path] | None = None) -> Path:
    """Ein bezahlter Job; Antwort und Prompt werden vor dem Download gesichert."""
    found = existing(stem)
    if found:
        return found
    stem.parent.mkdir(parents=True, exist_ok=True)
    result = run_json(build_command(hf, prompt, images))
    stem.with_suffix(".json").write_text(
        json.dumps({"prompt": prompt, "images": [str(i) for i in images or []], "model": MODEL, "result": result},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    url = gi.find_first_url(result)
    if not url:
        raise SystemExit(f"Antwort ohne Bild-URL: {stem.name}")
    data = gi.fetch_image_bytes(url)
    path = stem.with_suffix(image_suffix(data))
    path.write_bytes(data)
    return path


def portrait_stem(base: Path, name: str, neutral: bool = False) -> Path:
    return base / ("portraits-neutral" if neutral else "portraits") / slug(name)


def chapter_stem(base: Path, chapter: str, variant: str) -> Path:
    return base / "chapters" / f"{chapter}-{variant}"


def plan(book: dict[str, Any], base: Path, credits: float | None) -> dict[str, Any]:
    figures = figure_looks_for(book)
    portraits = [{"figure": n, "prompt": portrait_prompt(book, n, look)} for n, look in figures]
    chapters = [
        {
            "chapter": chapter,
            "text": chapter_prompt(book, chapter, figures, with_references=False),
            "reference": chapter_prompt(book, chapter, figures, with_references=True),
        }
        for chapter in CHAPTERS
    ]
    todo_portraits = sum(1 for n, _ in figures if not existing(portrait_stem(base, n)))
    todo_chapters = sum(
        1 for c in CHAPTERS for v in ("text", "ref") if not existing(chapter_stem(base, c, v))
    )
    total = todo_portraits + todo_chapters
    return {
        "model": MODEL, "aspect_ratio": ASPECT, "size": SIZE, "quality": RENDER_QUALITY,
        "portraits": portraits, "chapters": chapters,
        "images_todo": {"portraits": todo_portraits, "chapters": todo_chapters, "total": total},
        "credits_per_image": credits,
        "credits_total": None if credits is None else round(credits * total, 2),
    }


def stage_portraits(hf: str, book: dict[str, Any], base: Path, neutral: bool = False) -> list[Path]:
    figures = figure_looks_for(book)
    return [
        generate_image(hf, portrait_stem(base, name, neutral), portrait_prompt(book, name, look, neutral))
        for name, look in figures
    ]


def stage_chapters_neutral(hf: str, book: dict[str, Any], base: Path) -> list[Path]:
    """Zweiter Test: kostuemlose Karten und der Referenzsatz aus dem echten Ablauf (Variante `ref2`)."""
    figures = figure_looks_for(book)
    portraits = [existing(portrait_stem(base, name, True)) for name, _ in figures]
    if not all(portraits):
        raise SystemExit("Zuerst `portraits-neutral` erzeugen und ansehen.")
    refs = [p for p in portraits if p]
    return [
        generate_image(
            hf, chapter_stem(base, chapter, "ref2"),
            chapter_prompt(book, chapter, figures, with_references=True, production_note=True), refs,
        )
        for chapter in CHAPTERS
    ]


def stage_portraits_stages(hf: str, book: dict[str, Any], base: Path) -> list[Path]:
    """Dritter Test, Teil 1: Karten je Lebensabschnitt samt stages.yaml (in `stage-book/`, nicht im Buch)."""
    folder = cards_dir(stage_root(base))
    looks = dict(figure_looks_for(book, tuple(dict.fromkeys(fig for _, fig, *_ in STAGE_CARDS))))
    paths = [
        generate_image(hf, folder / stem, stage_card_prompt(book, figure, looks[figure], extra))
        for stem, figure, extra, _, _ in STAGE_CARDS
    ]
    stages = {
        stem: {"figure": figure, "from": lo, "to": hi} for stem, figure, _, lo, hi in STAGE_CARDS if lo or hi
    }
    (folder / "stages.yaml").write_text(yaml.safe_dump(stages, allow_unicode=True), encoding="utf-8")
    return paths


def stage_chapters_stages(hf: str, book: dict[str, Any], base: Path) -> list[Path]:
    """Dritter Test, Teil 2: Kapitelbilder (Variante `ref3`) mit Karten, gewaehlt ueber die echte `select_cards`."""
    figures = figure_looks_for(book)
    root = stage_root(base)
    if not list_cards(root):
        raise SystemExit("Zuerst `portraits-stages` erzeugen und ansehen.")
    written = []
    for chapter in CHAPTERS:
        chosen = select_cards(
            root, gi.book_name_entries(book), [name for name, _ in figures], chapter=chapter
        )
        prompt = chapter_prompt(
            book, chapter, figures, with_references=True, production_note=True,
            reference_names=[name for name, _ in chosen],
        )
        written.append(generate_image(hf, chapter_stem(base, chapter, "ref3"), prompt, [p for _, p in chosen]))
    return written


def stage_chapters(hf: str, book: dict[str, Any], base: Path) -> list[Path]:
    figures = figure_looks_for(book)
    portraits = [existing(portrait_stem(base, name)) for name, _ in figures]
    if not all(portraits):
        raise SystemExit("Zuerst `portraits` erzeugen und ansehen.")
    refs = [p for p in portraits if p]
    written = []
    for chapter in CHAPTERS:
        text_prompt = chapter_prompt(book, chapter, figures, with_references=False)
        ref_prompt = chapter_prompt(book, chapter, figures, with_references=True)
        written.append(generate_image(hf, chapter_stem(base, chapter, "text"), text_prompt))
        written.append(generate_image(hf, chapter_stem(base, chapter, "ref"), ref_prompt, refs))
    return written


def sheet_html(base: Path, figures: list[str], chapters: tuple[str, ...] = CHAPTERS) -> str:
    def img(path: Path | None, label: str) -> str:
        if not path:
            return f"<td class='missing'>{html.escape(label)}: fehlt</td>"
        rel = path.relative_to(base).as_posix()
        return f"<td><img src='{html.escape(rel)}' alt='{html.escape(label)}'><div>{html.escape(label)}</div></td>"

    rows = ["<tr>" + "".join(img(existing(portrait_stem(base, n)), n) for n in figures) + "</tr>"]
    if any(existing(portrait_stem(base, n, True)) for n in figures):
        rows.append(
            "<tr>" + "".join(img(existing(portrait_stem(base, n, True)), f"{n} (neutral)") for n in figures) + "</tr>"
        )
    stage_cards = list_cards(stage_root(base))
    if stage_cards:
        rows.append("<tr>" + "".join(img(path, f"Lebensabschnitt: {stem}") for stem, path in stage_cards.items()) + "</tr>")
    extra = [
        ("ref2", "Referenz neutral + neue Saetze"),
        ("ref3", "Referenz je Lebensabschnitt"),
    ]
    extra = [(v, label) for v, label in extra if any(existing(chapter_stem(base, c, v)) for c in chapters)]
    chapter_rows = [
        f"<tr><th>Kapitel {html.escape(c)}</th>{img(existing(chapter_stem(base, c, 'text')), 'nur Text')}"
        f"{img(existing(chapter_stem(base, c, 'ref')), 'mit Referenz')}"
        + "".join(img(existing(chapter_stem(base, c, v)), label) for v, label in extra)
        + "</tr>"
        for c in chapters
    ]
    return (
        "<!doctype html><meta charset='utf-8'><title>Figurenkonsistenz: Referenztest</title>"
        "<style>body{font:14px sans-serif;margin:24px}img{width:260px;display:block}"
        "td,th{padding:8px;vertical-align:top;text-align:left}.missing{color:#999}</style>"
        f"<h1>Referenztest ({MODEL}, {SIZE}, {RENDER_QUALITY})</h1><h2>Referenzportraits</h2>"
        f"<table>{''.join(rows)}</table><h2>Kapitelbilder: nur Text gegen Referenz</h2>"
        f"<table>{''.join(chapter_rows)}</table>"
    )


def stage_sheet(book: dict[str, Any], base: Path) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    path = base / "vergleich.html"
    path.write_text(sheet_html(base, [n for n, _ in figure_looks_for(book)]), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--book", required=True)
    parser.add_argument(
        "--stage",
        choices=(
            "plan", "portraits", "chapters", "portraits-neutral", "chapters-neutral",
            "portraits-stages", "chapters-stages", "sheet",
        ),
        default="plan",
    )
    parser.add_argument("--allow-paid-generation", action="store_true")
    args = parser.parse_args(argv)

    book = gi.find_book_project(gi.REPO_ROOT, args.book)
    base = test_dir(book)
    hf = hf_executable()
    if args.stage == "plan":
        print(json.dumps(plan(book, base, credits_per_image(hf)), ensure_ascii=False, indent=2))
        return 0
    if args.stage == "sheet":
        print(stage_sheet(book, base))
        return 0
    if not args.allow_paid_generation:
        raise SystemExit("Bezahlte Stufe: --allow-paid-generation setzen (vorher `--stage plan` pruefen).")
    runners = {
        "portraits": lambda: stage_portraits(hf, book, base),
        "portraits-neutral": lambda: stage_portraits(hf, book, base, neutral=True),
        "chapters": lambda: stage_chapters(hf, book, base),
        "chapters-neutral": lambda: stage_chapters_neutral(hf, book, base),
        "portraits-stages": lambda: stage_portraits_stages(hf, book, base),
        "chapters-stages": lambda: stage_chapters_stages(hf, book, base),
    }
    for path in runners[args.stage]():
        print(path)
    print(stage_sheet(book, base))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
