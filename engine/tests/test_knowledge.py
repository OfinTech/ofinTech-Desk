import csv
import hashlib
import io
import json
import pathlib
import re
import unittest

import httpx2 as httpx
import numpy as np

from desk_engine.knowledge.base import CHUNK_CHARS, chunk_sections, fts_query
from desk_engine.knowledge.extract import Section, _clean, extract
from tests.helpers import FakeLLM, Harness


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page (no external libraries)."""
    objs: list[bytes] = []
    n = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_id = 3 + 2 * n
    for i, text in enumerate(pages):
        stream = f"BT /F1 11 Tf 50 750 Td ({text}) Tj ET".encode()
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 32 /LastChar 126 /Widths [{' '.join(['500'] * 95)}] >>".encode())
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_docx(paragraphs: list[tuple[str, str]], table: list[list[str]] | None = None) -> bytes:
    import docx

    d = docx.Document()
    for style, text in paragraphs:
        if style == "h":
            d.add_heading(text, level=1)
        else:
            d.add_paragraph(text)
    if table:
        t = d.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, val in enumerate(row):
                t.cell(r, c).text = val
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def fake_embedding(text: str) -> list[float]:
    """Deterministic bag-of-words vectors; 'lease' and 'rental' share a dimension to imitate semantics."""
    vec = np.zeros(64, dtype=np.float32)
    for w in re.findall(r"[a-z]+", text.lower()):
        w = {"rental": "lease", "rent": "lease", "leasing": "lease"}.get(w, w)
        vec[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return vec.tolist()


def aged_receivables(rows: int = 200) -> list[list[str]]:
    """An invented aged-receivables table: a header row, then one invented customer per row."""
    header = ["Customer", "Current", "31-60 days", "61-90 days", "Over 90 days", "Total"]
    body = []
    for i in range(1, rows + 1):
        amounts = [((i * (k + 3) * 7919) % 90000) / 100 for k in range(4)]
        name = f"Customer {i:03d} Trading Co"
        if i == 5:  # a cell with a line break must not split its row
            name += "\nBranch North"
        body.append([name, *(f"{a:.2f}" for a in amounts), f"{sum(amounts):.2f}"])
    return [header, *body]


def as_csv(rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


POLICY = make_docx([
    ("h", "Travel and expenses"),
    ("p", "Hotels may cost at most 180 per night in the base currency. Economy class is required for flights under six hours."),
    ("h", "Approvals"),
    ("p", "Expenses above 1,000 need approval from the finance manager before payment."),
], table=[["Category", "Limit"], ["Meals", "60 per day"], ["Taxi", "45 per trip"]])

CONTRACT = make_pdf([
    "Master services agreement between Harbour Logistics and Northwind Freight.",
    "Payment terms: invoices are payable within 45 days of receipt. Late payments accrue interest at 1.5 percent monthly.",
    "Term: the agreement runs for 36 months and renews automatically unless terminated with 90 days notice.",
])


class Units(unittest.TestCase):
    def test_extract_pdf_docx_and_more(self) -> None:
        pdf = extract(CONTRACT, "msa.pdf")
        self.assertEqual([s.page for s in pdf], [1, 2, 3])
        self.assertIn("45 days", pdf[1].text)
        docx_sections = extract(POLICY, "policy.docx")
        self.assertEqual(docx_sections[0].heading, "Travel and expenses")
        self.assertIn("Meals | 60 per day", docx_sections[-1].text)
        md = extract(b"# Close\nReconcile banks.\n## Accruals\nPost accruals by day 3.", "close.md")
        self.assertEqual([s.heading for s in md], ["Close", "Accruals"])
        eml = extract(b"From: ap@vendor.test\nSubject: Invoice 77\nContent-Type: text/plain\n\nTotal due 1,200.00", "m.eml")
        self.assertIn("Total due 1,200.00", eml[0].text)
        # a quote written twice inside a field is one quote, also when the first such field comes late in the file
        late = ("Item,Note,Price\n" + "Bolt,Plain steel bolt for the frame,4\n" * 700
                + 'Pipe,"12"" wide, cut to length",350\n').encode()
        self.assertEqual(extract(late, "prices.csv")[0].text.splitlines()[-1], 'Pipe | 12" wide, cut to length | 350')
        with self.assertRaises(Exception) as ctx:
            extract(make_pdf([""]), "scan.pdf")
        self.assertEqual(getattr(ctx.exception, "code", ""), "needs_ocr")
        with self.assertRaises(Exception):
            extract(b"MZ\x90\x00", "tool.exe")

    def test_extract_arabic_pdf_reading_order_from_real_renderers(self) -> None:
        expected = [
            "التاريخ", "كشف", "حساب", "المورد", "رقم", "الفاتورة", "INV-123", "المبلغ", "99.50", "SAR",
            "الرصيد", "12345.67", "ريال", "Invoice", "INV-123", "amount", "99.50", "SAR",
        ]
        fixture_dir = pathlib.Path(__file__).parent / "fixtures" / "arabic-pdf"
        for renderer in ("libreoffice.pdf", "wkhtmltopdf.pdf"):
            with self.subTest(renderer=renderer):
                sections = extract((fixture_dir / renderer).read_bytes(), renderer)
                self.assertEqual(len(sections), 1)
                text = " ".join(sections[0].text.split())
                cursor = 0
                for fragment in expected:
                    position = text.find(fragment, cursor)
                    self.assertNotEqual(position, -1, f"{fragment!r} missing or out of order in {text!r}")
                    cursor = position + len(fragment)

    def test_pdf_line_reading_order_only_reverses_visual_arabic(self) -> None:
        from desk_engine.knowledge.extract import _pdf_line_reading_order

        self.assertEqual(_pdf_line_reading_order("التاريخ"), "التاريخ")
        self.assertEqual(_pdf_line_reading_order("خيراتلا"), "التاريخ")
        self.assertEqual(_pdf_line_reading_order("ليلا"), "ليلا")
        self.assertEqual(
            _pdf_line_reading_order("SAR 99.50 غلبملا INV-123 ةروتافلا مقر"),
            "رقم الفاتورة INV-123 المبلغ 99.50 SAR",
        )

    def test_chunking_and_query(self) -> None:
        long = " ".join(f"Sentence number {i} about revenue recognition." for i in range(400))
        chunks = chunk_sections([Section(long, page=7, heading="IFRS 15")])
        self.assertGreater(len(chunks), 5)
        self.assertTrue(all(len(t) <= 1900 for _, _, t in chunks))
        self.assertTrue(all(p == 7 and h == "IFRS 15" for p, h, _ in chunks))
        self.assertEqual(fts_query("What are the payment terms?"), '"payment" OR "terms"')
        self.assertIsNone(fts_query("the of and"))
        self.assertEqual(fts_query('x" OR 1=1; DROP'), '"1" OR "drop"')

    def test_long_table_chunks_repeat_the_header_and_keep_every_row_whole(self) -> None:
        rows = aged_receivables()
        chunks = chunk_sections(extract(as_csv(rows), "aged-receivables.csv"))
        header = " | ".join(rows[0])
        self.assertGreater(len(chunks), 5)
        self.assertTrue(all(text.split("\n")[0] == header for _, _, text in chunks))
        self.assertTrue(all(len(text) <= CHUNK_CHARS for _, _, text in chunks))
        body = [line for _, _, text in chunks for line in text.split("\n")[1:]]
        # every row exactly once, in order; the line break inside customer 5 is a space
        self.assertEqual(body, [" | ".join(r).replace("\n", " ") for r in rows[1:]])

    def test_word_table_is_chunked_on_its_own_under_its_heading(self) -> None:
        rows = aged_receivables()
        doc = make_docx([("h", "Receivables"), ("p", "Figures are as at 30 June.")], table=rows)
        chunks = chunk_sections(extract(doc, "aged-receivables.docx"))
        self.assertEqual(chunks[0], (None, "Receivables", "Figures are as at 30 June."))
        table = chunks[1:]
        self.assertTrue(len(table) > 5)
        self.assertTrue(all(heading == "Receivables" for _, heading, _ in table))
        self.assertTrue(all(text.split("\n")[0] == " | ".join(rows[0]) for _, _, text in table))
        body = [line for _, _, text in table for line in text.split("\n")[1:]]
        self.assertEqual(body, [" | ".join(r).replace("\n", " ") for r in rows[1:]])


class KnowledgeApi(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.ws = self.h.setup_workspace()
        self.emb_calls = 0

        def embeddings(req: httpx.Request) -> httpx.Response:
            self.emb_calls += 1
            body = json.loads(req.content)
            return httpx.Response(200, json={"data": [{"index": i, "embedding": fake_embedding(t)}
                                                      for i, t in enumerate(body["input"])]})

        self.h.router.add("POST", f"{FakeLLM.BASE}/embeddings", embeddings)

    def tearDown(self) -> None:
        self.h.close()

    def upload(self, files: dict[str, bytes], collection_id: str | None = None) -> dict:
        data = {"collection_id": collection_id} if collection_id else None
        r = self.h.api("POST", f"/api/w/{self.ws}/documents", files=[("files", (n, b)) for n, b in files.items()], data=data)
        self.h.settle()
        return r

    def test_upload_search_cite(self) -> None:
        h, ws = self.h, self.ws
        coll = h.api("POST", f"/api/w/{ws}/collections", json={"name": "Contracts"})
        r = self.upload({"msa.pdf": CONTRACT}, coll["id"])
        self.assertEqual(r["failed"], [])
        r = self.upload({"policy.docx": POLICY, "msa-copy.pdf": CONTRACT, "virus.exe": b"MZ"})
        self.assertEqual(len(r["added"]), 1)
        self.assertEqual({f["name"] for f in r["failed"]}, {"msa-copy.pdf", "virus.exe"})  # duplicate, unsupported
        docs = {d["name"]: d for d in h.api("GET", f"/api/w/{ws}/documents")}
        self.assertEqual(docs["msa.pdf"]["status"], "indexed")
        self.assertEqual(docs["msa.pdf"]["pages"], 3)
        self.assertEqual(docs["msa.pdf"]["collection_name"], "Contracts")
        hits = h.api("POST", f"/api/w/{ws}/documents/search", json={"query": "When are invoices payable?"})
        self.assertEqual((hits[0]["name"], hits[0]["page"]), ("msa.pdf", 2))
        self.assertEqual(hits[0]["match"], "keyword")
        hits = h.api("POST", f"/api/w/{ws}/documents/search", json={"query": "hotel limit per night"})
        self.assertEqual(hits[0]["name"], "policy.docx")
        self.assertEqual(hits[0]["heading"], "Travel and expenses")
        only = h.api("POST", f"/api/w/{ws}/documents/search", json={"query": "hotel", "collection_id": coll["id"]})
        self.assertTrue(all(x["name"] == "msa.pdf" for x in only))
        # page text and download
        detail = h.api("GET", f"/api/w/{ws}/documents/{docs['msa.pdf']['id']}?page=3")
        self.assertIn("36 months", detail["text"])
        self.assertNotIn("45 days", detail["text"])
        resp = h.client.get(f"/api/w/{ws}/documents/{docs['msa.pdf']['id']}/file")
        self.assertEqual(resp.headers["content-type"], "application/octet-stream")
        self.assertTrue(resp.content.startswith(b"%PDF"))
        # another workspace sees nothing
        other = h.api("POST", "/api/workspaces", json={"name": "Other Co"})["id"]
        self.assertEqual(h.api("POST", f"/api/w/{other}/documents/search", json={"query": "invoices payable"}), [])
        h.api("GET", f"/api/w/{other}/documents/{docs['msa.pdf']['id']}", expect=404)
        # delete removes chunks and the file
        h.api("DELETE", f"/api/w/{ws}/documents/{docs['msa.pdf']['id']}", expect=None)
        self.assertEqual(h.engine.db.scalar("SELECT COUNT(*) FROM doc_chunks WHERE document_id = ?",
                                            (docs["msa.pdf"]["id"],)), 0)
        self.assertEqual(h.engine.db.scalar("SELECT COUNT(*) FROM doc_chunks_fts WHERE doc_chunks_fts MATCH 'northwind'"), 0)
        self.assertFalse((h.settings.files_dir / "documents" / ws / docs["policy.docx"]["id"]).read_bytes()
                         .startswith(b"PK"))  # stored encrypted
        self.assertFalse((h.settings.files_dir / "documents" / ws / docs["msa.pdf"]["id"]).exists())

    def test_hybrid_with_embeddings(self) -> None:
        h, ws = self.h, self.ws
        self.upload({"msa.pdf": CONTRACT, "policy.docx": POLICY})
        r = h.api("PUT", f"/api/w/{ws}/knowledge/embeddings", json={"provider_id": h.api("GET", f"/api/w/{ws}/providers")
                                                                      ["providers"][0]["id"], "model": "fake-embed"})
        self.assertEqual(r["dimensions"], 64)
        h.settle()
        st = h.api("GET", f"/api/w/{ws}/knowledge/settings")
        self.assertEqual(st["mode"], "hybrid")
        self.assertEqual(st["stats"]["embedded"], 2)
        # "rental" is not in the contract; the fake embedding maps it next to "lease"/"agreement" wording
        hits = h.api("POST", f"/api/w/{ws}/documents/search", json={"query": "renews automatically notice"})
        self.assertEqual(hits[0]["page"], 3)
        self.assertEqual(hits[0]["match"], "keyword+semantic")
        # new uploads are embedded automatically
        self.upload({"note.md": b"# Leasing\nThe warehouse lease costs 12,000 per month."})
        hits = h.api("POST", f"/api/w/{ws}/documents/search", json={"query": "rental"})
        self.assertEqual(hits[0]["name"], "note.md")
        self.assertEqual(hits[0]["match"], "semantic")

    def test_a_customer_in_the_middle_of_a_long_table_comes_back_with_the_column_names(self) -> None:
        rows = aged_receivables()
        self.upload({"aged-receivables.csv": as_csv(rows)})
        hits = self.h.api("POST", f"/api/w/{self.ws}/documents/search", json={"query": "Customer 117 Trading Co"})
        self.assertEqual(hits[0]["name"], "aged-receivables.csv")
        self.assertEqual(hits[0]["text"].split("\n")[0], " | ".join(rows[0]))
        self.assertIn(" | ".join(rows[117]), hits[0]["text"].split("\n"))

    def test_agent_answers_with_citations(self) -> None:
        h, ws = self.h, self.ws
        self.upload({"msa.pdf": CONTRACT})
        h.llm.script = [[("search_documents", {"query": "payment terms Northwind"})],
                        "Invoices are payable within 45 days, and late payments accrue 1.5 percent monthly [1]."]
        t = h.api("POST", f"/api/w/{ws}/threads", json={})
        h.api("POST", f"/api/w/{ws}/threads/{t['id']}/messages", json={"text": "What are Northwind's payment terms?"})
        data = h.wait_run(t["id"])
        tool = [m for m in data["messages"] if m["role"] == "tool"][0]
        self.assertTrue(tool["content"].startswith("[1] msa.pdf, page 2"))
        src = tool["payload"]["blocks"][0]
        self.assertEqual(src["type"], "sources")
        self.assertEqual(src["items"][0]["page"], 2)
        self.assertEqual(data["messages"][-1]["payload"]["unverified_figures"], [])
        self.assertEqual(data["messages"][-1]["payload"]["document_figures"], ["45 days", "1.5 percent"])
        self.assertNotIn("citation_issues", data["messages"][-1]["payload"])
        system = h.llm.calls[0]["messages"][0]["content"]
        self.assertIn("Knowledge base: 1 indexed documents", system)
        self.assertIn("search_documents", [x["function"]["name"] for x in h.llm.calls[0]["tools"]])

    def test_a_figure_cited_to_the_wrong_passage_is_flagged(self) -> None:
        h, ws = self.h, self.ws
        self.upload({"msa.pdf": CONTRACT})
        h.llm.script = [[("search_documents", {"query": "Northwind invoices payable agreement months"})], "PLACEHOLDER"]
        t = h.api("POST", f"/api/w/{ws}/threads", json={})
        h.api("POST", f"/api/w/{ws}/threads/{t['id']}/messages", json={"text": "Payment terms and length?"})
        data = h.wait_run(t["id"])
        tool = [m for m in data["messages"] if m["role"] == "tool"][0]["content"]
        n = {int(m.group(1)): m.group(2) for m in re.finditer(r"(?m)^\[(\d+)\] msa\.pdf, page (\d)", tool)}
        pay, term = (next(k for k, p in n.items() if p == page) for page in ("2", "3"))
        h.llm.script = [f"Invoices are payable within 45 days [{pay}], and the agreement runs 36 months [{pay}]. "
                        f"See also [9]."]
        h.api("POST", f"/api/w/{ws}/threads/{t['id']}/messages", json={"text": "Summarise."})
        issues = h.wait_run(t["id"])["messages"][-1]["payload"]["citation_issues"]
        self.assertEqual(issues, [{"problem": "not_in_passage", "figure": "36 months", "cited": [pay], "found_in": term},
                                  {"problem": "no_such_passage", "citation": 9}])

    def test_scanned_pdf_fails_clearly(self) -> None:
        self.upload({"scan.pdf": make_pdf(["", ""])})
        doc = self.h.api("GET", f"/api/w/{self.ws}/documents")[0]
        self.assertEqual(doc["status"], "failed")
        self.assertIn("OCR", doc["error"])


    def test_chat_attachments(self) -> None:
        h, ws = self.h, self.ws
        h.llm.script = [[("search_documents", {"query": "hotel limit", "document_ids": ["__ATTACHED__"]})],
                        "Hotels are capped at 180 per night [1]."]
        files = [("files", ("policy.docx", POLICY)), ("files", ("scan.pdf", make_pdf([""])))]
        r = h.api("POST", f"/api/w/{ws}/documents", files=files, data={"purpose": "chat"})
        ids = [d["id"] for d in r["added"]]
        self.assertEqual(len(ids), 2)
        again = h.api("POST", f"/api/w/{ws}/documents", files=[("files", ("policy (1).docx", POLICY))],
                      data={"purpose": "chat"})
        self.assertEqual(again["added"][0]["id"], ids[0])  # the same file attached twice is reused
        coll = next(c for c in h.api("GET", f"/api/w/{ws}/collections") if c["name"] == "Chat attachments")
        self.assertEqual(coll["documents"], 2)
        h.llm.script[0][0][1]["document_ids"] = [ids[0]]
        t = h.api("POST", f"/api/w/{ws}/threads", json={})
        h.api("POST", f"/api/w/{ws}/threads/{t['id']}/messages", json={"text": "", "attachments": ids})
        data = h.wait_run(t["id"])
        user = data["messages"][0]
        self.assertEqual([a["name"] for a in user["payload"]["attachments"]], ["policy.docx", "scan.pdf"])
        self.assertEqual(data["thread"]["title"], "policy.docx")
        sent = h.llm.calls[0]["messages"][-1]["content"]
        self.assertIn("[Attached files]", sent)
        self.assertIn(f"document id {ids[0]}; readable", sent)
        self.assertIn("could not be read", sent)  # the scan: no text layer and no OCR here
        tool = next(m for m in data["messages"] if m["role"] == "tool")
        self.assertIn("180 per night", tool["content"])
        # attachments are checked against the workspace
        other = h.api("POST", "/api/workspaces", json={"name": "Other Co"})["id"]
        t2 = h.api("POST", f"/api/w/{other}/threads", json={})
        h.api("POST", f"/api/w/{other}/threads/{t2['id']}/messages", json={"text": "x", "attachments": [ids[0]]},
              expect=404)
        h.api("POST", f"/api/w/{ws}/threads/{t['id']}/messages", json={"text": " "}, expect=422)


def make_table_pdf(pages: list[tuple[list[str], list[tuple[list[float], list[list[str]]]], list[str]]]) -> bytes:
    """Build a multi-page text PDF containing prose lines and positioned table rows."""
    objs: list[bytes] = []
    n = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_id = 3 + 2 * n
    for top_lines, tables, bottom_lines in pages:
        ops: list[str] = ["BT", "/F1 10 Tf"]
        y = 750.0
        for line in top_lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"1 0 0 1 50 {y:.1f} Tm ({safe}) Tj")
            y -= 16.0
        for xs, rows in tables:
            y -= 6.0
            for row in rows:
                for x, cell in zip(xs, row):
                    if not cell:
                        continue
                    safe = cell.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                    ops.append(f"1 0 0 1 {x:.1f} {y:.1f} Tm ({safe}) Tj")
                y -= 15.0
        y -= 6.0
        for line in bottom_lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"1 0 0 1 50 {y:.1f} Tm ({safe}) Tj")
            y -= 16.0
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        i = len(objs) // 2 - 1
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for idx, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{idx} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


class PdfTables(unittest.TestCase):
    def test_supplier_statement_aged_receivables_and_trial_balance_pdfs(self) -> None:
        supplier_rows = [
            ["Date", "Invoice", "Description", "Debit", "Credit", "Balance"],
            ["2026-01-05", "INV-1001", "Server hosting", "1,250.00", "", "1,250.00"],
            ["2026-01-12", "PMT-0412", "Wire payment", "", "1,000.00", "250.00"],
            ["2026-01-25", "INV-1019", "Storage add-on", "480.50", "", "730.50"],
        ]
        supplier_pdf = make_table_pdf([
            (["Northwind Cloud Ltd", "Supplier Statement"], [([50, 120, 200, 340, 415, 490], supplier_rows)], ["Please remit balance within 30 days."])
        ])
        secs = extract(supplier_pdf, "supplier-statement.pdf")
        tbl = next(s for s in secs if s.table)
        self.assertEqual(tbl.header_lines, 1)
        self.assertEqual(tbl.text.splitlines(), [_clean(" | ".join(r)) for r in supplier_rows])

        ar_rows = aged_receivables(rows=6)
        ar_clean = [[c.replace("\n", " ") for c in r] for r in ar_rows]
        ar_pdf = make_table_pdf([
            (["Aged Receivables Report"], [([50, 245, 315, 385, 455, 525], ar_clean)], [])
        ])
        ar_secs = extract(ar_pdf, "aged-receivables.pdf")
        ar_tbl = next(s for s in ar_secs if s.table)
        self.assertEqual(ar_tbl.text.splitlines(), [" | ".join(r) for r in ar_clean])

        tb_rows = [
            ["Code", "Account", "Debit", "Credit"],
            ["1010", "Operating Cash", "42,500.00", ""],
            ["2010", "Accounts Payable", "", "12,300.00"],
            ["3010", "Retained Earnings", "", "30,200.00"],
        ]
        tb_pdf = make_table_pdf([
            (["Trial Balance as of 2026-01-31"], [([50, 130, 340, 450], tb_rows)], [])
        ])
        tb_secs = extract(tb_pdf, "trial-balance.pdf")
        tb_tbl = next(s for s in tb_secs if s.table)
        self.assertEqual(tb_tbl.text.splitlines(), [_clean(" | ".join(r)) for r in tb_rows])
        # Chunking repeats the header row for tables extracted from PDFs
        chunks = chunk_sections(tb_secs)
        table_chunks = [c for c in chunks if "Code | Account | Debit | Credit" in c[2]]
        self.assertTrue(table_chunks)

    def test_pdf_without_tables_matches_plain_text(self) -> None:
        from pypdf import PdfReader

        plain_secs = extract(CONTRACT, "msa.pdf")
        self.assertFalse(any(s.table for s in plain_secs))
        reader = PdfReader(io.BytesIO(CONTRACT))
        expected = [p.extract_text().strip() for p in reader.pages]
        self.assertEqual([s.text for s in plain_secs], expected)

    def test_right_aligned_amounts_with_varying_widths_stay_under_headings(self) -> None:
        font_size = 7.0
        char_w = font_size * 0.5
        rows = [
            ("Account", "Debit", "Credit"),
            ("Operating Cash", "171,482.49", ""),
            ("Petty Cash", "9.00", ""),
            ("Accounts Payable", "", "5,609.40"),
            ("Total", "171,491.49", "5,609.40"),
        ]
        ops: list[str] = ["BT", "/F1 7 Tf", "1 0 0 1 50 750.0 Tm (Trial Balance) Tj"]
        y = 728.0
        for acct, debit, credit in rows:
            ops.append(f"1 0 0 1 50.0 {y:.1f} Tm ({acct}) Tj")
            if debit:
                x_debit = 400.0 - len(debit) * char_w
                ops.append(f"1 0 0 1 {x_debit:.1f} {y:.1f} Tm ({debit}) Tj")
            if credit:
                x_credit = 520.0 - len(credit) * char_w
                ops.append(f"1 0 0 1 {x_credit:.1f} {y:.1f} Tm ({credit}) Tj")
            y -= 12.0
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        widths = " ".join(["500"] * 95)
        objs = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 32 /LastChar 126 /Widths [{widths}] >>".encode(),
        ]
        out = io.BytesIO()
        out.write(b"%PDF-1.4\n")
        offsets = []
        for idx, body in enumerate(objs, start=1):
            offsets.append(out.tell())
            out.write(f"{idx} 0 obj\n".encode() + body + b"\nendobj\n")
        xref = out.tell()
        out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for off in offsets:
            out.write(f"{off:010d} 00000 n \n".encode())
        out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

        secs = extract(out.getvalue(), "right-aligned-tb.pdf")
        tbl = next(s for s in secs if s.table)
        expected = [
            "Account | Debit | Credit",
            "Operating Cash | 171,482.49 |",
            "Petty Cash | 9.00 |",
            "Accounts Payable | | 5,609.40",
            "Total | 171,491.49 | 5,609.40",
        ]
        self.assertEqual(tbl.text.splitlines(), expected)

    def test_embedded_truetype_font_with_non_ascii_cells_and_prose(self) -> None:
        cmap = (
            "/CIDInit /ProcSet findresource begin\n"
            "12 dict begin\n"
            "begincmap\n"
            "/CMapName /CustomTTF def\n"
            "/CMapType 2 def\n"
            "1 begincodespacerange\n"
            "<01> <7F>\n"
            "endcodespacerange\n"
            "3 beginbfchar\n"
            "<01> <00E9>\n"
            "<02> <00FC>\n"
            "<03> <0634>\n"
            "endbfchar\n"
            "endcmap\n"
            "CMapName currentdict /CMap defineresource pop\n"
            "end\n"
            "end\n"
        ).encode("ascii")
        ttf_stub = bytes([0, 1, 0, 0]) + (b"\x00" * 40)
        content = (
            b"BT\n/F1 10 Tf\n"
            b"1 0 0 1 50 750 Tm (Soci\x01t\x01 Heading) Tj\n"
            b"1 0 0 1 50 728 Tm (Entity) Tj\n"
            b"1 0 0 1 250 728 Tm (City) Tj\n"
            b"1 0 0 1 420 728 Tm (Amount) Tj\n"
            b"1 0 0 1 50 713 Tm (Soci\x01t\x01) Tj\n"
            b"1 0 0 1 250 713 Tm (Caf\x01 Z\x02rich) Tj\n"
            b"1 0 0 1 420 713 Tm (1,200.00) Tj\n"
            b"1 0 0 1 50 698 Tm (M\x02nchen) Tj\n"
            b"1 0 0 1 250 698 Tm (Caf\x01) Tj\n"
            b"1 0 0 1 420 698 Tm (850.00) Tj\n"
            b"1 0 0 1 50 676 Tm (\x03\x03) Tj\n"
            b"ET"
        )
        widths = " ".join(["500"] * 127)
        objs = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
            f"<< /Type /Font /Subtype /TrueType /BaseFont /CustomTTF /FirstChar 1 /LastChar 127 /Widths [{widths}] /FontDescriptor 6 0 R /ToUnicode 7 0 R >>".encode(),
            b"<< /Type /FontDescriptor /FontName /CustomTTF /Flags 4 /FontBBox [0 -200 1000 800] /ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 8 0 R >>",
            b"<< /Length " + str(len(cmap)).encode() + b" >>\nstream\n" + cmap + b"\nendstream",
            b"<< /Length " + str(len(ttf_stub)).encode() + b" /Length1 " + str(len(ttf_stub)).encode() + b" >>\nstream\n" + ttf_stub + b"\nendstream",
        ]
        out = io.BytesIO()
        out.write(b"%PDF-1.4\n")
        offsets = []
        for idx, body in enumerate(objs, start=1):
            offsets.append(out.tell())
            out.write(f"{idx} 0 obj\n".encode() + body + b"\nendobj\n")
        xref = out.tell()
        out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for off in offsets:
            out.write(f"{off:010d} 00000 n \n".encode())
        out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

        secs = extract(out.getvalue(), "embedded-ttf.pdf")
        tbl = next(s for s in secs if s.table)
        self.assertEqual(tbl.heading, "Société Heading")
        self.assertEqual(
            tbl.text.splitlines(),
            [
                "Entity | City | Amount",
                "Société | Café Zürich | 1,200.00",
                "München | Café | 850.00",
            ],
        )
        prose = [s.text for s in secs if not s.table]
        self.assertEqual(prose, ["شش"])

    def test_close_amount_columns_and_nine_digit_amounts_at_6pt(self) -> None:
        # Two right-aligned amount columns separated by only 10pt (x1=410 and x1=420) plus a 9-digit amount at 6pt
        font_size = 6.0
        char_w = font_size * 0.5
        rows = [
            ("Item", "Tax", "Net"),
            ("License", "1.00", "123,456,789.00"),
            ("Support", "2.50", "9.00"),
            ("Hosting", "12.00", "987,654,321.12"),
        ]
        ops: list[str] = ["BT", "/F1 6 Tf", "1 0 0 1 50 750.0 Tm (Compact Schedule) Tj"]
        y = 730.0
        for item, tax, net in rows:
            ops.append(f"1 0 0 1 50.0 {y:.1f} Tm ({item}) Tj")
            x_tax = 350.0 - len(tax) * char_w
            x_net = 415.0 - len(net) * char_w
            ops.append(f"1 0 0 1 {x_tax:.1f} {y:.1f} Tm ({tax}) Tj")
            ops.append(f"1 0 0 1 {x_net:.1f} {y:.1f} Tm ({net}) Tj")
            y -= 11.0
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        widths = " ".join(["500"] * 95)
        objs = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 32 /LastChar 126 /Widths [{widths}] >>".encode(),
        ]
        out = io.BytesIO()
        out.write(b"%PDF-1.4\n")
        offsets = []
        for idx, body in enumerate(objs, start=1):
            offsets.append(out.tell())
            out.write(f"{idx} 0 obj\n".encode() + body + b"\nendobj\n")
        xref = out.tell()
        out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for off in offsets:
            out.write(f"{off:010d} 00000 n \n".encode())
        out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

        secs = extract(out.getvalue(), "compact-6pt.pdf")
        tbl = next(s for s in secs if s.table)
        self.assertEqual(
            tbl.text.splitlines(),
            [
                "Item | Tax | Net",
                "License | 1.00 | 123,456,789.00",
                "Support | 2.50 | 9.00",
                "Hosting | 12.00 | 987,654,321.12",
            ],
        )


def page_pdf(stream: str) -> bytes:
    """One page of Helvetica with these drawing instructions, and nothing the reader has to guess."""
    body = stream.encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(body)).encode() + b" >>\nstream\n" + body + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for n, obj in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


class _Widths(list):
    """A font's widths as the PDF reader hands them over: something to be fetched."""

    def get_object(self) -> list:
        return self


def helvetica(text: str, size: float) -> float:
    """The width of figures in Helvetica: 556 for a digit, 278 for a comma or a point."""
    return sum(0.278 if ch in ",." else 0.556 for ch in text) * size


class AFigureStaysUnderItsHeading(unittest.TestCase):
    """A table read out of a PDF puts every amount under its own heading, or the page stays the plain text it was.
    A figure under the wrong heading would be worse than no table."""

    BALANCE = [("Account", "Debit", "Credit"), ("1000 Bank current account", "171,482.49", ""),
               ("2000 Trade creditors", "", "5,609.40"), ("4000 Sales", "", "1,225,000.00"), ("6100 Rent", "9.00", "")]
    READ = ["Account | Debit | Credit", "1000 Bank current account | 171,482.49 |", "2000 Trade creditors | | 5,609.40",
            "4000 Sales | | 1,225,000.00", "6100 Rent | 9.00 |"]

    def balance(self, headings_at: tuple[float, float] | None = None, names: tuple[str, ...] = ("Debit", "Credit")) -> bytes:
        """A trial balance at 7pt with its amounts set to the right at 400 and 520, as a ledger prints them."""
        ops, y = ["BT", "/F1 7 Tf", "1 0 0 1 50 780 Tm (Trial balance at 31 March 2026) Tj"], 750.0
        for n, (account, debit, credit) in enumerate(self.BALANCE):
            ops.append(f"1 0 0 1 50 {y} Tm ({account}) Tj")
            for k, (right, amount) in enumerate(((400.0, debit), (520.0, credit))):
                if n == 0:
                    if k < len(names):
                        x = headings_at[k] if headings_at else right - 0.5 * 7 * len(names[k])
                        ops.append(f"1 0 0 1 {x:.2f} {y} Tm ({names[k]}) Tj")
                elif amount:
                    ops.append(f"1 0 0 1 {right - helvetica(amount, 7):.2f} {y} Tm ({amount}) Tj")
            y -= 10
        ops += [f"1 0 0 1 50 {y - 10} Tm (Prepared for the board.) Tj", "ET"]
        return page_pdf("\n".join(ops))

    def test_amounts_of_any_length_set_to_the_right_stay_under_their_headings(self) -> None:
        sections = extract(self.balance(), "trial-balance.pdf")
        self.assertEqual([(s.table, s.heading) for s in sections], [(True, "Trial balance at 31 March 2026"), (False, None)])
        self.assertEqual(sections[0].text.splitlines(), self.READ)
        self.assertEqual(sections[1].text, "Prepared for the board.")

    def test_a_heading_set_to_one_side_of_its_amounts_is_still_theirs(self) -> None:
        # "Debit" at 330 ends before the shortest amount under it begins: the two share no stretch of the page
        sections = extract(self.balance(headings_at=(330.0, 440.0)), "trial-balance.pdf")
        self.assertEqual(sections[0].text.splitlines(), self.READ)

    def test_an_amount_with_no_heading_over_it_leaves_the_page_plain(self) -> None:
        sections = extract(self.balance(names=("Debit",)), "trial-balance.pdf")
        self.assertEqual([s.table for s in sections], [False])
        for figure in ("171,482.49", "5,609.40", "1,225,000.00", "9.00"):
            self.assertIn(figure, sections[0].text)

    def test_two_columns_of_prose_are_not_a_table(self) -> None:
        # 6pt, so that the two columns stand well apart and only the length of what is in them says "prose"
        ops, y = ["BT", "/F1 6 Tf"], 760
        for _ in range(8):
            ops.append(f"1 0 0 1 50 {y} Tm (The supplier shall deliver the goods within thirty days of the order date,) Tj")
            ops.append(f"1 0 0 1 330 {y} Tm (and the buyer shall pay each invoice within forty-five days of receipt.) Tj")
            y -= 12
        sections = extract(page_pdf("\n".join([*ops, "ET"])), "terms.pdf")
        self.assertEqual([s.table for s in sections], [False])
        self.assertIn("forty-five days", sections[0].text)

    def test_a_page_that_is_turned_is_left_plain(self) -> None:
        ops, y = ["0 1 -1 0 500 100 cm", "BT", "/F1 9 Tf"], 300
        for row in (("Item", "Net", "Tax"), ("Widget", "20.00", "3.00"), ("Gadget", "15.00", "2.25"), ("Hosting", "100.00", "15.00")):
            ops += [f"1 0 0 1 {x} {y} Tm ({cell}) Tj" for x, cell in zip((50, 200, 300), row, strict=True)]
            y -= 12
        sections = extract(page_pdf("\n".join([*ops, "ET"])), "turned.pdf")
        self.assertEqual([s.table for s in sections], [False])
        self.assertIn("100.00", sections[0].text)

    def test_cells_set_over_several_lines_are_left_plain(self) -> None:
        # a renderer that wraps a date and a description inside their cells: most lines hold two cells of six
        ops, y = ["BT", "/F1 9 Tf"], 760
        lines = [((50, "Date"), (120, "Reference"), (200, "Description"), (350, "Debit"), (420, "Credit"), (490, "Balance")),
                 ((50, "2026-01-"), (200, "Server hosting for")), ((120, "INV-1001"), (350, "1,250.00"), (490, "1,250.00")),
                 ((50, "05"), (200, "the month")), ((50, "2026-01-"), (200, "Wire payment sent")),
                 ((120, "PMT-0412"), (420, "1,000.00"), (490, "250.00")), ((50, "12"), (200, "by the bank"))]
        for line in lines:
            ops += [f"1 0 0 1 {x} {y} Tm ({cell}) Tj" for x, cell in line]
            y -= 11
        sections = extract(page_pdf("\n".join([*ops, "ET"])), "wrapped.pdf")
        self.assertEqual([s.table for s in sections], [False])

    def test_a_table_from_a_real_renderer(self) -> None:
        # wkhtmltopdf draws each letter as its own piece, and the space between words as a letter of the font
        data = (pathlib.Path(__file__).parent / "fixtures" / "pdf-tables" / "wkhtmltopdf-statement.pdf").read_bytes()
        sections = extract(data, "statement.pdf")
        self.assertEqual([(s.table, s.heading) for s in sections], [(False, None), (True, "Statement of account"), (False, None)])
        self.assertEqual(sections[0].text, "Société Générale de Café: supplier statement, January 2026.")
        self.assertEqual(sections[1].text.splitlines(), [
            "Date | Reference | Description | Debit | Credit | Balance",
            "2026-01-05 | INV-1001 | Café Zürich, server hosting for the month | 1,250.00 | | 1,250.00",
            "2026-01-12 | PMT-0412 | Wire payment | | 1,000.00 | 250.00",
            "2026-01-25 | INV-1019 | Storage add-on | 171,482.49 | | 171,732.49",
            "2026-01-28 | CN-0007 | Credit note | | 9.00 | 171,723.49"])
        self.assertEqual(sections[2].text, "Please pay the balance within 30 days. Figures are invented.")

    def test_how_wide_a_piece_is_comes_from_its_font_or_from_its_letters(self) -> None:
        from desk_engine.knowledge.extract import _pdf_font_widths, _pdf_width

        for amount in ("171,482.49", "9.00", "1,225,000.00"):                     # within a twentieth of Helvetica's own
            self.assertAlmostEqual(_pdf_width(amount, 7), helvetica(amount, 7), delta=helvetica(amount, 7) / 20)
        self.assertLess(_pdf_width("ill", 10), _pdf_width("WWW", 10) / 2)
        stated = _pdf_font_widths({"/FirstChar": 48, "/Widths": _Widths([600] * 10)})
        self.assertAlmostEqual(_pdf_width("2026", 10, stated), 24.0)             # the font's own widths, where it gives them
        self.assertAlmostEqual(_pdf_width("20.26", 10, stated), 24.0 + 2.78)     # and the usual one for a letter it leaves out
        self.assertAlmostEqual(_pdf_width("é", 10, stated), 5.0)                 # and for one that is no plain letter
        for states_none in ({"/FirstChar": 48}, {"/FirstChar": "x", "/Widths": _Widths([600])}, {}):
            self.assertAlmostEqual(_pdf_width("2026", 10, _pdf_font_widths(states_none)), _pdf_width("2026", 10))
        # a width of nothing is one the font left out, and a number past the plain letters is the font's own business
        odd = _pdf_font_widths({"/FirstChar": 48, "/Widths": _Widths([0] * 10 + [900] * 200)})
        self.assertAlmostEqual(_pdf_width("2026", 10, odd), _pdf_width("2026", 10))
        self.assertAlmostEqual(_pdf_width("é", 10, odd), 5.0)

    def test_a_line_is_cut_into_its_pieces_or_not_at_all(self) -> None:
        from desk_engine.knowledge.extract import _pdf_split

        self.assertEqual(_pdf_split("Debit", [5]), [("Debit", False)])
        self.assertEqual(_pdf_split("Date Debit", [4, 5]), [("Date", False), ("Debit", True)])   # a space the reader put in
        self.assertEqual(_pdf_split("Debit", [2, 3]), [("De", False), ("bit", False)])            # letter by letter: none
        self.assertEqual(_pdf_split("to pay", [3, 3]), [("to", False), ("pay", True)])            # a space of its own
        self.assertIsNone(_pdf_split("Date  Debit", [4, 5]))                                      # more between them than one
        self.assertIsNone(_pdf_split("Date Debit", [4, 4]))
        self.assertIsNone(_pdf_split("Date", [4, 5]))
        # a space drawn as a piece of its own beside one the reader put in: which is which changes no piece
        self.assertEqual(_pdf_split("a  b", [1, 1, 1]), [("a", False), ("", True), ("b", True)])

    def test_cutting_a_line_takes_bounded_work_however_it_is_written(self) -> None:
        import time

        from desk_engine.knowledge import extract as reader

        # A run of spaces can be cut in very many ways. Each piece is looked at once for each number of spaces left
        # to place, so the ways are never walked one by one: 30, 60 and 140 pieces of one space each. The limits on
        # the clock here are wide on purpose: what they tell apart is a moment from hours, on any machine.
        for pieces in (30, 60, 140):
            began = time.perf_counter()
            cut = reader._pdf_split(" " * (2 * pieces - 1), [1] * pieces)
            self.assertLess(time.perf_counter() - began, 10.0)
            self.assertEqual(cut, [("", k > 0) for k in range(pieces)])
        # past the limit on one line the answer is None at once, and never a long wait
        began = time.perf_counter()
        self.assertIsNone(reader._pdf_split(" " * 3999, [1] * 2000))
        self.assertLess(time.perf_counter() - began, 5.0)
        self.assertGreater(2000 * 2000, reader._PDF_SPLIT_WORK)

        # The case that was found to take hours: pieces that are a space and a letter by turns, set apart so that
        # the page's reader puts a space between them. 40 such pieces took a second and 56 did not finish; here
        # are 40 lines of 56, in a file of under 70 KB.
        ops, y = ["BT", "/F1 9 Tf"], 780.0
        for _ in range(40):
            ops += [f"1 0 0 1 {50 + 10 * n} {y} Tm ({'x' if n % 2 else ' '}) Tj" for n in range(56)]
            y -= 12
        ops += ["1 0 0 1 50 40 Tm (Total 12.00) Tj", "ET"]
        data = page_pdf("\n".join(ops))
        self.assertLess(len(data), 70_000)
        began = time.perf_counter()
        sections = extract(data, "spaces.pdf")
        self.assertLess(time.perf_counter() - began, 30.0)
        self.assertIn("Total 12.00", " ".join(s.text for s in sections))

    def test_a_page_of_many_ambiguous_lines_stops_at_the_pages_limit(self) -> None:
        from desk_engine.knowledge import extract as reader

        # every line here costs its full share; the page's limit ends the cutting, and the text is still read
        ops, y = ["BT", "/F1 6 Tf"], 785.0
        for _ in range(120):
            ops += [f"1 0 0 1 {30 + 6 * n} {y:.1f} Tm ( ) Tj" for n in range(90)]
            y -= 6.5
        ops += ["1 0 0 1 30 4 Tm (Closing balance 730.50) Tj", "ET"]
        sections = extract(page_pdf("\n".join(ops)), "many-spaces.pdf")
        self.assertEqual([s.table for s in sections], [False])
        self.assertIn("730.50", sections[0].text)
        self.assertLess(reader._PDF_SPLIT_WORK, reader._PDF_PAGE_WORK)

