import { describe, expect, it } from "vitest";
import { costConfirmText, filterNotes, firstActionableStage, formatUsd, noteChanges, paragraphChars, saveNoteBatch, splitAtPhrase } from "./editionStages";
import type { EditionEstimateResponse, EditionStage, FootnoteNote } from "./types";

function stage(id: EditionStage["id"], number: number, state: EditionStage["state"]): EditionStage {
  return { id, number, title: id, state, summary: "" };
}

function note(overrides: Partial<FootnoteNote> = {}): FootnoteNote {
  return {
    id: "fn_001_01", scene: 1, paragraph: 2, phrase: "Werst", note: "Wegemaß.", type: "unit",
    status: "proposed", context: "Er sah drei Werst weit.", ...overrides
  };
}

describe("firstActionableStage", () => {
  it("überspringt erledigte, gesperrte und übersprungene Stufen", () => {
    const stages = [
      stage("profile", 1, "done"), stage("analysis", 2, "done"), stage("characters", 3, "todo"),
      stage("names", 4, "blocked")
    ];
    expect(firstActionableStage(stages)?.id).toBe("characters");
  });

  it("nimmt veraltete Stufen mit und liefert null, wenn nichts offen ist", () => {
    expect(firstActionableStage([stage("analysis", 2, "stale")])?.id).toBe("analysis");
    expect(firstActionableStage([stage("profile", 1, "done"), stage("footnotes", 5, "skipped")])).toBeNull();
  });
});

describe("costConfirmText", () => {
  const base: EditionEstimateResponse = {
    book_id: "b", step: "footnotes", style: "s", provider: "openrouter", chapters: 3, counts: {},
    stale: [], paid: true, text: "",
    estimate: { model: "m", calls: 3, input_tokens: 9000, output_tokens: 1200, usd: 0.0021, usd_max: 0.0042, price_known: true }
  };

  it("nennt Aufrufe, Tokens und Preis", () => {
    const text = costConfirmText(base, "Die Fußnoten-Erzeugung");
    expect(text).toContain("3 Aufruf(e)");
    expect(text).toContain("0.0021 USD");
    expect(text).toContain("höchstens 0.0042 USD");
  });

  it("warnt bei unbekanntem Preis", () => {
    const text = costConfirmText({ ...base, estimate: { ...base.estimate!, price_known: false, usd: null, usd_max: null } }, "X");
    expect(text).toContain("Preis des Modells unbekannt");
  });

  it("meldet kostenlose Läufe", () => {
    expect(costConfirmText({ ...base, paid: false, estimate: null }, "Die Analyse")).toContain("keine Kosten");
  });

  it("formatiert Preise", () => {
    expect(formatUsd(0.5)).toBe("0.5000 USD");
    expect(formatUsd(null)).toBe("unbekannt");
  });
});

describe("splitAtPhrase", () => {
  it("trennt an Wortgrenzen", () => {
    expect(splitAtPhrase("Er sah drei Werst weit.", "Werst")).toEqual(["Er sah drei ", "Werst", " weit."]);
  });

  it("findet keine Teilwörter und maskiert Sonderzeichen", () => {
    expect(splitAtPhrase("Die Werstbahn.", "Werst")).toEqual(["Die Werstbahn.", "", ""]);
    expect(splitAtPhrase("Preis (neu) heute", "(neu)")).toEqual(["Preis ", "(neu)", " heute"]);
  });

  it("leere Phrase lässt den Text unverändert", () => {
    expect(splitAtPhrase("Text", "")).toEqual(["Text", "", ""]);
  });
});

describe("noteChanges", () => {
  it("schickt nur geänderte Felder", () => {
    const notes = [note(), note({ id: "fn_001_02", phrase: "Moskau", note: "Stadt." })];
    const changes = noteChanges(notes, {
      fn_001_01: { note: "Wegemaß.", status: "approved", type: "unit" },
      fn_001_02: { note: "Hauptstadt.", status: "proposed" }
    });
    expect(changes).toEqual([
      { id: "fn_001_01", status: "approved" },
      { id: "fn_001_02", note: "Hauptstadt." }
    ]);
  });

  it("ignoriert Whitespace-Unterschiede und unberührte Noten", () => {
    expect(noteChanges([note()], { fn_001_01: { note: "  Wegemaß. " } })).toEqual([]);
    expect(noteChanges([note()], {})).toEqual([]);
  });
});

describe("paragraphChars", () => {
  it("zählt wie der Server: getrimmt, Leerraum zusammengefasst, ohne Trennung", () => {
    expect(paragraphChars(["  ab  cd ", "e\nf"])).toBe(5 + 3);
    expect(paragraphChars([])).toBe(0);
  });
});

describe("filterNotes", () => {
  const n = (chapter: string, id: string, status: "proposed" | "approved" | "rejected", phrase = "Werst") => ({
    chapter, id, status, phrase, note: "Längenmaß", type: "unit" as const, scene: 1, paragraph: 1, context: "Er sah drei Werst weit."
  });
  const notes = [n("001", "a", "proposed"), n("001", "b", "approved", "Moskau"), n("002", "c", "proposed", "Zar")];
  it("filtert nach Status, Kapitel und Suchtext", () => {
    expect(filterNotes(notes, { status: "proposed", chapter: "", query: "" }).map((x) => x.id)).toEqual(["a", "c"]);
    expect(filterNotes(notes, { status: "all", chapter: "001", query: "" }).map((x) => x.id)).toEqual(["a", "b"]);
    expect(filterNotes(notes, { status: "all", chapter: "", query: "moskau" }).map((x) => x.id)).toEqual(["b"]);
  });
});

describe("saveNoteBatch", () => {
  const item = (chapter: string, id: string) => ({ chapter, id, change: { id, status: "approved" as const } });
  it("speichert je Kapitel einmal", async () => {
    const calls: string[] = [];
    const result = await saveNoteBatch([item("001", "a"), item("001", "b"), item("002", "c")], { "001": "r1", "002": "r2" }, async (chapter, revision, changes) => {
      calls.push(`${chapter}:${revision}:${changes.length}`);
      return `${revision}x`;
    });
    expect(calls).toEqual(["001:r1:2", "002:r2:1"]);
    expect(result.done).toEqual(["001/a", "001/b", "002/c"]);
  });
  it("versucht bei einem Fehler jede Note einzeln und meldet nur die schlechte", async () => {
    const result = await saveNoteBatch([item("001", "a"), item("001", "bad"), item("001", "c")], { "001": "r1" }, async (_chapter, revision, changes) => {
      if (changes.some((change) => change.id === "bad")) {
        throw new Error("Prüfung fehlgeschlagen");
      }
      return `${revision}x`;
    });
    expect(result.done).toEqual(["001/a", "001/c"]);
    expect(result.failed).toEqual([{ key: "001/bad", message: "Prüfung fehlgeschlagen" }]);
  });
});
