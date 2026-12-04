"""
export_manuscript.py
====================

Exportiert fertige DE-Szenen als DOCX, EPUB, A5-PDF oder Taschenbuch-PDF.

Quelle:
    books/<book-id>/work/scenes/de/<style>/<Kapitel>/scene-XX.md

Ausgabe:
    books/<book-id>/exports/<style>/chapter/docx/
    books/<book-id>/exports/<style>/chapter/epub/
    books/<book-id>/exports/<style>/chapter/work/
    books/<book-id>/exports/<style>/book/docx/
    books/<book-id>/exports/<style>/book/epub/
    books/<book-id>/exports/<style>/book/pdf/
    books/<book-id>/exports/<style>/book/print/
    books/<book-id>/exports/<style>/book/work/
"""

from __future__ import annotations

import argparse
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import yaml

from lib.asset_images import MASTER_DIRNAME
from lib.book_project import find_book as find_book_project
from lib.credits import apply_editor_credit, publisher_label
from lib.cast_list import DEFAULT_HEADING as CAST_HEADING, cast_html, cast_markdown, cast_plain_rows, load_cast
from lib.character_cards import (
    CARDS_CSS_EPUB,
    CARDS_CSS_PRINT,
    DEFAULT_HEADING as CARDS_HEADING,
    cards_html,
    cards_markdown,
    cards_plain_rows,
    load_cards,
)
from lib.place_map import (
    DEFAULT_HEADING as PLACE_HEADING,
    PLACE_CSS_EPUB,
    PLACE_CSS_PRINT,
    NOTE as PLACE_NOTE,
    load_place_map,
    place_html,
    place_markdown,
    place_png,
)
from lib.relation_map import (
    DEFAULT_HEADING as RELATION_HEADING,
    RELATION_CSS_EPUB,
    RELATION_CSS_PRINT,
    load_relation_map,
    relation_html,
    relation_markdown,
    relation_png,
)
from lib.edition import load_edition, module_enabled
from lib.edition_extras import CONTEXT_HEADING, ExtrasPlan, build_extras_plan, extras_css
from lib.enrich_footnotes import (
    DEFAULT_GLOSSARY_HEADING as GLOSSARY_HEADING,
    DEFAULT_NOTES_HEADING as NOTES_HEADING,
    FootnotePlan,
    build_footnote_plan,
    md_escape,
)
from lib.print_pdf import count_pdf_pages, export_paperback_interior, write_print_report
from lib.print_spec import (
    CHAPTER_START_MODES,
    ILLUSTRATION_MODES,
    LAYOUT_PROFILES,
    PAPER_KINDS,
    TRIM_SIZES,
    load_print_spec,
    normalize_illustration_mode,
    normalize_layout_profile,
    normalize_paper,
    normalize_trim_size,
)
from lib.print_wrap import (
    concat_pdfs,
    export_print_back_page,
    export_print_cover_page,
    export_print_wrap,
)
from lib.series_catalog import CatalogEntry, catalog_html, catalog_markdown, load_series_catalog
from lib.output_paths import (
    book_exports_root,
    book_output_root,
    find_scene_translations,
    list_chapter_ids_with_source_scenes,
    list_source_scene_paths,
    parse_scene_number,
    source_chapter_path,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_FORMATS = ("docx", "epub", "pdf", "paperback", "paperback-complete", "all")
PRINT_FORMATS = ("paperback", "paperback-complete")


@dataclass
class SceneExport:
    number: int
    text: str


@dataclass
class ChapterExport:
    chapter_id: str
    title: str
    scenes: list[SceneExport]
    missing: list[int]
    ru_count: int
    de_count: int


@dataclass
class ExportResult:
    chapters: list[ChapterExport]
    missing_by_chapter: dict[str, list[int]]
    partial: bool


@dataclass(frozen=True)
class Illustration:
    kind: str
    chapter_id: str
    scene_number: int | None
    path: Path


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data or {}


def find_book(book_id: str | None) -> dict[str, Any]:
    return find_book_project(REPO_ROOT, book_id)


def load_export_config(book: dict[str, Any]) -> dict[str, Any]:
    export_path = REPO_ROOT / book.get("export_config", "")
    data = load_yaml(export_path)
    defaults = data.get("defaults", {}) or {}
    book_cfg = data.get("book", {}) or {}
    meta = {**defaults, **book_cfg}
    for key in ("cover", "front_matter", "output", "illustrations"):
        merged = {
            **(defaults.get(key, {}) or {}),
            **(book_cfg.get(key, {}) or {}),
        }
        if merged:
            meta[key] = merged
    meta.setdefault("title", book.get("title", ""))
    meta.setdefault("author", book.get("author", ""))
    meta.setdefault("language", "de-DE")
    meta.setdefault("cover", defaults.get("cover", {}) or {})
    meta.setdefault("front_matter", defaults.get("front_matter", {}) or {})
    output_cfg = meta.setdefault("output", defaults.get("output", {}) or {})
    output_cfg.setdefault("page_break_before_chapter", True)
    output_cfg.setdefault("page_break_before_scene", False)
    meta.setdefault("illustrations", defaults.get("illustrations", {}) or {})
    structure = book.get("structure") or {}
    meta.setdefault("structure_groups", structure.get("groups") or [])
    meta.setdefault("display", book.get("display") or {})
    meta["appendices"] = data.get("appendices") or []
    meta["print"] = data.get("print") or {}
    meta["edition"] = load_edition(data.get("edition"))
    meta["_base_dir"] = str(export_path.parent)
    return apply_editor_credit(meta)


def sanitize_filename(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = value.strip("-")
    return value or "export"


def yaml_scalar(value: Any) -> str:
    dumped = yaml.safe_dump(
        str(value),
        default_flow_style=True,
        allow_unicode=True,
        sort_keys=False,
    )
    return dumped.splitlines()[0]


def export_dirs(exports_root: Path, style: str, scope: str) -> dict[str, Path]:
    root = exports_root / style / scope
    return {
        "root": root,
        "docx": root / "docx",
        "epub": root / "epub",
        "pdf": root / "pdf",
        "print": root / "print",
        "work": root / "work",
        "manifests": root / "manifests",
    }


def get_title(output_root: Path, chapter_id: str) -> str:
    src = source_chapter_path(output_root, chapter_id)
    if not src.exists():
        return f"Kapitel {chapter_id}"
    for line in src.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            return title or f"Kapitel {chapter_id}"
    return f"Kapitel {chapter_id}"


CONTROL_LINE_PATTERNS = [
    # Scene files may contain LLM-generated wrappers like "## 6",
    # "### Vier" or "## Szene 4". Reader exports should expose only
    # chapter-level structure; Pandoc uses Markdown headings for EPUB nav.
    re.compile(r"^#{1,6}\s+.+$"),
    re.compile(r"^\d+\s*$"),
    re.compile(r"^#{1,6}\s*szene\s+\d+\s*$", re.IGNORECASE),
    re.compile(r"^#{1,6}\s*scene\s+\d+\s*$", re.IGNORECASE),
    re.compile(r"^\*?buch:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^\*?stil:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^\*?erstellt am:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^\*?provider:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^\*?modell:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^\*?tokens?:\s+.*\*?$", re.IGNORECASE),
    re.compile(r"^-{3,}$"),
]


def clean_scene_markdown(text: str) -> str:
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if any(pattern.match(stripped) for pattern in CONTROL_LINE_PATTERNS):
            continue
        if stripped.startswith("Hier ist die ") or stripped.startswith(
            "Hier ist eine "
        ):
            continue
        lines.append(line.rstrip())
    cleaned = "\n".join(lines).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


def markdown_to_plain_blocks(text: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    for raw_block in re.split(r"\n\s*\n", text.strip()):
        block = raw_block.strip()
        if not block:
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", block)
        if heading:
            level = min(len(heading.group(1)), 3)
            blocks.append((f"heading{level}", heading.group(2).strip()))
        else:
            block = re.sub(r"\*\*(.*?)\*\*", r"\1", block)
            block = re.sub(r"\*(.*?)\*", r"\1", block)
            blocks.append(("paragraph", block.replace("\n", " ")))
    return blocks


def collect_chapter(
    output_root: Path,
    chapter_id: str,
    style: str,
    allow_partial: bool,
    source_lang: str = "ru",
) -> ChapterExport:
    source_paths = list_source_scene_paths(output_root, chapter_id, source_lang)
    source_nums = [
        num for path in source_paths
        if (num := parse_scene_number(path, chapter_id)) is not None
    ]
    scene_map = find_scene_translations(output_root, chapter_id, style)
    missing = [num for num in sorted(source_nums) if num not in scene_map]
    if missing and not allow_partial:
        return ChapterExport(
            chapter_id=chapter_id,
            title=get_title(output_root, chapter_id),
            scenes=[],
            missing=missing,
            ru_count=len(source_nums),
            de_count=len(scene_map),
        )
    scenes = []
    for num in sorted(scene_map):
        if source_nums and num not in set(source_nums):
            continue
        text = clean_scene_markdown(scene_map[num].read_text(encoding="utf-8"))
        if text:
            scenes.append(SceneExport(number=num, text=text))
    return ChapterExport(
        chapter_id=chapter_id,
        title=get_title(output_root, chapter_id),
        scenes=scenes,
        missing=missing,
        ru_count=len(source_nums),
        de_count=len(scene_map),
    )


def collect_export(
    output_root: Path,
    style: str,
    scope: str,
    chapter_id: str | None,
    allow_partial: bool,
    source_lang: str = "ru",
) -> ExportResult:
    if scope == "chapter":
        if not chapter_id:
            raise SystemExit("--chapter ist bei --scope chapter erforderlich")
        chapter_ids = [chapter_id]
    else:
        chapter_ids = list_chapter_ids_with_source_scenes(output_root, source_lang)
    chapters = [
        collect_chapter(output_root, cid, style, allow_partial, source_lang)
        for cid in chapter_ids
    ]
    missing = {
        chapter.chapter_id: chapter.missing
        for chapter in chapters
        if chapter.missing
    }
    if missing and not allow_partial:
        return ExportResult(chapters=[], missing_by_chapter=missing, partial=False)
    return ExportResult(
        chapters=[chapter for chapter in chapters if chapter.scenes],
        missing_by_chapter=missing,
        partial=bool(missing),
    )


def document_title(meta: dict[str, Any], scope: str, chapter: ChapterExport | None) -> str:
    title = str(meta.get("title") or "Export")
    if scope == "chapter" and chapter is not None:
        return f"{title} - Kapitel {chapter.chapter_id}"
    return title


def make_cover(
    work_dir: Path,
    title: str,
    author: str,
    style: str,
    scope_label: str,
    meta: dict[str, Any],
) -> Path:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError(
            "Pillow ist fuer Platzhalter-Cover nicht installiert. "
            "Bitte `pip install -r requirements.txt` ausfuehren."
        ) from exc

    cover_cfg = meta.get("cover", {}) or {}
    bg = cover_cfg.get("background", "#f59e0b")
    fg = cover_cfg.get("foreground", "#ffffff")
    img = Image.new("RGB", (1600, 2400), bg)
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype("arial.ttf", 92)
        author_font = ImageFont.truetype("arial.ttf", 54)
        small_font = ImageFont.truetype("arial.ttf", 38)
    except OSError:
        title_font = ImageFont.load_default()
        author_font = ImageFont.load_default()
        small_font = ImageFont.load_default()

    def wrap(text: str, font: ImageFont.ImageFont, width: int) -> list[str]:
        words = text.split()
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if bbox[2] - bbox[0] <= width or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    y = 520
    for line in wrap(title, title_font, 1240):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((1600 - (bbox[2] - bbox[0])) / 2, y), line, fill=fg, font=title_font)
        y += 112
    y += 90
    for line in wrap(author, author_font, 1200):
        bbox = draw.textbbox((0, 0), line, font=author_font)
        draw.text(((1600 - (bbox[2] - bbox[0])) / 2, y), line, fill=fg, font=author_font)
        y += 70
    footer = f"{scope_label} | {style}"
    bbox = draw.textbbox((0, 0), footer, font=small_font)
    draw.text(((1600 - (bbox[2] - bbox[0])) / 2, 2040), footer, fill=fg, font=small_font)
    path = work_dir / "cover.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def resolve_cover_image(path_text: str, base_dir: Path | None = None) -> Path:
    raw = Path(path_text)
    path = raw if raw.is_absolute() else (base_dir or REPO_ROOT) / raw
    if not path.exists():
        raise FileNotFoundError(f"Coverbild nicht gefunden: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"Coverpfad ist keine Datei: {path}")
    return path


def prepare_cover(
    work_dir: Path,
    title: str,
    author: str,
    style: str,
    scope_label: str,
    meta: dict[str, Any],
) -> Path:
    cover_cfg = meta.get("cover", {}) or {}
    image_path = str(cover_cfg.get("image_path") or "").strip()
    mode = str(cover_cfg.get("mode") or "placeholder").strip().lower()
    if mode == "image" or image_path:
        base_dir = Path(str(meta.get("_base_dir") or REPO_ROOT))
        return resolve_cover_image(image_path, base_dir)
    # Automatische Cover-Erkennung: cover.png / cover.jpg / ... in assets/covers/
    auto_cover = find_named_image(book_base_dir(meta) / "assets" / "covers", "cover")
    if auto_cover:
        return auto_cover
    return make_cover(work_dir, title, author, style, scope_label, meta)


def markdown_image_path(path: Path, markdown_path: Path) -> str:
    try:
        rel = path.resolve().relative_to(markdown_path.parent.resolve())
        text = rel.as_posix()
    except ValueError:
        text = path.resolve().as_posix()
    return text.replace(" ", "%20")


def front_matter_config(meta: dict[str, Any]) -> dict[str, Any]:
    return meta.get("front_matter", {}) or {}


def should_show(meta: dict[str, Any], key: str, default: bool = True) -> bool:
    return bool(front_matter_config(meta).get(key, default))


def toc_depth(meta: dict[str, Any]) -> str:
    """Tiefe des Inhaltsverzeichnisses: ``chapters`` (Default) oder ``groups``.

    ``groups`` listet nur die Gruppen (z. B. Buch I-III) statt jedes Kapitel.
    Sinnvoll bei Buechern mit sehr vielen gleichnamigen Kapiteln, wo eine
    Kapitelaufzaehlung den Leser nicht informiert (Beispiel: pharao mit 69
    Eintraegen "Erstes Kapitel" ... "Neunundsechzigstes Kapitel").
    """
    raw = str(front_matter_config(meta).get("toc_depth") or "").strip().lower()
    return "groups" if raw == "groups" else "chapters"


def display_config(meta: dict[str, Any]) -> dict[str, Any]:
    return meta.get("display", {}) or {}


IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def illustrations_config(meta: dict[str, Any]) -> dict[str, Any]:
    return meta.get("illustrations", {}) or {}


def illustrations_enabled(meta: dict[str, Any]) -> bool:
    cfg = illustrations_config(meta)
    return bool(cfg.get("enabled", False))


def book_base_dir(meta: dict[str, Any]) -> Path:
    return Path(str(meta.get("_base_dir") or REPO_ROOT))


def find_named_image(directory: Path, stem: str) -> Path | None:
    for ext in IMAGE_EXTENSIONS:
        candidate = directory / f"{stem}{ext}"
        if candidate.is_file():
            return candidate
    return None


def find_print_cover(meta: dict[str, Any]) -> Path | None:
    """Manuelles Druckcover; kein Fallback auf Kindle-cover.jpg."""
    return find_named_image(book_base_dir(meta) / "assets" / "covers", "cover-print")


def find_master_image(
    meta: dict[str, Any],
    kind: str,
    chapter_id: str,
    scene_number: int | None = None,
) -> Path | None:
    """Druckoriginal aus ``assets/master/`` (2k, nie vom Optimierer beruehrt)."""
    master_root = book_base_dir(meta) / "assets" / MASTER_DIRNAME
    if kind == "chapter":
        return find_named_image(master_root / "chapter", f"chapter-{chapter_id}")
    if scene_number is None:
        return None
    return find_named_image(
        master_root / "scene" / chapter_id, f"scene-{scene_number:03d}"
    )


def resolve_illustration(
    meta: dict[str, Any],
    kind: str,
    chapter_id: str,
    scene_number: int | None = None,
    *,
    prefer_master: bool = False,
) -> Path | None:
    """Taschenbuchsatz nimmt das Master-Bild, E-Reader die kleine Variante."""
    if prefer_master:
        master = find_master_image(meta, kind, chapter_id, scene_number)
        if master is not None:
            return master
    assets = book_base_dir(meta) / "assets"
    if kind == "chapter":
        return find_named_image(assets / "chapter", f"chapter-{chapter_id}")
    if scene_number is None:
        return None
    return find_named_image(
        assets / "scene" / chapter_id, f"scene-{scene_number:03d}"
    )


def chapter_illustration(
    meta: dict[str, Any],
    chapter_id: str,
    *,
    prefer_master: bool = False,
) -> Illustration | None:
    cfg = illustrations_config(meta)
    if not illustrations_enabled(meta) or not bool(cfg.get("chapter_images", True)):
        return None
    path = resolve_illustration(
        meta, "chapter", chapter_id, prefer_master=prefer_master
    )
    if path is None:
        return None
    return Illustration("chapter", chapter_id, None, path)


def scene_illustration(
    meta: dict[str, Any],
    chapter_id: str,
    scene_number: int,
    *,
    prefer_master: bool = False,
) -> Illustration | None:
    cfg = illustrations_config(meta)
    if not illustrations_enabled(meta) or not bool(cfg.get("scene_images", True)):
        return None
    path = resolve_illustration(
        meta, "scene", chapter_id, scene_number, prefer_master=prefer_master
    )
    if path is None:
        return None
    return Illustration("scene", chapter_id, scene_number, path)


def collect_illustrations(
    chapters: list[ChapterExport],
    meta: dict[str, Any],
    *,
    prefer_master: bool = False,
) -> list[Illustration]:
    if not illustrations_enabled(meta):
        return []
    found: list[Illustration] = []
    for chapter in chapters:
        if illustration := chapter_illustration(
            meta, chapter.chapter_id, prefer_master=prefer_master
        ):
            found.append(illustration)
        for scene in chapter.scenes:
            if illustration := scene_illustration(
                meta,
                chapter.chapter_id,
                scene.number,
                prefer_master=prefer_master,
            ):
                found.append(illustration)
    return found


def illustration_key(illustration: Illustration) -> str:
    if illustration.scene_number is None:
        return f"chapter:{illustration.chapter_id}"
    return f"scene:{illustration.chapter_id}:{illustration.scene_number:02d}"


def illustration_map(illustrations: list[Illustration]) -> dict[str, Illustration]:
    return {illustration_key(item): item for item in illustrations}


def illustration_label(illustration: Illustration) -> str:
    if illustration.scene_number is None:
        return f"Kapitel {illustration.chapter_id}"
    return f"Kapitel {illustration.chapter_id}, Szene {illustration.scene_number:02d}"


def render_markdown_illustration(
    illustration: Illustration,
    markdown_path: Path,
    css_classes: str,
) -> list[str]:
    ref = markdown_image_path(illustration.path, markdown_path)
    alt = illustration_label(illustration)
    return [
        f'<div class="{html.escape(css_classes)}">',
        f'  <img src="{html.escape(ref)}" alt="{html.escape(alt)}" />',
        "</div>",
        "",
    ]


def cardinal_de_ascii(value: int) -> str:
    units = {
        1: "ein",
        2: "zwei",
        3: "drei",
        4: "vier",
        5: "fuenf",
        6: "sechs",
        7: "sieben",
        8: "acht",
        9: "neun",
        10: "zehn",
        11: "elf",
        12: "zwoelf",
        13: "dreizehn",
        14: "vierzehn",
        15: "fuenfzehn",
        16: "sechzehn",
        17: "siebzehn",
        18: "achtzehn",
        19: "neunzehn",
    }
    tens = {
        20: "zwanzig",
        30: "dreissig",
        40: "vierzig",
        50: "fuenfzig",
        60: "sechzig",
        70: "siebzig",
        80: "achtzig",
        90: "neunzig",
    }
    if value <= 0:
        return str(value)
    if value < 20:
        return units[value]
    if value < 100:
        ten = value // 10 * 10
        unit = value % 10
        if unit == 0:
            return tens[ten]
        return f"{units[unit]}und{tens[ten]}"
    if value < 1000:
        hundred = value // 100
        rest = value % 100
        prefix = "hundert" if hundred == 1 else f"{units.get(hundred, str(hundred))}hundert"
        return prefix if rest == 0 else f"{prefix}{cardinal_de_ascii(rest)}"
    return str(value)


def ordinal_de_ascii(value: int) -> str:
    irregular = {
        1: "erstes",
        2: "zweites",
        3: "drittes",
        4: "viertes",
        5: "fuenftes",
        6: "sechstes",
        7: "siebtes",
        8: "achtes",
        9: "neuntes",
        10: "zehntes",
        11: "elftes",
        12: "zwoelftes",
        13: "dreizehntes",
        14: "vierzehntes",
        15: "fuenfzehntes",
        16: "sechzehntes",
        17: "siebzehntes",
        18: "achtzehntes",
        19: "neunzehntes",
    }
    text = irregular.get(value)
    if text is None:
        text = f"{cardinal_de_ascii(value)}stes"
    return text[:1].upper() + text[1:]


def display_chapter_title(chapter: ChapterExport, meta: dict[str, Any] | None = None) -> str:
    if not meta:
        return clean_chapter_title(chapter)
    chapter_cfg = (display_config(meta).get("chapters") or {})
    explicit_titles = chapter_cfg.get("titles") or {}
    if isinstance(explicit_titles, dict):
        explicit = explicit_titles.get(str(chapter.chapter_id))
        if explicit:
            return str(explicit)
    fmt = str(chapter_cfg.get("format") or "").strip()
    if not fmt:
        return clean_chapter_title(chapter)
    try:
        number = int(chapter.chapter_id)
    except ValueError:
        number = 0
    suffix = str(chapter_cfg.get("suffix") or "")
    if fmt == "words_de":
        title = f"{ordinal_de_ascii(number)}{suffix}"
    elif fmt == "number_dot":
        title = f"{number}."
    elif fmt == "number":
        title = str(number)
    elif fmt in {"source_title", "title", "literary"}:
        title = literary_chapter_title(chapter)
    else:
        title = clean_chapter_title(chapter)
    if chapter_cfg.get("include_source_title") and fmt not in {
        "source_title",
        "title",
        "literary",
    }:
        source_title = literary_chapter_title(chapter)
        if source_title and source_title != f"Kapitel {chapter.chapter_id}":
            title = f"{title}: {source_title}"
    return title


def literary_chapter_title(chapter: ChapterExport) -> str:
    """Lesertitel ohne 'Kapitel N:'-Praefix (literarische Ueberschriften)."""
    title = chapter.title.strip()
    title = re.sub(r"^Kapitel\s+\d+\s*:\s*", "", title, flags=re.IGNORECASE)
    has_cyrillic = bool(re.search(r"[\u0400-\u04ff]", title))
    looks_mojibake = any(token in title for token in ("\u00d0", "\u00d1", "\u00c3"))
    if not title or has_cyrillic or looks_mojibake:
        return f"Kapitel {chapter.chapter_id}"
    return title


def clean_chapter_title(chapter: ChapterExport) -> str:
    title = literary_chapter_title(chapter)
    if title == f"Kapitel {chapter.chapter_id}":
        return title
    return f"Kapitel {chapter.chapter_id}: {title}"


def chapter_heading_markdown(chapter: ChapterExport) -> str:
    return f"# {clean_chapter_title(chapter)} {{#kapitel-{chapter.chapter_id}}}"


def chapter_heading_markdown_for_level(
    chapter: ChapterExport,
    level: int,
    meta: dict[str, Any] | None = None,
) -> str:
    level = max(1, min(level, 6))
    chapter_cfg = (display_config(meta or {}).get("chapters") or {})
    classes = []
    if chapter_cfg:
        classes.append("chapter-heading")
        if chapter_cfg.get("align") == "center":
            classes.append("centered")
    attr_bits = [f"#kapitel-{chapter.chapter_id}", *[f".{cls}" for cls in classes]]
    attrs = " ".join(attr_bits)
    return f"{'#' * level} {display_chapter_title(chapter, meta)} {{{attrs}}}"


def group_for_chapter(meta: dict[str, Any], chapter_id: str) -> dict[str, Any] | None:
    groups = meta.get("structure_groups") or []
    for group in groups:
        # Unterstuetzt from/to (Bereich) und chapters (Liste)
        chapters = group.get("chapters")
        if chapters is not None:
            # Konvertiere alle Eintraege zu str fuer Vergleich
            try:
                chapter_num = int(chapter_id)
            except ValueError:
                chapter_num = None
            for c in chapters:
                if str(c) == chapter_id or (chapter_num is not None and c == chapter_num):
                    return group
        else:
            start = str(group.get("from") or "")
            end = str(group.get("to") or "")
            if start and end and start <= chapter_id <= end:
                return group
    return None


def group_heading_markdown(group: dict[str, Any]) -> str:
    label = str(group.get("label") or group.get("id") or "Buch").strip()
    group_id = sanitize_filename(str(group.get("id") or label))
    return f"# {label} {{#gruppe-{group_id}}}"


def text_blocks(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [block.strip() for block in re.split(r"\n\s*\n", value) if block.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()]


def translator_label(meta: dict[str, Any]) -> str:
    return str(meta.get("translator_label") or "Uebersetzung")


def add_imprint_lines(
    lines: list[str],
    title: str,
    meta: dict[str, Any],
    scope: str,
) -> None:
    custom_text = str(meta.get("imprint_text") or "").strip()
    if custom_text:
        lines.extend([custom_text, ""])
        return

    lines.append(f"**Titel:** {title}")
    lines.append("")
    if meta.get("subtitle") and scope == "book":
        lines.extend([f"**Untertitel:** {meta['subtitle']}", ""])
    if meta.get("author"):
        lines.extend([f"**Autor:** {meta['author']}", ""])
    if meta.get("translator"):
        lines.extend([f"**{translator_label(meta)}:** {meta['translator']}", ""])
    if meta.get("publisher"):
        lines.extend([f"**{publisher_label(meta)}:** {meta['publisher']}", ""])
    if meta.get("rights"):
        lines.extend([f"**Rechte:** {meta['rights']}", ""])
    lines.extend([f"**Sprache:** {meta.get('language', 'de-DE')}", ""])


def html_paragraphs(text: str) -> str:
    paragraphs = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        clean = " ".join(line.strip() for line in paragraph.splitlines()).strip()
        if clean:
            paragraphs.append(f"<p>{html.escape(clean)}</p>")
    return "\n".join(paragraphs)


def html_imprint_paragraph(block: str, css_class: str) -> str:
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if not lines:
        return ""
    body = "<br />\n    ".join(html.escape(line) for line in lines)
    return f'  <p class="{css_class}">{body}</p>'


def imprint_block_class(index: int, block: str) -> str:
    if index == 0:
        return "imprint-title"
    if index == 1:
        return "imprint-author"
    if index == 2:
        return "imprint-subtitle"
    lowered = block.casefold()
    rights_markers = ("©", "rechte", "gemeinfrei", "vorbehalten")
    if any(marker in lowered for marker in rights_markers):
        return "imprint-rights"
    return "imprint-meta"


def render_imprint_page_html(
    heading: str,
    title: str,
    meta: dict[str, Any],
    scope: str,
) -> list[str]:
    blocks = text_blocks(meta.get("imprint_text"))
    rows: list[tuple[str, str]]
    if blocks:
        rows = [
            (block, imprint_block_class(index, block))
            for index, block in enumerate(blocks)
        ]
    else:
        fallback_blocks = [
            title,
            str(meta.get("subtitle", "")) if scope == "book" else "",
            str(meta.get("author", "")),
            f"{translator_label(meta)}: {meta['translator']}" if meta.get("translator") else "",
            f"{publisher_label(meta)}: {meta['publisher']}" if meta.get("publisher") else "",
            f"Rechte: {meta['rights']}" if meta.get("rights") else "",
            f"Sprache: {meta.get('language', 'de-DE')}",
        ]
        rows = [(block, "imprint-meta") for block in fallback_blocks if block]
    lines = [
        f'<section id="frontmatter-imprint" class="frontmatter-page imprintpage" epub:type="copyright-page">',
        f"  <h1>{html.escape(heading)}</h1>",
    ]
    for block, css_class in rows:
        paragraph = html_imprint_paragraph(block, css_class)
        if paragraph:
            lines.append(paragraph)
    lines.extend(["</section>", ""])
    return lines


def render_title_page_html(
    title: str,
    meta: dict[str, Any],
    scope: str,
    partial: bool,
) -> list[str]:
    lines = [
        '::: {.frontmatter-page .titlepage epub:type="titlepage"}',
        f"[{title}]{{.book-title}}",
        "",
    ]
    if meta.get("subtitle") and scope == "book":
        lines.extend([f"[{meta['subtitle']}]{{.subtitle}}", ""])
    if meta.get("author"):
        lines.extend([f"[{meta['author']}]{{.author}}", ""])
    for block in text_blocks(meta.get("title_page_extra")):
        lines.extend([f"[{block}]{{.title-extra}}", ""])
    if meta.get("translator"):
        lines.append(
            f"[{translator_label(meta)}: {meta['translator']}]{{.translator}}"
        )
        lines.append("")
    if partial:
        lines.extend(["[Teil-Export: Es fehlen noch Szenen.]{.partial-note}", ""])
    lines.extend([":::", ""])
    return lines


def render_frontmatter_page_html(
    heading: str,
    body: str,
    anchor: str,
    epub_type: str,
) -> list[str]:
    return [
        f'<section id="{html.escape(anchor)}" class="frontmatter-page textpage" epub:type="{html.escape(epub_type)}">',
        f"  <h1>{html.escape(heading)}</h1>",
        html_paragraphs(body),
        "</section>",
        "",
    ]


def cast_list_for_export(meta: dict[str, Any], scope: str):
    """Personenverzeichnis fuer den Buchexport, sonst None (Modul aus, Kapitelexport, leer)."""
    if scope != "book" or not module_enabled(meta, "cast_list"):
        return None
    cast = load_cast(meta)
    for warning in cast.warnings:
        print(f"Hinweis Personenverzeichnis: {warning}", file=sys.stderr)
    return cast if cast.groups else None


def cast_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("cast_heading") or CAST_HEADING)


def cards_for_export(meta: dict[str, Any], scope: str):
    """Figurenkarten fuer den Buchexport, sonst None (Modul aus, Kapitelexport, keine Karten)."""
    if scope != "book" or not module_enabled(meta, "character_cards"):
        return None
    card_set = load_cards(meta)
    for warning in card_set.warnings:
        print(f"Hinweis Figurenkarten: {warning}", file=sys.stderr)
    return card_set if card_set.cards else None


def cards_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("cards_heading") or CARDS_HEADING)


def relation_map_for_export(meta: dict[str, Any], scope: str):
    """Beziehungskarte fuer den Buchexport, sonst None (Modul aus, Kapitelexport, zu wenige Beziehungen)."""
    if scope != "book" or not module_enabled(meta, "relation_map"):
        return None
    rel_map = load_relation_map(meta)
    for warning in rel_map.warnings:
        print(f"Hinweis Beziehungskarte: {warning}", file=sys.stderr)
    return rel_map if rel_map.nodes else None


def relation_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("relation_heading") or RELATION_HEADING)


def place_map_for_export(meta: dict[str, Any], scope: str):
    """Schauplatz-Karte fuer den Buchexport (Anhang), sonst None (Modul aus, Kapitelexport, zu wenige Orte)."""
    if scope != "book" or not module_enabled(meta, "map"):
        return None
    place_map = load_place_map(meta)
    for warning in place_map.warnings:
        print(f"Hinweis Schauplatz-Karte: {warning}", file=sys.stderr)
    return place_map if place_map.shown else None


def place_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("map_heading") or PLACE_HEADING)


def notes_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("notes_heading") or NOTES_HEADING)


def footnote_plan_for_export(
    meta: dict[str, Any], output_root: Path, style: str, chapters: list[ChapterExport]
) -> FootnotePlan | None:
    """Plan der freigegebenen Fussnoten, sonst None (Modul aus).

    Der Plan ist falsch (`bool(plan)`), solange keine Note freigegeben ist; die Renderer
    pruefen nur `if footnotes`. Der Szenentext bleibt unveraendert, jeder Renderer haengt
    Marker und Noten selbst an. Warnungen (veralteter Text, uebersprungene Noten) gehen
    auf stderr und ins Manifest; sie brechen nie einen Export ab.
    """
    if not module_enabled(meta, "footnotes"):
        return None
    plan = build_footnote_plan(output_root, style, chapters)
    for warning in plan.warnings:
        print(f"Hinweis Fußnoten: {warning}", file=sys.stderr)
    return plan


def context_heading(meta: dict[str, Any]) -> str:
    return str(front_matter_config(meta).get("context_heading") or CONTEXT_HEADING)


def extras_for_export(
    meta: dict[str, Any], output_root: Path, style: str, chapters: list[ChapterExport], scope: str
) -> ExtrasPlan | None:
    """Kontextseiten und Zeit-Zitate nach der Kapitelueberschrift, sonst None (beide Module aus).

    Gilt fuer Buch- und Kapitelexport; ein Kapitelexport bekommt nur die Extras seines Kapitels.

    Der Plan ist falsch (`bool(plan)`), solange keine freigegebene Seite und kein gueltiges
    Zitat vorliegt. Warnungen gehen auf stderr und ins Manifest; der Export bricht nie ab.
    """
    context = module_enabled(meta, "context_page")
    epigraph = module_enabled(meta, "epigraph")
    if not (context or epigraph):
        return None
    plan = build_extras_plan(
        output_root, style, chapters, context=context, epigraph=epigraph, heading=context_heading(meta)
    )
    for warning in plan.warnings:
        print(f"Hinweis Kapitelauftakt: {warning}", file=sys.stderr)
    return plan


def render_front_matter_markdown(
    meta: dict[str, Any],
    title: str,
    scope: str,
    partial: bool,
    cover_ref: str | None,
) -> list[str]:
    fm = front_matter_config(meta)
    description = str(meta.get("description") or "").strip()
    explicit_summary = str(meta.get("summary") or "").strip()
    summary = explicit_summary
    author_bio = str(meta.get("author_bio") or "").strip()
    # EPUB uses Pandoc's official cover image. Do not also emit a Markdown
    # cover chapter, otherwise readers show duplicate cover/title fragments.
    wants_cover = False
    wants_title = should_show(meta, "title_page", True)
    wants_summary = bool(summary and should_show(meta, "summary_page", True))
    wants_author_bio = bool(author_bio and should_show(meta, "author_bio_page", True))
    wants_description = bool(
        description
        and not explicit_summary
        and should_show(meta, "description_page", True)
    )
    wants_imprint = should_show(meta, "imprint_page", True)
    lines: list[str] = []
    if not (wants_cover or wants_title or wants_summary or wants_author_bio or wants_description or wants_imprint or partial):
        return lines

    if fm.get("combined_epub_front_matter", True):
        lines.extend([f"# {fm.get('combined_heading', 'Titelei')} {{#frontmatter}}", ""])
        if wants_cover:
            lines.extend([f"![Cover]({cover_ref})", ""])
        if wants_title:
            lines.extend([f"## {fm.get('title_heading', 'Titelseite')}", ""])
            lines.extend([f"**{title}**", ""])
            if meta.get("subtitle") and scope == "book":
                lines.extend([str(meta["subtitle"]), ""])
            if meta.get("author"):
                lines.extend([str(meta["author"]), ""])
            for block in text_blocks(meta.get("title_page_extra")):
                lines.extend([block, ""])
            if meta.get("translator"):
                lines.extend([f"{translator_label(meta)}: {meta['translator']}", ""])
        if partial:
            lines.extend(["> Teil-Export: Es fehlen noch Szenen.", ""])
        if wants_summary:
            lines.extend([f"## {fm.get('summary_heading', fm.get('description_heading', 'Zusammenfassung'))}", "", summary, ""])
        if wants_author_bio:
            lines.extend([f"## {fm.get('author_bio_heading', 'Leben des Autors')}", "", author_bio, ""])
        if wants_description:
            lines.extend([f"## {fm.get('description_heading', 'Zu dieser Ausgabe')}", "", description, ""])
        if wants_imprint:
            lines.extend([f"## {fm.get('imprint_heading', 'Impressum')}", ""])
            add_imprint_lines(lines, title, meta, scope)
        return lines

    if wants_title:
        lines.extend(render_title_page_html(title, meta, scope, partial))
    if partial:
        # The title page already carries the partial note when present.
        if not wants_title:
            lines.extend(["> Teil-Export: Es fehlen noch Szenen.", ""])
    if wants_summary:
        heading = fm.get("summary_heading", fm.get("description_heading", "Zusammenfassung"))
        lines.extend(render_frontmatter_page_html(str(heading), summary, "frontmatter-summary", "preface"))
    if wants_author_bio:
        heading = fm.get("author_bio_heading", "Leben des Autors")
        lines.extend(render_frontmatter_page_html(str(heading), author_bio, "frontmatter-author", "foreword"))
    if wants_description:
        heading = fm.get("description_heading", "Zu dieser Ausgabe")
        lines.extend([f"# {heading} {{#frontmatter-description}}", "", description, ""])
    if wants_imprint:
        heading = fm.get("imprint_heading", "Impressum")
        lines.extend(render_imprint_page_html(str(heading), title, meta, scope))
    return lines


def load_editorial_appendices(meta: dict[str, Any], style: str) -> list[dict[str, Any]]:
    """Buchlokale Nachspann-Anhaenge (editorische Uebersetzungen) laden."""
    from lib.editorial_appendices import load_appendices

    return load_appendices(meta, style)


def book_appendices(
    meta: dict[str, Any], style: str, footnotes: FootnotePlan | None, *, escape: bool = True
) -> list[dict[str, Any]]:
    """Editorische Anhaenge plus, bei `footnotes.glossary: true`, das Glossar der freigegebenen Noten."""
    items = list(load_editorial_appendices(meta, style))
    if footnotes and meta.get("edition", {}).get("modules", {}).get("footnotes", {}).get("glossary"):
        rows = footnotes.glossary_rows()
        if rows:
            fix = (lambda value: md_escape(value)) if escape else (lambda value: value)
            items.append({
                "title": str(front_matter_config(meta).get("glossary_heading") or GLOSSARY_HEADING),
                "anchor": "glossar",
                "text": "\n\n".join(f"**{fix(term)}** – {fix(note)}" for term, note in rows),
            })
    return items


def appendices_markdown(appendices: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for item in appendices:
        lines.extend(["", f"# {item['title']} {{#{item['anchor']}}}", ""])
        lines.append(str(item["text"]))
        lines.append("")
    return lines


def render_export_markdown(
    chapters: list[ChapterExport],
    meta: dict[str, Any],
    style: str,
    scope: str,
    partial: bool,
    cover_ref: str | None,
    markdown_path: Path | None = None,
    illustrations: list[Illustration] | None = None,
    catalog_entries: list[CatalogEntry] | None = None,
    footnotes: FootnotePlan | None = None,
    extras: ExtrasPlan | None = None,
) -> str:
    title = document_title(meta, scope, chapters[0] if chapters else None)
    illustrations_by_key = illustration_map(illustrations or [])
    lines = [
        "---",
        f"title: {yaml_scalar(title)}",
        f"author: {yaml_scalar(meta.get('author', ''))}",
        f"lang: {meta.get('language', 'de-DE')}",
        f"date: {date.today().isoformat()}",
    ]
    if meta.get("rights"):
        lines.append(f"rights: {yaml_scalar(meta['rights'])}")
    lines.extend(["---", ""])
    lines.extend(render_front_matter_markdown(meta, title, scope, partial, cover_ref))
    illustration_cfg = illustrations_config(meta)
    if should_show(meta, "toc_page", False):
        fm = front_matter_config(meta)
        heading = fm.get("toc_heading", "Inhalt")
        lines.extend([f"# {heading} {{#frontmatter-toc}}", ""])
        toc_has_groups = bool(meta.get("structure_groups"))
        if toc_depth(meta) == "groups" and toc_has_groups:
            # Nur die Gruppen nennen (z. B. Buch I-III). Bei Buechern mit
            # durchgezaehlten Kapiteln ist eine Kapitelaufzaehlung sinnlos.
            for group in meta.get("structure_groups") or []:
                group_id = group.get("id")
                if not group_id:
                    continue
                label = str(group.get("label") or group_id)
                lines.append(f"- [{label}](#gruppe-{sanitize_filename(str(group_id))})")
            lines.append("")
        else:
            toc_last_group: str | None = None
            for chapter in chapters:
                if toc_has_groups:
                    group = group_for_chapter(meta, chapter.chapter_id)
                    group_id = group.get("id") if group else None
                    if group and group_id != toc_last_group:
                        label = str(group.get("label") or group_id)
                        lines.append(f"- **{label}**")
                        toc_last_group = group_id
                    prefix = "    - " if group else "- "
                else:
                    prefix = "- "
                lines.append(f"{prefix}[{display_chapter_title(chapter, meta)}](#kapitel-{chapter.chapter_id})")
            lines.append("")
    cast = cast_list_for_export(meta, scope)
    if cast:
        lines.extend(cast_markdown(cast, cast_heading(meta)))
    cards = cards_for_export(meta, scope)
    if cards:
        lines.extend(cards_markdown(cards, cards_heading(meta)))
    relation = relation_map_for_export(meta, scope)
    if relation:
        lines.extend(relation_markdown(relation, relation_heading(meta)))
    page_break_before_chapter = bool(meta.get("output", {}).get("page_break_before_chapter", True))
    last_group_id = None
    has_groups = bool(meta.get("structure_groups"))
    chapter_level = 2 if has_groups else 1
    for cidx, chapter in enumerate(chapters):
        group = group_for_chapter(meta, chapter.chapter_id)
        group_id = group.get("id") if group else None
        if group and group_id != last_group_id:
            lines.append(group_heading_markdown(group))
            lines.append("")
            last_group_id = group_id
        chapter_image = illustrations_by_key.get(f"chapter:{chapter.chapter_id}")
        if chapter_image and markdown_path is not None:
            lines.extend(
                render_markdown_illustration(
                    chapter_image,
                    markdown_path,
                    (
                        "chapter-illustration page-break-after"
                        if illustration_cfg.get("chapter_page_break_after_image", True)
                        else "chapter-illustration"
                    ),
                )
            )
        lines.append(chapter_heading_markdown_for_level(chapter, chapter_level, meta))
        lines.append("")
        if extras:
            # Nach der Ueberschrift: Pandoc teilt die EPUB-Dateien an der H1, davor laege der Block im Vorkapitel.
            lines.extend(extras.markdown(chapter.chapter_id))
        scene_cfg = (display_config(meta).get("scenes") or {})
        show_scene_marker = bool(scene_cfg.get("show"))
        has_display = bool(display_config(meta))
        for idx, scene in enumerate(chapter.scenes):
            scene_image = illustrations_by_key.get(
                f"scene:{chapter.chapter_id}:{scene.number:02d}"
            )
            if scene_image and markdown_path is not None:
                lines.extend(
                    render_markdown_illustration(
                        scene_image,
                        markdown_path,
                        (
                            "scene-illustration page-break-after"
                            if illustration_cfg.get("scene_page_break_after_image", False)
                            else "scene-illustration"
                        ),
                    )
                )
            if show_scene_marker:
                marker = str(scene.number if scene_cfg.get("format", "number") == "number" else scene.number)
                align_class = " .centered" if scene_cfg.get("align") == "center" else ""
                lines.extend([f"[{marker}]{{.scene-marker{align_class}}}", ""])
            elif idx and not has_display:
                lines.extend(["", str(meta.get("output", {}).get("scene_separator", "* * *")), ""])
            elif idx and str(scene_cfg.get("separator") or ""):
                lines.extend(["", str(scene_cfg.get("separator")), ""])
            lines.append(
                footnotes.apply_markdown(chapter.chapter_id, scene.number, scene.text) if footnotes else scene.text
            )
            lines.append("")
        if extras:
            # Kontextseite als Abschluss des Kapitels (Pandoc setzt die Noten ans Dateiende, also dahinter)
            lines.extend(extras.context_markdown(chapter.chapter_id))
        if footnotes:
            lines.extend(footnotes.definitions_markdown(chapter.chapter_id))
    if scope == "book":
        place_map = place_map_for_export(meta, scope)
        if place_map:
            lines.extend(place_markdown(place_map, place_heading(meta)))
        lines.extend(appendices_markdown(book_appendices(meta, style, footnotes)))
        if markdown_path is not None:
            lines.extend(catalog_markdown(catalog_entries or [], markdown_path))
    return "\n".join(lines).strip() + "\n"


def html_asset_path(path: Path, html_path: Path) -> str:
    return markdown_image_path(path, html_path)


def inline_markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def markdown_fragment_to_html(text: str) -> str:
    try:
        import markdown as markdown_lib
    except ImportError:
        blocks: list[str] = []
        for raw_block in re.split(r"\n\s*\n", text.strip()):
            block = raw_block.strip()
            if not block:
                continue
            quote_lines = [
                line.strip()[1:].strip()
                for line in block.splitlines()
                if line.strip().startswith(">")
            ]
            if quote_lines and len(quote_lines) == len(block.splitlines()):
                body = " ".join(quote_lines)
                blocks.append(f"<blockquote><p>{inline_markdown_to_html(body)}</p></blockquote>")
                continue
            heading = re.match(r"^(#{1,6})\s+(.+)$", block)
            if heading:
                level = min(len(heading.group(1)), 3)
                blocks.append(f"<h{level + 1}>{inline_markdown_to_html(heading.group(2).strip())}</h{level + 1}>")
            else:
                body = " ".join(line.strip() for line in block.splitlines())
                blocks.append(f"<p>{inline_markdown_to_html(body)}</p>")
        return "\n".join(blocks)
    return markdown_lib.markdown(
        text,
        extensions=["extra", "sane_lists"],
        output_format="html5",
    )


def render_pdf_image(path: Path, html_path: Path, css_class: str, alt: str = "") -> str:
    ref = html_asset_path(path, html_path)
    return (
        f'<div class="{html.escape(css_class)}">'
        f'<img src="{html.escape(ref)}" alt="{html.escape(alt)}" />'
        "</div>"
    )


def render_pdf_front_matter(
    meta: dict[str, Any],
    title: str,
    scope: str,
    partial: bool,
    cover_path: Path,
    html_path: Path,
    include_cover: bool = True,
) -> list[str]:
    fm = front_matter_config(meta)
    description = str(meta.get("description") or "").strip()
    explicit_summary = str(meta.get("summary") or "").strip()
    summary = explicit_summary
    author_bio = str(meta.get("author_bio") or "").strip()
    lines: list[str] = []

    if include_cover and should_show(meta, "cover_in_body", True):
        lines.extend([
            '<section class="frontmatter-page coverpage" aria-label="Cover">',
            render_pdf_image(cover_path, html_path, "cover-image", "Cover"),
            "</section>",
        ])

    if should_show(meta, "title_page", True):
        lines.extend([
            '<section class="frontmatter-page titlepage">',
            f'<h1 class="book-title">{html.escape(title)}</h1>',
        ])
        if meta.get("subtitle") and scope == "book":
            lines.append(f'<p class="subtitle">{html.escape(str(meta["subtitle"]))}</p>')
        if meta.get("author"):
            lines.append(f'<p class="author">{html.escape(str(meta["author"]))}</p>')
        for block in text_blocks(meta.get("title_page_extra")):
            lines.append(f'<p class="title-extra">{html.escape(block)}</p>')
        if meta.get("translator"):
            label = translator_label(meta)
            lines.append(
                f'<p class="translator">{html.escape(label)}: '
                f'{html.escape(str(meta["translator"]))}</p>'
            )
        if partial:
            lines.append('<p class="partial-note">Teil-Export: Es fehlen noch Szenen.</p>')
        lines.append("</section>")

    if summary and should_show(meta, "summary_page", True):
        heading = fm.get("summary_heading", fm.get("description_heading", "Zusammenfassung"))
        lines.extend([
            '<section class="frontmatter-page textpage" id="frontmatter-summary">',
            f"<h1>{html.escape(str(heading))}</h1>",
            html_paragraphs(summary),
            "</section>",
        ])

    if author_bio and should_show(meta, "author_bio_page", True):
        heading = fm.get("author_bio_heading", "Leben des Autors")
        lines.extend([
            '<section class="frontmatter-page textpage" id="frontmatter-author">',
            f"<h1>{html.escape(str(heading))}</h1>",
            html_paragraphs(author_bio),
            "</section>",
        ])

    wants_description = (
        description
        and not explicit_summary
        and should_show(meta, "description_page", True)
    )
    if wants_description:
        heading = fm.get("description_heading", "Zu dieser Ausgabe")
        lines.extend([
            '<section class="frontmatter-page textpage" id="frontmatter-description">',
            f"<h1>{html.escape(str(heading))}</h1>",
            html_paragraphs(description),
            "</section>",
        ])

    if should_show(meta, "imprint_page", True):
        heading = fm.get("imprint_heading", "Impressum")
        rows = render_imprint_page_html(str(heading), title, meta, scope)
        html_rows = [
            line.replace("frontmatter-page imprintpage", "frontmatter-page imprintpage")
            for line in rows
        ]
        lines.extend(html_rows)

    return lines


def render_pdf_html(
    chapters: list[ChapterExport],
    meta: dict[str, Any],
    style: str,
    scope: str,
    partial: bool,
    cover_path: Path,
    html_path: Path,
    css_path: Path,
    illustrations: list[Illustration] | None = None,
    include_cover: bool = True,
    catalog_entries: list[CatalogEntry] | None = None,
    illustration_mode: str | None = None,
    footnotes: FootnotePlan | None = None,
    extras: ExtrasPlan | None = None,
) -> str:
    title = document_title(meta, scope, chapters[0] if chapters else None)
    illustrations_by_key = illustration_map(illustrations or [])
    css_ref = html_asset_path(css_path, html_path)
    lang = html.escape(str(meta.get("language", "de-DE")))
    lines = [
        "<!doctype html>",
        f'<html lang="{lang}">',
        "<head>",
        '  <meta charset="utf-8" />',
        f"  <title>{html.escape(title)}</title>",
        f'  <link rel="stylesheet" href="{html.escape(css_ref)}" />',
        *(["  <style>", extras_css(), "  </style>"] if extras else []),
        "</head>",
        "<body>",
        '<main class="book">',
    ]
    lines.extend(
        render_pdf_front_matter(
            meta, title, scope, partial, cover_path, html_path,
            include_cover=include_cover,
        )
    )

    if should_show(meta, "toc_page", False):
        fm = front_matter_config(meta)
        heading = fm.get("toc_heading", "Inhalt")
        lines.extend([
            '<section class="frontmatter-page tocpage" id="frontmatter-toc">',
            f"<h1>{html.escape(str(heading))}</h1>",
            "<ol>",
        ])
        toc_has_groups = bool(meta.get("structure_groups"))
        if toc_depth(meta) == "groups" and toc_has_groups:
            # Nur die Gruppen (Buch I-III) verlinken; die Kapitelaufzaehlung
            # waere bei durchgezaehlten Kapiteln nur Rauschen.
            for group in meta.get("structure_groups") or []:
                group_id = group.get("id")
                if not group_id:
                    continue
                label = str(group.get("label") or group_id)
                anchor = sanitize_filename(str(group_id))
                lines.append(
                    f'<li><a href="#gruppe-{html.escape(anchor)}">'
                    f"{html.escape(label)}</a></li>"
                )
            lines.extend(["</ol>", "</section>"])
            toc_last_group = None
        else:
          toc_last_group = None
          for cidx, chapter in enumerate(chapters):
            group = group_for_chapter(meta, chapter.chapter_id) if toc_has_groups else None
            group_id = group.get("id") if group else None
            if toc_has_groups:
                if group and group_id != toc_last_group:
                    # close previous group ol/li if one was open
                    if toc_last_group is not None:
                        lines.append("</ol></li>")
                    label = str(group.get("label") or group_id)
                    lines.append(f'<li><strong>{html.escape(label)}</strong><ol>')
                    toc_last_group = group_id
                elif not group and toc_last_group is not None:
                    # leaving group territory to ungrouped chapters
                    lines.append("</ol></li>")
                    toc_last_group = None
                link_line = (
                    f'<li><a href="#kapitel-{html.escape(chapter.chapter_id)}">'
                    f"{html.escape(display_chapter_title(chapter, meta))}</a></li>"
                )
                lines.append(link_line)
                # check if next chapter leaves this group
                if toc_last_group is not None and cidx + 1 < len(chapters):
                    next_g = group_for_chapter(meta, chapters[cidx + 1].chapter_id)
                    next_gid = next_g.get("id") if next_g else None
                    if next_gid != toc_last_group:
                        lines.append("</ol></li>")
                        toc_last_group = None
            else:
                lines.append(
                    f'<li><a href="#kapitel-{html.escape(chapter.chapter_id)}">'
                    f"{html.escape(display_chapter_title(chapter, meta))}</a></li>"
                )
          # close any still-open group
          if toc_last_group is not None:
            lines.append("</ol></li>")
          lines.extend(["</ol>", "</section>"])

    cast = cast_list_for_export(meta, scope)
    if cast:
        lines.extend(cast_html(cast, cast_heading(meta)))
    cards = cards_for_export(meta, scope)
    if cards:
        lines.extend(cards_html(cards, cards_heading(meta)))
    relation = relation_map_for_export(meta, scope)
    if relation:
        lines.extend(relation_html(relation, relation_heading(meta)))

    last_group_id = None
    has_groups = bool(meta.get("structure_groups"))
    scene_cfg = (display_config(meta).get("scenes") or {})
    illustration_cfg = illustrations_config(meta)
    show_scene_marker = bool(scene_cfg.get("show"))
    has_display = bool(display_config(meta))
    for chapter in chapters:
        group = group_for_chapter(meta, chapter.chapter_id)
        group_id = group.get("id") if group else None
        if group and group_id != last_group_id:
            label = str(group.get("label") or group_id)
            lines.append(
                f'<section class="group-heading" id="gruppe-{sanitize_filename(str(group_id or label))}">'
                f"<h1>{html.escape(label)}</h1></section>"
            )
            last_group_id = group_id

        lines.append(f'<section class="chapter" id="kapitel-{html.escape(chapter.chapter_id)}">')
        chapter_image = illustrations_by_key.get(f"chapter:{chapter.chapter_id}")
        image_html = None
        if chapter_image:
            css_class = "chapter-illustration"
            page_break_after = bool(
                illustration_cfg.get("chapter_page_break_after_image", True)
            )
            if illustration_mode == "inline":
                css_class += " inline"
                page_break_after = False
            elif illustration_mode == "chapter_head":
                css_class += " head"
                page_break_after = False
            elif illustration_mode == "full_page":
                css_class += " full-page"
                page_break_after = True
            if page_break_after:
                css_class += " page-break-after"
            image_html = render_pdf_image(
                chapter_image.path,
                html_path,
                css_class,
                illustration_label(chapter_image),
            )
        level = "h2" if has_groups else "h1"
        heading_html = (
            f'<{level} class="chapter-heading">'
            f"{html.escape(display_chapter_title(chapter, meta))}</{level}>"
        )
        if image_html and illustration_mode == "chapter_head":
            # Kopfvignette: Titel zuerst, Bild darunter, Text fliesst direkt weiter.
            lines.append(heading_html)
            lines.append(image_html)
        else:
            if image_html:
                lines.append(image_html)
            lines.append(heading_html)
        if extras:
            lines.extend(extras.html(chapter.chapter_id))
        for idx, scene in enumerate(chapter.scenes):
            scene_image = illustrations_by_key.get(
                f"scene:{chapter.chapter_id}:{scene.number:02d}"
            )
            if scene_image:
                css_class = "scene-illustration"
                if illustration_cfg.get("scene_page_break_after_image", False):
                    css_class += " page-break-after"
                lines.append(
                    render_pdf_image(
                        scene_image.path,
                        html_path,
                        css_class,
                        illustration_label(scene_image),
                    )
                )
            if show_scene_marker:
                marker = str(scene.number if scene_cfg.get("format", "number") == "number" else scene.number)
                lines.append(f'<div class="scene-marker">{html.escape(marker)}</div>')
            elif idx and not has_display:
                sep_text = str(meta.get("output", {}).get("scene_separator", "* * *"))
                lines.append(f'<div class="scene-separator">{html.escape(sep_text)}</div>')
            elif idx and str(scene_cfg.get("separator") or ""):
                lines.append(f'<div class="scene-separator">{html.escape(str(scene_cfg.get("separator")))}</div>')
            if footnotes:
                fragment = footnotes.resolve_html(
                    markdown_fragment_to_html(footnotes.apply_placeholders(chapter.chapter_id, scene.number, scene.text))
                )
            else:
                fragment = markdown_fragment_to_html(scene.text)
            lines.append(f'<div class="scene-text">{fragment}</div>')
        if extras:
            lines.extend(extras.context_html(chapter.chapter_id))
        if footnotes:
            # Anmerkungen nur am Kapitelende, im Kapitel (nicht am Seitenfuss, nicht am Buchende)
            lines.extend(footnotes.notes_html(chapter.chapter_id, notes_heading(meta)))
        lines.append("</section>")

    if scope == "book":
        place_map = place_map_for_export(meta, scope)
        if place_map:
            lines.extend(place_html(place_map, place_heading(meta)))
        for item in book_appendices(meta, style, footnotes):
            lines.extend([
                f'<section class="appendix" id="{html.escape(str(item["anchor"]))}">',
                f"<h1>{html.escape(str(item['title']))}</h1>",
                f'<div class="appendix-text">{markdown_fragment_to_html(str(item["text"]))}</div>',
                "</section>",
            ])
        lines.extend(catalog_html(catalog_entries or [], html_path))
    lines.extend(["</main>", "</body>", "</html>"])
    return "\n".join(lines) + "\n"


# A5-Vorschaupfad (Leseprobe, kein KDP-Satz). Masse in mm; daraus wird die
# Satzspiegelhoehe abgeleitet. Wichtig: `min-height` auf der vollen
# Seitenhoehe (210mm) oder ein Coverbild hoeher als der Satzspiegel erzeugen
# in Chromium je eine Leerseite plus Ueberlaufstreifen (2026-09-27,
# books/der-lotse: 2 Leerseiten und ein schwarzer Reststreifen auf der
# Titelei). Deshalb ausschliesslich Satzspiegelmasse verwenden.
PDF_PREVIEW_PAGE_MM = (148.0, 210.0)
PDF_PREVIEW_MARGIN_MM = (18.0, 16.0, 20.0, 16.0)  # oben rechts unten links
PDF_PREVIEW_FILL_SAFETY_MM = 1.0


def pdf_preview_type_mm() -> tuple[float, float]:
    """Satzspiegel (Breite, Hoehe) des A5-Vorschaupfads in mm."""
    page_w, page_h = PDF_PREVIEW_PAGE_MM
    top, right, bottom, left = PDF_PREVIEW_MARGIN_MM
    width = max(1.0, page_w - left - right)
    height = max(1.0, page_h - top - bottom - PDF_PREVIEW_FILL_SAFETY_MM)
    return width, height


def write_pdf_css(path: Path) -> Path:
    top, right, bottom, left = PDF_PREVIEW_MARGIN_MM
    _, type_h = pdf_preview_type_mm()
    cover_h = max(1.0, type_h - PDF_PREVIEW_FILL_SAFETY_MM)
    css = (
        "@page {\n"
        "  size: A5;\n"
        f"  margin: {top:g}mm {right:g}mm {bottom:g}mm {left:g}mm;\n"
        "}\n"
        "\n"
        "* { box-sizing: border-box; }\n"
        "\n"
        "html, body {\n"
        "  margin: 0;\n"
        "  padding: 0;\n"
        "}\n"
        "\n"
        "body {\n"
        '  font-family: Georgia, "Times New Roman", serif;\n'
        "  font-size: 10.5pt;\n"
        "  line-height: 1.45;\n"
        "  color: #202027;\n"
        "  -webkit-print-color-adjust: exact;\n"
        "  print-color-adjust: exact;\n"
        "}\n"
        "\n"
        "a { color: inherit; text-decoration: none; }\n"
        "\n"
        ".frontmatter-page,\n"
        ".chapter,\n"
        ".group-heading {\n"
        "  break-before: page;\n"
        "  page-break-before: always;\n"
        "}\n"
        "\n"
        ".coverpage,\n"
        ".titlepage {\n"
        f"  min-height: {type_h:g}mm;\n"
        "  display: flex;\n"
        "  flex-direction: column;\n"
        "  align-items: center;\n"
        "  justify-content: center;\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".cover-image img {\n"
        "  max-width: 100%;\n"
        f"  max-height: {cover_h:g}mm;\n"
        "  object-fit: contain;\n"
        "}\n"
        "\n"
        ".book-title {\n"
        "  margin: 0 0 0.7em;\n"
        "  font-size: 25pt;\n"
        "  font-weight: normal;\n"
        "  line-height: 1.12;\n"
        "}\n"
        "\n"
        ".subtitle { margin: 0.3em 0 2em; font-size: 12pt; }\n"
        ".author { margin: 1.8em 0 0.5em; font-size: 13pt; }\n"
        ".translator, .title-extra, .partial-note { margin: 0.55em 0 0; font-size: 9.5pt; }\n"
        "\n"
        ".textpage, .imprintpage, .tocpage {\n"
        "  max-width: 100%;\n"
        "}\n"
        "\n"
        ".textpage h1, .imprintpage h1, .tocpage h1 {\n"
        "  margin: 0 0 12mm;\n"
        "  font-size: 15pt;\n"
        "  font-weight: normal;\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".imprintpage { padding-top: 12mm; }\n"
        ".imprintpage p { margin: 0 0 0.8em; text-indent: 0; }\n"
        "\n"
        ".castpage { text-align: left; }\n"
        ".castpage h1 { padding-bottom: 4mm; border-bottom: 0.5pt solid #444; }\n"
        ".cast-group {\n"
        "  margin: 7mm 0 2mm;\n"
        "  font-size: 0.8em;\n"
        "  letter-spacing: 0.14em;\n"
        "  text-transform: uppercase;\n"
        "  text-indent: 0;\n"
        "  color: #444;\n"
        "  break-after: avoid;\n"
        "}\n"
        ".castpage .cast-item { margin: 0 0 1.6mm 4mm; text-indent: -4mm; font-size: 0.95em; line-height: 1.3; }\n"
        ".cast-name { font-weight: bold; }\n"
        + CARDS_CSS_PRINT
        + RELATION_CSS_PRINT
        + PLACE_CSS_PRINT +
        "sup.noteref { font-size: 0.72em; line-height: 0; vertical-align: super; text-indent: 0; margin: 0 0.12em 0 0.18em; }\n"
        "sup.noteref a { color: inherit; text-decoration: none; }\n"
        ".chapter-notes { margin-top: 9mm; padding-top: 3mm; border-top: 0.5pt solid #444; text-align: left; hyphens: none; }\n"
        ".chapter-notes-title { margin: 0 0 2mm; font-size: 0.8em; letter-spacing: 0.14em; text-transform: uppercase; text-indent: 0; color: #444; break-after: avoid; }\n"
        ".chapter-notes ol { margin: 0; padding-left: 1.7em; }\n"
        ".chapter-notes li { margin: 0 0 1mm; font-size: 0.88em; line-height: 1.3; text-align: left; orphans: 2; widows: 2; }\n"
        ".imprint-title { font-size: 16pt; }\n"
        ".imprint-author { font-size: 12pt; margin-bottom: 1.5em; }\n"
        ".imprint-subtitle { font-size: 10.5pt; margin-bottom: 1.8em; }\n"
        ".imprint-meta { font-size: 9.2pt; }\n"
        ".imprint-rights { font-size: 8.4pt; color: #444; }\n"
        "\n"
        ".tocpage ol { margin: 0; padding-left: 1.4em; }\n"
        ".tocpage li { margin: 0 0 0.45em; }\n"
        "\n"
        ".group-heading h1 {\n"
        "  margin-top: 58mm;\n"
        "  text-align: center;\n"
        "  font-size: 17pt;\n"
        "  font-weight: normal;\n"
        "}\n"
        "\n"
        ".chapter-heading {\n"
        "  margin: 30mm 0 13mm;\n"
        "  text-align: center;\n"
        "  font-size: 15pt;\n"
        "  font-weight: normal;\n"
        "  line-height: 1.25;\n"
        "}\n"
        "\n"
        ".chapter-illustration,\n"
        ".scene-illustration {\n"
        "  margin: 0 0 11mm;\n"
        "  text-align: center;\n"
        "  break-inside: avoid;\n"
        "  page-break-inside: avoid;\n"
        "}\n"
        "\n"
        ".chapter-illustration img,\n"
        ".scene-illustration img {\n"
        "  max-width: 100%;\n"
        "  max-height: 150mm;\n"
        "  height: auto;\n"
        "}\n"
        "\n"
        # Bilder im Kapitel- und Anhangtext (Markdown-Bilder, z. B. die
        # Einleitungs-Grafiken oder die Stammtafeln) brauchen denselben
        # Deckel. Ohne ihn laufen sie in Originalgroesse ueber viele Seiten
        # und erzeugen Leerseiten (Befund 2026-11-22, Mongolen: A5-PDF
        # 26 Bildseiten und 2 Leerseiten statt 13 Bildseiten).
        ".scene-text img,\n"
        ".appendix-text img,\n"
        ".textpage img {\n"
        "  display: block;\n"
        "  max-width: 100%;\n"
        f"  max-height: {type_h:g}mm;\n"
        "  height: auto;\n"
        "  margin: 0 auto;\n"
        "}\n"
        "\n"
        ".page-break-after {\n"
        "  break-after: page;\n"
        "  page-break-after: always;\n"
        "}\n"
        "\n"
        ".scene-marker {\n"
        "  margin: 1.15em 0 0.95em;\n"
        "  text-align: center;\n"
        "  font-size: 10pt;\n"
        "}\n"
        "\n"
        ".scene-separator {\n"
        "  margin: 1.6em 0;\n"
        "  text-align: center;\n"
        "  letter-spacing: 0.08em;\n"
        "}\n"
        "\n"
        ".scene-text p,\n"
        ".textpage p {\n"
        "  margin: 0 0 0.85em;\n"
        "  orphans: 2;\n"
        "  widows: 2;\n"
        "}\n"
        "\n"
        ".scene-text blockquote {\n"
        "  margin: 0 0 1.1em;\n"
        "  font-size: 9.5pt;\n"
        "  font-style: italic;\n"
        "  color: #444;\n"
        "}\n"
        "\n"
        ".scene-text h2,\n"
        ".scene-text h3,\n"
        ".scene-text h4 {\n"
        "  margin: 1.25em 0 0.7em;\n"
        "  font-size: 11.5pt;\n"
        "  font-weight: normal;\n"
        "}\n"
        "\n"
        "figure, img { break-inside: avoid; page-break-inside: avoid; }\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(css + "\n", encoding="utf-8")
    return path


def write_pdf(path: Path, html_path: Path) -> None:
    from lib.print_pdf import render_html_to_pdf

    render_html_to_pdf(html_path, path)


def add_extras_docx(document: Any, extras: ExtrasPlan, chapter_id: str) -> None:
    """Zeit-Zitat nach der Kapitelueberschrift (DOCX)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    motto = extras.motto_plain(chapter_id)
    if motto:
        quote = document.add_paragraph()
        quote.add_run(motto[0]).italic = True
        quote.alignment = WD_ALIGN_PARAGRAPH.CENTER
        quote.paragraph_format.left_indent = Inches(0.6)
        quote.paragraph_format.right_indent = Inches(0.6)
        quote.paragraph_format.space_after = Pt(2)
        source = document.add_paragraph()
        source.add_run(motto[1]).font.size = Pt(9.5)
        source.alignment = WD_ALIGN_PARAGRAPH.CENTER
        source.paragraph_format.space_after = Pt(14)


def add_context_docx(document: Any, extras: ExtrasPlan, chapter_id: str) -> None:
    """Gerahmte Kontextseite am Kapitelende (DOCX), auf eigener Seite."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    parts = extras.context_plain(chapter_id)
    if not parts:
        return
    document.add_page_break()

    def boxed(paragraph: Any) -> None:
        paragraph.paragraph_format.left_indent = Inches(0.3)
        paragraph.paragraph_format.right_indent = Inches(0.3)
        borders = OxmlElement("w:pBdr")
        for side in ("top", "left", "bottom", "right"):
            edge = OxmlElement(f"w:{side}")
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), "4")
            edge.set(qn("w:space"), "8")
            edge.set(qn("w:color"), "777777")
            borders.append(edge)
        paragraph._p.get_or_add_pPr().insert_element_before(
            borders, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
            "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi",
            "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
            "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
            "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
        )

    title = document.add_paragraph()
    title_run = title.add_run(extras.heading.upper())
    title_run.bold = True
    title_run.font.size = Pt(9.5)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(6)
    boxed(title)
    for label, text in parts:
        par = document.add_paragraph()
        lead = par.add_run(f"{label}. ")
        lead.bold = True
        lead.font.size = Pt(9.5)
        par.add_run(text).font.size = Pt(9.5)
        par.paragraph_format.space_after = Pt(6)
        boxed(par)


def write_docx(
    path: Path,
    chapters: list[ChapterExport],
    meta: dict[str, Any],
    style: str,
    scope: str,
    partial: bool,
    cover_path: Path,
    illustrations: list[Illustration] | None = None,
    footnotes: FootnotePlan | None = None,
    extras: ExtrasPlan | None = None,
) -> None:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt, RGBColor
    except ImportError as exc:
        raise RuntimeError(
            "python-docx ist nicht installiert. "
            "Bitte `pip install -r requirements.txt` ausfuehren."
        ) from exc

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.85)
    section.bottom_margin = Inches(0.85)
    section.left_margin = Inches(0.95)
    section.right_margin = Inches(0.95)

    styles = document.styles
    styles["Normal"].font.name = "Georgia"
    styles["Normal"].font.size = Pt(11.5)
    styles["Title"].font.name = "Georgia"
    styles["Title"].font.size = Pt(28)
    styles["Heading 1"].font.name = "Georgia"
    styles["Heading 1"].font.size = Pt(18)
    styles["Heading 1"].font.color.rgb = RGBColor(45, 45, 60)

    title = document_title(meta, scope, chapters[0] if chapters else None)
    fm = front_matter_config(meta)
    description = str(meta.get("description") or "").strip()
    explicit_summary = str(meta.get("summary") or "").strip()
    summary = explicit_summary
    author_bio = str(meta.get("author_bio") or "").strip()
    illustrations_by_key = illustration_map(illustrations or [])
    illustration_cfg = illustrations_config(meta)

    def add_illustration_picture(
        illustration: Illustration,
        width: Any,
        page_break_after: bool,
    ) -> None:
        document.add_picture(str(illustration.path), width=width)
        picture_paragraph = document.paragraphs[-1]
        picture_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        picture_paragraph.paragraph_format.space_after = Pt(10)
        if page_break_after:
            document.add_page_break()

    if should_show(meta, "cover_in_body", True):
        document.add_picture(str(cover_path), width=Inches(4.1))
        last = document.paragraphs[-1]
        last.alignment = WD_ALIGN_PARAGRAPH.CENTER
        document.add_page_break()

    if should_show(meta, "title_page", True):
        document.add_heading(title, 0)
        subtitle = meta.get("subtitle")
        if subtitle and scope == "book":
            p = document.add_paragraph(str(subtitle))
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = document.add_paragraph(str(meta.get("author", "")))
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for block in text_blocks(meta.get("title_page_extra")):
            p = document.add_paragraph(block)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if meta.get("translator"):
            p = document.add_paragraph(f"{translator_label(meta)}: {meta['translator']}")
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if partial:
            p = document.add_paragraph("Teil-Export: Es fehlen noch Szenen.")
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        document.add_page_break()

    if summary and should_show(meta, "summary_page", True):
        document.add_heading(str(fm.get("summary_heading", fm.get("description_heading", "Zusammenfassung"))), 1)
        for paragraph in summary.split("\n\n"):
            text = paragraph.strip()
            if text:
                p = document.add_paragraph(text)
                p.paragraph_format.space_after = Pt(7)
                p.paragraph_format.line_spacing = 1.12
        document.add_page_break()

    if author_bio and should_show(meta, "author_bio_page", True):
        document.add_heading(str(fm.get("author_bio_heading", "Leben des Autors")), 1)
        for paragraph in author_bio.split("\n\n"):
            text = paragraph.strip()
            if text:
                p = document.add_paragraph(text)
                p.paragraph_format.space_after = Pt(7)
                p.paragraph_format.line_spacing = 1.12
        document.add_page_break()

    wants_description = (
        description
        and not explicit_summary
        and should_show(meta, "description_page", True)
    )
    if wants_description:
        document.add_heading(str(fm.get("description_heading", "Zu dieser Ausgabe")), 1)
        for paragraph in description.split("\n\n"):
            text = paragraph.strip()
            if text:
                p = document.add_paragraph(text)
                p.paragraph_format.space_after = Pt(7)
                p.paragraph_format.line_spacing = 1.12
        document.add_page_break()

    subtitle = meta.get("subtitle")

    if should_show(meta, "imprint_page", True):
        heading = document.add_heading(str(fm.get("imprint_heading", "Impressum")), 1)
        heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
        heading.paragraph_format.space_after = Pt(22)
        custom_imprint = text_blocks(meta.get("imprint_text"))
        if custom_imprint:
            for block_index, block in enumerate(custom_imprint):
                block_class = imprint_block_class(block_index, block)
                size = Pt(9.5)
                space_after = Pt(9)
                color = RGBColor(45, 45, 60)
                if block_class == "imprint-title":
                    size = Pt(18)
                    space_after = Pt(3)
                    color = RGBColor(32, 32, 39)
                elif block_class == "imprint-author":
                    size = Pt(12)
                    space_after = Pt(16)
                elif block_class == "imprint-subtitle":
                    size = Pt(10.5)
                    space_after = Pt(18)
                elif block_class == "imprint-rights":
                    size = Pt(8.8)
                    color = RGBColor(70, 70, 78)
                p = document.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_after = space_after
                p.paragraph_format.line_spacing = 1.08
                lines = block.splitlines()
                for index, line in enumerate(lines):
                    if index:
                        p.add_run().add_break()
                    run = p.add_run(line.strip())
                    run.font.name = "Georgia"
                    run.font.size = size
                    run.font.color.rgb = color
        else:
            imprint_rows = [
                ("Titel", title),
                ("Untertitel", str(meta.get("subtitle", "")) if scope == "book" else ""),
                ("Autor", str(meta.get("author", ""))),
                (translator_label(meta), str(meta.get("translator", ""))),
                (publisher_label(meta), str(meta.get("publisher", ""))),
                ("Rechte", str(meta.get("rights", ""))),
                ("Sprache", str(meta.get("language", "de-DE"))),
            ]
            for label, value in imprint_rows:
                if not value:
                    continue
                p = document.add_paragraph()
                p.add_run(f"{label}: ").bold = True
                p.add_run(value)
        document.add_page_break()

    if should_show(meta, "toc_page", True):
        document.add_heading(str(fm.get("toc_heading", "Inhalt")), 1)
        docx_toc_has_groups = bool(meta.get("structure_groups"))
        if toc_depth(meta) == "groups" and docx_toc_has_groups:
            for group in meta.get("structure_groups") or []:
                group_id = group.get("id")
                if not group_id:
                    continue
                label = str(group.get("label") or group_id)
                p = document.add_paragraph(label, style=None)
                if p.runs:
                    p.runs[0].bold = True
        else:
            docx_toc_last_group: str | None = None
            for chapter in chapters:
                if docx_toc_has_groups:
                    group = group_for_chapter(meta, chapter.chapter_id)
                    group_id = group.get("id") if group else None
                    if group and group_id != docx_toc_last_group:
                        label = str(group.get("label") or group_id)
                        p = document.add_paragraph(label)
                        p.runs[0].bold = True
                        docx_toc_last_group = group_id
                    p = document.add_paragraph(display_chapter_title(chapter, meta), style=None)
                    if group:
                        p.paragraph_format.left_indent = Inches(0.35)
                else:
                    document.add_paragraph(display_chapter_title(chapter, meta), style=None)
        document.add_page_break()

    cast = cast_list_for_export(meta, scope)
    if cast:
        document.add_heading(cast_heading(meta), 1)
        for kind, text in cast_plain_rows(cast):
            if kind == "group":
                group_par = document.add_paragraph()
                group_run = group_par.add_run(text)
                group_run.bold = True
                group_par.paragraph_format.space_before = Pt(10)
                group_par.paragraph_format.space_after = Pt(4)
            else:
                person_par = document.add_paragraph(text)
                person_par.paragraph_format.space_after = Pt(4)
                person_par.paragraph_format.line_spacing = 1.12
        document.add_page_break()

    cards = cards_for_export(meta, scope)
    if cards:
        document.add_heading(cards_heading(meta), 1)
        for kind, text in cards_plain_rows(cards):
            card_par = document.add_paragraph()
            card_run = card_par.add_run(text)
            card_par.paragraph_format.space_after = Pt(2)
            if kind == "name":
                card_run.bold = True
                card_par.paragraph_format.space_before = Pt(10)
            elif kind == "meta":
                card_run.italic = True
            elif kind == "relation":
                card_par.paragraph_format.left_indent = Inches(0.25)
        document.add_page_break()

    relation = relation_map_for_export(meta, scope)
    if relation:
        document.add_heading(relation_heading(meta), 1)
        png = relation_png(relation)
        if png:
            document.add_picture(io.BytesIO(png), height=Inches(5.0))
        else:
            print("Hinweis Beziehungskarte: Grafik fuer DOCX nicht erzeugbar (PyMuPDF fehlt); nur Textliste.", file=sys.stderr)
        for sentence in relation.sentences:
            relation_par = document.add_paragraph(sentence)
            relation_par.paragraph_format.space_after = Pt(2)
        document.add_page_break()

    page_break_before_chapter = bool(meta.get("output", {}).get("page_break_before_chapter", True))
    last_group_id = None
    for cidx, chapter in enumerate(chapters):
        if cidx and page_break_before_chapter:
            document.add_page_break()
        group = group_for_chapter(meta, chapter.chapter_id)
        group_id = group.get("id") if group else None
        if group and group_id != last_group_id:
            document.add_heading(str(group.get("label") or group_id), 1)
            last_group_id = group_id
        chapter_image = illustrations_by_key.get(f"chapter:{chapter.chapter_id}")
        if chapter_image:
            add_illustration_picture(
                chapter_image,
                Inches(5.7),
                bool(illustration_cfg.get("chapter_page_break_after_image", True)),
            )
        heading = document.add_heading(display_chapter_title(chapter, meta), 2 if group else 1)
        chapter_cfg = (display_config(meta).get("chapters") or {})
        if chapter_cfg.get("align") == "center":
            heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if extras:
            add_extras_docx(document, extras, chapter.chapter_id)
        scene_cfg = (display_config(meta).get("scenes") or {})
        show_scene_marker = bool(scene_cfg.get("show"))
        has_display = bool(display_config(meta))
        for sidx, scene in enumerate(chapter.scenes):
            scene_image = illustrations_by_key.get(
                f"scene:{chapter.chapter_id}:{scene.number:02d}"
            )
            if scene_image:
                add_illustration_picture(
                    scene_image,
                    Inches(5.2),
                    bool(illustration_cfg.get("scene_page_break_after_image", False)),
                )
            if show_scene_marker:
                marker = document.add_paragraph(str(scene.number))
                if scene_cfg.get("align") == "center":
                    marker.alignment = WD_ALIGN_PARAGRAPH.CENTER
                marker.paragraph_format.space_after = Pt(8)
            elif sidx and not has_display:
                sep_text = str(meta.get("output", {}).get("scene_separator", "* * *"))
                sep = document.add_paragraph(sep_text)
                sep.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif sidx and str(scene_cfg.get("separator") or ""):
                sep = document.add_paragraph(str(scene_cfg.get("separator")))
                if scene_cfg.get("align") == "center":
                    sep.alignment = WD_ALIGN_PARAGRAPH.CENTER
            scene_text = (
                footnotes.apply_plain(chapter.chapter_id, scene.number, scene.text) if footnotes else scene.text
            )
            for kind, block in markdown_to_plain_blocks(scene_text):
                if kind.startswith("heading"):
                    level = int(kind[-1]) + 1
                    document.add_heading(block, min(level, 3))
                else:
                    p = document.add_paragraph(block)
                    p.paragraph_format.first_line_indent = Inches(0.25)
                    p.paragraph_format.space_after = Pt(7)
                    p.paragraph_format.line_spacing = 1.12
        if extras:
            add_context_docx(document, extras, chapter.chapter_id)
        if footnotes and footnotes.plain_notes(chapter.chapter_id):
            title_par = document.add_paragraph()
            title_run = title_par.add_run(notes_heading(meta))
            title_run.bold = True
            title_run.font.size = Pt(9.5)
            title_par.paragraph_format.space_before = Pt(14)
            title_par.paragraph_format.space_after = Pt(4)
            title_par.paragraph_format.keep_with_next = True
            for line in footnotes.plain_notes(chapter.chapter_id):
                note_par = document.add_paragraph()
                note_run = note_par.add_run(line)
                note_run.font.size = Pt(9.5)
                note_par.paragraph_format.left_indent = Inches(0.3)
                note_par.paragraph_format.first_line_indent = Inches(-0.3)
                note_par.paragraph_format.space_after = Pt(2)
    if scope == "book":
        place_map = place_map_for_export(meta, scope)
        if place_map:
            document.add_heading(place_heading(meta), 1)
            png = place_png(place_map)
            if png:
                document.add_picture(io.BytesIO(png), height=Inches(5.0))
            else:
                print("Hinweis Schauplatz-Karte: Grafik fuer DOCX nicht erzeugbar (PyMuPDF fehlt); nur Textliste.", file=sys.stderr)
            note_par = document.add_paragraph(PLACE_NOTE)
            note_par.runs[0].italic = True
            for sentence in place_map.sentences:
                place_par = document.add_paragraph(sentence)
                place_par.paragraph_format.space_after = Pt(2)
            document.add_page_break()
        for item in book_appendices(meta, style, footnotes, escape=False):
            document.add_heading(str(item["title"]), 1)
            for kind, block in markdown_to_plain_blocks(str(item["text"])):
                if kind.startswith("heading"):
                    level = int(kind[-1]) + 1
                    document.add_heading(block, min(level, 3))
                else:
                    p = document.add_paragraph(block)
                    p.paragraph_format.first_line_indent = Inches(0.25)
                    p.paragraph_format.space_after = Pt(7)
                    p.paragraph_format.line_spacing = 1.12
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)


def write_epub_css(path: Path, extras: bool = False) -> Path:
    css = (
        "body {\n"
        '  font-family: Georgia, "Times New Roman", serif;\n'
        "  line-height: 1.42;\n"
        "}\n"
        "\n"
        ".chapter {\n"
        "  break-before: page;\n"
        "  page-break-before: always;\n"
        "}\n"
        "\n"
        ".frontmatter-page {\n"
        "  break-before: page;\n"
        "  page-break-before: always;\n"
        "  margin: 0 auto;\n"
        "  max-width: 38em;\n"
        "}\n"
        "\n"
        ".frontmatter-page h1 {\n"
        "  margin-top: 0;\n"
        "  margin-bottom: 1em;\n"
        "  text-align: center;\n"
        "  font-size: 1.6em;\n"
        "  font-weight: normal;\n"
        "  letter-spacing: 0;\n"
        "}\n"
        "\n"
        ".frontmatter-page p {\n"
        "  text-indent: 0;\n"
        "  margin: 0 0 0.8em;\n"
        "}\n"
        "\n"
        ".frontmatter-page.textpage {\n"
        "  font-size: 0.93em;\n"
        "  line-height: 1.36;\n"
        "  max-width: 40em;\n"
        "}\n"
        "\n"
        ".frontmatter-page.textpage h1 {\n"
        "  font-size: 1.35em;\n"
        "}\n"
        "\n"
        "section.chapter-heading.centered {\n"
        "  text-align: left;\n"
        "}\n"
        "\n"
        "h1.chapter-heading,\n"
        "h2.chapter-heading,\n"
        "h3.chapter-heading {\n"
        "  font-size: 1.22em;\n"
        "  font-weight: normal;\n"
        "  margin: 1.35em 0 1em;\n"
        "}\n"
        "\n"
        "h1.chapter-heading.centered,\n"
        "h2.chapter-heading.centered,\n"
        "h3.chapter-heading.centered {\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".scene-marker {\n"
        "  display: block;\n"
        "  margin: 1.25em 0 1.05em;\n"
        "  text-indent: 0;\n"
        "}\n"
        "\n"
        ".scene-marker.centered {\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".chapter-illustration,\n"
        ".scene-illustration {\n"
        "  display: block;\n"
        "  margin: 1.2em auto;\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".chapter-illustration img,\n"
        ".scene-illustration img {\n"
        "  max-width: 100%;\n"
        "  height: auto;\n"
        "}\n"
        "\n"
        ".series-catalog {\n"
        "  break-before: page;\n"
        "  page-break-before: always;\n"
        "}\n"
        "\n"
        ".series-entry {\n"
        "  margin: 0 0 1.4em;\n"
        "}\n"
        "\n"
        ".series-entry img {\n"
        "  float: left;\n"
        "  width: 5.5em;\n"
        "  height: auto;\n"
        "  margin: 0 0.9em 0.6em 0;\n"
        "}\n"
        "\n"
        ".page-break-after {\n"
        "  break-after: page;\n"
        "  page-break-after: always;\n"
        "}\n"
        "\n"
        ".titlepage {\n"
        "  padding-top: 28%;\n"
        "  text-align: center;\n"
        "}\n"
        "\n"
        ".titlepage p {\n"
        "  text-align: center;\n"
        "  text-indent: 0;\n"
        "  margin-left: 0;\n"
        "  margin-right: 0;\n"
        "}\n"
        "\n"
        ".titlepage .book-title {\n"
        "  display: block;\n"
        "  margin: 0 0 0.7em;\n"
        "  font-size: 2.15em;\n"
        "  font-weight: normal;\n"
        "  line-height: 1.15;\n"
        "}\n"
        "\n"
        ".titlepage .subtitle {\n"
        "  display: block;\n"
        "  margin-top: 0.3em;\n"
        "  font-size: 1.15em;\n"
        "}\n"
        "\n"
        ".titlepage .author {\n"
        "  display: block;\n"
        "  margin-top: 2.4em;\n"
        "  font-size: 1.18em;\n"
        "}\n"
        "\n"
        ".titlepage .title-extra {\n"
        "  display: block;\n"
        "  margin-top: 0.75em;\n"
        "  font-size: 0.92em;\n"
        "  line-height: 1.35;\n"
        "}\n"
        "\n"
        ".titlepage .translator {\n"
        "  display: block;\n"
        "  margin-top: 0.6em;\n"
        "  font-size: 0.95em;\n"
        "}\n"
        "\n"
        ".titlepage .partial-note {\n"
        "  display: block;\n"
        "  margin-top: 2.5em;\n"
        "  font-size: 0.85em;\n"
        "  font-style: italic;\n"
        "}\n"
        "\n"
        ".imprintpage {\n"
        "  padding-top: 14%;\n"
        "  max-width: 34em;\n"
        "  margin: 0;\n"
        "  text-align: left;\n"
        "  color: #202027;\n"
        "}\n"
        "\n"
        ".imprintpage h1 {\n"
        "  margin: 0 0 2.4em;\n"
        "  font-size: 1.05em;\n"
        "  font-weight: normal;\n"
        "  letter-spacing: 0.08em;\n"
        "  text-transform: uppercase;\n"
        "  color: #56515f;\n"
        "}\n"
        "\n"
        ".imprintpage p {\n"
        "  text-align: left;\n"
        "  text-indent: 0;\n"
        "  margin: 0 0 0.95em;\n"
        "  line-height: 1.38;\n"
        "}\n"
        "\n"
        ".cast-list {\n"
        "  margin: 1.2em 0 0;\n"
        "}\n"
        "\n"
        ".cast-list p {\n"
        "  margin: 0 0 0.45em 1.1em;\n"
        "  text-indent: -1.1em;\n"
        "  text-align: left;\n"
        "  hyphens: none;\n"
        "  font-size: 0.95em;\n"
        "  line-height: 1.35;\n"
        "}\n"
        "\n"
        ".cast-group p {\n"
        "  margin: 1.5em 0 0.5em;\n"
        "  padding-bottom: 0.2em;\n"
        "  text-indent: 0;\n"
        "  font-size: 0.8em;\n"
        "  letter-spacing: 0.14em;\n"
        "  text-transform: uppercase;\n"
        "  color: #56515f;\n"
        "  border-bottom: 0.5pt solid #bbb;\n"
        "  page-break-after: avoid;\n"
        "}\n"
        "\n"
        ".cast-name {\n"
        "  font-weight: bold;\n"
        "}\n"
        + CARDS_CSS_EPUB
        + RELATION_CSS_EPUB
        + PLACE_CSS_EPUB +
        "\n"
        ".imprintpage .imprint-title {\n"
        "  margin-bottom: 0.45em;\n"
        "  font-size: 1.55em;\n"
        "  line-height: 1.18;\n"
        "}\n"
        "\n"
        ".imprintpage .imprint-author {\n"
        "  margin-bottom: 1.8em;\n"
        "  font-size: 1.08em;\n"
        "}\n"
        "\n"
        ".imprintpage .imprint-subtitle {\n"
        "  margin-bottom: 2em;\n"
        "  font-size: 0.98em;\n"
        "  line-height: 1.35;\n"
        "}\n"
        "\n"
        ".imprintpage .imprint-meta {\n"
        "  font-size: 0.88em;\n"
        "}\n"
        "\n"
        ".imprintpage .imprint-rights {\n"
        "  margin-top: 1.25em;\n"
        "  font-size: 0.82em;\n"
        "  line-height: 1.34;\n"
        "}\n"
        "\n"
        "blockquote {\n"
        "  margin: 1.1em 0 1.1em 0.8em;\n"
        "  padding: 0;\n"
        "  font-size: 0.88em;\n"
        "  font-style: italic;\n"
        "  line-height: 1.36;\n"
        "  color: #444;\n"
        "}\n"
        "\n"
        "blockquote p {\n"
        "  text-indent: 0;\n"
        "  margin: 0 0 0.4em;\n"
        "}\n"
        "\n"
        "a.footnote-ref {\n"
        "  text-decoration: none;\n"
        "}\n"
        "\n"
        "a.footnote-ref sup {\n"
        "  font-size: 0.72em;\n"
        "  line-height: 0;\n"
        "  vertical-align: super;\n"
        "  margin: 0 0.12em 0 0.18em;\n"
        "}\n"
    )
    if extras:
        css += "\n" + extras_css()
    path.write_text(css + "\n", encoding="utf-8")
    return path


def find_pandoc() -> str | None:
    pandoc = shutil.which("pandoc")
    if pandoc:
        return pandoc
    env_path = os.environ.get("PANDOC_PATH")
    if env_path:
        candidate = Path(env_path)
        if candidate.is_file():
            return str(candidate)
    guesses: list[Path] = []
    if sys.platform == "win32":
        guesses.extend([
            Path.home() / "AppData" / "Local" / "Pandoc" / "pandoc.exe",
            Path("C:/Program Files/Pandoc/pandoc.exe"),
            Path("C:/Program Files (x86)/Pandoc/pandoc.exe"),
        ])
    else:
        guesses.extend([
            Path("/usr/bin/pandoc"),
            Path("/usr/local/bin/pandoc"),
        ])
    for candidate in guesses:
        if candidate.is_file():
            return str(candidate)
    return None


def write_epub(
    path: Path,
    markdown_path: Path,
    cover_path: Path,
    meta: dict[str, Any],
    extras: bool = False,
) -> None:
    pandoc = find_pandoc()
    if not pandoc:
        raise RuntimeError(
            "Pandoc wurde nicht gefunden; EPUB-Export nicht moeglich. "
            "Bitte installieren Sie Pandoc oder setzen Sie PANDOC_PATH auf den Pfad zu pandoc.exe."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    css_path = write_epub_css(markdown_path.parent / "epub.css", extras=extras)
    split_level = 2 if meta.get("structure_groups") else 1
    cmd = [
        pandoc,
        str(markdown_path),
        "-o",
        str(path),
        # Mit Buchgruppen sind die Kapitel H2: an H2 teilen, sonst landen die Noten (Pandoc setzt sie
        # ans Dateiende) am Ende des ganzen Buches statt am Ende des Kapitels.
        f"--split-level={split_level}",
        f"--epub-chapter-level={split_level}",
        f"--resource-path={markdown_path.parent.resolve()}",
        "--epub-title-page=false",
        f"--epub-cover-image={cover_path}",
        f"--css={css_path}",
        f"--metadata=lang:{meta.get('language', 'de-DE')}",
    ]
    if meta.get("description"):
        cmd.append(f"--metadata=description:{meta['description']}")
    if meta.get("publisher"):
        cmd.append(f"--metadata=publisher:{meta['publisher']}")
    if meta.get("rights"):
        cmd.append(f"--metadata=rights:{meta['rights']}")
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)
    if result.returncode != 0:
        raise RuntimeError(
            "Pandoc EPUB-Export fehlgeschlagen:\n"
            + result.stdout
            + result.stderr
        )


def check_epub(path: Path, report_warnings: bool = False) -> tuple[list[str], list[str]]:
    """EPUB-Sanity-Check. Returns (errors, warnings). XHTML parse errors are
    warnings because Pandoc may emit unrecoverable tags that readers handle."""
    required = ["mimetype", "META-INF/container.xml"]
    errors: list[str] = []
    warnings: list[str] = []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        xhtml_entries = [
            name for name in names
            if name.lower().endswith((".xhtml", ".html", ".htm"))
        ]
        for name in sorted(xhtml_entries):
            try:
                root = ET.fromstring(zf.read(name))
            except ET.ParseError as exc:
                warnings.append(f"{name}: XHTML-Parsefehler (Pandoc-Artefakt): {exc}")
                continue
            for image in root.iter():
                if not str(image.tag).endswith("img"):
                    continue
                if image.get("src") is None:
                    errors.append(f"{name}: img ohne src")
                if image.get("alt") is None:
                    errors.append(f"{name}: img ohne alt")
    errors.extend(item for item in required if item not in names)
    if not any(name.endswith(".opf") for name in names):
        errors.append("*.opf")
    if not any("nav" in name.lower() for name in names):
        errors.append("nav")
    if not any("cover" in name.lower() for name in names):
        errors.append("cover")
    return errors, warnings


def remove_auto_title_heading_from_epub(
    path: Path,
    title: str,
    nav_title: str | None = None,
) -> None:
    """Pandoc emits a visible H1 before the custom title page.

    `--epub-title-page=false` disables Pandoc's generated title page, but the
    first body file may still start with a metadata-derived H1. Reader apps can
    paginate that as a lonely title page before our formatted title page.
    """
    with zipfile.ZipFile(path, "r") as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]

    title_re = re.escape(title.strip())
    h1_pattern = re.compile(
        rb'(<body[^>]*>\s*<section[^>]*>\s*)'
        rb'<h1[^>]*>\s*'
        + title_re.encode("utf-8")
        + rb'\s*</h1>\s*(?=<div class="frontmatter-page titlepage")',
        flags=re.DOTALL,
    )
    nav_label = (nav_title or "Titelseite").strip() or "Titelseite"
    nav_title_pattern = re.compile(
        rb'(<nav[^>]*epub:type="toc"[^>]*>.*?<ol[^>]*>\s*'
        rb'<li[^>]*>\s*<a\b[^>]*>)'
        + re.escape(html.escape(title.strip()).encode("utf-8"))
        + rb'(</a>)',
        flags=re.DOTALL,
    )

    new_entries: list[tuple[zipfile.ZipInfo, bytes]] = []
    changed = False
    for info, data in entries:
        if info.filename.endswith(".xhtml") and b"frontmatter-page titlepage" in data:
            new_data, count = h1_pattern.subn(rb"\1", data, count=1)
            if count:
                data = new_data
                changed = True
        if info.filename.endswith("nav.xhtml"):
            new_data, count = nav_title_pattern.subn(
                rb"\1" + html.escape(nav_label).encode("utf-8") + rb"\2",
                data,
                count=1,
            )
            if count:
                data = new_data
                changed = True
        new_entries.append((info, data))

    if not changed:
        return

    tmp = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as zf:
        for info, data in new_entries:
            compression = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            new_info = zipfile.ZipInfo(info.filename, info.date_time)
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.internal_attr = info.internal_attr
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            zf.writestr(new_info, data, compress_type=compression)
    tmp.replace(path)


_TRAILING_IMAGE_THEN_NOTES = re.compile(
    rb'(<div class="chapter-illustration[^"]*">(?:(?!</div>).)*</div>\s*)(</section>\s*)'
    rb'(<section\b[^>]*epub:type="footnotes"[^>]*>.*?</section>)',
    re.DOTALL,
)


def lift_notes_above_trailing_image(data: bytes) -> bytes:
    """Setzt den Notenblock direkt hinter den Kapiteltext.

    Pandoc teilt an der Ueberschrift; das Bild des NAECHSTEN Kapitels steht noch in der Datei des
    vorigen und hat einen Seitenumbruch danach. Die Noten landeten so hinter dem Bild auf einer
    eigenen Seite. Hier rutscht der Block (mit Trennstrich) vor dieses Bild, wie im PDF am Kapitelende.
    """
    return _TRAILING_IMAGE_THEN_NOTES.sub(lambda m: m.group(3) + b"\n" + m.group(1) + m.group(2), data, count=1)


def link_epub_footnotes(path: Path, heading: str) -> int:
    """Macht den Notenblock am Kapitelende auch ohne Pop-up-Funktion des Readers lesbar.

    Pandoc setzt die Noten ohne Nummer ans Dateiende. Lesegeraete ohne Pop-up zeigen sie dann
    als lose Absaetze. Hier bekommt der Block eine Ueberschrift und jede Note ihre Nummer als
    Link zurueck zur Textstelle. Gibt die Zahl der verknuepften Noten zurueck.
    """
    with zipfile.ZipFile(path, "r") as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]

    note_re = re.compile(
        rb'(<aside\b[^>]*epub:type="footnote"[^>]*\bid="fn(\d+)"[^>]*>\s*<p>)(?!<a class="fn-num")'
    )
    block_re = re.compile(rb'(<section\b[^>]*epub:type="footnotes"[^>]*>\s*<hr\s*/>)')
    title = (
        b'<p class="footnotes-title"><strong>' + html.escape(heading).encode("utf-8") + b"</strong></p>"
    )
    # Pandoc 3.x setzt im EPUB3 die Ziffer ohne <sup> in den Link; dann wirkt keine Hochstellung
    # und der Abstand (CSS `a.footnote-ref sup`) greift nie: die Ziffer klebt am Wort.
    marker_re = re.compile(rb'(<a\b[^>]*\bclass="footnote-ref"[^>]*>)(\d+)(</a>)')
    linked = 0
    superscripted = 0
    new_entries: list[tuple[zipfile.ZipInfo, bytes]] = []
    for info, data in entries:
        if info.filename.endswith(".xhtml") and b'class="footnote-ref"' in data:
            data, marked = marker_re.subn(rb"\1<sup>\2</sup>\3", data)
            superscripted += marked
        if info.filename.endswith(".xhtml") and b'epub:type="footnotes"' in data:
            data, count = note_re.subn(
                lambda m: m.group(1) + b'<a class="fn-num" href="#fnref' + m.group(2)
                + b'" role="doc-backlink">' + m.group(2) + b".</a> ",
                data,
            )
            if count:
                data = block_re.sub(lambda m: m.group(1) + title, data, count=1)
                data = lift_notes_above_trailing_image(data)
                linked += count
        new_entries.append((info, data))

    if not linked and not superscripted:
        return 0
    tmp = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as zf:
        for info, data in new_entries:
            compression = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            new_info = zipfile.ZipInfo(info.filename, info.date_time)
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.internal_attr = info.internal_attr
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            zf.writestr(new_info, data, compress_type=compression)
    tmp.replace(path)
    return linked


def add_epub_series_metadata(path: Path, meta: dict[str, Any]) -> None:
    """Schreibt die Reihenzugehoerigkeit ins EPUB-OPF (EPUB 3 collections).

    Quelle ist `book.series` und `book.series_volume` in `export.yaml`. Sie
    landen als `belongs-to-collection` + `collection-type` + `group-position`
    im OPF, damit Haendler die Baende einer Reihe zuordnen koennen. Im Buch
    selbst wird keine Bandnummer gedruckt - die steht im Covermotiv und wird
    dort gepflegt. Ohne `series` bleibt das EPUB unveraendert.
    """
    series = str(meta.get("series") or "").strip()
    if not series:
        return
    volume = meta.get("series_volume")
    additions = [
        '<meta property="belongs-to-collection" id="series-1">'
        f"{html.escape(series)}</meta>",
        '<meta refines="#series-1" property="collection-type">series</meta>',
    ]
    if volume not in (None, ""):
        additions.append(
            '<meta refines="#series-1" property="group-position">'
            f"{html.escape(str(volume))}</meta>"
        )
    block = "".join(additions).encode("utf-8")

    with zipfile.ZipFile(path, "r") as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]

    changed = False
    new_entries: list[tuple[zipfile.ZipInfo, bytes]] = []
    for info, data in entries:
        if (
            info.filename.endswith(".opf")
            and b"belongs-to-collection" not in data
            and b"</metadata>" in data
        ):
            data = data.replace(b"</metadata>", block + b"</metadata>", 1)
            changed = True
        new_entries.append((info, data))

    if not changed:
        return

    tmp = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as zf:
        for info, data in new_entries:
            compression = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            new_info = zipfile.ZipInfo(info.filename, info.date_time)
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.internal_attr = info.internal_attr
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            zf.writestr(new_info, data, compress_type=compression)
    tmp.replace(path)


def add_epub_subtitle_metadata(path: Path, meta: dict[str, Any]) -> None:
    """Schreibt den Untertitel als ``dc:subtitle`` ins EPUB-OPF.

    `book.subtitle` erschien bis 2026-11-11 nur auf der Titelseite im Buch,
    nicht in den Metadaten - Haendler und Lesegeraete sahen also nur den
    Haupttitel (Befund bei `die-dritte-chronik`). EPUB 3 fuehrt den Untertitel
    als eigenes `dc:subtitle`-Element. Ohne `subtitle` bleibt das EPUB
    unveraendert.
    """
    subtitle = str(meta.get("subtitle") or "").strip()
    if not subtitle:
        return
    block = (
        f'<dc:subtitle id="epub-subtitle-1">{html.escape(subtitle)}</dc:subtitle>'
    ).encode("utf-8")

    with zipfile.ZipFile(path, "r") as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]

    changed = False
    new_entries: list[tuple[zipfile.ZipInfo, bytes]] = []
    for info, data in entries:
        if (
            info.filename.endswith(".opf")
            and b"<dc:subtitle" not in data
            and b"</metadata>" in data
        ):
            data = data.replace(b"</metadata>", block + b"</metadata>", 1)
            changed = True
        new_entries.append((info, data))

    if not changed:
        return

    tmp = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as zf:
        for info, data in new_entries:
            compression = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            new_info = zipfile.ZipInfo(info.filename, info.date_time)
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.internal_attr = info.internal_attr
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            zf.writestr(new_info, data, compress_type=compression)
    tmp.replace(path)


def rel_label(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def output_basename(
    meta: dict[str, Any],
    style: str,
    scope: str,
    chapter: str | None,
    print_spec: Any | None = None,
) -> str:
    title = sanitize_filename(str(meta.get("title", "export")))
    if scope == "chapter":
        name = f"chapter-{chapter}-{title}-{style}"
    else:
        name = f"book-{title}-{style}"
    slug = getattr(print_spec, "filename_slug", None) if print_spec is not None else None
    if slug:
        return f"{name}-{slug}"
    return name


def print_overlay_from_args(args: argparse.Namespace) -> dict[str, Any]:
    overlay: dict[str, Any] = {}
    if getattr(args, "trim_size", None):
        overlay["trim_size"] = normalize_trim_size(args.trim_size)
    if getattr(args, "layout_profile", None):
        overlay["layout_profile"] = normalize_layout_profile(args.layout_profile)
    if getattr(args, "illustration_mode", None):
        overlay["illustration_mode"] = normalize_illustration_mode(args.illustration_mode)
    if getattr(args, "paper", None):
        overlay["paper"] = normalize_paper(args.paper)
    if getattr(args, "chapter_start", None):
        overlay["chapter_start"] = str(args.chapter_start)
    return overlay


def preflight_review_gate(
    repo_root: Path,
    book: dict[str, Any],
    style: str,
    scope: str,
    chapter_id: str | None,
) -> list[tuple[str, int | None, str, str]]:
    """Deterministischer Release-Gate vor Export: ERROR > 0 -> STOP.

    Laeuft report-only ueber die Scope-Kapitel und sammelt
    (chapter, scene|None, category, message). Schreibt keine Reports.
    """
    from lib.review_checks import (
        apply_length_outliers,
        chapter_findings,
        review_chapter_deterministic,
    )
    from lib.workbench_state import chapter_ids as workbench_chapter_ids

    try:
        ids = workbench_chapter_ids(book, repo_root)
    except Exception:
        ids = []
    if scope == "chapter" and chapter_id:
        ids = [chapter_id] if chapter_id in ids or not ids else [chapter_id]
    reviews = []
    for cid in ids:
        try:
            review = review_chapter_deterministic(repo_root, book, cid, style)
        except Exception:
            continue
        reviews.append(review)
    # Buchweite Laengen-Ausreisser gehoeren ins Gate: `length_outlier` laesst
    # sich nur ueber alle Szenen eines Scopes berechnen, ein ERROR daraus
    # wuerde sonst ungeprueft exportiert (greift ab 10 Szenen im Scope).
    apply_length_outliers(
        reviews,
        source_lang=str(book.get("source_lang") or "ru"),
    )
    errors: list[tuple[str, int | None, str, str]] = []
    for review in reviews:
        for item in chapter_findings(review):
            if item.severity == "ERROR":
                errors.append((review.chapter, item.scene, item.category, item.message))
    return errors


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        if hasattr(sys.stdout, "buffer"):
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                          errors="replace")

    ap = argparse.ArgumentParser(
        description="Exportiert DOCX/EPUB/A5-PDF/Taschenbuch-Innenleben/Taschenbuch komplett aus DE-Szenen."
    )
    ap.add_argument("--book", default=None, help="Buch-ID")
    ap.add_argument("--style", required=True, help="Style-Profil/Output-Ordner")
    ap.add_argument("--scope", choices=["chapter", "book"], required=True)
    ap.add_argument("--chapter", default=None, help="Kapitel-ID bei scope=chapter")
    ap.add_argument("--format", choices=EXPORT_FORMATS, default="all")
    ap.add_argument("--allow-partial", action="store_true")
    ap.add_argument(
        "--allow-review-errors",
        action="store_true",
        help="Export trotz deterministischer Review-ERRORs (nur bewusst, wird im Manifest vermerkt).",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--trim-size",
        choices=list(TRIM_SIZES),
        default=None,
        help="Paperback-Trim: 5.5x8.5 oder 6x9 (nur paperback / paperback-complete).",
    )
    ap.add_argument(
        "--layout-profile",
        choices=list(LAYOUT_PROFILES),
        default=None,
        help="Satzprofil: classic oder long_classic (nur Print).",
    )
    ap.add_argument(
        "--illustration-mode",
        choices=list(ILLUSTRATION_MODES),
        default=None,
        help="Kapitelbilder: full_page oder inline (nur Print).",
    )
    ap.add_argument(
        "--paper",
        choices=list(PAPER_KINDS),
        default=None,
        help="KDP-Papier fuer Seitenlimit/Ruecken: cream, white, groundwood.",
    )
    ap.add_argument(
        "--chapter-start",
        choices=list(CHAPTER_START_MODES),
        default=None,
        help="Kapitelbeginn: next_page oder recto (nur Print).",
    )
    args = ap.parse_args()

    book = find_book(args.book)
    output_root = book_output_root(REPO_ROOT, book)
    gate_errors = preflight_review_gate(
        REPO_ROOT, book, args.style,
        scope=args.scope, chapter_id=args.chapter,
    )
    if gate_errors and not args.allow_review_errors:
        print("ABBRUCH: deterministische Review-ERRORs vor Export:")
        for chapter_id, scene_no, category, message in gate_errors[:20]:
            scene = f"/{scene_no:02d}" if scene_no is not None else ""
            print(f"  {chapter_id}{scene}: {category} - {message}")
        if len(gate_errors) > 20:
            print(f"  ... und {len(gate_errors) - 20} weitere")
        print("Nutze --allow-review-errors nur bewusst (wird im Manifest vermerkt).")
        return 2
    if gate_errors:
        print(f"HINWEIS: Export trotz {len(gate_errors)} Review-ERROR(s) (--allow-review-errors).")
    meta = load_export_config(book)
    result = collect_export(
        output_root=output_root,
        style=args.style,
        scope=args.scope,
        chapter_id=args.chapter,
        allow_partial=args.allow_partial,
        source_lang=str(book.get("source_lang") or "ru"),
    )
    print(f"=== Export: {meta.get('title', book.get('title'))} ===")
    print(f"Scope: {args.scope}")
    print(f"Style: {args.style}")
    print(f"Format: {args.format}")
    source_lang_label = str(book.get("source_lang") or "ru").upper()
    if result.missing_by_chapter:
        print("Fehlende Szenen:")
        for cid, nums in result.missing_by_chapter.items():
            print(f"  {cid}: " + ", ".join(f"{num:02d}" for num in nums))
    if result.missing_by_chapter and not args.allow_partial:
        print("ABBRUCH: unvollstaendig. Nutze --allow-partial fuer Teil-Export.")
        return 2
    if not result.chapters:
        print("ABBRUCH: keine exportierbaren Szenen gefunden.")
        return 2

    for chapter in result.chapters:
        print(
            f"Kapitel {chapter.chapter_id}: "
            f"{len(chapter.scenes)} Szenen exportierbar "
            f"({source_lang_label}={chapter.ru_count}, DE={chapter.de_count})"
        )
    illustrations = collect_illustrations(result.chapters, meta)
    if illustrations_enabled(meta):
        print(f"Illustrationen: {len(illustrations)} gefunden")
        for item in illustrations:
            print(f"  {illustration_label(item)}: {rel_label(item.path)}")
    footnotes = footnote_plan_for_export(meta, output_root, args.style, result.chapters)
    if footnotes is not None:
        print(
            f"Fußnoten: {len(footnotes.applied)} freigegebene Note(n)"
            + (f", {footnotes.skipped} übersprungen" if footnotes.skipped else "")
            + (f", Text geändert in Kapitel {', '.join(footnotes.stale_chapters)}" if footnotes.stale_chapters else "")
        )
    if args.dry_run:
        print("(dry-run: keine Dateien geschrieben)")
        return 0

    dirs = export_dirs(book_exports_root(REPO_ROOT, book), args.style, args.scope)
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    print_overlay = print_overlay_from_args(args)
    if print_overlay and args.format not in PRINT_FORMATS:
        print("HINWEIS: Print-Optionen (--trim-size/--layout-profile/...) gelten nur fuer paperback.")
        print_overlay = {}
    print_spec = (
        load_print_spec(REPO_ROOT, meta, overlay=print_overlay)
        if args.format in PRINT_FORMATS
        else None
    )
    base = output_basename(
        meta, args.style, args.scope, args.chapter, print_spec=print_spec
    )
    base = f"{base}-{timestamp}"
    scope_label = (
        f"Kapitel {args.chapter}" if args.scope == "chapter" else "Gesamtes Buch"
    )
    title = document_title(meta, args.scope, result.chapters[0])
    catalog_entries = (
        load_series_catalog(REPO_ROOT, exclude_book_id=str(book.get("id") or ""))
        if args.scope == "book"
        else []
    )
    print_cover_asset = find_print_cover(meta)
    cover_path = prepare_cover(
        dirs["work"] / base,
        title=title,
        author=str(meta.get("author", book.get("author", ""))),
        style=args.style,
        scope_label=scope_label,
        meta=meta,
    )
    md_path = dirs["work"] / f"{base}.md"
    cover_ref = markdown_image_path(cover_path, md_path)
    extras = extras_for_export(meta, output_root, args.style, result.chapters, args.scope)
    if extras is not None:
        print(
            f"Kapitelauftakt: {len(extras.context)} Kontextseite(n), {len(extras.mottos)} Zeit-Zitat(e)"
            + (f", Text geändert in Kapitel {', '.join(extras.stale_chapters)}" if extras.stale_chapters else "")
        )
    md_text = render_export_markdown(
        result.chapters,
        meta,
        args.style,
        args.scope,
        result.partial,
        cover_ref,
        markdown_path=md_path,
        illustrations=illustrations,
        catalog_entries=catalog_entries,
        footnotes=footnotes,
        extras=extras,
    )
    md_path.write_text(md_text, encoding="utf-8")

    outputs: list[Path] = []
    if args.format in ("docx", "all"):
        docx_path = dirs["docx"] / f"{base}.docx"
        write_docx(
            docx_path, result.chapters, meta, args.style, args.scope,
            result.partial, cover_path, illustrations, footnotes=footnotes, extras=extras,
        )
        outputs.append(docx_path)
    if args.format in ("epub", "all"):
        epub_path = dirs["epub"] / f"{base}.epub"
        write_epub(epub_path, md_path, cover_path, meta, extras=bool(extras))
        remove_auto_title_heading_from_epub(
            epub_path,
            document_title(meta, args.scope, result.chapters[0] if result.chapters else None),
            str(front_matter_config(meta).get("title_heading") or "Titelseite"),
        )
        if footnotes:
            link_epub_footnotes(epub_path, notes_heading(meta))
        add_epub_series_metadata(epub_path, meta)
        add_epub_subtitle_metadata(epub_path, meta)
        errors, warnings = check_epub(epub_path)
        if warnings:
            print(f"EPUB-Warnungen (Pandoc-Artefakte):")
            for w in warnings:
                print(f"  {w}")
        if errors:
            raise RuntimeError(
                "EPUB-Sanity-Check fehlgeschlagen: " + ", ".join(errors)
            )
        outputs.append(epub_path)
    pdf_html_path: Path | None = None
    pdf_css_path: Path | None = None
    print_report_path: Path | None = None
    pdf_blank_pages: list[int] = []
    if args.format == "pdf":
        pdf_path = dirs["pdf"] / f"{base}.pdf"
        pdf_html_path = dirs["work"] / f"{base}.pdf.html"
        pdf_css_path = write_pdf_css(dirs["work"] / "book-print.css")
        pdf_html = render_pdf_html(
            result.chapters,
            meta,
            args.style,
            args.scope,
            result.partial,
            cover_path,
            pdf_html_path,
            pdf_css_path,
            illustrations,
            footnotes=footnotes,
            extras=extras,
        )
        pdf_html_path.write_text(pdf_html, encoding="utf-8")
        write_pdf(pdf_path, pdf_html_path)
        from lib.print_pdf import blank_page_warning, find_blank_pages

        pdf_blank_pages = find_blank_pages(pdf_path)
        if pdf_blank_pages:
            print(blank_page_warning(pdf_blank_pages))
        outputs.append(pdf_path)
    if args.format in PRINT_FORMATS:
        print_spec = print_spec or load_print_spec(REPO_ROOT, meta, overlay=print_overlay)
        # Taschenbuchsatz bevorzugt die Druckoriginale aus assets/master/;
        # ohne Master-Variante bleibt es bei den E-Reader-Bildern.
        print_illustrations = collect_illustrations(
            result.chapters, meta, prefer_master=True
        )
        master_used = sum(
            1
            for item in print_illustrations
            if MASTER_DIRNAME in Path(item.path).parts
        )
        if master_used:
            print(
                f"Taschenbuchbilder: {master_used}/{len(print_illustrations)} "
                f"aus assets/{MASTER_DIRNAME}/"
            )
        pdf_html_path = dirs["work"] / f"{base}.paperback.html"
        pdf_css_path = dirs["work"] / "book-paperback.css"
        pdf_path = dirs["print"] / f"{base}-paperback-interior.pdf"
        print_report_path = dirs["print"] / f"{base}-print-report.json"
        print_cover_path = print_cover_asset
        pdf_html = render_pdf_html(
            result.chapters,
            meta,
            args.style,
            args.scope,
            result.partial,
            cover_path,
            pdf_html_path,
            pdf_css_path,
            print_illustrations,
            include_cover=False,
            catalog_entries=catalog_entries,
            illustration_mode=print_spec.illustration_mode,
            footnotes=footnotes,
            extras=extras,
        )
        report = export_paperback_interior(
            spec=print_spec,
            chapters=result.chapters,
            html_text=pdf_html,
            html_path=pdf_html_path,
            css_path=pdf_css_path,
            pdf_path=pdf_path,
            report_path=print_report_path,
            author=str(meta.get("author") or book.get("author") or ""),
            title=str(meta.get("title") or book.get("title") or title),
            illustrations=print_illustrations,
        )
        outputs.append(pdf_path)
        outputs.append(print_report_path)
        print(
            f"Taschenbuch: {report.get('page_count')} Seiten, "
            f"{report.get('trim_size')} / {report.get('layout_profile')} / "
            f"{report.get('illustration_mode')}, "
            f"Bundsteg {report.get('gutter_mm')} mm, "
            f"{report.get('iterations')} Satzlauf(e), "
            f"KDP-max {report.get('kdp_max_pages')}"
        )
        for warning in report.get("warnings") or []:
            print(f"  Hinweis: {warning}")
        if args.format == "paperback-complete":
            complete_parts: list[Path] = []
            if print_cover_path is not None:
                cover_pdf = export_print_cover_page(
                    cover_path=print_cover_path,
                    html_path=dirs["work"] / f"{base}.print-cover.html",
                    pdf_path=dirs["work"] / f"{base}.print-cover.pdf",
                    spec=print_spec,
                )
                complete_parts.append(cover_pdf)
                print(f"Druckcover: {rel_label(print_cover_path)}")
            else:
                print("Druckcover: keines (cover-print fehlt, PDF ohne Coverbild).")
            complete_parts.append(pdf_path)
            back_pdf = export_print_back_page(
                meta=meta,
                html_path=dirs["work"] / f"{base}.print-back.html",
                pdf_path=dirs["work"] / f"{base}.print-back.pdf",
                spec=print_spec,
            )
            complete_parts.append(back_pdf)
            complete_path = dirs["print"] / f"{base}-paperback-complete.pdf"
            concat_pdfs(complete_parts, complete_path)
            outputs.append(complete_path)
            print(f"Taschenbuch komplett: {count_pdf_pages(complete_path)} Seiten")
            if print_cover_path is not None:
                wrap_path = export_print_wrap(
                    meta=meta,
                    cover_path=print_cover_path,
                    html_path=dirs["work"] / f"{base}.paperback-wrap.html",
                    pdf_path=dirs["print"] / f"{base}-paperback-wrap.pdf",
                    spec=print_spec,
                    page_count=int(report.get("page_count") or 1),
                )
                outputs.append(wrap_path)
                print(f"Wrap: {rel_label(wrap_path)}")
            report["print_cover"] = (
                rel_label(print_cover_path) if print_cover_path else None
            )
            report["complete_pdf"] = rel_label(complete_path)
            write_print_report(print_report_path, report)
    manifest_path = dirs["manifests"] / f"{base}.json"
    manifest = {
        "book_id": book["id"],
        "book_title": meta.get("title", book.get("title")),
        "style": args.style,
        "scope": args.scope,
        "chapter": args.chapter if args.scope == "chapter" else None,
        "format": args.format,
        "partial": result.partial,
        "review_gate_errors": len(gate_errors),
        "review_gate_bypassed": bool(gate_errors and args.allow_review_errors),
        "footnotes": footnotes.summary() if footnotes is not None else None,
        "extras": extras.summary() if extras is not None else None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "chapters": [
            {
                "id": chapter.chapter_id,
                "scenes": len(chapter.scenes),
                "missing": chapter.missing,
            }
            for chapter in result.chapters
        ],
        "outputs": [rel_label(path) for path in outputs],
        "work_markdown": rel_label(md_path),
        "work_pdf_html": rel_label(pdf_html_path) if pdf_html_path else None,
        "work_pdf_css": rel_label(pdf_css_path) if pdf_css_path else None,
        "print_report": rel_label(print_report_path) if print_report_path else None,
        "blank_pages": pdf_blank_pages,
        "print_trim_size": getattr(print_spec, "trim_size", None),
        "print_layout_profile": getattr(print_spec, "layout_profile", None),
        "print_illustration_mode": getattr(print_spec, "illustration_mode", None),
        "print_paper": getattr(print_spec, "paper", None),
        "cover": rel_label(cover_path),
        "print_cover": rel_label(print_cover_asset) if print_cover_asset else None,
        "series": meta.get("series") or None,
        "series_volume": meta.get("series_volume"),
        "illustrations": [
            {
                "kind": item.kind,
                "chapter": item.chapter_id,
                "scene": item.scene_number,
                "path": rel_label(item.path),
            }
            for item in illustrations
        ],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("Geschrieben:")
    for path in outputs:
        print(f"  {rel_label(path)}")
    print(f"Arbeitsdatei: {rel_label(md_path)}")
    print(f"Manifest: {rel_label(manifest_path)}")
    cover_label = rel_label(cover_path)
    print(f"Cover: {cover_label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
