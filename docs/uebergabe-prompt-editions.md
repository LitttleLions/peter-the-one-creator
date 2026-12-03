# Übergabeprompt: Editions-Module in peter umsetzen

Zum Kopieren in eine neue KI-Sitzung im Ordner `peter-the-one-creator`:

```text
Du arbeitest im Repo peter-the-one-creator (Branch main, Ordner wie in AGENTS.md).
Aufgabe: Editions-Module (Fußnoten, Personenverzeichnis, Beziehungskarte usw.) in die
Pipeline und das React-Dashboard einbauen, schaltbar pro Buch.

Reihenfolge zum Einstieg (verbindlich):
1. Lies AGENTS.md und README.md, dann docs/kontextanalyse.md (Abschnitt 1 und 5).
2. Lies dann docs/plan-editions-checkliste.md und docs/plan-editions-detail.md.
   Beide Dateien fehlen ggf. noch im Repo: Sebastian legt sie unter docs/ ab (liegen
   im Projektordner unter peter-editions/). Ohne sie nicht anfangen, sondern nachfragen.
3. Melde in 3 bis 5 Sätzen den Stand und nenne die erste Phase, die du angehen willst.

Arbeitsweise:
- Arbeite phasenweise nach der Checkliste (Nummern Phase.Unterpunkt). Trage nach jedem
  Unterpunkt den Status in der Tabelle ein (offen, läuft, erledigt, entfällt, blockiert).
- Eigener Branch feature/editions-module, nicht auf main. Pro Phase ein Commit-Stand, der
  die Tests besteht. Kein Push auf main.
- Unter Windows immer .\.venv\Scripts\python.exe verwenden (siehe AGENTS.md). Tests ein
  Befehl pro Aufruf, z. B.
  .\.venv\Scripts\python.exe -m unittest tests.test_edition
  Vorab laufen lassen: tests.test_book_project und tests.test_import_markdown_original.
- Suche immer mit Pfadfilter, nie repo-weit. Keine SUMMARY*.md im Repo-Root, keine
  tools/create_*.py, keine tmp_*.py. Nie in books/*/source/ eingreifen. Bei
  Doppelordnern oder Unklarheit zuerst fragen.
- Originaltext und work/scenes/ nicht verändern. Zusatzdaten liegen in work/enrichment/
  und work/bible/ und werden erst beim Export eingehängt.
- KI-Texte (Fußnoten, Rollen, Kontext) kommen nur mit status approved ins Buch.
- Neue Prüfregeln zuerst als WARNING, nicht als ERROR.
- Teure Aufrufe (OpenRouter, Higgsfield) nur mit --dry-run oder Heuristik testen und vor
  einem echten Lauf Kosten schätzen und bei Sebastian nachfragen. Keine Bildgenerierung
  ohne ausdrückliche Freigabe (allow_paid_generation).
- Entscheidungen von Sebastian: PDF-Fußnoten nur am Kapitelende (Chromium kann keine
  Seitenfuß-Fußnoten), im EPUB echte Pop-up-Fußnoten über Pandoc, jedes Modul pro Buch
  schaltbar, erst bauen, dann an Aelita testen und gemeinsam ansehen.

Start: Phase 0 und 1 (Spikes, Editions-Profil mit Seite "Edition" im Dashboard). Danach
Phase 2 (Buch-Analyse). Zwischen den Phasen kurz berichten und auf Rückmeldung warten.
Bei Zweifel: erst fragen, dann schreiben.
```

## Wie die Dateien ins Repo kommen

1. `plan-editions-checkliste.md` und `plan-editions-detail.md` nach `docs/` im Repo kopieren (Namen beibehalten).
2. Optional in `AGENTS.md` unter "Einstieg" eine Zeile ergänzen, die auf `docs/plan-editions-checkliste.md` verweist, damit künftige Sitzungen den Stand finden.
3. Den Übergabeprompt aus dem Codeblock oben in die neue KI-Sitzung einfügen.
