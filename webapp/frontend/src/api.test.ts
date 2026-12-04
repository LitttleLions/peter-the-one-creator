import { afterEach, describe, expect, it, vi } from "vitest";
import { getLiveModels, applyNamesPlan, estimateEditionStep, getContextPage, getMottos, saveContextPage, saveMottos, startEnrichContextJob, formatProgress, getEditionStages, getNotesChapter, isConflictError, saveBibleCharacters, saveNotesChapter, startEnrichJob, getBookEdition, getBookNames, getBookWebsite, getLog, getLogs, getWebsiteBooks, jobEventsUrl, parseSseJobPayload, planAction, saveBookEdition, saveBookSettings, saveBookWebsite, startAnalyzeBookJob, startBuildShelfWebsiteJob, startBuildWebpageDistJob, startExportJob, startReviewJob, startTranslateBatchJob } from "./api";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("api helpers", () => {
  it("builds encoded event urls", () => {
    expect(jobEventsUrl("job 1/review")).toBe("/api/jobs/job%201%2Freview/events");
  });

  it("formats progress when available", () => {
    expect(formatProgress({
      job_id: "x",
      status: "running",
      running: true,
      progress: { done: 2, total: 5 }
    })).toBe("2/5");
  });

  it("parses sse job payload", () => {
    const job = parseSseJobPayload('{"job_id":"abc","status":"completed","running":false,"progress":{"done":1,"total":1}}');
    expect(job.job_id).toBe("abc");
    expect(job.progress.done).toBe(1);
  });

  it("starts translate batch jobs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        job: { job_id: "job-1", status: "running", running: true, progress: { done: null, total: null } },
        command: ["tools/translate_batch.py"]
      })
    } as Response);

    const result = await startTranslateBatchJob({
      action: "translate_batch",
      book_id: "pharao",
      style: "stil-02-poetisch",
      provider: "openrouter",
      scope: "Aktuelles Kapitel",
      chapter: "002",
      model: "anthropic/claude-sonnet-4.6",
      auto_status: true,
      assemble_after: true
    });

    expect(result.job.job_id).toBe("job-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"chapter":"002"')
    }));
  });

  it("starts single scene translation jobs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        job: { job_id: "scene-1", status: "running", running: true, progress: { done: null, total: null } },
        command: ["tools/translate_chapter.py", "--scene", "01"]
      })
    } as Response);

    const result = await startTranslateBatchJob({
      action: "translate_chapter",
      book_id: "pharao",
      style: "stil-02-poetisch",
      provider: "openrouter",
      scope: "Einzelne Szene",
      chapter: "002",
      scene: "01",
      model: "anthropic/claude-sonnet-4.6"
    });

    expect(result.job.job_id).toBe("scene-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"scene":"01"')
    }));
  });

  it("plans translate dry-runs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        action: "translate_batch",
        command: ["tools/translate_batch.py", "--dry-run"],
        command_text: "tools/translate_batch.py --dry-run",
        cwd: "."
      })
    } as Response);

    const result = await planAction({
      action: "translate_batch",
      book_id: "pharao",
      style: "stil-02-poetisch",
      provider: "openrouter",
      scope: "Aktuelles Kapitel",
      chapter: "002",
      dry_run: true
    });

    expect(result.command_text).toContain("--dry-run");
    expect(fetchMock).toHaveBeenCalledWith("/api/actions/plan", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"dry_run":true')
    }));
  });

  it("starts review jobs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        job: { job_id: "review-1", status: "running", running: true, progress: { done: null, total: null } },
        command: ["tools/review_manuscript.py"]
      })
    } as Response);

    const result = await startReviewJob({
      action: "review",
      book_id: "pharao",
      style: "stil-02-poetisch",
      scope: "Aktuelles Kapitel",
      chapter: "002",
      llm: "ollama",
      llm_scope: "flagged",
      ollama_model: "gemma4:latest"
    });

    expect(result.job.job_id).toBe("review-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"action":"review"')
    }));
  });

  it("starts export jobs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        job: { job_id: "export-1", status: "running", running: true, progress: { done: null, total: null } },
        command: ["tools/export_manuscript.py"]
      })
    } as Response);

    const result = await startExportJob({
      action: "export",
      book_id: "pharao",
      style: "stil-02-poetisch",
      scope: "chapter",
      chapter: "002",
      export_format: "pdf",
      allow_partial: true
    });

    expect(result.job.job_id).toBe("export-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"export_format":"pdf"')
    }));
  });

  it("loads book names", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        book_id: "pharao",
        names: [{ source: "Rameses", target: "Ramses", aliases: "", type: "person", status: "approved", note: "" }]
      })
    } as Response);

    const result = await getBookNames("pharao");

    expect(result.names[0].target).toBe("Ramses");
    expect(fetchMock).toHaveBeenCalledWith("/api/books/pharao/names", expect.objectContaining({
      headers: { "Content-Type": "application/json" }
    }));
  });

  it("saves book settings", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        book_id: "pharao",
        saved: true,
        summary: {
          id: "pharao",
          title: "Der Pharao",
          style_mode: "stil-02-poetisch",
          chapters: 1,
          missing_scenes: 0
        },
        book: {}
      })
    } as Response);

    const result = await saveBookSettings("pharao", {
      active_style: "stil-02-poetisch",
      translate_provider: "openrouter",
      translate_model: "deepseek/deepseek-v4-pro",
      chunk_char_limit: 12000
    });

    expect(result.saved).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/pharao/settings", expect.objectContaining({
      method: "PUT",
      body: expect.stringContaining('"active_style":"stil-02-poetisch"')
    }));
  });

  it("saves illustration setting", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        book_id: "aelita",
        saved: true,
        illustration_setting: "Mars, painterly literary illustration.",
        summary: {
          id: "aelita",
          title: "Aëlita",
          style_mode: "stil-03-branderson",
          illustration_setting: "Mars, painterly literary illustration.",
          chapters: 1,
          missing_scenes: 0
        }
      })
    } as Response);

    const { saveIllustrationSetting } = await import("./api");
    const result = await saveIllustrationSetting("aelita", "Mars, painterly literary illustration.");

    expect(result.saved).toBe(true);
    expect(result.illustration_setting).toContain("Mars");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/aelita/illustration-setting",
      expect.objectContaining({
        method: "PUT",
        body: expect.stringContaining('"illustration_setting":"Mars, painterly literary illustration."')
      })
    );
  });

  it("loads and saves website settings", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          book_id: "pharao",
          enabled: true,
          amazon_url: "",
          sort_order: 30
        })
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          book_id: "pharao",
          enabled: true,
          amazon_url: "https://www.amazon.de/dp/x",
          sort_order: 30,
          saved: true
        })
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          books: [{ id: "pharao", enabled: true, amazon_url: "https://www.amazon.de/dp/x", has_amazon: true, sort_order: 30, has_cover: true }],
          enabled_count: 1
        })
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          job: { job_id: "job-shelf", status: "running", running: true, progress: { done: null, total: null } },
          command: ["tools/build_shelf_website.py"],
          command_text: "tools/build_shelf_website.py"
        })
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          job: { job_id: "job-dist", status: "running", running: true, progress: { done: null, total: null } },
          command: ["tools/build_webpage_dist.py"],
          command_text: "tools/build_webpage_dist.py"
        })
      } as Response);

    const website = await getBookWebsite("pharao");
    const saved = await saveBookWebsite("pharao", {
      enabled: true,
      amazon_url: "https://www.amazon.de/dp/x",
      sort_order: 30
    });
    const listed = await getWebsiteBooks(true);
    const job = await startBuildShelfWebsiteJob();
    const distJob = await startBuildWebpageDistJob();

    expect(website.enabled).toBe(true);
    expect(saved.amazon_url).toContain("amazon");
    expect(listed.enabled_count).toBe(1);
    expect(job.job.job_id).toBe("job-shelf");
    expect(distJob.job.job_id).toBe("job-dist");
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/books/pharao/website", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/books/pharao/website", expect.objectContaining({ method: "PUT" }));
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/api/website/books?enabled_only=true", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(4, "/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining("build_shelf_website")
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(5, "/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining("build_webpage_dist")
    }));
  });

  it("loads logs and log details", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          logs: [{ id: "abc", path: "var/dashboard-jobs/job.log", name: "job.log", source: "dashboard-job", size: 20, modified_at: "2026-06-24T08:00:00" }]
        })
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          log: { id: "abc", path: "var/dashboard-jobs/job.log", name: "job.log", source: "dashboard-job", size: 20, modified_at: "2026-06-24T08:00:00" },
          content: "line",
          truncated: false
        })
      } as Response);

    const logs = await getLogs("pharao", 10);
    const detail = await getLog("abc", 5);

    expect(logs.logs[0].name).toBe("job.log");
    expect(detail.content).toBe("line");
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/logs?limit=10&book_id=pharao", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/logs/abc?lines=5", expect.any(Object));
  });
  it("starts book analysis jobs through the backend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({ job: { job_id: "an-1", status: "running", running: true, progress: { done: null, total: null } } })
    } as Response);
    const result = await startAnalyzeBookJob({
      action: "analyze_book",
      book_id: "aelita",
      style: "stil-03-branderson",
      provider: "none"
    });
    expect(result.job.job_id).toBe("an-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"action":"analyze_book"')
    }));
  });
  it("reads and writes the edition block per book", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({ book_id: "aelita", profile: null, modules: { footnotes: { enabled: true } }, profiles: {} })
    } as Response);
    const got = await getBookEdition("aelita");
    expect(got.modules.footnotes.enabled).toBe(true);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/books/aelita/edition", expect.any(Object));
    await saveBookEdition("aelita", { revision: "abc", profile: "klassiker-standard", modules: { cast_list: { enabled: true } } });
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/books/aelita/edition", expect.objectContaining({
      method: "PUT",
      body: expect.stringContaining('"revision":"abc"')
    }));
  });
});

describe("edition wizard api", () => {
  function mockOk(body: unknown) {
    return vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, json: async () => body } as Response);
  }

  it("liest Stufen mit kodiertem Stil", async () => {
    const fetchMock = mockOk({ book_id: "aelita", style: "stil 03", busy: null, stages: [] });
    await getEditionStages("aelita", "stil 03");
    expect(fetchMock).toHaveBeenCalledWith("/api/books/aelita/edition/stages?style=stil%2003", expect.any(Object));
  });

  it("schaetzt Kosten per POST", async () => {
    const fetchMock = mockOk({ paid: false });
    await estimateEditionStep("aelita", { step: "footnotes", style: "s", provider: "openrouter" });
    expect(fetchMock).toHaveBeenCalledWith("/api/books/aelita/edition/estimate", expect.objectContaining({
      method: "POST",
      body: expect.stringContaining('"step":"footnotes"')
    }));
  });

  it("liest die Live-Modellliste, mit Refresh nur auf Wunsch", async () => {
    const fetchMock = mockOk({ models: [], fetched_at: 1, source: "live", error: null });
    await getLiveModels();
    await getLiveModels(true);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/models/live", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/models/live?refresh=true", expect.any(Object));
  });

  it("startet Enrich-Jobs mit Kostenfreigabe", async () => {
    const fetchMock = mockOk({ job: { job_id: "j" }, command: [] });
    await startEnrichJob({ action: "enrich", book_id: "aelita", style: "s", provider: "openrouter", allow_paid_llm: true });
    expect(fetchMock).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({
      body: expect.stringContaining('"allow_paid_llm":true')
    }));
  });

  it("speichert Figuren und Noten mit Revision", async () => {
    const fetchMock = mockOk({});
    await saveBibleCharacters("aelita", { revision: "r1", statuses: { a: "approved" } });
    await getNotesChapter("aelita", "001", "s");
    await saveNotesChapter("aelita", "001", "s", { revision: "r2", changes: [{ id: "fn_001_01", status: "approved" }] });
    await applyNamesPlan("aelita", "h1");
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/books/aelita/bible/characters", expect.objectContaining({
      method: "PUT", body: expect.stringContaining('"revision":"r1"')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/books/aelita/edition/notes/001?style=s", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/api/books/aelita/edition/notes/001?style=s", expect.objectContaining({
      method: "PUT", body: expect.stringContaining('"revision":"r2"')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(4, "/api/books/aelita/edition/names-apply", expect.objectContaining({
      body: '{"plan_hash":"h1"}'
    }));
  });

  it("spricht Kontextseiten, Zitate und Hauptfiguren-Edits an", async () => {
    const fetchMock = mockOk({});
    await getContextPage("aelita", "003", "s");
    await saveContextPage("aelita", "003", "s", { revision: "r1", paragraphs: ["a", "b", "c"], status: "approved" });
    await getMottos("aelita");
    await saveMottos("aelita", { revision: "r2", entries: [] });
    await startEnrichContextJob({ action: "enrich_context", book_id: "aelita", style: "s", scope: "chapter", chapter: "003", allow_paid_llm: true });
    await saveBibleCharacters("aelita", { revision: "r3", edits: { aelita: { main: true, cast_text: "Titelfigur." } } });
    await startEnrichContextJob({ action: "enrich_context", book_id: "aelita", style: "s", mottos: true, allow_paid_llm: true });
    await estimateEditionStep("aelita", { step: "mottos", style: "s", provider: "openrouter" });
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/books/aelita/edition/context/003?style=s", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/books/aelita/edition/context/003?style=s", expect.objectContaining({
      method: "PUT", body: expect.stringContaining('"status":"approved"')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/api/books/aelita/edition/mottos", expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(4, "/api/books/aelita/edition/mottos", expect.objectContaining({ method: "PUT" }));
    expect(fetchMock).toHaveBeenNthCalledWith(5, "/api/jobs", expect.objectContaining({
      method: "POST", body: expect.stringContaining('"action":"enrich_context"')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(6, "/api/books/aelita/bible/characters", expect.objectContaining({
      body: expect.stringContaining('"cast_text":"Titelfigur."')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(7, "/api/jobs", expect.objectContaining({
      body: expect.stringContaining('"mottos":true')
    }));
    expect(fetchMock).toHaveBeenNthCalledWith(8, "/api/books/aelita/edition/estimate", expect.objectContaining({
      body: expect.stringContaining('"step":"mottos"')
    }));
  });

  it("erkennt Konflikte an der Statuszahl", () => {
    expect(isConflictError(new Error("409 Conflict: {}"))).toBe(true);
    expect(isConflictError(new Error("400 Bad Request"))).toBe(false);
    expect(isConflictError("409")).toBe(false);
  });
});
