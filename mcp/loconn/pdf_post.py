# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Pure-stdlib PDF incremental-update post-processor.

Provides four composable operations on exported PDF files without any
third-party dependencies (runs inside LibreOffice's bundled Python):

  - ``lang``: set or replace ``/Lang`` on the PDF Catalog.
  - ``viewer_direction``: set ``/ViewerPreferences /Direction`` (``/R2L`` or
    ``/L2R``), merging with any existing ``/ViewerPreferences`` dictionary.
  - ``rtl_annots``: reorder each page's ``/Annots`` array top-to-bottom and
    right-to-left (grouping annotations within ~5 pt vertically) and set
    ``/Tabs /R`` if not already present.
  - ``acroform_font``: parse a TrueType (``.ttf``) font in pure Python, embed
    it unsubsetted as a ``Type0`` / ``CIDFontType2`` / ``FontFile2`` font with
    a ``ToUnicode`` CMap, attach it under ``/AcroForm /DR /Font``, rewrite
    ``/AcroForm /DA`` and widget ``/DA`` strings, and optionally set
    ``/NeedAppearances true`` (skipped when ``preserve_pdfa_ua=True``).

All edits are appended as a standard PDF incremental update via ``pdf_rw``
(preserving the original bytes, object numbers, and ``/ID``). Both classic
``xref`` tables and PDF 1.5+ ``/Type /XRef`` streams (including
``/Type /ObjStm`` object streams) are supported. Encrypted PDFs (``/Encrypt``
in trailer) are rejected with a clear ``RuntimeError``.
"""

import os
import re
import struct
import tempfile
import zlib
from collections import Counter

from .pdf_rw import (  # noqa: F401 - re-exported for backwards compatibility
    PdfDict,
    PdfDocument,
    PdfName,
    PdfRef,
    PdfStream,
    PdfString,
)

_ROW_TOLERANCE_PT = 5.0
_DEFAULT_FONT_ALIAS = "LoEmbeddedFont"
_DEFAULT_FONT_SIZE = "10"

_DA_FONT_RE = re.compile(
    r"/([^\s/<>()\[\]{}%]+)\s+([0-9]+(?:\.[0-9]+)?)\s+Tf\b"
)
_NAME_SAFE_RE = re.compile(r"[^A-Za-z0-9_+.-]+")

_SYSTEM_FONT_DIRS = None


# --------------------------------------------------------------------------- #
# Operation (a): /Lang & Operation (b): /ViewerPreferences /Direction
# --------------------------------------------------------------------------- #

def _apply_lang(doc, lang):
    root_num, root = doc.resolve_with_ref(doc.trailer["Root"])
    if root_num is None or not isinstance(root, dict):
        raise RuntimeError("Invalid PDF: /Root is not an indirect dictionary.")
    root["Lang"] = PdfString.from_text(lang)
    doc.set_object(root_num, root)
    return lang


def _apply_viewer_direction(doc, viewer_direction):
    d_lower = str(viewer_direction).strip().lower()
    if d_lower not in ("r2l", "l2r"):
        raise ValueError(
            "viewer_direction must be 'r2l' or 'l2r', got %r" % (viewer_direction,)
        )
    pdf_dir = PdfName("R2L" if d_lower == "r2l" else "L2R")
    root_num, root = doc.resolve_with_ref(doc.trailer["Root"])
    if root_num is None or not isinstance(root, dict):
        raise RuntimeError("Invalid PDF: /Root is not an indirect dictionary.")
    vp_val = root.get("ViewerPreferences")
    if vp_val is None:
        root["ViewerPreferences"] = PdfDict({"Direction": pdf_dir})
        doc.set_object(root_num, root)
    else:
        vp_num, vp = doc.resolve_with_ref(vp_val)
        if not isinstance(vp, dict):
            root["ViewerPreferences"] = PdfDict({"Direction": pdf_dir})
            doc.set_object(root_num, root)
        else:
            vp["Direction"] = pdf_dir
            if vp_num is not None:
                doc.set_object(vp_num, vp)
            else:
                root["ViewerPreferences"] = vp
                doc.set_object(root_num, root)
    return str(pdf_dir)


# --------------------------------------------------------------------------- #
# Operation (c): RTL /Annots ordering + /Tabs /R
# --------------------------------------------------------------------------- #

def _iter_pages(doc):
    """Yield ``(page_obj_num, page_dict)`` for every page in document order."""
    root = doc.resolve(doc.trailer["Root"])
    if not isinstance(root, dict) or "Pages" not in root:
        return
    visited = set()

    def walk(ref_or_node):
        num, node = doc.resolve_with_ref(ref_or_node)
        if not isinstance(node, dict):
            return
        if num is not None:
            if num in visited:
                return
            visited.add(num)
        ntype = str(node.get("Type", ""))
        kids = doc.resolve(node.get("Kids"))
        if ntype == "Pages" or (ntype != "Page" and isinstance(kids, list)):
            if isinstance(kids, list):
                for kid in kids:
                    for item in walk(kid):
                        yield item
        elif ntype == "Page" and num is not None:
            yield num, node

    for item in walk(root["Pages"]):
        yield item


def _extract_rect(doc, annot_item):
    annot = doc.resolve(annot_item)
    if not isinstance(annot, dict):
        return None
    rect = doc.resolve(annot.get("Rect"))
    if not isinstance(rect, list) or len(rect) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(rect[0]), float(rect[1]),
                          float(rect[2]), float(rect[3]))
    except (TypeError, ValueError):
        return None
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _same_visual_row(row, entry, row_tolerance):
    if abs(entry["y_mid"] - row["anchor_y"]) <= row_tolerance:
        return True
    overlap = min(row["y1"], entry["y1"]) - max(row["y0"], entry["y0"])
    row_h = max(row["y1"] - row["y0"], 1.0)
    ent_h = max(entry["y1"] - entry["y0"], 1.0)
    return overlap >= 0.4 * min(row_h, ent_h)


def _sort_annots_rtl(doc, annots, row_tolerance=_ROW_TOLERANCE_PT):
    """Sort annotations top-to-bottom (row-grouped) and right-to-left."""
    with_rect = []
    without_rect = []
    for idx, item in enumerate(annots):
        rect = _extract_rect(doc, item)
        if rect is None:
            without_rect.append(item)
        else:
            x0, y0, x1, y1 = rect
            with_rect.append({
                "item": item,
                "idx": idx,
                "y0": y0,
                "y1": y1,
                "y_mid": (y0 + y1) / 2.0,
                "x_mid": (x0 + x1) / 2.0,
                "x_right": x1,
            })

    # First order top-to-bottom by descending y_mid
    with_rect.sort(key=lambda e: (-e["y_mid"], -e["x_mid"], e["idx"]))

    rows = []
    for entry in with_rect:
        if rows and _same_visual_row(rows[-1], entry, row_tolerance):
            row = rows[-1]
            row["items"].append(entry)
            row["anchor_y"] = sum(x["y_mid"] for x in row["items"]) / len(row["items"])
            row["y0"] = min(row["y0"], entry["y0"])
            row["y1"] = max(row["y1"], entry["y1"])
        else:
            rows.append({"anchor_y": entry["y_mid"],
                         "y0": entry["y0"], "y1": entry["y1"],
                         "items": [entry]})

    ordered = []
    for row in rows:
        row["items"].sort(key=lambda e: (-e["x_mid"], -e["x_right"], e["idx"]))
        ordered.extend(e["item"] for e in row["items"])
    ordered.extend(without_rect)
    return ordered


def _apply_rtl_annots(doc):
    pages_touched = 0
    annots_reordered = 0
    tabs_set = 0
    for page_num, page in _iter_pages(doc):
        annots_val = page.get("Annots")
        if annots_val is None:
            continue
        annots_num, annots = doc.resolve_with_ref(annots_val)
        if not isinstance(annots, list) or not annots:
            continue
        page_changed = False
        if len(annots) > 1:
            sorted_annots = _sort_annots_rtl(doc, annots)
            if sorted_annots != annots:
                if annots_num is not None:
                    doc.set_object(annots_num, sorted_annots)
                else:
                    page["Annots"] = sorted_annots
                    doc.set_object(page_num, page)
                annots_reordered += len(sorted_annots)
                page_changed = True
        if "Tabs" not in page:
            page["Tabs"] = PdfName("R")
            doc.set_object(page_num, page)
            tabs_set += 1
            page_changed = True
        if page_changed:
            pages_touched += 1
    return {
        "pages_touched": pages_touched,
        "annotations_reordered": annots_reordered,
        "tabs_set": tabs_set,
    }


# --------------------------------------------------------------------------- #
# Operation (d): Pure-Python TrueType (.ttf) parser & AcroForm font embedder
# --------------------------------------------------------------------------- #

def _normalize_font_key(name):
    return re.sub(r"[\s_\-]+", "", str(name).strip().lower())


def _system_font_dirs():
    global _SYSTEM_FONT_DIRS
    if _SYSTEM_FONT_DIRS is not None:
        return list(_SYSTEM_FONT_DIRS)
    dirs = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR") or r"C:\Windows"
        dirs.append(os.path.join(windir, "Fonts"))
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            dirs.append(os.path.join(local_app, "Microsoft", "Windows", "Fonts"))
    elif os.uname().sysname == "Darwin":
        dirs.extend([
            "/Library/Fonts",
            "/System/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
        ])
    else:
        dirs.extend([
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            os.path.expanduser("~/.local/share/fonts"),
            os.path.expanduser("~/.fonts"),
        ])
    _SYSTEM_FONT_DIRS = dirs
    return list(dirs)


def _read_ttf_name_table(data, offset, length):
    """Extract {name_id: str} from a TrueType 'name' table."""
    if offset + 6 > len(data) or length < 6:
        return {}
    _fmt, count, str_off = struct.unpack_from(">HHH", data, offset)
    storage = offset + str_off
    names = {}
    priorities = {}
    rec_pos = offset + 6
    for _ in range(count):
        if rec_pos + 12 > len(data):
            break
        plat, enc, lang, nid, slen, soff = struct.unpack_from(">HHHHHH", data, rec_pos)
        rec_pos += 12
        if nid not in (1, 2, 4, 6):
            continue
        start = storage + soff
        end = start + slen
        if end > len(data):
            continue
        if plat == 3 and enc in (1, 10):
            prio = 3 if lang == 0x0409 else 2
            decoded = data[start:end].decode("utf-16-be", errors="ignore")
        elif plat == 1 and enc == 0:
            prio = 1
            decoded = data[start:end].decode("latin-1", errors="ignore")
        else:
            continue
        decoded = decoded.strip("\x00").strip()
        if decoded and prio > priorities.get(nid, 0):
            names[nid] = decoded
            priorities[nid] = prio
    return names


def _resolve_font_path(font_spec):
    spec = str(font_spec).strip()
    if os.path.isfile(spec):
        return os.path.abspath(spec)
    looks_like_path = (
        os.sep in spec
        or "/" in spec
        or spec.lower().endswith((".ttf", ".otf", ".ttc"))
    )
    if looks_like_path:
        raise FileNotFoundError("Font file not found: %s" % spec)

    target = _normalize_font_key(spec)
    dirs = [d for d in _system_font_dirs() if os.path.isdir(d)]
    candidates = []
    for d in dirs:
        for root, _sub, files in os.walk(d):
            for fn in files:
                if fn.lower().endswith(".ttf"):
                    candidates.append(os.path.join(root, fn))

    # Pass 1: filename match (exact stem or stem without "regular")
    for p in candidates:
        stem = _normalize_font_key(os.path.splitext(os.path.basename(p))[0])
        if stem == target or stem == target + "regular":
            return p

    # Pass 2: inspect TTF 'name' table (prefer Regular subfamily)
    family_matches = []
    for p in candidates:
        try:
            with open(p, "rb") as f:
                head = f.read(12)
                if len(head) < 12 or head[:4] not in (b"\x00\x01\x00\x00", b"true"):
                    continue
                num_tables = struct.unpack_from(">H", head, 4)[0]
                dir_bytes = f.read(num_tables * 16)
                name_info = None
                for i in range(num_tables):
                    tag, _chk, off, length = struct.unpack_from(">4sIII", dir_bytes, i * 16)
                    if tag == b"name":
                        name_info = (off, length)
                        break
                if name_info is None:
                    continue
                f.seek(name_info[0])
                raw_name = f.read(name_info[1])
                names = _read_ttf_name_table(raw_name, 0, len(raw_name))
        except OSError:
            continue
        fam = _normalize_font_key(names.get(1, ""))
        full = _normalize_font_key(names.get(4, ""))
        ps = _normalize_font_key(names.get(6, ""))
        sub = _normalize_font_key(names.get(2, ""))
        if target in (fam, full, ps):
            rank = 0 if sub == "regular" else 1
            family_matches.append((rank, p))
    if family_matches:
        family_matches.sort(key=lambda item: (item[0], item[1].lower()))
        return family_matches[0][1]

    raise FileNotFoundError(
        "TrueType font %r not found. Searched: %s" % (spec, ", ".join(dirs) or "(none)")
    )


def _parse_cmap_format4(data, offset):
    length = struct.unpack_from(">H", data, offset + 2)[0]
    if offset + length > len(data):
        return {}
    seg_count_x2 = struct.unpack_from(">H", data, offset + 6)[0]
    seg_count = seg_count_x2 // 2
    end_pos = offset + 14
    start_pos = end_pos + 2 * seg_count + 2
    delta_pos = start_pos + 2 * seg_count
    range_pos = delta_pos + 2 * seg_count
    if range_pos + 2 * seg_count > len(data):
        return {}

    gid_to_unicode = {}
    for i in range(seg_count):
        end_c = struct.unpack_from(">H", data, end_pos + 2 * i)[0]
        start_c = struct.unpack_from(">H", data, start_pos + 2 * i)[0]
        id_delta = struct.unpack_from(">h", data, delta_pos + 2 * i)[0]
        id_range_off = struct.unpack_from(">H", data, range_pos + 2 * i)[0]
        if start_c == 0xFFFF and end_c == 0xFFFF:
            continue
        for cp in range(start_c, end_c + 1):
            if id_range_off == 0:
                gid = (cp + id_delta) & 0xFFFF
            else:
                addr = range_pos + 2 * i + id_range_off + 2 * (cp - start_c)
                if addr + 2 > len(data):
                    continue
                gid = struct.unpack_from(">H", data, addr)[0]
                if gid != 0:
                    gid = (gid + id_delta) & 0xFFFF
            if gid != 0 and gid not in gid_to_unicode:
                gid_to_unicode[gid] = cp
    return gid_to_unicode


def _parse_cmap_format12(data, offset):
    if offset + 16 > len(data):
        return {}
    num_groups = struct.unpack_from(">I", data, offset + 12)[0]
    pos = offset + 16
    gid_to_unicode = {}
    for _ in range(num_groups):
        if pos + 12 > len(data):
            break
        start_c, end_c, start_gid = struct.unpack_from(">III", data, pos)
        pos += 12
        if end_c < start_c or end_c > 0x10FFFF:
            continue
        if (end_c - start_c) > 0x20000:
            continue
        for delta in range(end_c - start_c + 1):
            gid = start_gid + delta
            if 0 < gid <= 0xFFFF and gid not in gid_to_unicode:
                gid_to_unicode[gid] = start_c + delta
    return gid_to_unicode


def _parse_ttf(ttf_bytes):
    """Parse essential metrics and Unicode cmap from raw TrueType (.ttf) bytes."""
    if len(ttf_bytes) < 12:
        raise ValueError("Invalid TrueType font: file too short.")
    sfnt = ttf_bytes[:4]
    if sfnt == b"OTTO":
        raise ValueError(
            "OpenType CFF (.otf) fonts are not supported for PDF embedding; "
            "provide a TrueType (.ttf) font."
        )
    if sfnt == b"ttcf":
        raise ValueError(
            "TrueType Collection (.ttc) files are not supported; extract a "
            "single .ttf font file."
        )
    if sfnt not in (b"\x00\x01\x00\x00", b"true"):
        raise ValueError(
            "Invalid TrueType (.ttf) font signature: %r" % (sfnt,)
        )

    num_tables = struct.unpack_from(">H", ttf_bytes, 4)[0]
    tables = {}
    for i in range(num_tables):
        pos = 12 + i * 16
        if pos + 16 > len(ttf_bytes):
            break
        tag, _chk, off, length = struct.unpack_from(">4sIII", ttf_bytes, pos)
        tables[tag] = (off, length)

    for req in (b"head", b"hhea", b"maxp", b"hmtx", b"cmap"):
        if req not in tables:
            raise ValueError(
                "Invalid TrueType font: missing required table %r" % (req,)
            )

    head_off, _ = tables[b"head"]
    units_per_em = struct.unpack_from(">H", ttf_bytes, head_off + 18)[0]
    x_min, y_min, x_max, y_max = struct.unpack_from(">hhhh", ttf_bytes, head_off + 36)
    mac_style = struct.unpack_from(">H", ttf_bytes, head_off + 44)[0]
    scale = 1000.0 / float(units_per_em)

    hhea_off, _ = tables[b"hhea"]
    ascender, descender = struct.unpack_from(">hh", ttf_bytes, hhea_off + 4)
    num_h_metrics = struct.unpack_from(">H", ttf_bytes, hhea_off + 34)[0]

    maxp_off, _ = tables[b"maxp"]
    num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]

    hmtx_off, hmtx_len = tables[b"hmtx"]
    widths = []
    last_w = 0
    for i in range(num_h_metrics):
        if hmtx_off + i * 4 + 2 > len(ttf_bytes):
            break
        w = struct.unpack_from(">H", ttf_bytes, hmtx_off + i * 4)[0]
        last_w = int(round(w * scale))
        widths.append(last_w)
    while len(widths) < num_glyphs:
        widths.append(last_w)

    us_weight = 400
    is_italic = bool(mac_style & 0x02)
    cap_height = None
    if b"OS/2" in tables:
        os2_off, os2_len = tables[b"OS/2"]
        if os2_len >= 6 and os2_off + 6 <= len(ttf_bytes):
            os2_ver = struct.unpack_from(">H", ttf_bytes, os2_off)[0]
            us_weight = struct.unpack_from(">H", ttf_bytes, os2_off + 4)[0]
            if os2_len >= 64 and os2_off + 64 <= len(ttf_bytes):
                fs_sel = struct.unpack_from(">H", ttf_bytes, os2_off + 62)[0]
                if fs_sel & 0x01:
                    is_italic = True
            if os2_ver >= 2 and os2_len >= 90 and os2_off + 90 <= len(ttf_bytes):
                ch = struct.unpack_from(">h", ttf_bytes, os2_off + 88)[0]
                if ch > 0:
                    cap_height = int(round(ch * scale))

    italic_angle = 0.0
    is_fixed_pitch = False
    if b"post" in tables:
        post_off, post_len = tables[b"post"]
        if post_len >= 16 and post_off + 16 <= len(ttf_bytes):
            raw_angle = struct.unpack_from(">i", ttf_bytes, post_off + 4)[0]
            italic_angle = raw_angle / 65536.0
            if italic_angle != 0.0:
                is_italic = True
            is_fixed_pitch = struct.unpack_from(">I", ttf_bytes, post_off + 12)[0] != 0

    names = {}
    if b"name" in tables:
        name_off, name_len = tables[b"name"]
        names = _read_ttf_name_table(ttf_bytes, name_off, name_len)
    ps_raw = names.get(6) or names.get(4) or names.get(1) or "EmbeddedTTF"
    ps_name = _NAME_SAFE_RE.sub("", ps_raw) or "EmbeddedTTF"

    # Parse cmap: combine Format 4 (BMP) and Format 12 (full Unicode)
    cmap_off, _cmap_len = tables[b"cmap"]
    cmap_num = struct.unpack_from(">H", ttf_bytes, cmap_off + 2)[0]
    sub_f4 = None
    sub_f12 = None
    for i in range(cmap_num):
        rec = cmap_off + 4 + i * 8
        if rec + 8 > len(ttf_bytes):
            break
        plat, enc, rel_off = struct.unpack_from(">HHI", ttf_bytes, rec)
        abs_off = cmap_off + rel_off
        if abs_off + 2 > len(ttf_bytes):
            continue
        fmt = struct.unpack_from(">H", ttf_bytes, abs_off)[0]
        if fmt == 12 and (plat, enc) in ((3, 10), (0, 4), (0, 6)):
            if sub_f12 is None or (plat, enc) == (3, 10):
                sub_f12 = abs_off
        elif fmt == 4 and (plat, enc) in ((3, 1), (0, 3)):
            if sub_f4 is None or (plat, enc) == (3, 1):
                sub_f4 = abs_off

    gid_to_unicode = {}
    if sub_f4 is not None:
        gid_to_unicode.update(_parse_cmap_format4(ttf_bytes, sub_f4))
    if sub_f12 is not None:
        for gid, cp in _parse_cmap_format12(ttf_bytes, sub_f12).items():
            if gid not in gid_to_unicode:
                gid_to_unicode[gid] = cp

    ascent_pdf = int(round(ascender * scale))
    descent_pdf = int(round(descender * scale))
    if cap_height is None:
        cap_height = int(round(ascent_pdf * 0.7))
    stem_v = 140 if us_weight >= 700 else 80
    flags = 4  # Symbolic (recommended for Identity-H CID fonts)
    if is_fixed_pitch:
        flags |= 1
    if is_italic:
        flags |= 64

    return {
        "ps_name": ps_name,
        "flags": flags,
        "bbox": [
            int(round(x_min * scale)),
            int(round(y_min * scale)),
            int(round(x_max * scale)),
            int(round(y_max * scale)),
        ],
        "italic_angle": round(italic_angle, 2),
        "ascent": ascent_pdf,
        "descent": descent_pdf,
        "cap_height": cap_height,
        "stem_v": stem_v,
        "widths": widths,
        "gid_to_unicode": gid_to_unicode,
    }


def _build_pdf_widths(widths):
    """Return ``(default_width, w_array)`` compactly encoded for CIDFont /W."""
    if not widths:
        return 1000, []
    dw = Counter(widths).most_common(1)[0][0]
    w_arr = []
    n = len(widths)
    i = 0
    while i < n:
        if widths[i] == dw:
            i += 1
            continue
        # Check for constant run of same non-default width
        j = i + 1
        while j < n and widths[j] == widths[i]:
            j += 1
        if j - i >= 3:
            w_arr.extend([i, j - 1, widths[i]])
            i = j
            continue
        # Collect list of consecutive non-default widths
        run = []
        start = i
        while i < n and widths[i] != dw:
            # Break if a constant run of >=3 starts ahead
            if (i + 2 < n
                    and widths[i] == widths[i + 1] == widths[i + 2]):
                break
            run.append(widths[i])
            i += 1
        w_arr.extend([start, run])
    return dw, w_arr


def _build_tounicode_cmap(gid_to_unicode):
    """Build an Adobe Identity-UCS ToUnicode CMap (<=100 entries/block)."""
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
    ]
    items = [(gid, cp) for gid, cp in sorted(gid_to_unicode.items())
             if 0 <= gid <= 0xFFFF]
    for start in range(0, len(items), 100):
        chunk = items[start:start + 100]
        lines.append("%d beginbfchar" % len(chunk))
        for gid, cp in chunk:
            utf16_hex = chr(cp).encode("utf-16-be").hex().upper()
            lines.append("<%04X> <%s>" % (gid, utf16_hex))
        lines.append("endbfchar")
    lines.extend([
        "endcmap",
        "CMapName currentdict /CMap defineresource pop",
        "end",
        "end",
    ])
    return "\n".join(lines).encode("ascii")


def _embed_ttf_font(doc, ttf_bytes, info):
    """Emit FontFile2, FontDescriptor, CIDFontType2, ToUnicode, and Type0 objects."""
    comp_font = zlib.compress(ttf_bytes, 9)
    ff2_ref = doc.alloc_object(PdfStream(
        PdfDict({
            "Length": len(comp_font),
            "Length1": len(ttf_bytes),
            "Filter": PdfName("FlateDecode"),
        }),
        comp_font,
    ))

    ps_pdf_name = PdfName(info["ps_name"])
    desc_ref = doc.alloc_object(PdfDict({
        "Type": PdfName("FontDescriptor"),
        "FontName": ps_pdf_name,
        "Flags": info["flags"],
        "FontBBox": info["bbox"],
        "ItalicAngle": info["italic_angle"],
        "Ascent": info["ascent"],
        "Descent": info["descent"],
        "CapHeight": info["cap_height"],
        "StemV": info["stem_v"],
        "FontFile2": ff2_ref,
    }))

    dw, w_arr = _build_pdf_widths(info["widths"])
    cid_dict = PdfDict({
        "Type": PdfName("Font"),
        "Subtype": PdfName("CIDFontType2"),
        "BaseFont": ps_pdf_name,
        "CIDSystemInfo": PdfDict({
            "Registry": PdfString(b"Adobe", is_hex=False),
            "Ordering": PdfString(b"Identity", is_hex=False),
            "Supplement": 0,
        }),
        "FontDescriptor": desc_ref,
        "DW": dw,
        "CIDToGIDMap": PdfName("Identity"),
    })
    if w_arr:
        cid_dict["W"] = w_arr
    cid_ref = doc.alloc_object(cid_dict)

    cmap_raw = _build_tounicode_cmap(info["gid_to_unicode"])
    cmap_comp = zlib.compress(cmap_raw, 9)
    tounicode_ref = doc.alloc_object(PdfStream(
        PdfDict({
            "Length": len(cmap_comp),
            "Filter": PdfName("FlateDecode"),
        }),
        cmap_comp,
    ))

    type0_ref = doc.alloc_object(PdfDict({
        "Type": PdfName("Font"),
        "Subtype": PdfName("Type0"),
        "BaseFont": ps_pdf_name,
        "Encoding": PdfName("Identity-H"),
        "DescendantFonts": [cid_ref],
        "ToUnicode": tounicode_ref,
    }))
    return type0_ref


def _rewrite_da(da_text, font_alias, default_size=_DEFAULT_FONT_SIZE):
    if da_text:
        new_text, count = _DA_FONT_RE.subn(
            lambda m: "/%s %s Tf" % (font_alias, m.group(2)),
            da_text,
            count=1,
        )
        if count > 0:
            return new_text
    return "/%s %s Tf 0 g" % (font_alias, default_size)


def _apply_acroform_font(doc, font_spec, preserve_pdfa_ua=False):
    font_path = _resolve_font_path(font_spec)
    with open(font_path, "rb") as f:
        ttf_bytes = f.read()
    # Validate and parse font once before mutating AcroForm
    font_info = _parse_ttf(ttf_bytes)

    root_num, root = doc.resolve_with_ref(doc.trailer["Root"])
    if root_num is None or not isinstance(root, dict):
        raise RuntimeError("Invalid PDF: /Root is not an indirect dictionary.")

    af_val = root.get("AcroForm")
    if af_val is None:
        return {
            "applied": False,
            "skipped": "no /AcroForm dictionary in PDF",
            "font_path": font_path,
        }

    af_num, af = doc.resolve_with_ref(af_val)
    if not isinstance(af, dict):
        return {
            "applied": False,
            "skipped": "/AcroForm is not a dictionary",
            "font_path": font_path,
        }

    type0_ref = _embed_ttf_font(doc, ttf_bytes, font_info)
    font_alias = _DEFAULT_FONT_ALIAS

    # Ensure /AcroForm /DR /Font exists, respecting indirect refs at every level
    dr_val = af.get("DR")
    if dr_val is None:
        dr_num, dr = None, PdfDict()
        af["DR"] = dr
    else:
        dr_num, dr = doc.resolve_with_ref(dr_val)
        if not isinstance(dr, dict):
            dr_num, dr = None, PdfDict()
            af["DR"] = dr

    fonts_val = dr.get("Font")
    if fonts_val is None:
        fonts_num, fonts_dict = None, PdfDict()
        dr["Font"] = fonts_dict
    else:
        fonts_num, fonts_dict = doc.resolve_with_ref(fonts_val)
        if not isinstance(fonts_dict, dict):
            fonts_num, fonts_dict = None, PdfDict()
            dr["Font"] = fonts_dict

    fonts_dict[font_alias] = type0_ref
    if fonts_num is not None:
        doc.set_object(fonts_num, fonts_dict)
    elif dr_num is not None:
        dr["Font"] = fonts_dict
        doc.set_object(dr_num, dr)
    else:
        dr["Font"] = fonts_dict
        af["DR"] = dr

    # Update /AcroForm /DA
    old_af_da = doc.resolve(af.get("DA"))
    old_af_da_text = old_af_da.to_text() if isinstance(old_af_da, PdfString) else ""
    af["DA"] = PdfString(_rewrite_da(old_af_da_text, font_alias).encode("ascii"), is_hex=False)

    # Set /NeedAppearances true ONLY when not preserving PDF/A or PDF/UA
    need_appearances = False
    if not preserve_pdfa_ua:
        af["NeedAppearances"] = True
        need_appearances = True

    if af_num is not None:
        doc.set_object(af_num, af)
    else:
        root["AcroForm"] = af
        doc.set_object(root_num, root)

    # Rewrite /DA on all AcroForm fields (recursively) and page Widget annotations
    updated_widgets = set()
    visited_fields = set()

    def touch_field(ref_or_obj, inherited_ft=None):
        f_num, f_obj = doc.resolve_with_ref(ref_or_obj)
        if not isinstance(f_obj, dict) or f_num is None:
            return
        if f_num in visited_fields:
            return
        visited_fields.add(f_num)

        ft = f_obj.get("FT")
        eff_ft = str(doc.resolve(ft)) if ft is not None else inherited_ft
        kids = doc.resolve(f_obj.get("Kids"))
        is_widget = str(f_obj.get("Subtype", "")) == "Widget"
        has_da = "DA" in f_obj and f_obj["DA"] is not None

        if has_da:
            da_val = doc.resolve(f_obj["DA"])
            da_text = da_val.to_text() if isinstance(da_val, PdfString) else ""
            f_obj["DA"] = PdfString(
                _rewrite_da(da_text, font_alias).encode("ascii"), is_hex=False
            )
            doc.set_object(f_num, f_obj)
            updated_widgets.add(f_num)
        elif (is_widget or not kids) and eff_ft in ("Tx", "Ch"):
            f_obj["DA"] = PdfString(
                _rewrite_da("", font_alias).encode("ascii"), is_hex=False
            )
            doc.set_object(f_num, f_obj)
            updated_widgets.add(f_num)

        if isinstance(kids, list):
            for kid in kids:
                touch_field(kid, inherited_ft=eff_ft)

    fields = doc.resolve(af.get("Fields"))
    if isinstance(fields, list):
        for field_ref in fields:
            touch_field(field_ref)

    for _page_num, page in _iter_pages(doc):
        annots = doc.resolve(page.get("Annots"))
        if isinstance(annots, list):
            for annot_ref in annots:
                a_num, a_obj = doc.resolve_with_ref(annot_ref)
                if (isinstance(a_obj, dict)
                        and str(a_obj.get("Subtype", "")) == "Widget"
                        and a_num is not None
                        and a_num not in updated_widgets):
                    touch_field(annot_ref)

    return {
        "applied": True,
        "font_path": font_path,
        "postscript_name": font_info["ps_name"],
        "font_alias": "/" + font_alias,
        "cmap_entries": len(font_info["gid_to_unicode"]),
        "widgets_updated": len(updated_widgets),
        "need_appearances": need_appearances,
    }


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def postprocess_pdf(
    pdf_path,
    lang=None,
    viewer_direction=None,
    rtl_annots=False,
    acroform_font=None,
    preserve_pdfa_ua=False,
):
    """Apply composable post-processing steps to ``pdf_path`` in place.

    Writes changes atomically via a temporary file in the same directory using
    a standard PDF incremental update. Returns a dict summarizing each step.
    """
    if not os.path.isfile(pdf_path):
        raise FileNotFoundError("PDF file not found: %s" % pdf_path)

    with open(pdf_path, "rb") as f:
        original = f.read()

    doc = PdfDocument(original)
    summary = {}

    if lang is not None and str(lang).strip():
        summary["lang"] = _apply_lang(doc, str(lang).strip())

    if viewer_direction is not None and str(viewer_direction).strip():
        summary["viewer_direction"] = _apply_viewer_direction(doc, viewer_direction)

    if rtl_annots:
        summary["rtl_annots"] = _apply_rtl_annots(doc)

    if acroform_font is not None and str(acroform_font).strip():
        summary["acroform_font"] = _apply_acroform_font(
            doc, str(acroform_font).strip(), preserve_pdfa_ua=bool(preserve_pdfa_ua)
        )

    updated = doc.write_incremental()
    if updated is not original and updated != original:
        dest_dir = os.path.dirname(os.path.abspath(pdf_path)) or "."
        fd, tmp_path = tempfile.mkstemp(prefix=".loconn_pdf_", suffix=".pdf", dir=dest_dir)
        try:
            with os.fdopen(fd, "wb") as out_f:
                out_f.write(updated)
            os.replace(tmp_path, pdf_path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        summary["incremental_bytes_added"] = len(updated) - len(original)
        summary["xref_mode"] = "stream" if doc.uses_xref_stream else "table"
    else:
        summary["incremental_bytes_added"] = 0

    return summary
