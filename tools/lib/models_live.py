"""Aktuelle OpenRouter-Modelle (Live-Liste), nach dem Vorbild von RomanForge/NovelWriter.

`config/models.yaml` ist ein von Hand gepflegter Katalog und veraltet schnell. Diese
Liste kommt direkt von OpenRouter (`/models`) und nimmt nur Modelle auf, die

- von einem bekannten Anbieter stammen,
- hoechstens `MAX_PRICE_USD_PER_MTOK` je Mio Tokens kosten (Ein- und Ausgabe),
- nicht abgelaufen sind und seit hoechstens 12 Monaten erschienen sind ("current").

Das Ergebnis liegt eine Stunde im Cache `var/cache/openrouter-models.json`. Scheitert der
Abruf, wird der alte Cache genutzt. Die Kostenschaetzung (`cost_estimate.model_prices`) liest
nur diesen Cache und ruft nie das Netz auf.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from lib.atomic_json import write_json_atomic

MODELS_URL = "https://openrouter.ai/api/v1/models"
ALLOWED_PROVIDER_PREFIXES = (
    "anthropic/", "google/", "openai/", "deepseek/", "moonshotai/", "qwen/", "z-ai/",
    "minimax/", "nvidia/", "x-ai/", "mistralai/", "xiaomi/",
)
PROVIDER_LABELS = {
    "anthropic": "Anthropic", "google": "Google", "openai": "OpenAI", "deepseek": "DeepSeek",
    "moonshotai": "Moonshot AI", "qwen": "Qwen", "z-ai": "Z.ai", "minimax": "MiniMax",
    "nvidia": "NVIDIA", "x-ai": "xAI", "mistralai": "Mistral", "xiaomi": "Xiaomi",
}
MAX_PRICE_USD_PER_MTOK = 20.0
CURRENT_MAX_AGE_MONTHS = 12
CACHE_TTL_SECONDS = 3600
_LEGACY_OPENAI = tuple(
    re.compile(p, re.IGNORECASE) for p in (
        r"^openai/gpt-3\.5(?:-|$)", r"^openai/gpt-4(?:-|$)", r"^openai/gpt-4o(?:-|$)",
        r"^openai/chatgpt-4o(?:-|$)", r"^openai/text-", r"^openai/(?:ada|babbage|curie|davinci)(?:-|$)",
    )
)
_SAFE_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,120}$")


class ModelsLiveError(RuntimeError):
    """Modellliste nicht ladbar (kein Schluessel, Netzwerk, ungueltige Antwort)."""


def is_safe_model_id(value: str | None) -> bool:
    return bool(value and _SAFE_MODEL_ID.match(value))


def cache_path(repo_root: Path) -> Path:
    return repo_root / "var" / "cache" / "openrouter-models.json"


def _price_per_mtok(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number * 1_000_000, 4) if number >= 0 else None


def _created(value: Any) -> datetime | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return datetime.fromtimestamp(number if number < 1e12 else number / 1000, tz=timezone.utc)


def _months_before(now: datetime, months: int) -> datetime:
    return now - timedelta(days=round(months * 30.44))


def classify_freshness(created: Any, expiration: Any = None, *, now: datetime | None = None) -> str:
    """current (<= 12 Monate), historical, deprecated (abgelaufen) oder unknown."""
    now = now or datetime.now(timezone.utc)
    expires = _created(expiration) if isinstance(expiration, (int, float)) else _parse_iso(expiration)
    if expires and expires <= now:
        return "deprecated"
    made = _created(created)
    if made is None or made > now:
        return "unknown"
    return "current" if made >= _months_before(now, CURRENT_MAX_AGE_MONTHS) else "historical"


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def slim_model(raw: Any, *, now: datetime | None = None) -> dict[str, Any] | None:
    """Ein Eintrag der OpenRouter-Liste, oder None, wenn er nicht aufgenommen wird."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
        return None
    model_id = raw["id"]
    if not model_id.startswith(ALLOWED_PROVIDER_PREFIXES) or any(p.match(model_id) for p in _LEGACY_OPENAI):
        return None
    if model_id.endswith(":batch"):
        return None  # asynchrone Batch-Variante, fuer unsere Sofort-Aufrufe unbrauchbar
    outputs = (raw.get("architecture") or {}).get("output_modalities")
    if isinstance(outputs, list) and outputs != ["text"]:
        return None  # Bild-/Audio-Ausgabe: keine Textmodelle
    pricing = raw.get("pricing") or {}
    price_in, price_out = _price_per_mtok(pricing.get("prompt")), _price_per_mtok(pricing.get("completion"))
    if price_in is None or price_out is None:
        return None
    if price_in > MAX_PRICE_USD_PER_MTOK or price_out > MAX_PRICE_USD_PER_MTOK:
        return None
    freshness = classify_freshness(raw.get("created"), raw.get("expiration_date"), now=now)
    if freshness in {"historical", "deprecated"}:
        return None
    made = _created(raw.get("created"))
    top = raw.get("top_provider") or {}
    max_out = top.get("max_completion_tokens")
    prefix = model_id.split("/", 1)[0]
    return {
        "id": model_id,
        "name": str(raw.get("name") or model_id).strip(),
        "provider": PROVIDER_LABELS.get(prefix, prefix),
        "description": str(raw.get("description") or "").strip()[:300],
        "price_in_usd_per_mtok": price_in,
        "price_out_usd_per_mtok": price_out,
        "context_length": int(raw["context_length"]) if str(raw.get("context_length") or "").isdigit() else 0,
        "max_completion_tokens": int(max_out) if isinstance(max_out, (int, float)) and max_out > 0 else None,
        "created": made.date().isoformat() if made else None,
        "freshness": freshness,
    }


def sort_models(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Neueste zuerst, bei gleichem Datum billigere zuerst."""
    return sorted(
        models,
        key=lambda m: (m["freshness"] != "current", _neg_date(m.get("created")),
                       m["price_in_usd_per_mtok"] + m["price_out_usd_per_mtok"], m["name"]),
    )


def _neg_date(value: Any) -> int:
    try:
        return -int(str(value).replace("-", ""))
    except ValueError:
        return 0


def _default_get(url: str, headers: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.get(url, headers=headers, timeout=30.0)
    except httpx.HTTPError as exc:
        raise ModelsLiveError(f"Modellliste nicht erreichbar: {exc}") from exc
    if response.status_code >= 400:
        raise ModelsLiveError(f"OpenRouter-Modellliste: HTTP {response.status_code} {response.text[:200]}")
    try:
        return response.json()
    except ValueError as exc:
        raise ModelsLiveError("OpenRouter-Modellliste ist kein gueltiges JSON.") from exc


def fetch_live_models(
    *, api_key: str | None = None, http_get: Callable[[str, dict[str, str]], dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    if api_key is None:
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        api_key = os.getenv("OPENROUTER_API_KEY", "")
    key = api_key.strip()
    if not key:
        raise ModelsLiveError("OPENROUTER_API_KEY fehlt; die Live-Modellliste braucht den Schluessel.")
    data = (http_get or _default_get)(MODELS_URL, {"Authorization": f"Bearer {key}", "X-Title": "peter-the-one"})
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ModelsLiveError("OpenRouter-Modellliste ohne Feld 'data'.")
    return sort_models([m for m in (slim_model(item, now=now) for item in items) if m])


def _read_cache(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("models"), list) else None


def live_models(
    repo_root: Path, *, refresh: bool = False, fetch: Callable[[], list[dict[str, Any]]] | None = None,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """{models, fetched_at, source: live|cache|stale-cache, error}. Faellt bei Fehlern auf den alten Cache zurueck."""
    path = cache_path(repo_root)
    cached = _read_cache(path)
    now = clock()
    if cached and not refresh and now - float(cached.get("fetched_epoch") or 0) < CACHE_TTL_SECONDS:
        return {"models": cached["models"], "fetched_at": cached.get("fetched_at"), "source": "cache", "error": None}
    try:
        models = (fetch or fetch_live_models)()
    except ModelsLiveError as exc:
        if cached:
            return {"models": cached["models"], "fetched_at": cached.get("fetched_at"), "source": "stale-cache", "error": str(exc)}
        raise
    stamp = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json_atomic(path, {"fetched_at": stamp, "fetched_epoch": now, "models": models})
    return {"models": models, "fetched_at": stamp, "source": "live", "error": None}


def cached_price(model_id: str | None, repo_root: Path | None = None) -> tuple[float, float] | None:
    """Preis (Ein, Aus) in USD je Mio Tokens aus dem Cache; nie ein Netzwerkzugriff."""
    if not model_id:
        return None
    root = repo_root or Path(__file__).resolve().parents[2]
    cached = _read_cache(cache_path(root))
    for model in (cached or {}).get("models") or []:
        if model.get("id") == model_id:
            return float(model["price_in_usd_per_mtok"]), float(model["price_out_usd_per_mtok"])
    return None
