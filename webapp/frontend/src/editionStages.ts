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
