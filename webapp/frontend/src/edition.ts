import type { EditionModuleConfig, EditionModules } from "./types";

export type EditionModuleInfo = { id: string; label: string; help: string; implemented?: boolean };

export const EDITION_MODULES: EditionModuleInfo[] = [
  { id: "chapter_image", label: "Kapitelbild", help: "Bild zu Beginn jedes Kapitels (wie bisher)." },
  { id: "footnotes", label: "Fussnoten", help: "Erklaerungen zu Fremdwoertern, alten Massen, Personen und Anspielungen. Im EPUB als Pop-up, im PDF am Kapitelende." },
  { id: "cast_list", label: "Personenverzeichnis", help: "Gruppierte Liste der Figuren hinter der Titelei, spoilerfrei." },
  { id: "relation_map", label: "Beziehungskarte", help: "Grafik der wichtigsten Figurenbeziehungen (bis zu 14 Figuren, spoilerfrei) mit Textliste, nach den Figurenkarten." },
  { id: "character_cards", label: "Figurenkarten", help: "Steckbrief je Hauptfigur (Name, Rolle, erster Auftritt, Beziehungen) hinter dem Personenverzeichnis. Hauptfiguren markierst du bei den Figuren; spoilerfrei." },
  { id: "epigraph", label: "Zeit-Zitat", help: "Zitat unter der Kapitelueberschrift (work/mottos.yaml): kuratiert aus gemeinfreier Quelle oder KI-Vorschlag, der die Zeit erklaert und erst nach Freigabe als zeittypisch gedruckt wird." },
  { id: "context_page", label: "Kontextseite", help: "Kurze Einordnung zum Kapitel (drei Absaetze, gerahmt) nach der Kapitelueberschrift; nur freigegebene Seiten." },
  { id: "map", label: "Karte", help: "Schematische Schauplatz-Übersicht (keine Landkarte) im Anhang: Orte mit Ortswechsel in der Reihenfolge ihres ersten Auftretens." }
];

export const FOOTNOTE_INTENSITIES: { id: "light" | "medium" | "dense"; label: string }[] = [
  { id: "light", label: "Leicht (ca. 1 je 1000 Woerter)" },
  { id: "medium", label: "Mittel (ca. 3 je 1000 Woerter)" },
  { id: "dense", label: "Dicht (ca. 6 je 1000 Woerter)" }
];

export function toggleModule(modules: EditionModules, id: string, enabled: boolean): EditionModules {
  return { ...modules, [id]: { ...modules[id], enabled } };
}

export function setModuleOption<K extends keyof EditionModuleConfig>(
  modules: EditionModules,
  id: string,
  key: K,
  value: EditionModuleConfig[K]
): EditionModules {
  return { ...modules, [id]: { ...modules[id], [key]: value } };
}

export function editionYamlPreview(profile: string | null, modules: EditionModules): string {
  const lines = ["edition:"];
  if (profile) {
    lines.push(`  profile: ${profile}`);
  }
  lines.push("  modules:");
  for (const info of EDITION_MODULES) {
    const config = modules[info.id];
    if (!config) {
      continue;
    }
    const entries = Object.entries(config).map(([key, value]) => `${key}: ${String(value)}`);
    lines.push(`    ${info.id}: { ${entries.join(", ")} }`);
  }
  return lines.join("\n");
}
