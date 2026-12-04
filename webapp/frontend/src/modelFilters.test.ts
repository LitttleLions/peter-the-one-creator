import { describe, expect, it } from "vitest";
import { DEFAULT_FILTERS, filterModels, modelLabel, providersOf, toggleShortlist } from "./modelFilters";
import type { LiveModel } from "./types";

const make = (id: string, provider: string, created: string, out: number, ctx = 200000): LiveModel => ({
  id, name: id.split("/")[1], provider, description: "", created, freshness: "current", context_length: ctx,
  max_completion_tokens: null, price_in_usd_per_mtok: out / 4, price_out_usd_per_mtok: out
});
const models = [
  make("a/alt", "A", "2026-01-01", 1), make("a/neu", "A", "2026-09-01", 10, 1_000_000), make("b/mitte", "B", "2026-05-01", 4)
];

describe("filterModels", () => {
  it("sortiert neueste zuerst oder günstigste zuerst", () => {
    expect(filterModels(models, DEFAULT_FILTERS).map((m) => m.id)).toEqual(["a/neu", "b/mitte", "a/alt"]);
    expect(filterModels(models, { ...DEFAULT_FILTERS, sort: "cheapest" }).map((m) => m.id)).toEqual(["a/alt", "b/mitte", "a/neu"]);
  });

  it("filtert nach Suche, Anbieter, Preis und Kontext", () => {
    expect(filterModels(models, { ...DEFAULT_FILTERS, search: " MITTE " }).map((m) => m.id)).toEqual(["b/mitte"]);
    expect(filterModels(models, { ...DEFAULT_FILTERS, provider: "A" })).toHaveLength(2);
    expect(filterModels(models, { ...DEFAULT_FILTERS, maxOutPrice: 5 }).map((m) => m.id)).toEqual(["b/mitte", "a/alt"]);
    expect(filterModels(models, { ...DEFAULT_FILTERS, minContext: 1_000_000 }).map((m) => m.id)).toEqual(["a/neu"]);
  });

  it("listet Anbieter sortiert und beschriftet Modelle mit Preis", () => {
    expect(providersOf(models)).toEqual(["A", "B"]);
    expect(modelLabel(models[2])).toBe("mitte (B, 1 / 4 USD je Mio.)");
  });
});

describe("toggleShortlist", () => {
  it("fügt hinzu, entfernt und hält das Limit", () => {
    expect(toggleShortlist(["x"], "y", 2)).toEqual(["x", "y"]);
    expect(toggleShortlist(["x", "y"], "x", 2)).toEqual(["y"]);
    expect(toggleShortlist(["x", "y"], "z", 2)).toEqual(["x", "y"]);
  });
});
