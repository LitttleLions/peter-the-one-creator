"""Editions-Profil: schaltbare Module pro Buch (Block `edition:` in export.yaml).

Reine Konfigurationslogik ohne Abhaengigkeit von Streamlit oder FastAPI.
Fehlt der Block, ist nur das Kapitelbild an. Ein `profile:` setzt die Werte
aus `config/edition.yaml`; `modules:` im Block ueberschreibt sie.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PROFILES_PATH = Path(__file__).resolve().parents[2] / "config" / "edition.yaml"

INTENSITIES = ("light", "medium", "dense")
PRINT_MODES = ("chapter_end",)

# Je Modul: Optionen mit Standardwert. `enabled` gilt fuer jedes Modul.
MODULE_DEFAULTS: dict[str, dict[str, Any]] = {
    "chapter_image": {"enabled": True},
    "footnotes": {
        "enabled": False,
        "intensity": "medium",
        "print_mode": "chapter_end",
        "glossary": False,
    },
    "cast_list": {"enabled": False},
    "relation_map": {"enabled": False},
    "character_cards": {"enabled": False},
    "epigraph": {"enabled": False},
    "context_page": {"enabled": False},
    "map": {"enabled": False},
}

_CHOICES = {
    "intensity": INTENSITIES,
    "print_mode": PRINT_MODES,
}
_BOOL_OPTIONS = {"enabled", "glossary"}
_BLOCK_KEYS = {"profile", "modules"}


class EditionConfigError(ValueError):
    """Ungueltiger `edition:`-Block."""


def _load_profiles(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    profiles = data.get("profiles") or {}
    if not isinstance(profiles, dict):
        raise EditionConfigError(f"{path}: 'profiles' muss ein Mapping sein")
    return profiles


def _apply_modules(
    target: dict[str, dict[str, Any]], modules: Any, where: str
) -> None:
    if modules is None:
        return
    if not isinstance(modules, dict):
        raise EditionConfigError(f"{where}: 'modules' muss ein Mapping sein")
    for name, options in modules.items():
        if name not in MODULE_DEFAULTS:
            known = ", ".join(sorted(MODULE_DEFAULTS))
            raise EditionConfigError(
                f"{where}: unbekanntes Modul '{name}' (bekannt: {known})"
            )
        if options is None:
            continue
        if not isinstance(options, dict):
            raise EditionConfigError(f"{where}: Modul '{name}' muss ein Mapping sein")
        for key, value in options.items():
            if key not in MODULE_DEFAULTS[name]:
                raise EditionConfigError(
                    f"{where}: Modul '{name}' kennt die Option '{key}' nicht"
                )
            if key in _BOOL_OPTIONS and not isinstance(value, bool):
                raise EditionConfigError(
                    f"{where}: '{name}.{key}' muss true oder false sein, nicht {value!r}"
                )
            if key in _CHOICES and value not in _CHOICES[key]:
                allowed = ", ".join(_CHOICES[key])
                raise EditionConfigError(
                    f"{where}: '{name}.{key}'={value!r} ungueltig (erlaubt: {allowed})"
                )
            target[name][key] = value


def load_edition(
    raw: Any, profiles_path: Path | None = None
) -> dict[str, Any]:
    """Normalisiert den Rohblock zu {"profile": str | None, "modules": {...}}."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise EditionConfigError("Block 'edition' muss ein Mapping sein")
    unknown = set(raw) - _BLOCK_KEYS
    if unknown:
        raise EditionConfigError(
            f"edition: unbekannter Schluessel '{sorted(unknown)[0]}'"
        )

    modules = copy.deepcopy(MODULE_DEFAULTS)
    profile = raw.get("profile")
    if profile is not None:
        profiles = _load_profiles(profiles_path or DEFAULT_PROFILES_PATH)
        if profile not in profiles:
            raise EditionConfigError(f"edition: unbekanntes Profil '{profile}'")
        profile_cfg = profiles[profile] or {}
        _apply_modules(modules, profile_cfg.get("modules"), f"Profil '{profile}'")
    _apply_modules(modules, raw.get("modules"), "edition")
    return {"profile": profile, "modules": modules}


def available_profiles(
    profiles_path: Path | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Profilname -> vollstaendig aufgeloeste Modul-Werte (fuer die Oberflaeche)."""
    path = profiles_path or DEFAULT_PROFILES_PATH
    return {
        name: load_edition({"profile": name}, path)["modules"]
        for name in sorted(_load_profiles(path))
    }


def read_edition_raw(text: str) -> Any:
    """Rohblock `edition:` aus dem Text einer export.yaml (None, wenn er fehlt)."""
    data = yaml.safe_load(text) if text.strip() else None
    return (data or {}).get("edition")


def replace_edition_block(
    text: str, raw: Any, profiles_path: Path | None = None
) -> str:
    """Setzt den Block `edition:` in export.yaml-Text; alles andere bleibt unveraendert.

    Der Block wird vorher validiert. Zeilenenden und abschliessender
    Zeilenumbruch bleiben erhalten; Kommentare im alten Editionsblock gehen
    verloren, alle anderen Zeilen nicht.
    """
    load_edition(raw, profiles_path)
    block = yaml.safe_dump(
        {"edition": raw}, allow_unicode=True, sort_keys=False, default_flow_style=False
    ).splitlines()
    newline = "\r\n" if "\r\n" in text else "\n"
    had_trailing_newline = text.endswith(("\n", "\r\n")) if text else True
    lines = text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if re.match(r"^edition\s*:", line)), None
    )
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(block)
    else:
        end = len(lines)
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if line and not line[0].isspace() and not line.startswith("#"):
                end = i
                break
        # Kommentarzeilen direkt vor dem naechsten Schluessel gehoeren zu ihm.
        while end - 1 > start and lines[end - 1].startswith("#"):
            end -= 1
        lines[start:end] = block
    return newline.join(lines) + (newline if had_trailing_newline else "")


def edition_flags(meta: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Modul -> Optionen (inkl. `enabled`) aus dem Export-Meta."""
    edition = meta.get("edition")
    if not edition:
        edition = load_edition(None)
    return edition["modules"]


def module_enabled(meta: dict[str, Any], name: str) -> bool:
    flags = edition_flags(meta)
    if name not in flags:
        raise EditionConfigError(f"unbekanntes Modul '{name}'")
    return bool(flags[name]["enabled"])
