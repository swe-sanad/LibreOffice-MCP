# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""LIVE UNO integration test for v0.13.1 deep fixes:
- writer_edit_table on an RTL 6x5 Writer table editing E2..E6 (single + batch)
- writer_insert_page_break with at_index, search, and remove=True verified via
  writer_page_map page counts
"""

import os
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "mcp"))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "src"))

import libreoffice_mcp as server

PORT = int(os.environ.get("LO_UNO_PORT", "2099"))


def main():
    os.environ["LO_UNO_PORT"] = str(PORT)
    server._desktop()

    server.tool_create_document({"type": "writer"})
    try:
        # 1) RTL document + 6x5 multi-column Writer table
        server.tool_writer_set_text_direction({"direction": "rtl"})
        server.tool_writer_insert_heading({"text": "1. البند الأول", "level": 1})
        rows = [
            ["م", "البند", "المسؤول", "الموعد", "الحالة"],
            ["1", "تصميم الواجهة", "سند", "الأحد", "قديم"],
            ["2", "إعداد قاعدة البيانات", "أحمد", "الإثنين", "قديم"],
            ["3", "تطوير الواجهة البرمجية", "علي", "الثلاثاء", "قديم"],
            ["4", "اختبارات القبول", "عمر", "الأربعاء", "قديم"],
            ["5", "النشر الإنتاجي", "سند", "الخميس", "قديم"],
        ]
        server.tool_writer_insert_table({"rows": 6, "columns": 5, "data": rows})

        # Single-cell edit on E2 (lowercase) + background_color
        r1 = server.tool_writer_edit_table({
            "index": 0, "cell": "e2", "text": "مكتمل", "background_color": "#F8FAFC",
        })
        assert r1["cells_updated"] == 1, r1

        # Batch edit E3..E6 in one call
        r2 = server.tool_writer_edit_table({
            "index": 0,
            "cells": {
                "E3": "قيد التنفيذ",
                "E4": {"text": "مراجعة", "bold": True},
                "E5": "مجدول",
                "E6": "معتمد",
            },
        })
        assert r2["cells_updated"] == 4, r2

        rd = server.tool_writer_read_table({"index": 0})
        col_e = [row[4] for row in rd["cells"][1:]]
        assert col_e == ["مكتمل", "قيد التنفيذ", "مراجعة", "مجدول", "معتمد"], col_e
        print("PASS: writer_edit_table RTL E2..E6 (single + batch):", col_e)

        # 2) writer_insert_page_break with search, at_index, and remove=True
        server.tool_writer_insert_heading({"text": "2. القسم الثاني", "level": 1})
        server.tool_writer_append_text({"text": "فقرة توضيحية في القسم الثاني."})

        pm_before = server.tool_writer_page_map({})
        assert pm_before["page_count"] == 1, pm_before

        pb_res = server.tool_writer_insert_page_break({"search": "2. القسم الثاني"})
        assert pb_res["inserted"] == "page_break", pb_res
        pm_after = server.tool_writer_page_map({})
        assert pm_after["page_count"] == 2, pm_after
        print("PASS: writer_insert_page_break(search=...) -> page_count=2")

        # Remove the break using at_index -> back to 1 page
        rem_res = server.tool_writer_insert_page_break({
            "at_index": pb_res["at_index"], "remove": True,
        })
        assert rem_res["removed"] == "page_break", rem_res
        pm_restored = server.tool_writer_page_map({})
        assert pm_restored["page_count"] == 1, pm_restored
        print("PASS: writer_insert_page_break(at_index=..., remove=True) -> page_count=1")

        # Insert again by at_index
        pb2 = server.tool_writer_insert_page_break({"at_index": pb_res["at_index"]})
        assert pb2["inserted"] == "page_break", pb2
        pm_again = server.tool_writer_page_map({})
        assert pm_again["page_count"] == 2, pm_again
        print("PASS: writer_insert_page_break(at_index=...) -> page_count=2")
    finally:
        server.tool_close_document({"discard": True})


if __name__ == "__main__":
    main()
