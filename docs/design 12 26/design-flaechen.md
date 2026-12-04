# Plan: Neues Design „Flächen“ (opt-in per Schalter)

**Status:** Live und **Standard seit v0.53.0** (Nutzerentscheidung 2026-10-06); der Umschalter
(Paletten-Symbol, `?design=neu|alt`) bleibt, das alte Design ist weiter wählbar. Hauptbildschirm
und v0.52.0/v0.53.0 vom Nutzer abgenommen; v0.53.1 Felder, v0.54.0 Composer neu geordnet (abgenommen), v0.54.1 Schriftstufen. | **Stand:** 2026-10-06

## Ziel

Ein ruhigeres Aussehen: grauer Grund, Spalten als weiße Karten mit Abstand, Pillen statt
Kästchen, kleine Mono-Etiketten für Metadaten. Aktiv nur, wenn `<html class="design-neu">`
gesetzt ist (seit v0.53.0 Standard). **Ohne diese Klasse (altes Design gewählt) sieht die App
pixelgleich wie vor v0.51.0 aus.**

## Nutzerentscheidungen (verbindlich)

- Entwurf A („Flächen“) als Basis, plus Mono-Etiketten aus Entwurf B. Kartenradius 16px.
- **Orange bleibt exakt** `hsl(25 95% 53%)` (`--primary`/`--accent` unverändert). **Schrift auf
  orangen Buttons bleibt weiß.**
- Aus B nur die Mono-Etiketten (JetBrains Mono, 11px, uppercase, `letter-spacing .04em`,
  Gewicht 500, Radius 6px, blasse Fläche) für: „KI“-Markierung zugewiesener Profile in der
  Label-Liste (ersetzt den orangen Punkt), „Entwurf“-/„CC“-Badges in der Mailliste, Label-Chips
  in der Mailansicht, Konto/Profil/Zuordnung im Composer, kleine Abschnittsüberschriften der
  Seitenleiste. **Nicht:** Rahmen um die ganze App, röterer Akzent, Version als Chip.
- Statusfarben (amber/rot/blau/grün) bleiben.
- Dunkelmodus wird ignoriert. Handy-Layout wird strukturell nicht verändert.

## Annahmen

- Der Schalter ist ein Test-Werkzeug (URL-Parameter bzw. Palette-Icon in der Kopfzeile des
  Hauptbildschirms), keine Einstellung in den Einstellungen.
- Ein späteres Umschalten auf „Standard“ geschieht durch Ausbau (Schritt 4), nicht durch
  dauerhafte Zweigleisigkeit.

## Technik

- **Umschalter in der Kopfzeile** (`Index.tsx`, Icon `Palette`, `aria-pressed`): schaltet sofort
  um (Klasse am `<html>` + localStorage), ohne Neuladen. DOM-/Storage-Teil zentral in
  `src/lib/designApply.ts` (`applyDesign`, `toggleDesign`, `initDesign`); `main.tsx` ruft nur
  `initDesign()`. Hook `src/hooks/useDesign.ts` beobachtet die `<html>`-Klasse für den Icon-Zustand.
  Reine Auflösung bleibt in `designSwitch.ts` (Deno-testbar, kein DOM). Nicht in der Kopfzeile der
  Einstellungen dupliziert.
- **Schalter per URL** (`src/main.tsx` → `initDesign()`, Test `tests/designSwitch.test.ts`):
  `?design=neu` speichert `neu` in `localStorage` (`motivatier.design`) und setzt die Klasse;
  `?design=alt` entfernt Speicherwert und Klasse; ohne Parameter gilt der gespeicherte Wert.
  Läuft vor dem Render (kein Aufblitzen). Alle Storage-Zugriffe in try/catch.
- **Tailwind-Variante `neu:`** (`tailwind.config.ts`, `addVariant('neu', '.design-neu &')`).
  Bestehende Klassen werden nie entfernt, nur `neu:`-Klassen ergänzt — Tailwind überschreibt
  dann ausschließlich im neuen Design. Wo ein Element nur im neuen Design erscheint (KI-Etikett),
  steht `hidden neu:inline-flex`; der alte Punkt bekommt `neu:hidden`.
- **Stolperstein Hover:** `neu:bg-…` und `hover:bg-…` haben gleiche Spezifität; ein `neu:`-
  Hintergrund kann den Hover-Zustand verdrängen. Wo nötig, `neu:hover:bg-…` dazusetzen.
- **Tokens** (`src/index.css`, Block `.design-neu`): `--canvas` (grauer Grund, 220 15% 93%),
  `--surface` (helle Fläche für Eingabefelder/Auswahl, 220 15% 96%), `--border` etwas weicher,
  `--radius: 1rem`. **`--background` bleibt bewusst unverändert:** Dialoge, Toasts, Eingabefelder
  und Switch-Daumen nutzen `bg-background`; mit 93 % wären sie grau auf grau. Der Grund heißt
  deshalb `canvas` (`neu:bg-canvas` an der Wurzel von `Index.tsx`).
- **Schrift:** JetBrains Mono (nur Gewicht 500) im bestehenden Google-Fonts-Link in `index.html`.
  Tailwind-Familie `font-etikett` statt `font-mono`, damit die vorhandenen `font-mono`-Stellen
  (Hilfe, Code, Fehlertexte) im alten Design unverändert bleiben.
- **Schatten** `shadow-card`, `shadow-pill` (nur im neuen Design benutzt).
- **Radius-Folge:** `--radius: 1rem` macht `rounded-md` zu 14px, `rounded-sm` zu 12px. Die
  Checkbox (16px groß) würde dadurch zum Kreis — deshalb `neu:rounded-[4px]` in
  `src/components/ui/checkbox.tsx`.
- **Ausbau später:** `neu:`-Klassen ersetzen die alten Klassen, `neu:`-Präfix und Schalter
  (`main.tsx`, `designSwitch.ts`, Variante, `.design-neu`-Block) entfernen.

## Einstellungen in Reitern (v0.52.0, gilt für beide Designs)

`src/pages/Settings.tsx` zeigt vier Reiter statt einer langen Seite: **Postfächer** (Gmail-Verbinden-
Karte + Identitäten), **Antwortprofile** (`ProfileEditor`), **Label-Zuordnung**
(`RoutingRulesEditor`), **KI-Verbrauch** (`AiUsagePanel`). Aktiver Reiter per `?tab=postfaecher|profile|labels|ki-verbrauch`
(`replace`-Navigation, unbekannt/fehlend = Postfächer). Radix mountet nur den aktiven Reiter; die
Komponenten laden ihre Daten daher erst beim Öffnen des Reiters. Ungespeicherte Eingaben gehen
nicht verloren: der `ProfileEditor` bearbeitet in einem modalen Dialog (Reiterwechsel währenddessen
nicht möglich), die übrigen Panels haben keine längerlebigen Entwürfe außer dem kleinen Formular
„Neue Zuordnung“ (geht beim Reiterwechsel verloren, bewusst hingenommen). Reiterleiste am Handy
horizontal scrollbar. Neues Design: Seite `neu:bg-canvas`, weiße Karten (`shadow-card`, ohne Rahmen),
Reiterleiste als Segment-Pille (`ui/tabs.tsx`, `neu:`-Ergänzung), Zeilen/Listen als `bg-surface`
ohne Rahmen, Modell-Kennungen und Profil-/Regeltyp-Badges als Mono-Etikett. `GmailConnect.tsx` ebenfalls angepasst (v0.52.0). Dialog im `ProfileEditor`: Felder folgen `ui/*`.

## Stand der festen Werte (Zählung 2026-10-05, außerhalb shadcn)

240 Stellen: 130 Farben (meist Status), 99 Rundungen, 11 Schatten. Schwerpunkte: MailComposer 57,
Hilfe 52, TodoExtractPanel 19, MailList 15, MailDetail 15.

## Schritte

1. Statische Vorschau der Entwürfe A/B — ✅
2. Zählung fester Werte — ✅
3. Schalter + Hauptbildschirm (v0.51.0) — ✅ vom Nutzer abgenommen
3b. Umschalter in der Kopfzeile (Paletten-Symbol, `designApply.ts`, `useDesign`), Einstellungen in
   Reitern, zweiter Durchgang: Einstellungen, Hilfe, `TodoExtractPanel`, `ThreadBriefingPanel`,
   großer Composer, `ComposePanel`, `AttachmentRow`, `RecipientInput`, Dialog-/Menü-Bausteine
   in `ui/` (v0.52.0) — ✅ live, Nutzertest offen
4. Zum Standard machen (v0.53.0) — ✅; Umschalter bleibt (Nutzer). Altes Design ausbauen
   (`neu:`-Klassen ersetzen die alten, Variante/Schalter entfernen) — nur auf Ansage
5. Felder weiß mit kräftigerem Rand (v0.53.1): `neu:bg-card` an Input/Textarea/SelectTrigger/
   Button outline, `--input: 220 13% 79%` nur unter `.design-neu`; native Selects in
   `ProfileEditor`/`RoutingRulesEditor` mit `neu:border-input` — ✅ live
6. Composer neu geordnet (v0.54.0, **Struktur gilt laut Nutzer in beiden Designs**): Modus-Pillen
   oben, Profil einzeilig (ohne Konto-/Profil-Pillen), ruhige Diktat-Karte, Fehler/Diktat/Status
   über einer weißen Editor-Karte (Toolbar + Text), einzeilige Fußleiste mit Autospeicher-Status
   — ✅ live, vom Nutzer abgenommen („besser und ruhiger“)
7. Composer-Schriftstufen (v0.54.1): 14 px für Felder/Bedienung/Text, 12 px Nebeninfos, 11 px
   Mono nur Etiketten; Etiketten-Spalte `w-14` (VON/AN/…/PROFIL/DIKTAT, Doppelpunkt nur alt);
   Profil + Diktat in einer KI-Karte; aktiver Modus halbfett, `mb-3` zwischen Gruppen.
   Behebt nebenbei: An/CC/Bcc/Betreff waren am Desktop 14 px, Von 12 px (`md:text-sm` aus
   `ui/input.tsx` überlebte `text-xs`) — ✅ live, Nutzertest offen

## Offen

- Nutzertest v0.54.1 (Schriftstufen, KI-Karte, beide Designs).
- Kontrast Orange: **bewusst so gelassen** (Nutzer 2026-10-06: Einzelnutzer, keine
  Barrierefreiheit nötig; `#f97415` mit weißer Schrift sieht am besten aus). Analyse: weiß auf
  Orange 2,79:1; AA wäre erst mit `#c45505` erreicht.
- Aus Entwurf A bewusst nicht umgesetzt (würde Umbau der Struktur verlangen): Gruppen-Pillen
  um die Werkzeugleisten-Icons der Mailansicht, Avatar-Farben (gelesen/ungelesen) und
  Kopfzeilen-Pille mit Avatar+Name+Adresse in einem Element.
