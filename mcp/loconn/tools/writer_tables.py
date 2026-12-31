# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Writer tools — tables."""

from ..core import *      # noqa: F401,F403 - shared UNO machinery
from ..core import (_schema, _STR, _BOOL, _INT, _NUM, _RANGE, _SHEET,
                    _GRID)  # noqa: F401
from ..registry import register




def _coerce_writer_cell(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return "" if value is None else str(value)


def _apply_writer_table_formatting(table, args):
    """Apply borders, header styling, zebra banding, padding, fonts, column
    widths, and repeating header rows to a Writer TextTable using range-level
    UNO calls instead of per-cell loops."""
    applied = []
    nrows = table.getRows().getCount()
    ncols = table.getColumns().getCount()

    if "border_width_pt" in args or "border_color" in args:
        table.setPropertyValue(
            "TableBorder2",
            _full_grid_border(float(args.get("border_width_pt", 0.5)),
                              args.get("border_color", "#000000")))
        applied.append("border")

    if args.get("font_name") or args.get("font_size") is not None or args.get("cell_padding_mm") is not None:
        all_rng = table.getCellRangeByPosition(0, 0, ncols - 1, nrows - 1)
        if args.get("font_name"):
            fn = str(args["font_name"])
            for p in ("CharFontName", "CharFontNameComplex", "CharFontNameAsian"):
                try:
                    all_rng.setPropertyValue(p, fn)
                except Exception:
                    pass
            applied.append("font_name")
        if args.get("font_size") is not None:
            fs = float(args["font_size"])
            for p in ("CharHeight", "CharHeightComplex", "CharHeightAsian"):
                try:
                    all_rng.setPropertyValue(p, fs)
                except Exception:
                    pass
            applied.append("font_size")
        if args.get("cell_padding_mm") is not None:
            pad = _mm100(args["cell_padding_mm"])
            for p in ("TopBorderDistance", "BottomBorderDistance",
                      "LeftBorderDistance", "RightBorderDistance"):
                try:
                    all_rng.setPropertyValue(p, pad)
                except Exception:
                    pass
            applied.append("cell_padding")

    h_bg = args.get("header_background") or args.get("header_bg")
    h_fg = args.get("header_font_color") or args.get("header_fg")
    header = bool(args.get("header_bold")) or h_bg is not None or h_fg is not None
    if header and nrows >= 1:
        hdr = table.getCellRangeByPosition(0, 0, ncols - 1, 0)
        if h_bg is not None:
            hdr.BackColor = _hex_color(h_bg)
            hdr.BackTransparent = False
        if args.get("header_bold"):
            hdr.CharWeight = 150.0
            try:
                hdr.CharWeightComplex = 150.0
            except Exception:
                pass
        if h_fg is not None:
            hdr.CharColor = _hex_color(h_fg)
        applied.append("header_row")

    zebra_bg = args.get("zebra_bg") or args.get("even_row_bg")
    odd_bg = args.get("odd_row_bg")
    if (zebra_bg or odd_bg) and nrows > 1:
        z_col = _hex_color(zebra_bg) if zebra_bg else None
        o_col = _hex_color(odd_bg) if odd_bg else None
        if o_col is not None and z_col is not None:
            # Fill entire body with odd_bg in ONE call, then stripe only even rows (2x fewer UNO calls)
            body_rng = table.getCellRangeByPosition(0, 1, ncols - 1, nrows - 1)
            body_rng.BackColor = o_col
            body_rng.BackTransparent = False
            for r in range(2, nrows, 2):
                row_rng = table.getCellRangeByPosition(0, r, ncols - 1, r)
                row_rng.BackColor = z_col
                row_rng.BackTransparent = False
        elif z_col is not None:
            for r in range(2, nrows, 2):
                row_rng = table.getCellRangeByPosition(0, r, ncols - 1, r)
                row_rng.BackColor = z_col
                row_rng.BackTransparent = False
        else:
            for r in range(1, nrows, 2):
                row_rng = table.getCellRangeByPosition(0, r, ncols - 1, r)
                row_rng.BackColor = o_col
                row_rng.BackTransparent = False
        applied.append("zebra")

    widths = args.get("column_widths_pct")
    if widths and ncols > 1:
        if len(widths) != ncols:
            raise RuntimeError("column_widths_pct length (%d) must match table columns (%d)."
                               % (len(widths), ncols))
        total = float(sum(float(w) for w in widths))
        if total <= 0:
            raise RuntimeError("column_widths_pct must sum to a positive number.")
        rel_sum = int(table.TableColumnRelativeSum)
        seps = list(table.TableColumnSeparators)
        acc = 0.0
        for i in range(min(len(seps), ncols - 1)):
            acc += float(widths[i]) / total
            seps[i].Position = max(1, min(rel_sum - 1, int(round(acc * rel_sum))))
        table.TableColumnSeparators = tuple(seps)
        applied.append("column_widths")

    rep_rows = args.get("repeat_header_rows")
    if rep_rows is not None:
        n_rep = int(rep_rows)
        table.RepeatHeadline = n_rep > 0
        if n_rep > 0:
            table.HeaderRowCount = n_rep
        applied.append("repeat_header_rows")

    return applied


def tool_writer_insert_table(args):
    doc = _require_writer()
    data = args.get("data")
    rows = int(args["rows"]) if args.get("rows") is not None else (len(data) if data else 0)
    cols = int(args["columns"]) if args.get("columns") is not None else (
        max((len(r) for r in data), default=0) if data else 0)
    if rows < 1 or cols < 1:
        raise RuntimeError("rows and columns must be >= 1")
    if data is not None and (len(data) > rows or any(len(r) > cols for r in data)):
        raise RuntimeError("data is larger than the table (%dx%d)." % (rows, cols))

    with _lock_controllers(doc):
        table = doc.createInstance("com.sun.star.text.TextTable")
        table.initialize(rows, cols)

        # Position: after a matched paragraph ('search'), after a body-paragraph
        # index ('after_index'), or (default) at the document end.
        text = doc.getText()
        if args.get("search") or args.get("after_index") is not None:
            from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK
            if args.get("search"):
                rng = _writer_find_first(doc, args["search"],
                                         args.get("match_case", False))
                if rng is None:
                    raise RuntimeError("Search text %r not found." % args["search"])
                # The match may live in a header/footer/table cell — anchor to ITS
                # text object, not the body (body text here throws "End of content
                # node doesn't have the proper start node").
                anchor_text = rng.getText()
                cursor = anchor_text.createTextCursorByRange(rng.getEnd())
                cursor.gotoEndOfParagraph(False)
            else:
                idx = int(args["after_index"])
                paras = [p for _, p in _writer_paragraphs(doc)]
                if idx < 0 or idx >= len(paras):
                    raise RuntimeError("No body paragraph at index %d (document "
                                       "has %d)." % (idx, len(paras)))
                anchor_text = text
                cursor = anchor_text.createTextCursorByRange(paras[idx].getEnd())
            anchor_text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
            anchor_text.insertTextContent(cursor, table, False)
        else:
            text, cursor = _writer_end_cursor(doc)
            text.insertTextContent(cursor, table, False)

        filled = 0
        if data:
            # Fast path: single bulk setDataArray UNO call instead of rows*cols calls.
            try:
                if len(data) == rows and all(len(r) == cols for r in data):
                    grid = tuple(tuple(_coerce_writer_cell(v) for v in row) for row in data)
                    table.setDataArray(grid)
                    filled = rows * cols
                else:
                    # Pad partial/jagged grid to full table dimensions for a single UNO call
                    grid = []
                    for r in range(rows):
                        src_row = data[r] if r < len(data) else ()
                        grid.append(tuple(
                            _coerce_writer_cell(src_row[c]) if c < len(src_row) else ""
                            for c in range(cols)
                        ))
                        filled += len(src_row)
                    table.setDataArray(tuple(grid))
            except Exception:
                # Fallback for unusual cells
                filled = 0
                for r, row in enumerate(data):
                    for c, value in enumerate(row):
                        cell = table.getCellByPosition(c, r)
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            cell.setValue(float(value))
                        else:
                            cell.setString("" if value is None else str(value))
                        filled += 1

        applied = _apply_writer_table_formatting(table, args)

    out = {"table": "%dx%d" % (rows, cols), "name": table.getName(),
           "cells_filled": filled}
    if applied:
        out["applied"] = applied
    return out


def tool_writer_format_table(args):
    doc = _require_writer()
    tables = doc.getTextTables()
    name = args.get("name")
    if name:
        if not tables.hasByName(name):
            raise RuntimeError("No table named %r." % name)
        table = tables.getByName(name)
    else:
        idx = int(args.get("index", 0))
        if idx >= tables.getCount():
            raise RuntimeError("Table index %d out of range (%d tables)."
                               % (idx, tables.getCount()))
        table = tables.getByIndex(idx)

    with _lock_controllers(doc):
        applied = _apply_writer_table_formatting(table, args)

    if not applied:
        raise RuntimeError("Give border_width_pt/border_color, zebra_bg/odd_row_bg, "
                           "header_bold/header_background/header_font_color, "
                           "column_widths_pct, cell_padding_mm, font_name/font_size, "
                           "or repeat_header_rows.")
    return {"table": table.getName(), "applied": applied}


def tool_writer_read_table(args):
    doc = _require_writer()
    tables = doc.getTextTables()
    name = args.get("name")
    if name not in (None, ""):
        if not tables.hasByName(name):
            raise RuntimeError("No table named %r. Tables: %s"
                               % (name, ", ".join(tables.getElementNames())))
        table = tables.getByName(name)
    else:
        if tables.getCount() == 0:
            raise RuntimeError("The document has no tables.")
        table = tables.getByIndex(int(args.get("index", 0)))
    rows = table.getRows().getCount()
    cols = table.getColumns().getCount()
    # Fast path: single getDataArray() call instead of rows*cols cell lookups.
    try:
        raw = table.getDataArray()
        grid = []
        for row in raw:
            out_row = []
            for v in row:
                if v is None:
                    out_row.append("")
                elif isinstance(v, float) and v.is_integer():
                    out_row.append(str(int(v)))
                else:
                    out_row.append(str(v))
            grid.append(out_row)
    except Exception:
        # Merged/complex tables throw on getDataArray() -> fall back per-cell
        grid = []
        for r in range(rows):
            row = []
            for c in range(cols):
                cell = table.getCellByName("%s%d" % (_col_letters(c), r + 1))
                row.append(cell.getString() if cell is not None else None)
            grid.append(row)
    return {"name": table.Name, "rows": rows, "columns": cols, "cells": grid}


_CELL_A1_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def _parse_cell_a1(cell_ref):
    """Parse an A1 cell reference (e.g. 'E2', 'AA10') into 0-based (col, row),
    or return None if not a simple A1 ref (e.g. split cell 'E2.1.1')."""
    m = _CELL_A1_RE.match(str(cell_ref).strip())
    if not m:
        return None
    col = 0
    for ch in m.group(1).upper():
        col = col * 26 + (ord(ch) - ord("A") + 1)
    row = int(m.group(2)) - 1
    if col < 1 or row < 0:
        return None
    return (col - 1, row)


def _resolve_table_cell(table, cell_ref):
    """Resolve a Writer table cell robustly across exact names, case-normalized
    A1 names, table.getCellNames() lookup, and positional getCellByPosition(col,
    row) fallback (handles RTL/re-indexed or split/merged tables where
    getCellByName() returns None). Raises a clear RuntimeError if not found."""
    raw = str(cell_ref or "").strip()
    if not raw:
        raise RuntimeError("Cell reference must be a non-empty string (e.g. 'A1').")

    # 1) Exact match (preserves split-cell names like 'E2.1.1')
    try:
        cell = table.getCellByName(raw)
        if cell is not None:
            return cell
    except Exception:
        pass

    # 2) Uppercase normalization (handles lowercase 'e2')
    upper = raw.upper()
    if upper != raw:
        try:
            cell = table.getCellByName(upper)
            if cell is not None:
                return cell
        except Exception:
            pass

    # 3) Authoritative table.getCellNames() case-insensitive lookup
    cell_names = ()
    try:
        cell_names = tuple(table.getCellNames())
    except Exception:
        cell_names = ()
    for nm in cell_names:
        if str(nm).upper() == upper:
            try:
                cell = table.getCellByName(nm)
                if cell is not None:
                    return cell
            except Exception:
                pass

    # 4) Positional fallback via A1 -> getCellByPosition(col, row)
    pos = _parse_cell_a1(raw)
    if pos is not None:
        col, row = pos
        try:
            cell = table.getCellByPosition(col, row)
            if cell is not None:
                return cell
        except Exception:
            pass

    try:
        nrows = table.getRows().getCount()
        ncols = table.getColumns().getCount()
        dims = "%dx%d" % (nrows, ncols)
    except Exception:
        dims = "unknown size"
    sample = ", ".join(str(n) for n in cell_names[:20])
    if len(cell_names) > 20:
        sample += ", ... (%d total)" % len(cell_names)
    raise RuntimeError(
        "Cell %r not found in table %r (%s).%s"
        % (cell_ref, getattr(table, "Name", "?"), dims,
           (" Available cells: " + sample) if sample else "")
    )


def _apply_single_cell_edit(table, cell_ref, text=None, background_color=None,
                            bold=None, font_color=None, font_name=None,
                            font_size=None):
    """Apply text and/or styling to one resolved Writer table cell."""
    cell = _resolve_table_cell(table, cell_ref)
    done = []
    if text is not None:
        cell.setString(str(text))
        done.append("cell_text")
    if background_color is not None:
        cell.BackColor = _hex_color(background_color)
        try:
            cell.BackTransparent = False
        except Exception:
            pass
        done.append("background")
    if any(v is not None for v in (bold, font_color, font_name, font_size)):
        cur = cell.getText().createTextCursor()
        cur.gotoEnd(True)
        if bold is not None:
            w = 150.0 if bold else 100.0
            cur.CharWeight = w
            try:
                cur.CharWeightComplex = w
            except Exception:
                pass
        if font_color is not None:
            cur.CharColor = _hex_color(font_color)
        if font_name is not None:
            fn = str(font_name)
            for p in ("CharFontName", "CharFontNameComplex", "CharFontNameAsian"):
                try:
                    cur.setPropertyValue(p, fn)
                except Exception:
                    pass
        if font_size is not None:
            fs = float(font_size)
            for p in ("CharHeight", "CharHeightComplex", "CharHeightAsian"):
                try:
                    cur.setPropertyValue(p, fs)
                except Exception:
                    pass
        done.append("cell_style")
    return done


def tool_writer_edit_table(args):
    doc = _require_writer()
    table = _resolve_table(doc, args)
    actions = []
    cells_updated = 0

    with _lock_controllers(doc):
        if args.get("insert_rows"):
            table.getRows().insertByIndex(int(args.get("at_row", 0)),
                                          int(args["insert_rows"]))
            actions.append("insert_rows")
        if args.get("delete_rows"):
            table.getRows().removeByIndex(int(args.get("at_row", 0)),
                                          int(args["delete_rows"]))
            actions.append("delete_rows")
        if args.get("insert_columns"):
            table.getColumns().insertByIndex(int(args.get("at_column", 0)),
                                             int(args["insert_columns"]))
            actions.append("insert_columns")
        if args.get("delete_columns"):
            table.getColumns().removeByIndex(int(args.get("at_column", 0)),
                                             int(args["delete_columns"]))
            actions.append("delete_columns")
        if args.get("merge"):
            start, _, end = str(args["merge"]).partition(":")
            start_s = start.strip().upper()
            end_s = (end.strip().upper() if end.strip() else start_s)
            cur = table.createCursorByCellName(start_s)
            if cur is None:
                raise RuntimeError("Merge start cell %r not found in table %r."
                                   % (start_s, table.Name))
            if not cur.gotoCellByName(end_s, True):
                raise RuntimeError("Merge end cell %r not found in table %r."
                                   % (end_s, table.Name))
            cur.mergeRange()
            actions.append("merge")

        # Single-cell edit
        if args.get("cell"):
            done = _apply_single_cell_edit(
                table,
                args["cell"],
                text=args.get("text"),
                background_color=args.get("background_color"),
                bold=args.get("bold"),
                font_color=args.get("font_color"),
                font_name=args.get("font_name"),
                font_size=args.get("font_size"),
            )
            for d in done:
                if d not in actions:
                    actions.append(d)
            if done:
                cells_updated += 1

        # Batch multi-cell edits: dict {'E2': 'val', 'E3': {'text': ..., 'background_color': ...}}
        # or list [{'cell': 'E2', 'text': ..., 'background_color': ...}]
        batch_cells = args.get("cells")
        if batch_cells:
            entries = []
            if isinstance(batch_cells, dict):
                for cname, spec in batch_cells.items():
                    if isinstance(spec, dict):
                        entries.append((cname, spec))
                    else:
                        entries.append((cname, {"text": "" if spec is None else str(spec)}))
            elif isinstance(batch_cells, list):
                for item in batch_cells:
                    if not isinstance(item, dict) or not item.get("cell"):
                        raise RuntimeError("Each entry in 'cells' list must be an object with a 'cell' key.")
                    entries.append((item["cell"], item))
            else:
                raise RuntimeError("'cells' must be an object mapping cell names or a list of {cell, ...} objects.")
            for cname, spec in entries:
                done = _apply_single_cell_edit(
                    table,
                    cname,
                    text=spec.get("text"),
                    background_color=spec.get("background_color"),
                    bold=spec.get("bold"),
                    font_color=spec.get("font_color"),
                    font_name=spec.get("font_name"),
                    font_size=spec.get("font_size"),
                )
                for d in done:
                    if d not in actions:
                        actions.append(d)
                if done:
                    cells_updated += 1

    out = {"table": table.Name, "actions": actions}
    if cells_updated:
        out["cells_updated"] = cells_updated
    return out


def _resolve_table(doc, args):
    tables = doc.getTextTables()
    name = args.get("name")
    if name not in (None, ""):
        if not tables.hasByName(name):
            raise RuntimeError("No table named %r. Tables: %s"
                               % (name, ", ".join(tables.getElementNames())))
        return tables.getByName(name)
    if tables.getCount() == 0:
        raise RuntimeError("The document has no tables.")
    return tables.getByIndex(int(args.get("index", 0)))


def tool_writer_sort_table(args):
    """Sort a Writer table's data rows by one key column. Reads the grid, sorts
    in Python (numeric-aware), writes cell text back."""
    doc = _require_writer()
    table = _resolve_table(doc, args)
    nrows = table.getRows().getCount()
    ncols = table.getColumns().getCount()
    key = int(args.get("key_column", 0))
    if key < 0 or key >= ncols:
        raise RuntimeError("key_column %d out of range (0..%d)." % (key, ncols - 1))
    has_header = bool(args.get("has_header", True))
    descending = bool(args.get("descending", False))
    grid = [[table.getCellByPosition(c, r).getString() for c in range(ncols)]
            for r in range(nrows)]
    head = grid[:1] if has_header else []
    body = grid[1:] if has_header else grid

    def _k(row):
        v = row[key] if key < len(row) else ""
        try:
            return (0, float(str(v).replace(",", "").strip()))  # numbers first
        except (ValueError, TypeError):
            return (1, str(v).lower())

    body.sort(key=_k, reverse=descending)
    # ponytail: sorts by cell text and writes text back; a numeric cell keeps its
    # digits as text (number-recognition is a display concern, not stored value).
    ordered = head + body
    for r in range(nrows):
        for c in range(ncols):
            table.getCellByPosition(c, r).setString(ordered[r][c])
    return {"table": table.Name, "rows_sorted": len(body),
            "key_column": key, "descending": descending}


def tool_writer_convert_table(args):
    """Convert a Writer table to delimited text ('to_text'), or a range of body
    paragraphs to a table ('to_table')."""
    doc = _require_writer()
    from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK
    direction = str(args.get("direction", "to_text")).lower()
    sep = args.get("separator")
    if sep is None or sep == "":
        sep = "\t"
    text = doc.getText()
    if direction == "to_text":
        table = _resolve_table(doc, args)
        nr, nc = table.getRows().getCount(), table.getColumns().getCount()
        grid = [[table.getCellByPosition(c, r).getString() for c in range(nc)]
                for r in range(nr)]
        els = []
        en = text.createEnumeration()
        while en.hasMoreElements():
            els.append(en.nextElement())
        ti = next((i for i, e in enumerate(els)
                   if e.supportsService("com.sun.star.text.TextTable")
                   and getattr(e, "Name", None) == table.Name), None)
        if ti is not None and ti + 1 < len(els):
            ins = text.createTextCursorByRange(els[ti + 1].getStart())
        else:
            ins = text.createTextCursorByRange(text.getEnd())
        for row in grid:
            text.insertString(ins, sep.join(row), False)
            text.insertControlCharacter(ins, PARAGRAPH_BREAK, False)
        text.removeTextContent(table)
        return {"direction": "to_text", "rows": nr, "columns": nc}
    if direction == "to_table":
        start = int(args["start"])
        count = int(args.get("count", 1))
        if count < 1:
            raise RuntimeError("count must be >= 1.")
        paras = [p for _, p in _writer_paragraphs(doc)]
        n = len(paras)
        if start < 0 or start >= n:
            raise RuntimeError("No body paragraph at index %d (document has %d)."
                               % (start, n))
        end = min(start + count, n)
        rows = [paras[i].getString().split(sep) for i in range(start, end)]
        ncols = max((len(r) for r in rows), default=1)
        rows = [r + [""] * (ncols - len(r)) for r in rows]
        table = doc.createInstance("com.sun.star.text.TextTable")
        table.initialize(len(rows), ncols)
        text.insertTextContent(
            text.createTextCursorByRange(paras[start].getStart()), table, False)
        for r in range(len(rows)):
            for c in range(ncols):
                table.getCellByPosition(c, r).setString(rows[r][c])
        # The table is not a paragraph, so the source paragraphs keep their
        # indices — delete them with the same range logic as delete_paragraphs.
        paras = [p for _, p in _writer_paragraphs(doc)]
        n = len(paras)
        if end < n:
            left, right = paras[start].getStart(), paras[end].getStart()
        else:
            left, right = paras[start - 1].getEnd(), paras[n - 1].getEnd()
        cur = text.createTextCursorByRange(left)
        cur.gotoRange(right, True)
        cur.setString("")
        return {"direction": "to_table", "table": table.Name,
                "rows": len(rows), "columns": ncols}
    raise RuntimeError("direction must be 'to_text' or 'to_table'.")


def tool_writer_table_formula(args):
    """Set a formula in a Writer table cell (e.g. '=<A1>+<A2>' or 'sum <A1:A3>')
    and return the computed value."""
    doc = _require_writer()
    table = _resolve_table(doc, args)
    cellname = args["cell"]
    formula = str(args["formula"]).lstrip("=")
    cell = _resolve_table_cell(table, cellname)
    cell.setFormula(formula)
    return {"table": table.Name, "cell": cellname,
            "formula": cell.getFormula(), "value": cell.getValue(),
            "text": cell.getString()}


def tool_writer_split_cells(args):
    """Split a table cell (or 'A1:B1' range) into N cells along columns or rows."""
    doc = _require_writer()
    table = _resolve_table(doc, args)
    into = int(args.get("into", 2))
    if into < 2:
        raise RuntimeError("into must be >= 2.")
    direction = str(args.get("direction", "columns")).lower()
    if direction not in ("columns", "rows"):
        raise RuntimeError("direction must be 'columns' or 'rows'.")
    horizontal = direction == "rows"     # bHorizontal True -> stacked rows
    cellspec = str(args["cell"])
    start, _, end = cellspec.partition(":")
    cur = table.createCursorByCellName(start)
    if end:
        cur.gotoCellByName(end, True)
    cur.splitRange(into - 1, horizontal)
    return {"table": table.Name, "cell": cellspec, "into": into,
            "direction": direction}


def tool_writer_repeat_heading_rows(args):
    """Make a table's first N rows repeat as a header on every page it spans
    (or turn that off with repeat=false). Target by 'name' or 0-based 'index'."""
    doc = _require_writer()
    table = _resolve_table(doc, args)
    repeat = bool(args.get("repeat", True))
    table.RepeatHeadline = repeat
    if repeat:
        table.HeaderRowCount = int(args.get("rows", 1))
    return {"table": table.Name, "repeat": repeat,
            "header_rows": table.HeaderRowCount}


def tool_writer_list_tables(_args):
    """List every table with 0-based index, name, dimensions, and a header-row
    preview — the discovery companion to writer_edit_table/sort/convert."""
    doc = _require_writer()
    tables = doc.getTextTables()
    out = []
    for i in range(tables.getCount()):
        t = tables.getByIndex(i)
        nr, nc = t.getRows().getCount(), t.getColumns().getCount()
        try:
            header = [t.getCellByPosition(c, 0).getString() for c in range(min(nc, 8))]
        except Exception:
            header = []
        out.append({"index": i, "name": t.Name, "rows": nr,
                    "columns": nc, "header": header})
    return {"tables": out, "count": len(out)}


TOOL_DEFS = [
    {"name": "writer_insert_table",
     "description": "Insert a table, optionally filled with data (rows of strings/numbers) and styled in one call (borders, header row, zebra banding, column_widths_pct, cell_padding_mm, font_name/font_size, repeat_header_rows). By default appends at the document end; give 'search' or 'after_index' to place it inline.",
     "inputSchema": _schema({"rows": _INT, "columns": _INT, "data": _GRID,
                             "search": dict(_STR, description="place the table after the paragraph containing this text"),
                             "after_index": dict(_INT, description="place the table after this 0-based body-paragraph index"),
                             "match_case": _BOOL,
                             "border_width_pt": _NUM,
                             "border_color": dict(_STR, description="'#RRGGBB'"),
                             "header_bold": _BOOL,
                             "header_background": dict(_STR, description="'#RRGGBB'"),
                             "header_bg": dict(_STR, description="alias for header_background '#RRGGBB'"),
                             "header_font_color": dict(_STR, description="'#RRGGBB'"),
                             "header_fg": dict(_STR, description="alias for header_font_color '#RRGGBB'"),
                             "zebra_bg": dict(_STR, description="alternating (even) body row background '#RRGGBB'"),
                             "even_row_bg": dict(_STR, description="alias for zebra_bg '#RRGGBB'"),
                             "odd_row_bg": dict(_STR, description="odd body row background '#RRGGBB'"),
                             "column_widths_pct": {"type": "array", "items": _NUM,
                                                   "description": "relative column widths summing to 100 (e.g. [15, 55, 30])"},
                             "cell_padding_mm": dict(_NUM, description="uniform cell border padding in mm (e.g. 1.8)"),
                             "font_name": _STR,
                             "font_size": _NUM,
                             "repeat_header_rows": dict(_INT, description="number of header rows repeated across page breaks")},
                            ["rows", "columns"])},
    {"name": "writer_format_table",
     "description": "Format a Writer table (by name or 0-based index): draw a full-grid border, style the header row, zebra rows, proportional column_widths_pct, cell_padding_mm, font_name/font_size, and repeat_header_rows.",
     "inputSchema": _schema({"name": dict(_STR, description="table name; or use index"),
                             "index": dict(_INT, description="0-based table index (default 0)"),
                             "border_width_pt": _NUM,
                             "border_color": dict(_STR, description="'#RRGGBB'"),
                             "header_bold": _BOOL,
                             "header_background": dict(_STR, description="'#RRGGBB'"),
                             "header_bg": dict(_STR, description="alias for header_background '#RRGGBB'"),
                             "header_font_color": dict(_STR, description="'#RRGGBB'"),
                             "header_fg": dict(_STR, description="alias for header_font_color '#RRGGBB'"),
                             "zebra_bg": dict(_STR, description="alternating (even) body row background '#RRGGBB'"),
                             "even_row_bg": dict(_STR, description="alias for zebra_bg '#RRGGBB'"),
                             "odd_row_bg": dict(_STR, description="odd body row background '#RRGGBB'"),
                             "column_widths_pct": {"type": "array", "items": _NUM,
                                                   "description": "relative column widths summing to 100"},
                             "cell_padding_mm": dict(_NUM, description="uniform cell border padding in mm"),
                             "font_name": _STR,
                             "font_size": _NUM,
                             "repeat_header_rows": dict(_INT, description="number of header rows repeated across page breaks")})},
    {"name": "writer_read_table",
     "description": "Read an existing Writer table back as a 2-D grid of cell strings. Give 'name' (from writer_list_objects / find) or a 0-based 'index' (default 0).",
     "inputSchema": _schema({"name": dict(_STR, description="table name (e.g. 'Table1')"),
                             "index": dict(_INT, description="0-based table index if no name")})},
    {"name": "writer_edit_table",
     "description": "Edit an existing Writer table (by 'name' or 0-based 'index'): insert/delete rows/columns (at_row/at_column), merge a cell range ('A1:B2'), set a single cell's text/background/font ('cell' + 'text'/'background_color'/'bold'/'font_color'/'font_name'/'font_size'), or batch-update multiple cells in one call via 'cells' ({'E2': 'val', ...} or [{cell, text, background_color, ...}]). Safely resolves RTL, case-insensitive, and split/merged cells.",
     "inputSchema": _schema({"name": _STR, "index": _INT,
                             "insert_rows": _INT, "delete_rows": _INT, "at_row": _INT,
                             "insert_columns": _INT, "delete_columns": _INT, "at_column": _INT,
                             "merge": dict(_STR, description="cell range to merge, e.g. 'A1:B2'"),
                             "cell": dict(_STR, description="single cell to edit, e.g. 'E2'"),
                             "background_color": _STR,
                             "text": dict(_STR, description="replace the 'cell' text"),
                             "bold": _BOOL,
                             "font_color": dict(_STR, description="'#RRGGBB'"),
                             "font_name": _STR,
                             "font_size": _NUM,
                             "cells": {"type": "object",
                                       "description": "batch cell edits: map {'E2': 'val', 'E3': {'text': 'x', 'background_color': '#F8FAFC', 'bold': true, 'font_color': '#000000'}}"}})},
    # --- menu coverage: Table / Format / Style / Form / Tools ---
    {"name": "writer_sort_table",
     "description": "Sort a Writer table's data rows by one key column (0-based 'key_column'), ascending or 'descending'. 'has_header' (default true) keeps row 0 pinned. Numeric-aware. Target by 'name' or 0-based 'index'.",
     "inputSchema": _schema({"name": _STR, "index": _INT,
                             "key_column": dict(_INT, description="0-based column to sort on (default 0)"),
                             "descending": _BOOL, "has_header": _BOOL})},
    {"name": "writer_convert_table",
     "description": "Convert between a table and text. direction 'to_text': turn a table (by 'name' or 0-based 'index') into rows of paragraphs, cells joined by 'separator' (default tab). direction 'to_table': turn body paragraphs [start, start+count) into a table, splitting each on 'separator' (default tab) into columns.",
     "inputSchema": _schema({"direction": dict(_STR, enum=["to_text", "to_table"]),
                             "name": _STR, "index": _INT,
                             "start": dict(_INT, description="to_table: first paragraph index (0-based)"),
                             "count": dict(_INT, description="to_table: how many paragraphs (default 1)"),
                             "separator": dict(_STR, description="cell delimiter (default tab)")},
                            ["direction"])},
    {"name": "writer_table_formula",
     "description": "Set a formula in a Writer table cell and return the computed value. Writer cell-reference syntax, e.g. '=<A1>+<A2>', '=<A1>*2', 'sum <A1:A5>'. Target the table by 'name' or 0-based 'index'.",
     "inputSchema": _schema({"cell": dict(_STR, description="cell name, e.g. 'A3'"),
                             "formula": dict(_STR, description="e.g. '=<A1>+<A2>'"),
                             "name": _STR, "index": _INT},
                            ["cell", "formula"])},
    {"name": "writer_split_cells",
     "description": "Split a table cell (or an 'A1:B1' range) into 'into' cells (default 2) along 'columns' (default) or 'rows'. Target the table by 'name' or 0-based 'index'.",
     "inputSchema": _schema({"cell": dict(_STR, description="cell 'A1' or range 'A1:B1'"),
                             "into": dict(_INT, description="number of cells to split into (default 2)"),
                             "direction": dict(_STR, enum=["columns", "rows"]),
                             "name": _STR, "index": _INT},
                            ["cell"])},
    {"name": "writer_repeat_heading_rows",
     "description": "Make a table's first 'rows' (default 1) repeat as a header on every page the table spans, or turn it off with repeat=false. Target the table by 'name' or 0-based 'index'.",
     "inputSchema": _schema({"name": _STR, "index": _INT,
                             "rows": dict(_INT, description="how many header rows (default 1)"),
                             "repeat": dict(_BOOL, description="on (default) or off")})},
    {"name": "writer_list_tables",
     "description": "List every table with 0-based index, name, row/column counts, and a header-row preview — discovery for writer_edit_table / writer_sort_table / writer_convert_table / writer_table_formula.",
     "inputSchema": _schema()},
]

register(globals(), TOOL_DEFS,
         basic=['writer_insert_table'],
         read_only=['writer_list_tables', 'writer_read_table'])
