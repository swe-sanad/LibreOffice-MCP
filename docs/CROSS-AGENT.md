# Cross-agent use & portability

The MCP server is a plain **stdio JSON-RPC 2.0 MCP server** with nothing
Claude-specific in the protocol layer, so any MCP-capable client can drive it —
not just Claude Desktop / Claude Code. Verified portability traits:

- `initialize` echoes the client's requested `protocolVersion` (falls back to
  `2024-11-05`), so newer/stricter clients aren't rejected.
- Declares standard `tools` and `prompts` capabilities (`start_document`,
  `review_document`, `finish_document`) plus `instructions` — no sampling or
  bespoke protocol methods.
- Standard library only, lazy `uno` import (`tools/list` works with no office
  running), and stdout kept clean (logs → stderr).
- Cross-platform Node launcher ([`mcpb/index.js`](../mcpb/index.js)) auto-detects
  LibreOffice's bundled Python on Windows, macOS, and Linux, and works both from
  an extracted `.mcpb` bundle **and** directly from a repo checkout.

## Native plugin / bundle installs

- **Google Antigravity** (uses `.antigravity-plugin/` + `mcp_config.json` + `skills/`):
  ```sh
  agy plugin install swe-sanad/LibreOffice-MCP
  ```
- **Claude Code** (uses `.claude-plugin/` + `.mcp.json` + `skills/`):
  ```text
  /plugin marketplace add swe-sanad/LibreOffice-MCP
  /plugin install libreoffice-connector@libreoffice-connector-marketplace
  ```
- **Claude Desktop:** Download `libreoffice-connector-<version>.mcpb` from
  [GitHub Releases](https://github.com/swe-sanad/LibreOffice-MCP/releases/latest)
  and open it in **Settings ▸ Extensions**.
- **GitHub Copilot in VS Code:** This repo ships a workspace config at
  `.vscode/mcp.json` registering `libreoffice` via `node ${workspaceFolder}/mcpb/index.js`:
  ```json
  {
    "servers": {
      "libreoffice": {
        "type": "stdio",
        "command": "node",
        "args": ["${workspaceFolder}/mcpb/index.js"],
        "env": { "LO_UNO_PORT": "2002", "LO_TOOLS": "full" }
      }
    }
  }
  ```

## Generic MCP client configs (Codex, Cursor, Windsurf, Zed, …)

Either invoke `node <repo>/mcpb/index.js` (auto-detects LibreOffice's Python on
Windows/macOS/Linux; set `LIBREOFFICE_PYTHON` if installed in a custom path), or
point directly at LibreOffice's bundled Python (`.../LibreOffice/program/python.exe`
on Windows, `/Applications/LibreOffice.app/Contents/Resources/python` on macOS,
`/usr/bin/python3` with `python3-uno` on Linux).

**Codex CLI** — `~/.codex/config.toml`:
```toml
[mcp_servers.libreoffice]
command = "node"
args = ["<repo>/mcpb/index.js"]
```

**Cursor / Windsurf / generic `mcpServers` JSON:**
```json
{
  "mcpServers": {
    "libreoffice": {
      "command": "node",
      "args": ["<repo>/mcpb/index.js"],
      "env": { "LO_UNO_PORT": "2002" }
    }
  }
}
```

## Opportunities for expansion

> **Open for macOS / Linux / non-Claude testing & contributions.**

1. **Tested per-client config matrix.** Expand the snippets above into a
   community-verified matrix (Codex, Cursor, Windsurf, Zed, OpenCode, Goose, …)
   with exact config locations and client-specific quirks.
2. **macOS / Linux `uno`-Python discovery verification.** Confirm auto-detection
   across Homebrew/DMG installs on macOS and Snap/Flatpak/distro packages on Linux.
3. **Optional Streamable-HTTP / SSE transport.** stdio already covers local
   clients; add an optional HTTP transport if remote or browser-based clients
   require it.
4. **Two-content-block result check.** `tools/call` returns two content blocks
   (a human summary line + the JSON payload). Valid MCP, though worth verifying
   every client renders/parses 2-block responses cleanly.
5. **Per-agent capability notes.** Capture tool-count/name-length limits (for
   example, Antigravity's 64-character namespaced tool-name limit is why
   `mcp_config.json` uses the short server key `lo`).

Contributions welcome: test on your platform/agent and open an issue or PR at
`https://github.com/swe-sanad/LibreOffice-MCP`.
