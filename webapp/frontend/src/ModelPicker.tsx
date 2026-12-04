import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getLiveModels, getModelSelection, saveModelSelection } from "./api";
import { modelLabel } from "./modelFilters";
import type { ModelTopic } from "./types";

/** Wirksames Modell des Themas für dieses Buch (Buchwahl, sonst Standard); undefined = Standard des Schritts. */
export function useBookModel(bookId: string, topic: ModelTopic): string | undefined {
  const query = useQuery({ queryKey: ["model-selection", bookId], queryFn: () => getModelSelection(bookId) });
  return query.data?.effective[topic] || undefined;
}

type Props = { bookId: string; topic: ModelTopic; disabled?: boolean };

/** Auswahl aus der Kurzliste (Seite „Modelle“); die Wahl gilt für dieses Buch und Thema. */
export function ModelPicker({ bookId, topic, disabled }: Props) {
  const queryClient = useQueryClient();
  const selection = useQuery({ queryKey: ["model-selection", bookId], queryFn: () => getModelSelection(bookId) });
  const live = useQuery({ queryKey: ["live-models"], queryFn: () => getLiveModels(false), staleTime: 3_600_000, retry: false });
  const save = useMutation({
    mutationFn: (model: string) => saveModelSelection({ book_id: bookId, book: { [topic]: model } }),
    onSuccess: (result) => queryClient.setQueryData(["model-selection", bookId], result)
  });
  const data = selection.data;
  const byId = new Map((live.data?.models ?? []).map((model) => [model.id, model]));
  const label = (id: string) => {
    const model = byId.get(id);
    return model ? modelLabel(model) : id;
  };
  const defaultId = data?.defaults[topic] ?? "";
  const own = data?.book[topic] ?? "";

  return (
    <div className="form-field">
      <span>Modell</span>
      <select aria-label="Modell" value={own} disabled={disabled || !data || save.isPending} onChange={(event) => save.mutate(event.target.value)}>
        <option value="">{defaultId ? `Standard: ${label(defaultId)}` : `Eingebaut: ${data?.builtin?.[topic] ?? "Standard des Schritts"}`}</option>
        {(data?.shortlist ?? []).map((id) => <option key={id} value={id}>{label(id)}</option>)}
      </select>
      <div className="hint">
        {data && data.shortlist.length === 0
          ? <>Noch keine Modelle ausgewählt. </>
          : <>Nur Modelle aus deiner Auswahl. </>}
        <Link to={`/books/${encodeURIComponent(bookId)}/models`}>Auswahl bearbeiten</Link>
      </div>
      {save.isError && <div className="error-box">{String((save.error as Error).message)}</div>}
    </div>
  );
}
