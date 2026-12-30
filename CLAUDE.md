# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Keep this lean; deep detail lives in `docs/`.

## What this project is

Two complementary open-source connectors between AI agents and **LibreOffice**
(Calc, Writer, Impress, Draw), MIT licensed, stdlib-only:

1. **The MCP server** (`mcp/libreoffice_mcp.py` + `mcp/loconn/`) — lets Claude
   Code / Claude Desktop / Google Antigravity / VS Code Copilot / Codex / Cursor
   drive a running (or auto-launched) LibreOffice as a tool. **226 tools** across
   17 modules (Calc 79, Writer 70, Shared/PDF/Diagnostics 51, Impress 19, Draw 7)
   — **all 226 are advertised directly by default** (`BASIC_TOOLS` includes every
   registered tool since `v0.10.2`; `dispatch` provides grouped `tool='list'` and
   side-effect-free `tool='describe'` lookup). Ships 3 MCP prompts
   (`start_document`, `review_document`, `finish_document`), 2 workflow skills
   (`skills/`), and plugin bundles for Antigravity (`.antigravity-plugin/`) and
   Claude Code (`.claude-plugin/`).
2. **The `.oxt` extension** (`src/` + `ext/`) — embeds AI actions *inside*
   LibreOffice (Calc + Writer): `Claude` menu, `Tools ▸ Add-Ons`, toolbar button,
   and Sidebar deck/panel, supporting both **Anthropic Claude** (`src/claude_client.py`)
   and **OpenAI-compatible local/cloud endpoints** (`src/providers.py` — Ollama,
   LM Studio, OpenRouter, etc.), **plus** the startup agent-acceptor Job
   (`src/agent_acceptor.py` + `ext/Jobs.xcu`) opening a local per-user named pipe
   so the MCP server reaches already-open LibreOffice instances without flags.

## Status

Verified against real **LibreOffice 25.2.3.2** (Python 3.10.17) and **LibreOffice
26.2.6.3** (Python 3.12):

- ✅ MCP server: **226 tools** (all 226 advertised by default), zero-dep PDF
  post-processing (`pdf_rw.py` + `pdf_post.py`), deterministic PDF inspection &
  rendering (`inspect_pdf`, `render_pdf_pages`, `export_document(verify=true)`),
  one-shot composers (`writer_build_document`, `calc_write_table`), controller
  locking (`_lock_controllers`) + `batch(compact=true)`, Writer/Calc form
  controls (`shared_forms.py`), Safe Mode diagnostics & `_close_doc_safe`.
  Live-verified by `tests/integration/` (`test_impress_uno.py`, `test_draw_uno.py`,
  `test_writer_inplace_uno.py`, `test_rtl_forms_and_pdf_uno.py`,
  `test_perf_and_pdf_benchmark.py`, etc.).
- ✅ `.oxt`: menu + `Tools ▸ Add-Ons` + toolbar + **Sidebar deck/panel (render
  confirmed in Calc & Writer)**, in-app settings (Anthropic + OpenAI-compatible
  providers), Windows-DPAPI API-key storage, startup named-pipe agent-acceptor.
- ✅ Offline unit suite (`tests/test_*.py`, ~300 tests) + protocol smoke test
  (`mcp/test_mcp_protocol.py`) + `.mcpb` bundle smoke test (`scripts/test_mcpb_bundle.py`).
- **Still open / future:** `.oxt` streaming & extensions.libreoffice.org listing;
  optional LibreOffice Base family and HTTP transport (see `TODO.md`).

## Locked decisions (don't relitigate)

- **Standard library only** — no `requests`, no SDK, no compiled wheels (must run in
  LibreOffice's bundled Python). Target **Python 3.8+** syntax (manifest gates
  `.oxt` install to LO ≥ 7.2).
- **Thin provider seam in `.oxt`** — `src/claude_client.py` (Anthropic Messages API)
  plus `src/providers.py` (`OpenAICompatibleClient`, duck-typed `send()` returning
  `ClaudeResult`, sharing `_post_json`). No heavy framework or ABC bloat.
- **Trigger via menu/toolbar/sidebar macros, NOT a Calc `=CLAUDE()` Add-In** (AI calls
  are slow/paid/non-deterministic — wrong fit for the recalc engine).
- **API key via Windows DPAPI** (`ctypes`, zero-dep), `ANTHROPIC_API_KEY` env-var
  override, never in JSON config, never hardcoded.
- **`src/` is the single source of truth.** `scripts/build_oxt.py` and
  `scripts/build_mcpb.py` copy from `src/` + `mcp/`; do not hand-edit `dist/`.
- **Per-module line cap:** keep every module under `mcp/loconn/` below **1,200 lines**
  (enforced by `tests/test_registry.py`; `core.py` is near the cap — split helpers
  before adding more to it).

## Repository layout

```text
mcp/
  libreoffice_mcp.py     # MCP PROTOCOL layer only: initialize/tools/prompts/instructions + stdin loop
  test_mcp_protocol.py   # offline stdio handshake + schema test
  loconn/                # server package (226 tools), runs under LO bundled Python
    registry.py          #   register() — ONE declaration site per tool + FEEDBACK_NOTE + import-time checks
    core.py              #   shared UNO machinery: connect ladder, _select_doc, _lock_controllers, _close_doc_safe, undo, errors
    pdf_rw.py / pdf_post.py # pure-stdlib PDF reader/writer, incremental updater, TTF embedder
    tools/<app>_<concern>.py # 17 modules: calc_{data,sheets,format,analysis},
                         #   writer_{text,structure,format,tables,compose},
                         #   shared_{lifecycle,properties,recovery,automation,forms,pdf}, impress, draw
mcpb/                    # Claude Desktop .mcpb manifest + Node.js cross-platform launcher (index.js)
.antigravity-plugin/     # Google Antigravity plugin manifest & README (+ root mcp_config.json)
.claude-plugin/          # Claude Code plugin & marketplace manifests (+ root .mcp.json)
.vscode/mcp.json         # VS Code / GitHub Copilot workspace MCP config
skills/                  # Bundled workflow skills (libreoffice-documents, libreoffice-spreadsheets)
src/                     # .oxt extension source (single source of truth)
  claude_client.py       # stdlib Anthropic Messages client (retries, errors, TLS)
  providers.py           # stdlib OpenAI-compatible client (Ollama, LM Studio, OpenRouter, OpenAI)
  calc_actions.py        # PURE Calc grid transform (prompt + tolerant JSON parse)
  writer_actions.py      # PURE Writer rewrite/generate + output cleaning
  uno_bridge.py          # UNO glue: connect (pipe/socket) + Calc/Writer/Impress/Draw helpers (shared with MCP)
  uno_ui.py              # AWT dialogs + off-UI-thread run_with_progress
  config.py/keystore.py  # JSON settings / DPAPI-encrypted API key
  connector.py           # registered ProtocolHandler component (menu/toolbar dispatch)
  sidebar_panel.py       # registered XUIElementFactory component (sidebar deck/panel)
  agent_acceptor.py      # registered XJob component (startup named-pipe UNO acceptor)
ext/                     # .oxt packaging: description.xml, META-INF/manifest.xml, Addons.xcu,
                         #   ProtocolHandler.xcu, Jobs.xcu, registry/.../{Sidebar,Factories}.xcu, icons/
scripts/                 # build_oxt.py, build_mcpb.py, stamp_version.py, gen_mcp_tools_doc.py,
                         #   test_mcpb_bundle.py, install_and_verify.ps1, run_integration.ps1,
                         #   run_acceptor_test.ps1, start_office_socket.ps1, make_icons.py, spike_*.py
tests/                   # offline unit suites + tests/integration/ live-LO integration tests
docs/                    # MCP-TOOLS.md (generated), ARCHITECTURE, BUILDING, CROSS-AGENT, DEVELOPMENT,
                         #   KNOWN-GAPS, SECURITY, PRIVACY, TEST-PLAN, UPSTREAMING, releases/
```

**Two entry points, one bridge.** Both the extension and the MCP server drive UNO
through `src/uno_bridge.py`. The extension calls it in-process; the MCP server
connects **pipe → socket → auto-launch** (`loconn/core.py`).

**Adding a tool** — write `tool_<name>(args)` in the module for its application and
concern under `mcp/loconn/tools/`, add its schema to that module's `TOOL_DEFS`
(all array properties MUST include `items`), and pass it to `register(...)` at the
bottom (`read_only=` for tools that do not mutate document content). `register()`
raises at **import time** on any mismatch and appends `FEEDBACK_NOTE` automatically.
Then regenerate `docs/MCP-TOOLS.md` with `python scripts/gen_mcp_tools_doc.py`.

**Packaging.** Registered components (`connector.py`, `sidebar_panel.py`,
`agent_acceptor.py`) live at the `.oxt` root; helper modules are bundled under
`pythonpath/claudeconn/`. **Build order matters:** `build_oxt.py` MUST run before
`build_mcpb.py` because `.mcpb` embeds the newest `.oxt` from `dist/`.

**Sidebar wiring is fragile — four files must agree** or the deck silently never
appears: `sidebar_panel.py` (`IMPL_NAME`), `Sidebar.xcu` (deck/panel + the
`private:resource/toolpanel/ClaudeSidebar/ClaudePanel` URL), `Factories.xcu`
(`ClaudeSidebar` → impl name), and `manifest.xml` (registers all three).

## Common commands (PowerShell, from repo root)

LibreOffice lives at `C:\Program Files\LibreOffice\program\` (`python.exe`, `soffice.exe`,
`unopkg.com`). Run UNO commands under **that** `python.exe` (it ships `uno`).

```powershell
# Offline unit tests (no key/network/office). Single test:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests.test_writer_actions.TestRewrite -v

# MCP protocol smoke test (no office) — verifies handshake, 226 tools, schemas, prompts, ping
& "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py

# Regenerate docs/MCP-TOOLS.md from live registry
& "C:\Program Files\LibreOffice\program\python.exe" scripts\gen_mcp_tools_doc.py

# Build both bundles (.oxt first!) and simulate Claude Desktop launch
python scripts\build_oxt.py
python scripts\build_mcpb.py
python scripts\test_mcpb_bundle.py --live

# Real-LibreOffice integration tests (isolated headless profile; run ONE at a time)
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_calc_uno.py
#   others: test_writer_uno.py, test_writer_inplace_uno.py, test_impress_uno.py,
#           test_draw_uno.py, test_rtl_forms_and_pdf_uno.py, test_perf_and_pdf_benchmark.py,
#           test_mcp_tools.py, test_mcp_tools_extended.py, demo_mcp_client.py,
#           test_calc_end_to_end.py (needs ANTHROPIC_API_KEY)

# Build + install .oxt into an isolated profile + verify dispatch/sidebar or named-pipe acceptor
powershell -ExecutionPolicy Bypass -File scripts\install_and_verify.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_acceptor_test.ps1

# Install into the REAL profile (fully restart LO to activate)
& "C:\Program Files\LibreOffice\program\unopkg.com" add --suppress-license -f dist\claude-connector-<version>.oxt
```

`docs/TEST-PLAN.md` is the full QA checklist (automated + manual GUI steps).

## Gotchas (hard-won — see docs/DEVELOPMENT.md + docs/KNOWN-GAPS.md)

- **Profile isolation uses the `UserInstallation` ENV VAR, not `-env:UserInstallation=`**
  — the CLI switch is silently dropped on some Windows builds and boots the user's
  real profile. The harnesses set `$env:UserInstallation` and verify isolation over UNO.
- **`getCurrentComponent()` returns None in headless/unfocused sessions** even with
  docs open — fall back to enumerating `desktop.getComponents()` (`_current_doc`).
- **Kill leftover HEADLESS test instances** with `Where MainWindowHandle -eq 0`;
  **never force-kill a GUI office** (`-ne 0`, unsaved work).
- **Windows GUI close race (`ListBox::Resize()` `0xc0000005`):** closing a visible GUI
  document via `doc.close(False)` on a URP worker thread triggers a `SolarMutex` race.
  Always use `_close_doc_safe(doc)` (asynchronous `.uno:CloseDoc` on the frame's
  dispatcher, with `doc.close(False)` fallback for headless/hidden docs).
- **Extensions activate on the NEXT LibreOffice start**, not the install-time one.
  Stale sidebar/menus: `unopkg remove … && add … && restart`.
- **Sidebar panels need `XSidebarPanel.getHeightForWidth` + a resize-listener relayout**
  — the parent window is 0×0 at creation.
- **Cursor:** `cursor.collapseToEnd()` after each `insertString`/`insertControlCharacter`,
  or multi-line inserts reverse. **`setDataArray`** needs an exact-shape 2-D array and
  rejects `None` — coerce `None`/JSON-null → `""`.
- **`getFormulaArray()` prefixes numeric-looking TEXT with `'`** — drop the marker
  only when the remainder parses as a number (`_clean_cell`).
- **Bulk range writes are NOT undoable.** `setDataArray`/`setFormulaArray` register an
  undo entry that does not restore prior contents; call `checkpoint_document` first.
- **UNO layout props are 1/100 mm**; LibreOffice round-trips through twips (±1–2).
- **A module's own `TOOL_DEFS` shadows the registry's** under `from ..core import *` —
  anything that needs EVERY tool must import `registry.TOOL_DEFS` explicitly.
- **Every cursor parked at an insert point rides to the END of the inserted text** —
  select backwards (`goLeft(len_utf16, True)`) to format a just-inserted run.
  `setAllPropertiesToDefault()` does NOT drop a list — set `NumberingStyleName = ""`.
- **Network calls in `.oxt` run OFF the UI thread** (`uno_ui.run_with_progress`);
  document reads/writes stay on the main thread.

## Working style here

- Public remote: `origin` → `github.com/swe-sanad/LibreOffice-MCP` (push with
  the `swe-sanad` gh account). Commit at feature boundaries with Conventional
  Commit messages; keep `CHANGELOG.md` current. Work lands on `master`.
- **Releasing:** `python scripts/stamp_version.py <v>` stamps all **6** version
  files (`mcp/libreoffice_mcp.py`, `mcpb/manifest.json`, `ext/description.xml`,
  `.antigravity-plugin/plugin.json`, `.claude-plugin/plugin.json`,
  `.claude-plugin/marketplace.json`), then run `python scripts/gen_mcp_tools_doc.py`,
  update `CHANGELOG.md` + `docs/releases/v<version>.md`, commit, and push a `v*`
  tag — `.github/workflows/release.yml` rebuilds both bundles and attaches them
  to the GitHub Release.
- Don't re-add the extension to the user's real profile or restart their LibreOffice
  without saying so — they may have unsaved work.
- After a real bug/lesson, capture it in project memory and `docs/KNOWN-GAPS.md`.
