import { describe, expect, it } from "vitest";
import { EDITION_MODULES, editionYamlPreview, setModuleOption, toggleModule } from "./edition";
import type { EditionModules } from "./types";

const base = (): EditionModules => ({
  chapter_image: { enabled: true },
  footnotes: { enabled: false, intensity: "medium", print_mode: "chapter_end", glossary: false },
  cast_list: { enabled: false }
});

describe("edition helpers", () => {
  it("lists every module with label and help", () => {
    const ids = EDITION_MODULES.map((item) => item.id);
    expect(ids).toEqual([
      "chapter_image",
      "footnotes",
      "cast_list",
      "relation_map",
      "character_cards",
      "epigraph",
      "context_page",
      "map"
    ]);
    for (const item of EDITION_MODULES) {
      expect(item.label.length).toBeGreaterThan(0);
      expect(item.help.length).toBeGreaterThan(0);
    }
  });

  it("toggles one module without touching the others or the input", () => {
    const before = base();
    const after = toggleModule(before, "footnotes", true);
    expect(after.footnotes.enabled).toBe(true);
    expect(after.footnotes.intensity).toBe("medium");
    expect(after.cast_list.enabled).toBe(false);
    expect(before.footnotes.enabled).toBe(false);
  });

  it("sets an option on a module", () => {
    const after = setModuleOption(base(), "footnotes", "intensity", "dense");
    expect(after.footnotes.intensity).toBe("dense");
    expect(after.footnotes.enabled).toBe(false);
  });

  it("renders the yaml preview with options only for modules that have them", () => {
    const modules = toggleModule(base(), "footnotes", true);
    const preview = editionYamlPreview(null, modules);
    expect(preview).toContain("edition:");
    expect(preview).toContain("footnotes: { enabled: true, intensity: medium, print_mode: chapter_end, glossary: false }");
    expect(preview).toContain("cast_list: { enabled: false }");
    expect(preview).not.toContain("profile:");
  });

  it("includes the profile line when a profile is chosen", () => {
    expect(editionYamlPreview("klassiker-standard", base())).toContain("profile: klassiker-standard");
  });
});
