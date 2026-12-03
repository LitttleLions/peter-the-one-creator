# Editions-Module: Detailplan

Stand: 2026-12-03. Zielort im Repo: `docs/plan-editions-detail.md`. Die Nummerierung `P.U` entspricht `docs/plan-editions-checkliste.md`. Aussagen zum Code stammen aus einer Lektüre von `main` (`cc470a4`); Zeilennummern sind bewusst weggelassen, die Funktionsnamen genügen.

## Entscheidungen von Sebastian (3.12.2026)

- PDF-Fußnoten stehen nur hinten (am Kapitelende), nicht am Seitenfuß. Grund: Chromium ignoriert `float: footnote` (getestet mit Chromium 158); im EPUB funktionieren echte Pop-up-Fußnoten über Pandoc (getestet mit Pandoc 3.1.3).
- Jedes Modul ist pro Buch an- oder abschaltbar.
- Erst bauen, dann an echten Büchern testen und gemeinsam die Ergebnisse prüfen; Rahmen und Optik der Fußnoten ergeben sich aus dem Test.

## Architektur in einem Absatz

Die Pipeline schreibt Szenen als Dateien (`work/scenes/de/<stil>/NNN/scene-NN.md`) und setzt sie erst im Export zusammen (`collect_chapter` in `tools/export_manuscript.py`). Dort setzen wir an: Zusatzdaten liegen getrennt in `work/enrichment/<stil>/NNN.json` und `work/bible/book_bible.json` und werden in `render_export_markdown` (EPUB/Markdown), `render_pdf_html` (PDF) und `write_docx` eingehängt. Das Review-Gate (`preflight_review_gate`, `tools/lib/review_checks.py`) prüft weiter nur die Szenen. Gesteuert wird alles über den neuen Block `edition:` in `export.yaml` und das Dashboard (`webapp/backend/main.py`, `webapp/frontend/src/App.tsx`).

## Datenformate

### `export.yaml`

```yaml
edition:
  profile: klassiker-standard
  modules:
    chapter_image:   { enabled: true }
    footnotes:       { enabled: true, intensity: medium, print_mode: chapter_end, glossary: false }
    cast_list:       { enabled: true }
    relation_map:    { enabled: false }
    character_cards: { enabled: false }
    epigraph:        { enabled: false }
    context_page:    { enabled: false }
    map:             { enabled: false }
```

`intensity`: `light | medium | dense`. Fehlt der Block, gelten die Werte aus `config/edition.yaml`, und alle Module außer `chapter_image` sind aus.

### `work/bible/book_bible.json`

```json
{
  "version": 1,
  "book_id": "aelita",
  "chapters": { "001": { "text_sha256": "…" } },
  "characters": [
    { "id": "los", "name": "Mstislaw Sergejewitsch Los", "aliases": ["Los"],
      "group": "Erdenmenschen", "first_chapter": "001",
      "role_at_intro": "Ingenieur und Erfinder des Raumschiffs",
      "appearance_evidence": [ { "chapter": "001", "paragraph": 12, "quote": "…" } ] }
  ],
  "places": [ { "id": "…", "name": "…", "first_chapter": "…", "movement": true } ],
  "terms":  [ { "id": "werst", "term": "Werst", "first_chapter": "003", "first_paragraph": 5, "kind": "unit" } ],
  "relations": [ { "from": "los", "to": "aelita", "type": "liebt", "chapter": "012" } ],
  "map_recommended": false
}
```

Die Bible ist eine Arbeitsdatei. Die Wahrheit für Schreibweisen bleibt `names.yaml`.

### `work/enrichment/<stil>/NNN.json`

```json
{
  "version": 1, "chapter": "003", "style": "stil-03-branderson",
  "text_sha256": "…", "source": "openrouter", "model": "…",
  "footnotes": [
    { "id": "fn_003_01", "scene": 1, "paragraph": 4, "phrase": "Werst",
      "note": "Russisches Wegemaß, etwa 1,07 km.", "type": "unit",
      "status": "proposed" }
  ]
}
```

- `paragraph` zählt 1-basiert die Absätze der Szene nach `clean_scene_markdown`, getrennt an Leerzeilen.
- `type`: `foreign | archaic | history | culture | unit`.
- `status`: `proposed | approved | rejected`. Der Export nimmt nur `approved`.
- Ändert sich der Szenentext (`text_sha256`), meldet das Dashboard die Datei als veraltet; es überschreibt nichts automatisch.

## Phase 0: Vorbereitung

- 0.1 Testbuch `aelita`: klein (30 Kapitel), schon mit Bildern, Anhang und Namen. Zweites Pilotbuch später `peter-i-buch-01`.
- 0.2 Tests laufen mit dem Venv-Python laut AGENTS.md (`.\.venv\Scripts\python.exe -m unittest tests.test_book_project`). Ergebnis in die Checkliste.
- 0.3 EPUB-Spike: Markdown mit `[^fn_x]` durch `write_epub` schicken, Ergebnis mit `check_epub` prüfen. Erwartung (vorab getestet): Pandoc erzeugt `epub:type="noteref"` und `<aside epub:type="footnote">` je Kapiteldatei.
- 0.4 PDF-Spike: in `render_pdf_html` pro Kapitel einen Abschnitt `<section class="chapter-notes">` ergänzen und prüfen, dass `tools/lib/print_pdf.py` (Bundsteg-Iteration, Folios) damit stabil durchläuft und der Block nicht allein auf einer Seite hängen bleibt.

## Phase 1: Editions-Profil

- 1.1 `tools/lib/edition.py`: `load_edition(meta) -> dict`, `edition_flags(meta)`, `module_enabled(meta, name)`. Unbekannte Module oder Werte: klare Fehlermeldung. Keine Abhängigkeit von Streamlit oder FastAPI.
- 1.2 `config/edition.yaml`: Profil `klassiker-standard` (Fußnoten medium, Personenverzeichnis an, Rest aus).
- 1.3 `load_export_config` (`tools/export_manuscript.py`): `meta["edition"] = data.get("edition") or {}`, danach durch `load_edition` normalisieren. Die drei Exportpfade lesen nur `edition_flags`, nie die Rohdaten.
- 1.5 Backend: `GET /api/books/{id}/edition` und `PUT`. Schreiben nach dem Muster von `api_book_settings_update` und den `_write_*_preserving_yaml`-Helfern, die Kommentare in `export.yaml` erhalten. Nur den Block `edition:` anfassen.
- 1.6 Frontend: neuer Eintrag in `navItems` (`label: "Edition"`, `path: "edition"`), Seite mit einer Karte je Modul (Schalter, Optionen, kurzer Hilfstext), Kommandovorschau nach vorhandenem Stil (`command-preview`). Typen in `types.ts`, Aufrufe in `api.ts`.

Abnahme: Schalter setzen, Seite neu laden, `export.yaml` zeigt den Block, Kommentare und übrige Einträge sind unverändert.

## Phase 2: Buch-Analyse

Idee: je Kapitel extrahieren, im Code zusammenführen. Kein Volltext-Call (günstiger, prüfbar, keine Kontextgrenze bei langen Büchern wie `pharao`).

- 2.2 `tools/lib/book_analysis.py`. Pro Kapitel ein Aufruf mit den DE-Szenen des Stils (Quelle der Wahrheit für die Ausgabe) und den Namen aus `names.yaml`. Antwort: JSON mit Figuren (Name, Aliase, Gruppe, Rolle bei Einführung, wörtliche Aussehensbelege mit Absatznummer), Orten, erklärungsbedürftigen Begriffen (Art, Absatz), Beziehungen. Client: `OpenRouterClient` aus `tools/lib/openrouter_client.py`, Provider-Auswahl wie in `illustration_vignette.normalize_provider`. Antwort-JSON mit der vorhandenen `_extract_json`-Logik des Vignetten-Moduls oder einer geteilten Kopie lesen. Cache je Kapitel in `work/bible/chapters/NNN.json` mit `text_sha256`.
- 2.3 Heuristik: Namenszählung über `names.yaml` wie `character_visual_lines` in `tools/generate_illustration.py`. Liefert Erstkapitel und Häufigkeit, aber keine Belege oder Kanten.
- 2.4 Merge: Figuren über Alias-Zuordnung zusammenführen, `first_chapter` = kleinste Kapitelnummer, Begriffe nur beim ersten Auftreten behalten (Dedupe-Regel für Fußnoten), Kanten ohne Doppelte.
- 2.5 Abgleich: erst Plan anzeigen, dann anwenden, nach dem Muster `plan_sync`/`apply_sync` in `tools/lib/rf_characters.py`. `visual` nur füllen, wenn leer oder auf ausdrücklichen Wunsch. Schreiben ohne Verlust von Kommentaren in `names.yaml`.
- 2.6 CLI `tools/analyze_book.py --book <id> [--style] [--chapter] [--provider] [--dry-run] [--overwrite]`. Aktion `analyze_book` im Backend: Feld in `ActionPlanRequest` (bestehende Felder `chapter`, `provider`, `model`, `dry_run`, `overwrite` wiederverwenden), Zweig in `_build_action_command`, `build_analyze_command` in `tools/lib/workbench_api.py`, Eintrag in `_background_job_metadata`.
- 2.7 Tests mit festen Antworten (kein API-Aufruf): Parser, Merge, Dedupe, Abgleichplan, Staleness durch `text_sha256`.
- 2.8 Probelauf Aelita. Sebastian prüft Figuren, Gruppen und `visual`.

Risiken: Figurennamen in Übersetzungen sind uneinheitlich (Aliase!), Spoiler in `role_at_intro` (nur Stand bei Einführung zulassen und im Prompt erzwingen).

## Phase 3: Personenverzeichnis

- 3.1 `tools/lib/cast_list.py`: gruppierte Liste (Gruppe, Name, Kosenamen, ein Satz Rolle bei Einführung). Quelle: Bible (`role_at_intro`, `group`) plus `names.yaml` (Schreibweise). Ohne Bible: Fallback nur Name und `note` aus `names.yaml`, wenn `note` spoilerfrei markiert ist, sonst Hinweis im Log und kein Eintrag.
- 3.2 Einhängen hinter der Titelei. EPUB: Abschnitt mit Anker `#personenverzeichnis`, Link aus dem Inhaltsverzeichnis. PDF: `render_pdf_front_matter` plus Print-Report prüfen (Frontmatter-Fülle). DOCX: einfache Absatzliste.
- 3.3 Typografie: sofort als redaktioneller Service erkennbar (eigene Schrift oder feiner Rahmen), in `write_epub_css` und `tools/lib/print_css.py`, analog zu `.appendix`.
- 3.4 Tests: Renderer rein funktional testen, Export von Aelita ansehen.

## Phase 4: Fußnoten

- 4.2 Generator `tools/lib/enrich_footnotes.py`. Prompt-Regeln:
  - Vier Pflichtkategorien: Fremdsprachiges (kurze Übersetzung), veraltete Wörter und Regionalismen (alte Maße, Währungen mit heutiger Einordnung), historische Personen, Orte, Ereignisse (höchstens 1–2 Sätze), Bildungs- und Kulturanspielungen, soweit für die Szene nötig.
  - Verbote: keine Wörterbuchbegriffe, keine Spoiler, keine Aufsätze, höchstens 40 Wörter je Note.
  - Dedupe: nur Begriffe, deren `first_chapter`/`first_paragraph` in der Bible auf diese Stelle zeigt.
  - Spoilerlimit: Der Prompt nennt "Leser kennt nur die Kapitel 1 bis N". Es werden nur diese Kapitel (oder deren Zusammenfassung aus der Bible) übergeben, nie spätere.
  - Ausgabe als JSON mit `scene`, `paragraph`, `phrase`, `note`, `type`. Es darf nichts erfunden werden, wenn sich die Erklärung nicht sicher belegen lässt: lieber keine Note.
- 4.3 Validator (reine Funktion, gut testbar): Wortzahl ≤ 40, `type` gültig, `phrase` kommt im genannten Absatz genau einmal vor (sonst Fehler, kein Raten), kein Begriff doppelt im Buch, Phrase nicht bereits in einer Note überlappt. Bei Fehlern ein Retry mit der Fehlermeldung, danach Eintrag verwerfen und im Log melden.
- 4.4 Intensität begrenzt die Notenzahl je 1000 Wörter: `light` 1, `medium` 3, `dense` 6 (Startwerte, nach dem ersten Test mit Sebastian anpassen).
- 4.5 CLI `tools/enrich_chapter.py --book --chapter --module footnotes [--dry-run --overwrite]`, Aktion `enrich` im Backend nach Muster von 2.6. Schreibt `status: proposed`.
- 4.6 Export-Einhängung: in `collect_chapter` (oder direkt danach) die Phrase im Absatz durch `Phrase[^fn_003_01]` ersetzen und die Definition `[^fn_003_01]: Note` ans Ende des Kapitels setzen. Pandoc macht daraus im EPUB echte Pop-up-Fußnoten. Ids sind buchweit eindeutig. Nur `approved`. Ist die Phrase nicht mehr auffindbar (Text hat sich geändert), den Eintrag überspringen und warnen.
- 4.7 PDF: `markdown_fragment_to_html` ruft die Markdown-Bibliothek je Szene einzeln auf, dadurch kollidieren Fußnoten-Ids. Deshalb die Noten selbst rendern: im Szenentext hochgestellte Zahl mit Link `#fn-<id>`, am Kapitelende ein Abschnitt "Anmerkungen" mit buchweit durchlaufender Nummer. Nicht die `extra`-Erweiterung dafür nutzen. Seitenumbruch: Abschnitt nicht allein auf einer Seite lassen (`break-inside`/Waisen), Druckprofil-Report beachten.
- 4.8 DOCX: Liste "Anmerkungen" am Kapitelende (python-docx hat keine native Fußnote).
- 4.9 Glossar: alle Begriffe alphabetisch am Buchende, wenn `glossary: true`. Hilft Lesern, die in der Mitte einsteigen.
- 4.10 Review: neue Regeln (Notenlänge, Typ fehlt) als WARNING in `tools/lib/review_checks.py` oder im Enrich-Validator. Die Längenverhältnisse RU/DE und die Zeichenprüfung dürfen nicht durch Noten verfälscht werden: Noten werden nie in die Szenendateien geschrieben. Begriffe in Noten mit fremder Schrift (z. B. Französisch): `work/review-allowlist.yaml` nutzen.
- 4.11 Tests und Probelauf (Aelita, 3 Kapitel). Sebastian liest eine Stichprobe: stimmen die Erklärungen, ist die Dichte angenehm, wirkt der Rahmen im PDF sinnvoll?

Hinweis Fremdsprachiges: Fußnoten zu fremdsprachigen Passagen setzen voraus, dass die Übersetzung die Passage stehen lässt. In `styles/stil-0*.md` steht dazu nichts. Vor dem Pilot prüfen, ob die Übersetzung französische oder lateinische Stellen erhält; sonst diese Kategorie für das Buch auslassen.

## Phase 5: Dashboard

- 5.1 Endpunkte: `GET /api/books/{id}/enrichment?style=&module=` (Liste mit Status und Staleness), `GET .../enrichment/{chapter}`, `PUT .../enrichment/{chapter}` (Statuswechsel, Text bearbeiten). Schreiben atomar (temporär schreiben, dann ersetzen, wie `write_job`).
- 5.2 Kapitelansicht: Szenentext mit markierten Anker-Phrasen und daneben die Note. Nur lesend am Text, bearbeitet wird allein die Note.
- 5.3 Aktionen je Eintrag: freigeben, ablehnen, bearbeiten; Sammel-Freigabe je Kapitel. Wortzählung und Typ sichtbar, Validierungsfehler rot.
- 5.4 Auslösen: Analyse und Anreicherung über `/api/jobs` im bestehenden Job-Panel. `dry_run` für Anreicherung ist als Hintergrundjob erlaubt zu machen (aktuell erlaubt `api_job_start` Dry-Runs nur für `illustration_batch` und `optimize_assets`).
- 5.5 Export-Seite: Zeile "Aktive Module" mit Anzahl freigegebener Einträge; Warnung, wenn Module aktiv, aber keine Einträge freigegeben sind.
- 5.6 Tests: `tests/test_backend_api.py` erweitern, im Frontend `api.test.ts`.

## Phase 6: Beziehungskarte

- 6.1 Kanten kommen aus der Bible, bearbeitet wird in der Namen-Seite (Tabelle Von, Nach, Art). Freigabe wie bei Noten.
- 6.2 `tools/lib/relation_map.py`: erzeugt SVG aus Knoten und Kanten, ohne Bildgenerator. Layout: Gruppen als Spalten oder Cluster; Familienbäume bekommen ein eigenes Layout (Generationen als Zeilen). Schrift und Palette aus `export.yaml`. Breite im Satzspiegel, Texte als echte SVG-Texte.
- 6.3 EPUB: SVG plus PNG-Fallback (Rendern über das vorhandene Playwright). PDF: SVG direkt einbetten.
- 6.5 Test mit Aelita (klein) und Peter I (größer, Familien); Grenze festlegen, ab wie vielen Figuren die Karte unlesbar wird.

## Phase 7: Figurenkonsistenz in Kapitelbildern

- 7.1 `visual` aus 2.5 für Hauptfiguren, in der Namen-Seite freigegeben; `character_visual_lines` und `figure_looks` nutzen es bereits (Budget `FIGURE_LOOK_LIMIT` = 240 Zeichen).
- 7.2 Test: je drei Figuren in vier Kapiteln mit `--image <Referenz>` (siehe `build_higgsfield_command` in `tools/generate_illustration.py`) gegen nur Text. Ergebnis als Vergleichsblatt. Modell für den Test: das im Buch eingestellte (`book.yaml`, `higgsfield.model`). Kosten vorher schätzen und von Sebastian freigeben lassen (`allow_paid_generation`).
- 7.3 und 7.4 nur nach Entscheidung von Sebastian.

## Phase 8: Zeit-Zitat und Kontextseite (optional)

- 8.1 Zitate nur aus einer kuratierten Datei `work/mottos.yaml` (Kapitel, Text, Quelle, Jahr, Gemeinfrei-Beleg). Das LLM darf höchstens Kandidaten aus gelieferten Texten vorschlagen, nie aus dem Gedächtnis. Hintergrund: In `docs/offene-punkte.md` ist ein erfundenes, komplett russisches Zitat aus einem früheren Lauf dokumentiert.
- 8.2 Kontextseite: drei Absätze (Zeitfenster, Genauer hingeschaut, Zum Weiterdenken), 1100–1450 Zeichen inklusive Leerzeichen, Validator mit Retry, nur `approved`.
- 8.3 Layout: Print eigene Seite mit festem Rahmen, EPUB abgesetzter Block mit Überschrift "Im Spiegel der Zeit". Eigene Typografie, damit klar ist: nicht Teil des Originals.

## Phase 9: Abschluss

- 9.1 Beschreibungstext aus aktiven Modulen (z. B. "Kommentiert und illustriert: mit X Kapitelbildern, Worterklärungen, Personenverzeichnis"). Nur Aussagen, die der Export wirklich erzeugt; Anknüpfung in `tools/lib/rf_metadata.py` oder `tools/lib/kdp_mapping.py`.
- 9.2 Dokumentation nach den Regeln aus `AGENTS.md` (kein neues SUMMARY-File).
- 9.3 und 9.4 Pilot: Edition erzeugen, `check_epub`, Kindle Previewer, PDF ansehen, Sebastian gibt frei.

## Reihenfolge und Abhängigkeiten

0 → 1 → 2 → 3 → 4 → 5 (Teile von 5 parallel zu 4) → 6 → 7 → 9. Phase 8 nur auf ausdrücklichen Beschluss.
Seiten und Schalter (1.6) vor der Freigabe-Ansicht (5.x), weil diese den Block `edition:` liest. Die Analyse (2) vor Fußnoten (4), weil das Dedupe und der Spoilerschutz an der Bible hängen.

## Grobe Schätzung

| Phase | Aufwand |
|---|---|
| 0 | 0,5 Tage |
| 1 | 2 Tage |
| 2 | 3 Tage |
| 3 | 1 Tag |
| 4 | 5 bis 6 Tage |
| 5 | 3 bis 4 Tage |
| 6 | 3 bis 5 Tage |
| 7 | 1 bis 3 Tage |
| 8 | je nach Kuratierung |
| 9 | 2 Tage |

Das sind Schätzungen aus dem Code, nicht gemessen.
