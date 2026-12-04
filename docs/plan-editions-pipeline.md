# Plan: Editions-Pipeline (Phase 4 Rest, Phase 5, Pilot)

Stand: 2026-12-04. Branch `feature/editions-module`, kein Push, nichts auf `main`.
Grundlage: Review durch Opus gegen den Code, eingearbeitet in den vereinbarten Plan.
Status je Punkt: `[ ]` offen, `[~]` in Arbeit, `[x]` erledigt (mit Commit).

Ziel: Ein neues Buch wird im Dashboard in Stufen für die Edition vorbereitet
(Fußnoten, Personenverzeichnis, weitere Module), mit menschlichen Freigaben und
Kostenanzeige vor jedem KI-Lauf. Aelita bleibt Referenzbuch; danach Pilot an einem zweiten Buch.

## Feste Regeln

- Nie auf `main`, kein Push, pro Phase ein Commit mit grünen Tests.
- `books/*/source/` und `work/scenes/` nie anfassen. Zusätze liegen in `work/enrichment/` und `work/bible/`, Anhängen erst beim Export.
- KI-Texte nur mit Status `approved` im Buch. Neue Prüfregeln starten als WARNING.
- Teure Calls nur mit Dry-Run, vorher Kosten schätzen und fragen.
- PDF: Fußnoten nur am Kapitelende. EPUB: echte Pop-up-Fußnoten über Pandoc. Jedes Modul pro Buch schaltbar.

## Entscheidungen

| Nr | Frage | Stand |
|---|---|---|
| E1 | `work/bible/` und `work/enrichment/` auf dem Feature-Branch versionieren? Empfehlung: ja, sie enthalten die menschlichen Freigaben | offen (Sicherung der Aelita-Bibel vorab angelegt) |
| E2 | Welches Buch ist das zweite Pilotbuch? Bei `structure_groups` liegen EPUB-Noten am Ende der Gruppendatei | offen |
| E3 | Preisquelle für Kostenschätzung: `price_in_usd_per_mtok` / `price_out_usd_per_mtok` in `config/models.yaml` mit Stand-Datum (Empfehlung) | Empfehlung wird umgesetzt, sofern nicht widersprochen |

Ohne Nachfrage entschieden: Plan als Parameter an die Renderer (Szenen bleiben unverändert); Glossar nur aus freigegebenen Noten;
`provider=auto` heißt „Cache, sonst Heuristik“; freigegebene oder bearbeitete Noten sind gegen `--overwrite` geschützt;
keine Job-Orchestrierung im Backend (das Frontend startet die nächste Stufe); Schätzung synchron statt als Dry-Run-Job;
Anmerkungstitel im PDF als `<p>`, nicht als Überschrift.

## Phase 4: Fußnoten fertigstellen

- [x] **4.5 Härtung des Kerns** (erledigt; Titel von `notes_html` bleibt bis 4.10 `<h2>`) (`tools/lib/enrich_footnotes.py`, Tests)
  - Atomares Schreiben (tmp, dann replace). Kaputte JSON löst `EnrichError` aus, kein stilles `None`.
  - Phrasen gelten nur an Wortgrenzen (Validator, Plan, Einfügung).
  - `build_footnote_plan(output_root, …)` statt `base_dir`.
  - Feld `edited`; freigegebene oder bearbeitete Noten bleiben bei `--overwrite` und beim Ersatz der Heuristik erhalten, solange die Phrase gültig ist.
  - Notentext wird für Markdown maskiert.
  - `known_terms` enthält Phrasen nicht abgelehnter Noten früherer Kapitel.
  - Tests: Teilwort, kaputte Datei, Erhalt bei Overwrite, Maskierung, `enrich_chapters` mit Fake-Client (Cache, Wiederaufnahme).
- [x] **4.6 Härtung der Analyse** (erledigt; Sicherung `books/aelita/work/bible_backup_2026-12-04/`) (`book_analysis.py`, `analyze_book.py`)
  - Merge der Bibel immer über alle Kapitel-Caches (Teil-Analyse darf nichts löschen).
  - Atomares Schreiben, auch bei `--characters`.
  - Test: Volllauf, dann `--chapter 005`, Figurenzahl und Status bleiben gleich.
  - Vorher Sicherung der Aelita-Bibel (E1).
- [x] **4.7 CLI `tools/enrich_chapter.py`** (erledigt; `--missing` entfällt: ohne `--overwrite` werden vorhandene Dateien ohnehin übersprungen; Preise in `config/models.yaml`, Aelita 30 Kapitel: Richtwert 0,017 USD, höchstens 0,034 USD)
  - Flags: `--book --style --chapter/--from/--to --provider --model --intensity --dry-run [--json] --overwrite --missing --status list|approve|reject --ids/--all --check`.
  - Intensität per Default aus `export.yaml`. Dry-Run liefert Aufrufe, Tokens (inkl. Ausgabe und Retry) und, falls Preis bekannt, USD.
  - `--status` und `--check` nicht mit Generierung kombinierbar.
- [x] **4.8 Backend-Aktion `enrich`** (erledigt; Frontend schickt `allow_paid_llm` nach Bestätigungsdialog) (`workbench_api.py`, `main.py`)
  - Kapitel per Regex `^\d{3}[a-z]?$`, Stil gegen vorhandene Stile prüfen (400 bei `../`).
  - `provider=openrouter` verlangt `allow_paid_llm: true` (auch für `analyze_book`).
- [x] **4.9 Export EPUB/Markdown** (erledigt; Pandoc-Test bestätigt `epub:type="noteref"`, `check_epub` ohne Fehler; bei `structure_groups` liegen EPUB-Noten am Ende der Gruppendatei, siehe E2)
  - Plan einmal in `main()` bauen (nur bei aktivem Modul), als Parameter an alle Renderer.
  - Dry-Run nennt die Zahl der Noten. Test mit Pandoc: `epub:type="noteref"`, `check_epub` ohne Fehler.
  - Modul aus: Ausgabe byte-gleich wie bisher.
- [x] **4.10 PDF: Anmerkungen am Kapitelende** (erledigt bis auf die Chromium-/Paperback-Sichtprobe; die läuft in 4.14 mit echten Noten)
  - `<section class="chapter-notes">` im Kapitel, Titel als `<p>`, durchlaufende Nummerierung, CSS (`break-inside`, `orphans`, `widows`).
  - Paperback-Lauf Aelita: keine neuen Leerseiten, Bundsteg-Iteration läuft durch.
- [x] **4.11 DOCX**: hochgestellte Ziffern, Absatz „Anmerkungen“ mit Liste am Kapitelende.
- [x] **4.12 Glossar**: nur bei `glossary: true`, nur freigegebene Noten, nach den Anhängen.
- [x] **4.13 Warnungen und Manifest** (Plan ist falsch, solange nichts freigegeben ist; Kyrillisch nur Hinweis, Ausnahme `type: foreign`; Manifest-Feld `footnotes`): `check_enrichment` beim Export, `footnotes: {applied, skipped, stale_chapters, warnings}` im Manifest, Warnung bei Kyrillisch in Noten, alles WARNING.
- [x] **4.14 Probelauf Aelita (3 Kapitel)** (2026-12-04, Kosten ca. 0,002 USD). 16 Noten vorgeschlagen, davon 6 freigegeben, 10 abgelehnt (Wörterbuchbegriffe, erfundene Erklärungen wie „Shdanowskaja-Ufer“ oder „russischen Augen“). EPUB: 6 `noteref`/`footnote`-Paare, `check_epub` ohne Fehler. Paperback: 189 Seiten, keine Leerseiten, Anmerkungen am Kapitelende mit durchlaufender Nummer, Glossar auf Seite 187. Befund: Die KI erfindet gelegentlich Erklärungen; die Freigabe ist zwingend. Prompt-Härtung offen (siehe Phase 5, Stufe 6).
- [x] 4.15 (neu) Prompt-Härtung: Prompt verbietet Vermutungen, Wörterbuchbegriffe, Figurennamen und verlangt „lieber weniger“; Validator verwirft spekulative Noten (fiktiv, vermutlich, der Autor …), Phrasen über 4 Wörter und Phrasen mit Figurennamen aus der Bibel (nicht abgelehnte). Offline gegen die 16 Probe-Noten geprüft: nur 2 der 10 schlechten fallen deterministisch weg (Los, „russischen Augen“); die übrigen hängen am Prompt und an der Freigabe. Ein echter Gegenlauf (ca. 0,002 USD) steht aus.: erst Dry-Run mit Kostenangabe, Go von Sebastian abwarten, dann Lauf, Freigabe, Export EPUB/PDF/Paperback, Stichprobe.

**Commit-Gate Phase 4:** `test_enrich_footnotes`, `test_enrich_chapter`, `test_book_analysis`, `test_export_manuscript`, `test_print_export`, `test_workbench_api`, `test_edition`, `test_cast_list`, `test_book_project` grün; `test_backend_api` bis auf die zwei bekannten `translate_batch`-Fehler.

## Phase 5: Stufenanzeige „Edition vorbereiten“

Stufen: 1 Profil, 2 Analyse, 3 Figuren prüfen, 4 Namen, 5 Fußnoten, 6 Noten prüfen, 7 Export.

- [x] **5.1 Backend-Grundlagen** (`tools/lib/edition_pipeline.py`): Validierung `style`/`chapter`, Job-Sperre pro Buch für analyze_book/enrich/export (409, auch für alle schreibenden Freigabe-Endpunkte), synchroner Endpunkt `POST …/edition/estimate` (Dry-Run, kein Netzwerk).
- [x] **5.2 Stufenzustand**: `GET …/edition/stages` (done/todo/blocked/stale/skipped aus Dateien; Berechnung Aelita 30 Kapitel ca. 80 ms, Endpunkt gesamt ca. 270 ms inkl. `load_books`).
- [x] **5.3 Figuren-Endpunkte** (`tools/lib/edition_review.py`): `GET/PUT …/bible/characters`, atomar, Revision (409 bei veraltetem Stand), „alle übrigen freigeben“, Warnmarken (kein Rollenhinweis, Aussehen ohne Beleg, Name auch als Begriff/Ort).
- [x] **5.4 Namen plan/apply**: `GET …/edition/names-plan`, `POST …/edition/names-apply` mit Plan-Hash (409 bei veraltetem Plan). Abweichung: `write_names` schreibt die Datei neu (Kommentare gehen verloren, wie bei allen bisherigen Schreibern); stattdessen entsteht vorher `names.yaml.bak`.
- [x] **5.5 Enrichment-Endpunkte**: `GET …/edition/notes`, `GET/PUT …/edition/notes/{kapitel}`: Status, Text/Typ (setzt `edited`), Sammelfreigabe; Freigabe und Bearbeitung laufen durch den Validator (nichts wird gespeichert, wenn er ablehnt); Kapitel nur aus der Kapitelliste, Schreiben nur unter `work/enrichment/<stil>/`.
- [x] **5.6 Gerüst Stufenanzeige + Stufen 1, 2, 7** (`EditionWizard.tsx`, ersetzt das alte Analyse-Panel): Kostenschätzung und Bestätigungsdialog vor jedem OpenRouter-Lauf; nach Jobende öffnet sich die nächste offene Stufe (keine automatische Kette bezahlter Läufe).
- [x] **5.7 Stufe 3 Figuren prüfen**: Warnmarken, „Alle übrigen freigeben“ mit Bestätigung.
- [x] **5.8 Stufe 4 Namen**: Plan als Tabelle, Anwenden mit Bestätigung.
- [x] **5.9 Stufen 5/6 Fußnoten und Noten prüfen**: Kosten zuerst, Kapitelübersicht, Kapitelansicht mit Absatzkontext, Freigabe/Ablehnung/Bearbeitung, veraltete Kapitel markiert (`--missing` entfällt, siehe 4.7). Sichtprobe der Notenansicht steht aus (Aelita hat das Modul aus).
- [x] **5.10 Stufe 7 Export**: Zahl freigegebener Noten und Figuren, Warnung bei aktivem Modul ohne Freigaben, Link zur Exportseite. Die eigentliche Exportseite bleibt unverändert.
- [~] **5.11 Tests und Sichtprobe**: `api.test.ts`, `editionStages.test.ts`, `test_edition_pipeline.py`, `test_edition_review.py`, `test_backend_api.py` grün (796 Python-, 39 Frontend-Tests, Build ok). Browser-Sichtprobe Aelita: Stufen 1 bis 4 und Kostenschätzung geprüft; gemeinsame Sichtprobe mit Sebastian steht aus.

**Commit-Gate Phase 5:** Gate Phase 4 plus `test_dashboard_jobs`, `npm run test`, `npm run build`.

## Phase 8 (umgesetzt am 2026-12-04): Kontextseite und Zeit-Zitat

- [x] **8.1 Zeit-Zitat** (`tools/lib/edition_extras.py`): Zitate nur aus der kuratierten Datei `work/mottos.yaml` (`mottos:` Liste mit `chapter`, `text` bis 300 Zeichen, `source`, `year`, `public_domain`-Beleg). Eintrag mit Lücke oder doppeltes Kapitel wird nicht gedruckt und als Warnung gemeldet. Es gibt keinen KI-Lauf für Zitate.
- [x] **8.2 Kontextseite**: je Kapitel `work/enrichment/<stil>/context/NNN.json` (drei Absätze Zeitfenster / Genauer hingeschaut / Zum Weiterdenken, 1100–1450 Zeichen, Validator, ein Retry mit den Fehlern). Die KI liefert Vorschläge (`proposed`); freigegeben wird nur, was den Validator besteht. Freigegebene oder bearbeitete Seiten werden nie überschrieben. CLI `tools/enrich_context.py` (--dry-run, --status, --check), Job `enrich_context` (Kostenfreigabe Pflicht), Schätzung `step: context`.
- [x] **8.3 Layout**: nach der Kapitelüberschrift (EPUB: Pandoc teilt an der H1, davor läge der Block im Vorkapitel). Zitat zentriert kursiv; Kontextseite gerahmt, serifenlos, mit Seitenumbruch danach (PDF/Paperback per eingebettetem CSS, EPUB-CSS, DOCX mit Rahmen). Ohne Modul oder Daten bleibt der Export unverändert; Manifest-Eintrag `extras`.
- [x] **8.4 Dashboard**: neue Stufen 7 (Kontextseiten: Kostenvorschau, Kapitelliste, Prüfseite mit Zeichenzähler, Freigabe) und 8 (Zeit-Zitate: Tabelle mit Pflichtfeldern); Export ist jetzt Stufe 9. Endpunkte `…/edition/context[/{kapitel}]`, `…/edition/mottos`.
- [x] **Beifang (Nutzerhinweise)**: Fußnotenmarker mit Abstand (PDF/EPUB-CSS); EPUB-Notenblock steht direkt hinter dem Kapiteltext statt hinter dem Bild des nächsten Kapitels auf eigener Seite; Hauptfigur-Markierung und eigener Listentext je Figur (Bibel-Felder `main`, `cast_text`, Gruppe „Hauptfiguren“ steht im Personenverzeichnis zuerst, Handpflege übersteht neue Analysen).
- [ ] **Offen**: Sichtprobe PDF/EPUB mit echten Kontextseiten (Aelita: noch keine erzeugt, KI-Lauf wartet auf Kostenfreigabe); Zitate für Aelita muss der Nutzer aus gemeinfreien Quellen liefern.

## Beifang 2026-12-04: Live-Modellauswahl

- `tools/lib/models_live.py` holt die OpenRouter-Modellliste live (`GET /api/models/live`, `?refresh=true`): nur Textmodelle ohne `:batch`, Anbieter-Allowlist, höchstens 20 USD je Mio. Tokens, jünger als 12 Monate, 1 h Cache unter `var/cache/` mit Fallback auf den alten Stand. Die Kostenschätzung nimmt Preise notfalls aus diesem Cache.
- Dashboard, Seite **Modelle** (nach dem Vorbild NovelWriter): lange Live-Liste mit Filtern (Suche, Anbieter, Ausgabepreis, Kontext, Sortierung); daraus eine Kurzliste (höchstens 8) und ein Standard je Thema (Analyse, Fußnoten, Kontextseiten). In der Edition wählt man je Buch und Thema nur noch aus der Kurzliste; Rangfolge Buchwahl, Standard, Standardmodell des Schritts. Gespeichert persönlich in `var/model-selection.json` (`lib/model_selection.py`, `GET/PUT /api/model-selection`). Modell-IDs werden serverseitig nur auf Syntax geprüft (kein Preis- oder Anbieter-Limit; das gilt nur für die Live-Liste).
- `OpenRouterClient.for_structured(model)` schaltet Reasoning ab und fällt auf `low` zurück, wenn ein Modell es verlangt.
- Messung Kapitel 003 (Kontextseite): `gemini-2.5-flash-lite` 1870/1875 Zeichen (zu lang), `gemini-3.5-flash-lite` 1441 (gültig, knapp), `claude-haiku-5.5` 1526 (zu lang, Wiederholung), `claude-sonnet-5.5` 1243 (gültig, konkret, ca. 0,014 USD).

## Review 2026-12-04 (Opus): behoben

- K1: Die Heuristik ersetzt nie mehr eine vorhandene KI-Analyse (nur Heuristik -> KI oder `--overwrite`); Regressionstest.
- W1: `mottos.yaml` wird bei unlesbarer/falsch geformter Datei nicht überschrieben; vor jedem Schreiben entsteht `mottos.yaml.bak`.
- W2: Prüfen und Starten gesperrter Jobs unter einem Lock (`_JOB_START_LOCK`).
- W3: `merge_bible` ordnet Freigaben, Hauptfigur und Verzeichnistext bei ID-Wechsel über Name/Alias zu; verschwundene, gepflegte Figuren bleiben als `orphaned` mit Warnung.
- W4: `PUT /api/books/{id}/edition` verlangt `revision` (409 bei Konflikt), prüft die Job-Sperre und schreibt atomar.
- W5: Standardmodell der Kontextseiten ist `google/gemini-3.5-flash-lite`.
- Offen aus dem Review: G1–G11 (siehe Bericht), Checkliste Phase 4/5 auf „erledigt“ angleichen.

## Phase P: Pilot zweites Buch

- [ ] **P.1** Buch wählen (E2), Gruppen und fremdsprachige Stellen prüfen.
- [ ] **P.2** Alle Stufen 1 bis 7 nur über das Dashboard, Kosten vorab freigeben.
- [ ] **P.3** `check_epub`, Kindle Previewer, Paperback-Report, gemeinsame Review.

## Top-Risiken

1. Verlust der Freigaben (Teil-Analyse, kaputte JSON, Overwrite, nicht versionierte Bibel).
2. Kosten (keine Preisdaten, Ausgabe und Retry nicht geschätzt, parallele Läufe).
3. Falsch gesetzte Marker (Teilwörter, Markdown im Notentext, veraltete Texte).
4. Satzspiegel im Paperback (Seitenzahl, Bundsteg, Lesezeichen).
5. Backend-Sicherheit bei neuen Schreib-Endpunkten (Pfadvalidierung).
