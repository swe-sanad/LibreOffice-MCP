# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Shared tools — form controls (Writer and Calc)."""

from ..core import *      # noqa: F401,F403 - shared UNO machinery
from ..core import (_schema, _STR, _BOOL, _INT, _NUM, _SHEET)  # noqa: F401
from ..registry import register


# Everything under Writer's Form menu that instantiates without a database
# connection. ImageControl and GridControl (Table Control) are deliberately
# absent: both are data-bound and need a form/data source context.
_FORM_COMPONENTS = {
    "button": "com.sun.star.form.component.CommandButton",
    "imagebutton": "com.sun.star.form.component.ImageButton",
    "checkbox": "com.sun.star.form.component.CheckBox",
    "radio": "com.sun.star.form.component.RadioButton",
    "groupbox": "com.sun.star.form.component.GroupBox",
    "textfield": "com.sun.star.form.component.TextField",
    "label": "com.sun.star.form.component.FixedText",
    "listbox": "com.sun.star.form.component.ListBox",
    "combobox": "com.sun.star.form.component.ComboBox",
    "formatted": "com.sun.star.form.component.FormattedField",
    "date": "com.sun.star.form.component.DateField",
    "time": "com.sun.star.form.component.TimeField",
    "numeric": "com.sun.star.form.component.NumericField",
    "currency": "com.sun.star.form.component.CurrencyField",
    "pattern": "com.sun.star.form.component.PatternField",
    "file": "com.sun.star.form.component.FileControl",
    "scrollbar": "com.sun.star.form.component.ScrollBar",
    "spinbutton": "com.sun.star.form.component.SpinButton",
    "navbar": "com.sun.star.form.component.NavigationToolBar",
}

# kinds that carry a visible caption. NOT imagebutton — it shows a picture and
# has no Label property at all (setting one raises AttributeError).
_FORM_LABELLED = ("button", "checkbox", "radio", "groupbox", "label")
_FORM_LISTED = ("listbox", "combobox")

_FORM_ANCHOR_TYPES = {
    "as_character": "AS_CHARACTER",
    "as_char": "AS_CHARACTER",
    "at_character": "AT_CHARACTER",
    "at_char": "AT_CHARACTER",
    "at_paragraph": "AT_PARAGRAPH",
    "at_page": "AT_PAGE",
    "at_frame": "AT_FRAME",
}

_FORM_WRITING_MODES = {
    "lr-tb": 0,
    "ltr": 0,
    "rl-tb": 1,
    "rtl": 1,
    "context": 4,
}
_VALID_WRITING_MODE_INTS = (0, 1, 2, 3, 4, 5)

_FORM_ALIGN_MODES = {
    "left": 0,
    "center": 1,
    "right": 2,
}


def _parse_anchor_type(value):
    key = str(value).strip().lower()
    uno_name = _FORM_ANCHOR_TYPES.get(key)
    if uno_name is None:
        raise RuntimeError("anchor_type must be one of %s."
                           % sorted(_FORM_ANCHOR_TYPES))
    return uno_name


def _parse_writing_mode(value):
    if isinstance(value, bool):
        raise RuntimeError("writing_mode must be one of 'lr-tb'/'ltr' (0), "
                           "'rl-tb'/'rtl' (1), 'context' (4), or a WritingMode2 int.")
    if isinstance(value, int):
        if value not in _VALID_WRITING_MODE_INTS:
            raise RuntimeError("writing_mode int must be one of %s."
                               % list(_VALID_WRITING_MODE_INTS))
        return value
    key = str(value).strip().lower()
    if key not in _FORM_WRITING_MODES:
        raise RuntimeError("writing_mode must be one of %s or an int."
                           % sorted(_FORM_WRITING_MODES))
    return _FORM_WRITING_MODES[key]


def _parse_control_align(value):
    if isinstance(value, bool):
        raise RuntimeError("align must be one of 'left' (0), 'center' (1), 'right' (2).")
    if isinstance(value, int):
        if value not in (0, 1, 2):
            raise RuntimeError("align int must be 0 (left), 1 (center), or 2 (right).")
        return value
    key = str(value).strip().lower()
    if key not in _FORM_ALIGN_MODES:
        raise RuntimeError("align must be one of %s or 0/1/2."
                           % sorted(_FORM_ALIGN_MODES))
    return _FORM_ALIGN_MODES[key]


def _resolve_readonly(args, primary="readonly", secondary="read_only"):
    """Accept either 'readonly' or 'read_only', preferring the explicit non-None
    value for `primary` and falling back to `secondary`."""
    value = args.get(primary)
    if value is not None:
        return value
    return args.get(secondary)


def _get_psi(model):
    try:
        return model.getPropertySetInfo()
    except Exception:
        return None


def _apply_control_style_props(model, psi, args, set_prop,
                               parsed_wm=None, parsed_align=None):
    """Apply multiline, writing_mode, align, font_name, font_size, help_text,
    and tab_index (with Tabstop) using property-existence checks."""
    if args.get("multiline") is not None:
        set_prop("MultiLine", bool(args["multiline"]))
    if parsed_wm is not None:
        set_prop("WritingMode", parsed_wm)
    if parsed_align is not None:
        set_prop("Align", parsed_align)
    if args.get("font_name") is not None:
        set_prop("FontName", str(args["font_name"]))
    if args.get("font_size") is not None:
        set_prop("FontHeight", float(args["font_size"]))
    if args.get("help_text") is not None:
        set_prop("HelpText", str(args["help_text"]))
    if args.get("tab_index") is not None:
        if set_prop("TabIndex", int(args["tab_index"])):
            has_tabstop = (psi.hasPropertyByName("Tabstop")
                           if psi is not None else hasattr(model, "Tabstop"))
            if has_tabstop:
                set_prop("Tabstop", args.get("tabstop") is not False)


def _resolve_writer_table_cell(doc, table_ref, cell_ref, replace_cell_text=False):
    tables = doc.getTextTables()
    if isinstance(table_ref, bool):
        raise RuntimeError("'table' must be a table name or 0-based integer index.")
    if isinstance(table_ref, int):
        if table_ref < 0 or table_ref >= tables.getCount():
            raise RuntimeError("Table index %d out of range (%d tables)."
                               % (table_ref, tables.getCount()))
        table_obj = tables.getByIndex(table_ref)
    else:
        tname = str(table_ref)
        if tables.hasByName(tname):
            table_obj = tables.getByName(tname)
        elif tname.isdigit():
            tidx = int(tname)
            if tidx < 0 or tidx >= tables.getCount():
                raise RuntimeError("Table index %d out of range (%d tables)."
                                   % (tidx, tables.getCount()))
            table_obj = tables.getByIndex(tidx)
        else:
            raise RuntimeError("No table named %r. Tables: %s"
                               % (tname, ", ".join(tables.getElementNames())))
    table_name = getattr(table_obj, "Name", None)
    if not table_name:
        try:
            table_name = table_obj.getName()
        except Exception:
            table_name = str(table_ref)
    cell_name = str(cell_ref).strip()
    try:
        cell_obj = table_obj.getCellByName(cell_name)
    except Exception:
        cell_obj = None
    if cell_obj is None:
        raise RuntimeError("No cell %r in table %r." % (cell_name, table_name))
    if replace_cell_text:
        cell_obj.setString("")
    target_text = cell_obj.getText()
    cursor = target_text.createTextCursorByRange(target_text.getEnd())
    return target_text, cursor, table_name, cell_name


def _doc_draw_pages(doc):
    """Yield (sheet_name_or_None, draw_page) for Writer or each Calc sheet."""
    ub = _bridge()
    if ub.is_calc(doc):
        sheets = doc.getSheets()
        for i in range(sheets.getCount()):
            sheet = sheets.getByIndex(i)
            try:
                sheet_name = sheet.getName()
            except Exception:
                sheet_name = getattr(sheet, "Name", None)
            yield sheet_name, sheet.getDrawPage()
    else:
        yield None, doc.getDrawPage()


def _extract_shape_meta(shape):
    """Extract anchor_type, width_mm, height_mm from a ControlShape."""
    meta = {}
    try:
        anchor = getattr(shape, "AnchorType", None)
        if anchor is not None:
            meta["anchor_type"] = _enum_value(anchor)
    except Exception:
        pass
    try:
        sz = shape.getSize() if hasattr(shape, "getSize") else getattr(shape, "Size", None)
        if sz is None:
            sz = getattr(shape, "Size", None)
        if sz is not None:
            meta["width_mm"] = round(sz.Width / 100.0, 1)
            meta["height_mm"] = round(sz.Height / 100.0, 1)
    except Exception:
        pass
    return meta


def _draw_page_shape_meta(dp):
    """Build best-effort lookup tables from a DrawPage's ControlShapes."""
    entries = []
    by_name = {}
    try:
        count = dp.getCount()
    except Exception:
        return entries, by_name
    for i in range(count):
        try:
            shape = dp.getByIndex(i)
        except Exception:
            continue
        try:
            ctrl = shape.getControl()
        except Exception:
            continue
        if ctrl is None:
            continue
        meta = _extract_shape_meta(shape)
        if not meta:
            continue
        entries.append((ctrl, meta))
        cname = getattr(ctrl, "Name", None)
        if cname and cname not in by_name:
            by_name[cname] = meta
    return entries, by_name


def _lookup_shape_meta(model, entries, by_name):
    for ctrl, meta in entries:
        if ctrl is model:
            return meta
        try:
            if ctrl == model:
                return meta
        except Exception:
            pass
    name = getattr(model, "Name", None)
    if name:
        return by_name.get(name)
    return None


def _iter_form_controls(doc, include_shapes=False):
    """Yield (sheet_name, form_name, control_model, shape_meta) over every
    form control in the active document."""
    for sheet_name, dp in _doc_draw_pages(doc):
        try:
            forms = dp.getForms()
        except Exception:
            continue
        if include_shapes:
            shape_entries, shape_by_name = _draw_page_shape_meta(dp)
        else:
            shape_entries, shape_by_name = [], {}
        for fi in range(forms.getCount()):
            form = forms.getByIndex(fi)
            for ci in range(form.getCount()):
                model = form.getByIndex(ci)
                meta = (_lookup_shape_meta(model, shape_entries, shape_by_name)
                        if include_shapes else None)
                yield sheet_name, form.Name, model, meta


def _form_controls(doc):
    """Yield (form_name, control_model) over every form control in the active
    document — the Writer draw page, or each Calc sheet's draw page."""
    for _, form_name, model, _ in _iter_form_controls(doc, include_shapes=False):
        yield form_name, model


def _control_info(model):
    info = {"name": getattr(model, "Name", "")}
    try:
        comp = [s for s in model.getSupportedServiceNames() if ".component." in s]
        info["type"] = comp[0].rsplit(".", 1)[-1] if comp else ""
    except Exception:
        info["type"] = ""
    psi = _get_psi(model)
    if psi is not None:
        for p in ("Label", "Text", "DefaultText", "State", "Enabled",
                  "ReadOnly", "MultiLine", "WritingMode", "Align",
                  "FontName", "FontHeight", "HelpText", "TabIndex", "Tabstop"):
            try:
                if psi.hasPropertyByName(p):
                    info[p] = _jsonable(getattr(model, p))
            except Exception:
                pass
    return info


def tool_insert_form_control(args):
    ub = _bridge()
    doc = _current_doc()
    kind = str(args.get("kind", "button")).lower()
    service = _FORM_COMPONENTS.get(kind)
    if service is None:
        raise RuntimeError("kind must be one of %s" % sorted(_FORM_COMPONENTS))

    # Validate enums/modes and placement targets before creating any UNO object
    uno_anchor = (_parse_anchor_type(args["anchor_type"])
                  if args.get("anchor_type") is not None else None)
    parsed_wm = (_parse_writing_mode(args["writing_mode"])
                 if args.get("writing_mode") is not None else None)
    parsed_align = (_parse_control_align(args["align"])
                    if args.get("align") is not None else None)

    has_table = args.get("table") is not None
    has_cell = args.get("cell") is not None
    if has_table != has_cell:
        raise RuntimeError("Both 'table' and 'cell' are required when targeting "
                           "a Writer table cell.")
    has_para = args.get("paragraph_index") is not None
    has_search = args.get("search") is not None
    target_count = int(has_table) + int(has_para) + int(has_search)
    if target_count > 1:
        raise RuntimeError("Pass at most one placement target: 'table'+'cell', "
                           "'paragraph_index', or 'search'.")

    is_calc = ub.is_calc(doc)
    if is_calc and target_count > 0:
        raise RuntimeError("Writer text placement ('table'/'cell', "
                           "'paragraph_index', 'search') requires a Writer document.")
    if is_calc and uno_anchor is not None:
        raise RuntimeError("anchor_type is only supported in Writer documents.")

    target_text = None
    cursor = None
    placed_table = None
    placed_cell = None
    target_sheet = None

    if is_calc:
        target_sheet = _resolve_sheet(doc, args.get("sheet"))
    elif target_count > 0:
        if uno_anchor == "AT_PAGE":
            raise RuntimeError("anchor_type 'AT_PAGE' cannot be combined with "
                               "Writer text placement ('table'/'cell', "
                               "'paragraph_index', or 'search').")
        if has_table:
            target_text, cursor, placed_table, placed_cell = (
                _resolve_writer_table_cell(
                    doc, args["table"], args["cell"],
                    bool(args.get("replace_cell_text", False))))
        elif has_para:
            idx = int(args["paragraph_index"])
            paras = [p for _, p in _writer_paragraphs(doc)]
            if idx < 0 or idx >= len(paras):
                raise RuntimeError("No body paragraph at index %d (document "
                                   "has %d)." % (idx, len(paras)))
            target_text = doc.getText()
            cursor = target_text.createTextCursorByRange(paras[idx].getEnd())
        else:
            rng = _writer_find_first(doc, args["search"],
                                     args.get("match_case", False))
            if rng is None:
                raise RuntimeError("Search text %r not found." % args["search"])
            target_text = rng.getText()
            cursor = target_text.createTextCursorByRange(rng.getEnd())
        if uno_anchor is None:
            uno_anchor = "AS_CHARACTER"
    elif uno_anchor is not None and uno_anchor != "AT_PAGE":
        target_text, cursor = _writer_end_cursor(doc)

    model = doc.createInstance(service)
    psi = _get_psi(model)
    applied = []

    def _set_prop(prop, value):
        if psi is not None and not psi.hasPropertyByName(prop):
            return False
        try:
            setattr(model, prop, value)
            applied.append(prop)
            return True
        except Exception:
            return False

    if kind in _FORM_LABELLED and args.get("label") is not None:
        model.Label = args["label"]
        applied.append("Label")
    if kind == "textfield" and args.get("text") is not None:
        model.DefaultText = args["text"]
        applied.append("DefaultText")
    if kind in _FORM_LISTED and args.get("items"):
        model.StringItemList = tuple(str(x) for x in args["items"])
        model.Dropdown = True
        applied.append("StringItemList")
    if kind in ("button", "imagebutton") and args.get("url"):
        model.ButtonType = _uno_enum("com.sun.star.form.FormButtonType", "URL")
        model.TargetURL = args["url"]
        applied.append("TargetURL")
    if kind == "imagebutton" and args.get("image"):
        model.ImageURL = _to_url(args["image"])
        applied.append("ImageURL")
    # numeric-family defaults and bounds; cast explicitly before setting on UNO model
    for arg, prop, caster in (
        ("value", "DefaultValue", float),
        ("min", "ValueMin", float),
        ("max", "ValueMax", float),
        ("decimals", "DecimalAccuracy", int),
        ("format", "EditMask", str),
        ("currency", "CurrencySymbol", str),
    ):
        raw_val = args.get(arg)
        if raw_val is not None:
            _set_prop(prop, caster(raw_val))
    if args.get("required") is not None:
        _set_prop("Required", bool(args["required"]))
    readonly_val = _resolve_readonly(args, "readonly", "read_only")
    if readonly_val is not None:
        _set_prop("ReadOnly", bool(readonly_val))
    _apply_control_style_props(model, psi, args, _set_prop,
                               parsed_wm=parsed_wm, parsed_align=parsed_align)
    if args.get("name"):
        model.Name = args["name"]

    shape = doc.createInstance("com.sun.star.drawing.ControlShape")
    size = _uno_struct("com.sun.star.awt.Size")
    size.Width = _mm100(args.get("width_mm", 40))
    size.Height = _mm100(args.get("height_mm", 10))
    shape.setSize(size)
    if uno_anchor != "AS_CHARACTER":
        pos = _uno_struct("com.sun.star.awt.Point")
        pos.X = _mm100(args.get("x_mm", 10))
        pos.Y = _mm100(args.get("y_mm", 10))
        shape.setPosition(pos)
    if uno_anchor is not None:
        shape.AnchorType = _uno_enum(
            "com.sun.star.text.TextContentAnchorType", uno_anchor)
    shape.setControl(model)

    if is_calc:
        target_sheet.getDrawPage().add(shape)
    elif target_text is not None:
        target_text.insertTextContent(cursor, shape, False)
    else:
        doc.getDrawPage().add(shape)

    label_val = args.get("label")
    text_val = args.get("text")
    out = {"inserted": kind, "name": model.Name,
           "label": (label_val if label_val is not None
                     else (text_val if text_val is not None else "")),
           "applied": applied}
    if uno_anchor is not None:
        out["anchor_type"] = uno_anchor
    if placed_table is not None:
        out["table"] = placed_table
        out["cell"] = placed_cell
    if target_sheet is not None:
        out["sheet"] = target_sheet.getName()
    return out


def tool_form_control(args):
    """List form controls (action 'list') or set an existing control's
    properties by name (action 'set'): label, value, state, enabled,
    read_only/readonly, items, multiline, writing_mode, align, font_name,
    font_size, help_text, tab_index. Works on Writer and Calc form controls."""
    doc = _current_doc()
    action = str(args.get("action", "list")).lower()
    if action == "list":
        out = []
        for sheet_name, form_name, model, shape_meta in _iter_form_controls(
                doc, include_shapes=True):
            entry = _control_info(model)
            entry["form"] = form_name
            if sheet_name is not None:
                entry["sheet"] = sheet_name
            if shape_meta:
                entry.update(shape_meta)
            out.append(entry)
        return {"controls": out, "count": len(out)}
    if action != "set":
        raise RuntimeError("action must be 'list' or 'set'.")
    parsed_wm = (_parse_writing_mode(args["writing_mode"])
                 if args.get("writing_mode") is not None else None)
    parsed_align = (_parse_control_align(args["align"])
                    if args.get("align") is not None else None)
    name = args["name"]
    target = None
    for _, model in _form_controls(doc):
        if getattr(model, "Name", None) == name:
            target = model
            break
    if target is None:
        raise RuntimeError("No form control named %r." % name)
    psi = target.getPropertySetInfo()
    applied = []

    def _set(prop, value):
        if psi.hasPropertyByName(prop):
            setattr(target, prop, value)
            applied.append(prop)
            return True
        return False

    if args.get("label") is not None:
        _set("Label", str(args["label"]))
    if args.get("value") is not None:
        if not _set("DefaultText", str(args["value"])):
            _set("Text", str(args["value"]))
    if args.get("state") is not None:    # checkbox/radio: 0 off, 1 on, 2 tristate
        _set("DefaultState", int(args["state"]))
        _set("State", int(args["state"]))
    if args.get("enabled") is not None:
        _set("Enabled", bool(args["enabled"]))
    readonly_val = _resolve_readonly(args, "read_only", "readonly")
    if readonly_val is not None:
        _set("ReadOnly", bool(readonly_val))
    if args.get("items") is not None:
        _set("StringItemList", tuple(str(x) for x in args["items"]))
    _apply_control_style_props(target, psi, args, _set,
                               parsed_wm=parsed_wm, parsed_align=parsed_align)
    if not applied:
        raise RuntimeError(
            "Give at least one of: label, value, state, enabled, "
            "read_only/readonly, items, multiline, writing_mode, align, "
            "font_name, font_size, help_text, tab_index.")
    return {"name": name, "applied": applied}


TOOL_DEFS = [
    {"name": "insert_form_control",
     "description": "Insert a form control into a Calc sheet (optional 'sheet') or Writer document — the whole Form menu. Position and size in mm. In Writer, pass 'anchor_type' (AS_CHARACTER/as_char, AT_CHARACTER/at_char, AT_PARAGRAPH/at_paragraph, AT_PAGE/at_page, AT_FRAME/at_frame) and optional text placement ('table'+'cell' with optional 'replace_cell_text', 'paragraph_index', or 'search'); for AS_CHARACTER, x_mm/y_mm are ignored. Supports readonly (alias read_only), multiline, writing_mode (lr-tb/ltr/rl-tb/rtl/context or int), align (left/center/right or 0/1/2), font_name, font_size, help_text (ODF form:title / PDF AcroForm /TU), and tab_index (enables Tabstop unless disabled). Export with export_document form_fields=true to turn these into fillable PDF fields. (Image Control and Table Control are database-bound and need a data source, so they are not offered here.)",
     "inputSchema": _schema({"kind": dict(_STR, enum=sorted(_FORM_COMPONENTS)),
                             "label": dict(_STR, description="caption (button/checkbox/radio/groupbox/label)"),
                             "text": dict(_STR, description="default text (textfield)"),
                             "items": {"type": "array", "items": _STR, "description": "entries (listbox/combobox)"},
                             "url": dict(_STR, description="button target URL / dispatch command"),
                             "image": dict(_STR, description="picture file path (imagebutton)"),
                             "name": dict(_STR, description="control name"),
                             "value": dict(_NUM, description="default value (numeric family)"),
                             "min": dict(_NUM, description="minimum (numeric family)"),
                             "max": dict(_NUM, description="maximum (numeric family)"),
                             "decimals": dict(_INT, description="decimal places (numeric/currency)"),
                             "currency": dict(_STR, description="currency symbol"),
                             "format": dict(_STR, description="edit mask (pattern control)"),
                             "required": dict(_BOOL, description="must be filled in"),
                             "readonly": dict(_BOOL, description="read-only control (alias: read_only)"),
                             "read_only": dict(_BOOL, description="alias for readonly"),
                             "multiline": dict(_BOOL, description="allow multi-line text input (MultiLine)"),
                             "writing_mode": {"description": "WritingMode2: 'lr-tb'/'ltr' (0), 'rl-tb'/'rtl' (1), 'context' (4), or int"},
                             "align": {"description": "text alignment: 'left' (0), 'center' (1), 'right' (2), or 0/1/2"},
                             "font_name": dict(_STR, description="control font family name (FontName)"),
                             "font_size": dict(_NUM, description="control font size in pt (FontHeight)"),
                             "help_text": dict(_STR, description="tooltip / accessible description (HelpText; ODF form:title / PDF AcroForm /TU)"),
                             "tab_index": dict(_INT, description="tab order index (TabIndex; also enables Tabstop unless tabstop=false)"),
                             "tabstop": dict(_BOOL, description="explicitly enable/disable Tabstop when setting tab_index"),
                             "anchor_type": dict(_STR, description="Writer anchor: AS_CHARACTER/as_char, AT_CHARACTER/at_char, AT_PARAGRAPH/at_paragraph, AT_PAGE/at_page, AT_FRAME/at_frame"),
                             "table": {"description": "Writer table name or 0-based index (use with 'cell')"},
                             "cell": dict(_STR, description="Writer table cell name, e.g. 'B2' (use with 'table')"),
                             "replace_cell_text": dict(_BOOL, description="clear existing cell text before inserting (default false)"),
                             "paragraph_index": dict(_INT, description="0-based Writer body paragraph index to anchor at"),
                             "search": dict(_STR, description="Writer text substring to anchor after"),
                             "match_case": dict(_BOOL, description="case-sensitive search matching (default false)"),
                             "sheet": _SHEET,
                             "x_mm": _NUM, "y_mm": _NUM,
                             "width_mm": _NUM, "height_mm": _NUM},
                            ["kind"])},
    {"name": "form_control",
     "description": "Manage existing form controls (Writer or Calc). action 'list' returns each control's form/name/type/props (including MultiLine, WritingMode, Align, FontName, FontHeight, HelpText, TabIndex, Tabstop) plus sheet (Calc) and anchor_type/width_mm/height_mm when discoverable from DrawPage shapes; action 'set' updates a control by 'name': label, value, state (0/1/2), enabled, read_only (alias readonly), items (listbox), multiline, writing_mode, align, font_name, font_size, help_text, tab_index.",
     "inputSchema": _schema({"action": dict(_STR, enum=["list", "set"]),
                             "name": dict(_STR, description="control name (set)"),
                             "label": _STR, "value": _STR, "state": _INT,
                             "enabled": _BOOL,
                             "read_only": dict(_BOOL, description="read-only control (alias: readonly)"),
                             "readonly": dict(_BOOL, description="alias for read_only"),
                             "items": {"type": "array", "items": _STR},
                             "multiline": dict(_BOOL, description="allow multi-line text input (MultiLine)"),
                             "writing_mode": {"description": "WritingMode2: 'lr-tb'/'ltr' (0), 'rl-tb'/'rtl' (1), 'context' (4), or int"},
                             "align": {"description": "text alignment: 'left' (0), 'center' (1), 'right' (2), or 0/1/2"},
                             "font_name": dict(_STR, description="control font family name (FontName)"),
                             "font_size": dict(_NUM, description="control font size in pt (FontHeight)"),
                             "help_text": dict(_STR, description="tooltip / accessible description (HelpText)"),
                             "tab_index": dict(_INT, description="tab order index (TabIndex; also enables Tabstop unless tabstop=false)"),
                             "tabstop": dict(_BOOL, description="explicitly enable/disable Tabstop when setting tab_index")})},
]

register(globals(), TOOL_DEFS, basic=['insert_form_control'], read_only=[])
