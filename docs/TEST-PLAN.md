# Test Plan / QA Handoff — LibreOffice MCP

A self-contained checklist for an agent (or human) to verify the whole project on
a Windows machine with LibreOffice installed. Two deliverables are covered:

1. **The MCP server** (`mcp/` + `mcpb/` + `.antigravity-plugin/` + `.claude-plugin/`)
   — lets any MCP client drive LibreOffice across **226 tools** (Calc, Writer,
   Impress, Draw, PDF inspection/rendering, macros, diagnostics).
2. **The `.oxt` extension** (`src/` + `ext/`) — embeds AI actions into Calc &
   Writer (menu / toolbar / Tools ▸ Add-Ons / Sidebar) plus the startup
   named-pipe agent-acceptor.

> Nothing here is destructive to the user's documents, **except** that some steps
> ask you to restart LibreOffice — make sure the user has saved their work first,
> and **never force-kill a GUI LibreOffice** (see Cleanup).

---

## 0. Environment & prerequisites

| Thing | Typical Windows location |
|---|---|
| Repo root | `<repo>` (cloned from `https://github.com/swe-sanad/LibreOffice-MCP`) |
| LibreOffice | 24.8+ (verified on 25.2.3.2 & 26.2.6.3), `C:\Program Files\LibreOffice\program\` |
| Bundled Python | `C:\Program Files\LibreOffice\program\python.exe` |
| `unopkg` | `C:\Program Files\LibreOffice\program\unopkg.com` |
| API key (for LIVE `.oxt` API tests only) | env var `ANTHROPIC_API_KEY` (not required for MCP or offline tests) |

Run all commands from the **repo root** in **PowerShell**. Adjust paths if
LibreOffice is installed elsewhere.

Which tests need an API key?
- **No key needed:** offline unit tests, MCP protocol test, `.mcpb` bundle test,
  all UNO integration tests, `install_and_verify.ps1`, `run_acceptor_test.ps1`.
- **Key needed:** `scripts/spike_http.py`, `tests/integration/test_calc_end_to_end.py`,
  and a manual live "Transform" in the GUI (unless using local Ollama).

---

## 1. Automated tests (no API key, no GUI)

### 1a. Offline unit suite
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
```
Covers the Claude & OpenAI-compatible clients, Calc/Writer transform logic,
config + Windows DPAPI keystore round-trip, tool registry & schema parity,
global-name resolution, form controls, pure-stdlib PDF post-processing &
inspection, Safe Mode / `_close_doc_safe`, agent feedback directives, and doc
sync guards.

### 1b. MCP protocol smoke test (no office)
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py
```
PASS = `MCP handshake ok; tools/list has 226 tools (...); prompts ok; ping ok.`

### 1c. Bundle build & simulation (`.oxt` + `.mcpb`)
```powershell
python scripts\build_oxt.py
python scripts\build_mcpb.py
python scripts\test_mcpb_bundle.py
python scripts\test_mcpb_bundle.py --live
```
Verifies the `.mcpb` extracts cleanly, `node index.js` discovers LibreOffice's
bundled Python, advertises all 226 tools, embeds the `.oxt`, and connects to
LibreOffice (`--live`).

### 1d. Real-LibreOffice UNO integration tests (headless, isolated profile)
Each spins up its own throwaway headless LibreOffice (isolated via
`$env:UserInstallation` and `LO_UNO_PIPE=0`), runs, and tears down. Run them
**one at a time** (each takes ~15–120 s). Expect `EXIT: 0` for each:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_calc_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_writer_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_writer_inplace_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_impress_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_draw_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_rtl_forms_and_pdf_uno.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_perf_and_pdf_benchmark.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_mcp_tools.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\demo_mcp_client.py
```
- `test_calc_uno` / `test_writer_uno` — core `uno_bridge` selection & edit paths.
- `test_writer_inplace_uno` — in-place Writer editing, inline markup, `writer_page_map`.
- `test_impress_uno` — 19 Impress tools (slides, layouts, bullets, notes, tables, charts, transitions, animations, PDF & PNG/SVG export).
- `test_draw_uno` — 7 Draw tools (pages, shapes, text boxes, images, connectors).
- `test_rtl_forms_and_pdf_uno` — Writer table-cell `AS_CHARACTER` form controls, `.ott` save, Arabic PDF `/Lang` + `/R2L` + RTL `/Annots` + `/AcroForm` font embedding, `_close_doc_safe`.
- `test_perf_and_pdf_benchmark` — `writer_build_document`, `calc_write_table`, `batch(compact=true)`, `inspect_pdf`, `render_pdf_pages`, and UNO timing benchmarks.
- `test_mcp_tools` / `demo_mcp_client` — core MCP JSON-RPC round-trip against live LibreOffice.

### 1e. Extension build + install + registration + named-pipe acceptor (isolated profile)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_and_verify.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_acceptor_test.ps1
```
`install_and_verify.ps1` builds the `.oxt`, installs into an isolated profile,
performs a warm-up boot, and confirms `Transform`, `Settings`, and the Sidebar
factory resolve. `run_acceptor_test.ps1` verifies flag-free named-pipe connect
and clean office self-exit.

---

## 2. Extension — manual GUI checks (needs a human looking at the screen)

After installing `dist/claude-connector-<version>.oxt`, fully restart
LibreOffice (close all windows **and** exit any tray Quickstarter).

Checklist (open a Calc sheet, then a Writer doc):

- [ ] **Menu bar** shows a top-level **Claude** menu with Transform, quick actions
      (Summarize, Translate, Fix Grammar & Spelling, Generate Formula, Explain
      Range), and *Settings…*.
- [ ] **Tools ▸ Add-Ons** shows the same entries.
- [ ] A **toolbar button** is present.
- [ ] **Sidebar**: right-edge icon strip has a **Claude** icon opening the
      **Claude** deck/panel (render confirmed in Calc & Writer).
- [ ] **Claude ▸ Settings…** opens the provider/model/key dialog (Anthropic or
      OpenAI-compatible) → Save → `"Settings saved."`.
- [ ] **Calc transform / Writer rewrite / Writer generate** work end-to-end
      *(needs API key or local Ollama)*, and dismissing the progress dialog
      cancels cleanly.
- [ ] Error-handling checks: missing API key, oversized selection (>5,000 cells),
      disjoint multi-range selection.

---

## 3. Live end-to-end Claude API call (needs `ANTHROPIC_API_KEY`)

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
& "C:\Program Files\LibreOffice\program\python.exe" scripts\spike_http.py
powershell -ExecutionPolicy Bypass -File scripts\run_integration.ps1 -Test tests\integration\test_calc_end_to_end.py
```
Without a key both **SKIP** (exit 2) cleanly.

---

## 4. MCP server — live client smoke test

Connect via any supported client:
- **Google Antigravity:** `agy plugin install swe-sanad/LibreOffice-MCP`
- **Claude Code:** `/plugin marketplace add swe-sanad/LibreOffice-MCP` then `/plugin install libreoffice-connector@libreoffice-connector-marketplace`
- **Claude Desktop:** open `dist/libreoffice-connector-<version>.mcpb`
- **VS Code Copilot:** open the repo workspace (`.vscode/mcp.json`)

The server connects **pipe → socket → auto-launch** automatically (no manual
`start_office_socket.ps1` required unless `LO_AUTOSTART=0` and no `.oxt` is
installed). Smoke test prompts:
- *"Check `lo_status` and `lo_health`."*
- *"Create a new Calc spreadsheet, use `calc_write_table` to build a 3×3 multiplication table, and export to PDF with `verify=true`."*
- *"Build a 2-section Writer report with `writer_build_document`, export to PDF, and run `inspect_pdf` and `render_pdf_pages`."*

---

## 5. Cleanup & gotchas

- **Kill leftover HEADLESS test instances** (safe — never touches GUI windows):
  ```powershell
  Get-Process -Name soffice, soffice.bin -EA SilentlyContinue |
    Where-Object { $_.MainWindowHandle -eq 0 } |
    ForEach-Object { Stop-Process -Id $_.Id -Force }
  ```
- **Never force-kill a GUI LibreOffice** (`MainWindowHandle -ne 0`) — unsaved work.
- **Safe Mode:** If repeated crashes trigger LibreOffice's Safe Mode dialog,
  `lo_health` reports it; dismiss the dialog and run
  `lo_recover(action="clear_safe_mode")` if a stale marker remains.
- **Duplicate MCP servers:** Avoid running two MCP registrations against the same
  port `2002` simultaneously (e.g. both a manual config and a marketplace plugin).
- **XCU changes need a clean re-register:** `unopkg remove com.swepioneers.libreoffice-claude-connector`,
  then `unopkg add --suppress-license dist\claude-connector-<version>.oxt`, and restart.

---

## 6. Status: verified vs. known limits

- **Verified automatically (LO 25.2.3.2 & LO 26.2.6.3):** offline unit suite,
  226-tool MCP protocol + schema checks, Calc/Writer/Impress/Draw/RTL-forms/PDF
  UNO integration suites, `.oxt` dispatch + Sidebar factory + named-pipe acceptor.
- **Known limits:**
  - `lo_screenshot` is Windows-only (`render_pdf_pages` works cross-platform).
  - Non-Windows `.oxt` API key storage falls back to a `0600` base64 file
    (`apikey.plain`, not encrypted — prefer `ANTHROPIC_API_KEY` or local Ollama).
  - `tests/integration/test_mcp_tools_extended.py` still contains legacy private-helper
    imports from before the `v0.9.8` package split (tracked in `docs/KNOWN-GAPS.md`).
