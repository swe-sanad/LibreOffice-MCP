# Building the bundles

The connector ships as two installable bundles, both attached to every
[GitHub Release](https://github.com/swe-sanad/LibreOffice-MCP/releases):

| File | What it is | Installs into |
|------|-----------|---------------|
| `libreoffice-connector-<version>.mcpb` | MCP Bundle — the MCP server (`mcp/` + `mcp/loconn/`), Node launcher, Python helpers, and embedded `.oxt` | Claude Desktop (Extensions) |
| `claude-connector-<version>.oxt` | LibreOffice extension — the in-app `Claude` menu, Sidebar panel, and startup named-pipe agent-acceptor | LibreOffice (Extension Manager) |

Most people just grab these from the release (or install the repo directly as a
plugin in **Google Antigravity** / **Claude Code**). If you'd rather build them
yourself — to audit exactly what you install — it takes two commands.

> Using the server from **Google Antigravity**, **Claude Code**, **VS Code
> Copilot**, **Codex**, **Cursor**, or **Windsurf**? See
> [`docs/CROSS-AGENT.md`](CROSS-AGENT.md).

## Prerequisites

- **Python 3.8+** on `PATH`. That's it. The build scripts are **standard-library
  only** — no `pip install`, no `npm`, no LibreOffice needed to *build*.
  (Node and LibreOffice are only needed at *run* time, by the bundles.)
- Works on Windows, macOS, and Linux.

Everything below is run from the repository root.

> **Order matters:** always run `build_oxt.py` **before** `build_mcpb.py`,
> because `build_mcpb.py` embeds the newest `.oxt` from `dist/` inside the
> `.mcpb` archive.

## 1. Build the LibreOffice extension (`.oxt`)

```sh
python scripts/build_oxt.py
# -> dist/claude-connector-<version>.oxt
```

It assembles the `ext/` config (`Addons.xcu`, `Jobs.xcu`, `Sidebar.xcu`,
`Factories.xcu`, `ProtocolHandler.xcu`, `description.xml`, `META-INF/manifest.xml`,
icons) plus the 3 registered UNO components (`connector.py`, `sidebar_panel.py`,
`agent_acceptor.py`) and the `claudeconn` helper package from `src/`. Install
with **LibreOffice → Tools → Extension Manager → Add**, or:

```sh
unopkg add dist/claude-connector-<version>.oxt
```

## 2. Build the MCP bundle (`.mcpb`)

```sh
python scripts/build_mcpb.py
# -> dist/libreoffice-connector-<version>.mcpb
```

It zips `manifest.json`, the Node launcher `index.js`, the MCP protocol server
(`mcp/libreoffice_mcp.py`), the entire `mcp/loconn/` package (registry, core,
PDF reader/writer & post-processor, and all 17 tool modules under
`mcp/loconn/tools/`), its `src/` helpers (`src/uno_bridge.py`,
`src/calc_actions.py`, `src/writer_actions.py`), the freshly built
`ext/claude-connector-<version>.oxt`, the icon, `LICENSE`, and the generated
`docs/MCP-TOOLS.md`. Install by opening it in **Claude Desktop → Settings →
Extensions**.

## Versioning

A single version string is shared by the server, both bundles, and all plugin
manifests. Keep all **6** files in lockstep with:

```sh
python scripts/stamp_version.py 0.13.1
```

which rewrites:
- `mcp/libreoffice_mcp.py` (`SERVER_VERSION`)
- `mcpb/manifest.json`
- `ext/description.xml`
- `.antigravity-plugin/plugin.json`
- `.claude-plugin/plugin.json`
- `.claude-plugin/marketplace.json`

The release CI (`.github/workflows/release.yml`) also runs `stamp_version.py`
and `gen_mcp_tools_doc.py` automatically with the **git tag** version so a
`v0.13.1` tag always produces matching `…-0.13.1.mcpb` / `…-0.13.1.oxt` assets.

## Verifying a downloaded release artifact

Both files are ordinary ZIPs — inspect them without installing:

```sh
unzip -l libreoffice-connector-<version>.mcpb
unzip -l claude-connector-<version>.oxt
```

To confirm a release matches this source, `stamp_version.py <that version>`,
rebuild, and compare the **file lists** (`unzip -l`). Note the archives are
*not* byte-identical to the release assets — ZIP entries carry build
timestamps — so compare contents, not checksums.

For an end-to-end check that the bundle actually launches (needs **Node** and
**LibreOffice** installed):

```sh
python scripts/test_mcpb_bundle.py          # handshake: initialize + tools/list
python scripts/test_mcpb_bundle.py --live    # also drives lo_status against LibreOffice
```

## Cutting a release (maintainer)

1. `python scripts/stamp_version.py X.Y.Z`
2. Regenerate the tool reference: `python scripts/gen_mcp_tools_doc.py`.
3. Update `CHANGELOG.md` and write release notes in `docs/releases/vX.Y.Z.md`.
4. Run offline tests (`unittest` + `mcp/test_mcp_protocol.py`) and build check (`build_oxt.py` + `build_mcpb.py`).
5. Commit, tag (`git tag -a vX.Y.Z -m "vX.Y.Z"`), and push `master` + the tag
   (or `gh release create vX.Y.Z --notes-file docs/releases/vX.Y.Z.md`).
6. Pushing the `v*` tag triggers `.github/workflows/release.yml`, which builds
   the `.oxt` + `.mcpb` and attaches them to the GitHub Release.

`dist/` is git-ignored — built bundles never get committed; they live only on
the release.
