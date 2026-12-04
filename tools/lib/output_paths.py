"""Output path helpers for the multi-book translation pipeline."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


def book_output_root(repo_root: Path, book_cfg: dict) -> Path:
    return repo_root / (book_cfg.get("work_dir") or book_cfg["output_dir"])


def book_exports_root(repo_root: Path, book_cfg: dict) -> Path:
    if book_cfg.get("exports_dir"):
        return repo_root / book_cfg["exports_dir"]
    return book_output_root(repo_root, book_cfg) / "exports"


def chapters_dir(output_root: Path) -> Path:
    return output_root / "chapters"


def source_chapter_path(output_root: Path, chapter_id: str) -> Path:
    return chapters_dir(output_root) / f"{chapter_id}-source.md"


def source_scene_lang(book_cfg: dict | None = None, source_lang: str | None = None) -> str:
    lang = source_lang
    if not lang and book_cfg:
        lang = str(book_cfg.get("source_lang") or "")
    lang = (lang or "ru").strip().lower()
    return lang or "ru"


def source_scene_dir(
    output_root: Path,
    chapter_id: str,
    source_lang: str = "ru",
) -> Path:
    return output_root / "scenes" / source_scene_lang(source_lang=source_lang) / chapter_id


def ru_scene_dir(output_root: Path, chapter_id: str) -> Path:
    return source_scene_dir(output_root, chapter_id, "ru")


def de_scene_dir(output_root: Path, style: str, chapter_id: str) -> Path:
    return output_root / "scenes" / "de" / style / chapter_id


def assembled_dir(output_root: Path, style: str) -> Path:
    return output_root / "assembled" / style


def prompts_dir(output_root: Path) -> Path:
    return output_root / "prompts"


def source_scene_path(
    output_root: Path,
    chapter_id: str,
    scene_number: int,
    source_lang: str = "ru",
) -> Path:
    return source_scene_dir(output_root, chapter_id, source_lang) / f"scene-{scene_number:02d}.md"


def ru_scene_path(output_root: Path, chapter_id: str, scene_number: int) -> Path:
    return source_scene_path(output_root, chapter_id, scene_number, "ru")


def de_scene_path(
    output_root: Path,
    chapter_id: str,
    scene_number: int,
    style: str,
) -> Path:
    return de_scene_dir(output_root, style, chapter_id) / (
        f"scene-{scene_number:02d}.md"
    )


def assembled_translation_path(
    output_root: Path,
    chapter_id: str,
    version: int,
    style: str,
) -> Path:
    return assembled_dir(output_root, style) / (
        f"{chapter_id}-translation-v{version}-{style}.md"
    )


def prompt_path(
    output_root: Path,
    chapter_id: str,
    style: str,
    scene_number: int | None = None,
) -> Path:
    if scene_number is None:
        name = f"{chapter_id}-chapter-{style}.md"
    else:
        name = f"{chapter_id}-scene-{scene_number:02d}-{style}.md"
    return prompts_dir(output_root) / name


def prompts_sent_dir(output_root: Path) -> Path:
    return prompts_dir(output_root) / "sent"


def archive_sent_prompt(
    output_root: Path,
    *,
    chapter_id: str,
    style: str,
    provider: str,
    model: str,
    messages: list[dict[str, Any]],
    scene_number: int | None = None,
    part: int | None = None,
    total_parts: int | None = None,
    stamp: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> Path:
    """Speichert den exakt gesendeten API-Prompt unter work/prompts/sent/.

    Namensbeispiel:
    ``20260722-201530-006-scene-01-part-02-stil-01-original-openrouter.md``
    """
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    provider_slug = re.sub(r"[^a-z0-9._-]+", "-", str(provider or "api").lower()).strip("-") or "api"
    parts = [stamp, chapter_id]
    if scene_number is None:
        parts.append("chapter")
    else:
        parts.append(f"scene-{int(scene_number):02d}")
    if part is not None:
        parts.append(f"part-{int(part):02d}")
    parts.append(style)
    parts.append(provider_slug)
    stem = "-".join(parts)
    out_dir = prompts_sent_dir(output_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"{stem}.md"
    json_path = out_dir / f"{stem}.json"

    system = ""
    user = ""
    if messages:
        system = str(messages[0].get("content") or "")
    if len(messages) > 1:
        user = str(messages[1].get("content") or "")

    meta_lines = [
        f"# Gesendeter Prompt {chapter_id}",
        "",
        f"- Zeitstempel: {stamp}",
        f"- Provider: {provider}",
        f"- Modell: {model}",
        f"- Stil: {style}",
        f"- Kapitel: {chapter_id}",
    ]
    if scene_number is not None:
        meta_lines.append(f"- Szene: {int(scene_number):02d}")
    if part is not None:
        span = f"{int(part):02d}"
        if total_parts is not None:
            span += f"/{int(total_parts):02d}"
        meta_lines.append(f"- Chunk: {span}")
    if temperature is not None:
        meta_lines.append(f"- Temperatur: {temperature}")
    if max_tokens is not None:
        meta_lines.append(f"- max_tokens: {max_tokens}")
    meta_lines.extend([
        f"- System-Zeichen: {len(system)}",
        f"- User-Zeichen: {len(user)}",
        "",
        "## System",
        "",
        system.rstrip(),
        "",
        "## User",
        "",
        user.rstrip(),
        "",
    ])
    md_path.write_text("\n".join(meta_lines), encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "stamp": stamp,
                "chapter": chapter_id,
                "scene": scene_number,
                "part": part,
                "total_parts": total_parts,
                "style": style,
                "provider": provider,
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": messages,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return md_path


def parse_scene_number(path: Path, chapter_id: str | None = None) -> int | None:
    patterns = [
        r"^scene-(\d+)\.md$",
        r"^\d+-scene-(\d+)-ru\.md$",
        r"^\d+-scene-(\d+)-de-[a-z]+\.md$",
        r"^\d+-scene-(\d+)-v\d+-[a-z]+\.md$",
        r"^\d+-scene-(\d+)\.md$",
    ]
    for pat in patterns:
        m = re.match(pat, path.name)
        if m:
            return int(m.group(1))
    if chapter_id:
        m = re.match(rf"^{re.escape(chapter_id)}-szene-(\d+)\.md$", path.name)
        if m:
            return int(m.group(1))
    return None


def list_source_scene_paths(
    output_root: Path,
    chapter_id: str,
    source_lang: str = "ru",
) -> list[Path]:
    new_paths = sorted(source_scene_dir(output_root, chapter_id, source_lang).glob("scene-*.md"))
    if new_paths:
        return new_paths
    return sorted(chapters_dir(output_root).glob(f"{chapter_id}-scene-*-ru.md"))


def list_ru_scene_paths(output_root: Path, chapter_id: str) -> list[Path]:
    return list_source_scene_paths(output_root, chapter_id, "ru")


def version_from_translation_name(name: str) -> int:
    m = re.search(r"-translation-v(\d+)", name)
    if not m:
        return 0
    return int(m.group(1))


def existing_translation_versions(
    output_root: Path,
    chapter_id: str,
    style: str,
) -> list[Path]:
    new_pattern = re.compile(
        rf"^{re.escape(chapter_id)}-translation-v(\d+)-"
        rf"{re.escape(style)}\.md$"
    )
    new_pattern_without_style = re.compile(
        rf"^{re.escape(chapter_id)}-translation-v(\d+)\.md$"
    )
    legacy_pattern = re.compile(
        rf"^{re.escape(chapter_id)}-translation-v(\d+)-"
        rf"{re.escape(style)}\.md$"
    )
    paths = []
    new_dir = assembled_dir(output_root, style)
    if new_dir.exists():
        paths.extend(p for p in new_dir.iterdir() if new_pattern.match(p.name))
        paths.extend(
            p for p in new_dir.iterdir()
            if new_pattern_without_style.match(p.name)
        )
    old_dir = chapters_dir(output_root)
    if old_dir.exists():
        paths.extend(p for p in old_dir.iterdir() if legacy_pattern.match(p.name))
    return sorted(paths, key=lambda p: version_from_translation_name(p.name))


def translation_versions_by_chapter(output_root: Path, style: str) -> dict[str, list[Path]]:
    """Wie `existing_translation_versions`, aber für alle Kapitel mit je einem Verzeichnisdurchlauf.

    Die Einzelabfrage listet bei jedem Aufruf die ganzen Ordner; für eine Kapitelübersicht
    mit vielen Kapiteln dauert das Sekunden.
    """
    styled = re.compile(rf"^(?P<cid>.+)-translation-v(\d+)-{re.escape(style)}\.md$")
    plain = re.compile(r"^(?P<cid>.+)-translation-v(\d+)\.md$")
    styled_paths: dict[str, list[Path]] = {}
    plain_paths: dict[str, list[Path]] = {}
    legacy_paths: dict[str, list[Path]] = {}
    new_dir = assembled_dir(output_root, style)
    if new_dir.exists():
        for p in new_dir.iterdir():
            if m := styled.match(p.name):
                styled_paths.setdefault(m["cid"], []).append(p)
            if m := plain.match(p.name):
                plain_paths.setdefault(m["cid"], []).append(p)
    old_dir = chapters_dir(output_root)
    if old_dir.exists():
        for p in old_dir.iterdir():
            if m := styled.match(p.name):
                legacy_paths.setdefault(m["cid"], []).append(p)
    result: dict[str, list[Path]] = {}
    for cid in {*styled_paths, *plain_paths, *legacy_paths}:
        paths = styled_paths.get(cid, []) + plain_paths.get(cid, []) + legacy_paths.get(cid, [])
        result[cid] = sorted(paths, key=lambda p: version_from_translation_name(p.name))
    return result


def next_translation_path(output_root: Path, chapter_id: str, style: str) -> Path:
    existing = existing_translation_versions(output_root, chapter_id, style)
    next_v = 1
    if existing:
        next_v = max(version_from_translation_name(p.name) for p in existing) + 1
    out = assembled_translation_path(output_root, chapter_id, next_v, style)
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def find_scene_translations(
    output_root: Path,
    chapter_id: str,
    style: str,
) -> dict[int, Path]:
    result: dict[int, Path] = {}

    new_dir = de_scene_dir(output_root, style, chapter_id)
    if new_dir.exists():
        for p in sorted(new_dir.glob("scene-*.md")):
            num = parse_scene_number(p)
            if num is not None:
                result[num] = p
        if result:
            return result

    old_dir = chapters_dir(output_root)
    pattern_new = re.compile(
        rf"^{re.escape(chapter_id)}-scene-(\d+)-de-"
        rf"{re.escape(style)}\.md$"
    )
    pattern_old = re.compile(
        rf"^{re.escape(chapter_id)}-scene-(\d+)-v(\d+)-"
        rf"{re.escape(style)}\.md$"
    )
    versioned: dict[int, tuple[Path, int]] = {}
    if old_dir.exists():
        for p in old_dir.iterdir():
            m = pattern_new.match(p.name)
            if m:
                result[int(m.group(1))] = p
                continue
            m = pattern_old.match(p.name)
            if m:
                num = int(m.group(1))
                ver = int(m.group(2))
                if num not in versioned or ver > versioned[num][1]:
                    versioned[num] = (p, ver)
    for num, val in versioned.items():
        result.setdefault(num, val[0])
    return result


def list_chapter_ids_with_source_scenes(
    output_root: Path,
    source_lang: str = "ru",
) -> list[str]:
    ids = set()
    source_root = output_root / "scenes" / source_scene_lang(source_lang=source_lang)
    if source_root.exists():
        ids.update(p.name for p in source_root.iterdir() if p.is_dir())
    old_dir = chapters_dir(output_root)
    if old_dir.exists():
        for p in old_dir.glob("*-scene-*-ru.md"):
            m = re.match(r"(\d+)-scene-\d+-ru\.md", p.name)
            if m:
                ids.add(m.group(1))
    return sorted(ids)


def list_chapter_ids_with_ru_scenes(output_root: Path) -> list[str]:
    return list_chapter_ids_with_source_scenes(output_root, "ru")
