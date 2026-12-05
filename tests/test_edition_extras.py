from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import edition_extras as ex  # noqa: E402
from lib import enrich_footnotes as ef  # noqa: E402
from lib.output_paths import book_output_root  # noqa: E402
from lib.workbench_state import book_by_id  # noqa: E402

SCENE = "Los stand am Tor.\n\nEr sah drei Werst weit zur Insel.\n\nNoch eine Werst bis Moskau."


def para(n: int, length: int = 420) -> str:
    base = f"Absatz {n} erzählt von der Zeit und ihren Dingen. "
    return (base * (length // len(base) + 1))[: length - 1] + "."


GOOD = [para(1, 400), para(2, 400), para(3, 400)]


class FakeClient:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.last_usage = {"prompt_tokens": 100, "completion_tokens": 50}

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return self.replies.pop(0)


def reply(paragraphs: list[str]) -> str:
    return json.dumps({"paragraphs": paragraphs}, ensure_ascii=False)


class ExtrasTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        book_root = self.root / "books" / "sample"
        book_root.mkdir(parents=True)
        (book_root / "book.yaml").write_text(yaml.safe_dump({
            "id": "sample", "title": "Sample", "author": "A", "source_path": "source/s.rtf",
            "source_lang": "ru", "target_lang": "de", "style_mode": "stil",
        }), encoding="utf-8")
        (book_root / "names.yaml").write_text("entries: []\n", encoding="utf-8")
        for chapter in ("001", "002"):
            scene_dir = book_root / "work" / "scenes" / "de" / "stil" / chapter
            scene_dir.mkdir(parents=True)
            (scene_dir / "scene-01.md").write_text(SCENE, encoding="utf-8")
        (self.root / "config").mkdir(exist_ok=True)
        self.book = book_by_id("sample", self.root)
        self.out = book_output_root(self.root, self.book)

    def chapters(self, ids=("001", "002")):
        return [
            SimpleNamespace(chapter_id=cid, scenes=[SimpleNamespace(number=1, text=SCENE)]) for cid in ids
        ]

    def write_page(self, chapter: str, status: str = "approved", paragraphs=None, sha=None, **kw) -> None:
        scenes = ef.read_scenes(self.out, "stil", chapter)
        page = ex.ContextPage(
            chapter=chapter, style="stil", text_sha256=sha or ef._scenes_digest(scenes), source="manual",
            paragraphs=paragraphs or list(GOOD), status=status, **kw,
        )
        ex.save_context(ex.context_path(self.out, "stil", chapter), page)

    def write_mottos(self, items) -> None:
        ex.mottos_path(self.out).write_text(yaml.safe_dump({"mottos": items}, allow_unicode=True), encoding="utf-8")


def motto(**over) -> dict:
    base = {"chapter": "001", "text": "Die Welt ist alles, was der Fall ist.", "source": "Wittgenstein", "year": 1921,
            "public_domain": "Autor † 1951, Werk gemeinfrei"}
    base.update(over)
    return base


class ValidatorTests(unittest.TestCase):
    def test_gueltig(self) -> None:
        self.assertEqual(ex.validate_context(GOOD), [])

    def test_anzahl_laenge_und_umbruch(self) -> None:
        self.assertIn("genau 3", ex.validate_context(GOOD[:2])[0])
        self.assertTrue(any("Zu kurz" in e for e in ex.validate_context([para(1, 200)] * 3)))
        self.assertTrue(any("Zu lang" in e for e in ex.validate_context([para(1, 600)] * 3)))
        self.assertTrue(any("zu kurz" in e for e in ex.validate_context([para(1, 100), para(2, 700), para(3, 500)])))
        self.assertTrue(any("Zeilenumbruch" in e for e in ex.validate_context(["a\nb" + "x" * 400, GOOD[1], GOOD[2]])))

    def test_grenzen_inklusive(self) -> None:
        self.assertEqual(ex.validate_context([para(1, 367), para(2, 367), para(3, 366)]), [])  # 1100
        self.assertEqual(ex.validate_context([para(1, 484), para(2, 483), para(3, 483)]), [])  # 1450
        self.assertTrue(ex.validate_context([para(1, 484), para(2, 483), para(3, 484)]))  # 1451


class LlmTests(ExtrasTestCase):
    def test_erster_versuch_gueltig(self) -> None:
        client = FakeClient(reply(GOOD))
        page = ex.build_llm_context(chapter_id="001", style="stil", chapter_text="Text", text_sha="x",
                                    model=None, client=client)
        self.assertEqual(page.status, "proposed")
        self.assertEqual(page.model, ex.CONTEXT_MODEL)
        self.assertEqual(page.warnings, [])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(page.usage["prompt_tokens"], 100)

    def test_retry_mit_fehlern(self) -> None:
        client = FakeClient(reply([para(1, 100)] * 3), reply(GOOD))
        page = ex.build_llm_context(chapter_id="001", style="stil", chapter_text="Text", text_sha="x",
                                    model="m", client=client)
        self.assertEqual(len(client.calls), 2)
        self.assertIn("Zu kurz", client.calls[1]["user"])
        self.assertEqual(page.paragraphs, GOOD)
        self.assertEqual(page.usage["prompt_tokens"], 200)

    def test_bleibender_verstoss_wird_mit_warnung_gespeichert(self) -> None:
        bad = [para(1, 600)] * 3
        client = FakeClient(reply(bad), reply(bad), reply(bad))
        page = ex.build_llm_context(chapter_id="001", style="stil", chapter_text="T", text_sha="x",
                                    model="m", client=client)
        self.assertTrue(page.warnings)
        with self.assertRaises(ex.ExtrasError):
            ex.set_context_status(page, "approved")

    def test_kein_json_zweimal_ist_fehler(self) -> None:
        client = FakeClient("kein json", "auch nicht", "wieder nicht")
        with self.assertRaises(ef.EnrichError):
            ex.build_llm_context(chapter_id="001", style="stil", chapter_text="T", text_sha="x",
                                 model="m", client=client)


def distinct(n: int) -> list[str]:
    """Drei Absaetze ohne gemeinsame Satzanfaenge oder Wortfolgen mit anderen Seiten."""
    names = ["Alpha", "Bravo", "Charlie", "Delta"]
    word = names[n % len(names)]
    return [
        (f"{word} Eins steht im Jahr {1600 + n} und erklärt etwas völlig Eigenes über Ort{n}. " * 6)[:399] + ".",
        (f"Zweitens zeigt {word} Zwei eine Einzelheit{n} mit ganz anderen Worten und Dingen{n}. " * 6)[:399] + ".",
        (f"Schließlich bleibt {word} Drei als Frage{n} an die Gegenwart und ihre Gewohnheiten{n}. " * 6)[:399] + ".",
    ]


class RepetitionTests(ExtrasTestCase):
    def test_aehnlichkeit_findet_gleiche_satzanfaenge_und_wortfolgen(self) -> None:
        a = ["Das Kapitel spielt in einer Zeit des Umbruchs und der Not. Noch ein Satz folgt hier.", "x" * 5, "y" * 5]
        b = ["Das Kapitel spielt im Land der Ferne und der Ruhe. Andere Worte folgen hier.", "z" * 5, "w" * 5]
        findings = ex.context_similarity(a, {"002": b})
        self.assertTrue(any("Das Kapitel spielt" in f and "002" in f for f in findings))
        self.assertEqual(ex.context_similarity(distinct(1), {"002": distinct(2)}), [])
        same = ex.context_similarity(GOOD, {"002": GOOD})
        self.assertTrue(any("gleiche Wortfolgen" in f for f in same))
        self.assertEqual(ex.context_similarity(GOOD, {}), [])

    def test_gedaechtnis_nur_fruehere_kapitel(self) -> None:
        def page(chapter: str, topic: str = "") -> ex.ContextPage:
            return ex.ContextPage(chapter=chapter, style="stil", text_sha256="x", source="manual",
                                  paragraphs=distinct(int(chapter)), topic=topic)

        others = {"001": page("001", "Brotpreise 1682"), "003": page("003"), "002": page("002")}
        covered, openers = ex.memory_for("003", others)
        self.assertEqual(len(covered), 2)  # 001 und 002, nicht 003 selbst und keine spaeteren
        self.assertEqual(covered[0], "Kapitel 001: Brotpreise 1682")  # gespeichertes Kurzthema
        self.assertTrue(covered[1].startswith("Kapitel 002: "))  # sonst aus den Absaetzen abgeleitet
        self.assertEqual(ex.memory_for("001", others)[0], [])
        self.assertTrue(openers)

    def test_prompt_enthaelt_gedaechtnis_und_satzanfaenge(self) -> None:
        client = FakeClient(reply(distinct(1)))
        ex.build_llm_context(
            chapter_id="002", style="stil", chapter_text="T", text_sha="x", model="m", client=client,
            covered=["Kapitel 001: Brotpreise 1682"], used_openers=["Das Kapitel spielt"],
        )
        prompt = client.calls[0]["user"]
        self.assertIn("Schon behandelt", prompt)
        self.assertIn("Kapitel 001: Brotpreise 1682", prompt)
        self.assertIn("„Das Kapitel spielt …“", prompt)

    def test_aehnlichkeit_loest_retry_aus_und_wird_nicht_als_fehler_gespeichert(self) -> None:
        client = FakeClient(reply(GOOD), reply(distinct(3)))
        page = ex.build_llm_context(
            chapter_id="002", style="stil", chapter_text="T", text_sha="x", model="m", client=client,
            others={"001": GOOD},
        )
        self.assertEqual(len(client.calls), 2)
        self.assertIn("gleiche Wortfolgen", client.calls[1]["user"])
        self.assertEqual(page.paragraphs, distinct(3))
        self.assertEqual(page.warnings, [])

    def test_verbleibende_aehnlichkeit_sperrt_die_freigabe_nicht(self) -> None:
        client = FakeClient(reply(GOOD), reply(GOOD), reply(GOOD))
        page = ex.build_llm_context(
            chapter_id="002", style="stil", chapter_text="T", text_sha="x", model="m", client=client,
            others={"001": GOOD},
        )
        self.assertEqual(page.warnings, [])
        ex.set_context_status(page, "approved")

    def test_topic_wird_gelesen_und_gespeichert(self) -> None:
        raw = json.dumps({"paragraphs": GOOD, "topic": "Brotpreise 1682"}, ensure_ascii=False)
        page = ex.build_llm_context(chapter_id="001", style="stil", chapter_text="T", text_sha="x", model="m",
                                    client=FakeClient(raw))
        self.assertEqual(page.topic, "Brotpreise 1682")
        self.assertEqual(ex.ContextPage.from_dict(page.to_dict()).topic, "Brotpreise 1682")
        self.assertEqual(ex.ContextPage.from_dict({"chapter": "1"}).topic, "")  # alte Dateien ohne Feld

    def test_enrich_context_gibt_fruehere_seiten_ins_gedaechtnis(self) -> None:
        ex.save_context(ex.context_path(self.out, "stil", "001"), ex.ContextPage(
            chapter="001", style="stil", text_sha256="x", source="manual", paragraphs=distinct(1), topic="Brotpreise 1682",
            status="approved", edited=True,
        ))
        client = FakeClient(reply(distinct(2)))
        ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["002"], client=client)
        self.assertIn("Kapitel 001: Brotpreise 1682", client.calls[0]["user"])

    def test_uebersicht_und_ansicht_zeigen_aehnlichkeit(self) -> None:
        for chapter in ("001", "002"):
            ex.save_context(ex.context_path(self.out, "stil", chapter), ex.ContextPage(
                chapter=chapter, style="stil", text_sha256="x", source="manual", paragraphs=GOOD,
            ))
        rows = {r["chapter"]: r for r in ex.context_overview(self.out, "stil") if r.get("has_file")}
        self.assertTrue(rows["001"]["similar"])
        self.assertTrue(ex.context_view(self.out, "stil", "002")["similar"])


class EnrichContextTests(ExtrasTestCase):
    def test_dry_run_ruft_nichts_auf_und_schaetzt(self) -> None:
        client = FakeClient()
        result = ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001", "002"],
                                   dry_run=True, client=client)
        self.assertEqual(client.calls, [])
        self.assertEqual(result["estimate"]["calls"], 2)
        self.assertEqual(result["written"], 0)
        self.assertFalse(ex.context_path(self.out, "stil", "001").exists())

    def test_schreibt_cache_und_schuetzt(self) -> None:
        client = FakeClient(reply(GOOD))
        result = ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001"], client=client)
        self.assertEqual(result["written"], 1)
        page = ex.load_context(ex.context_path(self.out, "stil", "001"))
        self.assertEqual(page.status, "proposed")
        again = ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001"], client=client)
        self.assertEqual(again["chapters"][0]["action"], "cache")
        # freigegeben: auch overwrite ersetzt nicht
        ex.set_context_status(page, "approved")
        ex.save_context(ex.context_path(self.out, "stil", "001"), page)
        prot = ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001"],
                                 overwrite=True, client=client)
        self.assertEqual(prot["chapters"][0]["action"], "geschuetzt")
        self.assertEqual(len(client.calls), 1)

    def test_context_all_liefert_vorhandene_seiten(self) -> None:
        self.write_page("001", status="proposed")
        data = ex.context_all(self.out, "stil")
        self.assertEqual([p["chapter"] for p in data["pages"]], ["001"])
        self.assertTrue(data["pages"][0]["revision"])

    def test_overwrite_ersetzt_unfreigegebene(self) -> None:
        self.write_page("001", status="proposed")
        client = FakeClient(reply([para(7, 400), para(8, 400), para(9, 400)]))
        ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001"],
                          overwrite=True, client=client)
        page = ex.load_context(ex.context_path(self.out, "stil", "001"))
        self.assertTrue(page.paragraphs[0].startswith("Absatz 7"))

    def test_kapitel_ohne_text(self) -> None:
        result = ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["099"], dry_run=True)
        self.assertEqual(result["chapters"][0]["action"], "ohne-text")

    def test_unlesbare_datei_ist_fehler(self) -> None:
        path = ex.context_path(self.out, "stil", "001")
        path.parent.mkdir(parents=True)
        path.write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(ex.ExtrasError):
            ex.enrich_context(repo_root=self.root, book=self.book, style="stil", chapters=["001"], dry_run=True)


class MottoTests(ExtrasTestCase):
    def test_gueltiger_eintrag(self) -> None:
        self.write_mottos([motto()])
        loaded = ex.load_mottos(self.out)
        self.assertEqual(loaded.warnings, [])
        self.assertEqual(loaded.entries["001"]["year"], 1921)

    def test_unvollstaendige_eintraege_werden_nicht_gedruckt(self) -> None:
        self.write_mottos([
            motto(public_domain=""), motto(chapter="002", source=""), motto(chapter="003", year="gestern"),
            motto(chapter="004", text="x" * 301), motto(chapter="../1"),
        ])
        loaded = ex.load_mottos(self.out)
        self.assertEqual(loaded.entries, {})
        self.assertEqual(len(loaded.warnings), 5)
        self.assertIn("Gemeinfreiheit", loaded.warnings[0])

    def test_doppelt_und_kaputte_datei(self) -> None:
        self.write_mottos([motto(), motto(text="anderes")])
        loaded = ex.load_mottos(self.out)
        self.assertEqual(loaded.entries["001"]["text"], "Die Welt ist alles, was der Fall ist.")
        self.assertIn("übersprungen", loaded.warnings[0])
        ex.mottos_path(self.out).write_text("mottos: [\n", encoding="utf-8")
        self.assertIn("unlesbar", ex.load_mottos(self.out).warnings[0])
        ex.mottos_path(self.out).write_text("foo: 1\n", encoding="utf-8")
        self.assertIn("Liste", ex.load_mottos(self.out).warnings[0])

    def test_fehlende_datei_ist_leer(self) -> None:
        loaded = ex.load_mottos(self.out)
        self.assertEqual((loaded.entries, loaded.warnings), ({}, []))

    def test_speichern_prueft_alles(self) -> None:
        ex.save_mottos(self.out, [motto(), motto(chapter="002")])
        self.assertEqual(sorted(ex.load_mottos(self.out).entries), ["001", "002"])
        with self.assertRaises(ex.ExtrasError):
            ex.save_mottos(self.out, [motto(public_domain="")])
        with self.assertRaises(ex.ExtrasError):
            ex.save_mottos(self.out, [motto(), motto()])
        self.assertEqual(sorted(ex.load_mottos(self.out).entries), ["001", "002"])  # unveraendert

    def test_kaputte_datei_wird_beim_speichern_nicht_ueberschrieben(self) -> None:
        from lib import edition_review as review

        path = ex.mottos_path(self.out)
        broken = "mottos: [\n  - chapter: '001'\n"
        path.write_text(broken, encoding="utf-8")
        view = ex.mottos_view(self.out)
        with self.assertRaises(review.ReviewError):
            ex.update_mottos(self.out, revision=view["revision"], entries=[motto()])
        self.assertEqual(path.read_text(encoding="utf-8"), broken)
        path.write_text("foo: 1\n", encoding="utf-8")
        with self.assertRaises(review.ReviewError):
            ex.update_mottos(self.out, revision=ex.mottos_view(self.out)["revision"], entries=[motto()])

    def test_speichern_legt_eine_sicherung_der_alten_datei_an(self) -> None:
        self.write_mottos([{**motto(), "notiz": "von Hand"}])
        ex.save_mottos(self.out, [motto(chapter="002")])
        backup = ex.mottos_path(self.out).with_name(ex.mottos_path(self.out).name + ".bak")
        self.assertIn("von Hand", backup.read_text(encoding="utf-8"))


def typical(**over) -> dict:
    base = {"chapter": "001", "text": "Wer im Winter kein Holz hat, hat im Sommer keine Ruhe.",
            "source": "Stimme eines Bauern, um 1690", "kind": "typical", "status": "proposed"}
    base.update(over)
    return base


def motto_reply(text="Der Winter frisst, wer kein Holz hat.", source="Stimme eines Bauern, um 1690") -> str:
    return json.dumps({"text": text, "source": source}, ensure_ascii=False)


class TypicalMottoTests(ExtrasTestCase):
    def test_zeittypisch_braucht_keinen_beleg_aber_text_und_zuschreibung(self) -> None:
        entry, errors = ex.validate_motto(typical())
        self.assertEqual(errors, [])
        self.assertEqual(entry["kind"], "typical")
        _, errors = ex.validate_motto(typical(source=""))
        self.assertTrue(errors)
        _, errors = ex.validate_motto(typical(text="Привет"))
        self.assertTrue(any("Kyrillisch" in e for e in errors))
        _, errors = ex.validate_motto(typical(status="egal"))
        self.assertTrue(errors)

    def test_nur_freigegebene_zeittypische_werden_gedruckt_und_gekennzeichnet(self) -> None:
        self.write_mottos([
            typical(chapter="001", status="approved"), typical(chapter="002"),
            motto(chapter="003"),
        ])
        loaded = ex.load_mottos(self.out)
        self.assertEqual(sorted(loaded.entries), ["001", "003"])
        self.assertEqual(sorted(loaded.pending), ["002"])
        self.assertEqual(loaded.warnings, [])
        plan = ex.build_extras_plan(self.out, "stil", self.chapters(), context=False, epigraph=True)
        text, source = plan.motto_plain("001")
        self.assertIn("nicht als Quelle belegt", source)
        self.assertIsNone(plan.motto_plain("002"))

    def test_belegtes_zitat_bleibt_unveraendert_gedruckt(self) -> None:
        self.write_mottos([motto()])
        plan = ex.build_extras_plan(self.out, "stil", self.chapters(), context=False, epigraph=True)
        self.assertEqual(plan.motto_plain("001")[1], "— Wittgenstein, 1921")

    def test_dry_run_ruft_nichts_auf_und_schaetzt(self) -> None:
        client = FakeClient()
        result = ex.enrich_mottos(repo_root=self.root, book=self.book, style="stil", chapters=["001", "002"],
                                  dry_run=True, client=client)
        self.assertEqual(client.calls, [])
        self.assertEqual(result["estimate"]["calls"], 2)
        self.assertFalse(ex.mottos_path(self.out).exists())

    def test_erzeugt_vorschlag_und_laesst_fremde_eintraege_unberuehrt(self) -> None:
        self.write_mottos([motto(chapter="002"), {"chapter": "009", "text": "unvollstaendig"}])
        client = FakeClient(motto_reply())
        result = ex.enrich_mottos(repo_root=self.root, book=self.book, style="stil", chapters=["001", "002"], client=client)
        self.assertEqual(result["written"], 1)
        self.assertEqual(len(client.calls), 1)
        items = yaml.safe_load(ex.mottos_path(self.out).read_text(encoding="utf-8"))["mottos"]
        self.assertEqual([i["chapter"] for i in items], ["002", "009", "001"])
        self.assertEqual(items[1], {"chapter": "009", "text": "unvollstaendig"})
        new = items[2]
        self.assertEqual((new["kind"], new["status"]), ("typical", "proposed"))
        self.assertIn("model", new)

    def test_overwrite_ersetzt_nur_offene_zeittypische(self) -> None:
        self.write_mottos([typical(chapter="001"), typical(chapter="002", status="approved")])
        client = FakeClient(motto_reply("Neuer Satz ueber die Zeit."))
        result = ex.enrich_mottos(repo_root=self.root, book=self.book, style="stil", chapters=["001", "002"],
                                  overwrite=True, client=client)
        actions = {r["chapter"]: r["action"] for r in result["chapters"]}
        self.assertEqual(actions, {"001": "openrouter", "002": "geschuetzt"})
        items = yaml.safe_load(ex.mottos_path(self.out).read_text(encoding="utf-8"))["mottos"]
        self.assertEqual(items[0]["text"], "Neuer Satz ueber die Zeit.")

    def test_ohne_overwrite_bleibt_vorhandenes(self) -> None:
        self.write_mottos([typical(chapter="001")])
        client = FakeClient()
        result = ex.enrich_mottos(repo_root=self.root, book=self.book, style="stil", chapters=["001"], client=client)
        self.assertEqual(result["chapters"][0]["action"], "cache")
        self.assertEqual(client.calls, [])

    def test_retry_bei_ungueltiger_antwort(self) -> None:
        client = FakeClient(motto_reply(text="Привет"), motto_reply())
        entry = ex.build_llm_motto(chapter_id="001", chapter_text="x", model=None, client=client)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(entry["status"], "proposed")
        with self.assertRaises(ex.EnrichError):
            ex.build_llm_motto(chapter_id="001", chapter_text="x", model=None,
                               client=FakeClient(motto_reply(text=""), motto_reply(text="")))


class PlanTests(ExtrasTestCase):
    def plan(self, **kw):
        opts = {"context": True, "epigraph": True}
        opts.update(kw)
        return ex.build_extras_plan(self.out, "stil", self.chapters(), **opts)

    def test_nur_freigegebene_seiten(self) -> None:
        self.write_page("001", status="approved")
        self.write_page("002", status="proposed")
        plan = self.plan()
        self.assertEqual(list(plan.context), ["001"])
        self.assertTrue(plan)
        self.assertEqual(plan.summary()["context_pages"], 1)

    def test_leer_ohne_daten_und_module_aus(self) -> None:
        self.write_page("001")
        self.write_mottos([motto()])
        self.assertFalse(self.plan(context=False, epigraph=False))
        self.assertTrue(self.plan(epigraph=False, context=True))
        plan = self.plan(context=False, epigraph=True)
        self.assertEqual((list(plan.context), list(plan.mottos)), ([], ["001"]))

    def test_veraltet_warnt_aber_bleibt(self) -> None:
        self.write_page("001", sha="alt")
        plan = self.plan()
        self.assertIn("001", plan.context)
        self.assertEqual(plan.stale_chapters, ["001"])
        self.assertTrue(plan.warnings)

    def test_freigegebene_ungueltige_seite_wird_nicht_gedruckt(self) -> None:
        self.write_page("001", paragraphs=[para(1, 100)] * 3)
        plan = self.plan()
        self.assertEqual(plan.context, {})
        self.assertIn("ungültig", plan.warnings[0])

    def test_unlesbare_datei_warnt_statt_abzubrechen(self) -> None:
        path = ex.context_path(self.out, "stil", "001")
        path.parent.mkdir(parents=True)
        path.write_text("{kaputt", encoding="utf-8")
        plan = self.plan()
        self.assertIn("Keine Kontextseite", plan.warnings[0])

    def test_zitat_fuer_kapitel_ausserhalb_des_exports_entfaellt(self) -> None:
        self.write_mottos([motto(chapter="009")])
        self.assertEqual(self.plan().mottos, {})

    def test_render_markdown_html_plain(self) -> None:
        self.write_page("001")
        self.write_mottos([motto(text="Zitat mit *Stern* & <b>")])
        plan = self.plan()
        md = "\n".join(plan.markdown("001"))
        self.assertIn("::: {.epigraph}", md)
        self.assertIn("{.epigraph-source}", md)
        self.assertIn("\\*Stern\\*", md)
        self.assertNotIn("context-title", md)  # Kontextseite steht am Kapitelende, nicht beim Zitat
        ctx = "\n".join(plan.context_markdown("001"))
        self.assertIn("[Im Spiegel der Zeit]{.context-title}", ctx)
        self.assertIn("**Zeitfenster.**", ctx)
        self.assertEqual(plan.markdown("002"), [])
        self.assertEqual(plan.context_markdown("002"), [])
        out = "\n".join(plan.html("001"))
        self.assertNotIn("context-page", out)
        self.assertIn('<aside class="context-page">', "\n".join(plan.context_html("001")))
        self.assertEqual(plan.context_html("002"), [])
        self.assertIn("&lt;b&gt;", out)
        self.assertNotIn("<b>", out)
        self.assertIn("— Wittgenstein, 1921", out)
        self.assertEqual(plan.motto_plain("001")[1], "— Wittgenstein, 1921")
        self.assertEqual(plan.context_plain("001")[1][0], "Genauer hingeschaut")
        self.assertIsNone(plan.context_plain("002"))
        self.assertTrue(plan.has_opener("001"))
        self.assertFalse(plan.has_opener("002"))


class StatusTests(ExtrasTestCase):
    def test_freigabe_nur_wenn_gueltig(self) -> None:
        page = ex.ContextPage(chapter="001", style="stil", text_sha256="x", source="manual", paragraphs=GOOD)
        ex.set_context_status(page, "approved")
        self.assertEqual(page.status, "approved")
        ex.set_context_status(page, "rejected")
        page.paragraphs = [para(1, 100)] * 3
        with self.assertRaises(ex.ExtrasError):
            ex.set_context_status(page, "approved")
        with self.assertRaises(ex.ExtrasError):
            ex.set_context_status(page, "egal")

    def test_check(self) -> None:
        self.write_page("001", sha="alt")
        self.write_page("002", paragraphs=[para(1, 100)] * 3, status="proposed")
        problems = ex.check_extras(self.out, "stil", ["001", "002"])
        self.assertEqual(len(problems), 2)


if __name__ == "__main__":
    unittest.main()
