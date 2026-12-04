"""JSON-Dateien atomar schreiben (Freigaben duerfen bei einem Abbruch nicht halb auf der Platte liegen)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json_atomic(path: Path, data: Any) -> None:
    """Erst in eine Nachbardatei schreiben, dann ersetzen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
