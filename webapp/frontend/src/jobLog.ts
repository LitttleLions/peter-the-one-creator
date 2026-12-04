export type LogHighlightTone = "error" | "warn" | "info";
export interface LogHighlight {
  tone: LogHighlightTone;
  text: string;
}

const TONE_PATTERNS: { tone: LogHighlightTone; pattern: RegExp }[] = [
  { tone: "error", pattern: /^(ABBRUCH|FEHLER|ERROR)\b/i },
  { tone: "warn", pattern: /^(HINWEIS|WARNUNG|WARNING)\b/i },
  { tone: "info", pattern: /^(Illustrationen|Fu\S{1,2}noten|Kapitelauftakt|Exportiert|Fertig)\b/i }
];

const MAX_LINE = 140;

/**
 * Zieht die wichtigen Zeilen aus einem Job-Log: Abbruch/Fehler, Hinweise und
 * Kennzahlen. Der Rest bleibt im zugeklappten Roh-Log.
 */
export function jobLogHighlights(text: string, limit = 6): LogHighlight[] {
  const result: LogHighlight[] = [];
  const seen = new Set<string>();
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || seen.has(line)) {
      continue;
    }
    const match = TONE_PATTERNS.find(({ pattern }) => pattern.test(line));
    if (!match) {
      continue;
    }
    seen.add(line);
    result.push({ tone: match.tone, text: line.length > MAX_LINE ? `${line.slice(0, MAX_LINE - 1)}…` : line });
    if (result.length >= limit) {
      break;
    }
  }
  return result;
}

export function countLines(text: string): number {
  return text ? text.split(/\r?\n/).length : 0;
}
