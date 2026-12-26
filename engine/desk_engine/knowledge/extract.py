"""Text extraction for the knowledge base. Files are parsed, never executed: PDF (text layer),
Word (.docx), Excel/CSV, plain text and Markdown, HTML, e-mail (.eml) and JSON."""

from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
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
    """Extract text and any aligned tables from one PDF page using text coordinates."""
    spans: list[tuple[float, float, float, str]] = []

    def _decode_pdf_str(val) -> str:
        if isinstance(val, str):
            return val
        if isinstance(val, bytes):
            if val.startswith(b"\xfe\xff"):
                return val[2:].decode("utf-16-be", errors="replace")
            return val.decode("latin-1", errors="replace")
        return ""

    def visitor(op: bytes, args: list, cm: list[float], tm: list[float]) -> None:
        if op not in (b"Tj", b"TJ", b"'", b'"'):
            return
        if op == b"TJ" and args and isinstance(args[0], list):
            raw = "".join(_decode_pdf_str(part) for part in args[0])
        elif args:
            raw = _decode_pdf_str(args[-1])
        else:
            return
        cleaned = re.sub(r"[ \t]+", " ", raw).strip()
        if not cleaned:
            return
        tx, ty = float(tm[4]), float(tm[5])
        x = tx * float(cm[0]) + ty * float(cm[2]) + float(cm[4])
        y = tx * float(cm[1]) + ty * float(cm[3]) + float(cm[5])
        scale = abs(float(tm[0])) * abs(float(cm[0]))
        est_width = len(cleaned) * (scale if scale > 2.0 else 8.5) * 0.48
        spans.append((round(y, 1), round(x, 1), round(x + est_width, 1), cleaned))

    plain_text = page.extract_text(visitor_operand_before=visitor) or ""
    if not spans:
        return [Section(plain_text, page=page_num)]

    # Group spans into horizontal lines (top-to-bottom; PDF y increases upwards)
    spans.sort(key=lambda item: (-item[0], item[1]))
    lines: list[tuple[float, list[tuple[float, float, str]]]] = []
    for y, x0, x1, txt in spans:
        if lines and abs(lines[-1][0] - y) <= 2.5:
            lines[-1][1].append((x0, x1, txt))
        else:
            lines.append((y, [(x0, x1, txt)]))

    # Merge adjacent spans on the same line into distinct cells
    row_items: list[list[tuple[float, float, str]]] = []
    for _, items in lines:
        items.sort(key=lambda it: it[0])
        merged: list[list[object]] = []
        for x0, x1, txt in items:
            if merged and (x0 - float(merged[-1][1])) <= 4.0:
                merged[-1][1] = max(float(merged[-1][1]), x1)
                merged[-1][2] = f"{merged[-1][2]} {txt}"
            else:
                merged.append([x0, x1, txt])
        row_items.append([(float(m[0]), float(m[1]), str(m[2])) for m in merged])

    def _cluster_positions(vals: list[float], tol: float = 14.0) -> list[float]:
        anchors: list[float] = []
        for v in sorted(vals):
            if not anchors or abs(v - anchors[-1]) > tol:
                anchors.append(v)
            else:
                anchors[-1] = (anchors[-1] + v) / 2.0
        return anchors

    def _fit_table(block: list[list[tuple[float, float, str]]]) -> list[str] | None:
        if len(block) < 3:
            return None
        multi = [r for r in block if len(r) >= 2]
        if len(multi) < 3:
            return None
        # Try left-edge alignment first, then midpoint alignment (handles both left- and right-aligned columns)
        for mode in ("left", "mid"):
            anchors_src = [x0 if mode == "left" else (x0 + x1) / 2.0 for r in multi for (x0, x1, _) in r]
            tol = 16.0 if mode == "left" else 28.0
            max_dist = 24.0 if mode == "left" else 36.0
            cols = _cluster_positions(anchors_src, tol=tol)
            if len(cols) < 2 or len(cols) > 20:
                continue
            formatted: list[str] = []
            aligned_rows = 0
            ok_all = True
            for r in block:
                cells = [""] * len(cols)
                for x0, x1, txt in r:
                    pos = x0 if mode == "left" else (x0 + x1) / 2.0
                    idx = min(range(len(cols)), key=lambda k: abs(cols[k] - pos))
                    if abs(cols[idx] - pos) > max_dist:
                        ok_all = False
                        break
                    cells[idx] = f"{cells[idx]} {txt}".strip() if cells[idx] else txt
                if not ok_all or sum(1 for c in cells if c) < 2:
                    ok_all = False
                    break
                aligned_rows += 1
                formatted.append(" | ".join(cells).strip())
            if ok_all and aligned_rows >= 3:
                return formatted
        return None

    # Partition lines into prose runs and table blocks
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
