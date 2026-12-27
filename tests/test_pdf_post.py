# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline unit tests for PDF post-processing (mcp/loconn/pdf_post.py) and
shared_lifecycle.py template/filter parity."""

import os
import pathlib
import re
import sys
import tempfile
import unittest
import zlib
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from loconn import pdf_post, pdf_rw  # noqa: E402
from loconn.tools import shared_lifecycle  # noqa: E402


# --------------------------------------------------------------------------- #
# Synthetic PDF fixture builders
# --------------------------------------------------------------------------- #

def _build_pdf(objects, root_num=1, trailer_extra=None):
    """Build a valid minimal PDF with a classic xref table.

    ``objects`` is a dict ``{obj_num: bytes_body}`` (gen 0).
    """
    buf = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for num in sorted(objects.keys()):
        offsets[num] = len(buf)
        buf.extend(("%d 0 obj\n" % num).encode("ascii"))
        buf.extend(objects[num])
        buf.extend(b"\nendobj\n")
    size = max(objects.keys()) + 1
    xref_off = len(buf)
    buf.extend(b"xref\n")
    buf.extend(("0 %d\n" % size).encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for num in range(1, size):
        if num in offsets:
            buf.extend(("%010d 00000 n \n" % offsets[num]).encode("ascii"))
        else:
            buf.extend(b"0000000000 65535 f \n")
    trailer = "<< /Size %d /Root %d 0 R" % (size, root_num)
    if trailer_extra:
        trailer += " " + trailer_extra
    trailer += " >>"
    buf.extend(("trailer\n%s\nstartxref\n%d\n%%%%EOF\n" % (trailer, xref_off)).encode("ascii"))
    return bytes(buf), xref_off


def _build_xref_stream_pdf_with_objstm():
    """Build a PDF 1.5+ file using an /ObjStm for Catalog and a /Type /XRef stream."""
    buf = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    # Put obj 1 (Catalog) and obj 2 (Pages) inside ObjStm (obj 4)
    obj1_bytes = b"<< /Type /Catalog /Pages 2 0 R >>"
    obj2_bytes = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    header = b"1 0 2 %d " % (len(obj1_bytes) + 1)
    stm_plain = header + obj1_bytes + b"\n" + obj2_bytes
    stm_comp = zlib.compress(stm_plain, 9)

    offsets = {}
    # obj 3: Page (uncompressed)
    offsets[3] = len(buf)
    buf.extend(b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>\nendobj\n")
    # obj 4: ObjStm containing obj 1 and obj 2
    offsets[4] = len(buf)
    buf.extend(
        ("4 0 obj\n<< /Type /ObjStm /N 2 /First %d /Filter /FlateDecode /Length %d >>\nstream\n"
         % (len(header), len(stm_comp))).encode("ascii")
    )
    buf.extend(stm_comp)
    buf.extend(b"\nendstream\nendobj\n")

    # obj 5: XRef stream
    xref_off = len(buf)
    offsets[5] = xref_off
    entries = bytearray()
    # 0: free
    entries.extend(b"\x00\x00\x00\x00\x00\xff\xff")
    # 1: in ObjStm 4, index 0
    entries.extend(b"\x02" + (4).to_bytes(4, "big") + (0).to_bytes(2, "big"))
    # 2: in ObjStm 4, index 1
    entries.extend(b"\x02" + (4).to_bytes(4, "big") + (1).to_bytes(2, "big"))
    # 3: uncompressed
    entries.extend(b"\x01" + offsets[3].to_bytes(4, "big") + (0).to_bytes(2, "big"))
    # 4: uncompressed
    entries.extend(b"\x01" + offsets[4].to_bytes(4, "big") + (0).to_bytes(2, "big"))
    # 5: uncompressed (self)
    entries.extend(b"\x01" + offsets[5].to_bytes(4, "big") + (0).to_bytes(2, "big"))
    xcomp = zlib.compress(bytes(entries), 9)
    buf.extend(
        ("5 0 obj\n<< /Type /XRef /Size 6 /Root 1 0 R /W [1 4 2] /Filter /FlateDecode /Length %d >>\nstream\n"
         % len(xcomp)).encode("ascii")
    )
    buf.extend(xcomp)
    buf.extend(b"\nendstream\nendobj\n")
    buf.extend(("startxref\n%d\n%%%%EOF\n" % xref_off).encode("ascii"))
    return bytes(buf), xref_off


def _find_sample_ttf():
    candidates = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
        r"C:\Windows\Fonts\Amiri-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def _tool_def(name):
    for d in shared_lifecycle.TOOL_DEFS:
        if d["name"] == name:
            return d
    raise KeyError(name)


# --------------------------------------------------------------------------- #
# Gap 2 & schema parity tests
# --------------------------------------------------------------------------- #

class LifecycleSchemaParityTest(unittest.TestCase):
    def test_filters_include_all_template_formats(self):
        self.assertEqual(shared_lifecycle._FILTERS.get(("writer", "ott")), "writer8_template")
        self.assertEqual(shared_lifecycle._FILTERS.get(("calc", "ots")), "calc8_template")
        self.assertEqual(shared_lifecycle._FILTERS.get(("impress", "otp")), "impress8_template")
        self.assertEqual(shared_lifecycle._FILTERS.get(("draw", "otg")), "draw8_template")

    def test_save_document_enum_matches_filters(self):
        filter_formats = {fmt for (_kind, fmt) in shared_lifecycle._FILTERS}
        sd = _tool_def("save_document")
        enum_formats = set(sd["inputSchema"]["properties"]["format"]["enum"])
        self.assertEqual(enum_formats, filter_formats)
        for tpl_fmt in ("ots", "ott", "otp", "otg"):
            self.assertIn(tpl_fmt, sd["description"])

    def test_export_document_schema_has_postprocess_options(self):
        ed = _tool_def("export_document")
        props = ed["inputSchema"]["properties"]
        for key in ("lang", "viewer_direction", "rtl_annots", "acroform_font"):
            self.assertIn(key, props)
        self.assertEqual(props["viewer_direction"]["enum"], ["r2l", "l2r"])

    def test_export_document_rejects_password_with_postprocessing(self):
        class FakeDoc:
            def storeToURL(self, *_args):
                raise AssertionError("storeToURL must not be called")

        with mock.patch.object(shared_lifecycle, "_current_doc", return_value=FakeDoc()), \
             mock.patch.object(shared_lifecycle, "_doc_kind", return_value="writer"), \
             mock.patch.object(shared_lifecycle, "_to_url", return_value="file:///tmp/out.pdf"), \
             mock.patch.object(shared_lifecycle, "_pv", side_effect=lambda k, v: (k, v)), \
             mock.patch.dict(sys.modules, {"uno": mock.MagicMock()}):
            for pwd_key in ("password", "owner_password"):
                for post_arg in (
                    {"lang": "ar"},
                    {"viewer_direction": "r2l"},
                    {"rtl_annots": True},
                    {"acroform_font": "Arial"},
                ):
                    args = {"path": "out.pdf", "format": "pdf", pwd_key: "secret"}
                    args.update(post_arg)
                    with self.assertRaises(RuntimeError) as ctx:
                        shared_lifecycle.tool_export_document(args)
                    self.assertIn("encrypt", str(ctx.exception).lower())

    def test_export_document_rejects_invalid_viewer_direction_early(self):
        with mock.patch.object(shared_lifecycle, "_current_doc", return_value=object()), \
             mock.patch.object(shared_lifecycle, "_to_url", return_value="file:///tmp/out.pdf"), \
             mock.patch.dict(sys.modules, {"uno": mock.MagicMock()}):
            with self.assertRaises(ValueError):
                shared_lifecycle.tool_export_document({
                    "path": "out.pdf",
                    "format": "pdf",
                    "viewer_direction": "rtl",
                })

    def test_pdf_modules_under_1200_lines(self):
        for rel in ("mcp/loconn/pdf_rw.py", "mcp/loconn/pdf_post.py",
                    "mcp/loconn/tools/shared_lifecycle.py"):
            with open(ROOT / rel, "r", encoding="utf-8") as f:
                count = sum(1 for _ in f)
            self.assertLess(count, 1200, "%s has %d lines (>= 1200)" % (rel, count))
        for cls_name in ("PdfDict", "PdfDocument", "PdfName", "PdfRef",
                         "PdfStream", "PdfString"):
            self.assertIs(getattr(pdf_post, cls_name), getattr(pdf_rw, cls_name))

    def test_save_document_export_only_vs_save_as(self):
        def make_doc():
            doc = mock.MagicMock()
            return doc

        # Export-only formats use storeToURL and require path
        for kind, fmt in (("draw", "svg"), ("draw", "png"), ("writer", "pdf")):
            doc = make_doc()
            with mock.patch.object(shared_lifecycle, "_current_doc", return_value=doc), \
                 mock.patch.object(shared_lifecycle, "_doc_kind", return_value=kind), \
                 mock.patch.object(shared_lifecycle, "_to_url", return_value="file:///tmp/out." + fmt), \
                 mock.patch.object(shared_lifecycle, "_pv", side_effect=lambda k, v: (k, v)):
                res = shared_lifecycle.tool_save_document({"path": "out." + fmt, "format": fmt})
                self.assertIn("exported", res)
                doc.storeToURL.assert_called_once()
                doc.storeAsURL.assert_not_called()
                with self.assertRaises(RuntimeError):
                    shared_lifecycle.tool_save_document({"format": fmt})

        # Native/template formats use storeAsURL
        for kind, fmt in (("writer", "ott"), ("calc", "ots"),
                          ("impress", "otp"), ("writer", "odt")):
            doc = make_doc()
            with mock.patch.object(shared_lifecycle, "_current_doc", return_value=doc), \
                 mock.patch.object(shared_lifecycle, "_doc_kind", return_value=kind), \
                 mock.patch.object(shared_lifecycle, "_to_url", return_value="file:///tmp/out." + fmt), \
                 mock.patch.object(shared_lifecycle, "_pv", side_effect=lambda k, v: (k, v)):
                res = shared_lifecycle.tool_save_document({"path": "out." + fmt, "format": fmt})
                self.assertIn("saved", res)
                doc.storeAsURL.assert_called_once()
                doc.storeToURL.assert_not_called()

    def test_export_document_sets_overwrite_true(self):
        for fmt, path in (("pdf", "out.pdf"), ("csv", "out.csv")):
            doc = mock.MagicMock()
            with mock.patch.object(shared_lifecycle, "_current_doc", return_value=doc), \
                 mock.patch.object(shared_lifecycle, "_doc_kind", return_value="writer"), \
                 mock.patch.object(shared_lifecycle, "_to_url", return_value="file:///tmp/" + path), \
                 mock.patch.object(shared_lifecycle, "_pv", side_effect=lambda k, v: (k, v)), \
                 mock.patch.dict(sys.modules, {"uno": mock.MagicMock()}):
                shared_lifecycle.tool_export_document({"path": path, "format": fmt})
                doc.storeToURL.assert_called_once()
                props = doc.storeToURL.call_args[0][1]
                self.assertIn(("Overwrite", True), props)

    def test_close_and_reload_use_close_doc_safe(self):
        doc = mock.MagicMock()
        doc.getURL.return_value = "file:///tmp/doc.odt"
        newdoc = mock.MagicMock()
        desktop = mock.MagicMock()
        desktop.loadComponentFromURL.return_value = newdoc
        safe_close = mock.MagicMock()

        with mock.patch.object(shared_lifecycle, "_current_doc", return_value=doc), \
             mock.patch.object(shared_lifecycle, "_select_doc", return_value=None), \
             mock.patch.object(shared_lifecycle, "_doc_info", return_value={"title": "doc.odt"}), \
             mock.patch.object(shared_lifecycle, "_close_doc_safe", safe_close):
            res = shared_lifecycle.tool_close_document({})
            self.assertEqual(res, {"closed": {"title": "doc.odt"}})
            safe_close.assert_called_once_with(doc)
            doc.close.assert_not_called()

        safe_close.reset_mock()
        with mock.patch.object(shared_lifecycle, "_current_doc", return_value=doc), \
             mock.patch.object(shared_lifecycle, "_desktop", return_value=desktop), \
             mock.patch.object(shared_lifecycle, "_doc_info", return_value={"title": "doc.odt"}), \
             mock.patch.object(shared_lifecycle, "_pv", side_effect=lambda k, v: (k, v)), \
             mock.patch.object(shared_lifecycle, "_close_doc_safe", safe_close), \
             mock.patch("time.sleep"):
            res = shared_lifecycle.tool_reload_document({"save": False})
            self.assertEqual(res, {"reloaded": {"title": "doc.odt"}})
            safe_close.assert_called_once_with(doc)
            doc.close.assert_not_called()


# --------------------------------------------------------------------------- #
# Gap 3: pdf_post unit tests
# --------------------------------------------------------------------------- #

class PdfPostProcessTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmpdir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name, data):
        p = os.path.join(self.tmpdir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def _read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def test_lang_add_and_replace_chained_incremental(self):
        orig, orig_xref = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
        }, trailer_extra="/ID [<01020304> <05060708>]")
        path = self._write("lang.pdf", orig)

        s1 = pdf_post.postprocess_pdf(path, lang="ar-LY")
        self.assertEqual(s1["lang"], "ar-LY")
        after1 = self._read(path)
        self.assertTrue(after1.startswith(orig))
        doc1 = pdf_post.PdfDocument(after1)
        root1 = doc1.resolve(doc1.trailer["Root"])
        self.assertEqual(root1["Lang"].to_text(), "ar-LY")
        self.assertEqual(int(doc1.trailer["Prev"]), orig_xref)
        self.assertIn("ID", doc1.trailer)

        # Replace existing /Lang in a second incremental update
        s2 = pdf_post.postprocess_pdf(path, lang="en-US")
        self.assertEqual(s2["lang"], "en-US")
        after2 = self._read(path)
        self.assertTrue(after2.startswith(after1))
        doc2 = pdf_post.PdfDocument(after2)
        root2 = doc2.resolve(doc2.trailer["Root"])
        self.assertEqual(root2["Lang"].to_text(), "en-US")
        self.assertEqual(int(doc2.trailer["Prev"]), doc1.prev_startxref)

    def test_viewer_direction_fresh_inline_merge_and_indirect_merge(self):
        # 1. Fresh ViewerPreferences
        raw1, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
        })
        p1 = self._write("vp_fresh.pdf", raw1)
        s1 = pdf_post.postprocess_pdf(p1, viewer_direction="r2l")
        self.assertEqual(s1["viewer_direction"], "R2L")
        d1 = pdf_post.PdfDocument(self._read(p1))
        vp1 = d1.resolve(d1.resolve(d1.trailer["Root"])["ViewerPreferences"])
        self.assertEqual(str(vp1["Direction"]), "R2L")

        # 2. Inline existing ViewerPreferences
        raw2, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /FitWindow true /HideMenubar true >> >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
        })
        p2 = self._write("vp_inline.pdf", raw2)
        pdf_post.postprocess_pdf(p2, viewer_direction="R2L")
        d2 = pdf_post.PdfDocument(self._read(p2))
        vp2 = d2.resolve(d2.resolve(d2.trailer["Root"])["ViewerPreferences"])
        self.assertEqual(str(vp2["Direction"]), "R2L")
        self.assertTrue(vp2["FitWindow"])
        self.assertTrue(vp2["HideMenubar"])

        # 3. Indirect existing ViewerPreferences
        raw3, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R /ViewerPreferences 4 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
            4: b"<< /DisplayDocTitle true /Direction /R2L >>",
        })
        p3 = self._write("vp_indirect.pdf", raw3)
        pdf_post.postprocess_pdf(p3, viewer_direction="l2r")
        d3 = pdf_post.PdfDocument(self._read(p3))
        root3 = d3.resolve(d3.trailer["Root"])
        self.assertEqual(root3["ViewerPreferences"], pdf_post.PdfRef(4, 0))
        vp3 = d3.resolve(root3["ViewerPreferences"])
        self.assertEqual(str(vp3["Direction"]), "L2R")
        self.assertTrue(vp3["DisplayDocTitle"])

        # 4. Invalid direction
        with self.assertRaises(ValueError):
            pdf_post.postprocess_pdf(p1, viewer_direction="invalid")

    def test_rtl_annots_direct_and_indirect_multiline(self):
        # Page 1 (obj 3): direct /Annots with 5 widgets across 2 rows (row 1 has 2pt vertical jitter)
        #   Row 1 (top, y~700): 10 (left x=50..150), 11 (mid x=200..300), 12 (right x=400..500)
        #   Row 2 (bot, y~600): 13 (left x=50..150), 14 (right x=350..500)
        # Expected RTL order: [12, 11, 10, 14, 13]
        #
        # Page 2 (obj 4): indirect /Annots (obj 20) with existing /Tabs /C
        #   21 (left x=50..150, y=500..520), 22 (right x=300..400, y=500..520)
        # Expected RTL order: [22, 21] and /Tabs stays /C
        raw, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Annots [10 0 R 11 0 R 12 0 R 13 0 R 14 0 R] >>",
            4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Annots 20 0 R /Tabs /C >>",
            10: b"<< /Type /Annot /Subtype /Widget /Rect [50 700 150 720] >>",
            11: b"<< /Type /Annot /Subtype /Widget /Rect [200 702 300 722] >>",
            12: b"<< /Type /Annot /Subtype /Widget /Rect [400 699 500 719] >>",
            13: b"<< /Type /Annot /Subtype /Widget /Rect [50 600 150 620] >>",
            14: b"<< /Type /Annot /Subtype /Widget /Rect [350 600 500 620] >>",
            20: b"[21 0 R 22 0 R]",
            21: b"<< /Type /Annot /Subtype /Widget /Rect [50 500 150 520] >>",
            22: b"<< /Type /Annot /Subtype /Widget /Rect [300 500 400 520] >>",
        })
        path = self._write("annots.pdf", raw)
        summary = pdf_post.postprocess_pdf(path, rtl_annots=True)
        self.assertEqual(summary["rtl_annots"]["pages_touched"], 2)
        self.assertEqual(summary["rtl_annots"]["annotations_reordered"], 7)
        self.assertEqual(summary["rtl_annots"]["tabs_set"], 1)

        doc = pdf_post.PdfDocument(self._read(path))
        p1 = doc.get_object(3)
        self.assertEqual([r.obj_num for r in p1["Annots"]], [12, 11, 10, 14, 13])
        self.assertEqual(str(p1["Tabs"]), "R")

        p2 = doc.get_object(4)
        self.assertEqual(str(p2["Tabs"]), "C")
        self.assertEqual([r.obj_num for r in doc.resolve(p2["Annots"])], [22, 21])

    def test_incremental_update_xref_byte_offsets(self):
        orig, orig_xref = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
        })
        path = self._write("xref_check.pdf", orig)
        pdf_post.postprocess_pdf(path, lang="ar", viewer_direction="r2l")
        updated = self._read(path)

        # Verify trailing startxref and %%EOF
        self.assertTrue(updated.rstrip().endswith(b"%%EOF"))
        m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", updated)
        self.assertIsNotNone(m)
        new_xref_off = int(m.group(1))
        self.assertGreater(new_xref_off, orig_xref)
        self.assertTrue(updated[new_xref_off:].startswith(b"xref\n"))

        # Parse the appended xref subsection manually and assert 20-byte entries
        lines = updated[new_xref_off:].splitlines(keepends=True)
        self.assertEqual(lines[0], b"xref\n")
        start_num, count = (int(x) for x in lines[1].split())
        self.assertEqual(start_num, 1)
        self.assertEqual(count, 1)
        entry = lines[2]
        self.assertEqual(len(entry), 20)
        obj_off = int(entry[:10])
        self.assertTrue(updated[obj_off:].startswith(b"1 0 obj\n"))

        # Verify trailer /Prev and /Size
        trailer_text = b"".join(lines[3:])
        self.assertIn(("/Prev %d" % orig_xref).encode("ascii"), trailer_text)
        self.assertIn(b"/Size 4", trailer_text)

    def test_xref_stream_and_objstm_incremental_update(self):
        orig, orig_xref = _build_xref_stream_pdf_with_objstm()
        path = self._write("xref_stream.pdf", orig)
        summary = pdf_post.postprocess_pdf(path, lang="ar", viewer_direction="r2l")
        self.assertEqual(summary["xref_mode"], "stream")
        updated = self._read(path)
        self.assertTrue(updated.startswith(orig))

        doc = pdf_post.PdfDocument(updated)
        self.assertTrue(doc.uses_xref_stream)
        self.assertEqual(int(doc.trailer["Prev"]), orig_xref)
        root = doc.resolve(doc.trailer["Root"])
        self.assertEqual(root["Lang"].to_text(), "ar")
        self.assertEqual(str(root["ViewerPreferences"]["Direction"]), "R2L")
        # Obj 2 from original ObjStm is still readable
        pages = doc.get_object(2)
        self.assertEqual(str(pages["Type"]), "Pages")

    def test_encrypted_pdf_rejected(self):
        orig, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
            4: b"<< /Filter /Standard /V 2 /R 3 >>",
        }, trailer_extra="/Encrypt 4 0 R")
        path = self._write("encrypted.pdf", orig)
        with self.assertRaises(RuntimeError) as ctx:
            pdf_post.postprocess_pdf(path, lang="ar")
        self.assertIn("encrypt", str(ctx.exception).lower())

    def test_acroform_font_embedding_and_pdfa_flag(self):
        ttf_path = _find_sample_ttf()
        if ttf_path is None:
            self.skipTest("No sample TrueType (.ttf) font found on this system.")

        raw, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm 4 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Annots [6 0 R 8 0 R] >>",
            4: b"<< /Fields [6 0 R 7 0 R] /DR 5 0 R /DA (/Helv 12 Tf 0 0 0 rg) >>",
            5: b"<< >>",  # indirect /DR missing /Font
            6: b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (name) /Rect [50 700 250 720] /DA (/HeBo 0 Tf 0 g) >>",
            7: b"<< /FT /Tx /T (parent) /Kids [8 0 R] >>",
            8: b"<< /Type /Annot /Subtype /Widget /Parent 7 0 R /Rect [50 650 250 670] >>",  # no /DA
        })

        # Case A: preserve_pdfa_ua=False -> /NeedAppearances true
        p_norm = self._write("form_norm.pdf", raw)
        summary = pdf_post.postprocess_pdf(p_norm, acroform_font=ttf_path, preserve_pdfa_ua=False)
        af_sum = summary["acroform_font"]
        self.assertTrue(af_sum["applied"])
        self.assertTrue(af_sum["need_appearances"])
        self.assertGreater(af_sum["cmap_entries"], 100)
        self.assertEqual(af_sum["widgets_updated"], 2)

        updated = self._read(p_norm)
        self.assertTrue(updated.startswith(raw))
        doc = pdf_post.PdfDocument(updated)
        af = doc.resolve(doc.resolve(doc.trailer["Root"])["AcroForm"])
        self.assertTrue(af.get("NeedAppearances"))
        self.assertEqual(af["DA"].to_text(), "/LoEmbeddedFont 12 Tf 0 0 0 rg")

        # Validate font object graph: Type0 -> CIDFontType2 -> FontDescriptor -> FontFile2 + ToUnicode
        fonts = doc.resolve(doc.resolve(af["DR"])["Font"])
        self.assertIn("LoEmbeddedFont", fonts)
        type0 = doc.resolve(fonts["LoEmbeddedFont"])
        self.assertEqual(str(type0["Subtype"]), "Type0")
        self.assertEqual(str(type0["Encoding"]), "Identity-H")

        cid = doc.resolve(type0["DescendantFonts"][0])
        self.assertEqual(str(cid["Subtype"]), "CIDFontType2")
        self.assertEqual(str(cid["CIDToGIDMap"]), "Identity")
        self.assertIn("DW", cid)
        self.assertIn("W", cid)

        desc = doc.resolve(cid["FontDescriptor"])
        self.assertEqual(str(desc["Type"]), "FontDescriptor")
        ff2 = doc.resolve(desc["FontFile2"])
        with open(ttf_path, "rb") as f:
            expected_ttf = f.read()
        self.assertEqual(int(ff2.dict["Length1"]), len(expected_ttf))
        self.assertEqual(zlib.decompress(ff2.data), expected_ttf)

        # Validate ToUnicode CMap structure & <= 100 entries per beginbfchar block
        tounicode = doc.resolve(type0["ToUnicode"])
        cmap_text = zlib.decompress(tounicode.data).decode("ascii")
        self.assertIn("begincodespacerange", cmap_text)
        counts = [int(x) for x in re.findall(r"(\d+)\s+beginbfchar", cmap_text)]
        self.assertTrue(counts)
        self.assertTrue(all(1 <= c <= 100 for c in counts))
        # Check Arabic mapping present when sample font is Arial / Tahoma / Amiri
        if any(n in os.path.basename(ttf_path).lower() for n in ("arial", "tahoma", "amiri")):
            self.assertIn("<0627>", cmap_text)  # Arabic Letter Alef

        # Validate rewritten & synthesized widget /DA
        w6 = doc.get_object(6)
        w8 = doc.get_object(8)
        self.assertEqual(w6["DA"].to_text(), "/LoEmbeddedFont 0 Tf 0 g")
        self.assertEqual(w8["DA"].to_text(), "/LoEmbeddedFont 10 Tf 0 g")

        # Case B: preserve_pdfa_ua=True -> /NeedAppearances NOT set
        p_pdfa = self._write("form_pdfa.pdf", raw)
        sum_pdfa = pdf_post.postprocess_pdf(p_pdfa, acroform_font=ttf_path, preserve_pdfa_ua=True)
        self.assertFalse(sum_pdfa["acroform_font"]["need_appearances"])
        doc_pdfa = pdf_post.PdfDocument(self._read(p_pdfa))
        af_pdfa = doc_pdfa.resolve(doc_pdfa.resolve(doc_pdfa.trailer["Root"])["AcroForm"])
        self.assertNotIn("NeedAppearances", af_pdfa)

    def test_acroform_font_family_name_resolution(self):
        if os.name == "nt" and os.path.isfile(r"C:\Windows\Fonts\arial.ttf"):
            resolved = pdf_post._resolve_font_path("Arial")
            self.assertTrue(resolved.lower().endswith("arial.ttf"))
        elif _find_sample_ttf() is None:
            self.skipTest("No sample font on this system.")

    def test_acroform_missing_skips_gracefully(self):
        ttf_path = _find_sample_ttf()
        if ttf_path is None:
            self.skipTest("No sample TrueType (.ttf) font found on this system.")
        raw, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
        })
        p = self._write("no_form.pdf", raw)
        summary = pdf_post.postprocess_pdf(p, acroform_font=ttf_path)
        self.assertFalse(summary["acroform_font"]["applied"])
        self.assertIn("skipped", summary["acroform_font"])
        self.assertEqual(summary["incremental_bytes_added"], 0)

    def test_rejects_otf_and_ttc_fonts(self):
        with self.assertRaises(ValueError) as ctx_otf:
            pdf_post._parse_ttf(b"OTTO" + b"\x00" * 64)
        self.assertIn("otf", str(ctx_otf.exception).lower())

        with self.assertRaises(ValueError) as ctx_ttc:
            pdf_post._parse_ttf(b"ttcf" + b"\x00" * 64)
        self.assertIn("ttc", str(ctx_ttc.exception).lower())

    def test_da_rewrite_preserves_size_and_color(self):
        self.assertEqual(
            pdf_post._rewrite_da("/Helv 12 Tf 0 0 0 rg", "LoEmbeddedFont"),
            "/LoEmbeddedFont 12 Tf 0 0 0 rg",
        )
        self.assertEqual(
            pdf_post._rewrite_da("/HeBo 9.5 Tf 0.2 g", "LoEmbeddedFont"),
            "/LoEmbeddedFont 9.5 Tf 0.2 g",
        )
        self.assertEqual(
            pdf_post._rewrite_da("/Courier 0 Tf 1 0 0 0 k", "LoEmbeddedFont"),
            "/LoEmbeddedFont 0 Tf 1 0 0 0 k",
        )
        self.assertEqual(
            pdf_post._rewrite_da("", "LoEmbeddedFont"),
            "/LoEmbeddedFont 10 Tf 0 g",
        )

    def test_rtl_annots_groups_mixed_height_overlapping_row(self):
        # Two controls in the same Writer table row with different heights
        # (12mm left field vs 10mm right field): y_mid differs by ~9.2 pt
        # (>5 pt), yet they overlap vertically by 16.8 pt (>=40% of min height).
        raw, _ = _build_pdf({
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Annots [4 0 R 5 0 R] >>",
            4: b"<< /Type /Annot /Subtype /Widget /T (left_tall) /Rect [127.45 690.39 292.1 718.94] >>",
            5: b"<< /Type /Annot /Subtype /Widget /T (right_short) /Rect [374.1 683.79 468.35 707.19] >>",
        })
        p = self._write("mixed_height_row.pdf", raw)
        pdf_post.postprocess_pdf(p, rtl_annots=True)
        with open(p, "rb") as fh:
            doc = pdf_post.PdfDocument(fh.read())
        page = doc.resolve(doc.resolve(doc.resolve(doc.trailer["Root"])["Pages"])["Kids"][0])
        annots = doc.resolve(page["Annots"])
        names = [doc.resolve(ref)["T"].to_text() for ref in annots]
        self.assertEqual(names, ["right_short", "left_tall"])


if __name__ == "__main__":
    unittest.main()
