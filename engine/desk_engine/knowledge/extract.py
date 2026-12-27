"""Text extraction for the knowledge base. Files are parsed, never executed: PDF (text layer),
Word (.docx), Excel/CSV, plain text and Markdown, HTML, e-mail (.eml) and JSON."""

from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Any

from ..errors import Invalid
from ..files.limits import check_office_zip

MAX_PAGES = 3000
OCR_BUDGET_SECONDS = 15 * 60   # OCR of one scanned PDF stops after this long; pages past it are left empty
MAX_CHARS = 5_000_000

MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".eml": "message/rfc822",
    ".json": "application/json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


@dataclass
class Section:
    text: str
    page: int | None = None
    heading: str | None = None
    # A table is one row per line; its first header_lines lines are the column names, repeated in every chunk.
    table: bool = False
    header_lines: int = 0


def extension(filename: str) -> str:
    m = re.search(r"(\.[A-Za-z0-9]+)$", filename.lower())
    return m.group(1) if m else ""


def mime_for(filename: str) -> str:
    ext = extension(filename)
    if ext not in MIME:
        raise Invalid("Supported documents: PDF, Word (.docx), Excel (.xlsx), CSV, text, Markdown, HTML, e-mail "
                      "(.eml), JSON, and images (PNG, JPEG, TIFF). Save older formats "
                      "(.doc, .xls) in the newer format first.",
                      code="unsupported_document")
    return MIME[ext]


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _clean(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r", "")
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract(data: bytes, filename: str) -> list[Section]:
    ext = extension(filename)
    mime_for(filename)
    if ext in IMAGES:
        from . import ocr

        ocr.vision_image(data)  # validates raster format and pixel ceiling before indexing
        if ocr.available():
            try:
                text = ocr.image_text(data)
            except Exception as exc:
                raise Invalid("This image could not be read.", code="unreadable_document") from exc
            if text.strip():
                return [Section(_clean(text), page=1, heading="OCR")]
        return [Section("", page=1, heading="Image")]
    if ext == ".pdf":
        sections = _pdf(data)
    elif ext == ".docx":
        sections = _docx(data)
    elif ext in (".xlsx", ".xlsm"):
        sections = _xlsx(data)
    elif ext == ".csv":
        sections = _csv(data)
    elif ext in (".html", ".htm"):
        from ..connectors.google import html_to_text

        sections = [Section(html_to_text(_decode(data)))]
    elif ext == ".eml":
        sections = _eml(data)
    elif ext == ".json":
        try:
            sections = [Section(json.dumps(json.loads(_decode(data)), indent=1, ensure_ascii=False))]
        except json.JSONDecodeError as exc:
            raise Invalid("The JSON file is not valid.", code="unreadable_document") from exc
    else:
        sections = _markdown(_decode(data))
    out = [replace(s, text=_clean(s.text)) for s in sections]
    out = [s for s in out if s.text or s.heading == "Image"]
    total = sum(len(s.text) for s in out)
    if total > MAX_CHARS:
        raise Invalid("The document has more than 5 million characters of text. Split it into smaller files.",
                      code="document_too_large")
    return out


def _pdf(data: bytes) -> list[Section]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise Invalid("The PDF is password-protected. Remove the password and upload it again.",
                              code="encrypted_document") from exc
        if len(reader.pages) > MAX_PAGES:
            raise Invalid(f"The PDF has more than {MAX_PAGES} pages.", code="document_too_large")
        sections = []
        for i, page in enumerate(reader.pages, start=1):
            try:
                sections.extend(_pdf_page_sections(page, i))
            except Exception:  # one damaged page should not lose the rest
                sections.append(Section("", page=i))
    except PdfReadError as exc:
        raise Invalid("This file could not be read as a PDF.", code="unreadable_document") from exc
    if sections and not any(s.text.strip() for s in sections):
        from . import ocr

        page_imgs = ocr.pdf_page_images(data)
        if ocr.available():
            import time

            ocr_sections = []
            deadline = time.monotonic() + OCR_BUDGET_SECONDS
            for i, images in enumerate(page_imgs, start=1):
                if time.monotonic() > deadline:
                    ocr_sections.append(Section("", page=i, heading="OCR"))
                    continue
                text = "\n".join(ocr.image_text(img) for img in images[:4])
                ocr_sections.append(Section(text, page=i, heading="OCR"))
            if any(s.text.strip() for s in ocr_sections):
                return ocr_sections
        if any(imgs for imgs in page_imgs):
            return [Section("", page=i, heading="Image") for i in range(1, len(sections) + 1)]
        if not ocr.available():
            raise Invalid("This PDF has no text layer (it is probably a scan) and OCR is not installed here. Install "
                          "Tesseract, or upload a searchable PDF.", code="needs_ocr")
        raise Invalid("This PDF has no text layer and OCR found no text in it.", code="needs_ocr")
    return sections


def _pdf_line_reading_order(text: str) -> str:
    """Restore lines that pypdf extracted in visual RTL order, leaving logical text alone."""
    if text.isascii():
        return text
    has_presentation_forms = any(0xFB50 <= ord(char) <= 0xFEFF for char in text)
    if has_presentation_forms:
        # wkhtmltopdf exposes shaped Arabic glyphs in its text layer. Normalize them before indexing.
        text = unicodedata.normalize("NFKC", text)
    elif not _pdf_has_reversed_arabic_article(text):
        # LibreOffice already exposes Arabic in reading order; do not reverse every RTL line.
        return text

    words = text.split()
    return " ".join(_pdf_reverse_rtl_runs(word) for word in reversed(words))


def _pdf_has_reversed_arabic_article(text: str) -> bool:
    """Recognize base-letter visual order when reversed Arabic words end in the article ``لا``."""
    arabic_words = re.findall(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]+", text)
    reversed_articles = sum(len(word) > 4 and word.endswith("لا") for word in arabic_words)
    logical_articles = sum(word.startswith("ال") for word in arabic_words)
    return reversed_articles > logical_articles


def _pdf_reverse_rtl_runs(text: str) -> str:
    """Reverse Arabic runs in one token while preserving Latin, digits and punctuation."""
    result = io.StringIO()
    run: list[str] = []

    def flush() -> None:
        if run:
            marks: list[str] = []
            for char in reversed(run):
                if unicodedata.category(char).startswith("M") or unicodedata.bidirectional(char) in ("NSM", "BN"):
                    marks.append(char)
                    continue
                result.write(char)
                for mark in reversed(marks):
                    result.write(mark)
                marks.clear()
            for mark in reversed(marks):
                result.write(mark)
            run.clear()

    for char in text:
        bidi = unicodedata.bidirectional(char)
        is_mark = unicodedata.category(char).startswith("M") or bidi in ("NSM", "BN")
        if bidi in ("R", "AL") or (is_mark and run):
            run.append(char)
        else:
            flush()
            result.write(char)
    flush()
    return result.getvalue()


def _docx(data: bytes) -> list[Section]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    check_office_zip(data, what="document")
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise Invalid("This file could not be read as a Word document.", code="unreadable_document") from exc
    sections: list[Section] = []
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if buf:
            sections.append(Section("\n".join(buf), heading=heading))
            buf.clear()

    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            style = (para.style.name if para.style is not None else "") or ""
            text = para.text.strip()
            if not text:
                continue
            if style.lower().startswith(("heading", "title")):
                flush()
                heading = text[:200]
            else:
                buf.append(text)
        elif tag == "tbl":
            # A table is its own section, so its rows are never cut into the prose around them.
            flush()
            rows = []
            for row in Table(child, doc).rows:
                cells = []
                for cell in row.cells:
                    t = cell.text.strip().replace("\n", " ")
                    if not cells or cells[-1] != t:  # merged cells repeat their text
                        cells.append(t)
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                sections.append(Section("\n".join(rows), heading=heading, table=True, header_lines=1))
    flush()
    return sections


def _xlsx(data: bytes) -> list[Section]:
    from openpyxl import load_workbook

    check_office_zip(data, what="workbook")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise Invalid("This file could not be read as an Excel workbook.", code="unreadable_document") from exc
    sections = []
    for ws in wb.worksheets:
        lines = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= 20000:
                break
            # a line break inside a cell would split the row across two lines, so it becomes a space
            cells = ["" if v is None else str(v).replace("\n", " ") for v in row]
            while cells and cells[-1] == "":
                cells.pop()
            if any(cells):
                lines.append(" | ".join(cells))
        if lines:
            sections.append(Section("\n".join(lines), heading=f"Sheet: {ws.title}", table=True, header_lines=1))
    wb.close()
    return sections


def _csv(data: bytes) -> list[Section]:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    # doublequote: a quote written twice inside a field is one quote, whatever the sample held (data/importer.py)
    lines = [" | ".join(cell.replace("\n", " ") for cell in r)
             for i, r in enumerate(csv.reader(io.StringIO(text), dialect, doublequote=True)) if i < 50000 and any(r)]
    return [Section("\n".join(lines), table=True, header_lines=1)]


def _eml(data: bytes) -> list[Section]:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    head = "\n".join(f"{k}: {msg.get(k)}" for k in ("From", "To", "Date", "Subject") if msg.get(k))
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        content = body.get_content()
        if body.get_content_type() == "text/html":
            from ..connectors.google import html_to_text

            content = html_to_text(content)
        text = content
    attachments = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    if attachments:
        text += "\n\nAttachments (not indexed): " + ", ".join(attachments)
    return [Section(f"{head}\n\n{text}", heading=str(msg.get("Subject") or "")[:200] or None)]


def _markdown(text: str) -> list[Section]:
    sections: list[Section] = []
    heading: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^#{1,6}\s+(.+)$", line)
        if m:
            if buf:
                sections.append(Section("\n".join(buf), heading=heading))
                buf = []
            heading = m.group(1).strip()[:200]
        else:
            buf.append(line)
    if buf:
        sections.append(Section("\n".join(buf), heading=heading))
    return sections


# -- tables inside a text PDF ------------------------------------------------------------------------------------------
# A PDF has no table in it, only pieces of text at places on a page. A table is read back from the places: rows are
# the pieces that share a height, and columns are the stretches across the page that pieces of different rows share.
# A figure under the wrong heading is worse than no table, so whenever the places do not settle it the page is left
# as the plain text it was before.
_EM = {**{chr(c): 0.667 if chr(c).isupper() else 0.5 for c in range(32, 127)},      # of the type's size
       **dict.fromkeys("0123456789", 0.556), **dict.fromkeys(" .,:;'|!ijlI/\\", 0.278), **dict.fromkeys("-()[]ftr\"", 0.333),
       **dict.fromkeys("mwMW%@", 0.86)}
_PDF_CELL_GAP = 0.8          # of the type's size: pieces of one row closer than this are one cell
_PDF_LONG_CELL = 60          # letters: a page set in two columns of prose has cells longer than this, a table has few
_PDF_SHOWN = frozenset((b"Tj", b"TJ", b"'", b'"'))


def _pdf_width(text: str, size: float, widths: dict[str, float] = _EM) -> float:
    """How wide a piece of text is in points: from the font's own widths where it gives them for these letters,
    otherwise from what letters of that kind usually take."""
    return size * sum([widths.get(ch, 0.5) for ch in text])


def _pdf_font_widths(font: Any) -> dict[str, float]:
    """What each letter takes in this font, as a part of the type's size: the font's own widths for the letters it
    states them for (a simple font, and only its plain letters: the rest may be numbered in the font's own way),
    and the usual ones for the others."""
    try:
        first, widths = int(font.get("/FirstChar")), [float(w) for w in font.get("/Widths").get_object()]
    except Exception:                                   # a font that states none, or states them badly
        return _EM
    return {**_EM, **{chr(first + k): w / 1000.0 for k, w in enumerate(widths) if 32 <= first + k < 127 and w > 0}}


_PDF_SPLIT_WORK = 20_000     # steps: cutting one line into its pieces may take no more, however the line is written
_PDF_PAGE_WORK = 200_000     # steps: and all the lines of one page together no more than this


def _pdf_split(line: str, counts: list[int]) -> list[tuple[str, bool]] | None:
    """A line of text cut back into the pieces it was drawn as, given how many letters each piece has: each piece
    with whether a space stands between it and the one before. Between two pieces there may be one space that the
    reader of the page put in, and that is all that may be there: if the line cannot be cut so, or can be cut in two
    ways that give different pieces, the answer is None.

    The work is bounded: every piece is looked at once for each number of spaces still to place, and a line that
    would take more than ``_PDF_SPLIT_WORK`` steps is not cut at all. A page of nothing but spaces costs nothing."""
    spare = len(line) - sum(counts)
    if spare < 0 or spare > len(counts) - 1:
        return None
    if len(counts) == 1:
        return [(line.strip(), False)]
    if len(counts) * (spare + 1) > _PDF_SPLIT_WORK:
        return None
    before = [0]
    for n in counts:
        before.append(before[-1] + n)

    def end(k: int, left: int) -> int:                  # where piece k ends, with `left` spaces still to place after it
        return before[k + 1] + spare - left

    # can[k]: with how many spaces still to place the line can be finished from piece k on
    can: list[set[int]] = [set() for _ in counts]
    can[-1] = {0}
    for k in range(len(counts) - 2, -1, -1):
        for left in range(spare + 1):
            if left in can[k + 1] or (left and left - 1 in can[k + 1] and line[end(k, left)] == " "):
                can[k].add(left)
    if spare not in can[0]:
        return None

    def cut(space_first: bool) -> list[tuple[str, bool]]:
        """One way to cut the line: where a space may be placed or not, place it as early or as late as can be."""
        out: list[tuple[str, bool]] = []
        left, gap = spare, False
        for k, n in enumerate(counts):
            at = before[k] + spare - left
            piece = line[at:at + n]
            out.append((piece.strip(), k > 0 and (gap or piece[:1].isspace() or line[at - 1:at].isspace())))
            if k < len(counts) - 1:
                may = bool(left) and left - 1 in can[k + 1] and line[end(k, left)] == " "
                gap = may and (space_first or left not in can[k + 1])
                left -= gap
        return out

    early = cut(True)
    return early if early == cut(False) else None


def _pdf_page_sections(page: Any, page_num: int) -> list[Section]:
    """A page's text, with any table on it as a table section of its own (one row to a line, its first line the
    headings). A page with no table, or one whose table cannot be read with certainty, is its plain text.

    The reader of the page gives a line's text whole, and the place of each piece as it is drawn. The two are put
    together piece by piece; where they do not fit, nothing is known of where the text stood and the page is plain."""
    drawn: list[tuple[float, float, float, int]] = []                  # height, left, size, bytes: one for each piece
    pieces: list[tuple[float, float, float, float, str, bool]] = []     # height, left, right, size, text, a space before
    fonts: dict[int, tuple[int, dict[str, float]]] = {}                 # letters to a code, and the widths
    sure = True
    size_now = 0.0
    after_space = False                                 # some fonts draw the space between words as a piece
    work = 0                                            # steps spent cutting this page's lines into their pieces

    def before(op: bytes, args: list[Any], cm: list[float], tm: list[float]) -> None:
        nonlocal sure, size_now
        if op not in _PDF_SHOWN:
            if op == b"Tf" and sure:
                try:
                    size_now = float(args[1])
                except (TypeError, ValueError, IndexError):
                    sure = False
            return
        if not sure:
            return
        try:
            raw = 0
            for part in (args[0] if op == b"TJ" else args[-1:]):
                if isinstance(part, bytes):
                    raw += len(part)
                elif isinstance(part, str):
                    raw += len(getattr(part, "original_bytes", None) or part.encode("latin-1", "replace"))
            if not raw:
                return
            a, b, c, d, e, f = cm
            tx, ty = tm[4], tm[5]
            if abs(tm[1]) > 1e-3 or abs(tm[2]) > 1e-3 or abs(b) > 1e-3 or abs(c) > 1e-3:
                sure = False                            # text that is turned: its places are not left to right
                return
            size = size_now * abs(tm[0] * a)
            if not 2.0 <= size <= 72.0:
                sure = False                            # a size nothing is printed in: the places cannot be trusted
                return
            drawn.append((float(tx * b + ty * d + f), float(tx * a + ty * c + e), float(size), raw))
        except (TypeError, ValueError, IndexError):
            sure = False

    def on_text(text: str, cm: list[float], tm: list[float], font: Any, font_size: float) -> None:
        nonlocal sure, after_space, work
        line = text.strip("\n")
        if not sure or not line:
            return
        if "\n" in line or len(line) > 4000:
            sure = False
            return
        if id(font) not in fonts:
            try:
                fonts[id(font)] = (2 if font.get("/Subtype") == "/Type0" else 1, _pdf_font_widths(font))
            except Exception:                           # no font to ask
                fonts[id(font)] = (1, _EM)
        wide, widths = fonts[id(font)]
        # The common case: this text is one piece, whole, with at most the one space the page's reader put before it.
        whole = line[1:] if line[0] == " " else line
        if drawn and drawn[0][3] // wide == len(whole) and whole and not whole[0].isspace() and not whole[-1].isspace() \
                and "  " not in whole and "\t" not in whole:
            y, x, size, _ = drawn.pop(0)
            pieces.append((y, x, x + _pdf_width(whole, size, widths), size, whole, after_space or whole is not line))
            after_space = False
            return
        counts = [d[3] // wide for d in drawn]
        if not line.strip():
            # spaces alone: drawn as pieces of their own if the pieces not yet used come to just this many letters,
            # and otherwise put in by the reader of the page. Either way the next piece has a space before it.
            total = 0
            for m, n in enumerate(counts, start=1):
                total += n
                if total >= len(line):
                    if total == len(line):
                        del drawn[:m]
                    break
            after_space = True
            return
        # The pieces of this text are the first ones not yet used. The reader of the page may have put one space
        # before the text, which belongs to no piece.
        cut = None
        for written in (line, line[1:]) if line[:1] == " " else (line,):
            total = 0
            for m, n in enumerate(counts, start=1):
                total += n
                if total > len(written):
                    break
                if total + m - 1 >= len(written):
                    work += m * (len(written) - total + 1)
                    if work > _PDF_PAGE_WORK:
                        sure = False                    # a page written to keep the reader busy: plain text
                        return
                    cut = _pdf_split(written, counts[:m])
                    if cut is not None:
                        break
            if cut is not None:
                after_space = after_space or written is not line
                break
        used = drawn[:len(cut)] if cut is not None else []
        if cut is None or max(d[0] for d in used) - min(d[0] for d in used) > 0.5 * used[0][2]:
            sure = False                                # the text does not fit its pieces, or they are not one line
            return
        for (y, x, size, _), (cell, spaced) in zip(used, cut, strict=True):
            spaced, after_space = spaced or after_space, not cell
            for part in re.split(r"([ \t]{2,})", cell) if "  " in cell or "\t" in cell else (cell,):
                across = _pdf_width(part, size, widths)
                if part.strip():
                    pieces.append((y, x, x + across, size, part.replace("\t", " "), spaced))
                    spaced = True
                x += across
        del drawn[:len(cut)]

    text = page.extract_text(visitor_operand_before=before, visitor_text=on_text) or ""
    plain = "\n".join(_pdf_line_reading_order(line) for line in text.split("\n"))
    whole = [Section(plain, page=page_num)]
    if not sure or len(pieces) < 6:
        return whole

    # rows: the pieces of one height, left to right, with those that touch joined into one cell
    pieces.sort(key=lambda p: (-p[0], p[1]))
    rows: list[list[list[Any]]] = []                                    # each cell: left, right, size, text
    height = None
    for y, left, right, size, text, spaced in pieces:
        if height is None or height - y > max(2.0, 0.3 * size):
            rows.append([])
            height = y
        rows[-1].append([left, right, size, text, spaced])
    for row in rows:
        row.sort(key=lambda cell: cell[0])
        cells: list[list[Any]] = []
        for cell in row:
            if cells and cell[0] - cells[-1][1] <= _PDF_CELL_GAP * cell[2]:
                cells[-1][1] = max(cells[-1][1], cell[1])
                cells[-1][3] += (" " if cell[4] else "") + cell[3]
            else:
                cells.append(cell)
        row[:] = cells

    out: list[Section] = []
    prose: list[str] = []
    found = False
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and len(rows[j]) >= 2:
            j += 1
        table = _pdf_table(rows[i:j]) if j - i >= 3 else None
        if table is None:
            prose.extend(_pdf_line_reading_order(" ".join(cell[3] for cell in row)) for row in rows[i:max(j, i + 1)])
            i = max(j, i + 1)
            continue
        found = True
        heading = prose.pop() if prose and len(prose[-1]) <= 120 and not prose[-1].endswith(".") else None
        if prose:
            out.append(Section("\n".join(prose), page=page_num))
            prose = []
        out.append(Section("\n".join(table), page=page_num, heading=heading, table=True, header_lines=1))
        i = j
    if not found:
        return whole
    if prose:
        out.append(Section("\n".join(prose), page=page_num))
    return out


def _pdf_table(rows: list[list[list[Any]]]) -> list[str] | None:
    """The rows of a table, each as its cells with " | " between them, or None when the places do not settle which
    column every cell is in.

    A column is a stretch across the page that cells of several rows share, whichever side they are lined up on: a
    name set to the left and an amount set to the right of the same column still overlap. A cell that shares its
    stretch with no other row is put with the column beside it only when that column has no cell of its row and is
    close; a heading may stand alone over a column that is empty in every row; anything else is no table."""
    cells = [(cell[0], cell[1], n, cell) for n, row in enumerate(rows) for cell in row]
    texts = [cell[3] for *_, cell in cells]
    if sum(len(t) > _PDF_LONG_CELL for t in texts) * 2 > len(texts):
        return None                                     # two columns of prose, not a table
    rtl = any(unicodedata.bidirectional(ch) in ("R", "AL") for t in texts if not t.isascii() for ch in t)
    if rtl and not any(0xFB50 <= ord(ch) <= 0xFEFF for t in texts for ch in t):
        return None                                     # right-to-left text in reading order: its place is its end
    em = sorted(cell[2] for *_, cell in cells)[len(cells) // 2]

    columns: list[list[Any]] = []                                       # left, right, [(row, cell)]
    for left, right, n, cell in sorted(cells, key=lambda c: c[0]):
        if columns and left <= columns[-1][1]:
            columns[-1][1] = max(columns[-1][1], right)
            columns[-1][2].append((n, cell))
        else:
            columns.append([left, right, [(n, cell)]])

    k = 0
    while k < len(columns):
        left, right, members = columns[k]
        if len({n for n, _ in members}) > 1:
            k += 1
            continue
        n = members[0][0]
        beside = [(gap, m) for gap, m in ((left - columns[k - 1][1], k - 1) if k else (None, None),
                                          (columns[k + 1][0] - right, k + 1) if k + 1 < len(columns) else (None, None))
                  if m is not None and gap <= 2.0 * em and all(row != n for row, _ in columns[m][2])]
        if beside:
            _, m = min(beside)
            columns[m][0], columns[m][1] = min(columns[m][0], left), max(columns[m][1], right)
            columns[m][2].extend(members)
            del columns[k]
            k = max(k - 1, 0)
        elif n == 0:
            k += 1                                      # a heading that shares its stretch with no amount: see below
        else:
            return None

    # A heading may be set to one side of the amounts under it and share no stretch with them. It then has a column
    # of amounts with no heading right beside it, and the two are one column. After that every column has a heading,
    # or this is no table: an amount is never left under no heading, or under the one next to its own.
    def headed(column: list[Any]) -> bool:
        return any(row == 0 for row, _ in column[2])

    k = 0
    while k < len(columns):
        if len(columns[k][2]) == 1 and headed(columns[k]):
            bare = [m for m in (k - 1, k + 1) if 0 <= m < len(columns) and not headed(columns[m])]
            if bare:
                m = min(bare, key=lambda m: columns[k][0] - columns[m][1] if m < k else columns[m][0] - columns[k][1])
                columns[m][0], columns[m][1] = min(columns[m][0], columns[k][0]), max(columns[m][1], columns[k][1])
                columns[m][2].extend(columns[k][2])
                del columns[k]
                continue
        k += 1
    if not 2 <= len(columns) <= 20 or not all(headed(column) for column in columns):
        return None
    grid: list[dict[int, str]] = []
    for _, _, members in columns:
        grid.append({row: cell[3] for row, cell in members})
        if len(grid[-1]) != len(members):
            return None                                 # two cells of one row in one column
    if sum(2 * sum(n in column for column in grid) >= len(grid) for n in range(len(rows))) * 3 < len(rows) * 2:
        return None                                     # rows that hold little: cells set over several lines

    lines: list[str] = []
    for n in range(len(rows)):
        line = []
        for column in grid:
            line.append(_pdf_line_reading_order(column[n]) if n in column else "")
        lines.append(" | ".join(line).strip())
    return lines
