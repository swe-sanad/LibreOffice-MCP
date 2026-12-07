# LibreOffice Connector

Drive a local **LibreOffice** installation directly from your AI agent over the UNO API — **222 MCP tools** covering **Calc**, **Writer**, **Impress**, **Draw**, embedded Basic macros, XML inspection, real window screenshots, and a raw UNO escape hatch.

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

222 tools across six families (full catalog in [`docs/MCP-TOOLS.md`](https://github.com/swe-sanad/LibreOffice-Claude-Connector/blob/master/docs/MCP-TOOLS.md)):

* **Calc:** cell/range reads & writes, formulas, formatting, conditional formatting, data validation, pivot tables, subtotals, sparklines, charts, shapes, RTL/sheet properties, and statistics.
* **Writer:** headings, paragraphs, styles, tables, headers/footers, TOC, bookmarks, footnotes, comments, track changes, redaction, and PDF/DOCX export.
* **Impress:** slides, layouts, titles/bullets, speaker notes, shapes, tables, charts, transitions, per-object animations, and slide export.
* **Draw:** pages, shapes, text boxes, images, and connectors.
* **Automation & Diagnostics:** embedded Basic macro management (`basic_module`, `run_macro`), `lo_screenshot` (actual window capture on Windows), `reload_document` serialization checks, `inspect_ods`, `batch`, `dispatch`, and `uno_exec`.

### Bundled Skills

* **`/libreoffice-documents`** — Structured workflows for creating, styling, exporting, and visually verifying Writer, Impress, and Draw documents.
* **`/libreoffice-spreadsheets`** — End-to-end Calc workflows for formulas, formatting, charts, pivot tables, macros, and verification.

## Platform & Surface Notes

* **Windows:** Full support including `lo_screenshot`.
* **macOS & Linux:** Full UNO automation support (all tools except Windows-specific `lo_screenshot`).
* **Local-only:** Requires a local LibreOffice installation (available on Antigravity App, CLI, and IDE extensions; not supported in headless Remote Agents).

## Privacy & Security

* **100% local:** Communicates only with your local LibreOffice instance over localhost UNO. Makes **zero network calls** and collects **no telemetry**.
* **Privacy policy:** [`docs/PRIVACY.md`](https://github.com/swe-sanad/LibreOffice-Claude-Connector/blob/master/docs/PRIVACY.md)
