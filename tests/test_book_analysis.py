from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib import book_analysis as ba  # noqa: E402

PARAS = [
    "Los stand am Tor. Seine Pfeife war erloschen.",
    "Mstislaw Sergejewitsch Los sah hinüber zur Petrowski-Insel, drei Werst entfernt.",
    "Gussew kam, ein Rotarmist mit schwarzem Haar, und grüßte.",
]

ENTRIES = [
    {"source": "Los", "target": "Mstislaw Sergejewitsch Los", "aliases": ["Los"], "type": "person", "visual": "ingenieur mit mütze"},
    {"source": "Gussew", "target": "Alexei Iwanowitsch Gussew", "aliases": ["Gussew"], "type": "person", "visual": ""},
    {"source": "Newa", "target": "Newa", "aliases": [], "type": "place"},
    {"source": "Werst", "target": "Werst", "aliases": [], "type": "term"},
]


def payload(**over) -> dict:
    data = {
        "characters": [
            {
                "name": "Gussew",
                "aliases": ["Alexei"],
                "group": "Erdenmenschen",
                "role_at_intro": "Rotarmist und Begleiter von Los",
                "appearance": "Rotarmist mit schwarzem Haar",
                "evidence": [{"paragraph": 3, "quote": "ein Rotarmist mit schwarzem Haar"}],
            },
            {
                "name": "Los",
                "role_at_intro": "Ingenieur",
                "evidence": [],
            },
        ],
        "places": [{"name": "Petrowski-Insel", "movement": False}],
        "terms": [{"term": "Werst", "kind": "unit", "paragraph": 2}],
        "relations": [{"from": "Gussew", "to": "Los", "type": "begleitet"}],
    }
    data.update(over)
    return data


def parse(data: dict, chapter: str = "001") -> "ba.ChapterAnalysis":
    return ba.parse_chapter_payload(
        data, paragraph_list=PARAS, chapter_id=chapter, style="stil", source="openrouter", model="m", text_sha="abc"
    )


class FakeClient:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[str] = []
        self.last_usage = {"total_tokens": 10}

    def chat(self, system, user, temperature=0.4, max_tokens=4000, model=None):  # noqa: ANN001
        self.calls.append(user)
        return self.replies.pop(0)


class ParseTests(unittest.TestCase):
    def test_gueltiger_beleg_bleibt(self) -> None:
        result = parse(payload())
        gussew = next(c for c in result.characters if c["name"] == "Gussew")
        self.assertEqual(gussew["evidence"], [{"paragraph": 3, "quote": "ein Rotarmist mit schwarzem Haar"}])
        self.assertEqual(gussew["appearance"], "Rotarmist mit schwarzem Haar")

    def test_beleg_der_nicht_im_absatz_steht_wird_verworfen(self) -> None:
        data = payload()
        data["characters"][0]["evidence"] = [{"paragraph": 1, "quote": "ein Rotarmist mit schwarzem Haar"}]
        gussew = next(c for c in parse(data).characters if c["name"] == "Gussew")
        self.assertEqual(gussew["evidence"], [])
        self.assertEqual(gussew["appearance"], "")  # ohne Beleg kein Aussehen

    def test_begriff_muss_im_absatz_stehen(self) -> None:
        data = payload(terms=[{"term": "Werst", "kind": "unit", "paragraph": 1}, {"term": "Werst", "kind": "unit", "paragraph": 2}])
        self.assertEqual([t["paragraph"] for t in parse(data).terms], [2])

    def test_unbekannte_begriffsart_wird_other(self) -> None:
        data = payload(terms=[{"term": "Werst", "kind": "magie", "paragraph": 2}])
        self.assertEqual(parse(data).terms[0]["kind"], "other")

    def test_relation_nur_zwischen_bekannten_figuren(self) -> None:
        data = payload(relations=[{"from": "Gussew", "to": "Fremder", "type": "kennt"}, {"from": "Gussew", "to": "Los", "type": "begleitet"}])
        self.assertEqual(parse(data).relations, [{"from": "Gussew", "to": "Los", "type": "begleitet"}])

    def test_funktionsbezeichnung_als_name_faellt_raus(self) -> None:
        chars = [
            {"name": "Arbeiter", "role_at_intro": "Arbeiter in der Werkstatt", "evidence": []},
            {"name": "Soldat", "role_at_intro": "Soldat, spricht mit Skyles", "evidence": []},
            {"name": "Mascha", "role_at_intro": "Junge Frau", "evidence": []},
        ]
        result = parse(payload(characters=chars, relations=[]))
        self.assertEqual([c["name"] for c in result.characters], ["Mascha"])

    def test_grenzen(self) -> None:
        many = [{"name": f"Figur {i}", "evidence": []} for i in range(40)]
        self.assertEqual(len(parse(payload(characters=many, relations=[])).characters), ba.MAX_CHARACTERS)

    def test_rolle_wird_an_der_wortgrenze_gekuerzt(self) -> None:
        data = payload()
        data["characters"][1]["role_at_intro"] = "Ein Korrespondent einer amerikanischen Zeitung, der auf einen ungewöhnlichen Anschlag stößt und sich für ein sensationelles Projekt interessiert, das alle bewegt."
        los = next(c for c in parse(data).characters if c["name"] == "Los")
        role = los["role_at_intro"]
        self.assertLessEqual(len(role), ba.MAX_ROLE_CHARS)
        self.assertTrue(role.endswith("…"))
        self.assertNotIn("interess…", role)  # kein abgeschnittenes Wort
        self.assertTrue(data["characters"][1]["role_at_intro"].startswith(role[:-1].rstrip()))

    def test_kurze_rolle_bleibt_unveraendert(self) -> None:
        los = next(c for c in parse(payload()).characters if c["name"] == "Los")
        self.assertEqual(los["role_at_intro"], "Ingenieur")

    def test_prompt_verlangt_nominalphrase_fuer_rolle(self) -> None:
        prompt = ba._user_prompt(chapter_id="001", paragraph_list=PARAS, entries=ENTRIES)
        self.assertIn("Nominalphrase", prompt)

    def test_rolle_wird_gekuerzt(self) -> None:
        data = payload()
        data["characters"][1]["role_at_intro"] = "x" * 500
        los = next(c for c in parse(data).characters if c["name"] == "Los")
        self.assertLessEqual(len(los["role_at_intro"]), ba.MAX_ROLE_CHARS)

    def test_kein_dict_ist_fehler(self) -> None:
        with self.assertRaises(ba.AnalysisError):
            parse(["x"])  # type: ignore[arg-type]

    def test_roundtrip_dict(self) -> None:
        result = parse(payload())
        again = ba.ChapterAnalysis.from_dict(json.loads(json.dumps(result.to_dict())))
        self.assertEqual(again.to_dict(), result.to_dict())


class HeuristicTests(unittest.TestCase):
    def test_zaehlt_namen_ohne_api(self) -> None:
        result = ba.build_heuristic_chapter(
            paragraph_list=PARAS, entries=ENTRIES, chapter_id="001", style="stil", text_sha="abc"
        )
        names = {c["name"]: c for c in result.characters}
        self.assertEqual(names["Mstislaw Sergejewitsch Los"]["first_paragraph"], 1)
        self.assertGreaterEqual(names["Mstislaw Sergejewitsch Los"]["mentions"], 2)
        self.assertEqual(names["Alexei Iwanowitsch Gussew"]["first_paragraph"], 3)
        self.assertEqual(result.source, "heuristic")
        self.assertEqual([t["term"] for t in result.terms], ["Werst"])
        self.assertEqual(result.terms[0]["paragraph"], 2)
        self.assertEqual(result.places, [])  # Newa kommt nicht vor

    def test_leerer_eintragsliste(self) -> None:
        result = ba.build_heuristic_chapter(paragraph_list=PARAS, entries=[], chapter_id="001", style="s", text_sha="x")
        self.assertEqual(result.characters, [])


class LlmTests(unittest.TestCase):
    def test_llm_antwort_wird_geparst_und_usage_notiert(self) -> None:
        client = FakeClient(["```json\n" + json.dumps(payload()) + "\n```"])
        result = ba.build_llm_chapter(
            paragraph_list=PARAS, entries=ENTRIES, chapter_id="001", style="stil", text_sha="abc", model="m", client=client
        )
        self.assertEqual(result.source, "openrouter")
        self.assertEqual(result.usage, {"total_tokens": 10})
        self.assertIn("[1] Los stand am Tor.", client.calls[0])
        self.assertIn("Mstislaw Sergejewitsch Los", client.calls[0])  # Schreibweise aus names.yaml

    def test_retry_bei_ungueltigem_json(self) -> None:
        client = FakeClient(["keine json antwort", json.dumps(payload())])
        result = ba.build_llm_chapter(
            paragraph_list=PARAS, entries=ENTRIES, chapter_id="001", style="stil", text_sha="abc", model="m", client=client
        )
        self.assertEqual(len(client.calls), 2)
        self.assertIn("kein JSON", client.calls[1])
        self.assertEqual(len(result.characters), 2)

    def test_nach_retry_fehler(self) -> None:
        client = FakeClient(["nein", "wieder nein"])
        with self.assertRaises(ba.AnalysisError):
            ba.build_llm_chapter(
                paragraph_list=PARAS, entries=ENTRIES, chapter_id="001", style="stil", text_sha="abc", model="m", client=client
            )
        self.assertEqual(len(client.calls), 2)


class MergeTests(unittest.TestCase):
    def analyses(self) -> dict[str, "ba.ChapterAnalysis"]:
        first = parse(payload(), "001")
        later = parse(
            payload(
                characters=[
                    {"name": "Mstislaw Sergejewitsch Los", "role_at_intro": "Ingenieur und Erfinder, spaeter Held", "evidence": []},
                    {"name": "Gussew", "role_at_intro": "spaeter anders", "evidence": []},
                ],
                relations=[{"from": "Gussew", "to": "Los", "type": "begleitet"}],
                places=[{"name": "Petrowski-Insel", "movement": True}, {"name": "Mars", "movement": True}],
            ),
            "005",
        )
        return {"005": later, "001": first}

    def test_erstkapitel_und_alias_zusammenfuehrung(self) -> None:
        bible = ba.merge_bible(book_id="aelita", style="stil", analyses=self.analyses(), entries=ENTRIES)
        los = [c for c in bible["characters"] if "Los" in c["name"]]
        self.assertEqual(len(los), 1)  # "Los" und "Mstislaw Sergejewitsch Los" ergeben eine Figur
        self.assertEqual(los[0]["name"], "Mstislaw Sergejewitsch Los")
        self.assertEqual(los[0]["first_chapter"], "001")
        self.assertEqual(los[0]["role_at_intro"], "Ingenieur")  # Stand der Einfuehrung, kein Spoiler
        gussew = next(c for c in bible["characters"] if "Gussew" in c["name"])
        self.assertEqual(gussew["role_at_intro"], "Rotarmist und Begleiter von Los")

    def test_begriffe_nur_beim_ersten_auftreten(self) -> None:
        bible = ba.merge_bible(book_id="aelita", style="stil", analyses=self.analyses(), entries=ENTRIES)
        werst = [t for t in bible["terms"] if t["term"] == "Werst"]
        self.assertEqual(len(werst), 1)
        self.assertEqual((werst[0]["first_chapter"], werst[0]["first_paragraph"]), ("001", 2))

    def test_begriffe_die_orte_oder_figuren_sind_fallen_raus(self) -> None:
        analyses = {
            "001": parse(
                payload(
                    terms=[
                        {"term": "Werst", "kind": "unit", "paragraph": 2},
                        {"term": "Petrowski-Insel", "kind": "other", "paragraph": 2},
                        {"term": "Gussew", "kind": "other", "paragraph": 3},
                    ]
                )
            )
        }
        bible = ba.merge_bible(book_id="a", style="s", analyses=analyses, entries=ENTRIES)
        self.assertEqual([t["term"] for t in bible["terms"]], ["Werst"])

    def test_gegenkanten_werden_zu_einer(self) -> None:
        first = parse(payload(relations=[{"from": "Gussew", "to": "Los", "type": "kennt"}]), "001")
        second = parse(payload(relations=[{"from": "Los", "to": "Gussew", "type": "kennt"}]), "002")
        bible = ba.merge_bible(book_id="a", style="s", analyses={"001": first, "002": second}, entries=ENTRIES)
        self.assertEqual(len(bible["relations"]), 1)

    def test_prompt_verbietet_funktionsbezeichnungen(self) -> None:
        prompt = ba._user_prompt(chapter_id="001", paragraph_list=PARAS, entries=ENTRIES)
        self.assertIn("Eigennamen", prompt)
        self.assertIn("keine Orte", prompt)

    def test_alter_cache_mit_funktionsbezeichnung_wird_beim_merge_gefiltert(self) -> None:
        old = ba.ChapterAnalysis(
            chapter="001", style="s", text_sha256="x", source="openrouter",
            characters=[
                {"name": "Soldat", "aliases": [], "group": "", "role_at_intro": "Soldat, spricht", "appearance": "", "evidence": []},
                {"name": "Mascha", "aliases": [], "group": "", "role_at_intro": "Junge Frau", "appearance": "", "evidence": []},
            ],
        )
        bible = ba.merge_bible(book_id="a", style="s", analyses={"001": old}, entries=[])
        self.assertEqual([c["name"] for c in bible["characters"]], ["Mascha"])

    def test_alias_der_einem_anderen_namen_entspricht_fuehrt_zusammen(self) -> None:
        first = parse(payload(characters=[{"name": "Icha", "aliases": ["Ichoschka"], "role_at_intro": "Marsianer", "evidence": []}], relations=[]), "014")
        later = parse(payload(characters=[{"name": "Ichoschka", "role_at_intro": "Begleiter", "evidence": []}], relations=[]), "023")
        bible = ba.merge_bible(book_id="a", style="s", analyses={"014": first, "023": later}, entries=[])
        self.assertEqual([c["name"] for c in bible["characters"]], ["Icha"])
        self.assertEqual(bible["characters"][0]["role_at_intro"], "Marsianer")

    def test_neue_figuren_sind_vorgeschlagen(self) -> None:
        bible = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        self.assertTrue(all(c["status"] == "proposed" for c in bible["characters"]))

    def test_status_bleibt_bei_neuer_analyse_erhalten(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        for char in first["characters"]:
            char["status"] = "approved" if "Los" in char["name"] else "rejected"
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        by_name = {c["name"]: c["status"] for c in again["characters"]}
        self.assertEqual(by_name["Mstislaw Sergejewitsch Los"], "approved")
        self.assertEqual(by_name["Alexei Iwanowitsch Gussew"], "rejected")

    def test_hauptfigur_und_listentext_bleiben_bei_neuer_analyse_erhalten(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        for char in first["characters"]:
            if "Los" in char["name"]:
                char["main"] = True
                char["cast_text"] = "Ingenieur und Erfinder."
                char["role_at_intro"] = "Alte Rolle"  # Freigabe entfällt, Handpflege nicht
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        by_name = {c["name"]: c for c in again["characters"]}
        los = by_name["Mstislaw Sergejewitsch Los"]
        self.assertTrue(los["main"])
        self.assertEqual(los["cast_text"], "Ingenieur und Erfinder.")
        self.assertNotIn("main", by_name["Alexei Iwanowitsch Gussew"])

    def test_handpflege_folgt_der_figur_ueber_den_namen_wenn_die_id_wechselt(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        for char in first["characters"]:
            if "Los" in char["name"]:
                char["status"], char["main"], char["cast_text"] = "approved", True, "Ingenieur."
                char["id"] = "alte-id"
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        los = next(c for c in again["characters"] if "Los" in c["name"])
        self.assertEqual((los["status"], los["main"], los["cast_text"]), ("approved", True, "Ingenieur."))
        self.assertFalse(any(c.get("orphaned") for c in again["characters"]))

    def test_verschwundene_figur_mit_freigabe_bleibt_als_verwaist_erhalten(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        first["characters"].append({
            "id": "tuskub", "name": "Tuskub", "aliases": [], "first_chapter": "002", "role_at_intro": "Vater",
            "status": "approved", "cast_text": "Vater der Titelfigur.",
        })
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        tuskub = next(c for c in again["characters"] if c["id"] == "tuskub")
        self.assertEqual((tuskub["orphaned"], tuskub["status"], tuskub["cast_text"]), (True, "approved", "Vater der Titelfigur."))
        third = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=again)
        self.assertEqual(sum(c["id"] == "tuskub" for c in third["characters"]), 1)

    def test_unbetreute_verschwundene_figur_faellt_weg(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        first["characters"].append({"id": "x", "name": "Xaver", "aliases": [], "first_chapter": "002", "role_at_intro": "", "status": "proposed"})
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        self.assertFalse(any(c["id"] == "x" for c in again["characters"]))

    def test_geaenderte_rolle_setzt_freigabe_zurueck_ablehnung_bleibt(self) -> None:
        first = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        for char in first["characters"]:
            char["status"] = "approved" if "Los" in char["name"] else "rejected"
            if "Los" in char["name"]:
                char["role_at_intro"] = "Alte Rolle"
        again = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES, previous=first)
        by_name = {c["name"]: c["status"] for c in again["characters"]}
        self.assertEqual(by_name["Mstislaw Sergejewitsch Los"], "proposed")
        self.assertEqual(by_name["Alexei Iwanowitsch Gussew"], "rejected")

    def test_einzelner_name_wird_dem_eindeutigen_vollnamen_zugeordnet(self) -> None:
        first = parse(payload(characters=[{"name": "Archibald Skyles", "role_at_intro": "Korrespondent", "evidence": []}], relations=[]), "001")
        later = parse(payload(characters=[{"name": "Skyles", "role_at_intro": "Journalist", "evidence": []}], relations=[]), "029")
        bible = ba.merge_bible(book_id="a", style="s", analyses={"001": first, "029": later}, entries=[])
        self.assertEqual([c["name"] for c in bible["characters"]], ["Archibald Skyles"])
        self.assertEqual(bible["characters"][0]["role_at_intro"], "Korrespondent")
        self.assertIn("Skyles", bible["characters"][0]["aliases"])

    def test_mehrdeutiger_einzelname_wird_nicht_zugeordnet(self) -> None:
        analyses = {
            "001": parse(
                payload(
                    characters=[
                        {"name": "Iwan Petrow", "evidence": []},
                        {"name": "Iwan Sidorow", "evidence": []},
                        {"name": "Iwan", "evidence": []},
                    ],
                    relations=[],
                )
            )
        }
        bible = ba.merge_bible(book_id="a", style="s", analyses=analyses, entries=[])
        self.assertEqual(len(bible["characters"]), 3)

    def test_prompt_schliesst_tiere_gestirne_und_sagenfiguren_aus(self) -> None:
        prompt = ba._user_prompt(chapter_id="001", paragraph_list=PARAS, entries=ENTRIES)
        for word in ("Tiere", "Gestirne", "Sagen"):
            self.assertIn(word, prompt)

    def test_kanten_dedupliziert(self) -> None:
        bible = ba.merge_bible(book_id="aelita", style="stil", analyses=self.analyses(), entries=ENTRIES)
        self.assertEqual(len(bible["relations"]), 1)
        self.assertEqual(bible["relations"][0]["chapter"], "001")

    def test_orte_und_kartenempfehlung(self) -> None:
        bible = ba.merge_bible(book_id="aelita", style="stil", analyses=self.analyses(), entries=ENTRIES)
        self.assertEqual({p["name"] for p in bible["places"]}, {"Petrowski-Insel", "Mars"})
        self.assertFalse(bible["map_recommended"])

    def test_struktur(self) -> None:
        bible = ba.merge_bible(book_id="aelita", style="stil", analyses=self.analyses(), entries=ENTRIES)
        self.assertEqual(bible["version"], ba.BIBLE_VERSION)
        self.assertEqual(bible["book_id"], "aelita")
        self.assertEqual(set(bible["chapters"]), {"001", "005"})
        self.assertEqual(bible["chapters"]["001"]["text_sha256"], "abc")
        for char in bible["characters"]:
            self.assertTrue(char["id"])

    def test_deterministisch(self) -> None:
        one = ba.merge_bible(book_id="a", style="s", analyses=self.analyses(), entries=ENTRIES)
        two = ba.merge_bible(book_id="a", style="s", analyses=dict(reversed(list(self.analyses().items()))), entries=ENTRIES)
        one.pop("generated_at", None)
        two.pop("generated_at", None)
        self.assertEqual(one, two)


class NamesSyncTests(unittest.TestCase):
    def bible(self) -> dict:
        return ba.merge_bible(book_id="a", style="s", analyses={"001": parse(payload())}, entries=ENTRIES)

    def test_leeres_visual_wird_vorgeschlagen_vorhandenes_nie(self) -> None:
        actions = ba.plan_names_sync(ENTRIES, self.bible(), same_language=True)
        kinds = {a.name: a.kind for a in actions}
        self.assertEqual(kinds["Alexei Iwanowitsch Gussew"], ba.VISUAL)
        self.assertNotIn("Mstislaw Sergejewitsch Los", kinds)  # visual vorhanden -> nichts
        result = ba.apply_names_sync(ENTRIES, actions)
        self.assertEqual(result[1]["visual"], "Rotarmist mit schwarzem Haar")
        self.assertEqual(result[0]["visual"], "ingenieur mit mütze")

    def test_abgelehnte_figuren_werden_nicht_vorgeschlagen(self) -> None:
        bible = ba.merge_bible(
            book_id="a",
            style="s",
            analyses={"001": parse(payload(characters=[{"name": "Skyles", "role_at_intro": "Korrespondent", "evidence": []}], relations=[]))},
            entries=ENTRIES,
        )
        bible["characters"][0]["status"] = "rejected"
        self.assertEqual(ba.plan_names_sync(ENTRIES, bible, same_language=True), [])

    def test_neue_figur_wird_draft(self) -> None:
        bible = ba.merge_bible(
            book_id="a",
            style="s",
            analyses={"001": parse(payload(characters=[{"name": "Skyles", "role_at_intro": "Korrespondent", "evidence": []}], relations=[]))},
            entries=ENTRIES,
        )
        actions = ba.plan_names_sync(ENTRIES, bible, same_language=True)
        self.assertEqual([a.kind for a in actions], [ba.NEW_CHARACTER])
        fields = actions[0].fields
        self.assertEqual((fields["source"], fields["target"], fields["status"], fields["type"]), ("Skyles", "Skyles", "draft", "person"))
        self.assertIn("Korrespondent", fields["note"])

    def test_apply_ueberschreibt_nie_vorhandenes_visual(self) -> None:
        actions = ba.plan_names_sync(ENTRIES, self.bible(), same_language=True)
        filled = [dict(e) for e in ENTRIES]
        filled[1]["visual"] = "von Hand"  # nach dem Plan von Hand befuellt
        self.assertEqual(ba.apply_names_sync(filled, actions)[1]["visual"], "von Hand")

    def test_plan_aendert_die_eingabe_nicht(self) -> None:
        before = json.dumps(ENTRIES, sort_keys=True)
        ba.plan_names_sync(ENTRIES, self.bible(), same_language=True)
        self.assertEqual(json.dumps(ENTRIES, sort_keys=True), before)

    def test_fremdsprachiges_buch_laesst_target_leer(self) -> None:
        bible = ba.merge_bible(
            book_id="a",
            style="s",
            analyses={"001": parse(payload(characters=[{"name": "Skyles", "evidence": []}], relations=[]))},
            entries=ENTRIES,
        )
        action = ba.plan_names_sync(ENTRIES, bible, same_language=False)[0]
        self.assertEqual(action.fields["target"], "")


class OrchestrationTests(unittest.TestCase):
    def make_book(self, root: Path) -> dict:
        work = root / "books" / "b" / "work"
        for number in ("001", "002"):
            scene = work / "scenes" / "de" / "stil" / number
            scene.mkdir(parents=True)
            (scene / "scene-01.md").write_text("## Szene 1\n\n" + "\n\n".join(PARAS) + "\n", encoding="utf-8")
        return {"id": "b", "work_dir": "books/b/work", "style_mode": "stil", "source_lang": "de"}

    def test_kapitelliste_und_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            output_root = root / "books" / "b" / "work"
            self.assertEqual(ba.chapter_ids(output_root, "stil"), ["001", "002"])
            self.assertEqual(ba.chapter_paragraphs(output_root, "stil", "001"), PARAS)

    def test_dry_run_schreibt_nichts_und_ruft_nichts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            client = FakeClient([])
            report = ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", dry_run=True, client=client)
            self.assertEqual(client.calls, [])
            self.assertFalse((root / "books" / "b" / "work" / "bible").exists())
            self.assertEqual([row["chapter"] for row in report["chapters"]], ["001", "002"])
            self.assertTrue(all(row["action"] == "openrouter" for row in report["chapters"]))
            self.assertGreater(report["estimated_input_tokens"], 0)

    def test_heuristik_lauf_schreibt_cache_und_bible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            names = root / "books" / "b" / "names.yaml"
            names.write_text("entries:\n- source: Los\n  target: Los\n  aliases: []\n  type: person\n", encoding="utf-8")
            book["names_file"] = "books/b/names.yaml"
            report = ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            work = root / "books" / "b" / "work" / "bible"
            self.assertTrue((work / "chapters" / "001.json").exists())
            bible = json.loads((work / "book_bible.json").read_text(encoding="utf-8"))
            self.assertEqual(bible["characters"][0]["name"], "Los")
            self.assertEqual(bible["chapters"]["002"]["source"], "heuristic")
            self.assertEqual(report["written"], 2)

    def test_cache_wird_wiederverwendet_und_veraltung_gemeldet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            client = FakeClient([json.dumps(payload()), json.dumps(payload())])
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=client)
            self.assertEqual(len(client.calls), 2)
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=client)
            self.assertEqual(len(client.calls), 2)  # aus dem Cache
            scene = root / "books" / "b" / "work" / "scenes" / "de" / "stil" / "001" / "scene-01.md"
            scene.write_text(scene.read_text(encoding="utf-8") + "\nNeuer Absatz.\n", encoding="utf-8")
            report = ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=client)
            self.assertEqual(report["stale"], ["001"])
            self.assertEqual(len(client.calls), 2)  # nichts ueberschrieben
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=FakeClient([json.dumps(payload())]), overwrite=True, chapters=["001"])

    def test_teilanalyse_behaelt_alle_kapitel_und_freigaben(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            names = root / "books" / "b" / "names.yaml"
            names.write_text("entries:\n- source: Los\n  target: Los\n  aliases: []\n  type: person\n", encoding="utf-8")
            book["names_file"] = "books/b/names.yaml"
            output_root = root / "books" / "b" / "work"
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            bible = ba.load_bible(output_root)
            ba.set_character_status(bible, [], "approved", all_proposed=True)
            (output_root / "bible" / "book_bible.json").write_text(json.dumps(bible), encoding="utf-8")
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="none", chapters=["002"], overwrite=True)
            after = ba.load_bible(output_root)
            self.assertEqual(sorted(after["chapters"]), ["001", "002"])
            self.assertEqual(len(after["characters"]), len(bible["characters"]))
            self.assertEqual([c["status"] for c in after["characters"]], ["approved"] * len(bible["characters"]))

    def test_heuristik_ersetzt_nie_eine_ki_analyse_und_loescht_keine_freigaben(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            output_root = root / "books" / "b" / "work"
            client = FakeClient([json.dumps(payload()), json.dumps(payload())])
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=client)
            bible = ba.load_bible(output_root)
            ba.set_character_status(bible, [], "approved", all_proposed=True)
            bible["characters"][0]["cast_text"] = "Handpflege"
            (output_root / "bible" / "book_bible.json").write_text(json.dumps(bible), encoding="utf-8")
            report = ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            self.assertEqual(report["written"], 0)
            after = ba.load_bible(output_root)
            self.assertEqual(after["chapters"]["001"]["source"], "openrouter")
            self.assertEqual(len(after["characters"]), len(bible["characters"]))
            self.assertEqual({c["status"] for c in after["characters"]}, {"approved"})
            self.assertEqual(after["characters"][0]["cast_text"], "Handpflege")

    def test_ki_ersetzt_vorhandene_heuristik_ohne_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            client = FakeClient([json.dumps(payload()), json.dumps(payload())])
            report = ba.analyze_book(repo_root=root, book=book, style="stil", provider="openrouter", client=client)
            self.assertEqual(report["written"], 2)
            self.assertEqual(ba.load_bible(root / "books" / "b" / "work")["chapters"]["001"]["source"], "openrouter")

    def test_kaputte_kapitel_analyse_bricht_ab(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            path = root / "books" / "b" / "work" / "bible" / "chapters" / "001.json"
            path.parent.mkdir(parents=True)
            path.write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(ba.AnalysisError):
                ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            self.assertEqual(path.read_text(encoding="utf-8"), "{kaputt")

    def test_kaputte_bibel_wird_nicht_ueberschrieben(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = self.make_book(root)
            bible = root / "books" / "b" / "work" / "bible" / "book_bible.json"
            bible.parent.mkdir(parents=True)
            bible.write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(ba.AnalysisError):
                ba.analyze_book(repo_root=root, book=book, style="stil", provider="none")
            self.assertEqual(bible.read_text(encoding="utf-8"), "{kaputt")

    def test_unbekannter_provider(self) -> None:
        with self.assertRaises(ba.AnalysisError):
            ba.normalize_provider("gpt")


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        import analyze_book
        from lib.book_project import write_yaml

        self.cli = analyze_book
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        book_root = self.root / "books" / "b"
        write_yaml(
            book_root / "book.yaml",
            {
                "id": "b", "title": "B", "author": "A", "source_path": "source/x.md",
                "source_lang": "de", "target_lang": "de", "style_mode": "stil",
            },
        )
        scene = book_root / "work" / "scenes" / "de" / "stil" / "001"
        scene.mkdir(parents=True)
        (scene / "scene-01.md").write_text("\n\n".join(PARAS) + "\n", encoding="utf-8")
        (book_root / "names.yaml").write_text(
            "entries:\n- source: Los\n  target: Los\n  aliases: []\n  type: person\n  visual: ''\n", encoding="utf-8"
        )

    def run_cli(self, *argv: str) -> int:
        from unittest.mock import patch

        with patch.object(self.cli, "REPO_ROOT", self.root):
            return self.cli.main(["--book", "b", *argv])

    def test_dry_run_openrouter_schreibt_nichts(self) -> None:
        self.assertEqual(self.run_cli("--provider", "openrouter", "--dry-run"), 0)
        self.assertFalse((self.root / "books" / "b" / "work" / "bible").exists())

    def test_heuristik_lauf_und_names_plan_apply(self) -> None:
        self.assertEqual(self.run_cli("--provider", "none"), 0)
        bible = self.root / "books" / "b" / "work" / "bible" / "book_bible.json"
        self.assertTrue(bible.exists())
        names = self.root / "books" / "b" / "names.yaml"
        before = names.read_text(encoding="utf-8")
        self.assertEqual(self.run_cli("--names", "plan"), 0)
        self.assertEqual(names.read_text(encoding="utf-8"), before)  # Plan schreibt nie
        self.assertEqual(self.run_cli("--names", "apply"), 0)  # nichts zu ergaenzen, Datei bleibt
        self.assertEqual(names.read_text(encoding="utf-8"), before)

    def test_names_apply_ergaenzt_neue_figur_als_draft(self) -> None:
        import yaml

        self.assertEqual(self.run_cli("--provider", "none"), 0)
        bible_file = self.root / "books" / "b" / "work" / "bible" / "book_bible.json"
        bible = json.loads(bible_file.read_text(encoding="utf-8"))
        bible["characters"].append(
            {"id": "skyles", "name": "Skyles", "aliases": [], "group": "", "first_chapter": "001",
             "role_at_intro": "Korrespondent", "appearance": "", "appearance_evidence": []}
        )
        bible_file.write_text(json.dumps(bible), encoding="utf-8")
        self.assertEqual(self.run_cli("--names", "apply"), 0)
        entries = yaml.safe_load((self.root / "books" / "b" / "names.yaml").read_text(encoding="utf-8"))["entries"]
        self.assertEqual([e["source"] for e in entries], ["Los", "Skyles"])
        self.assertEqual(entries[1]["status"], "draft")

    def test_characters_list_approve_reject(self) -> None:
        self.assertEqual(self.run_cli("--provider", "none"), 0)
        bible_file = self.root / "books" / "b" / "work" / "bible" / "book_bible.json"
        bible = json.loads(bible_file.read_text(encoding="utf-8"))
        bible["characters"].extend(
            [
                {"id": "a", "name": "Anna", "aliases": [], "group": "", "first_chapter": "001", "role_at_intro": "Ärztin", "status": "proposed"},
                {"id": "b", "name": "Berta", "aliases": [], "group": "", "first_chapter": "001", "role_at_intro": "Wirtin", "status": "proposed"},
            ]
        )
        bible_file.write_text(json.dumps(bible), encoding="utf-8")

        def statuses() -> dict:
            data = json.loads(bible_file.read_text(encoding="utf-8"))
            return {c["id"]: c["status"] for c in data["characters"] if c["id"] in ("a", "b")}

        self.assertEqual(self.run_cli("--characters", "list"), 0)
        self.assertEqual(statuses(), {"a": "proposed", "b": "proposed"})  # list schreibt nie
        self.assertEqual(self.run_cli("--characters", "approve", "--ids", "a"), 0)
        self.assertEqual(statuses(), {"a": "approved", "b": "proposed"})
        self.assertEqual(self.run_cli("--characters", "reject", "--ids", "b"), 0)
        self.assertEqual(statuses(), {"a": "approved", "b": "rejected"})
        self.assertEqual(self.run_cli("--characters", "approve", "--all"), 0)  # lehnt Abgelehntes nie von selbst frei
        self.assertEqual(statuses(), {"a": "approved", "b": "rejected"})

    def test_characters_unbekannte_id_ist_fehler(self) -> None:
        self.assertEqual(self.run_cli("--provider", "none"), 0)
        self.assertEqual(self.run_cli("--characters", "approve", "--ids", "gibtsnicht"), 1)

    def test_chapter_bereich(self) -> None:
        import argparse

        args = argparse.Namespace(chapter=None, start="002", end="003")
        self.assertEqual(self.cli.select_chapters(["001", "002", "003", "004"], args), ["002", "003"])


if __name__ == "__main__":
    unittest.main()
