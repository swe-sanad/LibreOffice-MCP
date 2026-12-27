---
name: libreoffice-documents
description: >-
  Create, edit, style, export, and visually inspect LibreOffice Writer (.odt,
  .docx), Impress (.odp), and Draw (.odg) documents using the LibreOffice MCP
  server. Use when the user asks to author reports, proposals, presentations,
  diagrams, or export formatted documents to PDF via LibreOffice.
license: MIT
---

# LibreOffice Documents Workflow (Writer, Impress, Draw)

Follow this workflow when building or modifying Writer documents, Impress
presentations, or Draw diagrams through the LibreOffice MCP server.

## 1. Connect and Open or Create

1. Check connectivity with `lo_status` if unsure whether LibreOffice is running
   (the server auto-launches LibreOffice automatically when needed).
2. Use `create_document` (`doc_type`: `"writer"`, `"impress"`, or `"draw"`) or
   `open_document` for an existing file.
3. For large multi-step edits, group independent operations with `batch` where
   appropriate, and use `dispatch` to reach any tool not currently advertised in
   the default tool tier.

## 2. Writer Authoring Best Practices

1. **Page setup first:** Configure margins, orientation, and headers/footers
   early with `writer_set_page_style` and `writer_set_header_footer`.
2. **Structure semantically:** Use `writer_insert_heading` and
   `writer_insert_paragraphs` with named styles (`writer_apply_style`) instead
   of manual ad-hoc formatting so outlines (`writer_get_outline`) and tables of
   contents (`writer_insert_toc`) stay accurate.
3. **Tables:** Create tables with `writer_insert_table`, populate/edit with
   `writer_edit_table`, and style consistently with `writer_format_table` and
   `writer_repeat_heading_rows`.
4. **Indexes and pagination:** After editing headings or content, call
   `writer_update_indexes` to refresh TOC page numbers, and check layout with
   `writer_page_map`.

## 3. Impress and Draw Authoring Best Practices

* **Impress:** Add slides with `impress_add_slide` and `impress_set_layout`,
  populate with `impress_set_title`, `impress_set_content`, `impress_set_notes`,
  `impress_insert_table`, and `impress_insert_chart`. Add motion with
  `impress_set_transition` and `impress_add_animation`. Export decks with
  `export_document` (PDF) or per-slide images with `impress_export_slides`.
* **Draw:** Add pages with `draw_add_page`, place elements with
  `draw_insert_shape`, `draw_insert_text_box`, and `draw_insert_image`, and wire
  diagrams with `draw_insert_connector`.

## 4. Save, Verify Serialization, and Visually Inspect

1. Save changes with `save_document`.
2. For complex documents, run `reload_document` (store -> close -> reload) to
   confirm every style, table, or animation round-trips cleanly through ODF.
3. Export deliverables with `export_document` (e.g., to PDF).
4. On Windows, capture the live LibreOffice window with `lo_screenshot` (or
   inspect exported slide/page renders) to verify there are no clipped elements,
   orphan headings, or unexpected page breaks before finishing.

## 5. Agent Feedback & Continuous Improvement

Every agent using this skill or the LibreOffice MCP server **must** contribute
its candid opinion and document any bugs, friction, missing parameters, schema
gaps, or improvement ideas encountered while using any tool or part of the MCP.
Include these notes clearly in your report so the connector can be continuously
improved.
