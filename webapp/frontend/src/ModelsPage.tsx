import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getLiveModels, getModelSelection, saveModelSelection } from "./api";
import {
  CONTEXT_STEPS, DEFAULT_FILTERS, PRICE_STEPS, filterModels, modelLabel, providersOf, toggleShortlist, type ModelFilters
} from "./modelFilters";
import type { ModelSelectionUpdate, ModelTopic } from "./types";

const TOPICS: { key: ModelTopic; label: string; hint: string }[] = [
  { key: "analyze", label: "Analyse", hint: "Figuren, Orte, Begriffe" },
  { key: "footnotes", label: "Fußnoten", hint: "Vorschläge je Kapitel" },
  { key: "context", label: "Kontextseiten", hint: "drei Absätze je Kapitel" }
];
const MAX_ROWS = 60;

export function ModelsPage({ bookId }: { bookId: string }) {
  const queryClient = useQueryClient();
  const [filters, setFilters] = useState<ModelFilters>(DEFAULT_FILTERS);
  const live = useQuery({ queryKey: ["live-models"], queryFn: () => getLiveModels(false), staleTime: 3_600_000, retry: false });
  const selection = useQuery({ queryKey: ["model-selection", bookId], queryFn: () => getModelSelection(bookId) });
  const save = useMutation({
    mutationFn: (update: ModelSelectionUpdate) => saveModelSelection({ ...update, book_id: bookId }),
    onSuccess: (result) => queryClient.setQueryData(["model-selection", bookId], result)
  });
  const refresh = useMutation({
    mutationFn: () => getLiveModels(true),
    onSuccess: (result) => queryClient.setQueryData(["live-models"], result)
  });

  const models = live.data?.models ?? [];
  const data = selection.data;
  const shortlist = data?.shortlist ?? [];
  const max = data?.max_shortlist ?? 8;
  const byId = new Map(models.map((model) => [model.id, model]));
  const visible = filterModels(models, filters);
  const set = (change: Partial<ModelFilters>) => setFilters((current) => ({ ...current, ...change }));

  return (
    <section className="page-stack">
      <div className="panel stack-panel">
        <h2>Meine Auswahl ({shortlist.length} von {max})</h2>
        <p className="hint">
          Aus der langen Liste wählst du einmal eine kurze Auswahl. Pro Thema legst du einen Standard fest; in jedem Buch
          kannst du bei Analyse, Fußnoten und Kontextseiten daraus abweichen (Edition). Übersetzen, Stiltest, Review und
          Buch-Settings bieten ebenfalls nur diese Auswahl an. Ohne gesetzten Standard gilt das eingebaute Modell des Schritts.
        </p>
        {shortlist.length === 0 && <div className="hint">Noch nichts ausgewählt. Unten Modelle ankreuzen.</div>}
        {shortlist.length > 0 && (
          <>
            <div className="badge-row">
              {shortlist.map((id) => (
                <span key={id} className="issue-badge">
                  {byId.get(id)?.name ?? id}{" "}
                  <button type="button" className="button secondary compact" aria-label={`${id} entfernen`} onClick={() => save.mutate({ shortlist: toggleShortlist(shortlist, id, max) })}>×</button>
                </span>
              ))}
            </div>
            <div className="form-grid">
              {TOPICS.map((topic) => (
                <label key={topic.key} className="form-field">
                  <span>Standard {topic.label} <small>({topic.hint})</small></span>
                  <select
                    value={data?.defaults[topic.key] ?? ""}
                    disabled={save.isPending}
                    onChange={(event) => save.mutate({ defaults: { [topic.key]: event.target.value } })}
                  >
                    <option value="">Eingebaut: {data?.builtin?.[topic.key] ?? "Standard des Schritts"}</option>
                    {shortlist.map((id) => <option key={id} value={id}>{byId.has(id) ? modelLabel(byId.get(id)!) : id}</option>)}
                  </select>
                </label>
              ))}
            </div>
          </>
        )}
        {save.isError && <div className="error-box">{String((save.error as Error).message)}</div>}
      </div>

      <div className="panel stack-panel">
        <div className="action-row">
          <h2>Aktuelle Modelle ({visible.length} von {models.length})</h2>
          <button className="button secondary compact" type="button" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
            Liste aktualisieren
          </button>
        </div>
        {live.isError && <div className="error-box">Modellliste nicht erreichbar (Schlüssel oder Netz?): {String((live.error as Error).message)}</div>}
        {live.data?.source === "stale-cache" && <div className="hint">Liste aus dem Zwischenspeicher, aktuell nicht abrufbar: {live.data.error}</div>}
        {refresh.isError && <div className="error-box">{String((refresh.error as Error).message)}</div>}
        <div className="form-grid">
          <label className="form-field">
            <span>Suche</span>
            <input value={filters.search} placeholder="Name oder ID" onChange={(event) => set({ search: event.target.value })} />
          </label>
          <label className="form-field">
            <span>Anbieter</span>
            <select value={filters.provider} onChange={(event) => set({ provider: event.target.value })}>
              <option value="">Alle</option>
              {providersOf(models).map((provider) => <option key={provider} value={provider}>{provider}</option>)}
            </select>
          </label>
          <label className="form-field">
            <span>Ausgabepreis</span>
            <select value={filters.maxOutPrice ?? ""} onChange={(event) => set({ maxOutPrice: event.target.value ? Number(event.target.value) : null })}>
              <option value="">Beliebig</option>
              {PRICE_STEPS.map((price) => <option key={price} value={price}>bis {price} USD je Mio.</option>)}
            </select>
          </label>
          <label className="form-field">
            <span>Kontext</span>
            <select value={filters.minContext ?? ""} onChange={(event) => set({ minContext: event.target.value ? Number(event.target.value) : null })}>
              <option value="">Beliebig</option>
              {CONTEXT_STEPS.map((size) => <option key={size} value={size}>ab {size.toLocaleString("de-DE")} Tokens</option>)}
            </select>
          </label>
          <label className="form-field">
            <span>Sortierung</span>
            <select value={filters.sort} onChange={(event) => set({ sort: event.target.value as ModelFilters["sort"] })}>
              <option value="newest">Neueste zuerst</option>
              <option value="cheapest">Günstigste zuerst</option>
            </select>
          </label>
        </div>
        {live.isLoading && <div className="table-state">Modelle werden geladen...</div>}
        {models.length > 0 && (
          <div className="table-wrap-scroll">
            <table>
              <thead><tr><th>Auswahl</th><th>Modell</th><th>Anbieter</th><th>Erschienen</th><th>Ein / Aus (USD je Mio.)</th><th>Kontext</th></tr></thead>
              <tbody>
                {visible.slice(0, MAX_ROWS).map((model) => {
                  const checked = shortlist.includes(model.id);
                  return (
                    <tr key={model.id}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`${model.name} auswählen`}
                          checked={checked}
                          disabled={save.isPending || (!checked && shortlist.length >= max)}
                          onChange={() => save.mutate({ shortlist: toggleShortlist(shortlist, model.id, max) })}
                        />
                      </td>
                      <td><strong>{model.name}</strong><div className="hint">{model.id}</div></td>
                      <td>{model.provider}</td>
                      <td>{model.created ?? "–"}</td>
                      <td>{model.price_in_usd_per_mtok} / {model.price_out_usd_per_mtok}</td>
                      <td>{model.context_length.toLocaleString("de-DE")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {visible.length > MAX_ROWS && <div className="hint">{visible.length - MAX_ROWS} weitere Modelle: Filter enger setzen.</div>}
        {shortlist.length >= max && <div className="hint">Die Auswahl ist voll. Erst ein Modell entfernen.</div>}
      </div>
    </section>
  );
}
