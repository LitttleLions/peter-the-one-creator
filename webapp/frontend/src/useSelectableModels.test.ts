import { describe, expect, it } from "vitest";
import { buildSelectableModels } from "./useSelectableModels";

const registry = [{ id: "a/alt", name: "Alt", provider: "A" }, { id: "b/reg", name: "Reg", provider: "B" }];
const live = [{ id: "c/live", name: "Live", provider: "C" }];

describe("buildSelectableModels", () => {
  it("nimmt die alte Liste, solange die Kurzliste leer ist", () => {
    expect(buildSelectableModels([], registry, live, ["x/y"])).toEqual(registry);
  });

  it("zeigt die Kurzliste mit Namen aus beiden Listen", () => {
    expect(buildSelectableModels(["c/live", "b/reg"], registry, live, []).map((m) => m.name)).toEqual(["Live", "Reg"]);
  });

  it("behält ein eingestelltes Modell außerhalb der Auswahl und markiert es", () => {
    const options = buildSelectableModels(["c/live"], registry, live, ["a/alt", "c/live", "unbekannt/modell"]);
    expect(options.map((m) => m.id)).toEqual(["c/live", "a/alt", "unbekannt/modell"]);
    expect(options[1].name).toBe("Alt (nicht in deiner Auswahl)");
    expect(options[2].name).toBe("unbekannt/modell (nicht in deiner Auswahl)");
  });

  it("fuehrt dasselbe Modell nur einmal auf, auch wenn zwei Einstellungen darauf zeigen", () => {
    const options = buildSelectableModels(["c/live"], registry, live, ["a/alt", "a/alt"]);
    expect(options.map((m) => m.id)).toEqual(["c/live", "a/alt"]);
  });
});
