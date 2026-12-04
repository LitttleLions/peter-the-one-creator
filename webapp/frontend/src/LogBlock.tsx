import type { ReactNode } from "react";
import { countLines, jobLogHighlights } from "./jobLog";

/** Zuklappbarer Bereich fuer lange Ausgaben (Logs, Listen); standardmaessig zu. */
export function Fold({ label, open = false, children }: { label: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="fold" open={open}>
      <summary>{label}</summary>
      {children}
    </details>
  );
}

/** Wichtige Zeilen eines Job-Logs als Etiketten; darunter das Roh-Log zugeklappt. */
export function JobLogSummary({ text, children }: { text: string; children: ReactNode }) {
  const highlights = jobLogHighlights(text);
  const lines = countLines(text);
  return (
    <div className="job-log-summary">
      {highlights.length > 0 && (
        <ul className="log-highlights">
          {highlights.map((item) => (
            <li key={`${item.tone}-${item.text}`} className={`log-highlight ${item.tone}`} title={item.text}>
              {item.text}
            </li>
          ))}
        </ul>
      )}
      {lines > 0 ? <Fold label={`Log anzeigen (${lines} Zeilen)`}>{children}</Fold> : children}
    </div>
  );
}

/** Beschriftete Werte statt eines dunklen Textblocks. */
export function KeyValueList({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="key-value-list">
      {rows.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd title={value}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
