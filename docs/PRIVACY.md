# Privacy Policy — LibreOffice MCP

*Updated: 2026-12-30 · Contact: sanad.arousi@gmail.com*

**LibreOffice MCP** (`libreoffice-connector`) consists of a **local MCP server**
(drives LibreOffice on your machine) and an optional **LibreOffice `.oxt`
extension** (calls Anthropic's Claude API or a user-configured OpenAI-compatible
endpoint from inside LibreOffice). This policy covers both.

## The short version

Everything runs **on your machine**. The project has **no servers, no accounts,
no telemetry, no analytics, and no data collection of any kind**.

## The MCP server (`libreoffice-connector`)

- Communicates only between your MCP client (e.g. Claude Desktop, Claude Code,
  Google Antigravity, VS Code Copilot) and your local LibreOffice, over
  **localhost** (a local UNO named pipe or loopback socket). The server code
  itself never opens a connection to the internet.
- Document contents are read or modified only when the connected AI client
  invokes a tool, and go only to that client — which you configured and control.
  What that client does with data you send it is governed by that client's own
  privacy policy (for Claude, see anthropic.com/legal/privacy).
- `lo_screenshot` (Windows) captures the LibreOffice window on explicit tool
  call, and `render_pdf_pages` / `inspect_pdf` render or inspect local PDFs;
  files are written only to local paths you specify.
- No usage data, crash reports, or identifiers are collected or transmitted by
  this project. The server writes diagnostic logs only to its local stderr.

## The LibreOffice extension (`.oxt`, optional)

- Sends the text/cells **you explicitly select** (plus your instruction) directly
  to the LLM endpoint **you configured** — either the **Anthropic API** over TLS
  (default) or a custom **OpenAI-compatible** endpoint (such as local Ollama /
  LM Studio, or a cloud provider). No other document content is transmitted, and
  nothing is sent without an explicit user action.
- Your API key is stored locally and is never written to `config.json`. On
  Windows it is encrypted per-user at rest with **DPAPI** (`apikey.dpapi`); on
  macOS/Linux it falls back to a `0600` base64-encoded file (`apikey.plain` —
  not encrypted; prefer the `ANTHROPIC_API_KEY` env var or a local provider like
  Ollama there). The key is sent only to your configured provider endpoint
  (`x-api-key` for Anthropic, `Authorization: Bearer` for OpenAI-compatible).

## Open source

The complete source is available at
https://github.com/swe-sanad/LibreOffice-MCP (MIT) — every claim above is
verifiable in code.

## Changes

Changes to this policy are made in the public repository with full git history.
