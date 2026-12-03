import type {
  ActionPlanResponse,
  AnalyzeBookRequest,
  BookStylesResponse,
  BookNamesResponse,
  BookSettingsSaveRequest,
  BookSettingsSaveResponse,
  IllustrationSettingSaveResponse,
  BooksResponse,
  BuildShelfWebsiteRequest,
  BuildWebpageDistRequest,
  ChaptersResponse,
  EditionModules,
  EditionSettings,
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
  MarketingJobRequest,
  XClipJobRequest,
  HiggsfieldModelsResponse,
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
  settings: { profile: string | null; modules: EditionModules }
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

export function getHiggsfieldModels(): Promise<HiggsfieldModelsResponse> {
  return requestJson<HiggsfieldModelsResponse>("/api/higgsfield-models");
}

export function getOllamaModels(): Promise<ModelsResponse> {
  return requestJson<ModelsResponse>("/api/ollama-models");
}

export function getJobs(limit = 20): Promise<JobsResponse> {
  return requestJson<JobsResponse>(`/api/jobs?limit=${limit}`);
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
