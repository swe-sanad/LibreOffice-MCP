# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Live benchmark: measures real LibreOffice UNO execution time, MCP tool-call
count, JSON payload sizes, and PDF verification capability BEFORE and AFTER
the PDF handling and speed optimizations.

Run via the isolated integration harness (never touches your open LibreOffice):

    powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 \
        -Port 2099 -Test tests/integration/test_perf_and_pdf_benchmark.py

Writes machine-readable JSON results to BENCHMARK_OUT (if set) and prints a
Markdown summary table to stdout.
"""

import json
import os
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "mcp"))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "src"))

import libreoffice_mcp as server
from loconn import core, registry

PORT = int(os.environ.get("LO_UNO_PORT", "2099"))


def _ms(start):
    return round((time.perf_counter() - start) * 1000.0, 1)


def _call_mcp(name, args):
    """Drive the full JSON-RPC handle() path just like an MCP client."""
    resp = server.handle({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": args},
    })
    res = resp.get("result") or {}
    if res.get("isError"):
        raise RuntimeError("Tool %s failed: %s" % (name, res["content"][0]["text"]))
    raw_bytes = len(json.dumps(resp, ensure_ascii=False).encode("utf-8"))
    payload = json.loads(res["content"][-1]["text"])
    return payload, raw_bytes


def _sample_table_rows(nrows=40, ncols=6):
    header = ["ID", "Item", "Category", "Owner", "Status", "Budget"]
    rows = [header]
    for i in range(1, nrows):
        rows.append([
            "R-%03d" % i,
            "Deliverable milestone %d" % i,
            "Phase %d" % ((i % 4) + 1),
            "Team %s" % chr(65 + (i % 5)),
            "Active" if i % 2 == 0 else "Review",
            1000 + i * 25,
        ])
    return rows


def bench_protocol_payloads():
    t0 = time.perf_counter()
    list_resp = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    t_list_ms = _ms(t0)
    tools = list_resp["result"]["tools"]
    list_bytes = len(json.dumps(list_resp, ensure_ascii=False).encode("utf-8"))

    init_resp = server.handle({
        "jsonrpc": "2.0", "id": 0, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05"},
    })
    init_bytes = len(json.dumps(init_resp, ensure_ascii=False).encode("utf-8"))
    return {
        "tools_count": len(tools),
        "tools_list_bytes": list_bytes,
        "tools_list_est_tokens": list_bytes // 4,
        "tools_list_ms": t_list_ms,
        "initialize_bytes": init_bytes,
    }


def bench_writer_table_ops():
    """Measure inserting, formatting, and reading a 40x6 Writer table."""
    rows = _sample_table_rows(40, 6)
    _call_mcp("create_document", {"type": "writer"})
    try:
        t0 = time.perf_counter()
        _, b_ins = _call_mcp("writer_insert_table", {
            "rows": len(rows), "columns": len(rows[0]), "data": rows,
        })
        t_insert_ms = _ms(t0)

        t0 = time.perf_counter()
        _, b_fmt = _call_mcp("writer_format_table", {
            "index": 0,
            "border_width_pt": 0.5,
            "border_color": "#CBD5E1",
            "header_bold": True,
            "header_background": "#B2B2B2",
            "header_font_color": "#FFFFFF",
            "zebra_bg": "#F8FAFC",
            "odd_row_bg": "#FFFFFF",
        })
        t_format_ms = _ms(t0)

        t0 = time.perf_counter()
        read_res, b_read = _call_mcp("writer_read_table", {"index": 0})
        t_read_ms = _ms(t0)

        assert read_res["rows"] == 40 and read_res["columns"] == 6, read_res
        assert read_res["cells"][0][0] == "ID", read_res["cells"][0]
        assert read_res["cells"][-1][0] == "R-039", read_res["cells"][-1]

        return {
            "writer_insert_40x6_ms": t_insert_ms,
            "writer_format_40x6_ms": t_format_ms,
            "writer_read_40x6_ms": t_read_ms,
            "writer_table_total_ms": round(t_insert_ms + t_format_ms + t_read_ms, 1),
            "writer_table_reply_bytes": b_ins + b_fmt + b_read,
        }
    finally:
        _call_mcp("close_document", {"discard": True})


def bench_writer_report_workflow(tmp_dir):
    """Compare building a multi-section styled Writer report & exporting PDF.

    Runs the baseline sequential workflow (many tool calls) AND, if available,
    the batched/composite workflows so both paths are measured on the same office.
    """
    rows = _sample_table_rows(15, 6)
    out_pdf = os.path.join(tmp_dir, "report_seq.pdf")

    # --- 1) Sequential tool-by-tool workflow ---
    _call_mcp("create_document", {"type": "writer"})
    try:
        calls = 0
        reply_bytes = 0
        t0 = time.perf_counter()

        for tool, args in [
            ("writer_set_document_defaults", {"font_name": "Liberation Sans", "font_size": 9.5}),
            ("writer_set_page_style", {"margin_top_mm": 20, "margin_bottom_mm": 20, "margin_left_mm": 20, "margin_right_mm": 20}),
            ("writer_insert_heading", {"text": "1. Executive Overview", "level": 1}),
            ("writer_append_text", {"text": "This report validates automated LibreOffice MCP performance and PDF assertions."}),
            ("writer_insert_heading", {"text": "2. Deliverable Matrix", "level": 1}),
            ("writer_insert_table", {"rows": len(rows), "columns": len(rows[0]), "data": rows}),
            ("writer_format_table", {
                "index": 0, "border_width_pt": 0.5, "border_color": "#CBD5E1",
                "header_bold": True, "header_bg": "#B2B2B2", "header_fg": "#FFFFFF",
                "zebra_bg": "#F8FAFC", "odd_row_bg": "#FFFFFF",
            }),
            ("writer_repeat_heading_rows", {"index": 0, "rows": 1}),
            ("writer_insert_heading", {"text": "3. Risks & Next Steps", "level": 1}),
            ("writer_append_text", {"text": "All milestones are tracked against the agreed schedule and acceptance criteria."}),
            ("writer_append_text", {"text": "Verification includes font embedding, page budget, and accessibility tags."}),
            ("export_document", {"path": out_pdf, "format": "pdf", "tagged": True}),
        ]:
            _, nb = _call_mcp(tool, args)
            calls += 1
            reply_bytes += nb

        seq_ms = _ms(t0)
    finally:
        _call_mcp("close_document", {"discard": True})

    # --- 2) Batch workflow (same 12 operations in ONE MCP call) ---
    out_pdf_batch = os.path.join(tmp_dir, "report_batch.pdf")
    _call_mcp("create_document", {"type": "writer"})
    try:
        ops = [
            {"tool": "writer_set_document_defaults", "args": {"font_name": "Liberation Sans", "font_size": 9.5}},
            {"tool": "writer_set_page_style", "args": {"margin_top_mm": 20, "margin_bottom_mm": 20, "margin_left_mm": 20, "margin_right_mm": 20}},
            {"tool": "writer_insert_heading", "args": {"text": "1. Executive Overview", "level": 1}},
            {"tool": "writer_append_text", "args": {"text": "This report validates automated LibreOffice MCP performance and PDF assertions."}},
            {"tool": "writer_insert_heading", "args": {"text": "2. Deliverable Matrix", "level": 1}},
            {"tool": "writer_insert_table", "args": {"rows": len(rows), "columns": len(rows[0]), "data": rows}},
            {"tool": "writer_format_table", "args": {
                "index": 0, "border_width_pt": 0.5, "border_color": "#CBD5E1",
                "header_bold": True, "header_bg": "#B2B2B2", "header_fg": "#FFFFFF",
                "zebra_bg": "#F8FAFC", "odd_row_bg": "#FFFFFF",
            }},
            {"tool": "writer_repeat_heading_rows", "args": {"index": 0, "rows": 1}},
            {"tool": "writer_insert_heading", "args": {"text": "3. Risks & Next Steps", "level": 1}},
            {"tool": "writer_append_text", "args": {"text": "All milestones are tracked against the agreed schedule and acceptance criteria."}},
            {"tool": "writer_append_text", "args": {"text": "Verification includes font embedding, page budget, and accessibility tags."}},
            {"tool": "export_document", "args": {"path": out_pdf_batch, "format": "pdf", "tagged": True}},
        ]
        batch_args = {"operations": ops}
        if "compact" in registry.TOOLS and False:
            pass
        # Pass compact=True when supported by batch schema
        batch_def = next(d for d in registry.TOOL_DEFS if d["name"] == "batch")
        if "compact" in batch_def["inputSchema"]["properties"]:
            batch_args["compact"] = True

        t0 = time.perf_counter()
        batch_res, batch_bytes = _call_mcp("batch", batch_args)
        batch_ms = _ms(t0)
        assert batch_res["ok"], batch_res
    finally:
        _call_mcp("close_document", {"discard": True})

    out = {
        "report_seq_calls": calls,
        "report_seq_ms": seq_ms,
        "report_seq_reply_bytes": reply_bytes,
        "report_batch_calls": 1,
        "report_batch_ms": batch_ms,
        "report_batch_reply_bytes": batch_bytes,
        "pdf_path": out_pdf_batch,
        "pdf_size_bytes": os.path.getsize(out_pdf_batch),
    }

    # --- 3) Declarative writer_build_document + export verify (post-optimization) ---
    if "writer_build_document" in registry.TOOLS:
        out_pdf_decl = os.path.join(tmp_dir, "report_decl.pdf")
        _call_mcp("create_document", {"type": "writer"})
        try:
            t0 = time.perf_counter()
            decl_res, decl_bytes = _call_mcp("writer_build_document", {
                "font_name": "Liberation Sans",
                "font_size": 9.5,
                "margin_mm": 20,
                "blocks": [
                    {"type": "heading", "level": 1, "text": "1. Executive Overview"},
                    {"type": "paragraph", "text": "This report validates automated LibreOffice MCP performance and PDF assertions."},
                    {"type": "heading", "level": 1, "text": "2. Deliverable Matrix"},
                    {
                        "type": "table",
                        "data": rows,
                        "border_width_pt": 0.5,
                        "border_color": "#CBD5E1",
                        "header_bold": True,
                        "header_bg": "#B2B2B2",
                        "header_fg": "#FFFFFF",
                        "zebra_bg": "#F8FAFC",
                        "odd_row_bg": "#FFFFFF",
                        "column_widths_pct": [10, 30, 14, 14, 14, 18],
                        "cell_padding_mm": 1.8,
                        "repeat_header_rows": 1,
                    },
                    {"type": "heading", "level": 1, "text": "3. Risks & Next Steps"},
                    {"type": "paragraph", "text": "All milestones are tracked against the agreed schedule and acceptance criteria."},
                    {"type": "paragraph", "text": "Verification includes font embedding, page budget, and accessibility tags."},
                ],
            })
            exp_res, exp_bytes = _call_mcp("export_document", {
                "path": out_pdf_decl, "format": "pdf", "tagged": True, "verify": True,
            })
            decl_ms = _ms(t0)
            out.update({
                "report_decl_calls": 2,
                "report_decl_ms": decl_ms,
                "report_decl_reply_bytes": decl_bytes + exp_bytes,
                "export_verify_present": "audit" in exp_res,
            })
        finally:
            _call_mcp("close_document", {"discard": True})

    return out


def bench_calc_workflow():
    """Measure building a formatted 30-row Calc table with formulas."""
    rows = _sample_table_rows(30, 6)
    _call_mcp("create_document", {"type": "calc"})
    try:
        calls = 0
        reply_bytes = 0
        t0 = time.perf_counter()
        for tool, args in [
            ("calc_write_range", {"range": "A1:F30", "cells": rows}),
            ("calc_set_formulas", {"range": "F31:F31", "formulas": [["=SUM(F2:F30)"]]}),
            ("calc_format_table", {"range": "A1:F30", "preset": "sanad"}),
            ("calc_set_dimensions", {"axis": "column", "start": 0, "sizes_mm": [18, 52, 24, 24, 22, 28]}),
            ("calc_sheet_properties", {"freeze_rows": 1}),
        ]:
            _, nb = _call_mcp(tool, args)
            calls += 1
            reply_bytes += nb
        seq_ms = _ms(t0)
    finally:
        _call_mcp("close_document", {"discard": True})

    out = {
        "calc_seq_calls": calls,
        "calc_seq_ms": seq_ms,
        "calc_seq_reply_bytes": reply_bytes,
    }

    if "calc_write_table" in registry.TOOLS:
        _call_mcp("create_document", {"type": "calc"})
        try:
            t0 = time.perf_counter()
            res, nb = _call_mcp("calc_write_table", {
                "start_cell": "A1",
                "cells": rows,
                "footer_formulas": {"F31:F31": [["=SUM(F2:F30)"]]},
                "preset": "sanad",
                "column_widths_mm": [18, 52, 24, 24, 22, 28],
                "freeze_rows": 1,
            })
            out.update({
                "calc_composite_calls": 1,
                "calc_composite_ms": _ms(t0),
                "calc_composite_reply_bytes": nb,
            })
        finally:
            _call_mcp("close_document", {"discard": True})

    return out


def bench_pdf_inspection(pdf_path, tmp_dir):
    """Measure PDF structural inspection and per-page rendering capabilities."""
    out = {
        "has_inspect_pdf": "inspect_pdf" in registry.TOOLS,
        "has_render_pdf_pages": "render_pdf_pages" in registry.TOOLS,
    }
    if out["has_inspect_pdf"]:
        t0 = time.perf_counter()
        res, nb = _call_mcp("inspect_pdf", {
            "path": pdf_path,
            "assert": {
                "min_pages": 1,
                "max_pages": 4,
                "tagged": True,
                "required_fonts": ["LiberationSans"],
            },
        })
        out.update({
            "inspect_pdf_ms": _ms(t0),
            "inspect_pdf_reply_bytes": nb,
            "inspect_pdf_page_count": res["page_count"],
            "inspect_pdf_fonts": res["fonts"],
            "inspect_pdf_tagged": res["tagged"],
            "inspect_pdf_assert_passed": res["assertions"]["passed"],
        })
    if out["has_render_pdf_pages"]:
        render_dir = os.path.join(tmp_dir, "rendered_pages")
        t0 = time.perf_counter()
        res, nb = _call_mcp("render_pdf_pages", {
            "path": pdf_path,
            "output_dir": render_dir,
            "dpi": 120,
        })
        out.update({
            "render_pdf_pages_ms": _ms(t0),
            "render_pdf_pages_count": res["count"],
            "render_pdf_pages_backend": res["backend"],
            "render_pdf_pages_reply_bytes": nb,
        })
    return out


def main():
    os.environ["LO_UNO_PORT"] = str(PORT)
    server._desktop()
    # Warm up Writer and Calc document factories once so first-load overhead
    # doesn't skew the first timed benchmark.
    for kind in ("writer", "calc"):
        _call_mcp("create_document", {"type": kind})
        _call_mcp("close_document", {"discard": True})

    with tempfile.TemporaryDirectory(prefix="lo-bench-") as tmp_dir:
        results = {
            "version": server.SERVER_VERSION,
            "protocol": bench_protocol_payloads(),
            "writer_table": bench_writer_table_ops(),
            "writer_report": bench_writer_report_workflow(tmp_dir),
            "calc": bench_calc_workflow(),
        }
        results["pdf_inspection"] = bench_pdf_inspection(
            results["writer_report"]["pdf_path"], tmp_dir
        )
        # Drop ephemeral temp path before saving
        results["writer_report"].pop("pdf_path", None)

    out_file = os.environ.get("BENCHMARK_OUT")
    if out_file:
        os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
        with open(out_file, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2, ensure_ascii=False)

    print("BENCHMARK_JSON_START")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    print("BENCHMARK_JSON_END")


if __name__ == "__main__":
    main()
