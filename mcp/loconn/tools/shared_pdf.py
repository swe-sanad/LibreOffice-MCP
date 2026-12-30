# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Shared tools — PDF structural inspection, assertions, and page rendering.

Builds directly on ``loconn.pdf_rw`` (zero third-party dependencies) so agents
can deterministically inspect and assert exported PDFs (page count, geometry,
fonts, accessibility tags, bookmarks, links, AcroForm fields) and render clean
per-page images without fragile desktop window screenshots.
"""

import os
import re
import shutil
import subprocess

from ..core import *      # noqa: F401,F403 - shared UNO machinery
from ..core import (_schema, _STR, _BOOL, _INT, _NUM)  # noqa: F401
from ..pdf_post import _iter_pages
from ..pdf_rw import PdfDocument, PdfName, PdfStream, PdfString
from ..registry import register

_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")
_PT_TO_MM = 25.4 / 72.0

_NAMED_SIZES_MM = {
    "a4": (210.0, 297.0),
    "a3": (297.0, 420.0),
    "a5": (148.0, 210.0),
    "letter": (215.9, 279.4),
    "legal": (215.9, 355.6),
}

_RENDER_MEDIA = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "svg": "image/svg+xml",
}


def _pdf_text(val):
    if isinstance(val, PdfString):
        return val.to_text()
    if isinstance(val, PdfName):
        return str(val)
    if val is None:
        return None
    return str(val)


def _strip_subset(font_name):
    return _SUBSET_PREFIX_RE.sub("", str(font_name or ""))


def _inherited_attr(doc, page_dict, key):
    """Look up an inheritable Page tree attribute (e.g., MediaBox, Resources, Rotate)."""
    cur = page_dict
    seen = set()
    while isinstance(cur, dict):
        if key in cur:
            return doc.resolve(cur[key])
        parent_ref = cur.get("Parent")
        if parent_ref is None:
            break
        pnum, parent = doc.resolve_with_ref(parent_ref)
        if pnum is not None:
            if pnum in seen:
                break
            seen.add(pnum)
        cur = parent
    return None


def _box_mm(box):
    if not isinstance(box, list) or len(box) != 4:
        return None
    try:
        x0, y0, x1, y1 = (float(box[0]), float(box[1]),
                          float(box[2]), float(box[3]))
    except (TypeError, ValueError):
        return None
    return (round(abs(x1 - x0) * _PT_TO_MM, 1),
            round(abs(y1 - y0) * _PT_TO_MM, 1))


def _count_outlines(doc, root):
    outlines = doc.resolve(root.get("Outlines"))
    if not isinstance(outlines, dict):
        return 0
    visited = set()

    def _walk(ref_or_obj):
        total = 0
        cur_ref = ref_or_obj
        while cur_ref is not None:
            num, item = doc.resolve_with_ref(cur_ref)
            if not isinstance(item, dict):
                break
            if num is not None:
                if num in visited:
                    break
                visited.add(num)
            total += 1
            if "First" in item:
                total += _walk(item["First"])
            cur_ref = item.get("Next")
        return total

    return _walk(outlines.get("First"))


def _collect_fonts(doc, resources, fonts_raw, fonts_clean, unembedded, seen_font_objs):
    """Walk /Resources /Font (and /XObject Form streams) to inventory fonts."""
    res = doc.resolve(resources)
    if not isinstance(res, dict):
        return
    font_map = doc.resolve(res.get("Font"))
    if isinstance(font_map, dict):
        for fref in font_map.values():
            fnum, fobj = doc.resolve_with_ref(fref)
            if fnum is not None:
                if fnum in seen_font_objs:
                    continue
                seen_font_objs.add(fnum)
            if not isinstance(fobj, dict):
                continue
            base = _pdf_text(doc.resolve(fobj.get("BaseFont")))
            if not base:
                continue
            clean = _strip_subset(base)
            fonts_raw.add(base)
            fonts_clean.add(clean)
            # Determine embedding via FontDescriptor (or descendant CIDFont)
            desc = doc.resolve(fobj.get("FontDescriptor"))
            if desc is None and "DescendantFonts" in fobj:
                df_list = doc.resolve(fobj.get("DescendantFonts"))
                if isinstance(df_list, list) and df_list:
                    df = doc.resolve(df_list[0])
                    if isinstance(df, dict):
                        desc = doc.resolve(df.get("FontDescriptor"))
            if isinstance(desc, dict):
                has_stream = any(k in desc for k in ("FontFile", "FontFile2", "FontFile3"))
                if not has_stream:
                    unembedded.add(clean)
            else:
                # Standard Type1 base-14 fonts without FontDescriptor
                subtype = str(doc.resolve(fobj.get("Subtype")) or "")
                if subtype != "Type3":
                    unembedded.add(clean)

    xobjs = doc.resolve(res.get("XObject"))
    if isinstance(xobjs, dict):
        for xref in xobjs.values():
            xnum, xobj = doc.resolve_with_ref(xref)
            if xnum is not None:
                if xnum in seen_font_objs:
                    continue
                seen_font_objs.add(xnum)
            if isinstance(xobj, PdfStream):
                if str(xobj.dict.get("Subtype", "")) == "Form" and "Resources" in xobj.dict:
                    _collect_fonts(doc, xobj.dict.get("Resources"),
                                   fonts_raw, fonts_clean, unembedded, seen_font_objs)


def _collect_acroform_fields(doc, root):
    acro = doc.resolve(root.get("AcroForm"))
    if not isinstance(acro, dict):
        return []
    fields = doc.resolve(acro.get("Fields"))
    if not isinstance(fields, list):
        return []
    out = []
    visited = set()

    def _walk(items, prefix=""):
        for item in items:
            num, obj = doc.resolve_with_ref(item)
            if not isinstance(obj, dict):
                continue
            if num is not None:
                if num in visited:
                    continue
                visited.add(num)
            part = _pdf_text(doc.resolve(obj.get("T"))) or ""
            full_name = ("%s.%s" % (prefix, part)) if (prefix and part) else (part or prefix)
            kids = doc.resolve(obj.get("Kids"))
            # Kids may be child fields OR widget annotations for this field
            has_child_fields = False
            if isinstance(kids, list):
                for k in kids:
                    kobj = doc.resolve(k)
                    if isinstance(kobj, dict) and "T" in kobj:
                        has_child_fields = True
                        break
            if has_child_fields:
                _walk(kids, full_name)
            else:
                out.append({
                    "name": full_name,
                    "field_type": _pdf_text(doc.resolve(obj.get("FT"))),
                    "value": _pdf_text(doc.resolve(obj.get("V"))),
                    "da": _pdf_text(doc.resolve(obj.get("DA"))),
                })

    _walk(fields)
    return out


def _check_pdfua_xmp(doc, root):
    meta = doc.resolve(root.get("Metadata"))
    if not isinstance(meta, PdfStream):
        return False
    raw = meta.data
    filt = meta.dict.get("Filter")
    if str(filt) == "FlateDecode":
        try:
            import zlib
            raw = zlib.decompress(raw)
        except Exception:
            return False
    return b"pdfuaid:part" in raw


def _run_pdf_assertions(report, rules):
    failures = []
    pc = report["page_count"]
    if rules.get("exact_pages") is not None and pc != int(rules["exact_pages"]):
        failures.append("page_count=%d, expected exact_pages=%d" % (pc, int(rules["exact_pages"])))
    if rules.get("min_pages") is not None and pc < int(rules["min_pages"]):
        failures.append("page_count=%d, expected >= %d" % (pc, int(rules["min_pages"])))
    if rules.get("max_pages") is not None and pc > int(rules["max_pages"]):
        failures.append("page_count=%d, expected <= %d" % (pc, int(rules["max_pages"])))

    if rules.get("page_size"):
        want_key = str(rules["page_size"]).strip().lower()
        target = _NAMED_SIZES_MM.get(want_key)
        if target is None:
            failures.append("unknown page_size %r (supported: %s)"
                            % (rules["page_size"], ", ".join(sorted(_NAMED_SIZES_MM))))
        else:
            tw, th = target
            for p in report["pages"]:
                w, h = p.get("width_mm"), p.get("height_mm")
                if w is None or h is None:
                    failures.append("page %d missing MediaBox" % p["page"])
                    continue
                ok_portrait = abs(w - tw) <= 2.0 and abs(h - th) <= 2.0
                ok_landscape = abs(w - th) <= 2.0 and abs(h - tw) <= 2.0
                if not (ok_portrait or ok_landscape):
                    failures.append("page %d size %.1fx%.1fmm != %s (%.1fx%.1fmm)"
                                    % (p["page"], w, h, want_key.upper(), tw, th))

    if rules.get("tagged") is not None:
        if bool(report["tagged"]) != bool(rules["tagged"]):
            failures.append("tagged=%r, expected %r" % (report["tagged"], bool(rules["tagged"])))

    if rules.get("pdfua") is not None:
        if bool(report["pdfua"]) != bool(rules["pdfua"]):
            failures.append("pdfua=%r, expected %r" % (report["pdfua"], bool(rules["pdfua"])))

    if rules.get("lang"):
        want_lang = str(rules["lang"]).strip().lower()
        got_lang = (report.get("lang") or "").strip().lower()
        if not got_lang or not (got_lang == want_lang or got_lang.startswith(want_lang + "-")):
            failures.append("lang=%r, expected %r" % (report.get("lang"), rules["lang"]))

    if rules.get("direction"):
        want_dir = str(rules["direction"]).strip().upper()
        got_dir = (report.get("viewer_direction") or "").strip().upper()
        if got_dir != want_dir:
            failures.append("viewer_direction=%r, expected %r"
                            % (report.get("viewer_direction"), want_dir))

    fonts_lower = [f.lower() for f in report["fonts"]]
    for req in rules.get("required_fonts") or ():
        needle = str(req).strip().lower()
        if not any(needle in f for f in fonts_lower):
            failures.append("required font %r not found (present: %s)"
                            % (req, ", ".join(report["fonts"]) or "none"))

    for forb in rules.get("forbidden_fonts") or ():
        needle = str(forb).strip().lower()
        hits = [f for f in report["fonts"] if needle in f.lower()]
        if hits:
            failures.append("forbidden font %r matched: %s" % (forb, ", ".join(hits)))

    if rules.get("require_all_fonts_embedded") and report["unembedded_fonts"]:
        failures.append("unembedded fonts found: %s" % ", ".join(report["unembedded_fonts"]))

    if rules.get("require_bookmarks") and report["outlines_count"] <= 0:
        failures.append("expected PDF bookmarks/outlines, found 0")

    return {"passed": not failures, "failures": failures}


def inspect_pdf_file(path, assertions=None, compact=False):
    """Pure-stdlib structural audit of a PDF file on disk."""
    abs_path = os.path.abspath(path)
    if not os.path.isfile(abs_path):
        raise RuntimeError("PDF file not found: %s" % abs_path)

    with open(abs_path, "rb") as fh:
        doc = PdfDocument(fh.read())
    root = doc.resolve(doc.trailer.get("Root"))
    if not isinstance(root, dict):
        raise RuntimeError("Invalid PDF: /Root catalog is not a dictionary.")

    # Metadata (/Info)
    metadata = {}
    info = doc.resolve(doc.trailer.get("Info"))
    if isinstance(info, dict):
        for k in ("Title", "Author", "Subject", "Keywords", "Creator", "Producer"):
            if k in info:
                v = _pdf_text(doc.resolve(info[k]))
                if v:
                    metadata[k] = v

    # Catalog flags
    lang = _pdf_text(doc.resolve(root.get("Lang")))
    vp = doc.resolve(root.get("ViewerPreferences"))
    viewer_dir = (_pdf_text(doc.resolve(vp.get("Direction")))
                  if isinstance(vp, dict) and "Direction" in vp else None)
    mark_info = doc.resolve(root.get("MarkInfo"))
    marked = bool(isinstance(mark_info, dict) and mark_info.get("Marked") is True)
    has_struct_tree = "StructTreeRoot" in root
    tagged = bool(marked and has_struct_tree)
    pdfua = bool(tagged and _check_pdfua_xmp(doc, root))
    outlines_count = _count_outlines(doc, root)

    # Pages, fonts, annotations, links
    pages_info = []
    fonts_raw, fonts_clean, unembedded = set(), set(), set()
    seen_font_objs = set()
    links = []
    tabs_set = set()

    for idx, (_pnum, pdict) in enumerate(_iter_pages(doc), start=1):
        box = (_inherited_attr(doc, pdict, "CropBox")
               or _inherited_attr(doc, pdict, "MediaBox"))
        dims = _box_mm(box)
        rot = _inherited_attr(doc, pdict, "Rotate")
        try:
            rot_deg = int(rot or 0) % 360
        except (TypeError, ValueError):
            rot_deg = 0
        if dims is not None and rot_deg in (90, 270):
            dims = (dims[1], dims[0])

        res = _inherited_attr(doc, pdict, "Resources")
        if res is not None:
            _collect_fonts(doc, res, fonts_raw, fonts_clean, unembedded, seen_font_objs)

        if "Tabs" in pdict:
            tabs_set.add(str(doc.resolve(pdict["Tabs"])))

        annots = doc.resolve(pdict.get("Annots"))
        annot_count = len(annots) if isinstance(annots, list) else 0
        page_links = 0
        if isinstance(annots, list):
            for aref in annots:
                aobj = doc.resolve(aref)
                if not isinstance(aobj, dict):
                    continue
                if str(doc.resolve(aobj.get("Subtype")) or "") == "Link":
                    page_links += 1
                    act = doc.resolve(aobj.get("A"))
                    uri = (_pdf_text(doc.resolve(act.get("URI")))
                           if isinstance(act, dict) and "URI" in act else None)
                    rect = doc.resolve(aobj.get("Rect"))
                    links.append({
                        "page": idx,
                        "uri": uri,
                        "rect": ([round(float(v), 1) for v in rect]
                                 if isinstance(rect, list) and len(rect) == 4 else None),
                    })

        p_entry = {
            "page": idx,
            "width_mm": dims[0] if dims else None,
            "height_mm": dims[1] if dims else None,
            "orientation": ("landscape" if (dims and dims[0] > dims[1]) else "portrait") if dims else None,
            "annotations": annot_count,
            "links": page_links,
        }
        pages_info.append(p_entry)

    # Also check AcroForm default resources for fonts
    acro = doc.resolve(root.get("AcroForm"))
    if isinstance(acro, dict) and "DR" in acro:
        _collect_fonts(doc, acro.get("DR"), fonts_raw, fonts_clean, unembedded, seen_font_objs)

    form_fields = _collect_acroform_fields(doc, root)

    report = {
        "path": abs_path,
        "file_size_bytes": os.path.getsize(abs_path),
        "page_count": len(pages_info),
        "fonts": sorted(fonts_clean),
        "unembedded_fonts": sorted(unembedded),
        "metadata": metadata,
        "lang": lang,
        "viewer_direction": viewer_dir,
        "tagged": tagged,
        "pdfua": pdfua,
        "outlines_count": outlines_count,
        "tabs": sorted(tabs_set),
        "link_count": len(links),
        "form_field_count": len(form_fields),
    }

    if compact:
        if pages_info:
            report["page_size_mm"] = [pages_info[0]["width_mm"], pages_info[0]["height_mm"]]
            mixed = len({(p["width_mm"], p["height_mm"]) for p in pages_info}) > 1
            if mixed:
                report["mixed_page_sizes"] = True
    else:
        report["pages"] = pages_info
        report["links"] = links
        report["form_fields"] = form_fields

    if assertions:
        report["assertions"] = _run_pdf_assertions(
            dict(report, pages=pages_info), assertions
        )

    return report


def tool_inspect_pdf(args):
    """Inspect an exported PDF's structure, geometry, fonts, tags, links, and
    AcroForm fields, optionally evaluating declarative assertions."""
    return inspect_pdf_file(
        args["path"],
        assertions=args.get("assert"),
        compact=bool(args.get("compact", False)),
    )


def _parse_page_selection(spec, total_pages):
    """Parse None, int, list[int], or '1-3,5' into sorted unique 1-based page ints."""
    if spec is None or spec == "":
        return list(range(1, total_pages + 1))
    wanted = set()
    if isinstance(spec, int):
        wanted.add(spec)
    elif isinstance(spec, list):
        for item in spec:
            wanted.add(int(item))
    else:
        for part in str(spec).split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                lo_s, hi_s = part.split("-", 1)
                lo, hi = int(lo_s.strip()), int(hi_s.strip())
                for n in range(lo, hi + 1):
                    wanted.add(n)
            else:
                wanted.add(int(part))
    valid = sorted(p for p in wanted if 1 <= p <= total_pages)
    if not valid:
        raise RuntimeError("No valid pages in %r (document has %d pages)." % (spec, total_pages))
    return valid


def tool_render_pdf_pages(args):
    """Render pages of a PDF to PNG/JPG/SVG image files for visual verification
    without fragile desktop screenshots. Uses pdftoppm or mutool when installed
    on PATH, falling back to LibreOffice hidden Draw import + GraphicExportFilter."""
    abs_pdf = os.path.abspath(args["path"])
    if not os.path.isfile(abs_pdf):
        raise RuntimeError("PDF file not found: %s" % abs_pdf)

    fmt = str(args.get("format", "png")).lower()
    media = _RENDER_MEDIA.get(fmt)
    if media is None:
        raise RuntimeError("format must be one of %s" % sorted(_RENDER_MEDIA))
    dpi = int(args.get("dpi", 120))
    if dpi < 36 or dpi > 600:
        raise RuntimeError("dpi must be between 36 and 600, got %d" % dpi)

    out_dir = args.get("output_dir")
    if not out_dir:
        stem = os.path.splitext(os.path.basename(abs_pdf))[0]
        out_dir = os.path.join(os.path.dirname(abs_pdf), stem + "_pages")
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)

    # Determine page count cheaply via pdf_rw so selection validates before launching tools
    pdf_info = inspect_pdf_file(abs_pdf, compact=True)
    total_pages = pdf_info["page_count"]
    selected = _parse_page_selection(args.get("pages"), total_pages)
    ext = "jpg" if fmt == "jpeg" else fmt

    # 1) Fast path: pdftoppm (Poppler)
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm and fmt in ("png", "jpg", "jpeg"):
        flag = "-png" if fmt == "png" else "-jpeg"
        files = []
        # Group contiguous ranges or render selected pages cleanly
        for p in selected:
            prefix = os.path.join(out_dir, "page-%02d" % p)
            subprocess.run(
                [pdftoppm, flag, "-r", str(dpi), "-f", str(p), "-l", str(p),
                 "-singlefile", abs_pdf, prefix],
                check=True, capture_output=True,
            )
            files.append(os.path.abspath(prefix + "." + ext))
        return {"path": abs_pdf, "output_dir": out_dir, "backend": "pdftoppm",
                "format": ext, "dpi": dpi, "count": len(files), "files": files}

    # 2) Fast path: mutool (MuPDF)
    mutool = shutil.which("mutool")
    if mutool and fmt == "png":
        files = []
        for p in selected:
            out_path = os.path.join(out_dir, "page-%02d.png" % p)
            subprocess.run(
                [mutool, "draw", "-r", str(dpi), "-o", out_path, abs_pdf, str(p)],
                check=True, capture_output=True,
            )
            files.append(os.path.abspath(out_path))
        return {"path": abs_pdf, "output_dir": out_dir, "backend": "mutool",
                "format": "png", "dpi": dpi, "count": len(files), "files": files}

    # 3) Zero-dependency fallback: hidden LibreOffice Draw import + GraphicExportFilter
    state = _connect()
    desktop = state["desktop"]
    load_props = (
        _pv("Hidden", True),
        _pv("ReadOnly", True),
        _pv("FilterName", "draw_pdf_import"),
    )
    draw_doc = desktop.loadComponentFromURL(_to_url(abs_pdf), "_blank", 0, load_props)
    if draw_doc is None:
        raise RuntimeError("LibreOffice Draw could not import PDF: %s" % abs_pdf)
    try:
        draw_pages = draw_doc.getDrawPages()
        draw_count = draw_pages.getCount()
        gef = state["smgr"].createInstanceWithContext(
            "com.sun.star.drawing.GraphicExportFilter", state["ctx"])
        files = []
        for p in selected:
            if p > draw_count:
                continue
            page = draw_pages.getByIndex(p - 1)
            out_path = os.path.join(out_dir, "page-%02d.%s" % (p, ext))
            # Page Width/Height are in 1/100 mm -> convert to pixels at requested DPI
            filter_data = []
            try:
                w_px = max(1, int(round((page.Width / 2540.0) * dpi)))
                h_px = max(1, int(round((page.Height / 2540.0) * dpi)))
                filter_data = [_pv("PixelWidth", w_px), _pv("PixelHeight", h_px)]
            except Exception:
                pass
            export_props = [_pv("URL", _to_url(out_path)), _pv("MediaType", media)]
            if filter_data and fmt != "svg":
                export_props.append(_pv("FilterData",
                                        _any_seq("com.sun.star.beans.PropertyValue",
                                                 filter_data)))
            gef.setSourceDocument(page)
            gef.filter(tuple(export_props))
            files.append(os.path.abspath(out_path))
        return {"path": abs_pdf, "output_dir": out_dir,
                "backend": "libreoffice_draw", "format": ext, "dpi": dpi,
                "count": len(files), "files": files}
    finally:
        _close_doc_safe(draw_doc)


TOOL_DEFS = [
    {"name": "inspect_pdf",
     "description": "Inspect an exported PDF file on disk without taking a screenshot: returns exact page count, per-page dimensions in mm, embedded/unembedded fonts, metadata, /Lang, /ViewerPreferences /Direction, tagged/PDF-UA status, bookmarks, hyperlinks, and AcroForm fields. Pass 'assert' ({min_pages, max_pages, exact_pages, page_size, tagged, pdfua, lang, direction, required_fonts, forbidden_fonts, require_all_fonts_embedded, require_bookmarks}) for deterministic pass/fail checks.",
     "inputSchema": _schema({
         "path": dict(_STR, description="path to the .pdf file to inspect"),
         "compact": dict(_BOOL, description="omit per-page/link/field lists for a smaller summary"),
         "assert": {
             "type": "object",
             "description": "optional assertions to evaluate against the PDF",
             "properties": {
                 "exact_pages": _INT,
                 "min_pages": _INT,
                 "max_pages": _INT,
                 "page_size": dict(_STR, description="e.g. 'A4', 'Letter'"),
                 "tagged": _BOOL,
                 "pdfua": _BOOL,
                 "lang": _STR,
                 "direction": dict(_STR, enum=["R2L", "L2R"]),
                 "required_fonts": {"type": "array", "items": _STR},
                 "forbidden_fonts": {"type": "array", "items": _STR},
                 "require_all_fonts_embedded": _BOOL,
                 "require_bookmarks": _BOOL,
             },
         },
     }, ["path"])},
    {"name": "render_pdf_pages",
     "description": "Render pages of an exported PDF to PNG/JPG/SVG image files (page-01.png, ...) for clean visual verification without desktop screenshots. Uses pdftoppm/mutool if installed, otherwise falls back to LibreOffice hidden Draw import.",
     "inputSchema": _schema({
         "path": dict(_STR, description="path to the .pdf file"),
         "output_dir": dict(_STR, description="directory for rendered page images (default: <stem>_pages beside PDF)"),
         "pages": dict(_STR, description="optional 1-based page selection, e.g. '1-3,5' (default: all)"),
         "format": dict(_STR, enum=["png", "jpg", "svg"], description="output image format (default png)"),
         "dpi": dict(_INT, description="render resolution 36-600 (default 120)"),
     }, ["path"])},
]

register(globals(), TOOL_DEFS,
         basic=['inspect_pdf', 'render_pdf_pages'],
         read_only=['inspect_pdf', 'render_pdf_pages'])
