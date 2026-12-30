# LibreOffice Connector

Drive a local **LibreOffice** installation directly from your AI agent over the UNO API — **226 MCP tools** covering **Calc**, **Writer**, **Impress**, **Draw**, zero-dependency PDF post-processing/inspection/page rendering, embedded Basic/Python macros, XML inspection, real window screenshots, and a raw UNO escape hatch.

## Prerequisites

* **LibreOffice** (24.8+ recommended; free from [libreoffice.org](https://www.libreoffice.org/)) installed locally.
* **Node.js** on `PATH` (used by the cross-platform launcher to auto-detect LibreOffice's bundled Python interpreter, which ships the required `uno` module).
* **Linux only:** ensure `python3-uno` (or `libreoffice-script-provider-python`) is installed.

No API keys, accounts, or third-party Python packages are required.

## Zero-Config Auto-Launch

When an MCP tool runs, the server connects automatically in order:

1. Named pipe via the optional LibreOffice agent-acceptor `.oxt` extension (if installed).
2. Localhost UNO socket on port `2002` (`LO_UNO_PORT`).
3. **Auto-launch:** starts LibreOffice automatically with the UNO socket enabled (`LO_AUTOSTART=0` to disable, `LO_HEADLESS=1` for headless mode).

## What's Included

### MCP Server (`lo`)

All **226 tools** are advertised directly by default across five families (full catalog in [`docs/MCP-TOOLS.md`](https://github.com/swe-sanad/LibreOffice-MCP/blob/master/docs/MCP-TOOLS.md)):

* **Calc (79 tools):** cell/range reads & writes, one-shot `calc_write_table`, formulas (locale-safe), formatting & RTL/CTL defaults, conditional formatting, data validation, CSV import with E.164 phone/text-column preservation, print setup, pivot tables, subtotals, sparklines, charts, shapes, sheet properties, and statistics.
* **Writer (70 tools):** one-shot `writer_build_document`, in-place paragraph editing & inline markup, styles, one-shot styled tables, headers/footers, TOC, bookmarks, footnotes, comments, track changes, redaction, layout-quality `writer_page_map`, RTL/CTL text direction, and PDF/DOCX/template export.
* **Impress (19 tools):** slides, layouts, titles/bullets, speaker notes, shapes, tables, charts, transitions, per-object animations, slideshow control, and per-slide PNG/SVG export.
* **Draw (7 tools):** pages, shapes, text boxes, images, and connectors.
* **Shared, PDF & Diagnostics (51 tools):** pure-stdlib PDF post-processing (`lang`, `viewer_direction`, `rtl_annots`, `acroform_font`), structural PDF audit (`inspect_pdf` with assertions), per-page PDF rendering (`render_pdf_pages`), Writer/Calc form controls, embedded Basic & Python macros, `lo_screenshot` (actual window capture on Windows), `lo_health` / `lo_recover` (Safe Mode diagnostics & cleanup), `checkpoint_document`, `reload_document`, `inspect_ods`, `batch(compact=true)`, `dispatch`, and `uno_exec`.

### Bundled Skills

* **`/libreoffice-documents`** — Structured workflows for creating, styling, exporting, and deterministically verifying Writer, Impress, and Draw documents.
* **`/libreoffice-spreadsheets`** — End-to-end Calc workflows for formulas, one-shot tables, formatting, charts, pivot tables, macros, and verification.

## Platform & Surface Notes

* **Windows:** Full support including `lo_screenshot`.
* **macOS & Linux:** Full UNO automation support and cross-platform PDF rendering (`render_pdf_pages`); all tools except Windows-specific `lo_screenshot`.
* **Local-only:** Requires a local LibreOffice installation (available on Antigravity App, CLI, and IDE extensions; not supported in headless Remote Agents).

## Privacy & Security

* **100% local:** Communicates only with your local LibreOffice instance over localhost UNO. Makes **zero network calls** and collects **no telemetry**.
* **Privacy policy:** [`docs/PRIVACY.md`](https://github.com/swe-sanad/LibreOffice-MCP/blob/master/docs/PRIVACY.md)
