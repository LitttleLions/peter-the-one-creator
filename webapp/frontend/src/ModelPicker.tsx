import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getLiveModels } from "./api";
import type { LiveModel } from "./types";

const STORAGE_PREFIX = "edition-model:";

/** Eintrag im Auswahlfeld: Name, Anbieter, Preis je Million Tokens (Ein/Aus). */
export function modelLabel(model: LiveModel): string {
  const price = `${model.price_in_usd_per_mtok} / ${model.price_out_usd_per_mtok} USD je Mio.`;
  return `${model.name} (${model.provider}, ${price})`;
}

export function readStoredModel(key: string): string {
  try {
    return window.localStorage.getItem(STORAGE_PREFIX + key) ?? "";
  } catch {
    return "";
  }
}

function storeModel(key: string, value: string): void {
  try {
    if (value) {
      window.localStorage.setItem(STORAGE_PREFIX + key, value);
    } else {
      window.localStorage.removeItem(STORAGE_PREFIX + key);
    }
  } catch {
    // Speichern ist nur eine Bequemlichkeit.
  }
}

/** Gemerktes Modell je Schritt; leer = Standard des Schritts. */
export function useStoredModel(key: string): [string, (value: string) => void] {
  const [model, setModel] = useState(() => readStoredModel(key));
  return [model, (value: string) => { setModel(value); storeModel(key, value); }];
}

type Props = { value: string; onChange: (value: string) => void; disabled?: boolean };

export function ModelPicker({ value, onChange, disabled }: Props) {
  const queryClient = useQueryClient();
  const [refreshing, setRefreshing] = useState(false);
  const query = useQuery({ queryKey: ["live-models"], queryFn: () => getLiveModels(false), staleTime: 3_600_000, retry: false });
  const models = query.data?.models ?? [];
  const known = models.some((model) => model.id === value);

  async function refresh() {
    setRefreshing(true);
    try {
      queryClient.setQueryData(["live-models"], await getLiveModels(true));
    } catch {
      await query.refetch();
    } finally {
      setRefreshing(false);
    }
  }

  const note = query.isError
    ? "Modellliste nicht erreichbar (Schlüssel/Netz?): Es gilt das Standardmodell des Schritts."
    : query.data?.source === "stale-cache"
      ? `Liste aus dem Zwischenspeicher (aktuell nicht abrufbar: ${query.data.error ?? "unbekannter Fehler"}).`
      : query.data
        ? `${models.length} aktuelle Modelle (jünger als 12 Monate, höchstens 20 USD je Mio. Tokens).`
        : "Modelle werden geladen...";

  return (
    <div className="form-field">
      <span>Modell</span>
      <div className="action-row">
        <select aria-label="Modell" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
          <option value="">Standard des Schritts</option>
          {value && !known && <option value={value}>{value} (gemerkt)</option>}
          {models.map((model) => <option key={model.id} value={model.id}>{modelLabel(model)}</option>)}
        </select>
        <button className="button secondary compact" type="button" disabled={refreshing} onClick={refresh}>
          Liste aktualisieren
        </button>
      </div>
      <div className="hint">{note}</div>
    </div>
  );
}
