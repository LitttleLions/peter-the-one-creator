import type {
  ActionPlanResponse,
  AnalyzeBookRequest,
  BibleCharactersResponse,
  BookStylesResponse,
  BookNamesResponse,
  BookSettingsSaveRequest,
  BookSettingsSaveResponse,
  IllustrationSettingSaveResponse,
  BooksResponse,
  BuildShelfWebsiteRequest,
  BuildWebpageDistRequest,
  ChaptersResponse,
  EditionEstimateRequest,
  EditionEstimateResponse,
  EditionModules,
  EditionSettings,
  EditionStagesResponse,
  EnrichContextJobRequest,
  EnrichJobRequest,
  ContextAllResponse,
  ContextOverviewResponse,
  ContextPageResponse,
  MottoEntry,
  MottosResponse,
  GitignoreSettings,
  ExportInfoResponse,
  ExportJobRequest,
  ExtractChaptersRequest,
  IllustrationBatchRequest,
  InitBookRequest,
  JobDetail,
  JobResponse,
  JobsResponse,
  JobStartResponse,
  LogDetailResponse,
  LogsResponse,
  ModelsResponse,
  OptimizeAssetsRequest,
  MarketingContext,
  NamesPlanResponse,
  NoteChange,
  NotesAllResponse,
  NotesChapterResponse,
  NotesOverviewResponse,
  MarketingJobRequest,
  XClipJobRequest,
  HiggsfieldModelsResponse,
  LiveModelsResponse,
  ModelSelection,
  ModelSelectionUpdate,
  ReviewArtifactsResponse,
  ReviewFixRequest,
  ReviewJobRequest,
  SetupResponse,
  StyleTestResponse,
  TranslateBatchRequest,
  WebsiteBooksResponse,
  WebsiteSettings
} from "./types";

async function requestJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }
  return response.json() as Promise<T>;
}

export function getBooks(): Promise<BooksResponse> {
  return requestJson<BooksResponse>("/api/books");
}

export function getSetup(): Promise<SetupResponse> {
  return requestJson<SetupResponse>("/api/setup");
}

export function getChapters(bookId: string, style?: string): Promise<ChaptersResponse> {
  const params = style ? `?style=${encodeURIComponent(style)}` : "";
  return requestJson<ChaptersResponse>(`/api/books/${encodeURIComponent(bookId)}/chapters${params}`);
}

export function getBookStyles(bookId: string): Promise<BookStylesResponse> {
  return requestJson<BookStylesResponse>(`/api/books/${encodeURIComponent(bookId)}/styles`);
}

export function getBookNames(bookId: string): Promise<BookNamesResponse> {
  return requestJson<BookNamesResponse>(`/api/books/${encodeURIComponent(bookId)}/names`);
}

export function saveBookNames(bookId: string, names: unknown[]): Promise<BookNamesResponse> {
  return requestJson<BookNamesResponse>(`/api/books/${encodeURIComponent(bookId)}/names`, {
    method: "PUT",
    body: JSON.stringify({ names })
  });
}

export function saveBookSettings(bookId: string, settings: BookSettingsSaveRequest): Promise<BookSettingsSaveResponse> {
  return requestJson<BookSettingsSaveResponse>(`/api/books/${encodeURIComponent(bookId)}/settings`, {
    method: "PUT",
    body: JSON.stringify(settings)
  });
}

export function saveIllustrationSetting(
  bookId: string,
  illustrationSetting: string
): Promise<IllustrationSettingSaveResponse> {
  return requestJson<IllustrationSettingSaveResponse>(
    `/api/books/${encodeURIComponent(bookId)}/illustration-setting`,
    {
      method: "PUT",
      body: JSON.stringify({ illustration_setting: illustrationSetting })
    }
  );
}

export function getBookGitignore(bookId: string): Promise<GitignoreSettings> {
  return requestJson<GitignoreSettings>(
    `/api/books/${encodeURIComponent(bookId)}/gitignore`
  );
}

export function saveBookGitignore(
  bookId: string,
  largeAssets: boolean
): Promise<GitignoreSettings> {
  return requestJson<GitignoreSettings>(
    `/api/books/${encodeURIComponent(bookId)}/gitignore`,
    {
      method: "PUT",
      body: JSON.stringify({ large_assets: largeAssets })
    }
  );
}

export function getBookWebsite(bookId: string): Promise<WebsiteSettings> {
  return requestJson<WebsiteSettings>(`/api/books/${encodeURIComponent(bookId)}/website`);
}

export function saveBookWebsite(
  bookId: string,
  settings: { enabled: boolean; amazon_url: string; sort_order: number | null }
): Promise<WebsiteSettings> {
  return requestJson<WebsiteSettings>(`/api/books/${encodeURIComponent(bookId)}/website`, {
    method: "PUT",
    body: JSON.stringify(settings)
  });
}

export function getBookEdition(bookId: string): Promise<EditionSettings> {
  return requestJson<EditionSettings>(`/api/books/${encodeURIComponent(bookId)}/edition`);
}

export function saveBookEdition(
  bookId: string,
  settings: { revision: string; profile: string | null; modules: EditionModules }
): Promise<EditionSettings> {
  return requestJson<EditionSettings>(`/api/books/${encodeURIComponent(bookId)}/edition`, {
    method: "PUT",
    body: JSON.stringify(settings)
  });
}

export function getWebsiteBooks(enabledOnly = false): Promise<WebsiteBooksResponse> {
  const params = enabledOnly ? "?enabled_only=true" : "";
  return requestJson<WebsiteBooksResponse>(`/api/website/books${params}`);
}

export function getReviewArtifacts(bookId: string, style: string): Promise<ReviewArtifactsResponse> {
  return requestJson<ReviewArtifactsResponse>(`/api/books/${encodeURIComponent(bookId)}/reviews/${encodeURIComponent(style)}`);
}

export function getExportInfo(bookId: string, style: string, scope: string, chapter?: string): Promise<ExportInfoResponse> {
  const params = new URLSearchParams({ scope });
  if (chapter) {
    params.set("chapter", chapter);
  }
  return requestJson<ExportInfoResponse>(`/api/books/${encodeURIComponent(bookId)}/exports/${encodeURIComponent(style)}?${params.toString()}`);
}

export function getMarketingContext(bookId: string, style?: string): Promise<MarketingContext> {
  const params = style ? `?style=${encodeURIComponent(style)}` : "";
  return requestJson<MarketingContext>(`/api/books/${encodeURIComponent(bookId)}/marketing${params}`);
}

export function startMarketingJob(payload: MarketingJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startXClipJob(payload: XClipJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function getStyleTest(bookId: string, chapter: string, scene?: string): Promise<StyleTestResponse> {
  const params = new URLSearchParams({ chapter });
  if (scene) {
    params.set("scene", String(Number(scene)));
  }
  return requestJson<StyleTestResponse>(`/api/books/${encodeURIComponent(bookId)}/style-test?${params.toString()}`);
}

export function getModels(): Promise<ModelsResponse> {
  return requestJson<ModelsResponse>("/api/models");
}

export function getLiveModels(refresh = false): Promise<LiveModelsResponse> {
  return requestJson<LiveModelsResponse>(`/api/models/live${refresh ? "?refresh=true" : ""}`);
}

export function getModelSelection(bookId?: string): Promise<ModelSelection> {
  return requestJson<ModelSelection>(`/api/model-selection${bookId ? `?book_id=${encodeURIComponent(bookId)}` : ""}`);
}

export function saveModelSelection(payload: ModelSelectionUpdate): Promise<ModelSelection> {
  return requestJson<ModelSelection>("/api/model-selection", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
}

export function getHiggsfieldModels(): Promise<HiggsfieldModelsResponse> {
  return requestJson<HiggsfieldModelsResponse>("/api/higgsfield-models");
}

export function getOllamaModels(): Promise<ModelsResponse> {
  return requestJson<ModelsResponse>("/api/ollama-models");
}

export function getJobs(limit = 20, bookId?: string): Promise<JobsResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (bookId) {
    params.set("book_id", bookId);
  }
  return requestJson<JobsResponse>(`/api/jobs?${params.toString()}`);
}

export function getLogs(bookId?: string, limit = 50): Promise<LogsResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (bookId) {
    params.set("book_id", bookId);
  }
  return requestJson<LogsResponse>(`/api/logs?${params.toString()}`);
}

export function getLog(logId: string, lines = 300): Promise<LogDetailResponse> {
  return requestJson<LogDetailResponse>(`/api/logs/${encodeURIComponent(logId)}?lines=${lines}`);
}

export function getJob(jobId: string): Promise<JobResponse> {
  return requestJson<JobResponse>(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export function stopJob(jobId: string): Promise<JobResponse & { stopped: boolean; message?: string }> {
  return requestJson<JobResponse & { stopped: boolean; message?: string }>(
    `/api/jobs/${encodeURIComponent(jobId)}/stop`,
    { method: "POST" }
  );
}

export function startTranslateBatchJob(payload: TranslateBatchRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function planAction(payload: TranslateBatchRequest | ReviewJobRequest | ReviewFixRequest | ExportJobRequest | MarketingJobRequest | XClipJobRequest | IllustrationBatchRequest | OptimizeAssetsRequest | AnalyzeBookRequest | InitBookRequest | ExtractChaptersRequest | BuildShelfWebsiteRequest | BuildWebpageDistRequest): Promise<ActionPlanResponse> {
  return requestJson<ActionPlanResponse>("/api/actions/plan", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startReviewJob(payload: ReviewJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startReviewFixJob(payload: ReviewFixRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startExportJob(payload: ExportJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startIllustrationBatchJob(payload: IllustrationBatchRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startOptimizeAssetsJob(payload: OptimizeAssetsRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startAnalyzeBookJob(payload: AnalyzeBookRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startActionJob(payload: InitBookRequest | ExtractChaptersRequest | BuildShelfWebsiteRequest | BuildWebpageDistRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startBuildShelfWebsiteJob(payload: BuildShelfWebsiteRequest = { action: "build_shelf_website" }): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startBuildWebpageDistJob(payload: BuildWebpageDistRequest = { action: "build_webpage_dist" }): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function jobEventsUrl(jobId: string): string {
  return `/api/jobs/${encodeURIComponent(jobId)}/events`;
}

export function parseSseJobPayload(raw: string): JobDetail {
  return JSON.parse(raw) as JobDetail;
}

export function formatProgress(job?: JobDetail | null): string {
  if (!job || job.progress.done == null || job.progress.total == null) {
    return "kein Fortschritt";
  }
  return `${job.progress.done}/${job.progress.total}`;
}

export function isConflictError(error: unknown): boolean {
  return error instanceof Error && error.message.startsWith("409");
}

function bookUrl(bookId: string, path: string, style?: string): string {
  const params = style ? `?style=${encodeURIComponent(style)}` : "";
  return `/api/books/${encodeURIComponent(bookId)}/${path}${params}`;
}

export function getEditionStages(bookId: string, style?: string): Promise<EditionStagesResponse> {
  return requestJson<EditionStagesResponse>(bookUrl(bookId, "edition/stages", style));
}

export function estimateEditionStep(bookId: string, payload: EditionEstimateRequest): Promise<EditionEstimateResponse> {
  return requestJson<EditionEstimateResponse>(bookUrl(bookId, "edition/estimate"), {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startEnrichJob(payload: EnrichJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function startEnrichContextJob(payload: EnrichContextJobRequest): Promise<JobStartResponse> {
  return requestJson<JobStartResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function getContextOverview(bookId: string, style: string): Promise<ContextOverviewResponse> {
  return requestJson<ContextOverviewResponse>(bookUrl(bookId, "edition/context", style));
}

export function getContextAll(bookId: string, style: string): Promise<ContextAllResponse> {
  return requestJson<ContextAllResponse>(bookUrl(bookId, "edition/context-all", style));
}

export function getContextPage(bookId: string, chapter: string, style: string): Promise<ContextPageResponse> {
  return requestJson<ContextPageResponse>(bookUrl(bookId, `edition/context/${encodeURIComponent(chapter)}`, style));
}

export function saveContextPage(
  bookId: string,
  chapter: string,
  style: string,
  payload: { revision: string; paragraphs?: string[]; status?: "proposed" | "approved" | "rejected" }
): Promise<ContextPageResponse> {
  return requestJson<ContextPageResponse>(bookUrl(bookId, `edition/context/${encodeURIComponent(chapter)}`, style), {
    method: "PUT",
    body: JSON.stringify(payload)
  });
}

export function getMottos(bookId: string): Promise<MottosResponse> {
  return requestJson<MottosResponse>(bookUrl(bookId, "edition/mottos"));
}

export function saveMottos(bookId: string, payload: { revision: string; entries: MottoEntry[] }): Promise<MottosResponse> {
  return requestJson<MottosResponse>(bookUrl(bookId, "edition/mottos"), {
    method: "PUT",
    body: JSON.stringify(payload)
  });
}

export function getBibleCharacters(bookId: string): Promise<BibleCharactersResponse> {
  return requestJson<BibleCharactersResponse>(bookUrl(bookId, "bible/characters"));
}

export function saveBibleCharacters(
  bookId: string,
  payload: {
    revision: string;
    statuses?: Record<string, string>;
    approve_rest?: boolean;
    edits?: Record<string, { main?: boolean; cast_text?: string }>;
  }
): Promise<BibleCharactersResponse> {
  return requestJson<BibleCharactersResponse>(bookUrl(bookId, "bible/characters"), {
    method: "PUT",
    body: JSON.stringify(payload)
  });
}

export function getNamesPlan(bookId: string): Promise<NamesPlanResponse> {
  return requestJson<NamesPlanResponse>(bookUrl(bookId, "edition/names-plan"));
}

export function applyNamesPlan(bookId: string, planHash: string): Promise<{ applied: number }> {
  return requestJson<{ applied: number }>(bookUrl(bookId, "edition/names-apply"), {
    method: "POST",
    body: JSON.stringify({ plan_hash: planHash })
  });
}

export function getNotesOverview(bookId: string, style: string): Promise<NotesOverviewResponse> {
  return requestJson<NotesOverviewResponse>(bookUrl(bookId, "edition/notes", style));
}

export function getNotesAll(bookId: string, style: string): Promise<NotesAllResponse> {
  return requestJson<NotesAllResponse>(bookUrl(bookId, "edition/notes-all", style));
}

export function getNotesChapter(bookId: string, chapter: string, style: string): Promise<NotesChapterResponse> {
  return requestJson<NotesChapterResponse>(bookUrl(bookId, `edition/notes/${encodeURIComponent(chapter)}`, style));
}

export function saveNotesChapter(
  bookId: string,
  chapter: string,
  style: string,
  payload: { revision: string; changes?: NoteChange[]; approve_rest?: boolean }
): Promise<NotesChapterResponse> {
  return requestJson<NotesChapterResponse>(bookUrl(bookId, `edition/notes/${encodeURIComponent(chapter)}`, style), {
    method: "PUT",
    body: JSON.stringify(payload)
  });
}
