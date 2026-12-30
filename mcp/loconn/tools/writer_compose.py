# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Writer declarative document builder — compose multi-section documents in a
single MCP tool call inside one lockControllers() pass."""

from ..core import *      # noqa: F401,F403 - shared UNO machinery
from ..core import (_schema, _STR, _BOOL, _INT, _NUM, _GRID)  # noqa: F401
from ..registry import register


def tool_writer_build_document(args):
    """Build a multi-section Writer document (document defaults, page margins,
    headings, paragraphs, bullet/numbered lists, styled tables, page breaks) in
    a single tool call inside lockControllers(). Eliminates dozens of round-trip
    turns."""
    doc = _require_writer()
    blocks = args.get("blocks") or []
    counts = {"headings": 0, "paragraphs": 0, "tables": 0, "lists": 0, "page_breaks": 0}

    with _lock_controllers(doc):
        # 1) Optional document font defaults
        if args.get("font_name") or args.get("font_size") is not None:
            def_args = {}
            if args.get("font_name"):
                def_args["font_name"] = args["font_name"]
            if args.get("font_size") is not None:
                def_args["font_size"] = args["font_size"]
            TOOLS["writer_set_document_defaults"](def_args)

        # 2) Optional page setup
        page_args = {}
        if args.get("margin_mm") is not None:
            m = float(args["margin_mm"])
            page_args["margin_top_mm"] = m
            page_args["margin_bottom_mm"] = m
            page_args["margin_left_mm"] = m
            page_args["margin_right_mm"] = m
        for k in ("paper", "width_mm", "height_mm", "orientation",
                  "margin_top_mm", "margin_bottom_mm", "margin_left_mm",
                  "margin_right_mm", "columns", "style_name"):
            if args.get(k) is not None:
                page_args[k] = args[k]
        if page_args:
            TOOLS["writer_set_page_style"](page_args)

        # 3) Walk declarative blocks
        for idx, blk in enumerate(blocks):
            if not isinstance(blk, dict):
                raise RuntimeError("block %d must be an object." % idx)
            btype = str(blk.get("type", "paragraph")).lower()
            if btype == "heading":
                TOOLS["writer_insert_heading"]({
                    "text": blk["text"],
                    "level": int(blk.get("level", 1)),
                })
                counts["headings"] += 1
            elif btype == "paragraph":
                p_args = {"text": blk.get("text", "")}
                for k in ("style", "markup", "new_paragraph"):
                    if k in blk:
                        p_args[k] = blk[k]
                TOOLS["writer_append_text"](p_args)
                counts["paragraphs"] += 1
            elif btype in ("bullets", "list", "ordered_list"):
                items = blk.get("items") or []
                ordered = bool(blk.get("ordered", btype == "ordered_list"))
                if items:
                    text = doc.getText()
                    rules = _make_numbering_rules(doc, ordered)
                    for item in items:
                        TOOLS["writer_append_text"]({
                            "text": str(item),
                            "markup": bool(blk.get("markup", False)),
                        })
                        # Apply numbering rules to the newly appended paragraph
                        end_cur = text.createTextCursor()
                        end_cur.gotoEnd(False)
                        end_cur.gotoStartOfParagraph(True)
                        end_cur.setPropertyValue("NumberingRules", rules)
                    counts["lists"] += 1
            elif btype == "table":
                t_args = dict(blk)
                t_args.pop("type", None)
                data = t_args.get("data")
                if "rows" not in t_args and data:
                    t_args["rows"] = len(data)
                if "columns" not in t_args and data:
                    t_args["columns"] = max((len(r) for r in data), default=0)
                TOOLS["writer_insert_table"](t_args)
                counts["tables"] += 1
            elif btype == "page_break":
                TOOLS["writer_insert_page_break"]({})
                counts["page_breaks"] += 1
            else:
                raise RuntimeError(
                    "block %d has unsupported type %r (expected heading, "
                    "paragraph, bullets, ordered_list, table, or page_break)."
                    % (idx, btype)
                )

    return {"blocks_written": len(blocks), "counts": counts}


TOOL_DEFS = [
    {"name": "writer_build_document",
     "description": "Build a multi-section Writer document (font defaults, page margins, headings, paragraphs, bullet/ordered lists, styled tables, and page breaks) in ONE tool call inside lockControllers(). Eliminates dozens of slow turn-by-turn MCP round-trips.",
     "inputSchema": _schema({
         "font_name": _STR,
         "font_size": _NUM,
         "paper": _STR,
         "orientation": dict(_STR, enum=["portrait", "landscape"]),
         "margin_mm": dict(_NUM, description="uniform page margin in mm (overridden by individual margin_*_mm)"),
         "margin_top_mm": _NUM,
         "margin_bottom_mm": _NUM,
         "margin_left_mm": _NUM,
         "margin_right_mm": _NUM,
         "blocks": {
             "type": "array",
             "items": {"type": "object"},
             "description": "ordered blocks: {type: 'heading'|'paragraph'|'bullets'|'ordered_list'|'table'|'page_break', ...}; table blocks accept data + all writer_insert_table styling options",
         },
     }, ["blocks"])},
]

register(globals(), TOOL_DEFS,
         basic=['writer_build_document'],
         read_only=[])
