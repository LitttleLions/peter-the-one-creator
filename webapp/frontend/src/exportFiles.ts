export type ExportScope = "book" | "chapter" | "other";
export type ExportScopeFilter = "book" | "chapter" | "all";

export interface ExportFileInfo {
  name: string;
  scope: ExportScope;
  format: string;
}

/**
 * Leitet aus dem relativen Exportpfad Dateiname, Umfang und Format ab.
 * Erwartet Pfade wie `.../<stil>/book/epub/<datei>.epub`; fuer aeltere
 * Layouts (`.../<stil>/epub/<datei>`) wird der Umfang "other".
 */
export function parseExportPath(path: string): ExportFileInfo {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  const name = parts[parts.length - 1] ?? path;
  const dirs = parts.slice(0, -1);
  const format = dirs[dirs.length - 1] ?? "";
  const scopeDir = dirs[dirs.length - 2] ?? "";
  const scope: ExportScope = scopeDir === "book" || scopeDir === "chapter" ? scopeDir : "other";
  return { name, scope, format };
}

export function matchesScopeFilter(info: ExportFileInfo, filter: ExportScopeFilter): boolean {
  return filter === "all" || info.scope === filter;
}
