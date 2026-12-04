import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getNotesAll, saveNotesChapter } from "./api";
import {
  FOOTNOTE_TYPE_LABEL,
  filterNotes,
  noteKey,
  saveNoteBatch,
  splitAtPhrase,
  type NoteBatchItem,
  type NoteDraft,
  type NoteFilter,
  type NoteListEntry,
  type NoteStatus
} from "./editionStages";
import type { FootnoteType } from "./types";
import "./notes-list.css";

const STATUS_LABEL: Record<NoteStatus, string> = { proposed: "Offen", approved: "Freigegeben", rejected: "Abgelehnt" };
const DONE_LABEL: Record<NoteStatus, string> = { proposed: "auf offen gesetzt", approved: "freigegeben", rejected: "abgelehnt" };

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Unbekannter Fehler";
}

/** Alle Noten des Buchs in einer Liste: filtern, direkt freigeben/ablehnen, mehrere auf einmal. */
export function NotesList({ bookId, style, locked, onChanged }: {
  bookId: string; style: string; locked: boolean; onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["notes-all", bookId, style], queryFn: () => getNotesAll(bookId, style) });
  const [filter, setFilter] = useState<NoteFilter>({ status: "proposed", chapter: "", query: "" });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [drafts, setDrafts] = useState<Record<string, NoteDraft>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");

  const saveMutation = useMutation({
    mutationFn: async (items: NoteBatchItem[]) => {
      const revisions = Object.fromEntries((query.data?.chapters ?? []).map((row) => [row.chapter, row.revision]));
      return saveNoteBatch(items, revisions, async (chapter, revision, changes) => {
        const view = await saveNotesChapter(bookId, chapter, style, { revision, changes });
        return view.revision;
      });
    },
    onSuccess: (result, items) => {
      const status = items[0]?.change.status as NoteStatus | undefined;
      setNotice(result.done.length > 0 && status ? `${result.done.length} Note(n) ${DONE_LABEL[status]}.` : "");
      const done = new Set(result.done);
      setSelected((current) => new Set([...current].filter((key) => !done.has(key))));
      setDrafts((current) => Object.fromEntries(Object.entries(current).filter(([key]) => !done.has(key))));
      setErrors(Object.fromEntries(result.failed.map((item) => [item.key, item.message])));
      queryClient.invalidateQueries({ queryKey: ["notes-all", bookId, style] });
      queryClient.invalidateQueries({ queryKey: ["notes", bookId, style] });
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: ["notes-all", bookId, style] })
  });

  if (query.isLoading) {
    return <div className="table-state">Noten werden geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const all = query.data.notes;
  const visible = filterNotes(all, filter);
  const count = (status: NoteStatus) => all.filter((note) => note.status === status).length;
  const selectedVisible = visible.filter((note) => selected.has(noteKey(note)));
  const approvable = visible.filter((note) => note.status !== "approved");
  const openInBook = all.filter((note) => note.status === "proposed");
  const perChapter = query.data.chapters.map((row) => {
    const here = all.filter((note) => note.chapter === row.chapter);
    return { chapter: row.chapter, total: here.length, approved: here.filter((note) => note.status === "approved").length };
  });
  const busy = saveMutation.isPending || locked;

  const patchDraft = (note: NoteListEntry, change: NoteDraft) =>
    setDrafts((current) => ({ ...current, [noteKey(note)]: { ...current[noteKey(note)], ...change } }));

  /** Änderung einer Note aus Entwurf (Text, Typ) plus gewünschtem Status. */
  const itemFor = (note: NoteListEntry, status: NoteStatus): NoteBatchItem => {
    const draft = drafts[noteKey(note)] ?? {};
    const change: NoteBatchItem["change"] = { id: note.id, status };
    if (draft.note !== undefined && draft.note.trim() !== note.note) {
      change.note = draft.note;
    }
    if (draft.type !== undefined && draft.type !== note.type) {
      change.type = draft.type;
    }
    return { chapter: note.chapter, id: note.id, change };
  };

  const toggle = (note: NoteListEntry) =>
    setSelected((current) => {
      const next = new Set(current);
      const key = noteKey(note);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });

  const bulk = (notes: NoteListEntry[], status: NoteStatus) => {
    const verb = status === "approved" ? "freigeben" : "ablehnen";
    if (window.confirm(`${notes.length} Note(n) ${verb}? Jede Freigabe wird vorher geprüft.`)) {
      saveMutation.mutate(notes.map((note) => itemFor(note, status)));
    }
  };

  const failed = saveMutation.data?.failed ?? [];
  return (
    <div className="stack-panel notes-list">
      <div className="notes-list-bar">
        <label className="form-field">
          <span>Status</span>
          <select value={filter.status} onChange={(event) => setFilter({ ...filter, status: event.target.value as NoteFilter["status"] })}>
            <option value="proposed">Offen ({count("proposed")})</option>
            <option value="approved">Freigegeben ({count("approved")})</option>
            <option value="rejected">Abgelehnt ({count("rejected")})</option>
            <option value="all">Alle ({all.length})</option>
          </select>
        </label>
        <label className="form-field">
          <span>Kapitel</span>
          <select value={filter.chapter} onChange={(event) => setFilter({ ...filter, chapter: event.target.value })}>
            <option value="">Alle Kapitel</option>
            {query.data.chapters.map((row) => <option key={row.chapter} value={row.chapter}>{row.chapter}</option>)}
          </select>
        </label>
        <label className="form-field notes-list-search">
          <span>Suche</span>
          <input value={filter.query} placeholder="Wort, Note oder Satz" onChange={(event) => setFilter({ ...filter, query: event.target.value })} />
        </label>
      </div>
      <div className="action-row">
        <span className="hint">{visible.length} angezeigt · {selectedVisible.length} ausgewählt</span>
        <button className="button secondary compact" type="button" disabled={visible.length === 0}
          onClick={() => setSelected(new Set([...selected, ...visible.map(noteKey)]))}>
          Alle angezeigten auswählen
        </button>
        <button className="button secondary compact" type="button" disabled={selected.size === 0} onClick={() => setSelected(new Set())}>
          Auswahl aufheben
        </button>
        <button className="button primary compact" type="button" disabled={busy || approvable.length === 0}
          onClick={() => bulk(approvable, "approved")}>
          Alle angezeigten freigeben ({approvable.length})
        </button>
        <button className="button primary compact" type="button" disabled={busy || selectedVisible.length === 0}
          onClick={() => bulk(selectedVisible, "approved")}>
          Auswahl freigeben ({selectedVisible.length})
        </button>
        <button className="button secondary compact" type="button" disabled={busy || selectedVisible.length === 0}
          onClick={() => bulk(selectedVisible, "rejected")}>
          Auswahl ablehnen
        </button>
      </div>
      <div className="action-row">
        <button className="button primary compact" type="button" disabled={busy || openInBook.length === 0}
          onClick={() => bulk(openInBook, "approved")}>
          Alle offenen Noten des Buches freigeben ({openInBook.length})
        </button>
        <span className="hint">unabhängig vom Filter; nur freigegebene Noten kommen in den Export</span>
      </div>
      <div className="hint">
        Freigegeben {count("approved")} · Offen {count("proposed")} · Abgelehnt {count("rejected")}
      </div>
      <div className="hint" data-testid="notes-per-chapter">
        Je Kapitel freigegeben:{" "}
        {perChapter.filter((row) => row.total > 0).map((row) => (
          <span key={row.chapter} className={row.approved === 0 ? "issue-badge" : undefined}>
            {row.chapter} {row.approved}/{row.total}{" "}
          </span>
        ))}
      </div>
      {notice && <div className="success-box">{notice}</div>}
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)}</div>}
      {failed.length > 0 && (
        <div className="error-box">{failed.length} Note(n) konnten nicht gespeichert werden (siehe rote Meldung an der Note).</div>
      )}
      {visible.length === 0 && <div className="table-state">Keine Noten für diesen Filter.</div>}
      {visible.map((note) => {
        const key = noteKey(note);
        const draft = drafts[key] ?? {};
        const [before, hit, after] = splitAtPhrase(note.context, note.phrase);
        return (
          <div className="note-card notes-list-row" key={key} data-status={note.status}>
            <div className="notes-list-head">
              <label className="notes-list-check">
                <input type="checkbox" checked={selected.has(key)} onChange={() => toggle(note)} aria-label={`Auswählen: ${note.phrase}`} />
                <span className="field-label">Kapitel {note.chapter} · {STATUS_LABEL[note.status]}{note.edited ? " · bearbeitet" : ""}</span>
              </label>
            </div>
            <p className="note-context">{before}<mark>{hit || note.phrase}</mark>{after}</p>
            <label className="form-field">
              <span>Note zu „{note.phrase}“</span>
              <textarea rows={2} value={draft.note ?? note.note} onChange={(event) => patchDraft(note, { note: event.target.value })} />
            </label>
            <div className="action-row">
              <select aria-label={`Typ ${note.phrase}`} value={draft.type ?? note.type}
                onChange={(event) => patchDraft(note, { type: event.target.value as FootnoteType })}>
                {(Object.keys(FOOTNOTE_TYPE_LABEL) as FootnoteType[]).map((type) => (
                  <option key={type} value={type}>{FOOTNOTE_TYPE_LABEL[type]}</option>
                ))}
              </select>
              {note.status !== "approved" && (
                <button className="button primary compact" type="button" disabled={busy} onClick={() => saveMutation.mutate([itemFor(note, "approved")])}>
                  Freigeben
                </button>
              )}
              {note.status !== "rejected" && (
                <button className="button secondary compact" type="button" disabled={busy} onClick={() => saveMutation.mutate([itemFor(note, "rejected")])}>
                  Ablehnen
                </button>
              )}
              {note.status !== "proposed" && (
                <button className="button secondary compact" type="button" disabled={busy} onClick={() => saveMutation.mutate([itemFor(note, "proposed")])}>
                  Zurück auf offen
                </button>
              )}
            </div>
            {errors[key] && <div className="error-box">{errors[key]}</div>}
          </div>
        );
      })}
    </div>
  );
}
