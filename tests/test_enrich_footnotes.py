from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import enrich_footnotes as ef  # noqa: E402

SCENE1 = (
    "Los stand am Tor.\n\n"
    "Er sah drei Werst weit zur Petrowski-Insel und sagte: Pas mal!\n\n"
    "Gussew kam mit einer Papyrossa im Mund."
)
SCENE2 = "Die Rotarmisten zogen weiter.\n\nNoch eine Werst bis Moskau."
SCENES = {1: ef.scene_paragraphs(SCENE1), 2: ef.scene_paragraphs(SCENE2)}


def item(scene=1, paragraph=2, phrase="Werst", note="Russisches Wegemaß, etwa 1,07 km.", type_="unit"):
    return {"scene": scene, "paragraph": paragraph, "phrase": phrase, "note": note, "type": type_}


class FakeClient:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[str] = []
        self.last_usage = {"total_tokens": 7, "cost": 0.001}

    def chat(self, system, user, temperature=0.4, max_tokens=4000, model=None):  # noqa: ANN001
        self.calls.append(user)
        return self.replies.pop(0)


class ParagraphTests(unittest.TestCase):
    def test_absaetze_an_leerzeilen(self) -> None:
        self.assertEqual(len(SCENES[1]), 3)
        self.assertEqual(SCENES[1][0], "Los stand am Tor.")

    def test_leere_und_whitespace_absaetze_zaehlen_nicht(self) -> None:
        self.assertEqual(ef.scene_paragraphs("A\n\n \n\n\nB\n"), ["A", "B"])


class CapTests(unittest.TestCase):
    def test_obergrenze_je_stufe(self) -> None:
        self.assertEqual(ef.note_cap(3000, "light"), 3)
        self.assertEqual(ef.note_cap(3000, "medium"), 9)
        self.assertEqual(ef.note_cap(3000, "dense"), 18)

    def test_mindestens_eine_note(self) -> None:
        self.assertEqual(ef.note_cap(100, "light"), 1)

    def test_unbekannte_stufe(self) -> None:
        with self.assertRaises(ef.EnrichError):
            ef.note_cap(1000, "extrem")


class ValidatorTests(unittest.TestCase):
    def check(self, items, cap=10):
        return ef.validate_footnotes(items, SCENES, cap=cap)

    def test_gueltige_note(self) -> None:
        valid, errors = self.check([item()])
        self.assertEqual(errors, [])
        self.assertEqual(valid[0]["phrase"], "Werst")

    def test_phrase_muss_genau_einmal_im_absatz_stehen(self) -> None:
        _, errors = self.check([item(paragraph=1)])
        self.assertTrue(any("nicht im Absatz" in e for e in errors))
        scenes = {1: ["Eine Werst und noch eine Werst."]}
        valid, errors = ef.validate_footnotes([item(paragraph=1)], scenes, cap=5)
        self.assertEqual(valid, [])
        self.assertTrue(any("mehrfach" in e for e in errors))

    def test_wortlimit(self) -> None:
        long_note = " ".join(["wort"] * 41)
        valid, errors = self.check([item(note=long_note)])
        self.assertEqual(valid, [])
        self.assertTrue(any("40 Wörter" in e for e in errors))
        valid, _ = self.check([item(note=" ".join(["wort"] * 40))])
        self.assertEqual(len(valid), 1)

    def test_typ_muss_gesetzt_und_gueltig_sein(self) -> None:
        for bad in ("", "magie", None):
            valid, errors = self.check([item(type_=bad)])
            self.assertEqual(valid, [], bad)
            self.assertTrue(any("Typ" in e for e in errors))

    def test_leere_note_ungueltig(self) -> None:
        valid, errors = self.check([item(note="  ")])
        self.assertEqual(valid, [])
        self.assertTrue(errors)

    def test_unbekannte_szene_oder_absatz(self) -> None:
        valid, errors = self.check([item(scene=9), item(paragraph=99)])
        self.assertEqual(valid, [])
        self.assertEqual(len(errors), 2)

    def test_kein_begriff_doppelt(self) -> None:
        valid, errors = self.check([item(), item(scene=2, paragraph=2, phrase="Werst", note="Nochmal.")])
        self.assertEqual(len(valid), 1)
        self.assertTrue(any("doppelt" in e for e in errors))

    def test_ueberlappende_phrasen_im_selben_absatz(self) -> None:
        valid, errors = self.check([item(phrase="Petrowski-Insel", note="Insel der Newa.", type_="history"),
                                    item(phrase="Insel", note="Ein Eiland.", type_="culture")])
        self.assertEqual([v["phrase"] for v in valid], ["Petrowski-Insel"])
        self.assertTrue(any("überlappt" in e for e in errors))

    def test_obergrenze_behaelt_die_ersten(self) -> None:
        items = [item(), item(paragraph=3, phrase="Papyrossa", note="Russische Zigarette mit Pappmundstück.", type_="culture")]
        valid, errors = self.check(items, cap=1)
        self.assertEqual([v["phrase"] for v in valid], ["Werst"])
        self.assertTrue(any("Obergrenze" in e for e in errors))

    def test_sortierung_nach_stelle_und_ids(self) -> None:
        items = [item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture"), item()]
        valid, _ = self.check(items)
        self.assertEqual([v["paragraph"] for v in valid], [2, 3])


class LlmTests(unittest.TestCase):
    def build(self, client, **kw):
        return ef.build_llm_footnotes(
            chapter_id="003", style="stil", scenes=SCENES, text_sha="abc", model="m", intensity="medium",
            client=client, known_terms=kw.get("known_terms", []), **{k: v for k, v in kw.items() if k != "known_terms"},
        )

    def test_antwort_wird_geparst_validiert_und_nummeriert(self) -> None:
        reply = json.dumps({"footnotes": [item(), item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture")]})
        client = FakeClient(["```json\n" + reply + "\n```"])
        result = self.build(client)
        self.assertEqual([f["id"] for f in result.footnotes], ["fn_003_01", "fn_003_02"])
        self.assertTrue(all(f["status"] == "proposed" for f in result.footnotes))
        self.assertEqual(result.source, "openrouter")
        self.assertEqual(result.usage["total_tokens"], 7)
        self.assertIn("[S1 A2]", client.calls[0])
        self.assertIn("40 Wörter", client.calls[0])

    def test_prompt_nennt_bereits_erklaerte_begriffe_und_nur_dieses_kapitel(self) -> None:
        client = FakeClient([json.dumps({"footnotes": []})])
        self.build(client, known_terms=["Archibald", "Mennige"])
        self.assertIn("Mennige", client.calls[0])
        self.assertIn("bereits erklärt", client.calls[0])

    def test_retry_mit_fehlermeldung_und_zusammenfuehrung(self) -> None:
        first = json.dumps({"footnotes": [item(), item(paragraph=1, phrase="Moskau", note="Hauptstadt.", type_="culture")]})
        fixed = json.dumps({"footnotes": [item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture")]})
        client = FakeClient([first, fixed])
        result = self.build(client)
        self.assertEqual(len(client.calls), 2)
        self.assertIn("nicht im Absatz", client.calls[1])
        self.assertEqual([f["phrase"] for f in result.footnotes], ["Werst", "Papyrossa"])

    def test_bleibende_fehler_nach_retry_werden_gemeldet(self) -> None:
        bad = json.dumps({"footnotes": [item(paragraph=1)]})
        result = self.build(FakeClient([bad, bad]))
        self.assertEqual(result.footnotes, [])
        self.assertTrue(result.warnings)

    def test_ungueltiges_json_wird_wiederholt_dann_fehler(self) -> None:
        with self.assertRaises(ef.EnrichError):
            self.build(FakeClient(["kein json", "wieder kein json"]))

    def test_obergrenze_aus_wortzahl(self) -> None:
        many = [item(), item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture")]
        result = ef.build_llm_footnotes(
            chapter_id="003", style="s", scenes=SCENES, text_sha="x", model="m", intensity="light",
            client=FakeClient([json.dumps({"footnotes": many})]), known_terms=[],
        )
        self.assertEqual(len(result.footnotes), 1)  # kurzes Kapitel: light = 1


class CandidateTests(unittest.TestCase):
    BIBLE = {"terms": [
        {"term": "Werst", "kind": "unit", "first_chapter": "003", "first_paragraph": 2},
        {"term": "Mennige", "kind": "other", "first_chapter": "001", "first_paragraph": 1},
    ]}

    def test_kandidaten_ohne_api_aus_bible_nur_dieses_kapitel(self) -> None:
        result = ef.build_candidates(chapter_id="003", style="s", scenes=SCENES, text_sha="x", bible=self.BIBLE)
        self.assertEqual([(f["phrase"], f["note"], f["status"]) for f in result.footnotes], [("Werst", "", "proposed")])
        self.assertEqual(result.source, "heuristic")
        self.assertEqual(result.footnotes[0]["type"], "unit")

    def test_kandidat_ohne_note_kann_nicht_freigegeben_werden(self) -> None:
        result = ef.build_candidates(chapter_id="003", style="s", scenes=SCENES, text_sha="x", bible=self.BIBLE)
        with self.assertRaises(ef.EnrichError):
            ef.set_footnote_status(result, [result.footnotes[0]["id"]], "approved")


class StatusTests(unittest.TestCase):
    def make(self) -> "ef.EnrichmentFile":
        valid, _ = ef.validate_footnotes([item(), item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture")], SCENES, cap=9)
        return ef.EnrichmentFile(chapter="003", style="s", text_sha256="x", source="openrouter", footnotes=ef.number_footnotes("003", valid))

    def test_freigeben_und_ablehnen(self) -> None:
        enr = self.make()
        self.assertEqual(ef.set_footnote_status(enr, ["fn_003_01"], "approved"), ["fn_003_01"])
        self.assertEqual(enr.footnotes[0]["status"], "approved")
        ef.set_footnote_status(enr, None, "rejected", all_proposed=True)
        self.assertEqual([f["status"] for f in enr.footnotes], ["approved", "rejected"])

    def test_unbekannte_id(self) -> None:
        with self.assertRaises(ef.EnrichError):
            ef.set_footnote_status(self.make(), ["fn_999"], "approved")

    def test_status_bleibt_bei_neuer_erzeugung_erhalten(self) -> None:
        old = self.make()
        ef.set_footnote_status(old, ["fn_003_01"], "approved")
        new = self.make()
        ef.carry_over_status(new, old)
        self.assertEqual(new.footnotes[0]["status"], "approved")
        self.assertEqual(new.footnotes[1]["status"], "proposed")

    def test_geaenderte_note_setzt_freigabe_zurueck(self) -> None:
        old = self.make()
        ef.set_footnote_status(old, ["fn_003_01"], "approved")
        new = self.make()
        new.footnotes[0]["note"] = "Anderer Text."
        ef.carry_over_status(new, old)
        self.assertEqual(new.footnotes[0]["status"], "proposed")

    def test_roundtrip(self) -> None:
        enr = self.make()
        again = ef.EnrichmentFile.from_dict(json.loads(json.dumps(enr.to_dict())))
        self.assertEqual(again.to_dict(), enr.to_dict())


def chapter(cid: str, *scenes: str):
    return types.SimpleNamespace(
        chapter_id=cid,
        scenes=[types.SimpleNamespace(number=i, text=text) for i, text in enumerate(scenes, start=1)],
    )


class PlanTests(unittest.TestCase):
    def write(self, root: Path, cid: str, footnotes: list[dict], style="s") -> None:
        folder = root / "enrichment" / style
        folder.mkdir(parents=True, exist_ok=True)
        enr = ef.EnrichmentFile(chapter=cid, style=style, text_sha256="x", source="openrouter", footnotes=footnotes)
        (folder / f"{cid}.json").write_text(json.dumps(enr.to_dict()), encoding="utf-8")

    def notes(self) -> list[dict]:
        valid, _ = ef.validate_footnotes(
            [item(), item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture")], SCENES, cap=9
        )
        numbered = ef.number_footnotes("003", valid)
        numbered[0]["status"] = "approved"
        return numbered  # zweite bleibt proposed

    def test_nur_freigegebene_werden_eingehaengt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        self.assertEqual(len(plan.applied), 1)
        self.assertEqual(plan.applied[0]["number"], 1)
        text = plan.apply_markdown("003", 1, SCENE1)
        self.assertIn("drei Werst[^fn_003_01] weit", text)
        self.assertNotIn("Papyrossa[^", text)

    def test_ohne_datei_nichts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = ef.build_footnote_plan(Path(tmp), "s", [chapter("003", SCENE1)])
        self.assertEqual(plan.applied, [])
        self.assertEqual(plan.apply_markdown("003", 1, SCENE1), SCENE1)

    def test_definitionen_am_kapitelende(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        self.assertEqual(plan.definitions_markdown("003"), ["[^fn_003_01]: Russisches Wegemaß, etwa 1,07 km.", ""])
        self.assertEqual(plan.definitions_markdown("004"), [])

    def test_stale_phrase_wird_uebersprungen_und_gewarnt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            changed = SCENE1.replace("drei Werst weit", "drei Meilen weit")
            plan = ef.build_footnote_plan(root, "s", [chapter("003", changed)])
        self.assertEqual(plan.applied, [])
        self.assertTrue(any("fn_003_01" in w for w in plan.warnings))

    def test_buchweit_eindeutig_und_durchnummeriert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = self.notes()
            self.write(root, "003", a)
            valid, _ = ef.validate_footnotes([item(scene=1, paragraph=1, phrase="Rotarmisten", note="Soldaten der Roten Armee.", type_="history")], {1: ef.scene_paragraphs("Die Rotarmisten zogen weiter.")}, cap=5)
            b = ef.number_footnotes("004", valid)
            b[0]["status"] = "approved"
            self.write(root, "004", b)
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1), chapter("004", "Die Rotarmisten zogen weiter.")])
        self.assertEqual([n["number"] for n in plan.applied], [1, 2])
        self.assertEqual([n["id"] for n in plan.applied], ["fn_003_01", "fn_004_01"])

    def test_begriff_im_buch_nur_einmal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            valid, _ = ef.validate_footnotes([item(scene=1, paragraph=1, phrase="Werst", note="Nochmal.")], {1: ["Noch eine Werst bis Moskau."]}, cap=5)
            again = ef.number_footnotes("004", valid)
            again[0]["status"] = "approved"
            self.write(root, "004", again)
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1), chapter("004", "Noch eine Werst bis Moskau.")])
        self.assertEqual([n["id"] for n in plan.applied], ["fn_003_01"])
        self.assertTrue(any("doppelt" in w for w in plan.warnings))

    def test_html_und_notenabschnitt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        text = plan.apply_html("003", 1, SCENE1)
        self.assertIn('Werst<sup class="noteref"><a href="#fn-fn_003_01" id="fnref-fn_003_01">1</a></sup>', text)
        section = "\n".join(plan.notes_html("003", "Anmerkungen"))
        self.assertIn('<section class="chapter-notes">', section)
        self.assertIn('<p class="chapter-notes-title">Anmerkungen</p>', section)
        self.assertNotIn("<h2", section)
        self.assertIn('<ol start="1">', section)
        self.assertIn('<li id="fn-fn_003_01">Russisches Wegemaß, etwa 1,07 km.</li>', section)

    def test_html_maskiert_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = self.notes()
            notes[0]["note"] = "a < b & c"
            self.write(root, "003", notes)
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        self.assertIn("a &lt; b &amp; c", "\n".join(plan.notes_html("003", "Anmerkungen")))

    def test_notenabschnitt_nur_mit_noten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = ef.build_footnote_plan(Path(tmp), "s", [chapter("003", SCENE1)])
        self.assertEqual(plan.notes_html("003", "Anmerkungen"), [])

    def test_plain_mit_hochgestellter_zahl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", self.notes())
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        self.assertIn("Werst¹ weit", plan.apply_plain("003", 1, SCENE1))
        self.assertEqual(plan.plain_notes("003"), ["1  Russisches Wegemaß, etwa 1,07 km."])

    def test_zweistellige_zahl_hochgestellt(self) -> None:
        self.assertEqual(ef.superscript(12), "¹²")

    def test_glossar_alphabetisch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = self.notes()
            notes[1]["status"] = "approved"
            self.write(root, "003", notes)
            plan = ef.build_footnote_plan(root, "s", [chapter("003", SCENE1)])
        self.assertEqual([t for t, _ in plan.glossary_rows()], ["Papyrossa", "Werst"])

    def test_zwei_noten_im_selben_absatz(self) -> None:
        paragraph = "Er rauchte eine Papyrossa und maß drei Werst."
        valid, _ = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="Werst"), item(scene=1, paragraph=1, phrase="Papyrossa", note="Zigarette.", type_="culture")],
            {1: [paragraph]}, cap=9,
        )
        numbered = ef.number_footnotes("003", valid)
        for note in numbered:
            note["status"] = "approved"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "003", numbered)
            plan = ef.build_footnote_plan(root, "s", [chapter("003", paragraph)])
        text = plan.apply_markdown("003", 1, paragraph)
        self.assertIn("Papyrossa[^fn_003_01]", text)
        self.assertIn("Werst[^fn_003_02]", text)
        self.assertEqual([n["number"] for n in plan.applied], [1, 2])


class HardeningTests(unittest.TestCase):
    def test_teilwort_ist_keine_phrase(self) -> None:
        valid, errors = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="Wer", note="Nein.")], {1: ["Noch eine Werst bis Moskau."]}, cap=5
        )
        self.assertEqual(valid, [])
        self.assertTrue(any("nicht im Absatz" in e for e in errors))

    def test_ganzes_wort_mit_satzzeichen_gilt(self) -> None:
        valid, _ = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="Werst")], {1: ["Eine Werst, dann noch eine."]}, cap=5
        )
        self.assertEqual(len(valid), 1)

    def test_einfuegen_trifft_nur_das_ganze_wort(self) -> None:
        plan = ef.FootnotePlan(applied=[{**item(scene=1, paragraph=1, phrase="Wer"), "id": "fn_1_01", "chapter": "1", "number": 1}])
        self.assertEqual(plan.apply_markdown("1", 1, "Werst ist nicht Wer da."), "Werst ist nicht Wer[^fn_1_01] da.")

    def test_spekulative_note_wird_verworfen(self) -> None:
        for text in ("Vermutlich ein Wegemaß.", "Eine fiktive Figur.", "Der Autor spielt hier an."):
            valid, errors = ef.validate_footnotes([item(note=text)], SCENES, cap=5)
            self.assertEqual(valid, [], text)
            self.assertTrue(any("spekulativ" in e for e in errors))

    def test_phrase_hoechstens_vier_woerter(self) -> None:
        paragraph = {1: ["Er sah eine sehr lange schwarze Werst heute."]}
        valid, errors = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="eine sehr lange schwarze Werst")], paragraph, cap=5
        )
        self.assertEqual(valid, [])
        self.assertTrue(any("Wörter" in e for e in errors))

    def test_figurenname_in_phrase_bekommt_keine_note(self) -> None:
        scenes = {1: ["Ingenieur M. S. Los stand am Tor."]}
        valid, errors = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="Ingenieur M. S. Los", note="Erfinder.", type_="history")],
            scenes, cap=5, blocked_names=["Los"],
        )
        self.assertEqual(valid, [])
        self.assertTrue(any("Buchfigur" in e for e in errors))
        ok, _ = ef.validate_footnotes(
            [item(scene=1, paragraph=1, phrase="Tor", note="Eingang.", type_="culture")],
            scenes, cap=5, blocked_names=["Los"],
        )
        self.assertEqual(len(ok), 1)

    def test_figurennamen_nur_nicht_abgelehnte(self) -> None:
        bible = {"characters": [
            {"name": "Los", "aliases": ["Mstislaw", "L"], "status": "approved"},
            {"name": "Machno", "aliases": [], "status": "rejected"},
            {"name": "Katja", "aliases": ["Katjuscha"], "status": "proposed"},
        ]}
        self.assertEqual(ef.character_names(bible), ["Los", "Mstislaw", "Katja", "Katjuscha"])
        self.assertEqual(ef.character_names(None), [])

    def test_prompt_nennt_figuren_und_verbote(self) -> None:
        prompt = ef._user_prompt(chapter_id="003", scenes=SCENES, cap=3, known_terms=[], blocked_names=["Los", "Katja"])
        self.assertIn("Los, Katja", prompt)
        self.assertIn("Vermutungen", prompt)
        self.assertIn("leere Liste", prompt)

    def test_kapitelschluessel_numerisch(self) -> None:
        self.assertLess(ef.chapter_key("9"), ef.chapter_key("10"))
        self.assertLess(ef.chapter_key("003"), ef.chapter_key("003a"))

    def test_kaputte_datei_ist_fehler_nicht_leer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "003.json"
            path.write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(ef.EnrichError):
                ef.load_enrichment(path)
            self.assertIsNone(ef.load_enrichment(Path(tmp) / "fehlt.json"))

    def test_plan_meldet_kaputte_datei_als_warnung(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "enrichment" / "s"
            folder.mkdir(parents=True)
            (folder / "003.json").write_text("{kaputt", encoding="utf-8")
            plan = ef.build_footnote_plan(Path(tmp), "s", [chapter("003", SCENE1)])
        self.assertEqual(plan.applied, [])
        self.assertTrue(any("003" in w and "unlesbar" in w for w in plan.warnings))

    def test_schreiben_ist_atomar_ohne_tmp_rest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x" / "003.json"
            ef.write_json_atomic(path, {"a": 1})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"a": 1})
            self.assertEqual([p.name for p in path.parent.iterdir()], ["003.json"])

    def test_markdown_wird_im_notentext_maskiert(self) -> None:
        plan = ef.FootnotePlan(applied=[{**item(), "id": "fn_3_01", "chapter": "3", "number": 1, "note": "a < b * c [x] & $5"}])
        self.assertEqual(plan.definitions_markdown("3")[0], r"[^fn_3_01]: a \< b \* c \[x\] \& \$5")

    def test_geschuetzte_noten_ueberleben_neuerzeugung(self) -> None:
        old_items = ef.number_footnotes("003", [
            item(note="Von Hand geschrieben."),
            item(paragraph=3, phrase="Papyrossa", note="Zigarette.", type_="culture"),
        ])
        old_items[0]["status"] = "approved"
        old_items[0]["edited"] = True
        old_items[1]["status"] = "proposed"
        old = ef.EnrichmentFile(chapter="003", style="s", text_sha256="x", source="heuristic", footnotes=old_items)
        fresh = ef.EnrichmentFile(
            chapter="003", style="s", text_sha256="y", source="openrouter",
            footnotes=ef.number_footnotes("003", [item(note="KI-Text zu Werst."), item(scene=1, paragraph=1, phrase="Tor", note="Eingang.", type_="culture")]),
        )
        ef.preserve_protected(fresh, old, SCENES, cap=5)
        by_phrase = {n["phrase"]: n for n in fresh.footnotes}
        self.assertEqual(by_phrase["Werst"]["note"], "Von Hand geschrieben.")
        self.assertEqual(by_phrase["Werst"]["status"], "approved")
        self.assertTrue(by_phrase["Werst"]["edited"])
        self.assertIn("Tor", by_phrase)
        self.assertNotIn("Papyrossa", by_phrase)  # nur vorgeschlagen, nicht geschuetzt
        self.assertEqual([n["id"] for n in fresh.footnotes], ["fn_003_01", "fn_003_02"])

    def test_geschuetzte_note_mit_ungueltiger_phrase_entfaellt(self) -> None:
        old_items = ef.number_footnotes("003", [item(note="Alt.")])
        old_items[0]["status"] = "approved"
        old = ef.EnrichmentFile(chapter="003", style="s", text_sha256="x", source="openrouter", footnotes=old_items)
        fresh = ef.EnrichmentFile(chapter="003", style="s", text_sha256="y", source="openrouter", footnotes=[])
        ef.preserve_protected(fresh, old, {1: ["Hier steht nichts."]}, cap=5)
        self.assertEqual(fresh.footnotes, [])

    def test_obergrenze_gilt_fuer_neue_vorschlaege_nicht_fuer_geschuetzte(self) -> None:
        old_items = ef.number_footnotes("003", [item(note="Geschützt.")])
        old_items[0]["status"] = "approved"
        old = ef.EnrichmentFile(chapter="003", style="s", text_sha256="x", source="openrouter", footnotes=old_items)
        fresh = ef.EnrichmentFile(
            chapter="003", style="s", text_sha256="y", source="openrouter",
            footnotes=ef.number_footnotes("003", [item(scene=1, paragraph=1, phrase="Tor", note="Eingang.", type_="culture")]),
        )
        ef.preserve_protected(fresh, old, SCENES, cap=1)
        self.assertEqual([n["phrase"] for n in fresh.footnotes], ["Werst"])


class RunTests(unittest.TestCase):
    """enrich_chapters mit Fake-Client in einem Wegwerf-Buch."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.book = {"id": "demo"}
        import lib.enrich_footnotes as module

        self.module = module
        self.output_root = self.root / "work"
        patches = [
            unittest.mock.patch.object(module, "book_output_root", lambda repo, book: self.output_root),
            unittest.mock.patch.object(module, "read_scenes", lambda out, style, cid: dict(SCENES_BY_CHAPTER.get(cid, {}))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_chapters(self, chapters, client=None, **kwargs):
        return self.module.enrich_chapters(
            repo_root=self.root, book=self.book, style="s", chapters=chapters,
            provider=kwargs.pop("provider", "openrouter"), client=client, **kwargs,
        )

    def reply(self, *items: dict) -> str:
        return json.dumps({"footnotes": list(items)})

    def test_cache_und_wiederaufnahme(self) -> None:
        client = FakeClient([self.reply(item(scene=1, paragraph=2)), self.reply(item(scene=1, paragraph=1, phrase="Moskau", note="Hauptstadt.", type_="history"))])
        first = self.run_chapters(["003"], client)
        self.assertEqual(first["written"], 1)
        again = self.run_chapters(["003", "004"], client)
        self.assertEqual([r["action"] for r in again["chapters"]], ["cache", "openrouter"])
        self.assertEqual(len(client.calls), 2)

    def test_dry_run_schreibt_und_fragt_nichts(self) -> None:
        client = FakeClient([])
        report = self.run_chapters(["003"], client, dry_run=True)
        self.assertEqual(report["written"], 0)
        self.assertEqual(client.calls, [])
        self.assertFalse(self.module.enrichment_path(self.output_root, "s", "003").exists())

    def test_overwrite_behaelt_freigegebene_note(self) -> None:
        client = FakeClient([self.reply(item(scene=1, paragraph=2, note="Erste Fassung."))])
        self.run_chapters(["003"], client)
        path = self.module.enrichment_path(self.output_root, "s", "003")
        enrichment = self.module.load_enrichment(path)
        self.module.set_footnote_status(enrichment, ["fn_003_01"], "approved")
        self.module.save_enrichment(path, enrichment)
        client2 = FakeClient([self.reply(item(scene=1, paragraph=2, note="Zweite Fassung."))])
        self.run_chapters(["003"], client2, overwrite=True)
        kept = self.module.load_enrichment(path).footnotes[0]
        self.assertEqual(kept["note"], "Erste Fassung.")
        self.assertEqual(kept["status"], "approved")

    def test_fruehere_noten_gelten_als_bekannte_begriffe(self) -> None:
        client = FakeClient([self.reply(item(scene=1, paragraph=2)), self.reply()])
        self.run_chapters(["003", "004"], client)
        self.assertIn("Werst", client.calls[1])

    def test_kaputte_datei_bricht_den_lauf_ab(self) -> None:
        path = self.module.enrichment_path(self.output_root, "s", "003")
        path.parent.mkdir(parents=True)
        path.write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(self.module.EnrichError):
            self.run_chapters(["003"], FakeClient([]))
        self.assertEqual(path.read_text(encoding="utf-8"), "{kaputt")


SCENES_BY_CHAPTER = {"003": SCENES, "004": {1: ef.scene_paragraphs("Noch eine Werst bis Moskau.")}}


class CheckTests(unittest.TestCase):
    def test_warnungen_fuer_pruefregeln(self) -> None:
        enr = ef.EnrichmentFile(
            chapter="003", style="s", text_sha256="x", source="openrouter",
            footnotes=[
                {"id": "fn_003_01", "scene": 1, "paragraph": 2, "phrase": "Werst", "note": " ".join(["w"] * 45), "type": "unit", "status": "approved"},
                {"id": "fn_003_02", "scene": 1, "paragraph": 3, "phrase": "Papyrossa", "note": "Zigarette.", "type": "", "status": "proposed"},
                {"id": "fn_003_03", "scene": 1, "paragraph": 1, "phrase": "Tor", "note": "", "type": "culture", "status": "approved"},
            ],
        )
        warnings = ef.check_enrichment(enr, SCENES, current_sha="anders")
        joined = "\n".join(warnings)
        self.assertIn("fn_003_01", joined)
        self.assertIn("40 Wörter", joined)
        self.assertIn("fn_003_02", joined)
        self.assertIn("Typ", joined)
        self.assertIn("fn_003_03", joined)
        self.assertIn("veraltet", joined)


if __name__ == "__main__":
    unittest.main()
