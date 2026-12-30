<!-- SPDX-License-Identifier: MIT -->
# Contributing

Thanks for wanting to help! **LibreOffice-MCP** bridges AI agents and
**LibreOffice** — a stdlib-only MCP server (**226 tools** across Calc, Writer,
Impress, Draw, and shared/PDF/diagnostics) plus an in-app `.oxt` extension. It's
MIT licensed, standard-library-only, and welcomes contributions of every size.

## Ways to contribute

- **Add or enhance an MCP tool** — check [TODO.md](TODO.md) and open GitHub
  Issues for current priorities (e.g. Base support, HTTP transport, named list
  styles, edge-case fixes).
- **Fix a bug** or sharpen an error message / schema / edge case.
- **Improve docs or skills** — the README, tool descriptions, workflow skills
  (`skills/`), or cross-agent setup recipes (`docs/CROSS-AGENT.md`).
- **Test on macOS / Linux** — most live testing so far is Windows; cross-platform
  reports and fixes are very valuable (`lo_screenshot` is Windows-only today;
  `render_pdf_pages` works cross-platform).
- **Help ship Rung 1 / Rung 2** — a GUI toggle for the agent-acceptor (instead
  of `CLAUDE_AGENT_ACCEPTOR=0`) and the extensions.libreoffice.org listing. See
  [docs/UPSTREAMING.md](docs/UPSTREAMING.md).

Open an issue before starting something big so we don't double-build.

## Ground rules

- **License:** MIT. Put `# SPDX-License-Identifier: MIT` at the top of new files.
- **Standard library only** for the MCP server and the `.oxt` clients — they run
  under LibreOffice's **bundled Python**, which has no `pip`. No third-party deps.
- **Lazy UNO:** never `import uno` at module top level in the server; import it
  inside the function (so `tools/list` and offline tests work with no office running).
- **Module size cap:** keep every module under `mcp/loconn/` below **1,200 lines**
  (enforced by `tests/test_registry.py` so the server never turns back into a monolith).
- **Naming:** tools are `snake_case` with a `calc_` / `writer_` / `impress_` /
  `draw_` prefix, or a neutral name for cross-cutting tools. Descriptions in
  `TOOL_DEFS` are concise (one line; `registry.register()` appends `FEEDBACK_NOTE`
  automatically at registration time).
- **Complete JSON Schemas:** every `array` parameter must specify `items` (strict
  MCP clients reject/mangle bare `{"type": "array"}` schemas).
- **Errors** should name the exception type and, for sheet-resolution failures,
  list the real sheet names (see `_resolve_sheet`). The `sheet` param already
  accepts a 0-based index, an exact name, or the English token of a bilingual
  `english | عربي` tab — reuse `_resolve_sheet`, don't re-implement.

## Dev setup

Everything runs under LibreOffice's own interpreter (no venv, no pip):

```text
Windows:  C:\Program Files\LibreOffice\program\python.exe
macOS:    /Applications/LibreOffice.app/Contents/Resources/python
Linux:    /usr/bin/python3   (needs the python3-uno package)
```

Confirm it works:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" --version
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the deeper workflow (the
"LibreOffice caches Python modules" gotcha, isolated-profile testing, etc.).

## Add an MCP tool — the recipe

The server is a modular package under [`mcp/loconn/`](mcp/loconn/).
[`mcp/libreoffice_mcp.py`](mcp/libreoffice_mcp.py) is the thin JSON-RPC protocol
layer only; tools live in **17 domain modules** under
[`mcp/loconn/tools/`](mcp/loconn/tools/) (`calc_{data,sheets,format,analysis}.py`,
`writer_{text,structure,format,tables,compose}.py`,
`shared_{lifecycle,properties,recovery,automation,forms,pdf}.py`, `impress.py`,
`draw.py`).

Adding a tool is three local edits in the matching module, plus regenerating docs:

**1. Write the handler** (`tool_<name>(args)`) in the appropriate module under
`mcp/loconn/tools/`. Return a JSON-serializable dict and import `uno`/UNO types
lazily:

```python
def tool_calc_recalculate(args):
    doc = _require_calc()
    hard = bool(args.get("hard", True))
    if hard:
        doc.calculateAll()
    else:
        doc.calculate()
    return {"recalculated": "all" if hard else "dirty"}
```

Common helpers from `mcp/loconn/core.py`: `_require_calc()`, `_require_writer()`,
`_require_impress()`, `_require_draw()`, `_current_doc()`, `_select_doc(args)`,
`_resolve_sheet(doc, args.get("sheet"))`, `_lock_controllers(doc)`,
`_hex_color(...)`, `_uno_enum(type, value)`, `_uno_struct(type)`, `_pv(name, value)`.

**2. Declare its schema in that module's `TOOL_DEFS` list** and register it in
the single `register(...)` call at the bottom of the module. Reuse `_schema(...)`
and shared fragments (`_RANGE`, `_SHEET`, `_BOOL`, `_INT`, `_STR`, `_NUM`, `_GRID`):

```python
TOOL_DEFS = [
    ...
    {"name": "calc_recalculate",
     "description": "Force a recalculation of the spreadsheet (hard = full).",
     "inputSchema": _schema({"hard": dict(_BOOL, description="full recalc (default true)")})},
]

register(
    globals(),
    TOOL_DEFS,
    basic=(..., "calc_recalculate"),
    read_only=(...),   # list tools that do NOT mutate document content (no undo context)
)
```

`loconn.registry.register()` validates parity at **import time**: a schema with
no `tool_<name>()` handler, a duplicate name, or an unknown name in `basic`/`read_only`
raises `ImportError` immediately. If you create a **brand-new** module under
`mcp/loconn/tools/`, import it in [`mcp/loconn/tools/__init__.py`](mcp/loconn/tools/__init__.py).

> **Note on `TOOL_DEFS` shadowing:** Each tool module defines its own `TOOL_DEFS`,
> which shadows `registry.TOOL_DEFS` under `from ..core import *`. Any code that
> needs *every* registered tool must import `registry.TOOL_DEFS` explicitly.

**3. Regenerate the tool reference:**

```powershell
python scripts/gen_mcp_tools_doc.py     # rewrites docs/MCP-TOOLS.md from live registry
```

If your tool imports a **new** module from `src/`, add that file to
[`scripts/build_mcpb.py`](scripts/build_mcpb.py) (`mcp/loconn/` and
`mcp/loconn/tools/` are globbed automatically).

## Test it

We practice **test-first** where practical: write the check, watch it fail for
the right reason, then make it pass. There are four test surfaces — use what fits:

1. **Offline unit tests** (`tests/test_*.py`) — pure logic, registry parity,
   schemas, global-name checks, PDF post/inspect, doc-sync guards. No office, no network:
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
   & "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py
   ```

2. **UNO integration tests** (`tests/integration/*.py`) — drive a **real isolated**
   headless LibreOffice (never touches your real profile):
   ```powershell
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_mcp_tools.py
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_writer_inplace_uno.py
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_impress_uno.py
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_draw_uno.py
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_rtl_forms_and_pdf_uno.py
   powershell -File scripts/run_integration.ps1 -Test tests/integration/test_perf_and_pdf_benchmark.py
   ```

3. **Bundle simulation** (`scripts/test_mcpb_bundle.py --live`) — builds & extracts
   the `.mcpb` and drives it like Claude Desktop (remember: build `.oxt` before `.mcpb`):
   ```powershell
   python scripts/build_oxt.py
   python scripts/build_mcpb.py
   python scripts/test_mcpb_bundle.py --live
   ```

4. **Acceptor test** (`scripts/run_acceptor_test.ps1`) — if you touch the `.oxt`
   or named-pipe path.

A good tool PR adds offline unit coverage and at least one integration case that
would fail without your change.

## Pull requests

1. Fork, branch from `master` (`feat/calc-sort`, `fix/pipe-timeout`, …).
2. Make the change + its test; regenerate `docs/MCP-TOOLS.md` if you touched tools.
3. Run the relevant test surface(s) above and note the result in the PR.
4. Keep commits focused; use Conventional Commit messages (`feat:`, `fix:`, `docs:`, `test:`).
5. Open the PR against `master`. Describe **what** and **why**, and which tests you ran.

Questions? Open an issue at `https://github.com/swe-sanad/LibreOffice-MCP/issues`.
See also [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/MCP-TOOLS.md](docs/MCP-TOOLS.md), and [docs/SECURITY.md](docs/SECURITY.md).
