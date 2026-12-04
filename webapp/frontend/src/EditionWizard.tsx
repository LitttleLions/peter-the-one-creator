import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  applyNamesPlan,
  estimateEditionStep,
  getBibleCharacters,
  getEditionStages,
  getNamesPlan,
  getNotesChapter,
  getNotesOverview,
  saveBibleCharacters,
  saveNotesChapter,
  startAnalyzeBookJob,
  startEnrichJob
} from "./api";
import {
  STAGE_STATE_LABEL,
  costConfirmText,
  firstActionableStage,
  noteChanges,
  splitAtPhrase,
  type NoteDraft
} from "./editionStages";
import type { BibleCharacter, EditionStage, FootnoteType, StageState } from "./types";

const STAGES_REFETCH_MS = 5_000;
const DOT_CLASS: Record<StageState, string> = {
  done: "completed",
  todo: "running",
  stale: "stale",
  blocked: "",
  skipped: ""
};
const FOOTNOTE_TYPE_LABEL: Record<FootnoteType, string> = {
  foreign: "Fremdsprache",
  archaic: "Altes Wort",
  history: "Geschichte",
  culture: "Kultur",
  unit: "Maßeinheit"
};

type Intensity = "light" | "medium" | "dense";
type WizardProps = {
  bookId: string;
  style: string;
  footnoteIntensity: Intensity;
  jobPanel: ReactNode;
  onJobStarted: (jobId: string) => void;
};

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function EditionWizard({ bookId, style, footnoteIntensity, jobPanel, onJobStarted }: WizardProps) {
  const queryClient = useQueryClient();
  const [openId, setOpenId] = useState<string | null>(null);
  const stagesQuery = useQuery({
    queryKey: ["edition-stages", bookId, style],
    queryFn: () => getEditionStages(bookId, style),
    refetchInterval: STAGES_REFETCH_MS
  });
  const data = stagesQuery.data;
  const busy = data?.busy ?? null;

  // Läuft ein Job zu Ende, öffnet sich die nächste offene Stufe von selbst.
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && !busy) {
      setOpenId(null);
      queryClient.invalidateQueries({ queryKey: ["bible-characters", bookId] });
      queryClient.invalidateQueries({ queryKey: ["names-plan", bookId] });
      queryClient.invalidateQueries({ queryKey: ["notes", bookId] });
    }
    wasBusy.current = Boolean(busy);
  }, [busy, bookId, queryClient]);

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ["edition-stages", bookId] });
    queryClient.invalidateQueries({ queryKey: ["jobs"] });
  }

  function started(jobId: string) {
    onJobStarted(jobId);
    refresh();
  }

  const stages = data?.stages ?? [];
  const effectiveOpen = openId ?? firstActionableStage(stages)?.id ?? null;

  return (
    <div className="panel stack-panel" data-testid="edition-wizard">
      <div className="panel-header">
        <div>
          <h2>Edition vorbereiten</h2>
          <p>
            Sieben Stufen von der Analyse bis zum Export. Der Stand wird aus den Dateien berechnet; KI-Läufe zeigen
            vorher die Kosten, und nur freigegebene Inhalte kommen ins Buch.
          </p>
        </div>
      </div>
      {stagesQuery.isLoading && <div className="table-state">Stufen werden geladen...</div>}
      {stagesQuery.isError && <div className="error-box">{errorText(stagesQuery.error)}</div>}
      {busy && (
        <div className="hint">
          Für dieses Buch läuft gerade ein Job ({busy.kind}). Schreibende Aktionen sind gesperrt, bis er fertig ist.
        </div>
      )}
      {stages.map((stage) => {
        const open = effectiveOpen === stage.id;
        return (
          <div className="stage-card" key={stage.id} data-stage={stage.id} data-state={stage.state}>
            <button
              type="button"
              className="button ghost stage-head"
              aria-expanded={open}
              onClick={() => setOpenId(open ? "" : stage.id)}
            >
              <span className={`status-dot ${DOT_CLASS[stage.state]}`} />
              <strong>{stage.number}. {stage.title}</strong>
              <span className="stage-state">{STAGE_STATE_LABEL[stage.state]}</span>
              <span className="stage-summary">{stage.summary}</span>
            </button>
            {open && (
              <div className="stage-body">
                <StageBody
                  stage={stage}
                  bookId={bookId}
                  style={style}
                  footnoteIntensity={footnoteIntensity}
                  locked={Boolean(busy)}
                  onJobStarted={started}
                  onChanged={refresh}
                />
              </div>
            )}
          </div>
        );
      })}
      {jobPanel}
    </div>
  );
}

type BodyProps = {
  stage: EditionStage;
  bookId: string;
  style: string;
  footnoteIntensity: Intensity;
  locked: boolean;
  onJobStarted: (jobId: string) => void;
  onChanged: () => void;
};

function StageBody(props: BodyProps) {
  const { stage } = props;
  if (stage.state === "blocked") {
    return <div className="hint">{stage.summary}</div>;
  }
  switch (stage.id) {
    case "profile":
      return (
        <div className="hint">
          Module und Profil stellst du im Abschnitt „Module“ weiter oben ein. Fußnoten und Personenverzeichnis
          sind pro Buch schaltbar; ohne aktives Modul ändert sich der Export nicht.
        </div>
      );
    case "analysis":
      return <RunPanel {...props} step="analyze" />;
    case "characters":
      return <CharactersPanel {...props} />;
    case "names":
      return <NamesPanel {...props} />;
    case "footnotes":
      return stage.state === "skipped" ? <div className="hint">{stage.summary}</div> : <RunPanel {...props} step="footnotes" />;
    case "notes_review":
      return stage.state === "skipped" ? <div className="hint">{stage.summary}</div> : <NotesPanel {...props} />;
    case "export":
      return <ExportPanel stage={stage} bookId={props.bookId} />;
    default:
      return null;
  }
}

// ---------------------------------------------------------------------------
// Stufen 2 und 5: KI-Lauf mit Kostenvorschau
// ---------------------------------------------------------------------------

function RunPanel({ stage, bookId, style, footnoteIntensity, locked, onJobStarted, step }: BodyProps & { step: "analyze" | "footnotes" }) {
  const [provider, setProvider] = useState<"none" | "openrouter">("none");
  const [overwrite, setOverwrite] = useState(false);
  const isAnalysis = step === "analyze";
  const estimateMutation = useMutation({
    mutationFn: () =>
      estimateEditionStep(bookId, { step, style, provider, intensity: footnoteIntensity, overwrite })
  });
  const startMutation = useMutation({
    mutationFn: async () => {
      const estimate = await estimateEditionStep(bookId, { step, style, provider, intensity: footnoteIntensity, overwrite });
      const what = isAnalysis ? "Die Analyse" : "Die Fußnoten-Erzeugung";
      if (provider === "openrouter" && !window.confirm(costConfirmText(estimate, what))) {
        return null;
      }
      return isAnalysis
        ? startAnalyzeBookJob({ action: "analyze_book", book_id: bookId, style, provider, overwrite, allow_paid_llm: provider === "openrouter" })
        : startEnrichJob({ action: "enrich", book_id: bookId, style, provider, intensity: footnoteIntensity, overwrite, allow_paid_llm: provider === "openrouter" });
    },
    onSuccess: (result) => {
      if (result) {
        onJobStarted(result.job.job_id);
      }
    }
  });
  const stale = stage.stale_chapters ?? [];

  return (
    <div className="stack-panel">
      <p className="hint">
        {isAnalysis
          ? "Zieht Figuren, Orte und Begriffe aus den deutschen Szenen nach work/bible/. Der Text bleibt unverändert."
          : `Schlägt Fußnoten je Kapitel vor (work/enrichment/). Intensität: ${footnoteIntensity}. Freigegebene und bearbeitete Noten werden nie überschrieben.`}
      </p>
      {stale.length > 0 && (
        <div className="hint">Der Text hat sich in diesen Kapiteln geändert: {stale.join(", ")}. Mit „neu erzeugen“ aktualisieren.</div>
      )}
      <div className="form-grid">
        <label className="form-field">
          <span>Verfahren</span>
          <select value={provider} onChange={(event) => setProvider(event.target.value as "none" | "openrouter")}>
            <option value="none">{isAnalysis ? "Heuristik (kostenlos, nur Namenszählung)" : "Heuristik (kostenlos, nur Kandidaten)"}</option>
            <option value="openrouter">OpenRouter (KI, kostet Tokens)</option>
          </select>
        </label>
      </div>
      <div className="toggle-row">
        <label>
          <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
          <span>{isAnalysis ? "Vorhandene Kapitel-Analysen neu erzeugen" : "Vorhandene Vorschläge neu erzeugen"}</span>
        </label>
      </div>
      {estimateMutation.isError && <div className="error-box">{errorText(estimateMutation.error)}</div>}
      {startMutation.isError && <div className="error-box">{errorText(startMutation.error)}</div>}
      {estimateMutation.data && (
        <div className="command-preview" data-testid="estimate-result">
          <span>Kostenvorschau (Trockenlauf: schreibt nichts, ruft keine API auf)</span>
          <pre className="log-tail compact">{estimateMutation.data.text}</pre>
        </div>
      )}
      <div className="action-row">
        <button className="button secondary" type="button" disabled={estimateMutation.isPending} onClick={() => estimateMutation.mutate()}>
          Kosten schätzen
        </button>
        <button className="button primary" type="button" disabled={locked || startMutation.isPending} onClick={() => startMutation.mutate()}>
          {isAnalysis ? "Analyse starten" : "Vorschläge erzeugen"}
        </button>
        <code>{style} / {provider}</code>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 3: Figuren prüfen
// ---------------------------------------------------------------------------

function CharactersPanel({ bookId, locked, onChanged }: BodyProps) {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["bible-characters", bookId], queryFn: () => getBibleCharacters(bookId) });
  const [drafts, setDrafts] = useState<Record<string, BibleCharacter["status"]>>({});
  const saveMutation = useMutation({
    mutationFn: (approveRest: boolean) =>
      saveBibleCharacters(bookId, { revision: query.data!.revision, statuses: drafts, approve_rest: approveRest }),
    onSuccess: (result) => {
      setDrafts({});
      queryClient.setQueryData(["bible-characters", bookId], result);
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: ["bible-characters", bookId] })
  });
  if (query.isLoading) {
    return <div className="table-state">Figuren werden geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const rows = query.data.characters;
  const statusOf = (char: BibleCharacter) => drafts[char.id] ?? char.status;
  const stillOpen = rows.filter((char) => statusOf(char) === "proposed").length;
  const dirty = Object.keys(drafts).length > 0;

  function approveRest() {
    if (window.confirm(`${stillOpen} noch offene Figur(en) freigeben? Die bereits gesetzten Änderungen werden mit gespeichert.`)) {
      saveMutation.mutate(true);
    }
  }

  return (
    <div className="stack-panel">
      <p className="hint">Nur freigegebene Figuren erscheinen im Personenverzeichnis und in der Namensliste. Warnmarken sind Hinweise, keine Fehler.</p>
      <div className="table-wrap-scroll">
        <table>
          <thead>
            <tr><th>Name</th><th>Ab Kap.</th><th>Rolle</th><th>Hinweise</th><th>Status</th></tr>
          </thead>
          <tbody>
            {rows.map((char) => (
              <tr key={char.id}>
                <td>
                  <strong>{char.name}</strong>
                  {char.aliases.length > 0 && <div className="hint">{char.aliases.join(", ")}</div>}
                </td>
                <td>{char.first_chapter}</td>
                <td>{char.role_at_intro || "–"}</td>
                <td>
                  <div className="badge-row">
                    {char.warnings.map((warning) => <span key={warning} className="issue-badge">{warning}</span>)}
                  </div>
                </td>
                <td>
                  <select
                    aria-label={`Status ${char.name}`}
                    value={statusOf(char)}
                    onChange={(event) => setDrafts((current) => ({ ...current, [char.id]: event.target.value as BibleCharacter["status"] }))}
                  >
                    <option value="proposed">Offen</option>
                    <option value="approved">Freigegeben</option>
                    <option value="rejected">Abgelehnt</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)} Die Liste wurde neu geladen; deine Änderungen sind noch markiert, bitte erneut speichern.</div>}
      <div className="action-row">
        <button className="button primary" type="button" disabled={locked || !dirty || saveMutation.isPending} onClick={() => saveMutation.mutate(false)}>
          Änderungen speichern
        </button>
        <button className="button secondary" type="button" disabled={locked || stillOpen === 0 || saveMutation.isPending} onClick={approveRest}>
          Alle übrigen freigeben ({stillOpen})
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 4: Namen
// ---------------------------------------------------------------------------

function NamesPanel({ bookId, locked, onChanged }: BodyProps) {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["names-plan", bookId], queryFn: () => getNamesPlan(bookId) });
  const applyMutation = useMutation({
    mutationFn: () => applyNamesPlan(bookId, query.data!.plan_hash),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["names-plan", bookId] });
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: ["names-plan", bookId] })
  });
  if (query.isLoading) {
    return <div className="table-state">Plan wird berechnet...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const actions = query.data.actions;
  return (
    <div className="stack-panel">
      <p className="hint">Ergänzt die Namensliste (names.yaml) um freigegebene Figuren. Vorhandene Einträge und Aussehen bleiben unberührt; vor dem Schreiben entsteht eine Kopie names.yaml.bak.</p>
      {actions.length === 0 ? (
        <div className="success-box">Die Namensliste ist auf dem Stand der Bibel.</div>
      ) : (
        <div className="table-wrap-scroll">
          <table>
            <thead><tr><th>Figur</th><th>Aktion</th><th>Detail</th></tr></thead>
            <tbody>
              {actions.map((action) => (
                <tr key={`${action.kind}-${action.id}`}>
                  <td><strong>{action.name}</strong></td>
                  <td>{action.kind}</td>
                  <td>{action.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {applyMutation.isError && <div className="error-box">{errorText(applyMutation.error)} Der Plan wurde neu geladen.</div>}
      {applyMutation.isSuccess && <div className="success-box">{applyMutation.data.applied} Änderung(en) geschrieben.</div>}
      <div className="action-row">
        <button
          className="button primary"
          type="button"
          disabled={locked || actions.length === 0 || applyMutation.isPending}
          onClick={() => {
            if (window.confirm(`${actions.length} Änderung(en) in die Namensliste schreiben?`)) {
              applyMutation.mutate();
            }
          }}
        >
          Plan anwenden
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 6: Noten prüfen
// ---------------------------------------------------------------------------

function NotesPanel({ bookId, style, locked, onChanged }: BodyProps) {
  const [chapter, setChapter] = useState<string | null>(null);
  const overview = useQuery({ queryKey: ["notes", bookId, style], queryFn: () => getNotesOverview(bookId, style) });
  if (chapter) {
    return (
      <NotesChapter
        bookId={bookId}
        style={style}
        chapter={chapter}
        locked={locked}
        onBack={() => setChapter(null)}
        onChanged={onChanged}
      />
    );
  }
  if (overview.isLoading) {
    return <div className="table-state">Kapitel werden geladen...</div>;
  }
  if (overview.isError || !overview.data) {
    return <div className="error-box">{errorText(overview.error)}</div>;
  }
  const sum = (field: "proposed" | "approved" | "rejected") =>
    overview.data.chapters.reduce((total, row) => total + (row[field] ?? 0), 0);
  return (
    <div className="table-wrap-scroll">
      <table>
        <thead><tr><th>Kapitel</th><th>Offen</th><th>Freigegeben</th><th>Abgelehnt</th><th>Hinweis</th><th /></tr></thead>
        <tbody>
          {overview.data.chapters.map((row) => (
            <tr key={row.chapter}>
              <td>{row.chapter}</td>
              <td>{row.has_file ? row.proposed : "–"}</td>
              <td>{row.has_file ? row.approved : "–"}</td>
              <td>{row.has_file ? row.rejected : "–"}</td>
              <td>
                {row.problem ? <span className="issue-badge">Datei unlesbar</span>
                  : !row.has_file ? "Noch keine Vorschläge"
                  : row.stale ? <span className="issue-badge">Text geändert</span> : ""}
              </td>
              <td>
                <button className="button secondary compact" type="button" disabled={!row.has_file || Boolean(row.problem)} onClick={() => setChapter(row.chapter)}>
                  Prüfen
                </button>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td><strong>Ganzes Buch</strong></td>
            <td><strong>{sum("proposed")}</strong></td>
            <td><strong>{sum("approved")}</strong></td>
            <td><strong>{sum("rejected")}</strong></td>
            <td colSpan={2}>Kapitel mit offenen Noten: {overview.data.chapters.filter((row) => (row.proposed ?? 0) > 0).length}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

function NotesChapter({ bookId, style, chapter, locked, onBack, onChanged }: {
  bookId: string; style: string; chapter: string; locked: boolean; onBack: () => void; onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const key = ["notes", bookId, style, chapter];
  const query = useQuery({ queryKey: key, queryFn: () => getNotesChapter(bookId, chapter, style) });
  const [drafts, setDrafts] = useState<Record<string, NoteDraft>>({});
  const revision = query.data?.revision;
  useEffect(() => setDrafts({}), [chapter, revision]);
  const saveMutation = useMutation({
    mutationFn: (approveRest: boolean) =>
      saveNotesChapter(bookId, chapter, style, {
        revision: query.data!.revision,
        changes: noteChanges(query.data!.footnotes, drafts),
        approve_rest: approveRest
      }),
    onSuccess: (result) => {
      queryClient.setQueryData(key, result);
      queryClient.invalidateQueries({ queryKey: ["notes", bookId, style] });
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key })
  });
  if (query.isLoading) {
    return <div className="table-state">Noten werden geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const view = query.data;
  const pending = noteChanges(view.footnotes, drafts).length;
  const patch = (id: string, change: NoteDraft) => setDrafts((current) => ({ ...current, [id]: { ...current[id], ...change } }));
  const statusOf = (id: string, fallback: string) => drafts[id]?.status ?? fallback;
  const openCount = view.footnotes.filter((note) => statusOf(note.id, note.status) === "proposed").length;

  return (
    <div className="stack-panel">
      <div className="action-row">
        <button className="button secondary compact" type="button" onClick={onBack}>← Alle Kapitel</button>
        <strong>Kapitel {chapter}</strong>
        <code>{view.source}</code>
      </div>
      {view.stale && <div className="hint">Der Kapiteltext hat sich seit dem Erzeugen geändert. Freigaben können an der Prüfung scheitern; dann Vorschläge neu erzeugen.</div>}
      {view.warnings.map((warning) => <div className="hint" key={warning}>{warning}</div>)}
      {view.footnotes.length === 0 && <div className="table-state">Dieses Kapitel hat keine Vorschläge.</div>}
      {view.footnotes.map((note) => {
        const draft = drafts[note.id] ?? {};
        const [before, hit, after] = splitAtPhrase(note.context, note.phrase);
        const status = statusOf(note.id, note.status);
        return (
          <div className="note-card" key={note.id} data-status={status}>
            <p className="note-context">
              {before}<mark>{hit || note.phrase}</mark>{after}
            </p>
            <label className="form-field">
              <span>Note zu „{note.phrase}“{note.edited ? " (bearbeitet)" : ""}</span>
              <textarea
                rows={2}
                value={draft.note ?? note.note}
                onChange={(event) => patch(note.id, { note: event.target.value })}
              />
            </label>
            <div className="action-row">
              <select
                aria-label={`Typ ${note.phrase}`}
                value={draft.type ?? note.type}
                onChange={(event) => patch(note.id, { type: event.target.value as FootnoteType })}
              >
                {(Object.keys(FOOTNOTE_TYPE_LABEL) as FootnoteType[]).map((type) => (
                  <option key={type} value={type}>{FOOTNOTE_TYPE_LABEL[type]}</option>
                ))}
              </select>
              <select aria-label={`Status ${note.phrase}`} value={status} onChange={(event) => patch(note.id, { status: event.target.value as NoteDraft["status"] })}>
                <option value="proposed">Offen</option>
                <option value="approved">Freigegeben</option>
                <option value="rejected">Abgelehnt</option>
              </select>
            </div>
          </div>
        );
      })}
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)}</div>}
      <div className="action-row">
        <button className="button primary" type="button" disabled={locked || pending === 0 || saveMutation.isPending} onClick={() => saveMutation.mutate(false)}>
          Änderungen speichern ({pending})
        </button>
        <button
          className="button secondary"
          type="button"
          disabled={locked || openCount === 0 || saveMutation.isPending}
          onClick={() => {
            if (window.confirm(`${openCount} noch offene Note(n) dieses Kapitels freigeben? Jede wird vorher geprüft.`)) {
              saveMutation.mutate(true);
            }
          }}
        >
          Alle offenen freigeben ({openCount})
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 7: Export
// ---------------------------------------------------------------------------

function ExportPanel({ stage, bookId }: { stage: EditionStage; bookId: string }) {
  const warnings = stage.warnings ?? [];
  return (
    <div className="stack-panel">
      <p className="hint">
        Freigegebene Noten: {stage.approved_notes ?? 0} · Freigegebene Figuren: {stage.approved_characters ?? 0}
      </p>
      {warnings.map((warning) => <div className="error-box" key={warning}>{warning}</div>)}
      {warnings.length === 0 && <div className="success-box">Keine Hinweise: aktive Module haben freigegebene Inhalte.</div>}
      <div className="action-row">
        <Link className="button primary" to={`/books/${bookId}/export`}>Zum Export</Link>
      </div>
    </div>
  );
}
