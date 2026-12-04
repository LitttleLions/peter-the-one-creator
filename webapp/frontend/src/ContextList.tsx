import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getContextAll, saveContextPage } from "./api";
import { paragraphChars } from "./editionStages";
import type { ContextPageResponse } from "./types";

type Status = ContextPageResponse["status"];
const STATUS_LABEL: Record<Status, string> = { proposed: "Offen", approved: "Freigegeben", rejected: "Abgelehnt" };

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Unbekannter Fehler";
}

type Item = { chapter: string; revision: string; status: Status; paragraphs?: string[] };

/** Alle Kontextseiten des Buchs in einer Liste: lesen, bearbeiten, einzeln oder gesammelt freigeben. */
export function ContextList({ bookId, style, locked, onChanged }: {
  bookId: string; style: string; locked: boolean; onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["context-all", bookId, style], queryFn: () => getContextAll(bookId, style) });
  const [filter, setFilter] = useState<Status | "all">("proposed");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [drafts, setDrafts] = useState<Record<string, string[]>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const saveMutation = useMutation({
    mutationFn: async (items: Item[]) => {
      const done: string[] = [];
      const failed: Record<string, string> = {};
      for (const item of items) {
        try {
          await saveContextPage(bookId, item.chapter, style, {
            revision: item.revision, paragraphs: item.paragraphs, status: item.status
          });
          done.push(item.chapter);
        } catch (error) {
          failed[item.chapter] = errorText(error);
        }
      }
      return { done, failed };
    },
    onSuccess: ({ done, failed }) => {
      setSelected((current) => new Set([...current].filter((chapter) => !done.includes(chapter))));
      setDrafts((current) => Object.fromEntries(Object.entries(current).filter(([chapter]) => !done.includes(chapter))));
      setErrors(failed);
      queryClient.invalidateQueries({ queryKey: ["context-all", bookId, style] });
      queryClient.invalidateQueries({ queryKey: ["context", bookId, style] });
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: ["context-all", bookId, style] })
  });

  if (query.isLoading) {
    return <div className="table-state">Kontextseiten werden geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const all = query.data.pages;
  const visible = all.filter((page) => filter === "all" || page.status === filter);
  const count = (status: Status) => all.filter((page) => page.status === status).length;
  const busy = saveMutation.isPending || locked;
  const draftOf = (page: ContextPageResponse) => drafts[page.chapter];
  const valid = (page: ContextPageResponse) => {
    const draft = draftOf(page);
    if (!draft) {
      return page.errors.length === 0;
    }
    const chars = paragraphChars(draft);
    return chars >= page.min_chars && chars <= page.max_chars;
  };
  const item = (page: ContextPageResponse, status: Status): Item => ({
    chapter: page.chapter, revision: page.revision, status, paragraphs: draftOf(page)
  });
  const selectedPages = visible.filter((page) => selected.has(page.chapter));
  const approvable = selectedPages.filter(valid);
  const toggle = (chapter: string) =>
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(chapter)) {
        next.delete(chapter);
      } else {
        next.add(chapter);
      }
      return next;
    });
  const approveSelected = () => {
    if (window.confirm(`${approvable.length} Kontextseite(n) freigeben?${approvable.length < selectedPages.length ? " Seiten mit Längen- oder Aufbaufehler werden übersprungen." : ""}`)) {
      saveMutation.mutate(approvable.map((page) => item(page, "approved")));
    }
  };

  return (
    <div className="stack-panel notes-list">
      <div className="notes-list-bar">
        <label className="form-field">
          <span>Status</span>
          <select value={filter} onChange={(event) => setFilter(event.target.value as Status | "all")}>
            <option value="proposed">Offen ({count("proposed")})</option>
            <option value="approved">Freigegeben ({count("approved")})</option>
            <option value="rejected">Abgelehnt ({count("rejected")})</option>
            <option value="all">Alle ({all.length})</option>
          </select>
        </label>
      </div>
      <div className="action-row">
        <span className="hint">{visible.length} angezeigt · {selectedPages.length} ausgewählt</span>
        <button className="button secondary compact" type="button" disabled={visible.length === 0}
          onClick={() => setSelected(new Set([...selected, ...visible.map((page) => page.chapter)]))}>
          Alle angezeigten auswählen
        </button>
        <button className="button secondary compact" type="button" disabled={selected.size === 0} onClick={() => setSelected(new Set())}>
          Auswahl aufheben
        </button>
        <button className="button primary compact" type="button" disabled={busy || approvable.length === 0} onClick={approveSelected}>
          Auswahl freigeben ({approvable.length})
        </button>
        <button className="button secondary compact" type="button" disabled={busy || selectedPages.length === 0}
          onClick={() => {
            if (window.confirm(`${selectedPages.length} Kontextseite(n) ablehnen?`)) {
              saveMutation.mutate(selectedPages.map((page) => item(page, "rejected")));
            }
          }}>
          Auswahl ablehnen
        </button>
      </div>
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)}</div>}
      {visible.length === 0 && <div className="table-state">Keine Kontextseiten für diesen Filter.</div>}
      {visible.map((page) => {
        const draft = draftOf(page);
        const paragraphs = draft ?? page.paragraphs;
        const chars = paragraphChars(paragraphs);
        return (
          <div className="note-card notes-list-row" key={page.chapter} data-status={page.status}>
            <label className="notes-list-check">
              <input type="checkbox" checked={selected.has(page.chapter)} onChange={() => toggle(page.chapter)} aria-label={`Auswählen: Kapitel ${page.chapter}`} />
              <span className="field-label">
                Kapitel {page.chapter} · {STATUS_LABEL[page.status]}{page.edited ? " · bearbeitet" : ""}{page.stale ? " · Text geändert" : ""}
              </span>
            </label>
            {(page.similar ?? []).map((hint) => <div className="hint" key={hint}>{hint}</div>)}
            {page.labels.map((label, index) => (
              <label className="form-field" key={label}>
                <span>{label}</span>
                <textarea
                  rows={5}
                  value={paragraphs[index] ?? ""}
                  onChange={(event) => {
                    const next = [...paragraphs];
                    next[index] = event.target.value;
                    setDrafts((current) => ({ ...current, [page.chapter]: next }));
                  }}
                />
              </label>
            ))}
            <div className={valid(page) ? "hint" : "error-box"}>
              {chars} Zeichen (verlangt: {page.min_chars}–{page.max_chars}).
              {!draft && page.errors.length > 0 ? ` ${page.errors[0]}` : ""}
            </div>
            <div className="action-row">
              {page.status !== "approved" && (
                <button className="button primary compact" type="button" disabled={busy || !valid(page)}
                  onClick={() => saveMutation.mutate([item(page, "approved")])}>
                  {draft ? "Speichern und freigeben" : "Freigeben"}
                </button>
              )}
              {draft && (
                <button className="button secondary compact" type="button" disabled={busy}
                  onClick={() => saveMutation.mutate([item(page, page.status)])}>
                  Entwurf speichern
                </button>
              )}
              {page.status !== "rejected" && (
                <button className="button secondary compact" type="button" disabled={busy}
                  onClick={() => saveMutation.mutate([item(page, "rejected")])}>
                  Ablehnen
                </button>
              )}
              {page.status !== "proposed" && (
                <button className="button secondary compact" type="button" disabled={busy}
                  onClick={() => saveMutation.mutate([item(page, "proposed")])}>
                  Zurück auf offen
                </button>
              )}
            </div>
            {errors[page.chapter] && <div className="error-box">{errors[page.chapter]}</div>}
          </div>
        );
      })}
    </div>
  );
}
