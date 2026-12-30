<p align="center">
  <img src="docs/logo.png" alt="LibreOffice MCP" width="180">
</p>

# LibreOffice MCP

Two complementary open-source integrations between **LibreOffice** and AI agents
(**Claude**, **Google Antigravity**, **GitHub Copilot**, **Codex**, **Cursor**, or
any MCP client), both built on the UNO API and LibreOffice's own bundled Python
interpreter — no external Python runtime, no third-party Python packages:

1. **The MCP server** (`mcp/libreoffice_mcp.py` + `mcp/loconn/`) — lets any MCP
   client reach **in** and drive LibreOffice live over UNO with **226 tools**
   (all **226 advertised by default**) across **Calc** (79), **Writer** (70),
   **Shared / PDF / Diagnostics** (51), **Impress** (19), and **Draw** (7), plus
   3 interactive MCP prompts (`start_document`, `review_document`,
   `finish_document`) and 2 bundled workflow skills (`skills/`). See
   [docs/MCP-TOOLS.md](docs/MCP-TOOLS.md) for the full generated catalog.
2. **The `.oxt` extension** (`src/` + `ext/`) — embeds AI actions *inside*
   LibreOffice (menu, toolbar, and Sidebar panel in Calc and Writer) supporting
   **Anthropic Claude** and **OpenAI-compatible local/cloud endpoints** (Ollama,
   LM Studio, OpenRouter, etc.), **and** runs an optional local named-pipe
   agent-acceptor so external MCP clients can connect to an already-open
   LibreOffice with zero command-line flags.

## Quick Install (MCP Server)

| Client | How to install |
|---|---|
| **Google Antigravity** | `agy plugin install swe-sanad/LibreOffice-MCP` |
| **Claude Code** | `/plugin marketplace add swe-sanad/LibreOffice-MCP`<br>`/plugin install libreoffice-connector@libreoffice-connector-marketplace` |
| **Claude Desktop** | Download `libreoffice-connector-<version>.mcpb` from [GitHub Releases](https://github.com/swe-sanad/LibreOffice-MCP/releases/latest) and open it in **Settings ▸ Extensions** |
| **VS Code / GitHub Copilot** | Open this workspace — [.vscode/mcp.json](.vscode/mcp.json) auto-registers `libreoffice` via `node mcpb/index.js` |
| **Codex / Cursor / Windsurf / Any MCP client** | Point the client at `node <repo>/mcpb/index.js` (auto-detects LibreOffice Python) or run LibreOffice's bundled Python on `<repo>/mcp/libreoffice_mcp.py` — see [docs/CROSS-AGENT.md](docs/CROSS-AGENT.md) |

### Manual registration examples

For **Claude Code**:

```powershell
claude mcp add libreoffice -e LO_UNO_PORT=2002 -- "C:\Program Files\LibreOffice\program\python.exe" "<repo>\mcp\libreoffice_mcp.py"
```

Or in `.mcp.json` / generic `mcpServers` config (cross-platform via the Node launcher):

```json
{
  "mcpServers": {
    "libreoffice": {
      "type": "stdio",
      "command": "node",
      "args": ["<repo>/mcpb/index.js"],
      "env": {"LO_UNO_PORT": "2002"}
    }
  }
}
```

## How the MCP Server Connects

`mcp/libreoffice_mcp.py` implements MCP's JSON-RPC 2.0 over stdio using Python's
standard library only, running under LibreOffice's bundled Python so `uno` works
out of the box. It automatically reconnects across office restarts.

**Connection ladder — pipe → socket → auto-launch:**

1. **Named pipe** via the optional agent-acceptor `.oxt` extension — reaches a
   LibreOffice you opened normally, with zero `--accept` flags and no TCP port.
2. **Loopback socket** on `localhost:<LO_UNO_PORT>` (default `2002`).
3. **Auto-launch** — if nothing is listening, the server launches LibreOffice
   itself with the UNO accept argument (`LO_AUTOSTART=0` to disable,
   `LO_HEADLESS=1` for headless mode, `LO_SOFFICE` to pin the executable).

`lo_status` reports which transport connected and the active office profile.

## MCP Server Highlights

All **226 tools** are documented in [docs/MCP-TOOLS.md](docs/MCP-TOOLS.md) (and
discoverable via `dispatch` with `tool='list'` / `tool='describe'`):

- **Fast one-shot composition & batching:** `writer_build_document` builds
  multi-section Writer documents (defaults, margins, headings, paragraphs, lists,
  styled tables, page breaks) in one locked call; `calc_write_table` writes data,
  footer formulas, styling, column widths, and frozen panes in one call; `batch`
  with `compact=true` wraps multi-step edits in a single `lockControllers()` and
  undo pass; `writer_insert_table` supports one-shot styling parameters.
- **Zero-dependency PDF inspection, rendering & RTL post-processing:**
  - `export_document(..., verify=true)` returns an inline structural audit in the
    same turn, plus pure-stdlib PDF post-processing (`lang`, `viewer_direction`,
    `rtl_annots`, `acroform_font`) for accessible/RTL fillable forms.
  - `inspect_pdf` audits page count, page size, embedded fonts, metadata, `/Lang`,
    `/R2L`, tags/PDF-UA, bookmarks, hyperlinks, and AcroForm fields with
    declarative `assert` rules.
  - `render_pdf_pages` exports per-page PNG/JPG/SVG renders on any OS without
    needing desktop screenshots (`pdftoppm`/`mutool` or LibreOffice Draw fallback).
  - `writer_page_map` reports per-page fill and orphan-heading / spillover warnings.
- **Full 4-app coverage:**
  - **Calc (79 tools):** ranges, locale-safe formulas, CSV import (preserving E.164
    `+` phones and `text_columns`), formatting, RTL/CTL defaults, print setup,
    conditional formatting & color scales, data validation, charts, pivot tables,
    subtotals, sparklines, shapes, and statistics.
  - **Writer (70 tools):** in-place paragraph editing with inline `**bold**` /
    `*italic*` / `[label](url)` markup, styles, tables, headers/footers, TOC,
    bookmarks, footnotes, comments, track changes, redaction, and RTL direction.
  - **Impress (19 tools):** slides, layouts, titles, bullet levels, speaker notes,
    images, shapes, tables, charts, backgrounds, transitions, per-object
    animations, slideshow control, and per-slide PNG/SVG export.
  - **Draw (7 tools):** pages, shapes, text boxes, images, and connectors.
- **Forms, macros, safety & diagnostics:**
  - `insert_form_control` & `form_control` (Writer table-cell `AS_CHARACTER`
    anchoring, Calc sheet targeting, RTL writing mode, `help_text`, `tab_index`).
  - `run_macro`, `run_python_macro`, `list_macros`, `basic_module`, `inspect_ods`,
    `reload_document` (store → close → reload serialization ground-truth check),
    `lo_screenshot` (Windows GUI capture), and `uno_exec` (live UNO Python escape
    hatch).
  - `checkpoint_document` (essential before bulk `calc_write_range` writes, which
    LibreOffice does not record for Ctrl+Z undo), `lo_health`, and `lo_recover`
    (including `action="clear_safe_mode"` for stale Safe Mode markers).
- **Bilingual & RTL-first:** Sheet selectors accept 0-based indexes, exact names,
  or the English token of bilingual `english | عربي` tab names; stdio is forced
  UTF-8 on Windows; errors are structured (`code`, `message`, `hint`, `retryable`).

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `LO_UNO_PORT` | `2002` | Localhost UNO socket port used by the MCP server / auto-launch |
| `LO_UNO_PIPE` | *(auto)* | Override named pipe name (falls back to `CLAUDE_AGENT_PIPE`, then `lo-claude-<user>`); set `0` to disable pipe-first connect |
| `LO_AUTOSTART` | `1` | Set `0`/`false`/`no` to disable auto-launching LibreOffice |
| `LO_HEADLESS` | `0` | Set `1`/`true`/`yes` to auto-launch LibreOffice in headless mode |
| `LO_SOFFICE` | *(auto)* | Explicit path to the `soffice` executable for auto-launch |
| `LO_CALL_TIMEOUT` | `60` | Per-tool-call timeout in seconds (falls back cleanly if a dialog/Safe Mode blocks UNO) |
| `LO_TOOLS` | `basic` | Tool advertisement mode (all 226 tools are advertised in the default tier) |
| `LIBREOFFICE_PYTHON` | *(auto)* | Explicit path to LibreOffice's bundled Python for `mcpb/index.js` |
| `CLAUDE_AGENT_ACCEPTOR` | `1` | Set `0`/`false`/`no` to disable the `.oxt` extension's startup named-pipe acceptor |
| `CLAUDE_AGENT_PIPE` | `lo-claude-<user>` | Custom named pipe name for the `.oxt` agent-acceptor Job |
| `ANTHROPIC_API_KEY` | *(unset)* | Developer/CI API key override for the `.oxt` in-app AI commands |

## The `.oxt` LibreOffice Extension

The `.oxt` extension provides both in-app AI commands (Calc + Writer) and the
flag-free named-pipe agent-acceptor for the MCP server.

### Features

- [x] Zero-dependency **Anthropic Claude Messages API** client (`src/claude_client.py`) + **OpenAI-compatible provider** (`src/providers.py` — Ollama, LM Studio, OpenRouter, OpenAI, etc.)
- [x] Typed error handling, exponential-backoff retries, `retry-after` support
- [x] Calc: select a range, transform with AI, write same-shaped results back
- [x] Writer: rewrite selected text in place, or generate at the caret when nothing is selected
- [x] Quick commands in Calc & Writer: **Summarize Selection**, **Translate Selection…**, **Fix Grammar & Spelling**, plus **Generate Formula…** and **Explain Range** in Calc
- [x] Top-level `Claude` menu, `Tools ▸ Add-Ons`, toolbar button, and **Sidebar deck/panel**
- [x] In-app **Settings…** dialog (provider picker, model picker, encrypted API key storage via Windows DPAPI)
- [x] Non-blocking worker thread behind a modal progress dialog (with cancel support)
- [x] Startup **agent-acceptor Job** (`src/agent_acceptor.py` + `ext/Jobs.xcu`) opening a per-user local named pipe (`CLAUDE_AGENT_ACCEPTOR=0` to disable; see [docs/SECURITY.md](docs/SECURITY.md))
- [ ] Public listing on extensions.libreoffice.org

### Installing the `.oxt`

1. Download `claude-connector-<version>.oxt` from [GitHub Releases](https://github.com/swe-sanad/LibreOffice-MCP/releases/latest), or build from source (pure Python stdlib — no `pip` or LibreOffice needed to build):

   ```powershell
   python scripts/build_oxt.py
   # -> dist/claude-connector-<version>.oxt
   ```

2. In LibreOffice: **Tools ▸ Extension Manager ▸ Add…**, pick the `.oxt`, and accept
   the license (or run `unopkg add dist/claude-connector-<version>.oxt`).
3. **Restart LibreOffice** (including any tray Quickstarter) so menus, the Sidebar
   deck, and the startup acceptor Job activate.

### `.oxt` Configuration & API Key

**Claude ▸ Settings…** opens a dialog to choose the provider (`anthropic` or
`openai_compatible`), base URL (defaults to `http://localhost:11434/v1` for local
Ollama when switching to `openai_compatible`), model (`claude-haiku-4-5`,
`claude-sonnet-5`, `claude-opus-4-8`, or any free-text model ID), and masked API
key (leaving it blank keeps the existing stored key).

The API key is **never** written to `config.json`. Resolution order:

1. `ANTHROPIC_API_KEY` environment variable (override).
2. Stored key in the user config directory: encrypted at rest with **Windows
   DPAPI** (`apikey.dpapi`) on Windows; on macOS/Linux falls back to a
   `0600` base64 file (`apikey.plain` — not encrypted; prefer the env var or a
   local provider like Ollama there).

Non-secret settings live in `%APPDATA%\LibreOffice-Claude-Connector\config.json`
(Windows) or `~/.config/LibreOffice-Claude-Connector/config.json` (macOS/Linux).

## Requirements

- **LibreOffice 24.8+** recommended (manifest gates `.oxt` install to LO ≥ 7.2;
  tested on LO 25.2 and 26.2).
- **Python 3.8+ standard library only** inside LibreOffice's bundled Python (no
  `pip` required or supported). On Linux, install `python3-uno` (or
  `libreoffice-script-provider-python`).
- **Node.js** on `PATH` if using the cross-platform `mcpb/index.js` launcher
  (Claude Desktop `.mcpb`, Claude Code plugin, Antigravity plugin, VS Code).

## Development & Testing

Run the offline unit test suite (no API key, no network, no running LibreOffice):

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
```

Run the MCP protocol smoke test:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py
```

Build both release bundles (`.oxt` first because `.mcpb` embeds it) and test the
extracted `.mcpb` end to end:

```powershell
python scripts/build_oxt.py
python scripts/build_mcpb.py
python scripts/test_mcpb_bundle.py --live
```

Run live UNO integration tests against an isolated headless LibreOffice profile
(never touches your open LibreOffice windows):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_calc_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_writer_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_writer_inplace_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_impress_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_draw_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_rtl_forms_and_pdf_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_perf_and_pdf_benchmark.py
```

Build, install into an isolated profile, and verify `.oxt` dispatch + sidebar
registration (or named-pipe acceptor):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_and_verify.ps1
powershell -ExecutionPolicy Bypass -File scripts/run_acceptor_test.ps1
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/BUILDING.md](docs/BUILDING.md)
for full details and LibreOffice UNO gotchas.

## Contributing

Contributions are welcome — new MCP tools, bug fixes, macOS/Linux verification,
and doc improvements. See **[CONTRIBUTING.md](CONTRIBUTING.md)** for the
modular add-a-tool recipe (`mcp/loconn/tools/` + `registry.register`) and
[TODO.md](TODO.md) for open roadmap items.

## Project Layout

```text
LibreOffice-MCP/
├── mcp/
│   ├── libreoffice_mcp.py          # MCP protocol layer (JSON-RPC 2.0 over stdio, prompts, instructions)
│   ├── test_mcp_protocol.py        # Offline stdio protocol smoke test
│   └── loconn/
│       ├── registry.py             # Single-site tool registration & import-time parity checks
│       ├── core.py                 # Shared UNO connect ladder, doc targeting, undo, safe close, errors
│       ├── pdf_rw.py / pdf_post.py # Pure-stdlib PDF reader/writer, incremental updater & TTF embedder
│       └── tools/                  # 17 modular tool files (226 tools total)
│           ├── calc_{data,sheets,format,analysis}.py
│           ├── writer_{text,structure,format,tables,compose}.py
│           ├── shared_{lifecycle,properties,recovery,automation,forms,pdf}.py
│           └── impress.py, draw.py
├── mcpb/                           # Claude Desktop .mcpb manifest + Node.js cross-platform launcher
├── .antigravity-plugin/            # Google Antigravity plugin manifest & README (uses root mcp_config.json)
├── .claude-plugin/                 # Claude Code plugin & marketplace manifests (uses root .mcp.json)
├── .vscode/mcp.json                # VS Code / GitHub Copilot workspace MCP config
├── skills/                         # Bundled workflow skills (libreoffice-documents, libreoffice-spreadsheets)
├── src/                            # .oxt extension source (claude_client, providers, calc/writer actions,
│                                   #   uno_bridge, uno_ui, config, keystore, connector, sidebar_panel, agent_acceptor)
├── ext/                            # .oxt packaging descriptors (description.xml, manifest.xml, Addons/Jobs/Sidebar XCU)
├── scripts/                        # build_oxt.py, build_mcpb.py, stamp_version.py, gen_mcp_tools_doc.py,
│                                   #   test_mcpb_bundle.py, run_integration.ps1, install_and_verify.ps1, run_acceptor_test.ps1
├── tests/                          # Offline unit suites + tests/integration/ live UNO suites
└── docs/                           # MCP-TOOLS.md (generated), ARCHITECTURE, BUILDING, CROSS-AGENT,
                                    #   DEVELOPMENT, SECURITY, PRIVACY, KNOWN-GAPS, TEST-PLAN, releases/
```

## Documentation

- [docs/MCP-TOOLS.md](docs/MCP-TOOLS.md) — generated reference of all 226 MCP tools
- [CHANGELOG.md](CHANGELOG.md) — full release history (and [docs/releases/](docs/releases/))
- [docs/CROSS-AGENT.md](docs/CROSS-AGENT.md) — setup for Antigravity, Claude, Copilot, Codex, Cursor, Windsurf
- [docs/BUILDING.md](docs/BUILDING.md) — building & verifying `.oxt` and `.mcpb` bundles
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — technical design of the MCP server and `.oxt` extension
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) — development workflow & UNO gotchas
- [docs/SECURITY.md](docs/SECURITY.md) & [docs/PRIVACY.md](docs/PRIVACY.md) — security posture and privacy policy
- [docs/KNOWN-GAPS.md](docs/KNOWN-GAPS.md) — real-world field reports, crash forensics, and open limitations
- [docs/UPSTREAMING.md](docs/UPSTREAMING.md) — roadmap toward native agent support in LibreOffice core

## License

[MIT](LICENSE) — MIT License.
