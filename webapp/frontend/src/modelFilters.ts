import type { LiveModel } from "./types";

export type ModelFilters = {
  search: string;
  provider: string; // "" = alle
  maxOutPrice: number | null; // USD je Mio. Ausgabe-Tokens, null = egal
  minContext: number | null; // Tokens, null = egal
  sort: "newest" | "cheapest";
};

export const DEFAULT_FILTERS: ModelFilters = { search: "", provider: "", maxOutPrice: null, minContext: null, sort: "newest" };

export const PRICE_STEPS = [1, 5, 10];
export const CONTEXT_STEPS = [200_000, 1_000_000];

/** Nur Modelle, die zu allen Filtern passen; Sortierung nach Datum oder Ausgabepreis. */
export function filterModels(models: LiveModel[], filters: ModelFilters): LiveModel[] {
  const needle = filters.search.trim().toLowerCase();
  const kept = models.filter((model) => {
    if (needle && !`${model.id} ${model.name}`.toLowerCase().includes(needle)) {
      return false;
    }
    if (filters.provider && model.provider !== filters.provider) {
      return false;
    }
    if (filters.maxOutPrice !== null && model.price_out_usd_per_mtok > filters.maxOutPrice) {
      return false;
    }
    return filters.minContext === null || model.context_length >= filters.minContext;
  });
  return kept.sort((a, b) =>
    filters.sort === "cheapest"
      ? a.price_out_usd_per_mtok - b.price_out_usd_per_mtok || (b.created ?? "").localeCompare(a.created ?? "")
      : (b.created ?? "").localeCompare(a.created ?? "") || a.price_out_usd_per_mtok - b.price_out_usd_per_mtok
  );
}

export function providersOf(models: LiveModel[]): string[] {
  return [...new Set(models.map((model) => model.provider))].sort((a, b) => a.localeCompare(b));
}

/** Auswahl um ein Modell erweitern oder daraus entfernen; über dem Limit bleibt sie unverändert. */
export function toggleShortlist(shortlist: string[], id: string, max: number): string[] {
  if (shortlist.includes(id)) {
    return shortlist.filter((item) => item !== id);
  }
  return shortlist.length >= max ? shortlist : [...shortlist, id];
}

export function modelLabel(model: LiveModel): string {
  return `${model.name} (${model.provider}, ${model.price_in_usd_per_mtok} / ${model.price_out_usd_per_mtok} USD je Mio.)`;
}
