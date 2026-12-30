# Architecture

This document describes the technical design of **LibreOffice-MCP**, which ships
two complementary components sharing one UNO bridge (`src/uno_bridge.py`):

1. **The MCP server (`mcp/` + `mcpb/`)** — an external JSON-RPC 2.0 over stdio
   server (**226 tools** across Calc, Writer, Impress, Draw, and shared/PDF/diagnostics)
   running under LibreOffice's bundled Python.
2. **The `.oxt` LibreOffice extension (`src/` + `ext/`)** — an in-process
   extension providing AI menu/toolbar/Sidebar actions (Anthropic Claude +
   OpenAI-compatible local/cloud endpoints) and an optional startup named-pipe
   agent-acceptor so the MCP server can reach already-open LibreOffice instances
   without command-line flags.

For the initial pre-build research see [RESEARCH.md](RESEARCH.md), and for the
historical Phase 0–5 build plan see [BUILD-PLAN.md](BUILD-PLAN.md).

---

## Part 1 — The MCP Server (`mcp/` + `mcpb/`)

```text
MCP Client (Antigravity / Claude Code / Claude Desktop / Copilot / Codex / Cursor)
        │  JSON-RPC 2.0 over stdio (optionally via mcpb/index.js Node launcher)
        ▼
Protocol layer          — mcp/libreoffice_mcp.py (initialize, prompts, tools/list, tools/call)
        │
        ▼
Registry & Core         — mcp/loconn/registry.py (226 tools, import-time parity, FEEDBACK_NOTE)
                        — mcp/loconn/core.py (pipe → socket → auto-launch, _select_doc,
                          _lock_controllers, _close_doc_safe, undo grouping, structured errors)
        │
        ├──► 17 tool modules in mcp/loconn/tools/
        │      calc_{data,sheets,format,analysis}   (79)
        │      writer_{text,structure,format,tables,compose} (70)
        │      shared_{lifecycle,properties,recovery,automation,forms,pdf} (51)
        │      impress (19), draw (7)
        ├──► Pure-stdlib PDF engine — mcp/loconn/pdf_rw.py + pdf_post.py
        │      (classic xref + PDF 1.5 XRef/ObjStm, TTF embedder, RTL post-processing, inspect_pdf)
        └──► Shared UNO bridge — src/uno_bridge.py (connect_pipe / connect_socket / Calc & Writer helpers)
                │  UNO URP (named pipe → localhost socket → auto-launched soffice)
                ▼
         LibreOffice (Calc / Writer / Impress / Draw)
```

### Key MCP server design choices

- **Cross-platform Node launcher (`mcpb/index.js`):** Finds LibreOffice's bundled
  Python across Windows, macOS, and Linux (honoring `LIBREOFFICE_PYTHON`), works
  from both extracted `.mcpb` bundles and directly from a repo checkout (`.mcp.json`,
  `mcp_config.json`, `.vscode/mcp.json`), and explicitly pipes stdio with `EPIPE` /
  `ECONNRESET` guards so idle client disconnect events do not crash the launcher.
- **Single-site registration (`mcp/loconn/registry.py`):** Every tool module calls
  `register(globals(), TOOL_DEFS, basic=..., read_only=...)` once. Import-time
  validation guarantees every schema has a `tool_<name>` handler and no duplicates
  exist. Since `v0.10.2`, `BASIC_TOOLS` advertises all registered tools by default;
  `dispatch` provides grouped `tool='list'` and side-effect-free `tool='describe'`
  catalog lookups. Every module under `mcp/loconn/` is capped below 1,200 lines
  (`tests/test_registry.py`).
- **Connection ladder (`loconn/core.py`):** Lazy connect on first tool call —
  tries (1) per-user named pipe (`lo-claude-<user>`, opened by `agent_acceptor.py`),
  (2) loopback socket (`localhost:<LO_UNO_PORT>`), (3) auto-launching `soffice`
  with `--accept`. Auto-reconnects on disposed URP bridges.
- **Performance & safety primitives (`loconn/core.py`):**
  - `_lock_controllers(doc)` wraps bulk mutators (`batch`, `writer_build_document`,
    `calc_write_table`, `writer_insert_table`, `writer_format_table`, etc.) so
    LibreOffice skips intermediate layout repaints.
  - Undo grouping wraps mutating calls (everything outside `NO_UNDO`) in one
    `enterUndoContext`/`leaveUndoContext` pair (note LibreOffice itself does not
    record bulk `setDataArray` writes for undo — use `checkpoint_document` first).
  - `_close_doc_safe(doc)` closes visible GUI frames asynchronously via
    `.uno:CloseDoc` on the frame's dispatcher so teardown runs on LibreOffice's
    Main UI Thread instead of a URP worker thread (avoiding the Windows
    `ListBox::Resize()` `SolarMutex` crash).
  - Structured errors return `{code, error_type, message, hint, retryable}` plus
    Safe Mode detection (`lo_health` / `lo_recover(action="clear_safe_mode")`).
- **Zero-dependency PDF layer (`pdf_rw.py`, `pdf_post.py`, `shared_pdf.py`):**
  Reads/writes classic `xref` and PDF 1.5+ `/XRef`/`/ObjStm` streams in pure
  stdlib Python to post-process exported PDFs (`lang`, `viewer_direction`,
  `rtl_annots`, `acroform_font`), audit PDF structure with declarative assertions
  (`inspect_pdf`, `export_document(verify=true)`), and render per-page images
  (`render_pdf_pages` via `pdftoppm`/`mutool` or LibreOffice Draw fallback).

---

## Part 2 — The `.oxt` Extension (`src/` + `ext/`)

### Layered design

The in-app extension is built as four layers so the LLM-calling logic never needs
to know it is running inside LibreOffice:

```text
LibreOffice (Calc / Writer)
        │  UNO API (getCurrentSelection, getDataArray/setDataArray, insertString)
        ▼
Extension UNO components  — src/connector.py (ProtocolHandler: menu/toolbar)
                          — src/sidebar_panel.py (XUIElementFactory: Sidebar deck/panel)
                          — src/agent_acceptor.py (XJob: startup named-pipe UNO acceptor)
        │
        ▼
UNO I/O & UI layer        — src/uno_bridge.py (Calc + Writer) + src/uno_ui.py (AWT dialogs/progress)
        │
        ▼
Pure action logic         — src/calc_actions.py / src/writer_actions.py
        │
        ▼
Pure LLM clients          — src/claude_client.py (Anthropic Messages API)
                          — src/providers.py (OpenAICompatibleClient: Ollama, LM Studio, OpenRouter, OpenAI)
```

[src/claude_client.py](../src/claude_client.py) and [src/providers.py](../src/providers.py)
are pure stdlib: they take a prompt/messages in, perform one blocking HTTP(S)
call, and return a typed `ClaudeResult` — no knowledge of UNO, threads, or
documents.

### Calc transform: pure logic vs. UNO I/O

- **[src/calc_actions.py](../src/calc_actions.py) — pure, UNO-free, network-free.**
  Builds prompts, parses replies, and coerces cell values (unit-testable with plain
  Python 3.8+, no LibreOffice or API key required).
- **[src/uno_bridge.py](../src/uno_bridge.py) — UNO glue.** Imports `uno` and
  touches `XCellRange`/`getDataArray`/`setDataArray`, calling into `calc_actions`
  (never the reverse).

#### The grid contract

- Prompts instruct the model to reply with a JSON object `{"cells": [[...], [...]]}`
  matching the exact `nrows × ncols` dimensions of the input selection.
- `parse_grid` strips ```` ```json ```` fences and extracts the outermost JSON span;
  any dimension mismatch or invalid JSON raises `TransformError`.
- `coerce_out_cell` normalizes values for `setDataArray`: `None` → `""`, `bool` →
  `"TRUE"`/`"FALSE"`, `int`/`float` → `float`, everything else → `str`.

#### Selection normalization & size cap

`uno_bridge.get_calc_selection_range(doc)` normalizes `SheetCell` (wrapped to 1×1)
and `SheetCellRange`, rejects disjoint `SheetCellRanges` (`SelectionError`), and
returns `None` for non-cell selections. `calc_actions.transform_range` enforces
`MAX_CELLS` (5,000 cells) and rejects truncated (`max_tokens`) grid replies.

### Writer rewrite-selection / generate-at-caret

- **[src/writer_actions.py](../src/writer_actions.py)** — pure prompt building,
  `clean_output` (strips whole-output fences without stripping legitimate quotes),
  and bounded `default_max_tokens(text)` (`[512, 8192]`).
- **`get_writer_selection(doc)`** checks `isCollapsed()` to switch between
  in-place rewrite (`absorb=True`) and caret insert (`absorb=False`).
- **Multi-paragraph handling:** `uno_bridge._insert_multiline` splits on `\n`,
  inserts real `PARAGRAPH_BREAK` control characters, calls `cursor.collapseToEnd()`
  after every insert (preventing reversed paragraphs), and groups edits inside one
  named undo context (`_with_undo`).

### Registered UNO components (`ext/META-INF/manifest.xml`)

The `.oxt` registers **three** Python UNO components at archive root:

1. **[src/connector.py](../src/connector.py)** — `com.sun.star.frame.ProtocolHandler`
   handling `com.swepioneers.claudeconnector:*` commands from [ext/Addons.xcu](../ext/Addons.xcu)
   and [ext/ProtocolHandler.xcu](../ext/ProtocolHandler.xcu): Transform, Settings,
   Summarize, Translate, Fix Grammar & Spelling (Calc + Writer), plus Generate
   Formula and Explain Range (Calc only).
2. **[src/sidebar_panel.py](../src/sidebar_panel.py)** — `XUIElementFactory`
   providing the Calc/Writer Sidebar deck & panel wired via
   `ext/registry/org/openoffice/Office/UI/{Sidebar,Factories}.xcu` (implements
   `XSidebarPanel.getHeightForWidth` and resize-listener relayout).
3. **[src/agent_acceptor.py](../src/agent_acceptor.py)** — `XJob` bound via
   [ext/Jobs.xcu](../ext/Jobs.xcu) to `OnStartApp` + `onFirstVisibleTask` that
   opens the local per-user named pipe (`lo-claude-<user>`) on a daemon thread
   with an `XTerminateListener` so it never prevents office shutdown.

All helper modules (`claude_client`, `providers`, `calc_actions`, `writer_actions`,
`uno_bridge`, `config`, `keystore`, `uno_ui`) are packaged under
`pythonpath/claudeconn/` by [scripts/build_oxt.py](../scripts/build_oxt.py) to
avoid top-level module collisions.

### Threading model & UI (`src/uno_ui.py`)

Network calls run off the UI thread via `uno_ui.run_with_progress`:
1. **Main thread:** read selection via `uno_bridge`.
2. **Worker thread:** execute `ClaudeClient.send()` / `OpenAICompatibleClient.send()`
   while a modal AWT progress dialog keeps the UI responsive (dismissing returns
   the `CANCELLED` sentinel cleanly).
3. **Back on the main thread:** worker posts an `AsyncCallback` to close the
   dialog; `connector.py` then writes results back to the document on the main thread.

### LLM clients (`src/claude_client.py` & `src/providers.py`)

- **`ClaudeClient`:** Anthropic Messages API over stdlib `urllib.request` + `json` +
  `ssl`, retrying transient statuses (`408/409/429/500/502/503/529`, honoring
  `retry-after` capped at 120s) with a typed error hierarchy (`ClaudeError` →
  `ClaudeConfigError`, `ClaudeAuthError`, `ClaudeRateLimitError`, `ClaudeAPIError`,
  `ClaudeNetworkError`). Rejects non-HTTPS `base_url` except `localhost`.
- **`OpenAICompatibleClient`:** Speaks `/chat/completions` for Ollama
  (`http://localhost:11434/v1`), LM Studio, OpenRouter, Together, OpenAI, etc.,
  reusing `_post_json` and returning the same `ClaudeResult` dataclass.

### Configuration and key storage

- **[src/config.py](../src/config.py)** persists non-secret settings
  (`provider`, `model`, `temperature`, `max_tokens`, `timeout`, `base_url`) as
  JSON in `%APPDATA%\LibreOffice-Claude-Connector\config.json` (Windows) or
  `~/.config/LibreOffice-Claude-Connector/config.json` (macOS/Linux), with type
  coercion and fallback to `DEFAULTS`.
- **[src/keystore.py](../src/keystore.py)** resolves the API key separately from
  `config.json`:
  1. `ANTHROPIC_API_KEY` environment variable (override).
  2. Per-user stored key: **Windows DPAPI** (`apikey.dpapi` via `ctypes`
     `CryptProtectData`/`CryptUnprotectData` with `CRYPTPROTECT_UI_FORBIDDEN`), or
     on non-Windows a `0o600` base64 file (`apikey.plain` — not encrypted; prefer
     env var or local Ollama there).

### Integration testing approach

Live UNO tests under `tests/integration/` run against an isolated headless
LibreOffice launched by [scripts/run_integration.ps1](../scripts/run_integration.ps1)
(using the **`UserInstallation` environment variable** — not the `-env:UserInstallation=`
CLI switch, which some Windows builds drop — plus `LO_UNO_PIPE=0` so a running GUI
acceptor is never hijacked).

## Cross-version Python target

All source targets **Python 3.8+ standard library only** (`ext/description.xml`
gates `.oxt` installation to LibreOffice ≥ 7.2), verified across LibreOffice 25.2
(Python 3.10) and LibreOffice 26.2 (Python 3.12).
