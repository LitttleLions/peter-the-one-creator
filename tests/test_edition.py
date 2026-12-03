from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib.edition import (  # noqa: E402
    EditionConfigError,
    edition_flags,
    available_profiles,
    load_edition,
    module_enabled,
    replace_edition_block,
)


class DefaultsTests(unittest.TestCase):
    def test_fehlender_block_nur_kapitelbild_an(self) -> None:
        for raw in (None, {}):
            flags = edition_flags({"edition": load_edition(raw)})
            enabled = {name for name, cfg in flags.items() if cfg["enabled"]}
            self.assertEqual(enabled, {"chapter_image"})

    def test_alle_module_vorhanden(self) -> None:
        flags = edition_flags({"edition": load_edition(None)})
        self.assertEqual(
            set(flags),
            {
                "chapter_image",
                "footnotes",
                "cast_list",
                "relation_map",
                "character_cards",
                "epigraph",
                "context_page",
                "map",
            },
        )

    def test_fussnoten_optionen_defaults(self) -> None:
        cfg = edition_flags({"edition": load_edition(None)})["footnotes"]
        self.assertEqual(cfg["intensity"], "medium")
        self.assertEqual(cfg["print_mode"], "chapter_end")
        self.assertFalse(cfg["glossary"])


class OverrideTests(unittest.TestCase):
    def test_modul_einschalten_und_option_setzen(self) -> None:
        raw = {"modules": {"footnotes": {"enabled": True, "intensity": "dense"}}}
        meta = {"edition": load_edition(raw)}
        self.assertTrue(module_enabled(meta, "footnotes"))
        self.assertEqual(edition_flags(meta)["footnotes"]["intensity"], "dense")
        self.assertEqual(edition_flags(meta)["footnotes"]["print_mode"], "chapter_end")
        self.assertFalse(module_enabled(meta, "cast_list"))

    def test_kapitelbild_abschaltbar(self) -> None:
        raw = {"modules": {"chapter_image": {"enabled": False}}}
        self.assertFalse(module_enabled({"edition": load_edition(raw)}, "chapter_image"))

    def test_meta_ohne_edition_gilt_als_default(self) -> None:
        self.assertTrue(module_enabled({}, "chapter_image"))
        self.assertFalse(module_enabled({}, "footnotes"))

    def test_profil_setzt_defaults_und_block_ueberschreibt(self) -> None:
        raw = {
            "profile": "klassiker-standard",
            "modules": {"cast_list": {"enabled": False}},
        }
        meta = {"edition": load_edition(raw)}
        self.assertEqual(meta["edition"]["profile"], "klassiker-standard")
        self.assertTrue(module_enabled(meta, "footnotes"))
        self.assertFalse(module_enabled(meta, "cast_list"))

    def test_profil_aus_eigener_datei(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "edition.yaml"
            path.write_text(
                "profiles:\n  mini:\n    modules:\n      epigraph: {enabled: true}\n",
                encoding="utf-8",
            )
            meta = {"edition": load_edition({"profile": "mini"}, profiles_path=path)}
        self.assertTrue(module_enabled(meta, "epigraph"))
        self.assertTrue(module_enabled(meta, "chapter_image"))

    def test_eingabe_wird_nicht_veraendert(self) -> None:
        raw = {"modules": {"footnotes": {"enabled": True}}}
        load_edition(raw)
        self.assertEqual(raw, {"modules": {"footnotes": {"enabled": True}}})


class ValidationTests(unittest.TestCase):
    def assertInvalid(self, raw: object, fragment: str) -> None:
        with self.assertRaises(EditionConfigError) as ctx:
            load_edition(raw)  # type: ignore[arg-type]
        self.assertIn(fragment, str(ctx.exception))

    def test_unbekanntes_modul(self) -> None:
        self.assertInvalid({"modules": {"wetterbericht": {"enabled": True}}}, "wetterbericht")

    def test_unbekannte_option(self) -> None:
        self.assertInvalid({"modules": {"cast_list": {"intensity": "light"}}}, "intensity")

    def test_ungueltige_intensitaet(self) -> None:
        self.assertInvalid(
            {"modules": {"footnotes": {"intensity": "extrem"}}}, "extrem"
        )

    def test_ungueltiger_print_mode(self) -> None:
        self.assertInvalid({"modules": {"footnotes": {"print_mode": "fuss"}}}, "print_mode")

    def test_enabled_muss_bool_sein(self) -> None:
        self.assertInvalid({"modules": {"footnotes": {"enabled": "ja"}}}, "enabled")

    def test_unbekanntes_profil(self) -> None:
        self.assertInvalid({"profile": "gibt-es-nicht"}, "gibt-es-nicht")

    def test_block_muss_mapping_sein(self) -> None:
        self.assertInvalid(["footnotes"], "edition")

    def test_unbekannter_schluessel_im_block(self) -> None:
        self.assertInvalid({"modulez": {}}, "modulez")


class ExportConfigTests(unittest.TestCase):
    def _meta(self, yaml_text: str) -> dict:
        import export_manuscript

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.yaml"
            path.write_text(yaml_text, encoding="utf-8")
            book = {"export_config": str(path), "title": "T", "author": "A"}
            return export_manuscript.load_export_config(book)

    def test_ohne_block_nur_kapitelbild(self) -> None:
        meta = self._meta("book:\n  title: T\n")
        self.assertTrue(module_enabled(meta, "chapter_image"))
        self.assertFalse(module_enabled(meta, "footnotes"))

    def test_block_wird_durchgereicht(self) -> None:
        meta = self._meta(
            "book:\n  title: T\nedition:\n  modules:\n"
            "    footnotes: {enabled: true, intensity: light}\n"
        )
        self.assertTrue(module_enabled(meta, "footnotes"))
        self.assertEqual(edition_flags(meta)["footnotes"]["intensity"], "light")

    def test_ungueltiger_block_bricht_ab(self) -> None:
        with self.assertRaises(EditionConfigError):
            self._meta("edition:\n  modules:\n    wetter: {enabled: true}\n")


class ReplaceBlockTests(unittest.TestCase):
    RAW = {"profile": None, "modules": {"footnotes": {"enabled": True, "intensity": "dense"}}}

    def test_block_wird_angehaengt_kommentare_bleiben(self) -> None:
        text = "# Kopf\nbook:\n  title: T  # wichtig\n"
        out = replace_edition_block(text, self.RAW)
        self.assertIn("# Kopf", out)
        self.assertIn("title: T  # wichtig", out)
        self.assertIn("\nedition:\n", out)
        self.assertTrue(out.endswith("\n"))

    def test_vorhandener_block_wird_ersetzt_rest_bleibt(self) -> None:
        text = (
            "book:\n  title: T\n"
            "edition:\n  modules:\n    cast_list: {enabled: true}\n"
            "# Kommentar nach dem Block\nwebsite:\n  enabled: false\n"
        )
        out = replace_edition_block(text, self.RAW)
        self.assertNotIn("cast_list", out)
        self.assertIn("intensity: dense", out)
        self.assertIn("# Kommentar nach dem Block\nwebsite:\n  enabled: false\n", out)
        self.assertEqual(out.count("edition:"), 1)

    def test_crlf_bleibt_erhalten(self) -> None:
        out = replace_edition_block("book:\r\n  title: T\r\n", self.RAW)
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_ergebnis_ist_lesbar_und_gleich(self) -> None:
        import yaml

        out = replace_edition_block("book:\n  title: T\n", self.RAW)
        self.assertEqual(yaml.safe_load(out)["edition"], self.RAW)

    def test_leere_datei(self) -> None:
        out = replace_edition_block("", self.RAW)
        self.assertTrue(out.startswith("edition:"))

    def test_ungueltig_wird_nicht_geschrieben(self) -> None:
        with self.assertRaises(EditionConfigError):
            replace_edition_block("book: {}\n", {"modules": {"x": {}}})


class ProfileListTests(unittest.TestCase):
    def test_repo_profile_gelistet(self) -> None:
        profiles = available_profiles()
        self.assertIn("klassiker-standard", profiles)
        modules = profiles["klassiker-standard"]
        self.assertTrue(modules["footnotes"]["enabled"])
        self.assertTrue(modules["chapter_image"]["enabled"])
        self.assertFalse(modules["relation_map"]["enabled"])


class RepoProfileTests(unittest.TestCase):
    def test_klassiker_standard_in_repo_konfiguration(self) -> None:
        meta = {"edition": load_edition({"profile": "klassiker-standard"})}
        self.assertTrue(module_enabled(meta, "footnotes"))
        self.assertEqual(edition_flags(meta)["footnotes"]["intensity"], "medium")
        self.assertTrue(module_enabled(meta, "cast_list"))
        self.assertFalse(module_enabled(meta, "relation_map"))


if __name__ == "__main__":
    unittest.main()
