# Plan: Dashboard-Design „Flächen“ (React-Dashboard `webapp/frontend`)

**Stand:** 2026-12-04 · **Planer:** Opus · **Umsetzer:** Sonnet-Subagent (kennt diesen Chat nicht)
**Status-Checkliste:** [plan-design-flaechen-checkliste.md](./plan-design-flaechen-checkliste.md) (IDs identisch)
**Vorbild (nur lesen):** `C:\code\motivatier-mail-desk` – `docs/plans/design-flaechen.md`, `src/index.css` (Block `.design-neu`), `tailwind.config.ts`, `src/components/ui/*`

> Es geht **nur um die Optik**. Keine Funktions-, Daten- oder Strukturänderung, die dafür nicht nötig ist.
> Anders als im Mail Desk gibt es **keinen Umschalter** alt/neu: Das Design wird direkt umgestellt.
> `designSwitch.ts`, `designApply.ts`, `useDesign.ts`, Klasse `design-neu` und Tailwind-Variante `neu:` werden **nicht** übernommen.

---

## 1. Befund (Ist-Analyse)


> **Änderung 2026-12-04 (Nutzer):** Es wird nur auf EINEM Branch gearbeitet. Der Branch `design/flaechen-dashboard` wurde nach D1 in `feature/editions-module` zusammengeführt und gelöscht; alle weiteren Phasen (D2 ff.) werden direkt auf `feature/editions-module` committet. Wo im Plan `design/flaechen-dashboard` steht, gilt `feature/editions-module`.

### 1.1 Stack – belegt

| Frage | Befund | Beleg |
|---|---|---|
| CSS-Framework | **Kein Tailwind, kein shadcn.** Eigenes CSS in genau einer Datei. | `webapp/frontend/package.json`: Abhängigkeiten nur `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `lucide-react`; keine `tailwindcss`/`postcss`-Konfiguration im Ordner. |
| Stylesheet | `webapp/frontend/src/styles.css` (1141 Zeilen), global importiert in `src/main.tsx` (`import "./styles.css"`). | `main.tsx` Zeile 6 |
| Komponenten | Alles in `App.tsx` (4669 Zeilen), dazu `EditionWizard.tsx` (900), `ModelsPage.tsx` (158), `ModelPicker.tsx` (49). Klassen werden als feste Strings vergeben (`className="panel stack-panel"`). | |
| Build | Vite 5, TypeScript 5.8 (`tsc --noEmit` im `build`-Skript), Vitest 2. Kein `vitest.config`; Tests sind reine Logik-Tests (`*.test.ts`), **keine DOM-/Klassen-Selektoren**. | `grep className/querySelector/render( *.test.ts` → 0 Treffer |
| Ausgabe | `npm run build` schreibt nach `webapp/frontend/dist/` (per `.gitignore` Zeile 81 ausgeschlossen). `tools/start_dashboard.py` baut bei Bedarf und startet FastAPI auf `http://127.0.0.1:8000`. | |
| Schrift heute | **Plus Jakarta Sans** per `@import url("https://fonts.googleapis.com/...")` in `styles.css` Zeile 1 → schon heute Internet-Abhängigkeit. Plus Jakarta Sans hat **keine kyrillischen Glyphen** (russische Kapiteltitel fallen auf Systemschrift zurück); Inter hat sie. | `styles.css:1`, `:20` |
| Legacy | `tools/dashboard.py` (Streamlit) hat eigene Plus-Jakarta-Styles. **Nicht anfassen.** | `tools/dashboard.py:426,447,1256` |

**Folgerung:** Umsetzung mit **CSS-Variablen in `styles.css`**, keine Tailwind-Einführung. Begründung: Tailwind würde eine neue Build-Kette (tailwind, postcss, autoprefixer), neue Abhängigkeiten und ein Umschreiben aller ~900 `className`-Strings verlangen – das ist eine Strukturänderung, die für die Optik nicht nötig ist. Das Dashboard hat bereits shadcn-artige HSL-Tokens (`--primary: 28 95% 55%` usw.); die Mail-Desk-Werte lassen sich 1:1 als Variablen abbilden.

### 1.2 Wo Farben, Radien, Schatten, Schriften stehen (Zählung 2026-12-04)

Alle Werte stehen in `styles.css`. In TSX gibt es **keine** Farben/Hex-Werte und genau **1** Inline-Style (`App.tsx:936`, `style={{ width: \`${coverage.percent}%\` }}` – funktional, bleibt).

| Art | Anzahl | Details |
|---|---|---|
| Tokens (`:root`) | 15 | `--background 230 25% 97%`, `--foreground 230 25% 15%`, `--card 0 0% 100%`, `--primary 28 95% 55%`, `--primary-foreground`, `--secondary 28 30% 95%`, `--secondary-foreground 28 50% 35%`, `--muted 230 20% 93%`, `--muted-foreground 230 15% 50%`, `--border 230 20% 90%`, `--success 142 55% 38%`, `--warning 38 92% 50%`, `--destructive 0 84% 60%`, `--radius 16px` |
| Token-Nutzungen `hsl(var(--…))` | 113 | border 22, muted-foreground 17, foreground 15, muted 12, **background 11**, primary 8, success 7, destructive 6, card 5, warning 3, secondary 3, secondary-foreground 3, primary-foreground 1 |
| `border-radius` | 32 Zeilen | **28 feste Werte** (12px ×13, 8px ×8, 999px ×6, 10px ×1), 1× `inherit`, 3× `var(--radius)` |
| `box-shadow` | 1 | `.panel`: `0 2px 12px -2px hsl(var(--foreground) / 0.06)` |
| Feste Farbwerte (ohne Token) | 5 | `.log-tail` Hintergrund `hsl(230 25% 10%)` + Text `hsl(230 20% 94%)`, `.log-line.error` `hsl(0 84% 72%)`, `.log-line.warning` `hsl(38 92% 68%)`, `.nav-backdrop` `hsl(230 25% 8% / 0.35)` |
| `font-size` | 47 | 11px ×1, 12px ×16, **13px ×12**, 14px ×8, 15px ×1, 18px ×2, 20px ×1, 26px ×1, 28px ×1, 32px ×1 |
| `font-weight` | 23 | 600 ×3, 700 ×13, **800 ×7** (`.brand`, `th`, `.compare-card-header span`, `.compare-metrics em`, `.form-field span/.toggle-row span`, `.issue-badge`, `.stage-state`) |
| `font-family` | 5 | Plus Jakarta (`:root`), Code-Stapel `"Cascadia Mono", "SFMono-Regular", Consolas, monospace` (`.log-tail`), `Georgia` (`.style-test-text`, Lesetext), 2× `inherit` |
| Rahmen `1px solid hsl(var(--border))` | 16 | Karten, Felder, Chips, Kästen |

### 1.3 Dunkelmodus, Handy-Layout

- **Dunkelmodus: keiner.** Kein `.dark`, kein `prefers-color-scheme`. Nichts mitzupflegen.
- **Breakpoints:** `@media (max-width: 1100px)` (2×: Grids einspaltig, Stiltest-Raster scrollbar), `900px` (Seitenleiste wird Off-Canvas `position: fixed; transform: translateX(-104%)`, Mobil-Buttons sichtbar, Formulare einspaltig), `520px` (Metriken einspaltig, Jobzeilen zweispaltig). Struktur bleibt; nur Tokens wirken mit, plus Rücksetzen der neuen Seitenleisten-Abstände unter 900px (siehe D4).

### 1.4 Vorhandene Bauteile und Klassen

| Bauteil | Klassen (Nutzungen in TSX) | Heute |
|---|---|---|
| App-Rahmen | `.app-shell` (Grid 280px / 1fr), `.sidebar`, `.sidebar-head`, `.brand`, `.brand-subtitle`, `.logo-img`, `.field-label`, `.book-select`, `.nav-list`, `.nav-item(.active)`, `.sidebar-note`, `.nav-backdrop`, `.mobile-only` | Seitenleiste weiß, volle Höhe, `border-right` |
| Kopfzeile | `.top-bar`, `.top-title`, `.top-status` | sticky, `border-bottom`, halbtransparent + Blur |
| Seite | `.page-stack` (15), `.page-header`, `.context-bar span` | Chips mit Rahmen, `999px` |
| Karten | `.panel` (27), `.stack-panel` (33), `.panel-header` (29), `.panel-header.slim` (3, **ohne CSS**), `.empty-state` (9, teils in Panels, teils allein), `.compare-card` | Rahmen + Schatten, 16px |
| Raster | `.overview-grid`, `.workflow-grid` (7), `.workflow-main`, `.form-grid(.compact-grid)` (22), `.metric-grid` (6), `.compare-grid(.style-test-grid)` | |
| Kennzahlen | `.metric(.ok/.warn)`, `.coverage-bar(-fill)`, `.missing-chapters`, `.missing-chip-row`, `.missing-chip` | |
| Tabellen | `table`, `th`, `td`, `.table-wrap`, `.table-wrap-scroll` (6), `.table-toolbar`, `.filter-row`, `.row-missing`, `.row-done`, `.table-input` (8), `.table-state` (24), `.text-ok`, `.text-warn` | `th` 11px uppercase 800 |
| Buttons | `.button` (68), `.primary` (26), `.secondary` (22), **`.ghost` (20, ohne eigenes CSS → Browser-Standardgrau)**, `.compact` (35), `.link-button`, `.icon-button(.small)` | 12px Radius, kein Hover |
| Felder | `.form-field` (98) mit `input`/`select`/`textarea`, `.toggle-row` (16, Checkboxen), `textarea.setting-editor`, `.setting-preview` | Rand `--border`, Grund `--background`, 8px |
| Jobs | `.job-panel`, `.job-list`, `.log-list-table`, `.job-row(.selected)`, `.status-dot(.running/.completed/.failed/.stale)`, `.job-detail`, `.job-detail-head`, `.progress-line` | |
| Code/Log | `.log-tail(.large/.compact)` (22), `.log-line(.error/.warning)`, `.command-preview` (23), `.action-row code`, `.compare-card code` | dunkler Log-Kasten, Code-Schrift |
| Status | `.error-box` (69), `.success-box` (7), `.help-box` (4), `.issue-badge` (8), `.badge-row`, **`.hint` (28, ohne CSS)**, `.muted-note` (8) | |
| Lesetext | `.style-test-text(.compact-text/.raw-text)`, `.style-test-line(.quote/.aside/.blank)` | Georgia |
| Edition-Wizard | `.stage-card[data-state]`, `.stage-head` (ist `button ghost`), `.stage-state`, `.stage-summary`, `.stage-body`, `.note-card[data-status]`, `.note-context mark`; rohe `<input>`/`<select>` in Tabellenzellen (`EditionWizard.tsx` ab Zeile 338) **ohne CSS** | |
| Modelle | `ModelsPage.tsx`: Kurzliste als `.issue-badge` (rot!) mit `×`-Button, Tabelle mit Checkboxen; `ModelPicker.tsx`: `.form-field` + `.hint` + `Link` | |
| Menü/Popover/Dialog/Reiter | **Nicht vorhanden.** Auswahllisten sind native `<select>`, Rückfragen `window.confirm` (5× im Wizard). Kein Reiter-Bauteil; der einzige Umschalter ist `.filter-row` (Alle/Fehlend/Fertig, Übersicht). | |
| Checkboxen | 27 native `input[type=checkbox]` (in `.toggle-row` oder `<td>`), **kein eigenes CSS** → werden nicht gerundet. | |
| Test-Anker | `data-testid` 3× (`EditionWizard.tsx`: `edition-wizard`, `estimate-result`, …), `aria-label` 13× | |

### 1.5 Seiten / Routen

Routen aus `App.tsx` (Zeilen 127–141 und 280–294). `<id>` = Buch-ID, z. B. `aelita`.

| Route | Komponente (App.tsx-Zeilen) | Phase |
|---|---|---|
| `/` → Weiterleitung | `RootRedirect` | – |
| `/setup` → Weiterleitung bzw. Setup ohne Buch | `SetupRedirect` / `SetupPage` (300–623) | D7 |
| `/books/<id>/overview` | `OverviewPage` (881–987) + `ChapterTable`, `JobPanel` (1037–1230) | **D4 (Hauptansicht)** |
| `/books/<id>/translate` | `TranslatePage` (1278–1625) | D5 |
| `/books/<id>/style-test` | `StyleTestPage` (1626–1945) | D5 |
| `/books/<id>/review` | `ReviewPage` (1946–2390) | D5 |
| `/books/<id>/export` | `ExportPage`, `MarketingPanel`, `XClipPanel` (2391–3051) | D5 |
| `/books/<id>/edition` | `EditionPage` (4427–4607) + `EditionWizard.tsx` | D6 |
| `/books/<id>/models` | `ModelsPage.tsx` | D6 |
| `/books/<id>/images` | `ImagesPage` (3052–3709) | D7 |
| `/books/<id>/names` | `NamesPage`, `NamesEditor` (3710–3893) | D7 |
| `/books/<id>/logs` | `LogsPage`, `LogsTable`, `LogContent` (3894–4122) | D7 |
| `/books/<id>/setup` | `SetupPage` | D7 |
| `/books/<id>/settings` | `SettingsPage` (4123–4426) | D7 |
| `/website` | `WebsiteShell` (624–785) | D7 |

### 1.6 Markenfarbe – Entscheidung

Heute: `--primary: 28 95% 55%` (≈ `#F9851F`, warmes Orange), dokumentiert als Marken-Akzent in `docs/dashboard-design-system.md` (Abschnitt 2.1). Das Mail-Desk-Orange `25 95% 53%` (≈ `#f97415`) ist minimal **röter**.

**Entscheidung: `28 95% 55%` bleibt.** Begründung: Regel „Marke bleibt Marke“ und ausdrücklich „rötere Akzentfarbe nicht übernehmen“. `--secondary`/`--secondary-foreground` (Orange-Tönung) bleiben als Token erhalten. Status-Tokens `--success`, `--warning`, `--destructive` bleiben unverändert.

**Kontrast (Hinweis, keine Änderung):** Weiß auf `#F9851F` ≈ **2,5 : 1** (AA verlangt 4,5 : 1, große Schrift 3 : 1). Das ist der heutige Zustand. Im Mail Desk wurde dasselbe bewusst so gelassen (Einzelnutzer, weiße Schrift gewünscht). Der Plan ändert das nicht; falls gewünscht, wäre ein dunkleres Orange eine eigene Nutzerentscheidung.

---

## 2. Annahmen und offene Fragen

### 2.1 Annahmen (gelten, solange der Nutzer nichts anderes sagt)

- A1 Direkte Umstellung, kein Umschalter, kein Erhalt des alten Designs.
- A2 Akzent bleibt `28 95% 55%` (siehe 1.6); Status-, Log- und Lesetext-Farben bleiben.
- A3 Seitenleiste wird – wie die Spalten im Mail Desk – eine **schwebende weiße Karte** mit 12px Abstand zum grauen Grund; unter 900px (Off-Canvas) bleibt sie bündig wie heute.
- A4 `.button.secondary` wird zum **Umriss-Button** (weiß, `--input`-Rand). `.button.ghost` (heute ungestylt = Browser-Grau) wird **ruhige Fläche** (`--surface`, ohne Rand) – optisch nah am heutigen Grau, aber gewollt.
- A5 `.hint` (28 Nutzungen, heute ohne CSS) bekommt die Nebeninfo-Stufe (12px, `--muted-foreground`).
- A6 Mono-Etiketten wirken auch auf Werte in Großbuchstaben (`BUCH: AELITA`, `MODELL: DEEPSEEK/…`) – so verlangt es die Etikett-Regel. Der Nutzer prüft das in D4.
- A7 Überschriften (32/28/26/20/18/15px) bleiben; die Schriftstufen-Regel (14/12/11) gilt für Text, Felder, Bedienung, Nebeninfos. `13px` wird je Stelle auf 14 oder 12 gelegt; Lesetext `.style-test-text.compact-text` (Georgia, 13px) bleibt als Inhaltsdarstellung unverändert.
- A8 Fokus: Es wird nirgends `outline` entfernt; die Browser-Fokusringe bleiben sichtbar. Kein neuer Fokusring-Stil (nicht verlangt).

### 2.2 Fragen an den Nutzer (echte Lücken)

- **F1 – Schrift-Einbindung – ENTSCHIEDEN am 2026-12-04: Variante A (lokal gebündelt), die zwei neuen Pakete sind freigegeben. D1.6 ist umzusetzen, Variante B entfällt:**
  - **Variante A (Empfehlung): lokal gebündelt** über npm-Pakete `@fontsource/inter` und `@fontsource/jetbrains-mono`. Vite kopiert die `woff2`-Dateien nach `dist/` → Dashboard läuft offline. **Neue Abhängigkeit** (2 Pakete, `package.json` + `package-lock.json` ändern sich), `npm install` braucht einmal Internet.
  - **Variante B: Google-Fonts-Link** wie heute (nur Familie getauscht). Keine neue Abhängigkeit, aber weiter online-abhängig (offline Fallback auf Systemschrift).
  - **Ohne Antwort gilt B** (keine neue Abhängigkeit ohne Freigabe); der spätere Wechsel auf A ist ein kleiner Folgeschritt (D1.6).
- **F2 – Kurzliste auf der Seite „Modelle“ (betrifft D6, optional):** Die gewählten Modelle erscheinen heute als rote Fehler-Plaketten (`.issue-badge`, Farbe `--destructive`). Sollen sie zu neutralen Mono-Etiketten werden? Dafür muss in `ModelsPage.tsx` Zeile 52 **ein Klassenname** getauscht werden (`issue-badge` → `model-chip`). **Ohne Antwort: unverändert** (keine JSX-Änderung).

---

## 3. Übersetzung des Mail-Desk-Designs auf diesen Stack

### 3.1 Token-Tabelle (Ziel nach D1; zentral im `:root`-Block von `styles.css`)

| Token | Wert | Vorher | Wo gebraucht |
|---|---|---|---|
| `--canvas` | `220 15% 93%` | neu | **nur** Seitengrund (`:root`, `body`, Kopfzeile) |
| `--surface` | `220 15% 96%` | neu | Flächen in Karten: Jobzeilen, Kennzahlen, Stufenkarten, Hinweisflächen, Pillen-Gruppen, Etikett-Grund |
| `--card` | `0 0% 100%` | gleich | Karten, Felder, Umriss-Buttons, aktive Pille |
| `--background` | `220 20% 98%` | `230 25% 97%` | **nicht** für den Seitengrund. Nur Farbton angeglichen, bleibt hell. Nutzungen werden bis D7 auf `card`/`surface`/`canvas` umgestellt. |
| `--foreground` | `220 13% 13%` | `230 25% 15%` | Text |
| `--muted` | `220 13% 92%` | `230 20% 93%` | dunklere Fläche: Hover auf `surface`, Fortschrittsbalken-Spur |
| `--muted-foreground` | `220 9% 46%` | `230 15% 50%` | Nebentext |
| `--border` | `220 13% 90%` | `230 20% 90%` | weiche Trennlinien (Tabellenzeilen, `.job-detail`, `.stage-body`) |
| `--input` | `220 13% 79%` | neu | Rand von Feldern und Umriss-Buttons |
| `--primary` | `28 95% 55%` | gleich | Marke/Akzent, Hauptaktion, aktiver Zustand |
| `--primary-foreground` | `0 0% 100%` | gleich | Schrift auf Orange |
| `--secondary`, `--secondary-foreground` | `28 30% 95%`, `28 50% 35%` | gleich | Restnutzung `.compare-metrics em` |
| `--success`, `--warning`, `--destructive` | unverändert | gleich | Status |
| `--radius` | `1rem` | `16px` (gleich groß) | Karten |
| `--radius-control` | `calc(var(--radius) - 2px)` = 14px | neu | Felder, Buttons |
| `--radius-inner` | `12px` | neu (entspricht `rounded-xl`) | Flächen in Karten, Status-/Hinweisboxen, Log-Kasten |
| `--radius-item` | `8px` | neu (`rounded-lg`) | kleine Code-Chips, Menüeinträge (falls je nötig) |
| `--radius-label` | `6px` | neu | Mono-Etiketten |
| `--radius-pill` | `999px` | neu (`rounded-full`) | Pillen: Umschalter, Navigation, Icon-Buttons |
| `--shadow-card` | `0 1px 2px rgb(0 0 0 / 0.04), 0 4px 16px rgb(0 0 0 / 0.04)` | neu | Karten (ohne Rand) |
| `--shadow-pill` | `0 1px 2px rgb(0 0 0 / 0.06), 0 2px 8px rgb(0 0 0 / 0.05)` | neu | aktive Pille |
| `--font-sans` | `"Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif` | Plus Jakarta | alles |
| `--font-label` | `"JetBrains Mono", ui-monospace, "Cascadia Mono", Consolas, monospace` | neu | **nur** Mono-Etiketten (Rolle „Etikett“) |
| `--font-code` | `"Cascadia Mono", "SFMono-Regular", Consolas, monospace` | fest in `.log-tail` | Code/Log, Wert unverändert (erst in D8 als Token) |
| `--text-base` | `14px` | neu | Text, Felder, Bedienung |
| `--text-small` | `12px` | neu | Nebeninfos |
| `--text-label` | `11px` | neu | nur Mono-Etiketten |

Checkbox-Radius `4px`: Die Checkboxen sind nativ und bekommen keinen Radius aus den Tokens. **Keine Regel darf `input` ohne Ausschluss von `[type="checkbox"]` runden.**

### 3.2 Abbildung Mail Desk (Tailwind/shadcn) → eigenes CSS

| Mail Desk (Wert hinter `neu:`) | Hier |
|---|---|
| `bg-canvas` an der Wurzel | `:root`/`body { background: hsl(var(--canvas)) }`, `.top-bar` `hsl(var(--canvas) / 0.92)` |
| Karte `bg-card rounded-2xl shadow-card border-0` | `.panel`, `.empty-state` (allein stehend), `.sidebar` |
| Zeile/Gruppe `bg-surface`, ohne Rand, `rounded-xl` | `.job-row`, `.metric`, `.table-state`, `.progress-line`, `.help-box`, `.compare-card`, `.stage-card`, `.panel .empty-state`, `.setting-preview` |
| Input/Textarea/SelectTrigger `bg-card border-input rounded-md` | `.form-field input/select/textarea`, `.book-select`, `.table-input`, `textarea.setting-editor`, rohe Felder in `td` |
| Button `outline`: `bg-card border-input`, Hover `bg-accent` | `.button.secondary` (Hover `--surface`; Orange-Hover wie shadcn wäre zu laut) |
| Tabs-Leiste `rounded-full bg-surface`, aktiver Reiter `rounded-full shadow-pill` weiß | `.filter-row` + `.filter-row .button(.active)` |
| Menü/Popover/Select-Liste `rounded-xl shadow-card border-0`, Einträge `rounded-lg` | **entfällt** – keine solchen Bauteile (native `<select>`, `window.confirm` lassen sich nicht stylen) |
| Checkbox `rounded-[4px]` | entfällt – native Checkbox, nicht anfassen |
| Etikett `font-etikett text-[11px] uppercase tracking-[0.04em] rounded-[6px] px-1.5 py-1 leading-none`, Gewicht 500 | zentraler Etikett-Block am Dateiende: Typo-Gruppe + Chip-Gruppe (siehe D3) |
| `font-sans: Inter`, `font-etikett: JetBrains Mono` (nicht `mono`) | `--font-sans`, `--font-label`; `--font-code` bleibt eigener Stapel |

### 3.3 Klassenzuordnung alt → neu (Kurzfassung; Details je Phase)

| Selektor | Alt | Neu | Phase |
|---|---|---|---|
| `:root`, `body` Grund | `--background` | `--canvas` | D4 |
| `.panel` | Rand + Schatten 0 2px 12px | kein Rand, `--shadow-card` | D2 |
| `.empty-state` | Rand, Karte | allein: Karte mit Schatten; in `.panel`: `--surface` | D2 |
| `.button` | Radius 12, Rand 0 | Radius 14, Rand `1px transparent`, Gewicht 600 | D2 |
| `.button.secondary` | Orange-Tönung | Umriss weiß, Rand `--input` | D2 |
| `.button.ghost` | ungestylt | `--surface`, Hover `--muted` | D2 |
| `.filter-row` | lose Buttons | Segment-Pille | D2 |
| `.icon-button` | `--muted`, 12px | `--surface`, rund | D2 |
| Felder | Rand `--border`, Grund `--background`, 8px | Rand `--input`, Grund `--card`, 14px | D3 |
| `th`, `.field-label`, `.issue-badge` | 11–12px, 800 | Mono-Etikett | D3 |
| `.hint` | ungestylt | 12px Nebentext | D3 |
| `.sidebar` | volle Höhe, `border-right` | schwebende Karte | D4 |
| `.nav-item` | 12px, Hover `--secondary` | Pille, Hover `--surface` | D4 |
| `.top-bar` | `border-bottom`, `--background` | ohne Linie, `--canvas` | D4 |
| `.context-bar span`, `.top-status`, `.missing-chip`, `.job-row em` | Pillen/Text | Mono-Etikett | D4 |
| `.compare-card`, `.style-test-text`, `.command-preview > span` | Rahmen-Kästen | Fläche / Etikett | D5 |
| `.stage-card`, `.note-card`, `.stage-state` | Rahmen-Kästen | Fläche / weiße Karte / Etikett | D6 |
| `.setting-preview` | Rahmen | Fläche | D7 |

---

## 4. Arbeitsweise, Branch, Commits

- **Branch:** `design/flaechen-dashboard`, abgezweigt vom aktuellen Branch `feature/editions-module` (`git switch -c design/flaechen-dashboard`). Nie auf `main` arbeiten. **Kein Push** ohne ausdrückliche Freigabe des Nutzers.
  Hinweis zum Zusammenführen: `feature/editions-module` liegt 30 Commits vor `main`. Der Design-Branch enthält diese Commits; er wird erst nach (oder zusammen mit) dem Editions-Branch nach `main` gebracht. Das entscheidet der Nutzer.
- **Fremde Änderungen im Arbeitsbaum:** Beim Planen lagen geänderte/ungetrackte Dateien unter `books/aelita/…` im Baum. Die gehören **nicht** zu dieser Arbeit: nicht stagen, nicht stashen, nicht zurücksetzen. **Nie `git add -A` oder `git add .`** – immer genaue Pfade.
- **Ein Commit pro Phase** (D0–D8), nur mit grünen Prüfungen. Nachricht per Datei: Text in eine Datei im Scratchpad/Temp schreiben, dann `git commit -F <datei>`. Letzte Zeile jeder Nachricht:
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`
- **Prüfbefehle je Phase** (alle müssen grün sein):
  ```powershell
  # Repo-Root C:\code\peter-the-one
  .\.venv\Scripts\python.exe -m unittest discover -s tests
  # in C:\code\peter-the-one\webapp\frontend
  npx tsc --noEmit
  npx vitest run
  npm run build
  ```
  Danach `git status --short`: Es dürfen nur die in der Phase genannten Dateien geändert sein (plus die fremden `books/aelita/…`-Dateien von vorher). `dist/` ist ignoriert.
- **Nach jeder Phase stoppen** und dem Nutzer berichten: was geändert wurde, Prüfergebnisse, Commit-Hash, was er im Browser öffnen soll und worauf er achten soll, was nicht prüfbar war. Erst nach Rückmeldung weiter.
- **Rollback:** vor dem Commit `git restore -- webapp/frontend/src/styles.css` (bzw. die betroffene Datei); nach dem Commit `git revert <hash>` (kein `reset --hard`).

### 4.1 Allgemeine CSS-Regeln für den Umsetzer

1. **Nur `styles.css` ändern**, außer wo eine Phase ausdrücklich eine andere Datei nennt (D1 ggf. `main.tsx`/`package*.json`, D6 ggf. `ModelsPage.tsx`, D8 Doku).
2. Werte **nur über Tokens** (`hsl(var(--…))`, `var(--radius-…)`, `var(--shadow-…)`, `var(--text-…)`). Keine neuen festen px-Radien, Farben, Schatten.
3. **Bestehende Regeln an Ort und Stelle ändern** (gleiche Position in der Datei), damit die Reihenfolge erhalten bleibt. Neue Regeln dort einfügen, wo die Phase es sagt.
4. **Spezifität/Reihenfolge:** Bei gleicher Spezifität gewinnt die spätere Regel. Wer einen Hintergrund für ein klickbares Element setzt, setzt den `:hover`-Zustand **danach** und mit mindestens gleicher Spezifität; `.active`/`.selected` stehen **nach** `:hover` oder schließen Hover per `:not(.active)` aus.
5. Kein `outline: none`, kein Entfernen von Fokuszuständen.
6. Keine Klassen umbenennen, kein JSX-Umbau. `data-testid`, `aria-label`, `id`, Texte bleiben.
7. Status-Farben (`--success`, `--warning`, `--destructive`), Log-Farben (`.log-tail`, `.log-line.*`) und Lesetext (`.style-test-text`, Georgia) bleiben farblich und in der Schrift unverändert. Code (`code`, `pre`, `.log-tail`) behält seine Schrift.
8. Handy-Layout: Die `@media`-Blöcke nur dort ergänzen, wo es eine Phase sagt (D4 Seitenleiste). Keine neuen Breakpoints.

---

## 5. Phasen

> Zeilennummern beziehen sich auf `styles.css` im Stand vor D1; sie verschieben sich. Immer am **Selektor** orientieren.

### D0 – Vorbereitung (kein Design-Code)

**Ziel:** Eigener Branch, Ausgangsmessung, Plan-Dokumente committet.

- D0.1 `git status --short --branch` prüfen: Branch `feature/editions-module`. Fremde Änderungen notieren, nicht anfassen.
- D0.2 `git switch -c design/flaechen-dashboard`.
- D0.3 Ausgangsprüfung: alle vier Prüfbefehle (Abschnitt 4) laufen grün. Wenn schon vorher etwas rot ist: **stoppen und dem Nutzer melden** (nicht reparieren).
- D0.4 Zählung fester Werte mit den Befehlen aus D8.1 ausführen und das Ergebnis in die Checkliste (Abschnitt „Zählung“) eintragen. Erwartung: Radius fest 28, Schatten fest 1, feste Farben 5, `13px` 12, Gewicht `800` 7, Inline-Styles 1.
- D0.5 Ausgangs-Screenshots aller Routen (Abschnitt 7), nur für den eigenen Vergleich; nicht ins Repo.
- D0.6 Commit nur der zwei Plan-Dateien: `git add docs/plan-design-flaechen.md docs/plan-design-flaechen-checkliste.md`.

**Commit:** `docs: Plan Design Flaechen fuer das React-Dashboard`
**Abnahme:** Branch existiert, Prüfungen grün, Zählung eingetragen.

### D1 – Tokens und Schrift (sonst nichts)

**Ziel:** Alle Tokens aus 3.1 stehen im `:root`, die Schrift ist Inter (+ JetBrains Mono verfügbar). Keine Selektoren außer `:root` werden geändert.
**Dateien:** `webapp/frontend/src/styles.css`; bei Variante A zusätzlich `webapp/frontend/src/main.tsx`, `webapp/frontend/package.json`, `webapp/frontend/package-lock.json`.

- D1.1 Zeile 1 (`@import … Plus+Jakarta+Sans …`):
  - Variante B: ersetzen durch
    `@import url("https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@500&display=swap");`
  - Variante A: Zeile löschen (Schrift kommt aus D1.6).
- D1.2 `:root`-Block ersetzen durch (Reihenfolge und Kommentar genau so):
  ```css
  :root {
    /* Design "Flaechen" - Tokens. Plan: docs/plan-design-flaechen.md
       --canvas ist NUR der graue Seitengrund. --background bleibt hell (nicht grau). */
    --canvas: 220 15% 93%;
    --surface: 220 15% 96%;
    --background: 220 20% 98%;
    --foreground: 220 13% 13%;
    --card: 0 0% 100%;
    --primary: 28 95% 55%;
    --primary-foreground: 0 0% 100%;
    --secondary: 28 30% 95%;
    --secondary-foreground: 28 50% 35%;
    --muted: 220 13% 92%;
    --muted-foreground: 220 9% 46%;
    --border: 220 13% 90%;
    --input: 220 13% 79%;
    --success: 142 55% 38%;
    --warning: 38 92% 50%;
    --destructive: 0 84% 60%;

    --radius: 1rem;
    --radius-control: calc(var(--radius) - 2px);
    --radius-inner: 12px;
    --radius-item: 8px;
    --radius-label: 6px;
    --radius-pill: 999px;

    --shadow-card: 0 1px 2px rgb(0 0 0 / 0.04), 0 4px 16px rgb(0 0 0 / 0.04);
    --shadow-pill: 0 1px 2px rgb(0 0 0 / 0.06), 0 2px 8px rgb(0 0 0 / 0.05);

    --font-sans: "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --font-label: "JetBrains Mono", ui-monospace, "Cascadia Mono", Consolas, monospace;
    --text-base: 14px;
    --text-small: 12px;
    --text-label: 11px;

    color: hsl(var(--foreground));
    background: hsl(var(--background));
    font-family: var(--font-sans);
    font-synthesis: none;
    text-rendering: optimizeLegibility;
    -webkit-font-smoothing: antialiased;
  }
  ```
- D1.3 Nichts sonst in `styles.css` ändern (auch nicht `body`).
- D1.4 Prüfbefehle; `npm run build` muss ohne Warnung zu fehlenden Importen durchlaufen.
- D1.5 Browser: Übersicht öffnen, per JS prüfen: `getComputedStyle(document.body).fontFamily` beginnt mit `Inter`; `document.fonts.check('400 14px Inter')` → `true` (bei B nur mit Internet).
- D1.6 **Nur bei Variante A (Freigabe F1):** in `webapp/frontend` `npm install @fontsource/inter @fontsource/jetbrains-mono` (Versionen `^5`). In `src/main.tsx` **vor** `import "./styles.css";` einfügen:
  ```ts
  import "@fontsource/inter/300.css";
  import "@fontsource/inter/400.css";
  import "@fontsource/inter/500.css";
  import "@fontsource/inter/600.css";
  import "@fontsource/inter/700.css";
  import "@fontsource/jetbrains-mono/500.css";
  ```
  Nach `npm run build` müssen `dist/assets/*.woff2` existieren (`ls webapp/frontend/dist/assets/*.woff2`). Netz im Browser (DevTools) zeigt keine Anfrage an `fonts.googleapis.com`.
  Wird F1 erst später mit A beantwortet: D1.6 als eigener kleiner Commit nachholen (`feat(dashboard): Schriften lokal gebuendelt (Inter, JetBrains Mono)`), dabei D1.1-B-Import wieder löschen.

**Nicht-Ziele:** keine Selektor-Änderung, kein Canvas am Body, keine Radien/Schatten an Bauteilen.
**Abnahme:** Prüfungen grün; Seite sieht fast aus wie vorher, nur Schrift Inter und neutralere Grautöne; nichts verrutscht oder kaputt.
**Nutzer im Browser:** `http://127.0.0.1:8000/books/aelita/overview` (nach `python tools/start_dashboard.py --build`). Achten auf: neue Schrift überall (auch kyrillische Kapitelnamen in der Kapiteltabelle jetzt in Inter), Texte nicht abgeschnitten, Tabelle nicht breiter als vorher.
**Commit:** `feat(dashboard): Design Flaechen D1 - Tokens und Schrift Inter`

### D2 – Grundbauteile I: Karten, Buttons, Umschalter-Pille

**Ziel:** Karten ohne Rand mit Kartenschatten; Buttons mit Basisradius und klaren Varianten; `.filter-row` als Segment-Pille.
**Datei:** nur `styles.css`.

- D2.1 `.panel`: `border: 0;` · `border-radius: var(--radius);` · `background: hsl(var(--card));` · `box-shadow: var(--shadow-card);` · `padding: 20px;` (bleibt).
- D2.2 `.empty-state`: `border: 0;` · `border-radius: var(--radius);` · `background: hsl(var(--card));` · **neu** `box-shadow: var(--shadow-card);`.
  Direkt danach **neue Regel**: `.panel .empty-state { background: hsl(var(--surface)); box-shadow: none; }`
- D2.3 `.empty-state.compact`: `background: hsl(var(--muted))` → `hsl(var(--surface))`; **neu** `box-shadow: none;` und `border-radius: var(--radius-inner);`; `font-size: 13px` → `var(--text-base)`.
- D2.4 Gemeinsame Regel `.button, .icon-button`: `border: 0` → `border: 1px solid transparent;` · `border-radius: 12px` → `var(--radius-control)` · `font-size: 14px` → `var(--text-base)` · `font-weight: 700` → `600`.
- D2.5 Alte Regel `.button.ghost.active` (heute vor `.table-wrap-scroll`) **löschen**; sie wird in D2.8 neu gesetzt.
- D2.6 `.button.secondary`: `background: hsl(var(--card));` · `border-color: hsl(var(--input));` · `color: hsl(var(--foreground));`.
- D2.7 `.icon-button`: `background: hsl(var(--muted))` → `hsl(var(--surface))`; **neu** `border-radius: var(--radius-pill);`.
- D2.8 **Neuer Block direkt nach `.icon-button.small`** (Kommentar `/* Buttons: Zustaende (Flaechen) */`), genau in dieser Reihenfolge:
  ```css
  .button.primary:hover:not(:disabled) {
    background: hsl(var(--primary) / 0.9);
  }

  .button.secondary:hover:not(:disabled) {
    background: hsl(var(--surface));
  }

  .button.ghost {
    background: hsl(var(--surface));
    color: hsl(var(--foreground));
  }

  .button.ghost:hover:not(:disabled),
  .icon-button:hover:not(:disabled) {
    background: hsl(var(--muted));
  }

  .button.ghost.active {
    border-color: transparent;
    background: hsl(var(--card));
    color: hsl(var(--foreground));
    box-shadow: var(--shadow-pill);
  }

  /* Umschalter als Segment-Pille (Uebersicht: Alle / Fehlend / Fertig) */
  .filter-row .button {
    border-radius: var(--radius-pill);
    background: transparent;
    color: hsl(var(--muted-foreground));
  }

  .filter-row .button:not(.active):hover:not(:disabled) {
    background: transparent;
    color: hsl(var(--foreground));
  }

  .filter-row .button.active {
    background: hsl(var(--card));
    color: hsl(var(--foreground));
    box-shadow: var(--shadow-pill);
  }
  ```
- D2.9 `.filter-row` (an Ort und Stelle): `gap: 6px` → `2px`; **neu** `padding: 3px;` · `border-radius: var(--radius-pill);` · `background: hsl(var(--surface));`.

**Nicht-Ziele:** keine Felder, keine Seitenleiste, keine Etiketten.
**Stolpersteine:** `.button.compact` (Höhe 32, 12px) bleibt; durch `border: 1px solid transparent` ändert sich die Höhe nicht (`box-sizing: border-box`). `<a class="button secondary link-button">` (Log öffnen) bekommt ebenfalls den Umriss – gewollt.
**Abnahme:** Panels ohne Rand mit weichem Schatten; „Kosten schätzen“/„Stop“ (secondary) weiß mit grauem Rand; ghost-Buttons hellgrau, Hover dunkler; Primär-Buttons orange mit leichtem Hover; Umschalter Alle/Fehlend/Fertig als Pille, aktiver Eintrag weiß mit Schatten, Hover auf inaktiven nur Textfarbe.
**Nutzer im Browser:** `/books/aelita/overview` (Kapiteltabelle-Umschalter, Hintergrundjobs-„Stop“), `/books/aelita/review` (ghost-Buttons Plan/Stage/Promote), `/books/aelita/edition` (Stufenköpfe sind ghost-Buttons – dürfen in D2 noch grau wirken).
**Commit:** `feat(dashboard): Design Flaechen D2 - Karten, Buttons, Umschalter-Pille`

### D3 – Grundbauteile II: Felder, Etiketten, Hinweise, Tabellen, Statusboxen

**Ziel:** Weiße Felder mit kräftigerem Rand; zentraler Etikett-Block; `.hint` definiert; Tabellen und Boxen auf Tokens.
**Datei:** nur `styles.css`.

- D3.1 Felder – jeweils `border: 1px solid hsl(var(--border))` → `hsl(var(--input))`, `border-radius: 8px` → `var(--radius-control)`, `background: hsl(var(--background))` → `hsl(var(--card))`:
  - `.book-select`
  - `.table-input` (zusätzlich `font-size: 13px` → `var(--text-base)`)
  - `.form-field select, .form-field input`
  - `.form-field textarea.setting-editor, textarea.setting-editor`
  - `.form-field textarea` (**Achtung: steht ganz am Dateiende** nach dem Edition-Abschnitt und würde sonst die anderen überschreiben)
- D3.2 `.form-field span, .toggle-row span`: `font-weight: 800` → `600` (Größe 12px und Farbe bleiben).
- D3.3 **Neue Regel direkt nach `.muted-note`:**
  ```css
  .hint {
    color: hsl(var(--muted-foreground));
    font-size: var(--text-small);
    line-height: 1.45;
  }
  ```
- D3.4 `table`: `font-size: 13px` → `var(--text-base)`. `th, td` bleibt (Linie nutzt schon `--border`).
- D3.5 `th`: `font-size: 11px` und `font-weight: 800` **entfernen** (kommt aus dem Etikett-Block); `color` und `text-transform` können bleiben.
- D3.6 `.table-state`: `background` → `hsl(var(--surface))`, `border-radius: 12px` → `var(--radius-inner)`, `font-size: 13px` → `var(--text-base)`.
- D3.7 `.error-box`, `.success-box`: nur `border-radius: 12px` → `var(--radius-inner)` und `font-size: 13px` → `var(--text-base)`. Farben und Rand bleiben (Status).
- D3.8 `.help-box`: `border` → `0`, `background` → `hsl(var(--surface))`, `border-radius` → `var(--radius-inner)`, `font-size` → `var(--text-base)`.
- D3.9 `.issue-badge`: `border-radius`, `padding`, `font-size`, `font-weight` **entfernen** (Farben bleiben: `--destructive`-Tönung).
- D3.10 Gruppe `.brand-subtitle, .field-label, .job-row em { font-size: 12px; font-weight: 600 }`: `.field-label` aus der Liste entfernen (`.job-row em` bleibt bis D4).
- D3.11 **Neuer Etikett-Block ganz am Dateiende** (nach `.form-field textarea`):
  ```css
  /* Mono-Etikett (Schrift-Rolle "Etikett"): nur Status-/Typ-Marker, Metadaten,
     Modell-/Schluesselnamen, Tabellenkoepfe, kleine Abschnittsueberschriften. */
  th,
  .field-label,
  .issue-badge {
    font-family: var(--font-label);
    font-size: var(--text-label);
    font-style: normal;
    font-weight: 500;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  /* Etikett als Chip (blasse Flaeche kommt aus der jeweiligen Regel).
     KEIN display hier: der Block steht am Dateiende und wuerde sonst
     display:none aus @media-Regeln ueberschreiben (z. B. .top-status unter 900px). */
  .issue-badge {
    border-radius: var(--radius-label);
    padding: 4px 6px;
    line-height: 1;
  }
  ```
  Spätere Phasen erweitern **nur die Selektorlisten** dieser zwei Regeln.

**Nicht-Ziele:** keine Seitenleiste/Kopfzeile, keine seitenbezogenen Klassen.
**Stolpersteine:** Checkboxen liegen in `.toggle-row` bzw. `<td>`, nicht in `.form-field` – trotzdem keine neue Regel der Form `input { … }` ohne `:not([type="checkbox"])`. Inter ist breiter als Plus Jakarta – Tabellen mit `white-space: nowrap` können breiter werden; `.table-wrap` scrollt horizontal (gewollt, kein Strukturumbau).
**Abnahme:** Alle Auswahl- und Textfelder weiß mit grauem Rand, 14px-Rundung; Tabellenköpfe in Mono-Großbuchstaben 11px; Fehler-Plaketten Mono-Etikett rot getönt; Hinweistexte grau 12px.
**Nutzer im Browser:** `/books/aelita/translate` (Formular), `/books/aelita/names` (Tabellenfelder), `/books/aelita/settings` (Textfeld), `/books/aelita/edition` (Hinweise `.hint`, Tabellenköpfe). Achten auf: Felder auf weißen Karten erkennbar; Checkboxen eckig wie vorher; Fokus (Tab-Taste) sichtbar.
**Commit:** `feat(dashboard): Design Flaechen D3 - Felder, Etiketten, Hinweise, Tabellen`

### D4 – Hauptansicht: App-Rahmen + Übersicht

**Ziel:** Grauer Grund, Seitenleiste als Karte, Kopfzeile ohne Linie, Übersicht mit Flächen statt Kästen, Metadaten als Etiketten.
**Datei:** nur `styles.css`.

- D4.1 `:root`: `background: hsl(var(--background))` → `hsl(var(--canvas))`. `body`: ebenso → `hsl(var(--canvas))`.
- D4.2 `.sidebar`: `border-right` **entfernen**; `top: 0` → `12px`; `height: 100vh` → `calc(100vh - 24px)`; **neu** `margin: 12px 0 12px 12px;` · `border-radius: var(--radius);` · `box-shadow: var(--shadow-card);` (Hintergrund `--card` bleibt).
- D4.3 Im Block `@media (max-width: 900px)` in der vorhandenen Regel `.sidebar { … }` ergänzen: `top: 0; height: 100vh; margin: 0; border-radius: 0;` (Off-Canvas bleibt exakt wie vorher).
- D4.4 `.nav-item`: `border-radius: 12px` → `var(--radius-pill)`. `.nav-item:hover`: `background` → `hsl(var(--surface))`. `.nav-item.active` bleibt und steht nach `:hover`.
- D4.5 `.sidebar-note`: `border-radius` → `var(--radius-inner)`, `background` → `hsl(var(--surface))`, `color` → `hsl(var(--muted-foreground))`.
- D4.6 `.top-bar`: `border-bottom` **entfernen**; `background: hsl(var(--background) / 0.92)` → `hsl(var(--canvas) / 0.92)`.
- D4.7 `.top-status`: `border-radius`, `padding`, `font-size`, `font-weight` entfernen (Farben bleiben). Zur Etikett-Typo- **und** Chip-Liste hinzufügen.
- D4.8 `.context-bar span`: `border` entfernen; `border-radius`, `padding`, `font-size`, `font-weight` entfernen; `background: hsl(var(--card))` bleibt; **neu** `color: hsl(var(--muted-foreground));`. Zur Etikett-Typo- und Chip-Liste hinzufügen.
- D4.9 `.metric`: `border-radius` → `var(--radius-inner)`, `background` → `hsl(var(--surface))`.
- D4.10 `.missing-chip`: `border` entfernen; `background` → `hsl(var(--surface))`; `border-radius`, `padding`, `font-size`, `font-weight` entfernen; `color` (`--warning`) und `font-variant-numeric` bleiben. Zur Etikett-Typo- und Chip-Liste hinzufügen.
- D4.11 `.job-row`: `border-radius` → `var(--radius-inner)`, `background` → `hsl(var(--surface))`. **Neue Regel zwischen `.job-row` und `.job-row.selected`:** `.job-row:hover { background: hsl(var(--muted)); }`. `.job-row.selected` bleibt danach (gewinnt).
- D4.12 Gruppe `.brand-subtitle, .job-row em`: `.job-row em` entfernen. **Neue Regel** direkt nach `.job-row strong, .job-row small`: `.job-row em { background: hsl(var(--card)); color: hsl(var(--muted-foreground)); }`. `.job-row em` zur Etikett-Typo- und Chip-Liste hinzufügen (`font-style: normal` steckt im Block).
- D4.13 `.progress-line`: `border-radius` → `var(--radius-inner)`, `background` → `hsl(var(--surface))`, `font-size` → `var(--text-base)`.
- D4.14 `.log-tail`: nur `border-radius: 12px` → `var(--radius-inner)`. Farben, Schrift, Rand bleiben.
- D4.15 `.action-row code`: `border-radius: 8px` → `var(--radius-item)`, `background` → `hsl(var(--surface))`.
- D4.16 `.panel-header p, .job-detail-head p, .empty-state p`: `font-size: 13px` → `var(--text-base)`.

**Nicht-Ziele:** Grid-Spalten (`280px`), Breakpoints, JSX bleiben. `.coverage-bar` (Spur `--muted`) und `.status-dot` bleiben.
**Stolpersteine:** `.nav-item.active` muss nach `.nav-item:hover` stehen (heute so). `.job-row.selected` nach `.job-row:hover`. Seitenleiste unter 900px: nach D4.3 prüfen, dass sie geschlossen vollständig verschwindet (kein 12px-Streifen) und geöffnet bündig am Rand sitzt.
**Abnahme:** grauer Seitengrund; weiße Seitenleiste schwebt mit Abstand; keine Linie unter der Kopfzeile; Übersicht: Kennzahlen, Jobzeilen, Fortschritt als hellgraue Flächen; Kontextleiste als weiße Mono-Etiketten; Status „completed/failed“ in Jobzeilen als kleines Etikett; Statuspunkte farbig wie vorher.
**Nutzer im Browser:** `/books/aelita/overview` (Desktop) und dieselbe URL in schmalem Fenster (< 900px: Menü-Button, Seitenleiste ein-/ausfahren). Achten auf: Großbuchstaben-Etiketten lesbar (Annahme A6), Hover auf Jobzeilen, ausgewählte Jobzeile orange getönt.
**Commit:** `feat(dashboard): Design Flaechen D4 - App-Rahmen und Uebersicht`

### D5 – Arbeitsseiten: Übersetzen, Stiltest, Review, Export

**Ziel:** Seitenbezogene Kästen in Flächen umwandeln; restliche Bauteile wirken schon aus D2–D4.
**Datei:** nur `styles.css`.

- D5.1 `.compare-card` (liegt in `.panel`): `border` entfernen, `border-radius: var(--radius)` → `var(--radius-inner)`, `background` → `hsl(var(--surface))`.
- D5.2 `.compare-card code`: `border-radius` → `var(--radius-item)`, `background` → `hsl(var(--card))` (weiß auf Fläche). Schrift bleibt.
- D5.3 `.style-test-text`: `border-radius: 12px` → `var(--radius-inner)`, `background: hsl(var(--background))` → `hsl(var(--card))`. Rand (`--border`, weich) bleibt – sonst wäre das weiße Feld im Setup (weiß auf weiß) unsichtbar. Schrift Georgia und 14/13px bleiben.
- D5.4 **Neue Regel** direkt nach `.command-preview`: `.command-preview > span { color: hsl(var(--muted-foreground)); }` und `.command-preview > span` zur **Etikett-Typo-Liste** (nicht Chip) hinzufügen. (Überschriften wie „Geplantes Kommando“, „Kostenvorschau …“.)
- D5.5 Sichtprüfung der vier Seiten; nur wenn ein Element noch einen `--background`-Grund oder einen 1px-Kastenrand **innerhalb einer Karte** zeigt, das entsprechend 4.1 umstellen und in der Checkliste unter D5.5 notieren (Selektor + Änderung).

**Nicht-Ziele:** `.style-test-line.*`, `.compare-metrics` (Farben), `.log-tail` bleiben.
**Abnahme:** Stiltest-Vergleich: vier hellgraue Spalten-Flächen, darin weiße Lesetexte; Kommando-Vorschauen mit Mono-Überschrift; Review-/Export-Formulare wie in D3.
**Nutzer im Browser:** `/books/aelita/translate`, `/books/aelita/style-test`, `/books/aelita/review`, `/books/aelita/export` (inkl. Karten Marketingpaket und X-Clip unten). Achten auf: Stiltest bei 1100–1400px Breite (horizontales Scrollen wie vorher), dunkle Log-/Kommando-Kästen unverändert.
**Commit:** `feat(dashboard): Design Flaechen D5 - Uebersetzen, Stiltest, Review, Export`

### D6 – Edition und Modelle

**Ziel:** Wizard-Stufen als Flächen, Notizkarten weiß, rohe Tabellenfelder gestylt; Modelle-Seite optional mit neutralen Chips.
**Dateien:** `styles.css`; nur bei Freigabe F2 zusätzlich `webapp/frontend/src/ModelsPage.tsx`.

- D6.1 `.stage-card`: `border` entfernen, `border-radius: 12px` → `var(--radius-inner)`, `background: hsl(var(--background))` → `hsl(var(--surface))`. `[data-state]`-Deckkraft bleibt.
- D6.2 **Neue Regeln** direkt nach `.stage-head` (Kopf ist `button ghost` – muss nach dem Buttons-Block aus D2.8 stehen, was am Dateiende gegeben ist):
  ```css
  .stage-card .stage-head {
    border-radius: var(--radius-inner);
    background: transparent;
  }

  .stage-card .stage-head:hover:not(:disabled) {
    background: hsl(var(--muted));
  }
  ```
- D6.3 `.stage-state`: `font-size`, `font-weight` entfernen; **neu** `background: hsl(var(--card));`. Zur Etikett-Typo- und Chip-Liste hinzufügen.
- D6.4 `.stage-summary`: `font-size: 13px` → `var(--text-small)`.
- D6.5 `.stage-body`: bleibt (weiche Linie `--border`).
- D6.6 `.note-card`: `border: 1px solid hsl(var(--border))` → `1px solid transparent`; `border-radius: 10px` → `var(--radius-inner)`; **neu** `background: hsl(var(--card));`. `.note-card[data-status="approved"]` (Rand `--success / 0.5`) bleibt und wirkt weiter.
- D6.7 **Neue Regel** nach `.note-context mark` (rohe Felder in Wizard-Tabellen, heute Browser-Standard):
  ```css
  td > input:not([type="checkbox"]):not([type="radio"]):not(.table-input),
  td > select {
    min-width: 0;
    height: 32px;
    border: 1px solid hsl(var(--input));
    border-radius: var(--radius-control);
    background: hsl(var(--card));
    color: hsl(var(--foreground));
    padding: 0 10px;
    font-size: var(--text-base);
  }
  ```
  (Keine Breite setzen – die Spalten bleiben, wie sie sind.)
- D6.8 **Nur bei Freigabe F2:** `ModelsPage.tsx` Zeile 52: `className="issue-badge"` → `className="model-chip"`. In `styles.css` nach `.issue-badge` neu: `.model-chip { display: inline-flex; align-items: center; gap: 6px; background: hsl(var(--surface)); color: hsl(var(--foreground)); }` und `.model-chip` zur Etikett-Typo- und Chip-Liste hinzufügen. Der `×`-Button darin (`button secondary compact`) bleibt unverändert, `aria-label` bleibt. Ohne Freigabe: D6.8 als „entfällt (F2 offen)“ abhaken.
- D6.9 `ModelPicker.tsx`: keine Änderung (nutzt `.form-field`/`.hint`).

**Nicht-Ziele:** keine Änderung an `window.confirm`-Dialogen (nicht stylbar); `data-testid` (`edition-wizard`, `estimate-result` …) unverändert.
**Abnahme:** Wizard: neun hellgraue Stufenflächen ohne Rahmen; Kopfzeile jeder Stufe mit Statuspunkt, Mono-Status-Etikett (weiß), Zusammenfassung 12px; offene Stufe zeigt weiße Notizkarten, freigegebene mit grünem Rand; Felder in der Figurentabelle weiß gerahmt, Checkbox „Hauptfigur“ eckig.
**Nutzer im Browser:** `/books/aelita/edition` (Stufen auf-/zuklappen, Stufe „Figuren prüfen“ und „Fußnoten prüfen“, falls Daten vorhanden), `/books/aelita/models`. Achten auf: Hover über Stufenköpfen, Kurzliste der Modelle (rot oder neutral, je nach F2).
**Commit:** `feat(dashboard): Design Flaechen D6 - Edition und Modelle`

### D7 – Restliche Seiten: Bilder, Namen, Logs, Buch-Setup, Buch-Settings, Website

**Ziel:** Restliche seitenbezogene Kästen umstellen; alle Seiten einmal sichten.
**Datei:** nur `styles.css`.

- D7.1 `.setting-preview` (Seite Bilder): `border` entfernen, `border-radius: 8px` → `var(--radius-inner)`, `background: hsl(var(--muted) / 0.35)` → `hsl(var(--surface))`, `font-size: 13px` → `var(--text-base)`.
- D7.2 Sichtprüfung `/books/aelita/images`, `/names`, `/logs`, `/setup`, `/settings`, `/website`: allein stehende `.empty-state` (Logs ohne Einträge, Settings, Platzhalter) müssen weiße Karten mit Schatten sein, in Panels hellgraue Flächen.
- D7.3 `/website`: hat eigene Seitenleiste über `Sidebar` – muss wie in D4 aussehen.
- D7.4 Wie D5.5: Fundstellen mit Rahmen-Kasten in Karten oder `--background`-Grund nach 4.1 umstellen und in der Checkliste notieren.

**Abnahme:** keine Seite zeigt mehr umrandete Kästen in Karten (außer Status-/Fehlerboxen, Notizkarte „freigegeben“, Lesetext-Rahmen, Log-Kasten).
**Nutzer im Browser:** die sechs URLs oben. Achten auf: Namen-Tabelle (Felder weiß, Spaltenbreiten), Logs (Liste links als Flächen, Log-Kasten dunkel), Buch-Settings (Textfelder).
**Commit:** `feat(dashboard): Design Flaechen D7 - Bilder, Namen, Logs, Setup, Settings, Website`

### D8 – Restwerte-Bereinigung, Zählung, Doku

**Ziel:** Feste Optik-Werte an den Tokens vorbei finden und umstellen; Zählung vorher/nachher; kurze Doku.
**Dateien:** `styles.css`, `docs/dashboard-design-system.md`, Checkliste.

- D8.1 Zählung (Git-Bash, Ordner `webapp/frontend/src`) **vor** den Änderungen dieser Phase, Ergebnis in die Checkliste:
  ```bash
  grep -o 'border-radius: [0-9][^;]*' styles.css | sort | uniq -c          # feste Radien
  grep -n 'box-shadow: [0-9]' styles.css                                    # feste Schatten
  grep -nE 'hsl\([0-9]|#[0-9a-fA-F]{3,8}\b|rgba?\(' styles.css | grep -v -- '--shadow-'   # feste Farben ausser Token-Schatten
  grep -o 'font-size: [0-9]*px' styles.css | sort | uniq -c
  grep -o 'font-weight: [0-9]*' styles.css | sort | uniq -c
  grep -n 'hsl(var(--background)' styles.css                                # Restnutzung --background
  grep -n 'font-family' styles.css
  grep -n 'style={{' *.tsx
  ```
- D8.2 Feste Radien: jede verbleibende `px`-Rundung auf das passende Token (`12px` → `--radius-inner`, `8px` → `--radius-item`, `999px` → `--radius-pill`, `10px` → `--radius-inner`). `inherit` (`.coverage-bar-fill`) bleibt. `.coverage-bar`, `.status-dot` (`999px`) → `var(--radius-pill)`.
- D8.3 Schatten: Es darf nur noch `var(--shadow-card)` / `var(--shadow-pill)` / `none` vorkommen.
- D8.4 Feste Farben: `.log-tail` (`230 25% 10%` / `230 20% 94%`) und `.log-line.error/.warning` **bleiben** (Code-/Log-Bereich, Statusfarben). `.nav-backdrop` `hsl(230 25% 8% / 0.35)` → `hsl(var(--foreground) / 0.35)`.
- D8.5 Gewichte: alle `font-weight: 800` → `700` (Inter ist nur bis 700 geladen). Betrifft nach D3–D6 noch `.brand`, `.compare-card-header span`, `.compare-metrics em` (Rest wurde schon entfernt).
- D8.6 Schriftgrößen: verbleibende `13px` → nach Tabelle in Annahme A7 (`.style-test-text.compact-text` bleibt 13px). `12px` → `var(--text-small)`, `14px` → `var(--text-base)`, `11px` → `var(--text-label)` nur wo es ein Etikett ist. Überschriften-Größen bleiben feste Werte.
- D8.7 `font-family` in `.log-tail`: Wert in neues Token `--font-code` im `:root` (hinter `--font-label`) verschieben und `font-family: var(--font-code);` setzen – Wert identisch.
- D8.8 `--background`: Restnutzungen (D8.1) müssen 0 sein. Variable bleibt im `:root` stehen (hell, mit Kommentar), wird aber nicht mehr für Seitengrund oder Felder verwendet.
- D8.9 Aufräumen eigener Reste: in Ursprungsregeln keine Eigenschaften stehen lassen, die der Etikett-Block ohnehin überschreibt (font-size/-weight/-family, padding, border-radius, text-transform an Etikett-Elementen).
- D8.10 Zählung **nach** den Änderungen (gleiche Befehle), Ergebnis in die Checkliste. Erwartung: feste Radien 0 (außer `inherit`), feste Schatten 0, feste Farben 4 (Log), `800` 0, `13px` 1 (Lesetext).
- D8.11 `docs/dashboard-design-system.md`: ganz oben einen kurzen Hinweis einfügen (3–5 Zeilen): Seit <Datum> gilt im React-Dashboard das Design „Flächen“; Tokens in `webapp/frontend/src/styles.css` (`:root`), Plan `docs/plan-design-flaechen.md`; Schrift Inter + JetBrains Mono (Etikett); Akzent unverändert `28 95% 55%`; die übrigen Abschnitte beschreiben den älteren Stand. Sonst nichts an der Datei ändern.
- D8.12 Checkliste: Gesamtstatus, Hashes, Zählung vollständig.

**Commit:** `feat(dashboard): Design Flaechen D8 - Restwerte auf Tokens, Doku` (Doku in denselben Commit ist hier vertretbar, da reine Design-Doku; alternativ zwei Commits).
**Nutzer im Browser:** Stichprobe aller Routen; achten auf: nichts hat sich gegenüber D7 sichtbar verändert, außer leicht dünnerer Schrift an früheren 800-Stellen und dem Abdunkler hinter der Handy-Navigation.

---

## 6. Stolpersteine und Regeln (Zusammenfassung für den Umsetzer)

1. **Hover nicht verlieren:** Neue Hintergründe an klickbaren Elementen (`.job-row`, `.button.*`, `.nav-item`, `.icon-button`, `.stage-head`, `.filter-row .button`) immer mit Hover-Regel danach. `.active`/`.selected` nach `:hover` bzw. Hover per `:not(.active)` ausschließen (Muster D2.8).
2. **Spezifität/Reihenfolge:** `.button.ghost` (0,2,0) vs. `.filter-row .button` (0,2,0) vs. `.stage-card .stage-head` (0,2,0) – gleich stark, die **spätere** gewinnt. Deshalb: Buttons-Block (D2.8) nach `.icon-button.small`, `.stage-card .stage-head` im Edition-Abschnitt am Ende, Etikett-Block ganz am Ende.
3. **`.form-field textarea` steht am Dateiende** und überschreibt frühere Feldregeln – bei Feldänderungen mitziehen. Ebenso gilt umgekehrt: Der Etikett-Block am Dateiende schlägt frühere `@media`-Regeln gleicher Spezifität. Deshalb setzt er **kein `display`** (sonst wäre `.top-status` am Handy wieder sichtbar). Nach D4 am Handy prüfen, dass „React/FastAPI“ oben rechts verborgen bleibt.
4. **Checkboxen nicht runden:** nativ, keine Regel `input { border-radius … }` ohne `:not([type="checkbox"])`.
5. **`--background` ≠ `--canvas`:** Grau nur an `:root`, `body`, `.top-bar`. Felder, Lesetext, Karten nie `--canvas`.
6. **Statusfarben bleiben:** `--success/--warning/--destructive`, `.status-dot.*`, `.text-ok/.text-warn`, `.metric.ok/.warn`, `.error-box`, `.success-box`, `.issue-badge`-Farben, `.note-card[data-status="approved"]`-Rand, `.note-context mark`.
7. **Schriften:** Code/Log (`code`, `pre`, `.log-tail`) behalten ihren Stapel; Lesetext Georgia bleibt; JetBrains Mono nur über `--font-label` im Etikett-Block. Nicht `font-family: monospace`-Stellen auf JetBrains umstellen.
8. **Keine Funktions-/Strukturänderung:** kein JSX-Umbau, keine neuen Wrapper, keine Klassen umbenennen. Einzige erlaubte TSX-Änderungen: D1.6 (Imports in `main.tsx`, nur Variante A) und D6.8 (ein Klassenname, nur F2). Alles andere, was JSX bräuchte, als **„Rückfrage an den Nutzer“** in der Checkliste notieren und nicht umsetzen.
9. **Tests/Selektoren:** Vitest-Tests prüfen keine Klassen; `data-testid` und `aria-label` bleiben unangetastet.
10. **Handy/Dunkelmodus:** Dunkelmodus existiert nicht; Handy nur D4.3.
11. **Keine neuen Abhängigkeiten** ohne Freigabe (nur D1.6 bei F1 = A).
12. **Git:** nur genaue Pfade stagen; fremde `books/…`-Änderungen nicht anfassen; kein Push; Commit-Nachricht per `git commit -F`.
13. **Nicht übernehmen:** Rahmen um die ganze App, röteres Orange, Versionsnummer als Chip, Avatar-Farben, zusätzliche Gruppen-Pillen um Werkzeugleisten-Icons.

---

## 7. Verifikation

### 7.1 Ohne Nutzer (Umsetzer, je Phase)

1. `npx tsc --noEmit`, `npx vitest run`, `npm run build` (in `webapp/frontend`), Python-Tests (Repo-Root). Alles grün.
2. Server starten (im Hintergrund, Bash-Werkzeug mit `run_in_background`):
   - Erst prüfen, ob schon ein Backend läuft: `curl -s http://127.0.0.1:8000/health`. Läuft eins (z. B. vom Nutzer), **mitbenutzen und nicht beenden**.
   - Sonst: `cd /c/code/peter-the-one && ./.venv/Scripts/python.exe tools/start_dashboard.py --no-build` (Port 8000).
   - Frontend mit Live-Neuladen: `cd /c/code/peter-the-one/webapp/frontend && npm run dev` (Port 5173, leitet `/api` an 8000 weiter).
3. Browser-Fenster (Claude-Browser-Werkzeuge): `preview_start` mit `url: http://127.0.0.1:5173/books/aelita/overview` (keine `.claude/launch.json` nötig; keine anlegen). Je betroffene Route: Screenshot; zusätzlich `read_page`/`get_page_text` zum Prüfen, dass Inhalte da sind.
4. Stichproben per `javascript_tool`:
   - `getComputedStyle(document.querySelector('.panel')).boxShadow` enthält `0.04`; `borderTopWidth` = `0px`.
   - `getComputedStyle(document.body).backgroundColor` = Canvas-Grau (ab D4).
   - `getComputedStyle(document.querySelector('th')).fontFamily` beginnt mit `"JetBrains Mono"` (ab D3); `document.fonts.check('500 11px "JetBrains Mono"')`.
   - `getComputedStyle(document.querySelector('input[type=checkbox]')).borderRadius` unverändert gegenüber D0.
5. Hover/Fokus: `computer` mit `hover` über Buttons/Jobzeilen/Stufenköpfe, Screenshot; Tab-Taste mehrfach (`key: Tab`) und prüfen, dass ein Fokusring sichtbar ist.
6. Handy: `resize_window` Preset `mobile`, Seite neu laden, Menü öffnen/schließen, Screenshot; danach **Preset `desktop`** zurücksetzen.
7. Kontrast: nur dokumentieren (Weiß auf `#F9851F` ≈ 2,5 : 1, unverändert gegenüber vorher).
8. Am Ende selbst gestartete Server beenden.

**Nicht prüfbar ohne Nutzer (ehrlich melden):** subjektiver Gesamteindruck; echte Daten in Stufen/Logs, die beim Test nicht vorhanden sind; Verhalten offline (Variante A) auf dem Rechner des Nutzers; Darstellung in anderen Browsern als Chromium.

### 7.2 Für den Nutzer

Start: `Dev-Start.cmd` oder `.\.venv\Scripts\python.exe tools/start_dashboard.py --build`, dann `http://127.0.0.1:8000/books/aelita/overview`. Je Phase nennt der Bericht die URLs und Prüfpunkte aus dem jeweiligen Abschnitt „Nutzer im Browser“. Bei Gefallen: nächste Phase freigeben; bei Einwänden: konkrete Stelle nennen, der Umsetzer korrigiert im selben Branch mit eigenem Commit.
