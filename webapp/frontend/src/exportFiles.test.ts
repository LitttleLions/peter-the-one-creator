import { describe, expect, it } from "vitest";
import { matchesScopeFilter, parseExportPath } from "./exportFiles";

describe("parseExportPath", () => {
  it("liest Umfang, Format und Dateiname aus dem Buchpfad", () => {
    const info = parseExportPath("books/anna/exports/stil-02/book/epub/book-anna-20260609.epub");
    expect(info).toEqual({ name: "book-anna-20260609.epub", scope: "book", format: "epub" });
  });

  it("erkennt Kapitel und Windows-Trenner", () => {
    const info = parseExportPath("books\\anna\\exports\\stil-02\\chapter\\docx\\001.docx");
    expect(info).toEqual({ name: "001.docx", scope: "chapter", format: "docx" });
  });

  it("stuft das alte Layout ohne Umfang als other ein", () => {
    expect(parseExportPath("exports/stil-02/pdf/x.pdf").scope).toBe("other");
  });
});

describe("matchesScopeFilter", () => {
  const book = parseExportPath("a/book/pdf/x.pdf");
  const chapter = parseExportPath("a/chapter/pdf/y.pdf");
  it("filtert nach Umfang und zeigt bei all alles", () => {
    expect(matchesScopeFilter(book, "book")).toBe(true);
    expect(matchesScopeFilter(chapter, "book")).toBe(false);
    expect(matchesScopeFilter(chapter, "all")).toBe(true);
  });
});
