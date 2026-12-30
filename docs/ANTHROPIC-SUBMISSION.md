# Anthropic desktop-extension directory — submission dossier

Everything needed to file at **https://clau.de/desktop-extention-submission**.
Copy-paste the answers; the checklist at the bottom tracks the few steps only a
human (you) can do.

## Form answers

| Field | Answer |
|---|---|
| Extension name | LibreOffice Connector |
| Bundle (the file the form asks you to UPLOAD) | `dist/libreoffice-connector-0.13.1.mcpb` — also attached to the latest release: https://github.com/swe-sanad/LibreOffice-MCP/releases/latest |
| One-line description | Drive LibreOffice from Claude: read/write Calc, Writer, Impress & Draw docs, tables, styles, charts, macros, PDF inspection/rendering, and window screenshots — 226 tools. Auto-launches LibreOffice. |
| Long description | Connects Claude to a running (or auto-launched) LibreOffice via the UNO API. 226 tools: document lifecycle, Calc data/formulas/formatting/charts/pivots/validation/one-shot tables, Writer in-place editing/styles/tables/one-shot document composition, an Impress presentation family, a Draw vector-drawing family, zero-dependency PDF post-processing/inspection/page rendering, embedded Basic/Python macros, saved-file XML inspection, real window screenshots, and a raw UNO escape hatch. Requires a local LibreOffice installation — the server runs under LibreOffice's own bundled Python, so there are no other dependencies and no telemetry. |
| Category | Productivity |
| Platforms | Windows (full), macOS/Linux (all tools except `lo_screenshot`; `render_pdf_pages` works cross-platform) |
| Author / contact | Sanad Arousi · sanad.arousi@gmail.com |
| Homepage / repository | https://github.com/swe-sanad/LibreOffice-MCP |
| License | MIT (open source) — relicensed from MPL-2.0 for directory compliance |
| Privacy policy URL | https://github.com/swe-sanad/LibreOffice-MCP/blob/master/docs/PRIVACY.md |
| Icon | `icon.png` (bundled in the .mcpb) |
| Test credentials | None needed — no accounts, no API keys. Reviewer needs a local LibreOffice install (free, libreoffice.org). |

## Form-requirement compliance (the form's stated criteria)

| Requirement | Status |
|---|---|
| Publicly available on GitHub | ✓ `swe-sanad/LibreOffice-MCP` |
| MIT licensed | ✓ (relicensed in v0.6.1, SPDX headers throughout) |
| Built with Node.js | ✓* the bundle's entry point is a Node launcher (`index.js`, `server.type: node`); it hands stdio to the actual server, which must run under LibreOffice's bundled Python because only that interpreter ships the `uno` API module. Disclose this honestly in the form — it is an architectural necessity of driving LibreOffice, not an attempt to dodge the criterion. |
| Valid manifest.json, author → GitHub profile | ✓ `author.url: https://github.com/swe-sanad` |

## Reviewer test instructions (paste into the form)

1. Install LibreOffice (any 24.8+; default path is fine).
2. Install the `.mcpb` — the configure dialog needs **no input** for a default
   LibreOffice installation (the launcher auto-detects the bundled Python; the
   optional path field exists for unusual install locations).
3. No other setup: the server **auto-launches LibreOffice** on first tool use.
4. Smoke test: ask Claude — "create a new spreadsheet, write a 3×3 multiplication
   table into A1:C3, bold the first row, then export to PDF with `verify=true`
   (or take a screenshot of the window on Windows)."
   Expected: LibreOffice opens, the data and formatting appear, and PDF audit /
   window screenshot succeeds.
5. `lo_status` reports the connection; `LO_AUTOSTART=0` disables auto-launch.

## Security notes for the review

- Local-only: the server talks to LibreOffice over localhost UNO; it makes **no
  network connections** (stdlib-only Python package under `mcp/libreoffice_mcp.py`
  and `mcp/loconn/`).
- The agent can do what the user can do in LibreOffice — including running
  document macros via `run_macro`/`run_python_macro` and executing Python via
  `uno_exec`. These are first-class, documented tools (the escape hatch is the
  point of the product), surfaced to the model with clear descriptions so Claude
  requests them explicitly.
- No credentials handled; nothing written outside user-chosen paths and normal
  LibreOffice documents.

## Pre-flight checklist

- [x] `.mcpb` builds and installs (`scripts/build_oxt.py` then `scripts/build_mcpb.py`; automated on GitHub Releases)
- [x] `manifest.json` carries `privacy_policies`, icon, repository, license
- [x] Privacy policy published in-repo (HTTPS URL above)
- [x] Auto-launch verified from a cold start (no setup for the reviewer)
- [ ] **You**: verify the latest `.mcpb` installs in YOUR Claude Desktop (Settings ▸
      Extensions ▸ drag the file) and the smoke test passes end to end
- [ ] **You**: submit the form at https://clau.de/desktop-extention-submission
      (requires being signed in; directory currently targets Team/Enterprise)
- [ ] Optional polish before filing: a 60-second demo GIF in the README (reviewers
      love it), and GitHub Pages for a prettier privacy-policy URL
      (Settings ▸ Pages ▸ deploy from `master /docs`, then use
      `https://swe-sanad.github.io/LibreOffice-MCP/PRIVACY`)
