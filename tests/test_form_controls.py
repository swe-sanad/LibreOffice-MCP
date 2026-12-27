# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline unit tests for insert_form_control and form_control upgrades.

Exercises schema definitions, new model properties, Writer text/table-cell
anchoring, Calc sheet targeting, form_control list/set, and validation errors
against lightweight in-memory UNO fakes (no LibreOffice process required).
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp"))
import libreoffice_mcp as m  # noqa: E402
from loconn import core as _core  # noqa: E402
from loconn.tools import shared_forms as _sf  # noqa: E402


class _FakeEnum:
    def __init__(self, type_name, value):
        self.typeName = type_name
        self.value = value

    def __eq__(self, other):
        return (isinstance(other, _FakeEnum)
                and self.typeName == other.typeName
                and self.value == other.value)

    def __repr__(self):
        return "_FakeEnum(%r, %r)" % (self.typeName, self.value)


class _FakeStruct:
    def __init__(self, type_name):
        self._type = type_name


class _FakePSI:
    def __init__(self, props):
        self._props = set(props)

    def hasPropertyByName(self, name):
        return name in self._props


class _FakeModel:
    def __init__(self, service, props=None, initial=None):
        self._service = service
        default_props = {
            "Name", "Label", "Text", "DefaultText", "State", "DefaultState",
            "Enabled", "ReadOnly", "Required", "StringItemList", "Dropdown",
            "MultiLine", "WritingMode", "Align", "FontName", "FontHeight",
            "HelpText", "TabIndex", "Tabstop",
            "DefaultValue", "ValueMin", "ValueMax", "DecimalAccuracy",
            "EditMask", "CurrencySymbol",
        }
        self._psi = _FakePSI(default_props if props is None else props)
        self.Name = ""
        if initial:
            for k, v in initial.items():
                setattr(self, k, v)

    def getSupportedServiceNames(self):
        return (self._service,)

    def getPropertySetInfo(self):
        return self._psi


class _FakeSize:
    def __init__(self, width, height):
        self.Width = width
        self.Height = height


class _FakeShape:
    def __init__(self):
        self.size = None
        self.pos = None
        self.AnchorType = None
        self.control = None

    def setSize(self, sz):
        self.size = (sz.Width, sz.Height)

    def getSize(self):
        if self.size is None:
            return None
        return _FakeSize(self.size[0], self.size[1])

    def setPosition(self, pt):
        self.pos = (pt.X, pt.Y)

    def setControl(self, model):
        self.control = model

    def getControl(self):
        return self.control


class _FakeCollection:
    def __init__(self, items):
        self._items = list(items)

    def getCount(self):
        return len(self._items)

    def getByIndex(self, i):
        return self._items[i]


class _FakeForm:
    def __init__(self, name, models):
        self.Name = name
        self._models = list(models)

    def getCount(self):
        return len(self._models)

    def getByIndex(self, i):
        return self._models[i]


class _FakeDrawPage:
    def __init__(self, forms=None, shapes=None):
        self.added = []
        self._forms = list(forms or [])
        self._shapes = list(shapes or [])

    def add(self, shape):
        self.added.append(shape)
        self._shapes.append(shape)

    def getForms(self):
        return _FakeCollection(self._forms)

    def getCount(self):
        return len(self._shapes)

    def getByIndex(self, i):
        return self._shapes[i]


class _FakeDrawPageNoShapes:
    """Minimal DrawPage fake without shape enumeration (getCount/getByIndex)."""
    def __init__(self, forms=None):
        self._forms = list(forms or [])

    def getForms(self):
        return _FakeCollection(self._forms)


class _FakeCursor:
    def __init__(self, rng):
        self.rng = rng


class _FakeText:
    def __init__(self, label="body", content="", paragraphs=None):
        self.label = label
        self.content = content
        self.inserted = []
        self._paragraphs = list(paragraphs or [])

    def getEnd(self):
        return ("end", self.label, len(self.content))

    def getString(self):
        return self.content

    def createTextCursorByRange(self, rng):
        return _FakeCursor(rng)

    def insertTextContent(self, cursor, obj, absorb):
        self.inserted.append((cursor.rng, obj, absorb))

    def createEnumeration(self):
        return _FakeListEnum(self._paragraphs)


class _FakeListEnum:
    def __init__(self, items):
        self._items = list(items)
        self._i = 0

    def hasMoreElements(self):
        return self._i < len(self._items)

    def nextElement(self):
        item = self._items[self._i]
        self._i += 1
        return item


class _FakeParagraph:
    def __init__(self, text, index):
        self._text = text
        self._index = index

    def supportsService(self, name):
        return name == "com.sun.star.text.Paragraph"

    def getEnd(self):
        return ("para_end", self._index, self._text)


class _FakeRange:
    def __init__(self, text_obj, end_token):
        self._text_obj = text_obj
        self._end_token = end_token

    def getText(self):
        return self._text_obj

    def getEnd(self):
        return self._end_token


class _FakeCell:
    def __init__(self, name, content="existing"):
        self.name = name
        self.text = _FakeText(label="cell:" + name, content=content)

    def getText(self):
        return self.text

    def setString(self, s):
        self.text.content = s


class _FakeTable:
    def __init__(self, name, cells):
        self.Name = name
        self._cells = dict(cells)

    def getName(self):
        return self.Name

    def getCellByName(self, name):
        return self._cells.get(name)


class _FakeNamedCollection:
    def __init__(self, items):
        self._items = list(items)
        self._by_name = {getattr(x, "Name", x.getName()): x for x in self._items}

    def getCount(self):
        return len(self._items)

    def getByIndex(self, i):
        return self._items[i]

    def hasByName(self, name):
        return name in self._by_name

    def getByName(self, name):
        return self._by_name[name]

    def getElementNames(self):
        return list(self._by_name.keys())


class _FakeBridge:
    def __init__(self, doc_type):
        self._doc_type = doc_type

    def is_calc(self, _doc):
        return self._doc_type == "calc"

    def is_writer(self, _doc):
        return self._doc_type == "writer"


class _FakeWriterDoc:
    def __init__(self, tables=None, paragraphs=None, search_hits=None,
                 draw_page=None, model_props=None):
        self.draw_page = draw_page or _FakeDrawPage()
        self.tables = list(tables or [])
        self.text = _FakeText(label="body", paragraphs=paragraphs or [])
        self.search_hits = dict(search_hits or {})
        self.model_props = model_props
        self.created_models = []
        self.created_shapes = []

    def createInstance(self, service):
        if service == "com.sun.star.drawing.ControlShape":
            s = _FakeShape()
            self.created_shapes.append(s)
            return s
        model = _FakeModel(service, props=self.model_props)
        self.created_models.append(model)
        return model

    def getDrawPage(self):
        return self.draw_page

    def getText(self):
        return self.text

    def getTextTables(self):
        return _FakeNamedCollection(self.tables)


class _FakeSheet:
    def __init__(self, name, forms=None, shapes=None):
        self.Name = name
        self.draw_page = _FakeDrawPage(forms=forms, shapes=shapes)

    def getName(self):
        return self.Name

    def getDrawPage(self):
        return self.draw_page


class _FakeCalcController:
    def __init__(self, active_sheet):
        self._active = active_sheet

    def getActiveSheet(self):
        return self._active


class _FakeCalcDoc:
    def __init__(self, sheets, active_index=0):
        self._sheets = list(sheets)
        self._active_index = active_index
        self.created_models = []
        self.created_shapes = []

    def createInstance(self, service):
        if service == "com.sun.star.drawing.ControlShape":
            s = _FakeShape()
            self.created_shapes.append(s)
            return s
        model = _FakeModel(service)
        self.created_models.append(model)
        return model

    def getSheets(self):
        return _FakeNamedCollection(self._sheets)

    def getCurrentController(self):
        return _FakeCalcController(self._sheets[self._active_index])


class _FormControlTestBase(unittest.TestCase):
    def setUp(self):
        self._orig = {
            "_bridge": _sf._bridge,
            "_current_doc": _sf._current_doc,
            "_uno_enum": _sf._uno_enum,
            "_uno_struct": _sf._uno_struct,
            "_writer_find_first": _sf._writer_find_first,
            "_connect": _core._connect,
        }

        def _refuse():
            raise RuntimeError("offline test must not connect to LibreOffice")

        _core._connect = _refuse
        _sf._uno_enum = _FakeEnum
        _sf._uno_struct = _FakeStruct

    def tearDown(self):
        _sf._bridge = self._orig["_bridge"]
        _sf._current_doc = self._orig["_current_doc"]
        _sf._uno_enum = self._orig["_uno_enum"]
        _sf._uno_struct = self._orig["_uno_struct"]
        _sf._writer_find_first = self._orig["_writer_find_first"]
        _core._connect = self._orig["_connect"]

    def _use(self, doc, doc_type="writer"):
        _sf._bridge = lambda: _FakeBridge(doc_type)
        _sf._current_doc = lambda: doc


class SchemaTest(unittest.TestCase):
    def test_insert_form_control_schema_includes_new_params(self):
        by_name = {d["name"]: d for d in m.TOOL_DEFS}
        props = by_name["insert_form_control"]["inputSchema"]["properties"]
        for key in (
            "anchor_type", "table", "cell", "replace_cell_text",
            "paragraph_index", "search", "sheet",
            "readonly", "read_only",
            "multiline", "writing_mode", "align",
            "font_name", "font_size", "help_text", "tab_index",
        ):
            self.assertIn(key, props, "missing %r on insert_form_control schema" % key)

    def test_form_control_schema_includes_new_params(self):
        by_name = {d["name"]: d for d in m.TOOL_DEFS}
        props = by_name["form_control"]["inputSchema"]["properties"]
        for key in (
            "read_only", "readonly",
            "multiline", "writing_mode", "align",
            "font_name", "font_size", "help_text", "tab_index",
        ):
            self.assertIn(key, props, "missing %r on form_control schema" % key)


class InsertFormControlPropsTest(_FormControlTestBase):
    def test_all_new_model_properties_applied(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "name": "fld_notes",
            "text": "مرحبا",
            "multiline": True,
            "writing_mode": "rl-tb",
            "align": "right",
            "font_name": "Liberation Sans",
            "font_size": 10.5,
            "help_text": "Enter notes here",
            "tab_index": 3,
        })
        model = doc.created_models[0]
        self.assertEqual(res["inserted"], "textfield")
        self.assertEqual(res["name"], "fld_notes")
        self.assertEqual(model.DefaultText, "مرحبا")
        self.assertTrue(model.MultiLine)
        self.assertEqual(model.WritingMode, 1)
        self.assertEqual(model.Align, 2)
        self.assertEqual(model.FontName, "Liberation Sans")
        self.assertEqual(model.FontHeight, 10.5)
        self.assertEqual(model.HelpText, "Enter notes here")
        self.assertEqual(model.TabIndex, 3)
        self.assertTrue(model.Tabstop)
        for prop in ("MultiLine", "WritingMode", "Align", "FontName",
                     "FontHeight", "HelpText", "TabIndex", "Tabstop"):
            self.assertIn(prop, res["applied"])

    def test_writing_mode_and_align_aliases_and_ints(self):
        cases = [
            ("lr-tb", 0, "left", 0),
            ("ltr", 0, "center", 1),
            ("RTL", 1, "RIGHT", 2),
            ("context", 4, 0, 0),
            (1, 1, 2, 2),
        ]
        for wm_in, wm_out, al_in, al_out in cases:
            doc = _FakeWriterDoc()
            self._use(doc, "writer")
            _sf.tool_insert_form_control({
                "kind": "textfield",
                "writing_mode": wm_in,
                "align": al_in,
            })
            model = doc.created_models[0]
            self.assertEqual(model.WritingMode, wm_out)
            self.assertEqual(model.Align, al_out)

    def test_tabstop_can_be_explicitly_disabled_with_tab_index(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        _sf.tool_insert_form_control({
            "kind": "textfield",
            "tab_index": 5,
            "tabstop": False,
        })
        model = doc.created_models[0]
        self.assertEqual(model.TabIndex, 5)
        self.assertFalse(model.Tabstop)

    def test_skips_properties_missing_on_control_model(self):
        doc = _FakeWriterDoc(model_props={"Name", "Label"})
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "label",
            "label": "Static",
            "multiline": True,
            "writing_mode": "rtl",
            "align": "center",
            "font_name": "Amiri",
            "font_size": 12,
            "help_text": "ignored",
            "tab_index": 1,
        })
        self.assertEqual(res["applied"], ["Label"])
        model = doc.created_models[0]
        self.assertFalse(hasattr(model, "MultiLine"))
        self.assertFalse(hasattr(model, "TabIndex"))

    def test_readonly_and_read_only_aliases(self):
        for args, expected in (
            ({"kind": "textfield", "readonly": True}, True),
            ({"kind": "textfield", "read_only": True}, True),
            ({"kind": "textfield", "readonly": None, "read_only": True}, True),
            ({"kind": "textfield", "readonly": False, "read_only": True}, False),
        ):
            doc = _FakeWriterDoc()
            self._use(doc, "writer")
            res = _sf.tool_insert_form_control(args)
            self.assertIn("ReadOnly", res["applied"])
            self.assertIs(doc.created_models[0].ReadOnly, expected)

    def test_numeric_properties_explicitly_cast(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "currency",
            "value": 10,
            "min": "0",
            "max": 500,
            "decimals": "2",
            "format": 1234,
            "currency": "LYD",
        })
        model = doc.created_models[0]
        self.assertIs(type(model.DefaultValue), float)
        self.assertEqual(model.DefaultValue, 10.0)
        self.assertIs(type(model.ValueMin), float)
        self.assertEqual(model.ValueMin, 0.0)
        self.assertIs(type(model.ValueMax), float)
        self.assertEqual(model.ValueMax, 500.0)
        self.assertIs(type(model.DecimalAccuracy), int)
        self.assertEqual(model.DecimalAccuracy, 2)
        self.assertIs(type(model.EditMask), str)
        self.assertEqual(model.EditMask, "1234")
        self.assertIs(type(model.CurrencySymbol), str)
        self.assertEqual(model.CurrencySymbol, "LYD")
        for prop in ("DefaultValue", "ValueMin", "ValueMax",
                     "DecimalAccuracy", "EditMask", "CurrencySymbol"):
            self.assertIn(prop, res["applied"])


class WriterPlacementTest(_FormControlTestBase):
    def test_default_draw_page_fallback_is_backwards_compatible(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "button",
            "label": "OK",
            "x_mm": 12,
            "y_mm": 24,
            "width_mm": 35,
            "height_mm": 11,
        })
        self.assertEqual(len(doc.draw_page.added), 1)
        self.assertEqual(len(doc.text.inserted), 0)
        shape = doc.draw_page.added[0]
        self.assertEqual(shape.size, (3500, 1100))
        self.assertEqual(shape.pos, (1200, 2400))
        self.assertIsNone(shape.AnchorType)
        self.assertNotIn("anchor_type", res)

    def test_table_cell_by_name_defaults_to_as_character(self):
        cell_b2 = _FakeCell("B2", content="Old text")
        table = _FakeTable("FormTable", {"B2": cell_b2})
        doc = _FakeWriterDoc(tables=[table])
        self._use(doc, "writer")

        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "name": "fld_b2",
            "table": "FormTable",
            "cell": "B2",
            "x_mm": 50,
            "y_mm": 60,
            "width_mm": 45,
            "height_mm": 8,
        })
        self.assertEqual(cell_b2.text.content, "Old text")
        self.assertEqual(len(doc.draw_page.added), 0)
        self.assertEqual(len(cell_b2.text.inserted), 1)
        _, shape, absorb = cell_b2.text.inserted[0]
        self.assertFalse(absorb)
        self.assertEqual(shape.AnchorType,
                         _FakeEnum("com.sun.star.text.TextContentAnchorType",
                                   "AS_CHARACTER"))
        self.assertIsNone(shape.pos)
        self.assertEqual(shape.size, (4500, 800))
        self.assertEqual(res["anchor_type"], "AS_CHARACTER")
        self.assertEqual(res["table"], "FormTable")
        self.assertEqual(res["cell"], "B2")

    def test_table_cell_by_index_with_replace_cell_text(self):
        cell_a1 = _FakeCell("A1", content="Placeholder")
        table = _FakeTable("Table1", {"A1": cell_a1})
        doc = _FakeWriterDoc(tables=[table])
        self._use(doc, "writer")

        res = _sf.tool_insert_form_control({
            "kind": "checkbox",
            "label": "Agreed",
            "table": 0,
            "cell": "A1",
            "replace_cell_text": True,
        })
        self.assertEqual(cell_a1.text.content, "")
        self.assertEqual(len(cell_a1.text.inserted), 1)
        self.assertEqual(res["table"], "Table1")
        self.assertEqual(res["cell"], "A1")

    def test_table_cell_with_explicit_at_character_sets_position(self):
        cell_c3 = _FakeCell("C3", content="")
        table = _FakeTable("Table1", {"C3": cell_c3})
        doc = _FakeWriterDoc(tables=[table])
        self._use(doc, "writer")

        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "table": "0",
            "cell": "C3",
            "anchor_type": "at_char",
            "x_mm": 5,
            "y_mm": 7,
        })
        _, shape, _ = cell_c3.text.inserted[0]
        self.assertEqual(shape.AnchorType,
                         _FakeEnum("com.sun.star.text.TextContentAnchorType",
                                   "AT_CHARACTER"))
        self.assertEqual(shape.pos, (500, 700))
        self.assertEqual(res["anchor_type"], "AT_CHARACTER")

    def test_paragraph_index_placement(self):
        paras = [_FakeParagraph("Intro", 0), _FakeParagraph("Target", 1)]
        doc = _FakeWriterDoc(paragraphs=paras)
        self._use(doc, "writer")

        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "paragraph_index": 1,
            "anchor_type": "AS_CHARACTER",
        })
        self.assertEqual(len(doc.text.inserted), 1)
        cursor_rng, shape, absorb = doc.text.inserted[0]
        self.assertEqual(cursor_rng, ("para_end", 1, "Target"))
        self.assertFalse(absorb)
        self.assertEqual(res["anchor_type"], "AS_CHARACTER")

    def test_search_placement_uses_match_text_object(self):
        header_text = _FakeText(label="header")
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        _sf._writer_find_first = lambda _doc, s, _mc=False: (
            _FakeRange(header_text, ("match_end", s)) if s == "Sign here:" else None
        )

        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "search": "Sign here:",
            "anchor_type": "as_char",
        })
        self.assertEqual(len(doc.text.inserted), 0)
        self.assertEqual(len(header_text.inserted), 1)
        cursor_rng, shape, _ = header_text.inserted[0]
        self.assertEqual(cursor_rng, ("match_end", "Sign here:"))
        self.assertIsNone(shape.pos)
        self.assertEqual(res["anchor_type"], "AS_CHARACTER")

    def test_explicit_at_page_uses_draw_page(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "button",
            "anchor_type": "AT_PAGE",
            "x_mm": 20,
            "y_mm": 30,
        })
        self.assertEqual(len(doc.draw_page.added), 1)
        self.assertEqual(len(doc.text.inserted), 0)
        shape = doc.draw_page.added[0]
        self.assertEqual(shape.AnchorType,
                         _FakeEnum("com.sun.star.text.TextContentAnchorType",
                                   "AT_PAGE"))
        self.assertEqual(shape.pos, (2000, 3000))
        self.assertEqual(res["anchor_type"], "AT_PAGE")

    def test_explicit_as_char_without_target_uses_end_cursor(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        res = _sf.tool_insert_form_control({
            "kind": "textfield",
            "anchor_type": "as_char",
        })
        self.assertEqual(len(doc.draw_page.added), 0)
        self.assertEqual(len(doc.text.inserted), 1)
        self.assertEqual(res["anchor_type"], "AS_CHARACTER")


class CalcSheetTargetingTest(_FormControlTestBase):
    def test_insert_on_named_and_indexed_sheet(self):
        s0 = _FakeSheet("Summary")
        s1 = _FakeSheet("InputForm")
        doc = _FakeCalcDoc([s0, s1], active_index=0)
        self._use(doc, "calc")

        r1 = _sf.tool_insert_form_control({"kind": "textfield", "sheet": "InputForm"})
        self.assertEqual(len(s0.draw_page.added), 0)
        self.assertEqual(len(s1.draw_page.added), 1)
        self.assertEqual(r1["sheet"], "InputForm")

        r2 = _sf.tool_insert_form_control({"kind": "button", "sheet": 1})
        self.assertEqual(len(s1.draw_page.added), 2)
        self.assertEqual(r2["sheet"], "InputForm")

    def test_insert_defaults_to_active_sheet(self):
        s0 = _FakeSheet("Active")
        s1 = _FakeSheet("Other")
        doc = _FakeCalcDoc([s0, s1], active_index=0)
        self._use(doc, "calc")

        res = _sf.tool_insert_form_control({"kind": "checkbox", "label": "Yes"})
        self.assertEqual(len(s0.draw_page.added), 1)
        self.assertEqual(len(s1.draw_page.added), 0)
        self.assertEqual(res["sheet"], "Active")


class FormControlManageTest(_FormControlTestBase):
    def test_list_and_set_new_properties(self):
        model = _FakeModel(
            "com.sun.star.form.component.TextField",
            initial={
                "Name": "txt_bio",
                "DefaultText": "old",
                "MultiLine": False,
                "WritingMode": 0,
                "Align": 0,
                "FontName": "Arial",
                "FontHeight": 9.0,
                "HelpText": "",
                "TabIndex": 0,
                "Tabstop": False,
            },
        )
        form = _FakeForm("MainForm", [model])
        doc = _FakeWriterDoc(draw_page=_FakeDrawPage(forms=[form]))
        self._use(doc, "writer")

        listed = _sf.tool_form_control({"action": "list"})
        self.assertEqual(listed["count"], 1)
        entry = listed["controls"][0]
        self.assertEqual(entry["form"], "MainForm")
        self.assertEqual(entry["type"], "TextField")
        self.assertEqual(entry["FontName"], "Arial")
        self.assertEqual(entry["FontHeight"], 9.0)
        self.assertEqual(entry["TabIndex"], 0)
        self.assertFalse(entry["Tabstop"])

        updated = _sf.tool_form_control({
            "action": "set",
            "name": "txt_bio",
            "multiline": True,
            "writing_mode": "rtl",
            "align": "right",
            "font_name": "Liberation Sans",
            "font_size": 11,
            "help_text": "Bio field",
            "tab_index": 2,
        })
        self.assertEqual(updated["name"], "txt_bio")
        for prop in ("MultiLine", "WritingMode", "Align", "FontName",
                     "FontHeight", "HelpText", "TabIndex", "Tabstop"):
            self.assertIn(prop, updated["applied"])
        self.assertTrue(model.MultiLine)
        self.assertEqual(model.WritingMode, 1)
        self.assertEqual(model.Align, 2)
        self.assertEqual(model.FontName, "Liberation Sans")
        self.assertEqual(model.FontHeight, 11.0)
        self.assertEqual(model.HelpText, "Bio field")
        self.assertEqual(model.TabIndex, 2)
        self.assertTrue(model.Tabstop)

    def test_set_invalid_enum_fails_before_mutating(self):
        model = _FakeModel(
            "com.sun.star.form.component.TextField",
            initial={"Name": "txt_1", "Label": "Keep"},
        )
        doc = _FakeWriterDoc(draw_page=_FakeDrawPage(forms=[_FakeForm("F", [model])]))
        self._use(doc, "writer")

        with self.assertRaises(RuntimeError):
            _sf.tool_form_control({
                "action": "set",
                "name": "txt_1",
                "label": "Changed",
                "writing_mode": "diagonal",
            })
        self.assertEqual(model.Label, "Keep")

    def test_set_readonly_and_read_only_aliases(self):
        model = _FakeModel(
            "com.sun.star.form.component.TextField",
            initial={"Name": "txt_ro", "ReadOnly": False},
        )
        doc = _FakeWriterDoc(draw_page=_FakeDrawPage(forms=[_FakeForm("F", [model])]))
        self._use(doc, "writer")

        r1 = _sf.tool_form_control({
            "action": "set",
            "name": "txt_ro",
            "readonly": True,
        })
        self.assertIn("ReadOnly", r1["applied"])
        self.assertTrue(model.ReadOnly)

        r2 = _sf.tool_form_control({
            "action": "set",
            "name": "txt_ro",
            "read_only": False,
        })
        self.assertIn("ReadOnly", r2["applied"])
        self.assertFalse(model.ReadOnly)

        r3 = _sf.tool_form_control({
            "action": "set",
            "name": "txt_ro",
            "read_only": None,
            "readonly": True,
        })
        self.assertIn("ReadOnly", r3["applied"])
        self.assertTrue(model.ReadOnly)

    def test_set_none_values_do_not_stringify_or_apply(self):
        model = _FakeModel(
            "com.sun.star.form.component.CheckBox",
            initial={
                "Name": "chk_1",
                "Label": "Original",
                "DefaultText": "Keep",
                "State": 1,
                "Enabled": True,
                "ReadOnly": False,
            },
        )
        doc = _FakeWriterDoc(draw_page=_FakeDrawPage(forms=[_FakeForm("F", [model])]))
        self._use(doc, "writer")

        res = _sf.tool_form_control({
            "action": "set",
            "name": "chk_1",
            "label": None,
            "value": None,
            "state": None,
            "enabled": None,
            "read_only": None,
            "readonly": None,
            "help_text": "Actual update",
        })
        self.assertEqual(res["applied"], ["HelpText"])
        self.assertEqual(model.Label, "Original")
        self.assertEqual(model.DefaultText, "Keep")
        self.assertEqual(model.State, 1)
        self.assertTrue(model.Enabled)
        self.assertFalse(model.ReadOnly)
        self.assertEqual(model.HelpText, "Actual update")

    def test_list_enriches_writer_shape_metadata(self):
        model = _FakeModel(
            "com.sun.star.form.component.TextField",
            initial={"Name": "fld_a"},
        )
        shape = _FakeShape()
        shape.size = (4500, 950)
        shape.AnchorType = _FakeEnum(
            "com.sun.star.text.TextContentAnchorType", "AS_CHARACTER")
        shape.setControl(model)
        dp = _FakeDrawPage(forms=[_FakeForm("MainForm", [model])], shapes=[shape])
        doc = _FakeWriterDoc(draw_page=dp)
        self._use(doc, "writer")

        listed = _sf.tool_form_control({"action": "list"})
        self.assertEqual(listed["count"], 1)
        entry = listed["controls"][0]
        self.assertEqual(entry["anchor_type"], "AS_CHARACTER")
        self.assertEqual(entry["width_mm"], 45.0)
        self.assertEqual(entry["height_mm"], 9.5)
        self.assertNotIn("sheet", entry)

    def test_list_enriches_calc_sheet_and_shape_metadata_by_name_match(self):
        model = _FakeModel(
            "com.sun.star.form.component.CommandButton",
            initial={"Name": "btn_go", "Label": "Go"},
        )
        # Separate proxy with same Name simulates UNO returning distinct wrappers
        proxy_model = _FakeModel(
            "com.sun.star.form.component.CommandButton",
            initial={"Name": "btn_go"},
        )
        shape = _FakeShape()
        shape.size = (3000, 1200)
        shape.setControl(proxy_model)
        s0 = _FakeSheet("Summary")
        s1 = _FakeSheet("InputForm", forms=[_FakeForm("Form1", [model])], shapes=[shape])
        doc = _FakeCalcDoc([s0, s1], active_index=0)
        self._use(doc, "calc")

        listed = _sf.tool_form_control({"action": "list"})
        self.assertEqual(listed["count"], 1)
        entry = listed["controls"][0]
        self.assertEqual(entry["sheet"], "InputForm")
        self.assertEqual(entry["form"], "Form1")
        self.assertEqual(entry["width_mm"], 30.0)
        self.assertEqual(entry["height_mm"], 12.0)
        self.assertNotIn("anchor_type", entry)

    def test_list_gracefully_skips_shape_metadata_when_unavailable(self):
        model = _FakeModel(
            "com.sun.star.form.component.TextField",
            initial={"Name": "fld_plain"},
        )
        dp = _FakeDrawPageNoShapes(forms=[_FakeForm("MainForm", [model])])
        doc = _FakeWriterDoc(draw_page=dp)
        self._use(doc, "writer")

        listed = _sf.tool_form_control({"action": "list"})
        self.assertEqual(listed["count"], 1)
        entry = listed["controls"][0]
        self.assertEqual(entry["name"], "fld_plain")
        self.assertEqual(entry["form"], "MainForm")
        self.assertNotIn("anchor_type", entry)
        self.assertNotIn("width_mm", entry)
        self.assertNotIn("height_mm", entry)


class ValidationErrorTest(_FormControlTestBase):
    def test_bad_anchor_type(self):
        self._use(_FakeWriterDoc(), "writer")
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "button", "anchor_type": "floating"})

    def test_bad_writing_mode_values(self):
        self._use(_FakeWriterDoc(), "writer")
        for bad in ("vertical", 99, -1, True):
            with self.assertRaises(RuntimeError):
                _sf.tool_insert_form_control({"kind": "textfield", "writing_mode": bad})

    def test_bad_align_values(self):
        self._use(_FakeWriterDoc(), "writer")
        for bad in ("justify", 3, -1, False):
            with self.assertRaises(RuntimeError):
                _sf.tool_insert_form_control({"kind": "textfield", "align": bad})

    def test_missing_table_and_cell_errors(self):
        table = _FakeTable("T1", {"A1": _FakeCell("A1")})
        doc = _FakeWriterDoc(tables=[table])
        self._use(doc, "writer")

        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "table": "T1"})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "cell": "A1"})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "table": "Nope", "cell": "A1"})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "table": 5, "cell": "A1"})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "table": "T1", "cell": "Z99"})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "table": True, "cell": "A1"})

    def test_conflicting_targets_and_at_page(self):
        table = _FakeTable("T1", {"A1": _FakeCell("A1")})
        doc = _FakeWriterDoc(tables=[table], paragraphs=[_FakeParagraph("P0", 0)])
        self._use(doc, "writer")

        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({
                "kind": "textfield",
                "table": "T1",
                "cell": "A1",
                "paragraph_index": 0,
            })
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({
                "kind": "textfield",
                "paragraph_index": 0,
                "anchor_type": "AT_PAGE",
            })
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({
                "kind": "textfield",
                "paragraph_index": 9,
            })

    def test_search_not_found(self):
        doc = _FakeWriterDoc()
        self._use(doc, "writer")
        _sf._writer_find_first = lambda _doc, _s, _mc=False: None
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "search": "missing"})

    def test_writer_placement_rejected_on_calc(self):
        doc = _FakeCalcDoc([_FakeSheet("Sheet1")])
        self._use(doc, "calc")
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "paragraph_index": 0})
        with self.assertRaises(RuntimeError):
            _sf.tool_insert_form_control({"kind": "textfield", "anchor_type": "AS_CHARACTER"})


if __name__ == "__main__":
    unittest.main()
