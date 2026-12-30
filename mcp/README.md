# LibreOffice MCP Server

The **inverse** of the `.oxt` extension. Instead of embedding AI actions *inside*
LibreOffice, this lets any MCP client — **Claude Code**, **Claude Desktop**,
**Google Antigravity**, **GitHub Copilot (VS Code)**, **Codex**, **Cursor**, or
**Windsurf** — reach *into* a running (or auto-launched) LibreOffice and drive it
live over UNO.

## Package layout

- [`libreoffice_mcp.py`](libreoffice_mcp.py) — thin MCP JSON-RPC 2.0 protocol
  layer over stdio (stdlib only; handles `initialize`, `prompts/*`, `tools/list`,
  `tools/call`, `ping`). Runs under LibreOffice's **bundled Python** so `uno`
  works without third-party dependencies.
- [`loconn/`](loconn/) — the server implementation package:
  - `registry.py` — single-site `register()` with import-time schema/handler parity
    checks and automatic `FEEDBACK_NOTE` injection.
  - `core.py` — pipe → socket → auto-launch connect ladder, document selection,
    `_lock_controllers`, `_close_doc_safe`, undo grouping, structured error
    classification, and call timeouts.
  - `pdf_rw.py` & `pdf_post.py` — pure-stdlib PDF reader/writer, incremental
    updater, and TrueType font embedder.
  - `tools/` — **17 modular tool files** registering **226 tools** (all **226
    advertised by default**).
- [`test_mcp_protocol.py`](test_mcp_protocol.py) — offline protocol & schema
  smoke test (no LibreOffice needed).
- [`test_reconnect.py`](test_reconnect.py) — offline UNO reconnect test.

## Tool families (226 tools)

The complete, auto-generated table of every tool lives in
[`docs/MCP-TOOLS.md`](../docs/MCP-TOOLS.md) (regenerated from the live registry
via `python scripts/gen_mcp_tools_doc.py`). `dispatch` also offers `tool='list'`
(compact grouped catalog) and `tool='describe'` (side-effect-free schema lookup).

| Family | Count | Highlights |
|---|---:|---|
| **Calc** (`calc_*`) | 79 | One-shot `calc_write_table`, ranges, locale-safe formulas, CSV import (E.164 `+` phones + `text_columns`), formatting & RTL/CTL defaults (`calc_set_document_defaults`), `calc_set_print_setup`, conditional formats & color scales, validation, charts, pivot tables, subtotals, sparklines, shapes, statistics |
| **Writer** (`writer_*`) | 70 | One-shot `writer_build_document`, in-place paragraph editing with inline markup (`**bold**`, `*italic*`, `[label](url)`), styles, one-shot styled tables, headers/footers, TOC, bookmarks, footnotes, comments, track changes, redaction, `writer_page_map` (fill % + orphan/spillover warnings), RTL direction |
| **Shared, PDF & Diagnostics** | 51 | Document lifecycle & templates (17 formats), `export_document` (inline `verify=true` + pure-stdlib RTL PDF post-processing: `lang`, `viewer_direction`, `rtl_annots`, `acroform_font`), `inspect_pdf` (declarative assertions), `render_pdf_pages` (cross-platform PNG/JPG/SVG), Writer/Calc form controls, Basic & Python macros, `checkpoint_document`, `reload_document`, `inspect_ods`, `lo_health`, `lo_recover` (incl. `clear_safe_mode`), `lo_screenshot`, `batch(compact=true)`, `dispatch`, `uno_exec` |
| **Impress** (`impress_*`) | 19 | Slides, layouts, titles, bullet levels, speaker notes, images, shapes, tables, charts, backgrounds, transitions, per-object animations, slideshow control, per-slide PNG/SVG export |
| **Draw** (`draw_*`) | 7 | Pages, shapes, text boxes, images, connectors |

**Not yet covered:** LibreOffice Base (`base_*`) and Streamable-HTTP/SSE transport
(tracked in [`TODO.md`](../TODO.md)).

## Connection model (zero ceremony)

The server connects lazily on the first tool call (`initialize` and `tools/list`
work with no office running) using a 3-step ladder:

1. **Named pipe** (`lo-claude-<user>`) — opened automatically if you installed
   the `.oxt` agent-acceptor extension; reaches an already-open GUI LibreOffice
   with no flags and no TCP port.
2. **Loopback UNO socket** (`localhost:<LO_UNO_PORT>`, default `2002`).
3. **Auto-launch** — if nothing is listening, the server launches LibreOffice
   automatically with `--accept=socket,host=localhost,port=2002;urp;`
   (`LO_AUTOSTART=0` disables; `LO_HEADLESS=1` launches headless; `LO_SOFFICE`
   pins the binary).

Manual socket launch (`scripts/start_office_socket.ps1`) is only needed if you
disable auto-launch and haven't installed the `.oxt`.

## Quick setup

- **Google Antigravity:** `agy plugin install swe-sanad/LibreOffice-MCP`
- **Claude Code:**
  ```text
  /plugin marketplace add swe-sanad/LibreOffice-MCP
  /plugin install libreoffice-connector@libreoffice-connector-marketplace
  ```
- **Claude Desktop:** download `libreoffice-connector-<version>.mcpb` from
  [GitHub Releases](https://github.com/swe-sanad/LibreOffice-MCP/releases/latest)
  and open it in **Settings ▸ Extensions**.
- **VS Code / GitHub Copilot:** open this repo; `.vscode/mcp.json` registers
  `libreoffice` automatically via `node ${workspaceFolder}/mcpb/index.js`.
- **Manual / other MCP clients (Codex, Cursor, Windsurf):** use the
  cross-platform launcher (`node <repo>/mcpb/index.js`, which auto-detects
  LibreOffice's bundled Python) or point directly at LibreOffice's Python +
  `<repo>/mcp/libreoffice_mcp.py`. See [`docs/CROSS-AGENT.md`](../docs/CROSS-AGENT.md).

## Testing

```powershell
# Offline protocol + schema test (no LibreOffice needed)
& "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py

# Full offline unit suite
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v

# Live UNO integration suites (isolated headless profile)
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_mcp_tools.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_writer_inplace_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_rtl_forms_and_pdf_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_perf_and_pdf_benchmark.py
```
