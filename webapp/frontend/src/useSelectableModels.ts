import { useQuery } from "@tanstack/react-query";
import { getLiveModels, getModelSelection, getModels } from "./api";
import type { ModelOption, ModelsResponse } from "./types";

/**
 * Modelle für Übersetzung, Stiltest und Deep-Check: deine Kurzliste von der Seite „Modelle“.
 * Ist sie noch leer, gilt die alte Liste (config/models.yaml), damit nichts leer bleibt.
 * Ein bereits eingestelltes Modell außerhalb der Kurzliste bleibt wählbar (und als solches markiert).
 */
export function buildSelectableModels(
  shortlist: string[],
  registry: ModelOption[],
  live: ModelOption[],
  current: string[]
): ModelOption[] {
  if (shortlist.length === 0) {
    return registry;
  }
  const known = new Map([...registry, ...live].map((model) => [model.id, model]));
  const label = (id: string): ModelOption => known.get(id) ?? { id, name: id };
  const options = shortlist.map(label);
  for (const id of current) {
    if (id && !shortlist.includes(id) && !options.some((option) => option.id === id)) {
      const base = label(id);
      options.push({ ...base, name: `${base.name ?? id} (nicht in deiner Auswahl)` });
    }
  }
  return options;
}

export function useSelectableModels(current: string[] = []): { data?: ModelsResponse; isError: boolean; error: Error } {
  const registry = useQuery({ queryKey: ["models"], queryFn: getModels });
  const selection = useQuery({ queryKey: ["model-selection", "global"], queryFn: () => getModelSelection() });
  const live = useQuery({ queryKey: ["live-models"], queryFn: () => getLiveModels(false), staleTime: 3_600_000, retry: false });
  if (!registry.data) {
    return { data: undefined, isError: registry.isError, error: registry.error as Error };
  }
  const liveOptions: ModelOption[] = (live.data?.models ?? []).map((model) => ({
    id: model.id, name: model.name, provider: model.provider
  }));
  return {
    data: { models: buildSelectableModels(selection.data?.shortlist ?? [], registry.data.models, liveOptions, current) },
    isError: false,
    error: new Error("")
  };
}
