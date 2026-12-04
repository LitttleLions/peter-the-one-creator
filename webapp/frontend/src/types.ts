export type MarketingPostRow = {
  id: string;
  label: string;
  platform: string;
  offset_label: string;
  status: string;
  text_status: string;
  publish_status: string;
  weighted_chars: number;
  chars_limit: number;
  reasons: string[];
  media_count: number;
};

export type MarketingMissingItem = {
  item: string;
  status: string;
  affects: string[];
  resolution: string;
};

export type MarketingContext = {
  book_id: string;
  style: string;
  campaign_start: string | null;
  timezone: string;
  relative_dates_only: boolean;
  amazon: { url: string; url_status: string; syntax: string; source: string; assignment: string };
  youtube: { url: string; url_status: string; public: boolean };
  songs_count: number;
  posts: MarketingPostRow[];
  missing: MarketingMissingItem[];
  validation_ok: boolean;
  open_posts: string[];
  media: { path: string; kind: string; exists: boolean; used_by: string[] }[];
  settings: {
    enabled?: boolean;
    has_block?: boolean;
    campaign_start?: string;
    export_dir?: string;
    export_files?: string[];
    generated_texts?: { path?: string; exists?: boolean; generator?: string };
    overrides?: string[];
  };
};

export type MarketingJobRequest = {
  action: "marketing_export";
  book_id: string;
  style?: string;
  provider?: string;
  regenerate?: boolean;
  no_texts?: boolean;
  dry_run?: boolean;
};

export type BookSummary = {
  id: string;
  title: string;
  author?: string;
  source_lang?: string;
  target_lang?: string;
  style_mode: string;
  source_path?: string;
  ruleset_apply?: boolean;
  ai_provider?: string;
  ai_model?: string;
  chunk_char_limit?: number;
  higgsfield_model?: string;
  higgsfield_quality?: string;
  higgsfield_aspect_ratio?: string;
  illustration_setting?: string;
  chapters: number;
  missing_scenes: number;
  book_root?: string;
};

export type WorkspaceSettings = {
  active_style: string;
  translate_provider: string;
  translate_model: string;
  translate_ollama_model: string;
  chunk_char_limit: number;
  review_llm: string;
  review_llm_scope: string;
  review_model: string;
  review_ollama_model: string;
  export_format: string;
};

export type ChapterRow = {
  Kapitel: string;
  Label?: string;
  Status?: string;
  "Titel RU"?: string;
  RU: number;
  DE: number;
  Fehlt: number;
  "Naechste Szene"?: string;
  Assemblies?: number;
};

export type JobProgress = {
  done: number | null;
  total: number | null;
};

export type JobDetail = {
  job_id: string;
  status: string;
  running: boolean;
  book_id?: string;
  style?: string;
  provider?: string;
  kind?: string;
  started_at?: string;
  updated_at?: string;
  completed_at?: string;
  log_path?: string;
  log_tail?: string;
  progress: JobProgress;
};

export type StyleOption = {
  id: string;
  label: string;
};

export type ModelOption = {
  id: string;
  name?: string;
  provider?: string;
  description?: string;
};

export type NameRow = {
  source: string;
  target: string;
  aliases: string;
  type: string;
  status: string;
  note: string;
  visual: string;
  character_id: string;
};

export type LogItem = {
  id: string;
  path: string;
  name: string;
  source: string;
  size: number;
  modified_at: string;
};

export type TranslateBatchRequest = {
  action: "translate_batch" | "translate_chapter";
  book_id: string;
  style: string;
  provider: string;
  scope: string;
  chapter?: string;
  start_chapter?: string;
  end_chapter?: string;
  scene?: string;
  model?: string;
  ollama_model?: string;
  chunk_char_limit?: number;
  overwrite?: boolean;
  auto_status?: boolean;
  assemble_after?: boolean;
  dry_run?: boolean;
};

export type InitBookRequest = {
  action: "init_book";
  source: string;
  title: string;
  author?: string;
  style: string;
  source_lang: string;
  target_lang: string;
  ruleset_apply?: boolean;
};

export type ExtractChaptersRequest = {
  action: "extract_chapters";
  book_id: string;
};

export type BuildShelfWebsiteRequest = {
  action: "build_shelf_website";
};

export type BuildWebpageDistRequest = {
  action: "build_webpage_dist";
};

export type WebsiteSettings = {
  book_id: string;
  enabled: boolean;
  amazon_url: string;
  sort_order: number | null;
  export_path?: string;
  exists?: boolean;
  saved?: boolean;
};

export type WebsiteBookRow = {
  id: string;
  title?: string;
  author?: string;
  enabled: boolean;
  amazon_url: string;
  has_amazon: boolean;
  sort_order: number | null;
  has_cover: boolean;
  cover_path?: string | null;
  export_path?: string;
};

export type WebsiteBooksResponse = {
  books: WebsiteBookRow[];
  enabled_count: number;
};

export type ActionPlanResponse = {
  action: string;
  command: string[];
  command_text: string;
  cwd: string;
};

export type ReviewJobRequest = {
  action: "review";
  book_id: string;
  style: string;
  scope: string;
  chapter?: string;
  start_chapter?: string;
  end_chapter?: string;
  llm: string;
  llm_scope: string;
  model?: string;
  ollama_model?: string;
  fail_on_errors?: boolean;
};

export type ReviewFixRequest = {
  action: "review_fixes";
  book_id: string;
  style: string;
  fix_action: "plan" | "stage" | "promote";
};

export type ExportJobRequest = {
  action: "export";
  book_id: string;
  style: string;
  scope: string;
  chapter?: string;
  export_format: string;
  allow_partial?: boolean;
  allow_review_errors?: boolean;
  trim_size?: string;
  layout_profile?: string;
  illustration_mode?: string;
  paper?: string;
  chapter_start?: string;
};

export type ExportContext = {
  output_root: string;
  cover_status: string;
  illustrations_status: string;
  front_enabled: string[];
  chapter_metrics: {
    scope: string;
    chapter: string;
    chapters: number;
    source_label: string;
    source_scenes: number;
    de_scenes: number;
    missing: number;
    missing_scenes: string[];
  };
  missing_chapters: string[];
  selected_chapters: string[];
  illustration_counts: {
    chapter: number;
    scene: number;
    total: number;
  };
};

export type ExportInfoResponse = {
  book_id: string;
  style: string;
  scope: string;
  chapter: string;
  context: ExportContext;
  latest_files: ReviewFileInfo[];
};

export type IllustrationBatchRequest = {
  action: "illustration_batch";
  book_id: string;
  style: string;
  kind: "scene" | "chapter" | "both";
  scope: "chapter" | "range";
  chapter?: string;
  start_chapter?: string;
  end_chapter?: string;
  backend?: "cli" | "api" | "auto";
  model?: string;
  moodboard?: string;
  aspect_ratio?: string;
  quality?: string;
  render_quality?: string;
  missing?: boolean;
  overwrite?: boolean;
  dry_run?: boolean;
  no_reference?: boolean;
  allow_paid_generation?: boolean;
};

export type OptimizeAssetsRequest = {
  action: "optimize_assets";
  book_id: string;
  scope?: "all" | "cover" | "chapter" | "scene";
  dry_run?: boolean;
  skip_existing?: boolean;
  include_test?: boolean;
};

export type XClipJobRequest = {
  action: "render_x_clip";
  book_id: string;
  song?: string;
  clip_start?: number;
  clip_duration?: number;
  clip_size?: 720 | 1080;
  clip_overwrite?: boolean;
  dry_run?: boolean;
};

export type BooksResponse = {
  books: BookSummary[];
};

export type ChaptersResponse = {
  book_id: string;
  style: string;
  chapters: ChapterRow[];
};

export type JobsResponse = {
  jobs: JobDetail[];
};

export type JobResponse = {
  job: JobDetail;
};

export type BookStylesResponse = {
  book_id: string;
  default_style: string;
  styles: StyleOption[];
};

export type BookNamesResponse = {
  book_id: string;
  names: NameRow[];
  saved?: boolean;
};

export type BookSettingsSaveRequest = {
  active_style: string;
  translate_provider: string;
  translate_model?: string;
  chunk_char_limit?: number;
};

export type BookSettingsSaveResponse = {
  book_id: string;
  saved: boolean;
  summary: BookSummary;
  book: Record<string, unknown>;
};

export type IllustrationSettingSaveRequest = {
  illustration_setting: string;
};

export type IllustrationSettingSaveResponse = {
  book_id: string;
  saved: boolean;
  illustration_setting: string;
  summary: BookSummary;
};

/** Pro-Buch-Schalter: grosse, regenerierbare Medien aus Git halten. */
export type GitignoreSettings = {
  book_id?: string;
  saved?: boolean;
  large_assets: boolean;
  extra_patterns: string[];
  disabled_patterns: string[];
  patterns: string[];
  gitignore_path: string;
  state: string;
};

export type GitignoreSettingsSaveRequest = {
  large_assets: boolean;
};

export type ReviewFileInfo = {
  path: string;
  name: string;
  size: number;
  modified_at: string;
};

export type StyleTestArtifact = {
  path?: ReviewFileInfo | null;
  content: string;
};

export type StyleTestStyleResult = {
  id: string;
  label: string;
  scene: StyleTestArtifact;
  prompt: StyleTestArtifact;
  has_output: boolean;
};

export type StyleTestResponse = {
  book_id: string;
  chapter: string;
  source_lang: string;
  scenes: string[];
  selected_scene?: string | null;
  source?: StyleTestArtifact | null;
  styles: StyleTestStyleResult[];
};

export type ReviewReport = {
  chapter: string;
  markdown?: ReviewFileInfo | null;
  json?: ReviewFileInfo | null;
  content: string;
  data?: Record<string, unknown> | null;
};

export type ReviewFixArtifact = {
  file?: ReviewFileInfo | null;
  content: string;
  data?: Record<string, unknown> | null;
};

export type ReviewArtifactsResponse = {
  book_id: string;
  style: string;
  exists: boolean;
  review_root: string;
  summary?: Record<string, unknown> | null;
  summary_markdown: string;
  summary_file?: ReviewFileInfo | null;
  summary_json_file?: ReviewFileInfo | null;
  reports: ReviewReport[];
  fixes: {
    manifest: ReviewFixArtifact;
    plan: ReviewFixArtifact;
    manual_review: ReviewFixArtifact;
    promotion_report: ReviewFixArtifact;
  };
};

export type ModelsResponse = {
  models: ModelOption[];
};

export type HiggsfieldModelOption = {
  id: string;
  label: string;
  size_param?: string;
  size_options?: string[];
  default_size?: string;
  render_quality_param?: string;
  render_quality_options?: string[];
  default_render_quality?: string;
};

export type HiggsfieldModelsResponse = {
  default: string;
  models: HiggsfieldModelOption[];
};

export type OllamaModelsResponse = {
  models: ModelOption[];
};

export type SetupSource = {
  path: string;
  name: string;
  title: string;
  author: string;
};

export type SetupResponse = {
  unregistered_sources: SetupSource[];
  styles: StyleOption[];
  metadata_prompt: string;
  books: BookSummary[];
};

export type LogsResponse = {
  logs: LogItem[];
};

export type LogDetailResponse = {
  log: LogItem;
  content: string;
  truncated: boolean;
};

export type JobStartResponse = JobResponse & {
  command: string[];
};

export type EditionModuleConfig = {
  enabled: boolean;
  intensity?: "light" | "medium" | "dense";
  print_mode?: "chapter_end";
  glossary?: boolean;
};

export type EditionModules = Record<string, EditionModuleConfig>;

export type EditionSettings = {
  book_id: string;
  revision: string;
  profile: string | null;
  modules: EditionModules;
  profiles: Record<string, EditionModules>;
  saved?: boolean;
};

export type AnalyzeBookRequest = {
  action: "analyze_book";
  allow_paid_llm?: boolean;
  book_id: string;
  style: string;
  provider: "none" | "openrouter";
  scope?: "book" | "chapter" | "range";
  chapter?: string;
  start_chapter?: string;
  end_chapter?: string;
  overwrite?: boolean;
  dry_run?: boolean;
  model?: string;
};

export type StageState = "done" | "todo" | "blocked" | "stale" | "skipped";

export type EditionStage = {
  id: "profile" | "analysis" | "characters" | "names" | "footnotes" | "notes_review" | "context" | "mottos" | "export";
  number: number;
  title: string;
  state: StageState;
  summary: string;
  warnings?: string[];
  stale_chapters?: string[];
  proposed?: number;
  approved?: number;
  rejected?: number;
  pending?: number;
  approved_notes?: number;
  approved_characters?: number;
};

export type EditionStagesResponse = {
  book_id: string;
  style: string;
  busy: { job_id: string; kind: string } | null;
  stages: EditionStage[];
};

export type EditionEstimateRequest = {
  step: "analyze" | "footnotes" | "context" | "mottos";
  style: string;
  provider: "none" | "openrouter";
  model?: string;
  intensity?: "light" | "medium" | "dense";
  scope?: "book" | "chapter" | "range";
  chapter?: string;
  start_chapter?: string;
  end_chapter?: string;
  overwrite?: boolean;
};

export type EditionEstimate = {
  model: string | null;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  usd: number | null;
  usd_max: number | null;
  price_known: boolean;
};

export type EditionEstimateResponse = {
  book_id: string;
  step: string;
  style: string;
  provider: string;
  chapters: number;
  counts: Record<string, number>;
  stale: string[];
  paid: boolean;
  estimate: EditionEstimate | null;
  text: string;
};

export type EnrichJobRequest = {
  action: "enrich";
  book_id: string;
  style: string;
  provider: "none" | "openrouter";
  intensity?: "light" | "medium" | "dense";
  scope?: "book" | "chapter" | "range";
  chapter?: string;
  overwrite?: boolean;
  allow_paid_llm?: boolean;
  model?: string;
};

export type EnrichContextJobRequest = {
  action: "enrich_context";
  book_id: string;
  style: string;
  scope?: "book" | "chapter" | "range";
  chapter?: string;
  mottos?: boolean;
  overwrite?: boolean;
  allow_paid_llm?: boolean;
  model?: string;
};

export type LiveModel = {
  id: string;
  name: string;
  provider: string;
  created: string | null;
  freshness: "current" | "unknown";
  description: string;
  context_length: number;
  max_completion_tokens: number | null;
  price_in_usd_per_mtok: number;
  price_out_usd_per_mtok: number;
};

export type LiveModelsResponse = {
  models: LiveModel[];
  fetched_at: number;
  source: "live" | "cache" | "stale-cache";
  error: string | null;
};

export type ModelTopic = "analyze" | "footnotes" | "context";

export type ModelSelection = {
  shortlist: string[];
  defaults: Record<ModelTopic, string>;
  book: Partial<Record<ModelTopic, string>>;
  effective: Record<ModelTopic, string>;
  builtin: Record<ModelTopic, string>;
  max_shortlist: number;
};

export type ModelSelectionUpdate = {
  shortlist?: string[];
  defaults?: Partial<Record<ModelTopic, string>>;
  book_id?: string;
  book?: Partial<Record<ModelTopic, string>>;
};

export type ContextStatus = "proposed" | "approved" | "rejected";

export type ContextOverviewRow = {
  chapter: string;
  has_file: boolean;
  status?: ContextStatus;
  source?: string;
  chars?: number;
  valid?: boolean;
  stale?: boolean;
  similar?: string[];
  problem?: string;
};

export type ContextOverviewResponse = {
  book_id: string;
  style: string;
  chapters: ContextOverviewRow[];
};

export type ContextPageResponse = {
  book_id: string;
  chapter: string;
  style: string;
  revision: string;
  status: ContextStatus;
  source: string;
  model: string | null;
  edited: boolean;
  stale: boolean;
  labels: string[];
  paragraphs: string[];
  chars: number;
  min_chars: number;
  max_chars: number;
  errors: string[];
  warnings: string[];
  similar?: string[];
  chapter_start: string;
};

export type ContextAllResponse = {
  book_id: string;
  style: string;
  pages: ContextPageResponse[];
};

export type MottoEntry = {
  chapter: string;
  text: string;
  source: string;
  year?: number | string;
  public_domain?: string;
  // Zeittypische KI-Vorschläge: kind "typical", erst nach Freigabe gedruckt.
  kind?: "typical";
  status?: "proposed" | "approved" | "rejected";
  edited?: boolean;
  model?: string;
};

export type MottosResponse = {
  book_id: string;
  revision: string;
  entries: MottoEntry[];
  valid_chapters: string[];
  pending_chapters?: string[];
  warnings: string[];
  max_chars: number;
  max_source?: number;
  typical_label?: string;
};

export type BibleCharacter = {
  id: string;
  name: string;
  aliases: string[];
  first_chapter: string;
  role_at_intro: string;
  appearance: string;
  main: boolean;
  cast_text: string;
  status: "proposed" | "approved" | "rejected";
  warnings: string[];
};

export type BibleCharactersResponse = {
  book_id: string;
  revision: string;
  counts: Record<"proposed" | "approved" | "rejected", number>;
  characters: BibleCharacter[];
};

export type NamesPlanResponse = {
  book_id: string;
  plan_hash: string;
  actions: { kind: string; id: string; name: string; detail: string }[];
};

export type NotesOverviewRow = {
  chapter: string;
  has_file: boolean;
  source?: string;
  stale?: boolean;
  proposed?: number;
  approved?: number;
  rejected?: number;
  problem?: string;
};

export type NotesOverviewResponse = {
  book_id: string;
  style: string;
  chapters: NotesOverviewRow[];
};

export type FootnoteType = "foreign" | "archaic" | "history" | "culture" | "unit";

export type FootnoteNote = {
  id: string;
  scene: number;
  paragraph: number;
  phrase: string;
  note: string;
  type: FootnoteType;
  status: "proposed" | "approved" | "rejected";
  edited?: boolean;
  context: string;
};

export type NotesChapterResponse = {
  book_id: string;
  chapter: string;
  style: string;
  revision: string;
  source: string;
  stale: boolean;
  words: number;
  warnings: string[];
  counts: Record<"proposed" | "approved" | "rejected", number>;
  footnotes: FootnoteNote[];
};

export type NotesAllResponse = {
  book_id: string;
  style: string;
  chapters: { chapter: string; revision: string; stale: boolean }[];
  notes: (FootnoteNote & { chapter: string })[];
};

export type NoteChange = {
  id: string;
  status?: "proposed" | "approved" | "rejected";
  note?: string;
  type?: FootnoteType;
};
