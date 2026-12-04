from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import cost_estimate  # noqa: E402
from lib import models_live as ml  # noqa: E402
from lib.openrouter_client import OpenRouterClient  # noqa: E402

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


def ts(year: int, month: int = 1) -> int:
    return int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())


def raw(model_id: str, created: int, price_in: str = "0.000001", price_out: str = "0.000004", **extra) -> dict:
    return {"id": model_id, "name": model_id.split("/")[1], "created": created,
            "pricing": {"prompt": price_in, "completion": price_out}, "context_length": 200000,
            "top_provider": {"max_completion_tokens": 64000}, **extra}


class SlimTests(unittest.TestCase):
    def slim(self, item: dict):
        return ml.slim_model(item, now=NOW)

    def test_aktuelles_modell_mit_preisen_pro_million(self) -> None:
        model = self.slim(raw("anthropic/claude-sonnet-9", ts(2026, 6)))
        self.assertEqual((model["price_in_usd_per_mtok"], model["price_out_usd_per_mtok"]), (1.0, 4.0))
        self.assertEqual((model["provider"], model["freshness"], model["created"]), ("Anthropic", "current", "2026-06-01"))
        self.assertEqual(model["max_completion_tokens"], 64000)

    def test_aussortiert(self) -> None:
        self.assertIsNone(self.slim(raw("anthropic/claude-alt", ts(2024, 1))))  # zu alt
        self.assertIsNone(self.slim(raw("unbekannt/x", ts(2026, 6))))  # Anbieter
        self.assertIsNone(self.slim(raw("openai/gpt-4o", ts(2026, 6))))  # Legacy
        self.assertIsNone(self.slim(raw("google/teuer", ts(2026, 6), price_out="0.000050")))  # > 20 USD
        self.assertIsNone(self.slim(raw("google/gratis-unklar", ts(2026, 6), price_in="-1")))
        self.assertIsNone(self.slim(raw("google/abgelaufen", ts(2026, 6), expiration_date="2026-11-01")))
        self.assertIsNone(self.slim(raw("google/neu:batch", ts(2026, 6))))
        self.assertIsNone(self.slim(raw("google/bild", ts(2026, 6), architecture={"output_modalities": ["image", "text"]})))
        self.assertIsNotNone(self.slim(raw("google/text", ts(2026, 6), architecture={"output_modalities": ["text"]})))
        self.assertIsNone(self.slim({"id": 5}))
        self.assertIsNone(self.slim(raw("google/ohne-preis", ts(2026, 6), price_in="x")))

    def test_sortierung_neueste_zuerst_dann_preis(self) -> None:
        models = [self.slim(raw("google/a", ts(2026, 3))), self.slim(raw("google/b", ts(2026, 9), price_out="0.00001")),
                  self.slim(raw("google/c", ts(2026, 9)))]
        self.assertEqual([m["id"] for m in ml.sort_models(models)], ["google/c", "google/b", "google/a"])

    def test_sichere_ids(self) -> None:
        self.assertTrue(ml.is_safe_model_id("anthropic/claude-sonnet-4.6"))
        self.assertTrue(ml.is_safe_model_id("deepseek/deepseek-r1:free"))
        for bad in ("", None, "../x", "a b", "a;rm", "-x/y", "x" * 200):
            self.assertFalse(ml.is_safe_model_id(bad), bad)


class FetchTests(unittest.TestCase):
    def test_ohne_schluessel_fehler(self) -> None:
        with self.assertRaises(ml.ModelsLiveError):
            ml.fetch_live_models(api_key="  ")

    def test_filtert_und_sendet_schluessel(self) -> None:
        seen = {}

        def http_get(url, headers):
            seen.update(headers)
            return {"data": [raw("google/neu", ts(2026, 8)), raw("google/alt", ts(2023, 1))]}

        models = ml.fetch_live_models(api_key="sk-test", http_get=http_get, now=NOW)
        self.assertEqual([m["id"] for m in models], ["google/neu"])
        self.assertEqual(seen["Authorization"], "Bearer sk-test")
        with self.assertRaises(ml.ModelsLiveError):
            ml.fetch_live_models(api_key="k", http_get=lambda u, h: {"foo": 1})


class CacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model = ml.slim_model(raw("google/neu", ts(2026, 8)), now=NOW)

    def test_cache_ttl_refresh_und_fallback(self) -> None:
        calls = []

        def fetch():
            calls.append(1)
            return [self.model]

        first = ml.live_models(self.root, fetch=fetch, clock=lambda: 1000.0)
        self.assertEqual((first["source"], len(calls)), ("live", 1))
        again = ml.live_models(self.root, fetch=fetch, clock=lambda: 1500.0)
        self.assertEqual((again["source"], len(calls)), ("cache", 1))
        forced = ml.live_models(self.root, refresh=True, fetch=fetch, clock=lambda: 1500.0)
        self.assertEqual((forced["source"], len(calls)), ("live", 2))

        def broken():
            raise ml.ModelsLiveError("offline")

        stale = ml.live_models(self.root, fetch=broken, clock=lambda: 99999.0)
        self.assertEqual((stale["source"], stale["error"]), ("stale-cache", "offline"))
        self.assertEqual(stale["models"][0]["id"], "google/neu")

    def test_ohne_cache_und_ohne_netz_ist_fehler(self) -> None:
        def broken():
            raise ml.ModelsLiveError("offline")

        with self.assertRaises(ml.ModelsLiveError):
            ml.live_models(self.root, fetch=broken)

    def test_preis_aus_cache_ohne_netz_und_in_der_kostenschaetzung(self) -> None:
        self.assertIsNone(ml.cached_price("google/neu", self.root))
        ml.live_models(self.root, fetch=lambda: [self.model], clock=lambda: 1.0)
        self.assertEqual(ml.cached_price("google/neu", self.root), (1.0, 4.0))
        self.assertIsNone(ml.cached_price("google/andere", self.root))
        with patch("lib.models_live.cached_price", return_value=(2.0, 8.0)):
            est = cost_estimate.build_estimate(model="nicht/im-katalog", calls=1, input_tokens=1_000_000, output_tokens=1_000_000)
        self.assertEqual((est["price_known"], est["usd"]), (True, 10.0))


class ClientTests(unittest.TestCase):
    def make_client(self) -> OpenRouterClient:
        return OpenRouterClient(api_key="k", model="m", reasoning_effort="none", backoff_sec=0)

    def response(self, status: int, body: dict | None = None, text: str = ""):
        resp = MagicMock(status_code=status, text=text or "{}")
        resp.json.return_value = body or {}
        return resp

    def test_reasoning_pflicht_wird_einmal_mit_low_wiederholt(self) -> None:
        ok = {"choices": [{"message": {"content": "Text"}, "finish_reason": "stop"}], "usage": {}}
        posts = [self.response(400, text='{"error":"Reasoning is mandatory for this endpoint"}'), self.response(200, ok)]
        sent = []
        with patch("lib.openrouter_client.httpx.Client") as client_cls:
            http = client_cls.return_value.__enter__.return_value
            http.post.side_effect = lambda url, headers, json: (sent.append(dict(json["reasoning"])), posts.pop(0))[1]
            self.assertEqual(self.make_client().chat(system="s", user="u"), "Text")
        self.assertEqual(sent, [{"effort": "none"}, {"effort": "low"}])

    def test_anderer_400_bleibt_fehler(self) -> None:
        from lib.openrouter_client import OpenRouterError

        with patch("lib.openrouter_client.httpx.Client") as client_cls:
            http = client_cls.return_value.__enter__.return_value
            http.post.return_value = self.response(400, text="bad request")
            with self.assertRaises(OpenRouterError):
                self.make_client().chat(system="s", user="u")

    def test_for_structured_schaltet_reasoning_ab(self) -> None:
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "sk-x"}):
            client = OpenRouterClient.for_structured("google/neu")
        self.assertEqual((client.model, client.reasoning_effort), ("google/neu", "none"))


if __name__ == "__main__":
    unittest.main()
