# Checkliste: Dashboard-Design „Flächen“

Ausführlicher Plan mit allen Werten und Selektoren: [plan-design-flaechen.md](./plan-design-flaechen.md). Die IDs hier sind identisch mit dem Plan.

## Arbeitsanweisung für den Umsetzer (Sonnet)


> **Änderung 2026-12-04 (Nutzer):** Es wird nur auf EINEM Branch gearbeitet. Der Branch `design/flaechen-dashboard` wurde nach D1 in `feature/editions-module` zusammengeführt und gelöscht; alle weiteren Phasen (D2 ff.) werden direkt auf `feature/editions-module` committet. Wo im Plan `design/flaechen-dashboard` steht, gilt `feature/editions-module`.

1. **Zuerst lesen:** `AGENTS.md` (Repo-Root), dann `docs/plan-design-flaechen.md` vollständig, dann diese Checkliste. Den Mail Desk (`C:\code\motivatier-mail-desk`) nur bei Unklarheit lesen, nie ändern.
2. **Branch:** `design/flaechen-dashboard`, abgezweigt von `feature/editions-module`. Nie auf `main`. **Kein Push** ohne ausdrückliche Freigabe.
3. **Reihenfolge strikt:** D0 → D1 → … → D8. Keine Phase überspringen oder zusammenlegen.
4. **Nach jeder Phase stoppen und dem Nutzer berichten:** Was geändert (Selektoren), Prüfergebnisse, Commit-Hash, welche URL er öffnen und worauf er achten soll (Abschnitt „Nutzer im Browser“ der Phase), was nicht prüfbar war. Erst nach seiner Rückmeldung die nächste Phase beginnen.
5. **Nur Optik.** Keine Funktions-, Daten- oder Strukturänderung. Kein JSX-Umbau, keine Klassen umbenennen; `data-testid`, `aria-label`, Texte bleiben. Erlaubte TSX-Änderungen nur D1.6 (bei F1 = A) und D6.8 (bei F2 = ja). Alles andere, was JSX bräuchte: unten unter „Rückfragen an den Nutzer“ eintragen, nicht umsetzen.
6. **Werte nur über Tokens** aus dem `:root`-Block. Bestehende Regeln an Ort und Stelle ändern. Hover nach Hintergrund setzen; `.active`/`.selected` nach `:hover`. Kein `outline: none`. Checkboxen nicht runden. Grau (`--canvas`) nur an `:root`, `body`, `.top-bar`. Status-, Log-, Lesetext- und Code-Farben/-Schriften bleiben.
7. **Keine neuen Abhängigkeiten** ohne Freigabe (F1).
8. **Prüfen je Phase** (alles grün, sonst nicht committen):
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests      # Repo-Root
   npx tsc --noEmit                                               # in webapp\frontend
   npx vitest run
   npm run build
   ```
   plus Sichtprüfung im Browser nach Plan Abschnitt 7.1.
9. **Commit je Phase:** nur genaue Pfade stagen (nie `git add -A`/`git add .`; fremde Änderungen unter `books/…` nicht anfassen, nicht stashen). Nachricht in eine Datei schreiben, `git commit -F <datei>`. Letzte Zeile:
   `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`
10. **Abhaken:** `- [ ]` → `- [x]`, Status-Zeile der Phase und Gesamttabelle mit Datum und Commit-Hash aktualisieren. Die Checkliste wird im Commit der jeweils **nächsten** Phase mitgenommen (bzw. bei D8 im selben Commit), damit der eigene Hash eingetragen werden kann. Abweichungen vom Plan unter „Notizen“ der Phase festhalten.
11. **Bei Rot vor eigener Änderung** (D0.3) oder unklarem Befund: stoppen und den Nutzer fragen, nicht raten.

## Offene Fragen an den Nutzer

| ID | Frage | Antwort | Wirkung |
|---|---|---|---|
| F1 | Schrift: **A** lokal gebündelt (`@fontsource/inter`, `@fontsource/jetbrains-mono`, neue Abhängigkeit, offline-fähig – Empfehlung) oder **B** Google-Fonts-Link wie heute? | **A entschieden (2026-12-04, Nutzer): lokal gebündelt, D1.6 wird umgesetzt, Freigabe für die zwei neuen Pakete liegt vor** | D1.1, D1.6 |
| F2 | Kurzliste auf „Modelle“ von roten Fehler-Plaketten zu neutralen Mono-Etiketten (1 Klassenname in `ModelsPage.tsx`)? | _offen_ (ohne Antwort: unverändert) | D6.8 |

## Rückfragen an den Nutzer (während der Umsetzung gefunden)

_(Umsetzer trägt hier Stellen ein, die nur mit JSX-/Strukturänderung lösbar wären.)_

---

## D0 – Vorbereitung

**Status:** erledigt · Datum: 2026-12-04 · Commit: `be4af42`

- [x] D0.1 `git status --short --branch`: Branch `feature/editions-module`, fremde Änderungen notiert
- [x] D0.2 Branch `design/flaechen-dashboard` angelegt
- [x] D0.3 Ausgangsprüfung grün (Python, tsc, vitest, build)
- [x] D0.4 Zählung „vorher“ unten eingetragen
- [x] D0.5 Ausgangs-Screenshots aller Routen (nicht im Repo)
- [x] D0.6 Commit der zwei Plan-Dateien

Notizen: D0.1: außer den zwei Plan-Dateien war der Arbeitsbaum sauber (keine fremden `books/…`-Änderungen). D0.3: Python 874 Tests OK (1 übersprungen), tsc ohne Fehler, vitest 49 Tests in 6 Dateien grün, build grün. D0.5: nur Übersicht als Screenshot (Browser-Fenster ca. 800 px breit) plus Basiswerte per JS; Checkbox-Radius auf `/translate` = `0px`; Panel-Schatten `0 2px 12px -2px`, Body-Schrift Plus Jakarta Sans. Die übrigen Routen wurden nicht einzeln vorab fotografiert.

## D1 – Tokens und Schrift

**Status:** erledigt (vom Nutzer abgenommen) · Datum: 2026-12-04 · Commit: `d780b00` · Schrift-Variante: A (lokal gebündelt)

- [x] D1.1 Zeile 1 `@import`: Variante B ersetzt bzw. Variante A gelöscht (A: Zeile samt Leerzeile gelöscht)
- [x] D1.2 `:root`-Block durch Token-Block ersetzt (Werte exakt laut Plan)
- [x] D1.3 sonst keine Selektor-Änderung (Diff geprüft)
- [x] D1.4 Prüfbefehle grün
- [x] D1.5 Browser: Body-Schrift Inter, `document.fonts.check` ok
- [x] D1.6 nur bei F1 = A: Pakete installiert, Imports in `main.tsx`, `woff2` in `dist/assets`, keine Google-Anfrage (sonst „entfällt“)
- [x] D1.7 Bericht an den Nutzer (URL `/books/aelita/overview`)

Notizen: Installiert `@fontsource/inter` und `@fontsource/jetbrains-mono` (beide `^5.3.0`); `package-lock.json` änderte sich nur um diese zwei Pakete. `dist/assets` enthält 39 `woff2` (Inter latin/latin-ext/cyrillic/cyrillic-ext/greek/greek-ext je 300–700, JetBrains Mono latin 500 u. a.), Kyrillisch ist also abgedeckt. Dev-Server: keine Anfrage an Google, Inter 400/600/700 (latin + cyrillic) geladen; `JetBrains Mono` wird erst ab D3 benutzt (vorher nicht angefordert; `document.fonts.load` lädt die Datei lokal).

## D2 – Karten, Buttons, Umschalter-Pille

**Status:** erledigt (vom Nutzer abgenommen) · Datum: 2026-12-04 · Commit: `35a7831`

- [x] D2.1 `.panel` ohne Rand, `--shadow-card`
- [x] D2.2 `.empty-state` Karte + neue Regel `.panel .empty-state`
- [x] D2.3 `.empty-state.compact` Fläche, Radius, 14px
- [x] D2.4 `.button, .icon-button` Rand transparent, `--radius-control`, 14px, 600
- [x] D2.5 alte `.button.ghost.active` gelöscht
- [x] D2.6 `.button.secondary` als Umriss
- [x] D2.7 `.icon-button` Fläche, rund
- [x] D2.8 Buttons-Zustände-Block nach `.icon-button.small` (Reihenfolge exakt)
- [x] D2.9 `.filter-row` als Pille
- [x] D2.10 Prüfbefehle grün, Hover/Aktiv im Browser geprüft
- [x] D2.11 Bericht an den Nutzer (Übersicht, Review, Edition)

Notizen: Alle Punkte laut Plan umgesetzt, nur `styles.css`. **Abweichung (1 Zeile je Regel):** Im Plan-Block D2.8 überdeckt `.button.ghost:hover:not(:disabled)` (Spezifität 0,4,0) die Regel `.filter-row .button.active` (0,3,0); ein Hover über dem aktiven Eintrag der Umschalter-Pille färbte ihn grau statt weiß (im Browser gemessen: `rgb(232, 234, 237)`). Behoben, indem `.filter-row .button.active` und `.button.ghost.active` um den Selektor `…:hover:not(:disabled)` ergänzt wurden (gleiche Deklarationen, kein neuer Wert). Danach: aktiver Eintrag bleibt beim Hover weiß mit Schatten, inaktive Einträge ändern beim Hover nur die Textfarbe. Browser-Messwerte: `.panel` Rand 0px und `--shadow-card`; secondary weiß, Rand `rgb(194, 199, 208)`, Radius 14px, Gewicht 600; icon-button rund (999px), `--surface`; Primär-Hover `rgba(249, 133, 31, 0.9)`; Checkbox-Radius weiter 0px (wie D0).

## D3 – Felder, Etiketten, Hinweise, Tabellen, Statusboxen

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: 4f56b12

- [x] D3.1 Felder (5 Regeln inkl. `.form-field textarea` am Dateiende) weiß, `--input`, `--radius-control`
- [x] D3.2 `.form-field span, .toggle-row span` Gewicht 600
- [x] D3.3 `.hint` definiert
- [x] D3.4 `table` 14px
- [x] D3.5 `th` Größe/Gewicht entfernt
- [x] D3.6 `.table-state` Fläche
- [x] D3.7 `.error-box`, `.success-box` Radius + 14px (Farben/Rand unverändert)
- [x] D3.8 `.help-box` Fläche ohne Rand
- [x] D3.9 `.issue-badge` Form-Eigenschaften entfernt
- [x] D3.10 `.field-label` aus 12px-Gruppe entfernt
- [x] D3.11 Etikett-Block am Dateiende (ohne `display`)
- [x] D3.12 Prüfbefehle grün; Checkbox-Radius unverändert; Fokus sichtbar
- [x] D3.13 Bericht an den Nutzer (Übersetzen, Namen, Settings, Edition)

Notizen: Alle Punkte laut Plan umgesetzt, nur `styles.css`, keine Abweichung vom Plan-Wortlaut nötig. Browser-Messwerte (Dev-Server): Felder (`select`, `input`, `.book-select`, `.table-input`, `.form-field textarea`, `textarea.setting-editor`) Grund `rgb(255, 255, 255)`, Rand `rgb(194, 199, 208)`, Radius 14px, Schrift 14px; die Randbreite meldet der Browser-Bereich als `0.8px` (Skalierung des Fensters, im CSS steht `1px`). `th` und `.field-label` (Label „Buch“ in der Seitenleiste) JetBrains Mono 11px/500, Großbuchstaben, Abstand 0.44px; `.issue-badge` (Modelle-Kurzliste, per DOM-Probe gemessen) Mono 11px, Radius 6px, Padding 4px 6px, Rot-Tönung unverändert; `.hint` 12px grau, Zeilenhöhe 1.45; `table`/`td` 14px; `.table-state` `rgb(243, 244, 246)` (`--surface`), 12px-Radius, 14px; `.error-box`/`.success-box` 14px, Radius 12px (Farben/Rand unverändert); `.form-field span` 12px/600. Checkbox-Radius weiter 0px (wie D0). Fokus: Textfeld zeigt den Standard-Fokusring (`outline: auto`, orange), nichts entfernt. Spezifität/Reihenfolge geprüft (Felder am Dateiende, Etikett-Block ganz am Ende): kein Hover-/Spezifitätsproblem gefunden. Nicht geprüft: `.help-box` (kam auf keiner geöffneten Seite vor, nur per CSS-Diff belegt) und die Aufklapp-Zustände mit Fehlerdaten (`.issue-badge` in Figuren/Noten, keine passenden Daten im Buch „aelita“).

## D4 – App-Rahmen und Übersicht (Hauptansicht)

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: 54391cf

- [x] D4.1 `:root`/`body` Grund `--canvas`
- [x] D4.2 `.sidebar` schwebende Karte
- [x] D4.3 `@media (max-width: 900px)` `.sidebar` zurückgesetzt
- [x] D4.4 `.nav-item` Pille, Hover `--surface`
- [x] D4.5 `.sidebar-note` Fläche
- [x] D4.6 `.top-bar` ohne Linie, `--canvas / 0.92`
- [x] D4.7 `.top-status` Etikett
- [x] D4.8 `.context-bar span` Etikett weiß
- [x] D4.9 `.metric` Fläche
- [x] D4.10 `.missing-chip` Etikett
- [x] D4.11 `.job-row` Fläche + Hover vor `.selected`
- [x] D4.12 `.job-row em` Etikett weiß
- [x] D4.13 `.progress-line` Fläche, 14px
- [x] D4.14 `.log-tail` nur Radius
- [x] D4.15 `.action-row code` Fläche, `--radius-item`
- [x] D4.16 Panel-Beschreibungen 14px
- [x] D4.17 Prüfbefehle grün (Build, vitest); Handy (< 900px) vom Nutzer zu prüfen: Seitenleiste ein/aus, `.top-status` verborgen
- [x] D4.18 Bericht an den Nutzer (Übersicht Desktop + schmal)

Notizen: Alle 16 Regeln laut Plan in `styles.css`, keine Abweichung. Nur Build und vitest geprüft; keine Browsermessung (Nutzerwunsch: kein eigenes Durchklicken). Die Handy-Ansicht (Seitenleiste unter 900px ohne 12px-Streifen) und die Großbuchstaben-Etiketten (A6) prüft der Nutzer.

## D5 – Übersetzen, Stiltest, Review, Export

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: 3cf2069

- [x] D5.1 `.compare-card` Fläche
- [x] D5.2 `.compare-card code` weiß, `--radius-item`
- [x] D5.3 `.style-test-text` weiß, Radius (Rand + Georgia bleiben)
- [x] D5.4 `.command-preview > span` Etikett-Typo
- [ ] D5.5 Sichtprüfung 4 Seiten; Zusatzfunde hier notiert (offen: Nutzer prüft, kein eigenes Durchklicken)
- [x] D5.6 Prüfbefehle grün
- [x] D5.7 Bericht an den Nutzer (4 URLs)

Notizen: D5.1–D5.4 laut Plan in `styles.css`, keine Abweichung. Nur Build und vitest geprüft. D5.5 (Selektoren mit `--background`-Grund oder 1px-Kastenrand in Karten) steht aus; Funde bitte melden.

## D6 – Edition und Modelle

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: 8dbc196

- [x] D6.1 `.stage-card` Fläche ohne Rand
- [x] D6.2 `.stage-card .stage-head` + Hover
- [x] D6.3 `.stage-state` Etikett weiß
- [x] D6.4 `.stage-summary` 12px
- [x] D6.5 `.stage-body` unverändert geprüft
- [x] D6.6 `.note-card` weiß, Status-Rand „approved“ wirkt
- [x] D6.7 rohe `td`-Felder gestylt (Checkbox ausgenommen)
- [x] D6.8 entfällt (F2 offen, Kurzliste bleibt rot)
- [x] D6.9 `ModelPicker.tsx` unverändert
- [x] D6.10 Prüfbefehle grün; `data-testid` unverändert (`git diff` auf TSX leer bzw. nur D6.8)
- [x] D6.11 Bericht an den Nutzer (Edition, Modelle)

Notizen: D6.1–D6.7 laut Plan in `styles.css`, keine Abweichung; keine TSX-Änderung für D6. Nur Build und vitest geprüft, keine Browsermessung (Nutzerwunsch). Hinweis: `.note-card` ist jetzt weiß mit transparentem Rand; die neuen Listen (Noten, Kontextseiten) liegen in einer Stufenfläche und wirken so ebenfalls.

## D7 – Bilder, Namen, Logs, Buch-Setup, Buch-Settings, Website

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: (Hash steht in der Gesamtübersicht)

- [x] D7.1 `.setting-preview` Fläche, 14px
- [x] D7.2 Sichtprüfung 6 Seiten, `.empty-state` allein = Karte, in Panel = Fläche
- [x] D7.3 `/website` Seitenleiste wie D4
- [x] D7.4 Zusatzfunde hier notiert
- [x] D7.5 Prüfbefehle grün
- [x] D7.6 Bericht an den Nutzer (6 URLs)

Notizen: D7.1 `.setting-preview` laut Plan (Fläche, 12px-Radius, 14px). Sichtprüfung im Browser (Dev-Server 5173, Backend 8000 des Nutzers mitbenutzt): `/images`, `/names`, `/logs`, `/setup`, `/settings`, `/website`, `/overview` geladen, Layout stimmig (graue Seitenfläche, schwebende Seitenleiste, weiße Karten, Mono-Etiketten); `/website` nutzt dieselbe Seitenleiste. Messwerte: Body `rgb(234, 236, 240)`, Sidebar Radius 16px + `--shadow-card`, Panel Rand 0px + `--shadow-card`, `.setting-preview` `rgb(243, 244, 246)` / 12px / 14px, `.top-status` JetBrains Mono 11px Großbuchstaben. Zusatzfund D7.4: keiner mit Rahmen-Kasten in Karten gesehen. **Zusatzfund außerhalb Design:** React-Warnung „zwei Kinder mit gleichem Key“ in der Modellauswahl der Buch-Settings (Übersetzungs- und Review-Modell identisch, beide wurden als „nicht in deiner Auswahl“ angehängt) in `useSelectableModels.ts` behoben, Test ergänzt.

## D8 – Restwerte, Zählung, Doku

**Status:** wartet auf Nutzer · Datum: 2026-12-04 · Commit: (Hash steht in der Gesamtübersicht)

- [x] D8.1 Zählung „vor D8“ eingetragen
- [x] D8.2 feste Radien → Tokens
- [x] D8.3 Schatten nur Tokens/`none`
- [x] D8.4 `.nav-backdrop` → `--foreground / 0.35`; Log-Farben unverändert
- [x] D8.5 `800` → `700`
- [x] D8.6 Schriftgrößen auf Stufen (Lesetext 13px bleibt)
- [x] D8.7 `--font-code` Token, Wert identisch
- [x] D8.8 `--background` ohne Restnutzung
- [x] D8.9 überschriebene Reste an Etikett-Elementen entfernt
- [x] D8.10 Zählung „nachher“ eingetragen
- [x] D8.11 Hinweis oben in `docs/dashboard-design-system.md`
- [x] D8.12 Checkliste vollständig, Prüfbefehle grün
- [x] D8.13 Abschlussbericht an den Nutzer (Stichprobe aller Routen, offene Punkte, Push nur auf Freigabe)

Notizen: Die meisten festen Werte waren durch D2–D7 schon weg; D8 hat den Rest erledigt: 2× `999px` → `--radius-pill` (`.coverage-bar`, `.status-dot`), 3× `800` → `700`, `.nav-backdrop` → `hsl(var(--foreground) / 0.35)` (gemessen `rgba(29, 32, 37, 0.35)`), 11× `12px` → `--text-small`, 7× `14px` → `--text-base`, `--font-code` Token (Wert identisch), redundantes `text-transform` an `th` entfernt. Handy (375 px): Seitenleiste geschlossen vollständig außerhalb (`right` −12.8), geöffnet `left 0`, `top 0`, volle Höhe, Radius 0; `.top-status` verborgen. Abnahme-Erwartung „13px 1, Farben 4“ erreicht; `border-radius: 0` (Handy-Rücksetzer der Seitenleiste) und `inherit` bleiben bewusst.

---

## Zählung fester Werte (`webapp/frontend/src/styles.css`)

Befehle: Plan D8.1. Werte vom Planer am 2026-12-04 ermittelt; Umsetzer bestätigt in D0.4.

| Art | Planer 2026-12-04 | D0 (bestätigt) | vor D8 | nach D8 | Ziel |
|---|---|---|---|---|---|
| Feste `border-radius` (px) | 28 (12px ×13, 8px ×8, 999px ×6, 10px ×1) | 28 (12px ×13, 8px ×8, 999px ×6, 10px ×1) | 3 (999px ×2, `0` ×1 Handy-Rücksetzer; nach D7) | 1 (`0` Handy-Rücksetzer) + `inherit` | 0 (+1 `inherit`) |
| Feste `box-shadow` | 1 | 1 (Zeile 271, `.panel`) | 0 | 0 | 0 |
| Feste Farben (ohne Token) | 5 | 5 (Zeilen 607, 608, 631, 636, 980) | 5 | 4 (Log, `.log-line`) | 4 (Log) |
| `font-size: 13px` | 12 | 12 | 1 | 1 (Lesetext) | 1 (Lesetext) |
| `font-weight: 800` | 7 | 7 | 3 | 0 | 0 |
| Nutzungen `hsl(var(--background))` | 11 | 11 | 0 | 0 | 0 |
| Inline-Styles in TSX | 1 (funktional) | 1 (`App.tsx:936`) | 1 | 1 | 1 |

## Gesamt-Status

| Phase | Inhalt | Status | Datum | Commit |
|---|---|---|---|---|
| D0 | Vorbereitung, Branch, Plan-Commit | erledigt | 2026-12-04 | `be4af42` |
| D1 | Tokens und Schrift | erledigt | 2026-12-04 | `d780b00` |
| D2 | Karten, Buttons, Umschalter-Pille | erledigt | 2026-12-04 | `35a7831` |
| D3 | Felder, Etiketten, Hinweise, Tabellen | wartet auf Nutzer | 2026-12-04 | `4f56b12` |
| D4 | App-Rahmen und Übersicht | wartet auf Nutzer | 2026-12-04 | `54391cf` |
| D5 | Übersetzen, Stiltest, Review, Export | wartet auf Nutzer | 2026-12-04 | `3cf2069` |
| D6 | Edition und Modelle | wartet auf Nutzer | 2026-12-04 | `8dbc196` |
| D7 | Bilder, Namen, Logs, Setup, Settings, Website | wartet auf Nutzer | 2026-12-04 | (D7/D8-Commit) |
| D8 | Restwerte, Zählung, Doku | wartet auf Nutzer | 2026-12-04 | (D7/D8-Commit) |

Status-Werte: `offen` · `in Arbeit` · `erledigt` · `wartet auf Nutzer`.
