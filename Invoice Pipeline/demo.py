import io
import os
from decimal import Decimal

from invoices import review
from invoices.pipeline import process_file

here = os.path.dirname(__file__)
conn = review.connect()
for name in ("good_invoice.txt", "bad_total_invoice.txt"):
    invoice_id, status, issues = process_file(conn, os.path.join(here, "samples", name))
    print(f"{name}: {status}", issues or "")

waiting = review.pending(conn)
print("Waiting for a person:", [(r["id"], r["issues"]) for r in waiting])
review.approve(conn, waiting[0]["id"], "meena", {"total": Decimal("118.00")})
print("Audit trail:", review.audit_trail(conn, waiting[0]["id"]))
out = io.StringIO()
review.export_csv(conn, out)
print(out.getvalue())
