import { describe, expect, it } from "vitest";
import { countLines, jobLogHighlights } from "./jobLog";

describe("jobLogHighlights", () => {
  const log = [
    "HINWEIS: Export trotz 1 Review-ERROR(s) (--allow-review-errors).",
    "=== Export: Peter der Erste ===",
    "Kapitel 001: 19 Szenen exportierbar (RU=19, DE=19)",
    "Illustrationen: 18 gefunden",
    "Fußnoten: 3 freigegebene Note(n)",
    "Kapitelauftakt: 1 Kontextseite(n), 0 Zeit-Zitat(e)",
    "ABBRUCH: deterministische Review-ERRORs vor Export:"
  ].join("\n");

  it("findet Abbruch, Hinweise und Kennzahlen, aber keine Kapitelzeilen", () => {
    const result = jobLogHighlights(log);
    expect(result.map((item) => item.tone)).toEqual(["warn", "info", "info", "info", "error"]);
    expect(result.some((item) => item.text.startsWith("Kapitel 001"))).toBe(false);
  });

  it("begrenzt die Anzahl und kuerzt lange Zeilen", () => {
    const many = Array.from({ length: 10 }, (_, i) => `HINWEIS: ${i}`).join("\n");
    expect(jobLogHighlights(many, 3)).toHaveLength(3);
    const long = `FEHLER: ${"x".repeat(300)}`;
    expect(jobLogHighlights(long)[0].text.length).toBeLessThanOrEqual(140);
  });

  it("zaehlt Zeilen", () => {
    expect(countLines("a\nb\nc")).toBe(3);
    expect(countLines("")).toBe(0);
  });
});
