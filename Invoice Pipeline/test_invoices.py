import io
import os
import sys
import unittest
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from invoices import review
from invoices.extract import RegexExtractor, parse_llm_json
from invoices.pipeline import process_file, process_text
from invoices.validate import validate


def sample(name):
    with open(os.path.join(ROOT, "samples", name)) as f:
        return f.read()


class TestExtract(unittest.TestCase):
    def test_regex_extractor_reads_all_fields(self):
        inv = RegexExtractor().extract(sample("good_invoice.txt"))
        self.assertEqual(inv["invoice_number"], "INV-1001")
        self.assertEqual(inv["date"], "2026-11-05")
        self.assertEqual(inv["vendor"], "ABC Traders")
        self.assertEqual(len(inv["items"]), 2)
        self.assertEqual((inv["subtotal"], inv["tax"], inv["total"]),
                         (Decimal("50.00"), Decimal("9.00"), Decimal("59.00")))
        self.assertEqual(inv["confidence"], 1.0)

    def test_parse_llm_json_handles_fences_and_junk(self):
        reply = 'Sure!\n```json\n{"invoice_number": "A1", "total": "1,200.50", "items": []}\n```'
        data = parse_llm_json(reply)
        self.assertEqual(data["invoice_number"], "A1")
        self.assertEqual(data["total"], Decimal("1200.50"))
        self.assertIsNone(parse_llm_json("I could not read this invoice."))
        self.assertIsNone(parse_llm_json("{not json}"))


class TestValidate(unittest.TestCase):
    def test_clean_invoice_has_no_issues(self):
        self.assertEqual(validate(RegexExtractor().extract(sample("good_invoice.txt"))), [])

    def test_wrong_total_is_caught(self):
        issues = validate(RegexExtractor().extract(sample("bad_total_invoice.txt")))
        self.assertEqual(len(issues), 1)
        self.assertIn("total 150.00 does not equal 100.00 + tax 18.00", issues[0])

    def test_wrong_line_amount_and_missing_fields_are_caught(self):
        text = sample("good_invoice.txt").replace("= 20.00", "= 25.00").replace("Invoice No: INV-1001", "")
        issues = validate(RegexExtractor().extract(text))
        self.assertTrue(any("missing invoice_number" in i for i in issues))
        self.assertTrue(any("line 1" in i for i in issues))

    def test_bad_date_is_caught(self):
        text = sample("good_invoice.txt").replace("2026-11-05", "2026-13-45")
        self.assertTrue(any("date" in i for i in validate(RegexExtractor().extract(text))))


class TestPipelineAndReview(unittest.TestCase):
    def setUp(self):
        self.conn = review.connect()

    def test_clean_invoice_is_auto_approved(self):
        _, status, issues = process_text(self.conn, sample("good_invoice.txt"))
        self.assertEqual((status, issues), ("auto_approved", []))

    def test_bad_invoice_waits_for_a_person(self):
        invoice_id, status, _ = process_text(self.conn, sample("bad_total_invoice.txt"))
        self.assertEqual(status, "pending_review")
        self.assertEqual([r["id"] for r in review.pending(self.conn)], [invoice_id])

    def test_low_confidence_goes_to_review_even_if_no_rule_fails(self):
        invoice = {"invoice_number": "A", "date": "2026-11-05", "vendor": "V", "total": Decimal("10"),
                   "items": [], "confidence": 0.5}
        self.assertEqual(review.submit(self.conn, "x", invoice)[1], "pending_review")

    def test_reviewer_correction_approves_and_is_logged(self):
        invoice_id, _, _ = process_text(self.conn, sample("bad_total_invoice.txt"))
        with self.assertRaises(ValueError):                       # not fixed yet
            review.approve(self.conn, invoice_id, "meena")
        review.approve(self.conn, invoice_id, "meena", {"total": Decimal("118.00")})
        self.assertEqual(review.get(self.conn, invoice_id)["status"], "approved")
        trail = review.audit_trail(self.conn, invoice_id)
        self.assertEqual([t["action"] for t in trail], ["pending_review", "approved"])
        self.assertEqual(trail[1]["actor"], "meena")
        self.assertIn("150.00", trail[1]["detail"])               # what was changed is recorded

    def test_reject_is_logged(self):
        invoice_id, _, _ = process_text(self.conn, sample("bad_total_invoice.txt"))
        review.reject(self.conn, invoice_id, "meena", "duplicate invoice")
        self.assertEqual(review.audit_trail(self.conn, invoice_id)[-1]["detail"], "duplicate invoice")
        with self.assertRaises(ValueError):
            review.reject(self.conn, invoice_id, "meena", "again")

    def test_csv_export_contains_only_approved_invoices(self):
        process_text(self.conn, sample("good_invoice.txt"))                  # auto-approved
        bad_id, _, _ = process_text(self.conn, sample("bad_total_invoice.txt"))   # pending
        out = io.StringIO()
        review.export_csv(self.conn, out)
        self.assertIn("INV-1001", out.getvalue())
        self.assertNotIn("INV-2002", out.getvalue())
        review.approve(self.conn, bad_id, "meena", {"total": Decimal("118.00")})
        out = io.StringIO()
        review.export_csv(self.conn, out)
        self.assertIn("INV-2002", out.getvalue())

    def test_process_file_reads_text_files(self):
        _, status, _ = process_file(self.conn, os.path.join(ROOT, "samples", "good_invoice.txt"))
        self.assertEqual(status, "auto_approved")


if __name__ == "__main__":
    unittest.main()
