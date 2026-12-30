# TODO

Current surface: **226 MCP tools** (all **226 advertised by default**) across
Calc (79), Writer (70), Shared/PDF/Diagnostics (51), Impress (19), and Draw (7).

## Open Engineering & Product Backlog

### High-leverage architectural & app items

- [ ] **LibreOffice Base (database)** — `base_*` family (`run_query`, `list_tables`,
  `create_table`, `insert_data`, `create_report`, `create_form`). Requires a DB
  connection model separate from "the open document".
- [ ] **Optional Streamable-HTTP / SSE transport** — enables remote/browser MCP
  clients alongside stdio (see `docs/CROSS-AGENT.md`).
- [ ] **Persistent document IDs + per-call `_document` targeting** (id/path/title
  across every read/write tool, complementing `set_active_document`).
- [ ] **Split `mcp/loconn/core.py` before next helper add** — currently at
  `1,193 / 1,200` lines (7 lines below the `test_registry.py` cap); extract
  markup or doc-lifecycle helpers into a sibling module.

### Ergonomics & tool follow-ups

- [ ] **Named list styles (`writer_set_list_style`)**: `writer_apply_list`
  attaches `NumberingRules` directly to paragraphs, which can bleed onto the
  next inserted paragraph. Add a named list style (`NumberingStyles`) bound via
  `NumberingStyleName` and allow `set_style` to accept `list_style` on paragraph
  styles.
- [ ] **`form_control(action="set")` numeric values & Calc sheet filter**: set
  numeric `DefaultValue`/`Value` on numeric/currency fields (not just string
  `DefaultText`/`Text`) and allow an optional `sheet` filter on Calc.
- [ ] **MathML/LaTeX → LibreOffice Math object** insertion (pure UNO, no lib).
- [ ] **Format-preserving ("surgical") replace** in `writer_find_replace`.
- [ ] **Batch variable-chaining** (thread outputs between steps in `batch`).
- [ ] **Fix legacy helper imports in `tests/integration/test_mcp_tools_extended.py`**
  (references pre-`v0.9.8` private helpers like `server._page_style`).
- [ ] **GUI toggle for `.oxt` agent-acceptor** + publish `.oxt` on
  `extensions.libreoffice.org` (see `docs/UPSTREAMING.md`).
- [ ] **Submit marketplace forms** — Anthropic Desktop Extensions
  (`docs/ANTHROPIC-SUBMISSION.md`) and Google Antigravity Marketplace
  (`docs/ANTIGRAVITY-SUBMISSION.md`).

### Out of scope under stdlib-only (explicit product decision required)

- Heavy Calc DS/quant/symbolic-math/OCR/embeddings layer (WriterAgent runs this
  in an optional Docker sidecar; see `docs/COMPETITOR-STUDY.md` §3).
- `pdf_merge` (multi-PDF merging), `batch_pack`, `watch_*`, `live_type`,
  tunnels/SSL, AI image generation.
- Heavy UNO abstraction layer (OooDev-style) or replacing discrete tools with a
  single dispatcher.

---

## Completed / Shipped Backlog (History)

### Shipped in v0.9.2–v0.13.0 (161 → 226 tools)

- [x] **Upstream borrow set (v0.9.2):** `convert`, `merge`, `dispatch`,
  `list_templates`, `create_from_template`, `run_python_macro`, `list_macros`,
  `calc_statistics`, `read_spreadsheet`.
- [x] **Impress & Draw apps (v0.9.8):** 19 `impress_*` tools (full lifecycle,
  layouts, notes, tables, charts, transitions, per-object animations, slideshow,
  PNG/SVG export) + 7 `draw_*` tools.
- [x] **Structured errors & diagnostics:** `{code, error_type, message, hint, retryable}`
  via `_classify_error`, `lo_health`, `lo_recover` (incl. `clear_safe_mode`),
  `diagnose_document`, `checkpoint_document`.
- [x] **Undo-wrapped mutations:** `enterUndoContext` across all mutating tools
  (with documented LibreOffice `setDataArray` caveat).
- [x] **All tools advertised by default (v0.10.2)** + `dispatch(tool='list'|'describe')`
  catalog & schema lookup.
- [x] **Writer in-place editing & RTL/CTL (v0.10.0–v0.10.2):** `writer_insert_paragraphs`,
  inline markup, `writer_page_map`, `calc_set_document_defaults`, `calc_set_print_setup`,
  template save (`ott`/`ots`/`otp`/`otg`).
- [x] **Plugin bundles & workflow skills (v0.11.0):** `.antigravity-plugin/`,
  `.claude-plugin/`, `.vscode/mcp.json`, `skills/libreoffice-{documents,spreadsheets}`.
- [x] **RTL forms, PDF post-processing & Windows safe-close (v0.12.0–v0.12.1):**
  `shared_forms.py`, `pdf_rw.py` + `pdf_post.py` (`lang`, `viewer_direction`,
  `rtl_annots`, `acroform_font`), `_close_doc_safe`, `calc_import_csv` E.164
  preservation & `text_columns`, complete JSON Schema array `items`.
- [x] **Zero-dep PDF inspection/rendering & perf overhaul (v0.13.0):**
  `inspect_pdf`, `render_pdf_pages`, `export_document(verify=true)`,
  `writer_page_map` layout warnings, `writer_build_document`, `calc_write_table`,
  one-shot `writer_insert_table` styling, `_lock_controllers`, `batch(compact=true)`.

### Resolved field bugs (2026-09-18 RTL proposal session)

- [x] `dispatch` with `tool='list'` returning only 15 tools — fixed in v0.10.0 / v0.10.1.
- [x] `list_documents` raising `NameError: tool_lo_status` — fixed in v0.10.1 / v0.10.2.
- [x] Duplicate definitions in `writer_text.py` — removed in v0.10.0.
- [x] Probing a tool with `{}` mutating the document — fixed via `dispatch(tool='describe')` in v0.10.1.
- [x] `save_document` template formats (`ott`/`ots`/`otp`/`otg`) — fixed in v0.10.1 & v0.12.0.
