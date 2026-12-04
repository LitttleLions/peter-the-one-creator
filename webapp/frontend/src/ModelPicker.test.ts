import { beforeEach, describe, expect, it, vi } from "vitest";
import { modelLabel, readStoredModel } from "./ModelPicker";
import type { LiveModel } from "./types";

const model: LiveModel = {
  id: "anthropic/claude-sonnet-9", name: "Claude Sonnet 9", provider: "Anthropic", description: "", created: "2026-06-01",
  freshness: "current", context_length: 200000, max_completion_tokens: 64000, price_in_usd_per_mtok: 1, price_out_usd_per_mtok: 4
};

describe("ModelPicker", () => {
  let store: Record<string, string>;
  beforeEach(() => {
    store = {};
    vi.stubGlobal("window", {
      localStorage: { getItem: (key: string) => store[key] ?? null, setItem: (key: string, value: string) => { store[key] = value; }, removeItem: (key: string) => { delete store[key]; } }
    });
  });

  it("zeigt Name, Anbieter und Preise", () => {
    expect(modelLabel(model)).toBe("Claude Sonnet 9 (Anthropic, 1 / 4 USD je Mio.)");
  });

  it("liest ein gemerktes Modell, leer ohne Eintrag", () => {
    expect(readStoredModel("context")).toBe("");
    store["edition-model:context"] = "google/neu";
    expect(readStoredModel("context")).toBe("google/neu");
  });
});
