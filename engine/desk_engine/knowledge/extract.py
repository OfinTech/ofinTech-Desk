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


def _pdf_page_sections(page, page_num: int) -> list[Section]:
    """Extract text and any aligned tables from one PDF page using decoded visitor_text and text coordinates."""
    op_slots: list[tuple[float, float, float, int]] = []
    cur_font_size = 10.0

    def _raw_len(op: bytes, args: list) -> int:
        if op == b"TJ" and args and isinstance(args[0], list):
            total = 0
            for part in args[0]:
                if isinstance(part, (bytes, str)):
                    b = part if isinstance(part, bytes) else part.encode("latin-1", errors="replace")
                    total += len(b[2:]) // 2 if b.startswith(b"\xfe\xff") else len(b)
            return total
        if args and isinstance(args[-1], (bytes, str)):
            b = args[-1] if isinstance(args[-1], bytes) else args[-1].encode("latin-1", errors="replace")
            return len(b[2:]) // 2 if b.startswith(b"\xfe\xff") else len(b)
        return 0

    def before_op(op: bytes, args: list, cm: list[float], tm: list[float]) -> None:
        nonlocal cur_font_size
        if op == b"Tf" and len(args) >= 2:
            try:
                cur_font_size = float(args[1])
            except (TypeError, ValueError):
                pass
            return
        if op not in (b"Tj", b"TJ", b"'", b'"'):
            return
        n_chars = _raw_len(op, args)
        if n_chars <= 0:
            return
        tx, ty = float(tm[4]), float(tm[5])
        x = tx * float(cm[0]) + ty * float(cm[2]) + float(cm[4])
        y = tx * float(cm[1]) + ty * float(cm[3]) + float(cm[5])
        scale = max(abs(float(tm[0])), abs(float(cm[0])), 1.0)
        eff = cur_font_size * scale if cur_font_size > 1.0 else max(scale, 7.0)
        op_slots.append((round(y, 1), round(x, 1), eff, n_chars))

    raw_spans: list[tuple[float, float, float, str]] = []

    def on_text(text: str, cm: list[float], tm: list[float], font_dict, font_size: float) -> None:
        if not text:
            return
        tx, ty = float(tm[4]), float(tm[5])
        x = tx * float(cm[0]) + ty * float(cm[2]) + float(cm[4])
        y = tx * float(cm[1]) + ty * float(cm[3]) + float(cm[5])
        raw_size = float(font_size or cur_font_size or 10.0)
        scale = max(abs(float(tm[0])), abs(float(cm[0])), 1.0)
        eff = raw_size * scale if raw_size > 1.0 else max(scale, 7.0)
        raw_spans.append((round(y, 1), round(x, 1), eff, text))

    plain_text = page.extract_text(visitor_operand_before=before_op, visitor_text=on_text) or ""
    plain_text = "\n".join(_pdf_line_reading_order(line) for line in plain_text.split("\n"))
    if not raw_spans:
        return [Section(plain_text, page=page_num)]

    slots_by_y: dict[float, list[tuple[float, float, int]]] = {}
    for sy, sx, seff, sn in op_slots:
        slots_by_y.setdefault(sy, []).append((sx, seff, sn))

    spans: list[tuple[float, float, float, str]] = []
    for y, x, eff, text in raw_spans:
        cleaned_full = re.sub(r"[ \t\n]+", " ", text).strip()
        if not cleaned_full:
            continue
        line_slots = slots_by_y.get(y, [])
        has_rtl = any("\u0590" <= ch <= "\u08FF" for ch in cleaned_full)
        if not has_rtl and len(line_slots) > 1:
            matched_k = 0
            acc_len = 0
            for k, (_, _, sn) in enumerate(line_slots):
                acc_len += sn + (1 if k > 0 else 0)
                if acc_len == len(cleaned_full):
                    matched_k = k + 1
                    break
            if matched_k >= 1:
                pos = 0
                for sx, seff, sn in line_slots[:matched_k]:
                    cell_txt = cleaned_full[pos : pos + sn].strip()
                    pos += sn + 1
                    if cell_txt:
                        w_width = len(cell_txt) * seff * 0.5
                        spans.append((y, sx, round(sx + w_width, 1), cell_txt))
                slots_by_y[y] = line_slots[matched_k:]
                continue
            # Fallback when pypdf normalized whitespace inside a cell: split words proportionally across slots
            words = cleaned_full.split(" ")
            if len(words) >= len(line_slots):
                wi = 0
                total_sn = sum(sn for _, _, sn in line_slots)
                for k, (sx, seff, sn) in enumerate(line_slots):
                    rem_slots = len(line_slots) - k
                    take = max(1, round(len(words) * (sn / total_sn))) if rem_slots > 1 else (len(words) - wi)
                    take = min(take, len(words) - wi - (rem_slots - 1))
                    cell_txt = " ".join(words[wi : wi + take])
                    wi += take
                    w_width = len(cell_txt) * seff * 0.5
                    spans.append((y, sx, round(sx + w_width, 1), cell_txt))
                slots_by_y[y] = []
                continue
        parts = re.split(r"( {2,}|\t+)", text)
        cur_x = x
        for part in parts:
            if not part:
                continue
            part_w = len(part) * eff * 0.5
            cleaned = re.sub(r"[ \t\n]+", " ", part).strip()
            if cleaned:
                spans.append((y, round(cur_x, 1), round(cur_x + part_w, 1), cleaned))
            cur_x += part_w

    spans.sort(key=lambda item: (-item[0], item[1]))
    lines: list[tuple[float, list[tuple[float, float, str]]]] = []
    for y, x0, x1, txt in spans:
        if lines and abs(lines[-1][0] - y) <= 2.5:
            lines[-1][1].append((x0, x1, txt))
        else:
            lines.append((y, [(x0, x1, txt)]))

    row_items: list[list[tuple[float, float, str]]] = []
    for _, items in lines:
        items.sort(key=lambda it: it[0])
        merged: list[list[object]] = []
        for x0, x1, txt in items:
            if merged and (x0 - float(merged[-1][1])) <= 3.5:
                merged[-1][1] = max(float(merged[-1][1]), x1)
                merged[-1][2] = f"{merged[-1][2]} {txt}"
            else:
                merged.append([x0, x1, txt])
        row_items.append([(float(m[0]), float(m[1]), str(m[2])) for m in merged])

    def _fit_table(block: list[list[tuple[float, float, str]]]) -> list[str] | None:
        if len(block) < 3:
            return None
        multi = [r for r in block if len(r) >= 2]
        if len(multi) < 3:
            return None

        cols: list[list[float]] = []
        seed_row = max(multi, key=len)
        for x0, x1, _ in seed_row:
            cols.append([x0, x1, (x0 + x1) / 2.0])

        def _col_tol(k: int) -> float:
            gaps: list[float] = []
            if k > 0:
                gaps.append(min(abs(cols[k][0] - cols[k - 1][0]), abs(cols[k][1] - cols[k - 1][1]), abs(cols[k][2] - cols[k - 1][2])))
            if k + 1 < len(cols):
                gaps.append(min(abs(cols[k + 1][0] - cols[k][0]), abs(cols[k + 1][1] - cols[k][1]), abs(cols[k + 1][2] - cols[k][2])))
            return min(14.0, min(gaps) * 0.45) if gaps else 14.0

        def _match_col(x0: float, x1: float) -> int | None:
            mid = (x0 + x1) / 2.0
            best_idx: int | None = None
            best_err = 999.0
            for k, (l_anc, r_anc, m_anc) in enumerate(cols):
                err = min(abs(x0 - l_anc), abs(x1 - r_anc), abs(mid - m_anc) * 1.15)
                if err < best_err and err <= _col_tol(k):
                    best_err = err
                    best_idx = k
            return best_idx

        for r in multi:
            for x0, x1, _ in r:
                idx = _match_col(x0, x1)
                if idx is not None:
                    c = cols[idx]
                    if abs(x0 - c[0]) <= 10.0:
                        c[0] = (c[0] + x0) / 2.0
                    if abs(x1 - c[1]) <= 10.0:
                        c[1] = (c[1] + x1) / 2.0
                    c[2] = (c[2] + (x0 + x1) / 2.0) / 2.0

        if len(cols) < 2 or len(cols) > 20:
            return None

        formatted: list[str] = []
        aligned_rows = 0
        for r in block:
            cells = [""] * len(cols)
            for x0, x1, txt in r:
                idx = _match_col(x0, x1)
                if idx is None:
                    return None
                cells[idx] = f"{cells[idx]} {txt}".strip() if cells[idx] else txt
            if sum(1 for c in cells if c) < 2:
                return None
            aligned_rows += 1
            formatted.append(" | ".join(cells).strip())
        return formatted if aligned_rows >= 3 else None

    result: list[Section] = []
    prose_buf: list[str] = []
    i = 0
    found_any_table = False
    while i < len(row_items):
        if len(row_items[i]) >= 2:
            j = i
            while j < len(row_items) and len(row_items[j]) >= 2:
                j += 1
            table_rows = _fit_table(row_items[i:j])
            if table_rows is not None:
                found_any_table = True
                heading: str | None = None
                if prose_buf and len(prose_buf[-1]) <= 120 and not prose_buf[-1].endswith("."):
                    heading = prose_buf.pop()
                if prose_buf:
                    result.append(Section("\n".join(prose_buf), page=page_num))
                    prose_buf = []
                result.append(Section("\n".join(table_rows), page=page_num, heading=heading, table=True, header_lines=1))
                i = j
                continue
        prose_buf.append(" ".join(txt for _, _, txt in row_items[i]))
        i += 1

    if not found_any_table:
        return [Section(plain_text, page=page_num)]
    if prose_buf:
        result.append(Section("\n".join(prose_buf), page=page_num))
    return result
