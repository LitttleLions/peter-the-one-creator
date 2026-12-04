import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  applyNamesPlan,
  estimateEditionStep,
  getBibleCharacters,
  getContextOverview,
  getContextPage,
  getEditionStages,
  getMottos,
  getNamesPlan,
  getNotesChapter,
  getNotesOverview,
  saveBibleCharacters,
  saveContextPage,
  saveMottos,
  saveNotesChapter,
  startAnalyzeBookJob,
  startEnrichContextJob,
  startEnrichJob
} from "./api";
import {
  FOOTNOTE_TYPE_LABEL,
  STAGE_STATE_LABEL,
  costConfirmText,
  firstActionableStage,
  noteChanges,
  paragraphChars,
  splitAtPhrase,
  type NoteDraft
} from "./editionStages";
import { ModelPicker, useBookModel } from "./ModelPicker";
import { ContextList } from "./ContextList";
import { NotesList } from "./NotesList";
import type { BibleCharacter, EditionStage, FootnoteType, MottoEntry, StageState } from "./types";

const STAGES_REFETCH_MS = 5_000;
const DOT_CLASS: Record<StageState, string> = {
  done: "completed",
  todo: "running",
  stale: "stale",
  blocked: "",
  skipped: ""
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
      queryClient.invalidateQueries({ queryKey: ["context", bookId] });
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
            Neun Stufen von der Analyse bis zum Export; Stufen zu ausgeschalteten Modulen sind übersprungen. Der Stand wird aus den Dateien berechnet; KI-Läufe zeigen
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
    case "context":
      return stage.state === "skipped" ? <div className="hint">{stage.summary}</div> : <ContextPanel {...props} />;
    case "mottos":
      return stage.state === "skipped" ? <div className="hint">{stage.summary}</div> : <MottosPanel {...props} />;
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
  const bookModel = useBookModel(bookId, step);
  const model = provider === "openrouter" ? bookModel : undefined;
  const isAnalysis = step === "analyze";
  const estimateMutation = useMutation({
    mutationFn: () =>
      estimateEditionStep(bookId, { step, style, provider, model, intensity: footnoteIntensity, overwrite })
  });
  const startMutation = useMutation({
    mutationFn: async () => {
      const estimate = await estimateEditionStep(bookId, { step, style, provider, model, intensity: footnoteIntensity, overwrite });
      const what = isAnalysis ? "Die Analyse" : "Die Fußnoten-Erzeugung";
      if (provider === "openrouter" && !window.confirm(costConfirmText(estimate, what))) {
        return null;
      }
      return isAnalysis
        ? startAnalyzeBookJob({ action: "analyze_book", book_id: bookId, style, provider, model, overwrite, allow_paid_llm: provider === "openrouter" })
        : startEnrichJob({ action: "enrich", book_id: bookId, style, provider, model, intensity: footnoteIntensity, overwrite, allow_paid_llm: provider === "openrouter" });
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
        {provider === "openrouter" && <ModelPicker bookId={bookId} topic={step} />}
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
        <code>{style} / {provider}{model ? ` / ${model}` : ""}</code>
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
  const [edits, setEdits] = useState<Record<string, { main?: boolean; cast_text?: string }>>({});
  const [onlyOpen, setOnlyOpen] = useState(false);
  const saveMutation = useMutation({
    mutationFn: (approveRest: boolean) =>
      saveBibleCharacters(bookId, { revision: query.data!.revision, statuses: drafts, approve_rest: approveRest, edits }),
    onSuccess: (result) => {
      setDrafts({});
      setEdits({});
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
  const dirty = Object.keys(drafts).length > 0 || Object.keys(edits).length > 0;
  const patchEdit = (id: string, change: { main?: boolean; cast_text?: string }) =>
    setEdits((current) => ({ ...current, [id]: { ...current[id], ...change } }));

  function approveRest() {
    if (window.confirm(`${stillOpen} noch offene Figur(en) freigeben? Die bereits gesetzten Änderungen werden mit gespeichert.`)) {
      saveMutation.mutate(true);
    }
  }

  return (
    <div className="stack-panel">
      <p className="hint">
        Nur freigegebene Figuren erscheinen im Personenverzeichnis und in der Namensliste. Hauptfiguren stehen dort in
        einer eigenen Gruppe ganz oben; der Text für das Verzeichnis ersetzt den Satz vom ersten Auftreten (leer lassen =
        Satz behalten). Warnmarken sind Hinweise, keine Fehler.
      </p>
      <div className="toggle-row">
        <label>
          <input type="checkbox" checked={onlyOpen} onChange={(event) => setOnlyOpen(event.target.checked)} />
          <span>Nur offene Figuren zeigen ({stillOpen})</span>
        </label>
      </div>
      <div className="table-wrap-scroll">
        <table>
          <thead>
            <tr><th>Name</th><th>Ab Kap.</th><th>Haupt&shy;figur</th><th>Text im Personenverzeichnis</th><th>Hinweise</th><th>Status</th></tr>
          </thead>
          <tbody>
            {rows.filter((char) => !onlyOpen || statusOf(char) === "proposed" || char.id in drafts).map((char) => (
              <tr key={char.id}>
                <td>
                  <strong>{char.name}</strong>
                  {char.aliases.length > 0 && <div className="hint">{char.aliases.join(", ")}</div>}
                </td>
                <td>{char.first_chapter}</td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Hauptfigur ${char.name}`}
                    checked={edits[char.id]?.main ?? char.main}
                    onChange={(event) => patchEdit(char.id, { main: event.target.checked })}
                  />
                </td>
                <td>
                  <input
                    aria-label={`Text im Personenverzeichnis ${char.name}`}
                    value={edits[char.id]?.cast_text ?? char.cast_text}
                    placeholder={char.role_at_intro || "Kein Rollenhinweis"}
                    maxLength={160}
                    onChange={(event) => patchEdit(char.id, { cast_text: event.target.value })}
                  />
                </td>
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
  const [mode, setMode] = useState<"list" | "chapters">("list");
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
  const modeSwitch = (
    <div className="action-row">
      <button className={`button compact ${mode === "list" ? "primary" : "secondary"}`} type="button" onClick={() => setMode("list")}>
        Liste: alle Noten
      </button>
      <button className={`button compact ${mode === "chapters" ? "primary" : "secondary"}`} type="button" onClick={() => setMode("chapters")}>
        Nach Kapiteln
      </button>
    </div>
  );
  if (mode === "list") {
    return (
      <div className="stack-panel">
        {modeSwitch}
        <NotesList bookId={bookId} style={style} locked={locked} onChanged={onChanged} />
      </div>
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
    <div className="stack-panel">
      {modeSwitch}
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
// Stufe 7: Kontextseiten
// ---------------------------------------------------------------------------

function ContextPanel({ bookId, style, locked, onJobStarted, onChanged }: BodyProps) {
  const [chapter, setChapter] = useState<string | null>(null);
  const [mode, setMode] = useState<"list" | "chapters">("list");
  const [overwrite, setOverwrite] = useState(false);
  const [scopeChapter, setScopeChapter] = useState("");
  const model = useBookModel(bookId, "context");
  const overview = useQuery({ queryKey: ["context", bookId, style], queryFn: () => getContextOverview(bookId, style) });
  const scope = scopeChapter.trim() ? ("chapter" as const) : ("book" as const);
  const request = { step: "context" as const, style, provider: "openrouter" as const, model, scope, chapter: scopeChapter.trim() || undefined, overwrite };
  const estimateMutation = useMutation({ mutationFn: () => estimateEditionStep(bookId, request) });
  const startMutation = useMutation({
    mutationFn: async () => {
      const estimate = await estimateEditionStep(bookId, request);
      if (estimate.paid && !window.confirm(costConfirmText(estimate, "Die Erzeugung der Kontextseiten"))) {
        return null;
      }
      return startEnrichContextJob({
        action: "enrich_context", book_id: bookId, style, scope, chapter: scopeChapter.trim() || undefined,
        model, overwrite, allow_paid_llm: true
      });
    },
    onSuccess: (result) => {
      if (result) {
        onJobStarted(result.job.job_id);
      }
    }
  });
  if (chapter) {
    return <ContextPage bookId={bookId} style={style} chapter={chapter} locked={locked} onBack={() => setChapter(null)} onChanged={onChanged} />;
  }
  const rows = overview.data?.chapters ?? [];
  const STATUS_LABEL = { proposed: "Offen", approved: "Freigegeben", rejected: "Abgelehnt" } as const;
  return (
    <div className="stack-panel">
      <p className="hint">
        Je Kapitel drei Absätze (Zeitfenster, Genauer hingeschaut, Zum Weiterdenken), 1100–1450 Zeichen, gerahmt nach
        der Kapitelüberschrift. Die KI schreibt nur Vorschläge; erst deine Freigabe bringt sie ins Buch.
      </p>
      <div className="form-grid">
        <label className="form-field">
          <span>Nur Kapitel (leer = ganzes Buch)</span>
          <input value={scopeChapter} placeholder="z. B. 003" onChange={(event) => setScopeChapter(event.target.value)} />
        </label>
        <ModelPicker bookId={bookId} topic="context" />
      </div>
      <div className="toggle-row">
        <label>
          <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
          <span>Nicht freigegebene Vorschläge neu erzeugen (freigegebene und bearbeitete bleiben)</span>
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
          Kontextseiten erzeugen
        </button>
      </div>
      <div className="action-row">
        <button className={`button compact ${mode === "list" ? "primary" : "secondary"}`} type="button" onClick={() => setMode("list")}>
          Liste: alle Seiten
        </button>
        <button className={`button compact ${mode === "chapters" ? "primary" : "secondary"}`} type="button" onClick={() => setMode("chapters")}>
          Nach Kapiteln
        </button>
      </div>
      {mode === "list" && <ContextList bookId={bookId} style={style} locked={locked} onChanged={onChanged} />}
      {mode === "chapters" && overview.isLoading && <div className="table-state">Kapitel werden geladen...</div>}
      {mode === "chapters" && overview.isError && <div className="error-box">{errorText(overview.error)}</div>}
      {mode === "chapters" && rows.length > 0 && (
        <div className="table-wrap-scroll">
          <table>
            <thead><tr><th>Kapitel</th><th>Status</th><th>Zeichen</th><th>Hinweis</th><th /></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.chapter}>
                  <td>{row.chapter}</td>
                  <td>{row.has_file && row.status ? STATUS_LABEL[row.status] : "–"}</td>
                  <td>{row.has_file ? row.chars : "–"}</td>
                  <td>
                    {row.problem ? <span className="issue-badge">Datei unlesbar</span>
                      : !row.has_file ? "Noch keine Seite"
                      : <>
                          {row.stale && <span className="issue-badge">Text geändert</span>}
                          {(row.similar ?? []).length > 0 && <span className="issue-badge" title={(row.similar ?? []).join(" ")}>Wiederholt andere Seiten</span>}
                          {!row.valid && row.status !== "rejected" && <span className="issue-badge">Länge/Aufbau prüfen</span>}
                        </>}
                  </td>
                  <td>
                    <button className="button secondary compact" type="button" disabled={!row.has_file || Boolean(row.problem)} onClick={() => setChapter(row.chapter)}>
                      Prüfen
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function ContextPage({ bookId, style, chapter, locked, onBack, onChanged }: {
  bookId: string; style: string; chapter: string; locked: boolean; onBack: () => void; onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const key = ["context", bookId, style, chapter];
  const query = useQuery({ queryKey: key, queryFn: () => getContextPage(bookId, chapter, style) });
  const [draft, setDraft] = useState<string[] | null>(null);
  const revision = query.data?.revision;
  useEffect(() => setDraft(null), [chapter, revision]);
  const saveMutation = useMutation({
    mutationFn: (status?: "proposed" | "approved" | "rejected") =>
      saveContextPage(bookId, chapter, style, { revision: query.data!.revision, paragraphs: draft ?? undefined, status }),
    onSuccess: (result) => {
      queryClient.setQueryData(key, result);
      queryClient.invalidateQueries({ queryKey: ["context", bookId, style] });
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key })
  });
  if (query.isLoading) {
    return <div className="table-state">Seite wird geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const view = query.data;
  const paragraphs = draft ?? view.paragraphs;
  const chars = paragraphChars(paragraphs);
  const inRange = chars >= view.min_chars && chars <= view.max_chars;
  const STATUS_LABEL = { proposed: "Offen", approved: "Freigegeben", rejected: "Abgelehnt" } as const;
  return (
    <div className="stack-panel">
      <div className="action-row">
        <button className="button secondary compact" type="button" onClick={onBack}>← Alle Kapitel</button>
        <strong>Kapitel {chapter}</strong>
        <code>{view.source}{view.model ? ` · ${view.model}` : ""}</code>
        <span className="stage-state">{STATUS_LABEL[view.status]}{view.edited ? " (bearbeitet)" : ""}</span>
      </div>
      {view.stale && <div className="hint">Der Kapiteltext hat sich seit dem Erzeugen geändert. Bitte prüfen, ob die Seite noch passt.</div>}
      {view.warnings.map((warning) => <div className="hint" key={warning}>{warning}</div>)}
      {(view.similar ?? []).map((hint) => <div className="hint" key={hint}>{hint}</div>)}
      {view.chapter_start && <p className="note-context">Kapitelanfang: {view.chapter_start}…</p>}
      {view.labels.map((label, index) => (
        <label className="form-field" key={label}>
          <span>{label}</span>
          <textarea
            rows={6}
            value={paragraphs[index] ?? ""}
            onChange={(event) => {
              const next = [...paragraphs];
              next[index] = event.target.value;
              setDraft(next);
            }}
          />
        </label>
      ))}
      <div className={inRange ? "hint" : "error-box"}>
        {chars} Zeichen (verlangt: {view.min_chars}–{view.max_chars}).
        {draft === null && view.errors.length > 0 ? ` ${view.errors[0]}` : ""}
      </div>
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)}</div>}
      <div className="action-row">
        <button className="button secondary" type="button" disabled={locked || draft === null || saveMutation.isPending} onClick={() => saveMutation.mutate(undefined)}>
          Entwurf speichern
        </button>
        <button className="button primary" type="button" disabled={locked || !inRange || saveMutation.isPending} onClick={() => saveMutation.mutate("approved")}>
          {draft === null ? "Freigeben" : "Speichern und freigeben"}
        </button>
        <button className="button secondary" type="button" disabled={locked || saveMutation.isPending} onClick={() => saveMutation.mutate("rejected")}>
          Ablehnen
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 8: Zeit-Zitate (work/mottos.yaml, von Hand gepflegt)
// ---------------------------------------------------------------------------

const EMPTY_MOTTO: MottoEntry = { chapter: "", text: "", source: "", year: "", public_domain: "" };

const MOTTO_STATUS_LABEL = { proposed: "Offen", approved: "Freigegeben", rejected: "Abgelehnt" } as const;

function MottosPanel({ bookId, style, locked, onJobStarted, onChanged }: BodyProps) {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["mottos", bookId], queryFn: () => getMottos(bookId) });
  const [draft, setDraft] = useState<MottoEntry[] | null>(null);
  const [scopeChapter, setScopeChapter] = useState("");
  const [overwrite, setOverwrite] = useState(false);
  const model = useBookModel(bookId, "context");
  const revision = query.data?.revision;
  useEffect(() => setDraft(null), [revision]);
  const scope = scopeChapter.trim() ? ("chapter" as const) : ("book" as const);
  const estimateRequest = {
    step: "mottos" as const, style, provider: "openrouter" as const, model, scope,
    chapter: scopeChapter.trim() || undefined, overwrite
  };
  const estimateMutation = useMutation({ mutationFn: () => estimateEditionStep(bookId, estimateRequest) });
  const startMutation = useMutation({
    mutationFn: async () => {
      const estimate = await estimateEditionStep(bookId, estimateRequest);
      if (estimate.paid && !window.confirm(costConfirmText(estimate, "Die Erzeugung der Zeit-Zitate"))) {
        return null;
      }
      return startEnrichContextJob({
        action: "enrich_context", book_id: bookId, style, mottos: true, scope,
        chapter: scopeChapter.trim() || undefined, model, overwrite, allow_paid_llm: true
      });
    },
    onSuccess: (result) => {
      if (result) {
        onJobStarted(result.job.job_id);
      }
    }
  });
  const saveMutation = useMutation({
    mutationFn: () =>
      saveMottos(bookId, {
        revision: query.data!.revision,
        entries: (draft ?? []).map((entry) =>
          entry.kind === "typical" ? entry : { ...entry, year: Number(entry.year) }
        )
      }),
    onSuccess: (result) => {
      queryClient.setQueryData(["mottos", bookId], result);
      onChanged();
    },
    onError: () => queryClient.invalidateQueries({ queryKey: ["mottos", bookId] })
  });
  if (query.isLoading) {
    return <div className="table-state">Zitate werden geladen...</div>;
  }
  if (query.isError || !query.data) {
    return <div className="error-box">{errorText(query.error)}</div>;
  }
  const entries = draft ?? query.data.entries;
  const patch = (index: number, change: Partial<MottoEntry>) =>
    setDraft(entries.map((entry, i) => (i === index ? { ...entry, ...change } : entry)));
  return (
    <div className="stack-panel">
      <p className="hint">
        Das Zitat steht unter der Kapitelüberschrift, je Kapitel höchstens eines. Zwei Arten: ein echtes Zitat mit Quelle,
        Jahr und Beleg, dass es gemeinfrei ist, oder ein zeittypischer KI-Vorschlag. Der darf erfunden sein, soll die Zeit
        erklären und wird erst nach deiner Freigabe gedruckt, mit dem Zusatz „{query.data.typical_label ?? "zeittypisch, nicht als Quelle belegt"}“.
        Einträge mit Lücken werden nicht gedruckt.
      </p>
      <div className="form-grid">
        <label className="form-field">
          <span>Nur Kapitel (leer = ganzes Buch)</span>
          <input value={scopeChapter} placeholder="z. B. 003" onChange={(event) => setScopeChapter(event.target.value)} />
        </label>
        <ModelPicker bookId={bookId} topic="context" />
      </div>
      <div className="toggle-row">
        <label>
          <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
          <span>Nicht freigegebene Vorschläge neu erzeugen (freigegebene, bearbeitete und kuratierte Zitate bleiben)</span>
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
        <button className="button primary" type="button" disabled={locked || draft !== null || startMutation.isPending} onClick={() => startMutation.mutate()}>
          Zitate vorschlagen
        </button>
      </div>
      {draft !== null && <div className="hint">Ungespeicherte Änderungen: erst speichern, dann neue Vorschläge erzeugen.</div>}
      {query.data.warnings.map((warning) => <div className="hint" key={warning}>{warning}</div>)}
      {entries.map((entry, index) => entry.kind === "typical" ? (
        <div className="note-card" key={index}>
          <div className="form-grid">
            <label className="form-field"><span>Kapitel</span>
              <input value={entry.chapter} onChange={(event) => patch(index, { chapter: event.target.value })} />
            </label>
            <label className="form-field"><span>Zuschreibung</span>
              <input
                value={entry.source}
                placeholder="z. B. Stimme eines Moskauer Kaufmanns, um 1700"
                onChange={(event) => patch(index, { source: event.target.value, edited: true, status: "proposed" })}
              />
            </label>
            <div className="form-field"><span>Status</span>
              <span className="issue-badge">{MOTTO_STATUS_LABEL[entry.status ?? "proposed"]}</span>
              {entry.edited && <span className="hint">bearbeitet</span>}
            </div>
          </div>
          <label className="form-field">
            <span>Zeittypisches Zitat ({entry.text.length}/{query.data.max_chars})</span>
            <textarea rows={2} value={entry.text} onChange={(event) => patch(index, { text: event.target.value, edited: true, status: "proposed" })} />
          </label>
          <div className="action-row">
            <button className="button primary compact" type="button" disabled={entry.status === "approved"} onClick={() => patch(index, { status: "approved" })}>
              Freigeben
            </button>
            <button className="button secondary compact" type="button" disabled={entry.status === "rejected"} onClick={() => patch(index, { status: "rejected" })}>
              Ablehnen
            </button>
            <button className="button secondary compact" type="button" onClick={() => setDraft(entries.filter((_, i) => i !== index))}>
              Entfernen
            </button>
          </div>
        </div>
      ) : (
        <div className="note-card" key={index}>
          <div className="form-grid">
            <label className="form-field"><span>Kapitel</span>
              <input value={entry.chapter} placeholder="003" onChange={(event) => patch(index, { chapter: event.target.value })} />
            </label>
            <label className="form-field"><span>Jahr</span>
              <input value={String(entry.year ?? "")} inputMode="numeric" onChange={(event) => patch(index, { year: event.target.value })} />
            </label>
            <label className="form-field"><span>Quelle</span>
              <input value={entry.source} placeholder="Autor, Werk" onChange={(event) => patch(index, { source: event.target.value })} />
            </label>
            <label className="form-field"><span>Beleg Gemeinfreiheit</span>
              <input value={entry.public_domain ?? ""} placeholder="z. B. Autor † 1910" onChange={(event) => patch(index, { public_domain: event.target.value })} />
            </label>
          </div>
          <label className="form-field">
            <span>Zitat ({entry.text.length}/{query.data.max_chars})</span>
            <textarea rows={2} value={entry.text} onChange={(event) => patch(index, { text: event.target.value })} />
          </label>
          <div className="action-row">
            <button className="button secondary compact" type="button" onClick={() => setDraft(entries.filter((_, i) => i !== index))}>
              Entfernen
            </button>
          </div>
        </div>
      ))}
      {entries.length === 0 && <div className="table-state">Noch kein Zitat eingetragen.</div>}
      {saveMutation.isError && <div className="error-box">{errorText(saveMutation.error)}</div>}
      <div className="action-row">
        <button className="button secondary" type="button" onClick={() => setDraft([...entries, { ...EMPTY_MOTTO }])}>
          Zitat hinzufügen
        </button>
        <button className="button primary" type="button" disabled={locked || draft === null || saveMutation.isPending} onClick={() => saveMutation.mutate()}>
          Speichern
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stufe 9: Export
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
