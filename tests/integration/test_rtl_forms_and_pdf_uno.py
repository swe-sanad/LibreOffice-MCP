# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""LIVE test: RTL table-cell form controls, .ott template save, PDF post-processing,
and safe close against a real isolated LibreOffice instance.

    powershell -ExecutionPolicy Bypass -File scripts/run_integration.ps1 `
        -Port 2003 -Test tests/integration/test_rtl_forms_and_pdf_uno.py
"""

import os
import sys
import tempfile
import zipfile

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "mcp"))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "src"))

import libreoffice_mcp as server  # noqa: E402
from loconn.pdf_rw import PdfDocument, PdfName, PdfRef, PdfString  # noqa: E402

PORT = int(os.environ.get("LO_UNO_PORT", "2003"))


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _decode_pdf_str(val):
    if isinstance(val, PdfString):
        raw = val.raw
        if raw.startswith(b"\xfe\xff"):
            return raw[2:].decode("utf-16-be", errors="replace")
        return raw.decode("latin-1", errors="replace")
    return str(val)


def main():
    os.environ["LO_UNO_PORT"] = str(PORT)
    server._desktop()
    tmpdir = tempfile.mkdtemp(prefix="lo_rtl_forms_")

    # 1. Create an RTL Writer document with a 2x2 table
    server.tool_create_document({"type": "writer"})
    server.tool_writer_insert_heading({"text": "نموذج استبيان عربي", "level": 1})
    server.tool_writer_set_text_direction({"direction": "rtl"})
    server.tool_writer_insert_table({
        "rows": 2, "columns": 2,
        "data": [["الحقل", "القيمة"], ["الاسم الكامل", ""]],
    })
    table_name = server.tool_writer_list_tables({})["tables"][0]["name"]
    print("PASS: created RTL Writer document with table %s" % table_name)

    # 2. Insert AS_CHARACTER form controls inside table cells with full RTL/a11y/tab props
    r1 = server.tool_insert_form_control({
        "kind": "textfield",
        "name": "full_name",
        "table": table_name,
        "cell": "B2",
        "anchor_type": "AS_CHARACTER",
        "replace_cell_text": True,
        "width_mm": 60,
        "height_mm": 12,
        "multiline": True,
        "writing_mode": "rl-tb",
        "align": "right",
        "font_name": "Arial",
        "font_size": 11,
        "help_text": "أدخل الاسم الكامل",
        "tab_index": 1,
    })
    _assert(r1["inserted"] == "textfield", r1)
    _assert(r1["anchor_type"] == "AS_CHARACTER", r1)
    _assert(r1["table"] == table_name and r1["cell"] == "B2", r1)
    for prop in ("MultiLine", "WritingMode", "Align", "FontName",
                 "FontHeight", "HelpText", "TabIndex"):
        _assert(prop in r1["applied"], "missing %s in %r" % (prop, r1["applied"]))

    # Second control in cell A2 (same row, different horizontal position) to test RTL /Annots order
    r2 = server.tool_insert_form_control({
        "kind": "textfield",
        "name": "secondary_field",
        "table": table_name,
        "cell": "A2",
        "anchor_type": "AS_CHARACTER",
        "width_mm": 35,
        "height_mm": 10,
        "writing_mode": "rl-tb",
        "align": "right",
        "font_name": "Arial",
        "font_size": 10,
        "help_text": "حقل ثانوي",
        "tab_index": 2,
    })
    _assert(r2["inserted"] == "textfield", r2)
    print("PASS: insert_form_control AS_CHARACTER inside Writer table cells")

    # 3. Verify form_control list & set round-trip
    listed = server.tool_form_control({"action": "list"})
    by_name = {c["name"]: c for c in listed["controls"]}
    _assert("full_name" in by_name and "secondary_field" in by_name, listed)
    fn = by_name["full_name"]
    _assert(fn.get("MultiLine") is True, fn)
    _assert(fn.get("WritingMode") == 1, fn)
    _assert(fn.get("Align") == 2, fn)
    _assert(fn.get("FontName") == "Arial", fn)
    _assert(abs(float(fn.get("FontHeight", 0)) - 11.0) < 0.1, fn)
    _assert(fn.get("HelpText") == "أدخل الاسم الكامل", fn)
    _assert(fn.get("TabIndex") == 1, fn)
    _assert(fn.get("anchor_type") == "AS_CHARACTER", fn)
    _assert(fn.get("width_mm") and fn["width_mm"] > 50, fn)

    upd = server.tool_form_control({
        "action": "set", "name": "full_name",
        "help_text": "الاسم الرباعي الكامل", "tab_index": 3,
    })
    _assert("HelpText" in upd["applied"] and "TabIndex" in upd["applied"], upd)
    listed2 = {c["name"]: c for c in server.tool_form_control({"action": "list"})["controls"]}
    _assert(listed2["full_name"]["HelpText"] == "الاسم الرباعي الكامل", listed2)
    _assert(listed2["full_name"]["TabIndex"] == 3, listed2)
    print("PASS: form_control list & set live round-trip (anchor_type + RTL + HelpText)")

    # 4. Save as .ott template (writer8_template) and verify content.xml
    ott_path = os.path.join(tmpdir, "arabic_form.ott")
    saved = server.tool_save_document({"path": ott_path, "format": "ott"})
    _assert(saved["filter"] == "writer8_template", saved)
    _assert(os.path.isfile(ott_path), ott_path)
    with zipfile.ZipFile(ott_path, "r") as zf:
        cxml = zf.read("content.xml").decode("utf-8", errors="replace")
    _assert('text:anchor-type="as-char"' in cxml, "expected text:anchor-type=as-char in .ott")
    _assert('form:property-name="HelpText"' in cxml or "form:title" in cxml,
            "expected HelpText in saved .ott content.xml")
    _assert("الاسم الرباعي الكامل" in cxml, "expected HelpText serialized in .ott")
    print("PASS: save_document format='ott' (writer8_template) verified in content.xml")

    # 5. Export fillable PDF with all 4 post-processing options
    pdf_path = os.path.join(tmpdir, "arabic_form.pdf")
    exp = server.tool_export_document({
        "path": pdf_path,
        "format": "pdf",
        "form_fields": True,
        "forms_type": 1,
        "lang": "ar-LY",
        "viewer_direction": "r2l",
        "rtl_annots": True,
        "acroform_font": "Arial",
    })
    _assert(os.path.isfile(pdf_path), exp)
    pp = exp.get("post_processed") or {}
    _assert(pp.get("lang") == "ar-LY", pp)
    _assert(pp.get("viewer_direction") == "R2L", pp)
    _assert("rtl_annots" in pp, pp)
    _assert(pp.get("acroform_font", {}).get("applied") is True, pp)

    # Parse the real LibreOffice-exported + post-processed PDF to verify every detail
    doc = PdfDocument(open(pdf_path, "rb").read())
    cat = doc.resolve(doc.trailer["Root"])
    _assert(_decode_pdf_str(cat.get("Lang")) == "ar-LY", cat.get("Lang"))
    vp = doc.resolve(cat.get("ViewerPreferences"))
    _assert(vp.get("Direction") == PdfName("R2L"), vp)

    acro = doc.resolve(cat.get("AcroForm"))
    _assert(acro is not None, "missing /AcroForm")
    dr = doc.resolve(acro.get("DR"))
    fonts = doc.resolve(dr.get("Font"))
    _assert("LoEmbeddedFont" in fonts, "missing /LoEmbeddedFont in /AcroForm/DR/Font")
    _assert(acro.get("NeedAppearances") is True, "expected /NeedAppearances true")

    # Verify /Annots are ordered right-to-left on the first page
    pages = doc.resolve(cat.get("Pages"))
    kids = pages.get("Kids")
    page0 = doc.resolve(kids[0])
    annots = doc.resolve(page0.get("Annots"))
    _assert(len(annots) >= 2, "expected >= 2 form annotations, got %d" % len(annots))
    rects = [doc.resolve(a).get("Rect") for a in annots if isinstance(a, PdfRef)]
    mid_xs = [(float(r[0]) + float(r[2])) / 2.0 for r in rects]
    _assert(mid_xs[0] >= mid_xs[1], "expected RTL order (rightmost first), got %r" % mid_xs)
    # Check at least one widget has our Arabic /TU tooltip and rewritten /DA
    tus = [_decode_pdf_str(doc.resolve(a).get("TU")) for a in annots
           if isinstance(a, PdfRef) and doc.resolve(a).get("TU") is not None]
    _assert(any("الاسم" in t for t in tus), "expected Arabic /TU tooltip, got %r" % tus)
    das = [_decode_pdf_str(doc.resolve(a).get("DA")) for a in annots
           if isinstance(a, PdfRef) and doc.resolve(a).get("DA") is not None]
    _assert(any("/LoEmbeddedFont" in d for d in das), "expected /LoEmbeddedFont in /DA, got %r" % das)
    print("PASS: export_document PDF post-processing verified on real LibreOffice PDF "
          "(Lang=ar-LY, R2L, RTL /Annots %r, /LoEmbeddedFont, /TU)" % [round(x, 1) for x in mid_xs])

    # 6. Safe close
    closed = server.tool_close_document({})
    _assert("closed" in closed, closed)
    print("PASS: close_document succeeded cleanly via _close_doc_safe")
    print("\nALL LIVE RTL FORMS & PDF CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
