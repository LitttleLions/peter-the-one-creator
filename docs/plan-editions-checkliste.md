# Editions-Module: Checklistenplan

Stand: 2026-12-05. Zielort im Repo: `docs/plan-editions-checkliste.md`. Der Detailplan dazu steht in `docs/plan-editions-detail.md`; die Nummer `P.U` (Phase.Unterpunkt) verweist in beiden Dokumenten auf denselben Punkt.

**Ziel:** peter erzeugt pro Buch schaltbare Editions-Module (Fußnoten, Personenverzeichnis, Beziehungskarte, später Zitat und Kontextseite) und das Dashboard steuert sie: Schalter, Auslösen, Vorschau, Freigabe.

**Status-Legende:** `offen` · `läuft` · `erledigt` · `entfällt` · `blockiert (Grund)`. Die umsetzende KI trägt den Status nach jedem Unterpunkt hier ein.

**Grundregeln (gelten für alle Phasen):**
- Originaltext und `work/scenes/` werden nie verändert. Zusatzmodule liegen in `work/enrichment/` und `work/bible/` und werden erst beim Export eingehängt.
- KI-Texte kommen nur nach Freigabe (`status: approved`) ins Buch.
- Jedes Modul ist pro Buch in `export.yaml` unter `edition:` schaltbar; Standard ist aus, außer Kapitelbild.
- Neue Prüfregeln starten als WARNING, nie als ERROR (das Release-Gate blockiert bei ERROR).
- Jeder neue LLM-Schritt folgt dem Muster `tools/lib/illustration_vignette.py`: JSON-Cache, `text_sha256`, Provider `auto|none|openrouter`, Heuristik ohne API.

## Phase 0: Vorbereitung und Spikes

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 0.1 | Testbuch festlegen: `aelita` (30 Kapitel, 43 Namen) | Entscheidung in `docs/plan-editions-detail.md` vermerkt | erledigt (aelita, siehe Detailplan Phase 0) |
| 0.2 | Baseline: bestehende Tests laufen | `tests.test_book_project` und `tests.test_import_markdown_original` grün, Ergebnis notiert | erledigt (test_book_project 2 OK, test_import_markdown_original 42 OK, 03.12.2026) |
| 0.3 | Spike EPUB: eine Fußnote per Hand in einen echten Aelita-Export | `check_epub` ohne neue Fehler, `epub:type="noteref"` im Ergebnis | erledigt (Pandoc 3.9.0.2: noteref + aside epub:type=footnote, check_epub 0 Fehler) |
| 0.4 | Spike PDF: Anmerkungsblock am Kapitelende im Print-Pfad | Seitenzahl und Bundsteg-Iteration laufen durch, Block sieht sauber aus | erledigt (Spike im Scratchpad mit `export_paperback_interior`: Block `chapter-notes` auf Seite 9 im Fluss, Seitenzahl mit/ohne 87/87, keine Leerseiten, Bundsteg-Lauf 1 Pass; Einschränkung: Basis war das A5-`.pdf.html` ohne Bilder, daher Schätzwarnung 199 vs 87. Echter Lauf folgt in 4.7) |
| 0.5 | Branch anlegen (`feature/editions-module`) | Branch existiert, nichts auf `main` | erledigt (feature/editions-module) |

## Phase 1: Editions-Profil (Konfiguration)

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 1.1 | `tools/lib/edition.py`: Block `edition:` laden, validieren, Defaults | `edition_flags(meta)` liefert je Modul `enabled` und Optionen | erledigt |
| 1.2 | Reihen-Defaults in `config/edition.yaml` | Profil `klassiker-standard` definiert | erledigt |
| 1.3 | `load_export_config` reicht `edition` in `meta` durch | Export-Pfade können Flags lesen | erledigt |
| 1.4 | Tests `tests/test_edition.py` | Defaults, ungültige Werte, fehlender Block | erledigt |
| 1.5 | Backend: `GET/PUT /api/books/{id}/edition` | Schreiben erhält Kommentare in `export.yaml` | erledigt (Backend; 2 vorhandene Fehlschlaege in test_backend_api: translate_batch, auch ohne meine Aenderung) |
| 1.6 | Frontend: Seite "Edition" (Route, `navItems`, `types.ts`, `api.ts`) | Schalter je Modul, Fußnoten-Intensität, Speichern | erledigt (Seite, Typen, API, 5 vitest-Tests; Abnahme ueber API an aelita, Block geschrieben, Rest unveraendert, danach zurueckgesetzt. Sichtprobe im Browser steht aus: Zugriff auf 127.0.0.1:8000 wurde nicht freigegeben) |

## Phase 2: Buch-Analyse

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 2.1 | Schema `work/bible/book_bible.json` | Version, Kapitelhashes, Figuren, Orte, Begriffe, Kanten | erledigt (Schema in book_analysis.merge_bible; Detailplan Datenformate) |
| 2.2 | `tools/lib/book_analysis.py`: Extraktion je Kapitel per LLM | JSON-Parser, Retry, Cache je Kapitel | erledigt (build_llm_chapter, Retry 1x, Cache je Kapitel; echter Lauf noch nicht) |
| 2.3 | Heuristik ohne API (Namenszählung aus `names.yaml`) | Lauf mit `--provider none` funktioniert | erledigt (build_heuristic_chapter, provider none) |
| 2.4 | Deterministischer Merge im Code | Erstkapitel je Figur/Begriff, Kanten dedupliziert | erledigt (merge_bible deterministisch) |
| 2.5 | Abgleich mit `names.yaml` (Plan zeigen, dann anwenden) | Muster `rf_characters.plan_sync`; `visual` aus Textbelegen vorgeschlagen | erledigt (plan_names_sync, apply_names_sync, nie vorhandenes visual ueberschreiben; CLI --names plan|apply) |
| 2.6 | CLI `tools/analyze_book.py` und Dashboard-Aktion `analyze_book` | Lauf über Job-Panel mit Log | erledigt (tools/analyze_book.py, Backend-Aktion analyze_book, Panel auf der Edition-Seite mit Job-Panel; Sichtprobe im Browser steht aus) |
| 2.7 | Tests mit festen LLM-Antworten | `tests/test_book_analysis.py` | erledigt (34 Tests ohne API in tests/test_book_analysis.py, dazu Workbench-/Backend-/vitest-Tests) |
| 2.8 | Probelauf Aelita und Stichprobe durch Sebastian | Figurenliste und `visual` geprüft | läuft (alle 30 Kapitel Aelita analysiert, ca. 0,05 USD in drei Laeufen; 27 Figuren mit Status proposed in books/aelita/work/bible/, nicht committet; Sebastian gibt frei/lehnt ab per analyze_book.py --characters) |

## Phase 3: Personenverzeichnis

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 3.1 | Renderer `cast_list` aus Bible/`names.yaml`, gruppiert, spoilerfrei | Einzeiler je Figur nach Stand der Einführung | erledigt (cast_list.py; nur Figuren mit status approved, Rollen aus role_at_intro; Fallback names.yaml nur mit spoiler_free: true) |
| 3.2 | Einhängen: `render_front_matter_markdown`, `render_pdf_front_matter`, DOCX | Nur wenn `edition.cast_list.enabled` | erledigt (EPUB-Markdown, PDF-HTML, DOCX; nur scope book und Modul an; vor den Kapiteln, nach Titelei und Inhalt) |
| 3.3 | Typografie EPUB (`write_epub_css`) und Print (`print_css.py`) als erkennbar redaktioneller Block | Eigene Schrift/Rahmen | erledigt (CSS fuer EPUB, A5-PDF und Paperback; Optik nach Sichtprobe anpassbar) |
| 3.4 | Tests und Probe-Export Aelita (EPUB und PDF) | Verzeichnis sichtbar, Gate ohne neue ERROR | läuft (Probe-Export Aelita mit 13 freigegebenen Figuren, 14 abgelehnt (Tiere, Monde, Sagenfiguren, Funktionsbezeichnungen); EPUB und Paperback ohne Warnungen; Sichtprobe durch Sebastian offen) |

## Phase 4: Fußnoten

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 4.1 | Schema `work/enrichment/<stil>/NNN.json` | Felder `id, scene, paragraph, phrase, note, type, status` | erledigt (EnrichmentFile in tools/lib/enrich_footnotes.py, work/enrichment/<stil>/NNN.json) |
| 4.2 | Generator `tools/lib/enrich_footnotes.py` | Vier Typen, Verbote, höchstens 40 Wörter, Spoilerlimit, Dedupe über Bible | erledigt (build_llm_footnotes, vier Kategorien, Verbote, Spoilerlimit: nur dieses Kapitel, Dedupe: bereits erklaerte Begriffe im Prompt und buchweit beim Einhaengen) |
| 4.3 | Validator mit Retry | Phrase genau einmal im Absatz, Wortlimit, Typ gesetzt, kein Duplikat | erledigt (validate_footnotes + 1 Retry mit Fehlermeldung) |
| 4.4 | Intensität leicht/mittel/dicht | Obergrenze Noten je 1000 Wörter je Stufe | erledigt (note_cap: 1/3/6 je 1000 Woerter, mindestens eine Stufe) |
| 4.5 | CLI `tools/enrich_chapter.py` und Dashboard-Aktion `enrich` | `--dry-run`, `--overwrite`, Kapitelbereich | erledigt (`tools/enrich_chapter.py` mit `--dry-run`/`--overwrite`/Kapitelbereich, Dashboard-Aktion `enrich`) |
| 4.6 | Export-Einhängung für EPUB/Markdown | Nur `approved`; buchweit eindeutige Ids | erledigt (`footnote_plan_for_export`, nur `approved`, buchweite Nummerierung; EPUB-Teilung je Kapitel auch bei Buchgruppen) |
| 4.7 | PDF: Anmerkungen am Kapitelende | Abschnitt "Anmerkungen", buchweite Nummerierung | erledigt (Block `chapter-notes` am Kapitelende im PDF/Paperback) |
| 4.8 | DOCX: Anmerkungsliste am Kapitelende | Kein Absturz, lesbar | erledigt (Anmerkungsblock am Kapitelende in DOCX) |
| 4.9 | Optionales Glossar am Buchende | Alle Begriffe, wenn `glossary: true` | erledigt (Glossar nur mit `glossary: true`) |
| 4.10 | Review-Regeln als WARNING; Zeichenprüfung kennt Noten | Muster `review_appendix_text` | teilweise (Noten-Warnungen als Textliste in `check_enrichment` und `notes_view`, Export-Warnungen in `edition_pipeline`; keine eigene WARNING-Stufe in `review_checks.py`) |
| 4.11 | Tests und Probelauf: Aelita, 3 Kapitel; Stichprobe durch Sebastian | Noten gelesen, Quote geprüft | erledigt (`tests/test_footnote_export.py`, `test_enrich_footnotes.py`, `test_enrich_chapter.py`; Probelauf an Aelita und Peter I) |

## Phase 5: Dashboard: Vorschau und Freigabe

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 5.1 | Endpunkte: Liste, Lesen, Schreiben von `work/enrichment/` | Statusänderung wird gespeichert | erledigt (`/api/books/{id}/edition/notes`, `notes-all`, `notes/{chapter}` GET und PUT) |
| 5.2 | Kapitelansicht: Text mit markierten Anker-Stellen und Noten | Pro Kapitel erreichbar | erledigt (Kapitelansicht mit markierter Ankerstelle, `EditionWizard.tsx`, `NotesList.tsx`) |
| 5.3 | Freigeben, ablehnen, bearbeiten je Eintrag; Sammel-Freigabe | Export nimmt nur `approved` | erledigt (je Note freigeben/ablehnen/bearbeiten, Sammelfreigabe auch buchweit) |
| 5.4 | Auslösen und Fortschritt im Job-Panel (Analyse, Anreicherung) | Läuft über `/api/jobs` | erledigt (Analyse und Anreicherung ueber `/api/jobs`) |
| 5.5 | Export-Seite zeigt aktive Module und Anzahl freigegebener Einträge | Vor dem Export sichtbar | teilweise (Stufe Export auf der Edition-Seite zeigt aktive Module, Zahl freigegebener Noten und Warnungen; die Export-Seite selbst nicht) |
| 5.6 | Frontend-Tests (vitest) und Backend-Tests | `api.test.ts` erweitert, `tests/test_backend_api.py` | erledigt (`api.test.ts`, `tests/test_backend_api.py`) |

## Phase 6: Beziehungskarte (SVG)

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 6.1 | Kanten und Gruppen aus Bible, Freigabe in der Namen-Seite | Beziehungen editierbar | offen |
| 6.2 | `tools/lib/relation_map.py`: Layout und SVG-Ausgabe | Schwarz auf Weiß, höchstens 14 Figuren, Zentrum plus Ring, spoilerfrei; Schrift kommt vom Buch | erledigt |
| 6.3 | Einbindung EPUB (SVG mit PNG-Fallback) und PDF | SVG in EPUB (Pandoc) und PDF/Paperback inline, PNG per PyMuPDF in DOCX, immer mit Textliste; nach den Figurenkarten | erledigt |
| 6.4 | Vorschau im Dashboard | SVG sichtbar | offen |
| 6.5 | Test an Aelita und Peter I | Keine überlappenden Beschriftungen (Kollisionsprüfung, `tests/test_relation_map.py`); Sicht in Peter I geprüft | erledigt |

## Phase 7: Figurenkonsistenz in Kapitelbildern

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 7.1 | `visual` für Hauptfiguren gefüllt und freigegeben | Aus 2.5, in Namen-Seite geprüft | erledigt (`visual` je Person in der Namen-Seite editier- und freigebbar; Peter I 47, Aelita 8 gefuellt) |
| 7.2 | Referenz-Test: `--image` gegen reinen Text (3 Figuren, 4 Kapitel) | `tools/figure_reference_test.py`, `gpt_image_2_6`, 1k, medium, 11 Bilder = 11 Credits; Vergleichsblatt `books/peter-i-buch-01/work/figure-test/vergleich.html`; Entscheidung Sebastian steht aus | Test erledigt, Entscheidung offen |
| 7.3 | Bei Gewinn: Figurenkarten erzeugen und in `higgsfield.reference_images` führen | Je Figur ein Referenzbild unter `books/<id>/assets/figures/<name>.png` (`tools/figure_cards.py`, `tools/lib/figure_cards.py`). Abweichung: statt der festen Liste `reference_images` (gilt für jedes Bild) werden nur die Karten der Figuren aus der Vignette angehängt, höchstens 3, mit Satz „Bild n ist Name" im Prompt. Aktiv mit `--figure-cards` oder `higgsfield.figure_cards: true` (Peter I: Karten Peter, Sofja, Alexei vorhanden, Schalter nicht gesetzt) | erledigt |
| 7.4 | Dashboard-Schalter Referenzbild je Figur (Bilder-Seite) | Nur wenn 7.3 beschlossen | offen |

## Phase 8: Zeit-Zitat und Kontextseite (optional, nur auf Beschluss)

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 8.1 | Kuratierte `work/mottos.yaml` (Text, Quelle, Jahr, Gemeinfrei-Beleg) und Einhängen vor der Kapitelüberschrift | Nur Einträge aus der Datei | erledigt (2026-12-04) |
| 8.2 | Kontextseite: Generator mit festen 3 Absätzen, Validator 1100–1450 Zeichen | Nur `approved` | erledigt (2026-12-04) |
| 8.3 | Layout: Print eigene Seite, EPUB abgesetzter Block | Redaktionelle Typografie | erledigt (2026-12-04), Sichtprobe offen |

## Phase 9: Abschluss

| Nr. | Unterpunkt | Ergebnis / Abnahme | Status |
|---|---|---|---|
| 9.1 | KDP-Beschreibung aus aktiven Flags (`rf_metadata.py` / `kdp_mapping.py`) | Text nennt nur tatsächlich vorhandene Module | offen |
| 9.2 | Dokumentation: README, AGENTS.md, HANDOVER | Neuer Abschnitt "Editions-Module" | erledigt (README "Editions-Module", AGENTS.md "Editions-Module", HANDOVER Session 2026-12-03/05) |
| 9.3 | Pilot Aelita: komplette Edition, EPUB-Check, Kindle Previewer | Sebastian gibt frei | offen |
| 9.4 | Pilot Peter I | Wie 9.3 | offen |
