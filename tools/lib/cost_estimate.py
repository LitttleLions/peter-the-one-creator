"""Kostenschaetzung fuer KI-Laeufe (nur Richtwerte, vor jedem bezahlten Lauf anzeigen).

Preise stehen je Modell in `config/models.yaml` (`price_in_usd_per_mtok`,
`price_out_usd_per_mtok`). Fehlt ein Preis, bleibt `usd` leer; die Token-Mengen
werden trotzdem gemeldet.
"""
from __future__ import annotations

from typing import Any

from lib.models_registry import ModelError, load_models_registry

CHARS_PER_TOKEN = 4  # grobe Naeherung fuer deutschen Text
RETRY_FACTOR = 2  # Obergrenze: jeder Aufruf einmal wiederholt


def model_prices(model_id: str | None) -> tuple[float, float] | None:
    if not model_id:
        return None
    try:
        entry = load_models_registry().get(model_id)
    except ModelError:
        entry = None
    price_in, price_out = (entry or {}).get("price_in_usd_per_mtok"), (entry or {}).get("price_out_usd_per_mtok")
    if isinstance(price_in, (int, float)) and isinstance(price_out, (int, float)):
        return float(price_in), float(price_out)
    # Nicht im Katalog oder ohne Preis: Preis aus der zwischengespeicherten Live-Liste (kein Netzwerk).
    from lib.models_live import cached_price

    return cached_price(model_id)


def build_estimate(
    *, model: str | None, calls: int, input_tokens: int, output_tokens: int
) -> dict[str, Any]:
    """Erwartung (ein Aufruf je Einheit) und Obergrenze (jeder Aufruf einmal wiederholt)."""
    prices = model_prices(model)

    def usd(tokens_in: int, tokens_out: int) -> float | None:
        if prices is None:
            return None
        return round((tokens_in * prices[0] + tokens_out * prices[1]) / 1_000_000, 4)

    return {
        "model": model,
        "calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "input_tokens_max": input_tokens * RETRY_FACTOR,
        "output_tokens_max": output_tokens * RETRY_FACTOR,
        "usd": usd(input_tokens, output_tokens),
        "usd_max": usd(input_tokens * RETRY_FACTOR, output_tokens * RETRY_FACTOR),
        "price_known": prices is not None,
    }


def format_estimate(estimate: dict[str, Any]) -> str:
    text = (
        f"{estimate['calls']} Aufruf(e), ca. {estimate['input_tokens']} Tokens Eingabe und "
        f"{estimate['output_tokens']} Tokens Ausgabe (mit Wiederholung bis {estimate['input_tokens_max']} / "
        f"{estimate['output_tokens_max']})"
    )
    if estimate["usd"] is None:
        return text + "; Preis des Modells unbekannt (price_in_usd_per_mtok in config/models.yaml ergänzen)."
    return text + f"; Richtwert {estimate['usd']:.4f} USD, höchstens {estimate['usd_max']:.4f} USD."
