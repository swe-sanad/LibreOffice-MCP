# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Pure-stdlib PDF reader, serializer, and incremental updater.

Supports classic ``xref`` tables and PDF 1.5+ ``/Type /XRef`` streams
(including ``/Type /ObjStm`` object streams and PNG-predicted FlateDecode
streams). Encrypted PDFs (``/Encrypt`` in trailer) are rejected with a clear
``RuntimeError``.

Runs inside LibreOffice's bundled Python with zero third-party dependencies.
"""

import zlib

_WS = b"\x00\t\n\f\r "
_DELIM = b"()<>[]{}/%"
_WS_OR_DELIM = _WS + _DELIM


# --------------------------------------------------------------------------- #
# Lightweight PDF value types
# --------------------------------------------------------------------------- #

class PdfName(str):
    """A PDF name object stored without the leading '/'."""

    def __repr__(self):
        return "PdfName(%r)" % (str(self),)


class PdfRef:
    """An indirect object reference (``obj_num gen_num R``)."""

    __slots__ = ("obj_num", "gen_num")

    def __init__(self, obj_num, gen_num=0):
        self.obj_num = int(obj_num)
        self.gen_num = int(gen_num)

    def __eq__(self, other):
        return (isinstance(other, PdfRef)
                and self.obj_num == other.obj_num
                and self.gen_num == other.gen_num)

    def __hash__(self):
        return hash((self.obj_num, self.gen_num))

    def __repr__(self):
        return "PdfRef(%d, %d)" % (self.obj_num, self.gen_num)


class PdfString:
    """A PDF literal ``(...)`` or hex ``<...>`` string storing decoded bytes."""

    __slots__ = ("raw", "is_hex")

    def __init__(self, raw, is_hex=False):
        if isinstance(raw, str):
            raw = raw.encode("latin-1")
        self.raw = bytes(raw)
        self.is_hex = bool(is_hex)

    @classmethod
    def from_text(cls, text):
        """Encode a Python str as ASCII literal or UTF-16BE BOM hex string."""
        if all(0x20 <= ord(ch) <= 0x7E for ch in text):
            return cls(text.encode("ascii"), is_hex=False)
        return cls(b"\xfe\xff" + text.encode("utf-16-be"), is_hex=True)

    def to_text(self):
        """Decode raw PDF string bytes to a Python str."""
        if self.raw.startswith(b"\xfe\xff"):
            return self.raw[2:].decode("utf-16-be", errors="replace")
        return self.raw.decode("latin-1", errors="replace")

    def __eq__(self, other):
        return (isinstance(other, PdfString)
                and self.raw == other.raw
                and self.is_hex == other.is_hex)

    def __repr__(self):
        return "PdfString(%r, is_hex=%r)" % (self.raw, self.is_hex)


class PdfDict(dict):
    """PDF dictionary keyed by str (name without leading '/')."""


class PdfStream:
    """PDF stream object holding its dictionary and raw (possibly filtered) data."""

    __slots__ = ("dict", "data")

    def __init__(self, stream_dict, data):
        self.dict = PdfDict(stream_dict)
        self.data = bytes(data)

    def __repr__(self):
        return "PdfStream(%r, len=%d)" % (dict(self.dict), len(self.data))


# --------------------------------------------------------------------------- #
# PDF tokenizer & parser
# --------------------------------------------------------------------------- #

class _EOF(Exception):
    pass


def _skip_ws_comments(data, pos):
    n = len(data)
    while pos < n:
        b = data[pos]
        if b in _WS:
            pos += 1
        elif b == 37:  # '%'
            nl = data.find(b"\n", pos)
            cr = data.find(b"\r", pos)
            if nl == -1 and cr == -1:
                return n
            if nl == -1:
                pos = cr + 1
            elif cr == -1:
                pos = nl + 1
            else:
                pos = min(nl, cr) + 1
        else:
            break
    return pos


def _decode_pdf_name(raw_bytes):
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        b = raw_bytes[i]
        if b == 35 and i + 2 < n:  # '#XX'
            try:
                out.append(int(raw_bytes[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(b)
        i += 1
    return out.decode("utf-8", errors="latin-1")


def _read_literal_string(data, pos):
    # pos points right after opening '('
    n = len(data)
    out = bytearray()
    depth = 1
    while pos < n and depth > 0:
        b = data[pos]
        pos += 1
        if b == 92:  # '\'
            if pos >= n:
                break
            nxt = data[pos]
            pos += 1
            if nxt == 110:      # n
                out.append(10)
            elif nxt == 114:    # r
                out.append(13)
            elif nxt == 116:    # t
                out.append(9)
            elif nxt == 98:     # b
                out.append(8)
            elif nxt == 102:    # f
                out.append(12)
            elif nxt in (40, 41, 92):  # '(', ')', '\'
                out.append(nxt)
            elif nxt == 13:     # \r or \r\n line continuation
                if pos < n and data[pos] == 10:
                    pos += 1
            elif nxt == 10:     # \n line continuation
                pass
            elif 48 <= nxt <= 55:  # octal \ddd
                oct_digits = bytes([nxt])
                for _ in range(2):
                    if pos < n and 48 <= data[pos] <= 55:
                        oct_digits += bytes([data[pos]])
                        pos += 1
                    else:
                        break
                out.append(int(oct_digits, 8) & 0xFF)
            else:
                out.append(nxt)
        elif b == 40:  # '('
            depth += 1
            out.append(b)
        elif b == 41:  # ')'
            depth -= 1
            if depth > 0:
                out.append(b)
        elif b == 13:  # CR or CRLF normalizes to LF in PDF literal strings
            if pos < n and data[pos] == 10:
                pos += 1
            out.append(10)
        else:
            out.append(b)
    return PdfString(bytes(out), is_hex=False), pos


def _read_hex_string(data, pos):
    # pos points right after opening '<'
    end = data.find(b">", pos)
    if end == -1:
        raise ValueError("Unterminated PDF hex string")
    hex_chars = bytes(b for b in data[pos:end] if b not in _WS)
    if len(hex_chars) % 2 == 1:
        hex_chars += b"0"
    return PdfString(bytes.fromhex(hex_chars.decode("ascii")), is_hex=True), end + 1


def _read_raw_token(data, pos):
    pos = _skip_ws_comments(data, pos)
    n = len(data)
    if pos >= n:
        return None, pos
    b = data[pos]
    if b == 60:  # '<'
        if pos + 1 < n and data[pos + 1] == 60:
            return b"<<", pos + 2
        return _read_hex_string(data, pos + 1)
    if b == 62:  # '>'
        if pos + 1 < n and data[pos + 1] == 62:
            return b">>", pos + 2
        return b">", pos + 1
    if b in (91, 93, 123, 125):  # [ ] { }
        return bytes([b]), pos + 1
    if b == 40:  # '('
        return _read_literal_string(data, pos + 1)
    if b == 47:  # '/'
        pos += 1
        start = pos
        while pos < n and data[pos] not in _WS_OR_DELIM:
            pos += 1
        return PdfName(_decode_pdf_name(data[start:pos])), pos
    start = pos
    while pos < n and data[pos] not in _WS_OR_DELIM:
        pos += 1
    return data[start:pos], pos


def _parse_number_or_keyword(tok):
    if tok == b"true":
        return True
    if tok == b"false":
        return False
    if tok == b"null":
        return None
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        pass
    return tok  # raw keyword bytes


def _parse_value(data, pos):
    tok, pos = _read_raw_token(data, pos)
    if tok is None:
        raise _EOF("Unexpected end of PDF data")
    if isinstance(tok, (PdfName, PdfString)):
        return tok, pos
    if tok == b"<<":
        d = PdfDict()
        while True:
            key_tok, pos2 = _read_raw_token(data, pos)
            if key_tok is None:
                raise _EOF("Unterminated PDF dictionary")
            if key_tok == b">>":
                return d, pos2
            if not isinstance(key_tok, PdfName):
                raise ValueError("Expected PDF dict key name, got %r" % (key_tok,))
            val, pos = _parse_value(data, pos2)
            d[str(key_tok)] = val
    if tok == b"[":
        arr = []
        while True:
            pos_peek = _skip_ws_comments(data, pos)
            if pos_peek >= len(data):
                raise _EOF("Unterminated PDF array")
            if data[pos_peek] == 93:  # ']'
                return arr, pos_peek + 1
            val, pos = _parse_value(data, pos)
            arr.append(val)
    val = _parse_number_or_keyword(tok)
    if isinstance(val, int) and val >= 0:
        # Look ahead for indirect reference: ``<int> <int> R``
        t2, p2 = _read_raw_token(data, pos)
        if isinstance(t2, bytes) and t2.isdigit():
            t3, p3 = _read_raw_token(data, p2)
            if t3 == b"R":
                return PdfRef(val, int(t2)), p3
    return val, pos


# --------------------------------------------------------------------------- #
# PDF serializer
# --------------------------------------------------------------------------- #

def _format_float(val):
    if val == int(val):
        return str(int(val)).encode("ascii")
    s = ("%.6f" % val).rstrip("0").rstrip(".")
    if s == "-0":
        s = "0"
    return s.encode("ascii")


def _encode_pdf_name(name):
    out = bytearray(b"/")
    for b in str(name).encode("utf-8"):
        if 33 <= b <= 126 and b not in _DELIM and b != 35:
            out.append(b)
        else:
            out.extend(b"#%02X" % b)
    return bytes(out)


def _escape_literal_bytes(raw):
    out = bytearray()
    for b in raw:
        if b == 92:       # '\'
            out.extend(b"\\\\")
        elif b == 40:     # '('
            out.extend(b"\\(")
        elif b == 41:     # ')'
            out.extend(b"\\)")
        elif b == 13:     # '\r'
            out.extend(b"\\r")
        elif b == 10:     # '\n'
            out.extend(b"\\n")
        else:
            out.append(b)
    return bytes(out)


def _serialize(val):
    if val is None:
        return b"null"
    if isinstance(val, bool):
        return b"true" if val else b"false"
    if isinstance(val, int):
        return str(val).encode("ascii")
    if isinstance(val, float):
        return _format_float(val)
    if isinstance(val, PdfName):
        return _encode_pdf_name(val)
    if isinstance(val, PdfRef):
        return ("%d %d R" % (val.obj_num, val.gen_num)).encode("ascii")
    if isinstance(val, PdfString):
        if val.is_hex:
            return b"<" + val.raw.hex().upper().encode("ascii") + b">"
        return b"(" + _escape_literal_bytes(val.raw) + b")"
    if isinstance(val, PdfStream):
        d = PdfDict(val.dict)
        d["Length"] = len(val.data)
        return _serialize(d) + b"\nstream\n" + val.data + b"\nendstream"
    if isinstance(val, dict):
        parts = []
        for k, v in val.items():
            parts.append(_encode_pdf_name(k))
            parts.append(_serialize(v))
        return b"<< " + b" ".join(parts) + b" >>"
    if isinstance(val, (list, tuple)):
        return b"[" + b" ".join(_serialize(x) for x in val) + b"]"
    if isinstance(val, bytes):
        return val
    raise TypeError("Cannot serialize PDF value of type %s" % type(val).__name__)


# --------------------------------------------------------------------------- #
# Stream decompression & PNG predictor decoding
# --------------------------------------------------------------------------- #

def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _apply_png_predictor(raw, columns, colors=1, bpc=8):
    if bpc != 8:
        raise RuntimeError(
            "Unsupported PNG predictor BitsPerComponent=%d in PDF stream" % bpc
        )
    bpp = colors
    row_bytes = columns * bpp
    out = bytearray()
    prev = bytearray(row_bytes)
    pos = 0
    total = len(raw)
    while pos < total:
        filt = raw[pos]
        pos += 1
        row = bytearray(raw[pos:pos + row_bytes])
        if len(row) < row_bytes:
            row.extend(b"\x00" * (row_bytes - len(row)))
        pos += row_bytes
        if filt == 0:  # None
            pass
        elif filt == 1:  # Sub
            for i in range(bpp, row_bytes):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:  # Up
            for i in range(row_bytes):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:  # Average
            for i in range(row_bytes):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:  # Paeth
            for i in range(row_bytes):
                left = row[i - bpp] if i >= bpp else 0
                up_left = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(left, prev[i], up_left)) & 0xFF
        else:
            raise RuntimeError("Unsupported PNG predictor filter byte: %d" % filt)
        out.extend(row)
        prev = row
    return bytes(out)


def _decompress_stream(stream, doc=None):
    filt = stream.dict.get("Filter")
    parms = stream.dict.get("DecodeParms")
    if doc is not None:
        filt = doc.resolve(filt)
        parms = doc.resolve(parms)
    if filt is None:
        return stream.data
    filters = filt if isinstance(filt, list) else [filt]
    parms_list = (parms if isinstance(parms, list)
                  else [parms] * len(filters))
    data = stream.data
    for f, p in zip(filters, parms_list):
        if doc is not None:
            f = doc.resolve(f)
            p = doc.resolve(p)
        fname = str(f) if f is not None else ""
        if fname in ("FlateDecode", "Fl"):
            data = zlib.decompress(data)
            if isinstance(p, dict):
                predictor = int(p.get("Predictor", 1))
                if 10 <= predictor <= 15:
                    cols = int(p.get("Columns", 1))
                    colors = int(p.get("Colors", 1))
                    bpc = int(p.get("BitsPerComponent", 8))
                    data = _apply_png_predictor(data, cols, colors, bpc)
                elif predictor not in (1,):
                    raise RuntimeError(
                        "Unsupported FlateDecode Predictor=%d in PDF stream"
                        % predictor
                    )
        else:
            raise RuntimeError(
                "Unsupported PDF stream filter %r in post-processor" % (fname,)
            )
    return data


# --------------------------------------------------------------------------- #
# PDF Document loader & incremental updater
# --------------------------------------------------------------------------- #

def _find_startxref(data):
    idx = data.rfind(b"startxref")
    if idx == -1:
        raise RuntimeError("Invalid PDF: missing 'startxref' marker.")
    tok, _ = _read_raw_token(data, idx + len(b"startxref"))
    try:
        return int(tok)
    except (TypeError, ValueError):
        raise RuntimeError("Invalid PDF: could not parse startxref offset.")


def _be_int(raw):
    val = 0
    for b in raw:
        val = (val << 8) | b
    return val


class PdfDocument:
    """Minimal PDF reader/incremental writer supporting xref tables & streams."""

    def __init__(self, data):
        self.data = bytes(data)
        self.xref = {}       # obj_num -> (kind, field1, field2)
        self.trailer = PdfDict()
        self.prev_startxref = _find_startxref(self.data)
        self.uses_xref_stream = False
        self.size = 0
        self._obj_cache = {}
        self._objstm_cache = {}
        self._modified = {}
        self._parse_xref_chain(self.prev_startxref)
        if "Encrypt" in self.trailer and self.trailer["Encrypt"] is not None:
            raise RuntimeError(
                "Cannot post-process an encrypted PDF (/Encrypt present in "
                "trailer). Export without password/owner_password first."
            )
        if "Root" not in self.trailer:
            raise RuntimeError("Invalid PDF: trailer missing /Root catalog.")
        self._next_obj_num = max(
            self.size,
            (max(self.xref.keys()) + 1) if self.xref else 1,
        )

    def _parse_xref_chain(self, offset):
        visited = set()
        first = True
        cur = offset
        while cur is not None and cur not in visited:
            visited.add(cur)
            pos = _skip_ws_comments(self.data, cur)
            if self.data[pos:pos + 4] == b"xref":
                trailer = self._parse_classic_xref(pos + 4)
            else:
                if first:
                    self.uses_xref_stream = True
                trailer = self._parse_xref_stream(pos)
            if first:
                self.trailer = PdfDict(trailer)
                self.size = int(trailer.get("Size", 0))
                first = False
            else:
                # Only fill in missing trailer keys from older trailers
                for k in ("Root", "Info", "ID", "Encrypt"):
                    if k not in self.trailer and k in trailer:
                        self.trailer[k] = trailer[k]
                self.size = max(self.size, int(trailer.get("Size", 0)))
            prev = trailer.get("Prev")
            cur = int(prev) if prev is not None else None

    def _parse_classic_xref(self, pos):
        data = self.data
        while True:
            pos_s = _skip_ws_comments(data, pos)
            if data[pos_s:pos_s + 7] == b"trailer":
                val, _ = _parse_value(data, pos_s + 7)
                if not isinstance(val, dict):
                    raise RuntimeError("Invalid PDF: trailer is not a dictionary.")
                return val
            start_tok, pos = _read_raw_token(data, pos_s)
            cnt_tok, pos = _read_raw_token(data, pos)
            if start_tok is None or cnt_tok is None:
                raise RuntimeError("Invalid PDF: truncated xref table.")
            start_num = int(start_tok)
            count = int(cnt_tok)
            for i in range(count):
                off_tok, pos = _read_raw_token(data, pos)
                gen_tok, pos = _read_raw_token(data, pos)
                flag_tok, pos = _read_raw_token(data, pos)
                obj_num = start_num + i
                if obj_num in self.xref:
                    continue  # newer xref entry takes precedence
                if flag_tok == b"n":
                    self.xref[obj_num] = (1, int(off_tok), int(gen_tok))
                else:
                    self.xref[obj_num] = (0, int(off_tok), int(gen_tok))

    def _parse_xref_stream(self, offset):
        obj_num, _gen, stream = self._parse_indirect_at(offset)
        if not isinstance(stream, PdfStream) or str(stream.dict.get("Type")) != "XRef":
            raise RuntimeError(
                "Invalid PDF: startxref offset %d does not point to an xref "
                "table or /Type /XRef stream." % offset
            )
        w = [int(x) for x in stream.dict["W"]]
        if len(w) != 3:
            raise RuntimeError("Invalid PDF XRef stream /W: %r" % (w,))
        size = int(stream.dict.get("Size", 0))
        index = stream.dict.get("Index")
        if index is None:
            pairs = [(0, size)]
        else:
            idx_vals = [int(x) for x in index]
            pairs = [(idx_vals[i], idx_vals[i + 1])
                     for i in range(0, len(idx_vals), 2)]
        raw = _decompress_stream(stream, doc=self)
        w0, w1, w2 = w
        entry_len = w0 + w1 + w2
        pos = 0
        for start_num, count in pairs:
            for i in range(count):
                if pos + entry_len > len(raw):
                    break
                f0 = _be_int(raw[pos:pos + w0]) if w0 else 1
                f1 = _be_int(raw[pos + w0:pos + w0 + w1]) if w1 else 0
                f2 = _be_int(raw[pos + w0 + w1:pos + entry_len]) if w2 else 0
                pos += entry_len
                n = start_num + i
                if n not in self.xref:
                    self.xref[n] = (f0, f1, f2)
        return stream.dict

    def _parse_indirect_at(self, offset):
        data = self.data
        num_tok, pos = _read_raw_token(data, offset)
        gen_tok, pos = _read_raw_token(data, pos)
        kw_tok, pos = _read_raw_token(data, pos)
        if kw_tok != b"obj":
            raise RuntimeError(
                "Invalid PDF: expected 'obj' at offset %d, got %r" % (offset, kw_tok)
            )
        obj_num = int(num_tok)
        gen_num = int(gen_tok)
        val, pos = _parse_value(data, pos)
        nxt_tok, nxt_pos = _read_raw_token(data, pos)
        if nxt_tok == b"stream":
            # Skip single EOL after 'stream' (CRLF, LF, or CR)
            if nxt_pos < len(data) and data[nxt_pos:nxt_pos + 2] == b"\r\n":
                s_start = nxt_pos + 2
            elif nxt_pos < len(data) and data[nxt_pos] in (10, 13):
                s_start = nxt_pos + 1
            else:
                s_start = nxt_pos
            length = None
            if isinstance(val, dict) and "Length" in val:
                lv = val["Length"]
                if isinstance(lv, int):
                    length = lv
                elif isinstance(lv, PdfRef):
                    try:
                        resolved_len = self.get_object(lv.obj_num)
                        if isinstance(resolved_len, int):
                            length = resolved_len
                    except Exception:
                        length = None
            if length is not None and s_start + length <= len(data):
                stream_data = data[s_start:s_start + length]
            else:
                end_idx = data.find(b"endstream", s_start)
                if end_idx == -1:
                    raise RuntimeError("Invalid PDF: missing 'endstream'.")
                stream_data = data[s_start:end_idx]
                if stream_data.endswith(b"\r\n"):
                    stream_data = stream_data[:-2]
                elif stream_data.endswith((b"\n", b"\r")):
                    stream_data = stream_data[:-1]
            val = PdfStream(val, stream_data)
        return obj_num, gen_num, val

    def _load_objstm(self, stm_num):
        if stm_num in self._objstm_cache:
            return self._objstm_cache[stm_num]
        stm_obj = self.get_object(stm_num)
        if not isinstance(stm_obj, PdfStream):
            raise RuntimeError("Object %d is not a valid ObjStm stream." % stm_num)
        n_objs = int(stm_obj.dict["N"])
        first_off = int(stm_obj.dict["First"])
        raw = _decompress_stream(stm_obj, doc=self)
        pos = 0
        entries = []
        for _ in range(n_objs):
            on_tok, pos = _read_raw_token(raw, pos)
            off_tok, pos = _read_raw_token(raw, pos)
            entries.append((int(on_tok), first_off + int(off_tok)))
        objs = {}
        for on, off in entries:
            val, _ = _parse_value(raw, off)
            objs[on] = val
        self._objstm_cache[stm_num] = objs
        return objs

    def get_object(self, obj_num):
        if obj_num in self._modified:
            return self._modified[obj_num]
        if obj_num in self._obj_cache:
            return self._obj_cache[obj_num]
        entry = self.xref.get(obj_num)
        if entry is None or entry[0] == 0:
            return None
        kind, f1, f2 = entry
        if kind == 1:
            _n, _g, val = self._parse_indirect_at(f1)
            self._obj_cache[obj_num] = val
            return val
        if kind == 2:
            stm_objs = self._load_objstm(f1)
            val = stm_objs.get(obj_num)
            self._obj_cache[obj_num] = val
            return val
        raise RuntimeError("Unsupported xref entry type %d for object %d" % (kind, obj_num))

    def resolve(self, val):
        seen = set()
        while isinstance(val, PdfRef):
            if val.obj_num in seen:
                raise RuntimeError("Circular PDF object reference: %d" % val.obj_num)
            seen.add(val.obj_num)
            val = self.get_object(val.obj_num)
        return val

    def resolve_with_ref(self, val):
        """Return ``(obj_num_or_None, resolved_value)``."""
        obj_num = None
        seen = set()
        while isinstance(val, PdfRef):
            if val.obj_num in seen:
                raise RuntimeError("Circular PDF object reference: %d" % val.obj_num)
            seen.add(val.obj_num)
            obj_num = val.obj_num
            val = self.get_object(obj_num)
        return obj_num, val

    def set_object(self, obj_num, val):
        self._modified[int(obj_num)] = val

    def alloc_object(self, val):
        num = self._next_obj_num
        self._next_obj_num += 1
        self._modified[num] = val
        return PdfRef(num, 0)

    def _gen_for(self, obj_num):
        entry = self.xref.get(obj_num)
        if entry is not None and entry[0] == 1:
            return entry[2]
        return 0

    def write_incremental(self):
        if not self._modified:
            return self.data

        buf = bytearray(self.data)
        if buf and buf[-1] not in (10, 13):
            buf.append(10)

        offsets = {}
        gens = {}
        for obj_num in sorted(self._modified.keys()):
            offsets[obj_num] = len(buf)
            gen = self._gen_for(obj_num)
            gens[obj_num] = gen
            body = _serialize(self._modified[obj_num])
            buf.extend(("%d %d obj\n" % (obj_num, gen)).encode("ascii"))
            buf.extend(body)
            buf.extend(b"\nendobj\n")

        new_size = max(self.size, self._next_obj_num, max(offsets.keys()) + 1)

        if not self.uses_xref_stream:
            xref_offset = len(buf)
            buf.extend(b"xref\n")
            for start, nums in _group_consecutive(sorted(offsets.keys())):
                buf.extend(("%d %d\n" % (start, len(nums))).encode("ascii"))
                for n in nums:
                    buf.extend(("%010d %05d n \n" % (offsets[n], gens[n])).encode("ascii"))
            trailer = PdfDict({
                "Size": new_size,
                "Root": self.trailer["Root"],
                "Prev": self.prev_startxref,
            })
            for k in ("Info", "ID"):
                if k in self.trailer:
                    trailer[k] = self.trailer[k]
            buf.extend(b"trailer\n")
            buf.extend(_serialize(trailer))
            buf.extend(("\nstartxref\n%d\n%%%%EOF\n" % xref_offset).encode("ascii"))
        else:
            xref_obj_num = new_size
            new_size += 1
            xref_offset = len(buf)
            offsets[xref_obj_num] = xref_offset
            gens[xref_obj_num] = 0
            all_nums = sorted(offsets.keys())
            max_off = max(offsets.values())
            w_off = max(4, (max_off.bit_length() + 7) // 8)
            index_arr = []
            raw_entries = bytearray()
            for start, nums in _group_consecutive(all_nums):
                index_arr.extend([start, len(nums)])
                for n in nums:
                    raw_entries.append(1)
                    raw_entries.extend(offsets[n].to_bytes(w_off, "big"))
                    raw_entries.extend(gens[n].to_bytes(2, "big"))
            compressed = zlib.compress(bytes(raw_entries), 9)
            xref_dict = PdfDict({
                "Type": PdfName("XRef"),
                "Size": new_size,
                "Root": self.trailer["Root"],
                "Prev": self.prev_startxref,
                "W": [1, w_off, 2],
                "Index": index_arr,
                "Filter": PdfName("FlateDecode"),
                "Length": len(compressed),
            })
            for k in ("Info", "ID"):
                if k in self.trailer:
                    xref_dict[k] = self.trailer[k]
            stm = PdfStream(xref_dict, compressed)
            buf.extend(("%d 0 obj\n" % xref_obj_num).encode("ascii"))
            buf.extend(_serialize(stm))
            buf.extend(("\nendobj\nstartxref\n%d\n%%%%EOF\n" % xref_offset).encode("ascii"))

        return bytes(buf)


def _group_consecutive(sorted_nums):
    if not sorted_nums:
        return []
    groups = []
    start = prev = sorted_nums[0]
    cur = [start]
    for n in sorted_nums[1:]:
        if n == prev + 1:
            cur.append(n)
        else:
            groups.append((start, cur))
            start = n
            cur = [n]
        prev = n
    groups.append((start, cur))
    return groups
