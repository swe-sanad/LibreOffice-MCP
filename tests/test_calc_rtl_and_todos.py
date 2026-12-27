"""Unit tests for TODO-01 through TODO-09 (RTL/CTL, formula normalization,
document_lifecycle no_document, dimensions, page setup, table presets)."""
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from loconn.core import _normalize_formula  # noqa: E402
from loconn.tools import calc_format, calc_sheets, shared_properties, writer_tables  # noqa: E402


def test_normalize_formula_skips_plain_text_commas():
    """TODO-08: plain text cells (not starting with '=') must not have commas replaced."""
    assert _normalize_formula("1,500 س1 ← 3,500 س2", ";") == "1,500 س1 ← 3,500 س2"
    assert _normalize_formula("717,899 د.ل", ";") == "717,899 د.ل"


def test_normalize_formula_skips_quoted_literals_and_normalizes_args():
    """TODO-08: commas inside '...' string literals stay, top-level args become ';'."""
    assert _normalize_formula('=IF(A1>0, "1,500", "2,000")', ";") == '=IF(A1>0; "1,500"; "2,000")'


def test_normalize_formula_strips_odf_brackets():
    """TODO-07: accidental ODF [...] brackets around sheet refs are stripped."""
    assert _normalize_formula("=['Sheet Name'.G5]+1", ";") == "='Sheet Name'.G5+1"
    assert _normalize_formula("=SUM([Sheet1.A1]:[Sheet1.A5])", ";") == "=SUM(Sheet1.A1:Sheet1.A5)"


def test_document_lifecycle_no_document_advisory():
    """TODO-04: document_lifecycle returns advisory payload when no doc is open."""
    with patch.object(shared_properties, "_bridge", return_value=object()), \
         patch.object(shared_properties, "_select_doc", return_value=None), \
         patch.object(shared_properties, "_current_doc",
                      side_effect=RuntimeError("[no_document] No document is open.")):
        res = shared_properties.tool_document_lifecycle({})
    assert res["phase"] == "no_document"
    tools = [a["tool"] for a in res["next_actions"]]
    assert "create_document" in tools
    assert "open_document" in tools


def _tool_schema(module, name):
    for t in module.TOOL_DEFS:
        if t["name"] == name:
            return t["inputSchema"]["properties"]
    raise KeyError(name)


def test_schemas_expose_new_parameters():
    """Verify schemas for TODO-02, TODO-03, TODO-05, TODO-06, TODO-09."""
    fmt_props = _tool_schema(calc_format, "calc_format_range")
    for k in ("writing_mode", "padding_mm", "padding_v_mm", "padding_h_mm"):
        assert k in fmt_props

    tbl_props = _tool_schema(calc_format, "calc_format_table")
    for k in ("header_bg", "header_fg", "zebra_bg", "even_row_bg", "odd_row_bg", "border_color"):
        assert k in tbl_props
    assert "neutral" in tbl_props["preset"]["enum"]
    assert "sanad" in tbl_props["preset"]["enum"]

    wtbl_props = _tool_schema(writer_tables, "writer_format_table")
    for k in ("zebra_bg", "even_row_bg", "odd_row_bg", "header_bg", "header_fg"):
        assert k in wtbl_props

    dim_props = _tool_schema(calc_sheets, "calc_set_dimensions")
    assert "sizes_mm" in dim_props

    ps_props = _tool_schema(calc_sheets, "calc_page_setup")
    assert "header_on" in ps_props
    assert "footer_on" in ps_props


import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from loconn.tools import calc_data  # noqa: E402


class CalcPaddingAndCsvTest(unittest.TestCase):
    def test_padding_uses_calc_para_margins_not_border_distance(self):
        class _FakeRange:
            def __init__(self):
                self.ParaTopMargin = None
                self.ParaBottomMargin = None
                self.ParaLeftMargin = None
                self.ParaRightMargin = None

            def __setattr__(self, name, value):
                if "BorderDistance" in name:
                    raise AttributeError(name)
                super().__setattr__(name, value)

        rng = _FakeRange()
        applied = []
        calc_format._apply_writing_mode_and_padding(
            rng, {"padding_mm": 2.0, "padding_h_mm": 3.5}, applied
        )
        self.assertEqual(rng.ParaTopMargin, 200)
        self.assertEqual(rng.ParaBottomMargin, 200)
        self.assertEqual(rng.ParaLeftMargin, 350)
        self.assertEqual(rng.ParaRightMargin, 350)
        self.assertIn("padding", applied)

    def test_import_csv_preserves_leading_plus_and_text_columns(self):
        class _FakeAddr:
            def __init__(self, sc=0, sr=0, ec=0, er=0):
                self.StartColumn = sc
                self.StartRow = sr
                self.EndColumn = ec
                self.EndRow = er

        class _FakeTarget:
            def __init__(self, sc, sr, ec, er):
                self.addr = _FakeAddr(sc, sr, ec, er)
                self.written = None

            def getRangeAddress(self):
                return self.addr

            def setDataArray(self, data):
                self.written = data

        class _FakeSheet:
            def __init__(self):
                self.target = None

            def getName(self):
                return "Sheet1"

            def getCellRangeByName(self, a1):
                # Simulate B2 origin when start_cell='B2'
                sc = 1 if a1 == "B2" else 0
                sr = 1 if a1 == "B2" else 0
                return _FakeTarget(sc, sr, sc, sr)

            def getCellRangeByPosition(self, sc, sr, ec, er):
                self.target = _FakeTarget(sc, sr, ec, er)
                return self.target

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = os.path.join(tmp, "contacts.csv")
            with open(csv_path, "w", encoding="utf-8") as fh:
                fh.write("Name,Phone,LocalCode,Amount\n")
                fh.write("Ali,+218911960666,0911960666,42.5\n")
                fh.write("Sara,+218921234567,00123,-10\n")

            sheet = _FakeSheet()
            with patch.object(calc_data, "_require_calc", return_value=object()), \
                 patch.object(calc_data, "_resolve_sheet", return_value=sheet):
                res = calc_data.tool_calc_import_csv({
                    "path": csv_path,
                    "start_cell": "B2",
                    "text_columns": ["D"],  # Sheet col D -> CSV col 2 (LocalCode)
                })
            self.assertEqual(res["text_columns"], [2])
            self.assertEqual(
                sheet.target.written,
                (
                    ("Name", "Phone", "LocalCode", "Amount"),
                    ("Ali", "+218911960666", "0911960666", 42.5),
                    ("Sara", "+218921234567", "00123", -10.0),
                ),
            )

            # Also test header-name & 0-based index resolution
            sheet2 = _FakeSheet()
            with patch.object(calc_data, "_require_calc", return_value=object()), \
                 patch.object(calc_data, "_resolve_sheet", return_value=sheet2):
                res2 = calc_data.tool_calc_import_csv({
                    "path": csv_path,
                    "text_columns": ["LocalCode", 3],
                })
            self.assertEqual(res2["text_columns"], [2, 3])
            self.assertEqual(sheet2.target.written[1][3], "42.5")

    def test_import_csv_schema_includes_text_columns(self):
        props = _tool_schema(calc_data, "calc_import_csv")
        self.assertIn("text_columns", props)
        self.assertEqual(props["text_columns"]["type"], "array")
