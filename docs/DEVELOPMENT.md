# Development Guide

How to set up, test, and iterate on this project on Windows. For the technical design
see [ARCHITECTURE.md](ARCHITECTURE.md); for the phased roadmap see [BUILD-PLAN.md](BUILD-PLAN.md).

## Why the bundled Python

LibreOffice ships its own Python interpreter, separate from any system Python, and its
macro/scripting environment (UNO) only runs inside that interpreter. It has **no `pip`**
and no third-party packages available, which is why [src/claude_client.py](../src/claude_client.py)
is written against the standard library only. All testing described below is done
against that same bundled interpreter so results are representative of the real
runtime, not a developer's system Python.

On Windows, the bundled interpreter is typically at:

```
C:\Program Files\LibreOffice\program\python.exe
```

Adjust the path if LibreOffice is installed elsewhere. You can confirm the version with:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" --version
```

(Verified on LibreOffice 25.2.3.2 / Python 3.10.17 and LibreOffice 26.2.6.3 / Python 3.12.)

## Running the unit tests

All offline unit tests under `tests/test_*.py` run without an API key, network
access, or a running LibreOffice. They cover the Claude & OpenAI-compatible
clients, Calc/Writer transform logic, config & DPAPI keystore round-trip, MCP
registry/schema/global-name parity, form controls, pure-stdlib PDF post-processing
& inspection, Safe Mode & `_close_doc_safe`, agent feedback directives, and
documentation-sync checks. Run them with LibreOffice's bundled Python:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
```

Also run the offline MCP stdio protocol & schema smoke test:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" mcp\test_mcp_protocol.py
```

(The top-level discovery skips `tests/integration/`, which require a live
LibreOffice instance and are run separately below.)

## Running the UNO integration tests

The scripts under `tests/integration/` drive a **real, running LibreOffice**
over UNO — not a mock. [scripts/run_integration.ps1](../scripts/run_integration.ps1)
launches an **isolated** headless LibreOffice instance (isolated via the
`UserInstallation` **environment variable** under `%TEMP%`, with `LO_UNO_PIPE=0`
so it never hijacks a live GUI acceptor), waits for the UNO socket to open, runs
the requested test, and tears down only that test instance:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_calc_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_writer_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_writer_inplace_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_impress_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_draw_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_rtl_forms_and_pdf_uno.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_perf_and_pdf_benchmark.py
powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 -Test tests/integration/test_mcp_tools.py
```

Run with no `-Test` argument, `run_integration.ps1` defaults to
`tests/integration/test_calc_uno.py`. Adjust `-LOProgram` if LibreOffice is
installed somewhere other than `C:\Program Files\LibreOffice\program`, and
`-Port` if `2002` is already in use.

## Running the live API smoke test

[scripts/spike_http.py](../scripts/spike_http.py) makes one real HTTPS call to
`api.anthropic.com/v1/messages` from the bundled interpreter, to prove TLS,
reachability, headers, and error parsing work out of the box on Windows. It requires
`ANTHROPIC_API_KEY` to be set:

```powershell
setx ANTHROPIC_API_KEY "sk-ant-..."
& "C:\Program Files\LibreOffice\program\python.exe" scripts\spike_http.py
```

Without a valid key, the script still confirms connectivity: a real request with an
invalid/absent key correctly returns HTTP 401, which the client maps to
`ClaudeAuthError`.

**Never commit an API key.** Set it as a local/user environment variable
(`setx ANTHROPIC_API_KEY ...`), not in a file tracked by git.

## Building and verifying the extension & MCP bundle

[scripts/build_oxt.py](../scripts/build_oxt.py) assembles `dist/claude-connector-<version>.oxt`
from `ext/` + `src/` (version read from `ext/description.xml`), and
[scripts/build_mcpb.py](../scripts/build_mcpb.py) assembles
`dist/libreoffice-connector-<version>.mcpb` (always build `.oxt` **first** so
`.mcpb` embeds it):

```powershell
python scripts\build_oxt.py
python scripts\build_mcpb.py
python scripts\test_mcpb_bundle.py --live
```

[scripts/make_icons.py](../scripts/make_icons.py) (stdlib only) regenerates
`ext/icons/*.png` if you need to change them.

To build, install into a throwaway profile, and verify the extension loads and
its dispatch commands + Sidebar factory register — without touching your real
LibreOffice profile — run [scripts/install_and_verify.ps1](../scripts/install_and_verify.ps1)
(and [scripts/run_acceptor_test.ps1](../scripts/run_acceptor_test.ps1) for the
flag-free named-pipe acceptor):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_and_verify.ps1
powershell -ExecutionPolicy Bypass -File scripts/run_acceptor_test.ps1
```

`install_and_verify.ps1` builds the `.oxt`, installs it into an isolated profile
under `%TEMP%` (isolating `soffice` via the `UserInstallation` environment
variable), boots headless LibreOffice **twice** (see the warm-up-boot gotcha
below), then runs [tests/integration/test_extension_dispatch.py](../tests/integration/test_extension_dispatch.py)
against the second boot to confirm `com.swepioneers.claudeconnector:Transform`,
`:Settings`, and the Sidebar factory resolve.

## Gotchas

### LibreOffice caches Python modules

LibreOffice caches imported Python modules for the lifetime of its process. If you edit
`src/claude_client.py` (or any module loaded by a macro) while LibreOffice is open,
**restart LibreOffice** before re-running a macro — otherwise you will silently keep
executing the old, cached version of the code.

### Profile isolation on Windows: use `UserInstallation` env var, not `-env:UserInstallation=`

On some Windows LibreOffice builds, the `-env:UserInstallation=...` CLI flag is
silently dropped across first-run self-relaunches, causing headless tests to boot
the user's **real** profile. Both `run_integration.ps1` and `install_and_verify.ps1`
set `$env:UserInstallation` instead and verify over UNO that the running office
really belongs to the isolated temp profile before touching it.

### A UNO text cursor doesn't collapse after an insert — you must do it yourself

Discovered by the Writer integration test, not by any mocked/offline test: after calling
`XText.insertString(...)` or `XText.insertControlCharacter(...)`, the cursor you passed
in still *spans* the text you just inserted — it does not collapse to the end of the
insertion the way you'd assume from, say, a text-editor cursor. If you then insert
again at that same cursor without collapsing it first, the next insert lands at the
*start* of the previous span, not after it.

Concretely, inserting the two-line string `"Line one\nLine two"` paragraph-by-paragraph
without collapsing came out as the paragraphs `['', 'Line twoLine one']` — reversed and
concatenated — instead of `['Line one', 'Line two']`. The fix is one line,
`cursor.collapseToEnd()`, called after every single insert (see
`uno_bridge._insert_multiline`).

**The broader lesson:** this class of bug is invisible to mocked/offline unit tests,
because a mock UNO object doesn't reproduce the real cursor-spanning behavior — the
test would pass against a fake and fail silently in the real application. Any code path
that mutates a UNO document (inserts, cursor moves, multi-step edits) needs at least one
test that exercises it against a **real, running LibreOffice** — which is exactly what
`scripts/run_integration.ps1` + `tests/integration/*.py` are for. Don't trust offline
green checkmarks alone for UNO document-edit logic.

### An installed extension only activates on the NEXT boot — you need a warm-up boot

`unopkg add` registers the extension's files, but LibreOffice only wires up the new
`Addons.xcu` menu/toolbar entries and `ProtocolHandler.xcu` registration into its
running configuration on the *next* start after install — the same "restart to apply"
behavior a real user sees via the Extension Manager. `install_and_verify.ps1` therefore
boots headless LibreOffice once just to let it pick up the registration ("warm-up
boot"), terminates it, waits for the UNO socket to fully close, and only then boots a
second time to actually run the dispatch-resolution check. Skipping the warm-up boot
is the single most common way to get a false "extension not found" failure.

### Killing leftover headless `soffice` instances between boots

A test-only headless `soffice` process can be told apart from the developer's
real, visible LibreOffice window: match `MainWindowHandle -eq 0` (or the unique
isolated profile marker in `Win32_Process.CommandLine`, see `Kill-TestOffice` in
`install_and_verify.ps1`) rather than killing by process name alone, which would
also kill a real open LibreOffice window. Terminate cleanly via `Desktop.terminate()`
over UNO before falling back to `Stop-Process -Force`.

### Wait for the UNO port to actually close between boots

After terminating the warm-up boot, the UNO socket doesn't necessarily release
immediately — starting the next boot on the same port too early can either fail to
bind or connect to a half-shutdown process. `install_and_verify.ps1`'s
`Wait-PortClosed` polls the port with a `TcpClient` connect attempt until it starts
failing (meaning nothing is listening any more) before launching the next boot, with a
generous timeout budget (240s cold start / 40s shutdown) — headless cold starts on a
loaded CI/dev machine are not fast.

## APSO

[APSO](https://gitlab.com/JBFSoftware/apso) (Alternative Script Organizer for Python)
is a LibreOffice extension that gives you a Python console and script runner inside
LibreOffice itself. It is not part of this repository, but installing it via
LibreOffice's Extension Manager makes iterating on macros substantially faster during
development — see the Phase 0 note in [BUILD-PLAN.md](BUILD-PLAN.md).

## Regenerating docs/MCP-TOOLS.md

The MCP tool reference is generated directly from the live `loconn.registry`
(one section per module under `mcp/loconn/tools/`). Because `uno` is imported
lazily, any Python 3.8+ (or LibreOffice's bundled Python) can regenerate it:

```powershell
python scripts/gen_mcp_tools_doc.py
```

Commit the refreshed `docs/MCP-TOOLS.md` together with any tool or version change.
