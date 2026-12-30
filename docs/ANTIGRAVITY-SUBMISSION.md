# Google Antigravity Plugin Marketplace — Submission Dossier

Everything needed to submit **LibreOffice Connector** via the official [Antigravity Marketplace partner intake form](https://forms.gle/2EX5RFYPoJe1UgxR9) (per [antigravity.google/docs/build-plugins](https://antigravity.google/docs/build-plugins)).

## Form Answers

| Field | Answer |
| --- | --- |
| Plugin name (`name`) | `libreoffice-connector` |
| Display name (`displayName`) | `LibreOffice Connector` |
| Version | `0.13.1` |
| Short description | Drive LibreOffice Calc, Writer, Impress, and Draw with 226 local MCP tools for data, styling, charts, macros, PDF inspection/rendering, and screenshots. Auto-launches LibreOffice. |
| Repository URL | `https://github.com/swe-sanad/LibreOffice-MCP` |
| Homepage URL | `https://github.com/swe-sanad/LibreOffice-MCP` |
| License | `MIT` |
| Author | Sanad Arousi (`https://github.com/swe-sanad`) |
| Bundled components | 1 local `stdio` MCP server (`mcp_config.json` -> `mcpb/index.js` -> `mcp/libreoffice_mcp.py`, 226 tools) + 2 skills (`libreoffice-documents`, `libreoffice-spreadsheets`) |
| Logo | `assets/logo.png` (512×512 RGBA PNG, bundled in repo) |
| Surface compatibility | Antigravity App, Antigravity CLI, Antigravity IDE / IDE extensions (local-only; requires local LibreOffice — not for headless Remote Agents) |
| Platforms | Windows (full), macOS & Linux (all tools except Windows-only `lo_screenshot`; `render_pdf_pages` works cross-platform) |
| Credentials / OAuth | None required (100% local UNO automation, zero network calls, zero telemetry) |
| Privacy policy | `https://github.com/swe-sanad/LibreOffice-MCP/blob/master/docs/PRIVACY.md` |

## Reviewer Test Instructions

1. Install LibreOffice (24.8+ recommended, default install path) and ensure Node.js is on `PATH`.
2. Install the plugin (`agy plugin install swe-sanad/LibreOffice-MCP` or via Marketplace card). No configuration variables or API keys are needed.
3. Smoke test prompt:
   > Create a new Calc spreadsheet, write a 3×3 multiplication table into `A1:C3`, bold row 1, and verify the result.
4. Expected behavior: the MCP server auto-launches LibreOffice on first tool use, populates and formats the sheet, and `lo_status` reports the active UNO connection (`export_document(verify=true)` / `inspect_pdf` / `render_pdf_pages` verify output cross-platform; `lo_screenshot` captures the window on Windows).

## Pre-Flight Checklist

- [x] `.antigravity-plugin/plugin.json` conforms to `https://antigravity.google/schemas/v1/plugin.json`
- [x] `.antigravity-plugin/README.md` provides pre-install documentation
- [x] `mcp_config.json` uses cross-platform `node` + `${PLUGIN_ROOT}/mcpb/index.js` with zero hardcoded paths
- [x] `assets/logo.png` is a bundled 512×512 square PNG
- [x] `skills/libreoffice-documents/SKILL.md` and `skills/libreoffice-spreadsheets/SKILL.md` match folder names and frontmatter rules
- [x] `scripts/stamp_version.py` keeps `.antigravity-plugin/plugin.json`, `.claude-plugin/plugin.json`, and `.claude-plugin/marketplace.json` in sync on release
- [x] Commit & push changes to `master` on GitHub
- [x] `agy plugin validate .` passes with 0 errors (only the expected multi-tool `.mcp.json` notice; server key `lo` keeps all 226 tool names under the 64-char limit)
- [ ] Submit the repository at https://forms.gle/2EX5RFYPoJe1UgxR9
