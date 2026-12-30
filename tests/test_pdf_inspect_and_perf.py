# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline unit tests for PDF inspection/rendering tools and batch/UNO speed
optimizations (no LibreOffice process required)."""

import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import libreoffice_mcp as m  # noqa: E402
from loconn import core  # noqa: E402
from loconn.tools import shared_automation, shared_pdf, writer_tables, writer_text  # noqa: E402


def _make_sample_pdf(path):
    """Write a valid minimal PDF 1.4 file with A4 MediaBox, metadata, /Lang,
    /ViewerPreferences /Direction /R2L, /MarkInfo /Marked true, /StructTreeRoot,
    /Outlines, an embedded LiberationSans font, an unembedded Helvetica font,
    a Link annotation, and an AcroForm text field."""
    objs = {
        1: (
            b"<< /Type /Catalog /Pages 2 0 R /Lang (ar-LY) "
            b"/ViewerPreferences << /Direction /R2L >> "
            b"/MarkInfo << /Marked true >> "
            b"/StructTreeRoot << /Type /StructTreeRoot >> "
            b"/Outlines 8 0 R "
            b"/AcroForm << /Fields [10 0 R] >> >>"
        ),
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 595.28 841.89] >>",
        3: (
            b"<< /Type /Page /Parent 2 0 R /Tabs /R "
            b"/Resources << /Font << /F1 4 0 R /F2 6 0 R >> >> "
            b"/Annots [7 0 R 10 0 R] /Contents 11 0 R >>"
        ),
        4: b"<< /Type /Font /Subtype /TrueType /BaseFont /ABCDEF+LiberationSans /FontDescriptor 5 0 R >>",
        5: b"<< /Type /FontDescriptor /FontName /ABCDEF+LiberationSans /FontFile2 11 0 R >>",
        6: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        7: b"<< /Type /Annot /Subtype /Link /Rect [50 700 200 720] /A << /S /URI /URI (https://sanad.id.ly) >> >>",
        8: b"<< /Type /Outlines /First 9 0 R /Last 9 0 R /Count 1 >>",
        9: b"<< /Title (Section 1) /Parent 8 0 R >>",
        10: b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (ClientName) /V (Acme) /DA (/F1 10 Tf 0 g) /Rect [50 600 200 620] >>",
        11: b"<< /Length 0 >>\nstream\n\nendstream",
        12: b"<< /Title (Test Report) /Author (Sanad) >>",
    }
    buf = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(buf)
        buf.extend(("%d 0 obj\n" % num).encode("ascii"))
        buf.extend(objs[num])
        buf.extend(b"\nendobj\n")
    xref_pos = len(buf)
    buf.extend(("xref\n0 %d\n" % (max(objs) + 1)).encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for num in range(1, max(objs) + 1):
        buf.extend(("%010d 00000 n \n" % offsets[num]).encode("ascii"))
    buf.extend(
        ("trailer\n<< /Size %d /Root 1 0 R /Info 12 0 R >>\nstartxref\n%d\n%%%%EOF\n"
         % (max(objs) + 1, xref_pos)).encode("ascii")
    )
    pathlib.Path(path).write_bytes(bytes(buf))


class InspectPdfTest(unittest.TestCase):
    def test_inspect_pdf_extracts_structure_and_evaluates_assertions(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = os.path.join(tmp, "sample.pdf")
            _make_sample_pdf(pdf)

            rep = shared_pdf.tool_inspect_pdf({
                "path": pdf,
                "assert": {
                    "exact_pages": 1,
                    "page_size": "A4",
                    "tagged": True,
                    "lang": "ar",
                    "direction": "R2L",
                    "required_fonts": ["LiberationSans"],
                    "forbidden_fonts": ["LiberationSerif"],
                    "require_bookmarks": True,
                },
            })
            self.assertEqual(rep["page_count"], 1)
            self.assertAlmostEqual(rep["pages"][0]["width_mm"], 210.0, delta=0.5)
            self.assertAlmostEqual(rep["pages"][0]["height_mm"], 297.0, delta=0.5)
            self.assertEqual(rep["lang"], "ar-LY")
            self.assertEqual(rep["viewer_direction"], "R2L")
            self.assertTrue(rep["tagged"])
            self.assertEqual(rep["outlines_count"], 1)
            self.assertIn("LiberationSans", rep["fonts"])
            self.assertIn("Helvetica", rep["unembedded_fonts"])
            self.assertEqual(rep["link_count"], 1)
            self.assertEqual(rep["links"][0]["uri"], "https://sanad.id.ly")
            self.assertEqual(rep["form_field_count"], 1)
            self.assertEqual(rep["form_fields"][0]["name"], "ClientName")
            self.assertEqual(rep["metadata"]["Author"], "Sanad")
            self.assertTrue(rep["assertions"]["passed"], rep["assertions"])

            # Failing assertions report clear diagnostics
            fail_rep = shared_pdf.tool_inspect_pdf({
                "path": pdf,
                "compact": True,
                "assert": {
                    "max_pages": 0,
                    "forbidden_fonts": ["Helvetica"],
                    "require_all_fonts_embedded": True,
                },
            })
            self.assertFalse(fail_rep["assertions"]["passed"])
            self.assertEqual(len(fail_rep["assertions"]["failures"]), 3)
            self.assertNotIn("pages", fail_rep)
            self.assertIn("page_size_mm", fail_rep)

    def test_parse_page_selection(self):
        self.assertEqual(shared_pdf._parse_page_selection(None, 4), [1, 2, 3, 4])
        self.assertEqual(shared_pdf._parse_page_selection("1-2,4", 5), [1, 2, 4])
        self.assertEqual(shared_pdf._parse_page_selection([3, 1], 5), [1, 3])
        with self.assertRaises(RuntimeError):
            shared_pdf._parse_page_selection("9", 3)


class BatchAndLockControllersTest(unittest.TestCase):
    def test_batch_locks_controllers_once_groups_undo_and_supports_compact(self):
        calls = []

        class _UndoMgr:
            def enterUndoContext(self, label):
                calls.append(("enter_undo", label))

            def leaveUndoContext(self):
                calls.append(("leave_undo",))

        class _Doc:
            def lockControllers(self):
                calls.append(("lock",))

            def unlockControllers(self):
                calls.append(("unlock",))

            def getUndoManager(self):
                return _UndoMgr()

        fake_doc = _Doc()

        def _op1(a):
            calls.append(("op1", a.get("v")))
            return {"step": 1, "big": "x" * 200}

        def _op2(a):
            calls.append(("op2", a.get("v")))
            return {"step": 2}

        with mock.patch.object(shared_automation, "_current_doc", return_value=fake_doc), \
             mock.patch.object(core, "_current_doc", return_value=fake_doc), \
             mock.patch.dict(shared_automation.TOOLS, {"_t1": _op1, "_t2": _op2}, clear=False):
            res = shared_automation.tool_batch({
                "operations": [
                    {"tool": "_t1", "args": {"v": "a"}},
                    {"tool": "_t2", "args": {"v": "b"}},
                ],
                "compact": True,
            })

        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["last_result"], {"tool": "_t2", "result": {"step": 2}})
        self.assertEqual(res["errors"], [])
        self.assertNotIn("results", res)
        # Exactly one lock/unlock and one undo context around BOTH ops
        self.assertEqual(calls, [
            ("enter_undo", "Claude: batch"),
            ("lock",),
            ("op1", "a"),
            ("op2", "b"),
            ("unlock",),
            ("leave_undo",),
        ])


class WriterTableBulkApiTest(unittest.TestCase):
    def test_insert_and_read_use_setDataArray_and_getDataArray(self):
        events = []

        class _FakeRange:
            def __init__(self, coords):
                self.coords = coords
                self.props = {}

            def setPropertyValue(self, k, v):
                self.props[k] = v
                events.append(("range_prop", self.coords, k, v))

        class _FakeTable:
            def __init__(self):
                self.Name = "Table1"
                self.data = None
                self.rows = 0
                self.cols = 0
                self.TableColumnRelativeSum = 10000
                self.TableColumnSeparators = (types.SimpleNamespace(Position=5000),)
                self.RepeatHeadline = False
                self.HeaderRowCount = 0

            def getName(self):
                return self.Name

            def initialize(self, r, c):
                self.rows, self.cols = r, c

            def getRows(self):
                return types.SimpleNamespace(getCount=lambda: self.rows)

            def getColumns(self):
                return types.SimpleNamespace(getCount=lambda: self.cols)

            def setDataArray(self, arr):
                events.append(("setDataArray", len(arr), len(arr[0])))
                self.data = arr

            def getDataArray(self):
                events.append(("getDataArray",))
                return self.data

            def getCellRangeByPosition(self, c1, r1, c2, r2):
                events.append(("getCellRangeByPosition", c1, r1, c2, r2))
                return _FakeRange((c1, r1, c2, r2))

            def setPropertyValue(self, k, v):
                events.append(("table_prop", k))

        fake_table = _FakeTable()

        class _FakeText:
            def insertTextContent(self, _cur, _content, _absorb):
                events.append(("insertTextContent",))

        class _FakeTables:
            def getCount(self):
                return 1

            def getByIndex(self, _i):
                return fake_table

        class _FakeDoc:
            def lockControllers(self):
                events.append(("lock",))

            def unlockControllers(self):
                events.append(("unlock",))

            def createInstance(self, svc):
                assert svc == "com.sun.star.text.TextTable"
                return fake_table

            def getText(self):
                return _FakeText()

            def getTextTables(self):
                return _FakeTables()

        fake_doc = _FakeDoc()

        with mock.patch.object(writer_tables, "_require_writer", return_value=fake_doc), \
             mock.patch.object(writer_tables, "_writer_end_cursor", return_value=(_FakeText(), object())), \
             mock.patch.object(writer_tables, "_full_grid_border", return_value="BORDER"):
            ins = writer_tables.tool_writer_insert_table({
                "rows": 2,
                "columns": 2,
                "data": [["Item", "Cost"], ["Widget", 42]],
                "border_color": "#CBD5E1",
                "header_bold": True,
                "header_bg": "#B2B2B2",
                "column_widths_pct": [30, 70],
                "cell_padding_mm": 2.0,
                "repeat_header_rows": 1,
            })
            rd = writer_tables.tool_writer_read_table({"index": 0})

        self.assertEqual(ins["cells_filled"], 4)
        self.assertIn("column_widths", ins["applied"])
        self.assertIn("cell_padding", ins["applied"])
        self.assertIn("repeat_header_rows", ins["applied"])
        self.assertEqual(fake_table.TableColumnSeparators[0].Position, 3000)
        self.assertTrue(fake_table.RepeatHeadline)
        self.assertEqual(fake_table.HeaderRowCount, 1)
        self.assertEqual(rd["cells"], [["Item", "Cost"], ["Widget", "42"]])
        self.assertIn(("setDataArray", 2, 2), events)
        self.assertIn(("getDataArray",), events)
        self.assertIn(("lock",), events)
        self.assertIn(("unlock",), events)


class WriterPageMapWarningsTest(unittest.TestCase):
    def test_page_map_flags_orphan_heading_and_spillover_page(self):
        paras = [
            types.SimpleNamespace(ParaStyleName="Text body", getStart=lambda: 0),
            types.SimpleNamespace(ParaStyleName="Heading 1", getStart=lambda: 1),
            types.SimpleNamespace(ParaStyleName="Text body", getStart=lambda: 2),
        ]
        # Paragraph 0 & 1 on page 1 (heading at bottom of page 1!), paragraph 2 alone at top of page 2
        pages_by_start = {0: (1, 1000), 1: (1, 20000), 2: (2, 1000)}

        class _VC:
            def __init__(self):
                self._pos = (1, 0)

            def gotoRange(self, start, _expand):
                self._pos = pages_by_start[start]

            def getPage(self):
                return self._pos[0]

            def getPosition(self):
                return types.SimpleNamespace(Y=self._pos[1])

        class _Ctrl:
            PageCount = 2

            def getViewCursor(self):
                return _VC()

        class _PageStyles:
            def getByName(self, _n):
                return types.SimpleNamespace(Height=29700, TopMargin=2000, BottomMargin=2000)

        class _Families:
            def getByName(self, _n):
                return _PageStyles()

        fake_doc = types.SimpleNamespace(
            getCurrentController=lambda: _Ctrl(),
            getStyleFamilies=lambda: _Families(),
        )

        with mock.patch.object(writer_text, "_require_writer", return_value=fake_doc), \
             mock.patch.object(writer_text, "_writer_paragraphs", return_value=list(enumerate(paras))):
            res = writer_text.tool_writer_page_map({})

        self.assertEqual(res["page_count"], 2)
        self.assertTrue(any("orphan heading" in w.lower() for w in res["warnings"]), res["warnings"])
        self.assertTrue(any("spillover" in w.lower() for w in res["warnings"]), res["warnings"])


if __name__ == "__main__":
    unittest.main()
