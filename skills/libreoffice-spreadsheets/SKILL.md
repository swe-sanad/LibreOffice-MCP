---
name: libreoffice-spreadsheets
description: >-
  Build, analyze, format, audit, and automate LibreOffice Calc spreadsheets
  (.ods, .xlsx) using the LibreOffice MCP server. Use when the user asks to
  read or write ranges, add formulas, charts, pivot tables, conditional
  formatting, data validation, RTL layouts, or embedded Basic macros in Calc.
license: MIT
---

# LibreOffice Spreadsheets Workflow (Calc)

Follow this workflow when creating, editing, or auditing Calc workbooks through
the LibreOffice MCP server.

## 1. Inspect Before Writing

1. Open an existing workbook with `open_document` or create a new one with
   `create_document` (`doc_type: "calc"`).
2. Inspect structure first using `calc_overview`, `calc_list_sheets`, and
   `calc_get_used_range` so you do not overwrite existing data or formulas.
3. Use `calc_read_range` for values and `calc_get_formulas` when formula
   preservation matters.

## 2. Data, Formulas, and Structure

1. Write tabular values with `calc_write_range` and formulas with
   `calc_set_formulas`.
   * Note: LibreOffice groups most edits into a single Ctrl+Z undo step, except
     bulk range writes (which LibreOffice itself does not record for undo).
2. Manage tabs with `calc_add_sheet`, `calc_rename_sheet`, `calc_move_sheet`,
   and configure frozen panes, visibility, or RTL layout with
   `calc_sheet_properties`.
3. Add analytics with `calc_create_chart`, `calc_edit_chart`,
   `calc_create_pivot`, `calc_add_subtotals`, `calc_add_sparkline`, and
   `calc_statistics`.

## 3. Formatting and Data Integrity

1. Style ranges cleanly using `calc_format_range`, `calc_format_table`,
   `calc_set_borders`, and `calc_set_dimensions` (column widths / row heights).
2. Enforce input rules and visual cues with `calc_set_validation` and
   `calc_add_conditional_format`.
3. After updating formulas, call `calc_recalculate` and run `calc_detect_errors`
   to catch `#REF!`, `#NAME?`, `#DIV/0!`, or `#VALUE!` errors before saving.

## 4. Macros, XML Inspection, and Verification

1. Manage embedded Basic macros with `basic_module` and invoke them with
   `run_macro`. Use `uno_exec` only when no dedicated tool covers the required
   UNO API call, and `dispatch` to invoke tools outside the default advertised
   tier.
2. Save with `save_document`, and use `reload_document` or `inspect_ods` when
   you need to verify saved XML or round-trip fidelity.
3. On Windows, capture the live sheet with `lo_screenshot` to visually confirm
   column widths, chart placement, and RTL alignment.

## 5. Agent Feedback & Continuous Improvement

Every agent using this skill or the LibreOffice MCP server **must** contribute
its candid opinion and document any bugs, friction, missing parameters, schema
gaps, or improvement ideas encountered while using any tool or part of the MCP.
Include these notes clearly in your report so the connector can be continuously
improved.
