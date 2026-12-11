# Invoice extraction pipeline for accountants

OCR -> extraction -> validation -> human review -> export.

## How it works
1. `ocr.py` turns a scanned invoice into text (needs Tesseract; not tested here).
2. `extract.py` pulls out the fields. `RegexExtractor` handles one fixed layout offline.
   `LLMExtractor` asks a language model for JSON (not tested against a real model).
3. `validate.py` checks the numbers: each line (qty x price = amount), the subtotal, and
   total = subtotal + tax, plus missing fields and bad dates. Model output is never trusted
   without this step.
4. `review.py` auto-approves clean invoices with high confidence; everything else waits
   in a queue. A reviewer corrects and approves, or rejects. Every decision goes in an audit log.
5. `export_csv` writes only approved invoices.

## What is and is not tested
- Tested: extraction on the sample layout, JSON parsing of model replies, all validation
  rules, auto-approval, the review queue, the audit log and the CSV export.
- NOT tested: real OCR and the real model call. Real invoices have many layouts, so measure
  accuracy on your own set of invoices before you quote any number.

## Run
    python demo.py
    python -m unittest discover -s tests -v      # or: python -m pytest -q
