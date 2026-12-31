# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline unit tests for v0.13.1 deep fixes:
- writer_edit_table cell resolution (case normalization, getCellNames,
  getCellByPosition fallback for RTL/split tables, BackTransparent=False,
  batch 'cells' map, clear errors instead of NoneType AttributeError)
- writer_insert_page_break (at_index, search, remove=True, append-at-end)
- lo_screenshot window ranking (skipping 'Add-On 2' 80x89 toolbars, preferring
  unowned active LibreOffice frames by largest area)
"""

import pathlib
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import libreoffice_mcp as m  # noqa: E402,F401
from loconn.tools import shared_automation, writer_tables, writer_text  # noqa: E402


class WriterEditTableCellResolutionTest(unittest.TestCase):
    def _make_fake_cell(self, initial=""):
        state = {"text": initial, "BackColor": None, "BackTransparent": True}

        class _Cur:
            CharWeight = 100.0
            CharColor = 0

            def gotoEnd(self, _expand):
                pass

            def setPropertyValue(self, k, v):
                state[k] = v

        class _Text:
            def createTextCursor(self):
                return _Cur()

        class _Cell:
            @property
            def BackColor(self):
                return state["BackColor"]

            @BackColor.setter
            def BackColor(self, v):
                state["BackColor"] = v

            @property
            def BackTransparent(self):
                return state["BackTransparent"]

            @BackTransparent.setter
            def BackTransparent(self, v):
                state["BackTransparent"] = v

            def setString(self, s):
                state["text"] = s

            def getString(self):
                return state["text"]

            def getText(self):
                return _Text()

        c = _Cell()
        c._state = state
        return c

    def test_falls_back_to_positional_lookup_when_getCellByName_returns_None(self):
        """Simulates RTL/complex Writer table where getCellByName('E2') returns
        None but getCellByPosition(4, 1) returns the actual cell."""
        e2 = self._make_fake_cell()
        e3 = self._make_fake_cell()

        class _Table:
            Name = "Table2"

            def getCellByName(self, name):
                # Simulates Writer returning None for E2..E6
                if name == "E3":
                    return e3
                return None

            def getCellNames(self):
                return ("A1", "B1", "C1", "D1", "E1", "E3")

            def getCellByPosition(self, col, row):
                if (col, row) == (4, 1):
                    return e2
                raise IndexError((col, row))

            def getRows(self):
                return types.SimpleNamespace(getCount=lambda: 6)

            def getColumns(self):
                return types.SimpleNamespace(getCount=lambda: 5)

        fake_table = _Table()
        fake_doc = types.SimpleNamespace(
            lockControllers=lambda: None,
            unlockControllers=lambda: None,
            getTextTables=lambda: types.SimpleNamespace(
                getCount=lambda: 1,
                hasByName=lambda n: n == "Table2",
                getByName=lambda n: fake_table,
                getByIndex=lambda i: fake_table,
            ),
        )

        with mock.patch.object(writer_tables, "_require_writer", return_value=fake_doc):
            res = writer_tables.tool_writer_edit_table({
                "name": "Table2",
                "cells": {
                    "e2": {"text": "Updated E2", "background_color": "#F8FAFC"},
                    "E3": "Updated E3",
                },
            })

        self.assertEqual(res["cells_updated"], 2)
        self.assertEqual(e2._state["text"], "Updated E2")
        self.assertEqual(e2._state["BackColor"], 0xF8FAFC)
        self.assertFalse(e2._state["BackTransparent"])
        self.assertEqual(e3._state["text"], "Updated E3")

    def test_missing_cell_raises_clear_runtime_error_not_none_attribute_error(self):
        class _Table:
            Name = "MetaTable"

            def getCellByName(self, _n):
                return None

            def getCellNames(self):
                return ("A1", "B1", "A2", "B2")

            def getCellByPosition(self, _c, _r):
                return None

            def getRows(self):
                return types.SimpleNamespace(getCount=lambda: 2)

            def getColumns(self):
                return types.SimpleNamespace(getCount=lambda: 2)

        fake_table = _Table()
        fake_doc = types.SimpleNamespace(
            lockControllers=lambda: None,
            unlockControllers=lambda: None,
            getTextTables=lambda: types.SimpleNamespace(
                getCount=lambda: 1,
                getByIndex=lambda _i: fake_table,
            ),
        )

        with mock.patch.object(writer_tables, "_require_writer", return_value=fake_doc):
            with self.assertRaises(RuntimeError) as ctx:
                writer_tables.tool_writer_edit_table({"cell": "E2", "text": "x"})
        msg = str(ctx.exception)
        self.assertIn("E2", msg)
        self.assertIn("MetaTable", msg)
        self.assertIn("2x2", msg)
        self.assertIn("A1, B1", msg)


class WriterInsertPageBreakTest(unittest.TestCase):
    def test_at_index_sets_page_before_and_remove_clears_it(self):
        paras = [
            types.SimpleNamespace(BreakType=None, getString=lambda: "Intro"),
            types.SimpleNamespace(BreakType=None, getString=lambda: "Section 2"),
        ]
        fake_doc = object()

        with mock.patch.object(writer_text, "_require_writer", return_value=fake_doc), \
             mock.patch.object(writer_text, "_writer_paragraphs", return_value=list(enumerate(paras))), \
             mock.patch.object(writer_text, "_uno_enum", side_effect=lambda _t, v: v):
            res = writer_text.tool_writer_insert_page_break({"at_index": 1})
            self.assertEqual(res["inserted"], "page_break")
            self.assertEqual(res["at_index"], 1)
            self.assertEqual(res["paragraph_preview"], "Section 2")
            self.assertEqual(paras[1].BreakType, "PAGE_BEFORE")

            rem = writer_text.tool_writer_insert_page_break({"at_index": 1, "remove": True})
            self.assertEqual(rem["removed"], "page_break")
            self.assertEqual(paras[1].BreakType, "NONE")

    def test_search_sets_page_before_on_matched_body_paragraph(self):
        cur_state = {"BreakType": None}

        class _Cur:
            def gotoStartOfParagraph(self, _expand):
                pass

            @property
            def BreakType(self):
                return cur_state["BreakType"]

            @BreakType.setter
            def BreakType(self, v):
                cur_state["BreakType"] = v

        body_text = types.SimpleNamespace(
            createTextCursorByRange=lambda _r: _Cur(),
            compareRegionStarts=lambda _a, b: 0 if b == "H2_START" else 1,
        )
        fake_rng = types.SimpleNamespace(getText=lambda: body_text, getStart=lambda: "H2_START")
        paras = [
            types.SimpleNamespace(getStart=lambda: "P0_START", getString=lambda: "Title"),
            types.SimpleNamespace(getStart=lambda: "H2_START", getString=lambda: "2. Budget"),
        ]
        fake_doc = types.SimpleNamespace(getText=lambda: body_text)

        with mock.patch.object(writer_text, "_require_writer", return_value=fake_doc), \
             mock.patch.object(writer_text, "_writer_find_first", return_value=fake_rng), \
             mock.patch.object(writer_text, "_writer_paragraphs", return_value=list(enumerate(paras))), \
             mock.patch.object(writer_text, "_uno_enum", side_effect=lambda _t, v: v):
            res = writer_text.tool_writer_insert_page_break({"search": "2. Budget"})

        self.assertEqual(res["inserted"], "page_break")
        self.assertEqual(res["at_index"], 1)
        self.assertEqual(cur_state["BreakType"], "PAGE_BEFORE")

    def test_out_of_range_at_index_raises(self):
        paras = [types.SimpleNamespace(BreakType=None, getString=lambda: "Only")]
        with mock.patch.object(writer_text, "_require_writer", return_value=object()), \
             mock.patch.object(writer_text, "_writer_paragraphs", return_value=list(enumerate(paras))), \
             mock.patch.object(writer_text, "_uno_enum", side_effect=lambda _t, v: v):
            with self.assertRaises(RuntimeError):
                writer_text.tool_writer_insert_page_break({"at_index": 5})


class LoScreenshotWindowSelectionTest(unittest.TestCase):
    def test_skips_addon_toolbar_80x89_and_picks_main_libreoffice_window(self):
        candidates = [
            # Floating extension toolbar sits FIRST in Z-order!
            {"hwnd": 101, "title": "Add-On 2", "width": 80, "height": 89, "iconic": False, "owned": True},
            # Secondary smaller dialog
            {"hwnd": 102, "title": "Find and Replace", "width": 400, "height": 220, "iconic": False, "owned": True},
            # Real LibreOffice Writer main window
            {"hwnd": 103, "title": "SportStore_Agenda.odt - LibreOffice Writer", "width": 1440, "height": 900, "iconic": False, "owned": False},
        ]
        chosen = shared_automation._pick_screenshot_window(candidates)
        self.assertEqual(chosen["hwnd"], 103)
        self.assertIn("SportStore_Agenda.odt", chosen["title"])

    def test_prefers_active_document_when_multiple_lo_windows_open(self):
        candidates = [
            {"hwnd": 201, "title": "Budget.ods - LibreOffice Calc", "width": 1920, "height": 1080, "iconic": False, "owned": False},
            {"hwnd": 202, "title": "Agenda.odt - LibreOffice Writer", "width": 1280, "height": 800, "iconic": False, "owned": False},
        ]
        chosen = shared_automation._pick_screenshot_window(
            candidates, active_doc_title="Agenda.odt"
        )
        self.assertEqual(chosen["hwnd"], 202)

    def test_raises_clear_error_listing_skipped_tiny_windows(self):
        candidates = [
            {"hwnd": 301, "title": "Add-On 2", "width": 80, "height": 89, "iconic": False, "owned": True},
        ]
        with self.assertRaises(RuntimeError) as ctx:
            shared_automation._pick_screenshot_window(candidates)
        self.assertIn("Add-On 2", str(ctx.exception))
        self.assertIn("80x89", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
