import type {
  EditionEstimateResponse,
  EditionStage,
  FootnoteNote,
  NoteChange,
  StageState
} from "./types";

/** Zeichen inklusive Leerzeichen, ohne Trennung zwischen den Absätzen (wie der Server zählt). */
export function paragraphChars(paragraphs: string[]): number {
  return paragraphs.reduce((total, text) => total + text.trim().replace(/\s+/g, " ").length, 0);
}

export const STAGE_STATE_LABEL: Record<StageState, string> = {
  done: "Erledigt",
  todo: "Offen",
  blocked: "Gesperrt",
  stale: "Veraltet",
  skipped: "Übersprungen"
};

/** Erste Stufe, an der der Nutzer etwas tun kann (offen oder veraltet). */
export function firstActionableStage(stages: EditionStage[]): EditionStage | null {
  return stages.find((stage) => stage.state === "todo" || stage.state === "stale") ?? null;
}

export function formatUsd(value: number | null | undefined): string {
  return value === null || value === undefined ? "unbekannt" : `${value.toFixed(4)} USD`;
}

/** Text für den Bestätigungsdialog vor einem bezahlten Lauf. */
export function costConfirmText(estimate: EditionEstimateResponse, what: string): string {
  if (!estimate.paid || !estimate.estimate) {
    return `${what} starten? Es entstehen keine Kosten.`;
  }
  const { calls, input_tokens, output_tokens, usd, usd_max, price_known } = estimate.estimate;
  const price = price_known
    ? `Richtwert ${formatUsd(usd)}, höchstens ${formatUsd(usd_max)}`
    : "Preis des Modells unbekannt";
  return (
    `${what} kostet Geld: ${calls} Aufruf(e), ca. ${input_tokens} Tokens Eingabe und ` +
    `${output_tokens} Tokens Ausgabe. ${price}. Jetzt starten?`
  );
}

/** Text vor, in und nach der Phrase (erste Fundstelle an Wortgrenzen). */
export function splitAtPhrase(context: string, phrase: string): [string, string, string] {
  if (!phrase) {
    return [context, "", ""];
  }
  const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, "u").exec(context);
  if (!match) {
    return [context, "", ""];
  }
  return [context.slice(0, match.index), match[0], context.slice(match.index + match[0].length)];
}

export const FOOTNOTE_TYPE_LABEL: Record<FootnoteNote["type"], string> = {
  foreign: "Fremdsprache",
  archaic: "Altes Wort",
  history: "Geschichte",
  culture: "Kultur",
  unit: "Maßeinheit"
};

export type NoteStatus = FootnoteNote["status"];
export type NoteListEntry = FootnoteNote & { chapter: string };
export type NoteFilter = { status: NoteStatus | "all"; chapter: string; query: string };

export const noteKey = (note: { chapter: string; id: string }): string => `${note.chapter}/${note.id}`;

/** Filter der Listenansicht: Status, Kapitel und Suchtext (in Phrase, Note und Kontext). */
export function filterNotes(notes: NoteListEntry[], filter: NoteFilter): NoteListEntry[] {
  const query = filter.query.trim().toLowerCase();
  return notes.filter(
    (note) =>
      (filter.status === "all" || note.status === filter.status) &&
      (!filter.chapter || note.chapter === filter.chapter) &&
      (!query || `${note.phrase} ${note.note} ${note.context}`.toLowerCase().includes(query))
  );
}

export type NoteBatchItem = { chapter: string; id: string; change: NoteChange };
export type NoteBatchResult = { done: string[]; failed: { key: string; message: string }[] };

/**
 * Speichert Änderungen kapitelweise. Scheitert ein Kapitel als Ganzes (die Freigabe prüft jede Note),
 * wird jede Note einzeln versucht, damit eine schlechte Note die übrigen nicht blockiert.
 * `save` liefert die neue Revision der Kapiteldatei.
 */
export async function saveNoteBatch(
  items: NoteBatchItem[],
  revisions: Record<string, string>,
  save: (chapter: string, revision: string, changes: NoteChange[]) => Promise<string>
): Promise<NoteBatchResult> {
  const result: NoteBatchResult = { done: [], failed: [] };
  const byChapter = new Map<string, NoteBatchItem[]>();
  for (const item of items) {
    byChapter.set(item.chapter, [...(byChapter.get(item.chapter) ?? []), item]);
  }
  for (const [chapter, group] of byChapter) {
    let revision = revisions[chapter];
    try {
      revision = await save(chapter, revision, group.map((item) => item.change));
      result.done.push(...group.map(noteKey));
      continue;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      if (group.length === 1) {
        result.failed.push({ key: noteKey(group[0]), message });
        continue;
      }
    }
    for (const item of group) {
      try {
        revision = await save(chapter, revision, [item.change]);
        result.done.push(noteKey(item));
      } catch (error) {
        result.failed.push({ key: noteKey(item), message: error instanceof Error ? error.message : String(error) });
      }
    }
  }
  return result;
}

export type NoteDraft = { note?: string; type?: FootnoteNote["type"]; status?: FootnoteNote["status"] };

/** Nur tatsächlich geänderte Felder an den Server schicken. */
export function noteChanges(original: FootnoteNote[], drafts: Record<string, NoteDraft>): NoteChange[] {
  const changes: NoteChange[] = [];
  for (const note of original) {
    const draft = drafts[note.id];
    if (!draft) {
      continue;
    }
    const change: NoteChange = { id: note.id };
    if (draft.note !== undefined && draft.note.trim() !== note.note) {
      change.note = draft.note;
    }
    if (draft.type !== undefined && draft.type !== note.type) {
      change.type = draft.type;
    }
    if (draft.status !== undefined && draft.status !== note.status) {
      change.status = draft.status;
    }
    if (Object.keys(change).length > 1) {
      changes.push(change);
    }
  }
  return changes;
}
