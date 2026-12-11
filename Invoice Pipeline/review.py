"""Review queue. Clean invoices are approved automatically; the rest wait for a person.
Every decision is written to an audit log."""
import csv
import json
import sqlite3
from datetime import datetime

from .validate import validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT NOT NULL,
    data       TEXT NOT NULL,           -- JSON of the extracted fields
    issues     TEXT NOT NULL,           -- JSON list of problems found
    status     TEXT NOT NULL CHECK (status IN ('auto_approved', 'pending_review', 'approved', 'rejected')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    action     TEXT NOT NULL,
    actor      TEXT NOT NULL,
    detail     TEXT,
    at         TEXT NOT NULL
);
"""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _log(conn, invoice_id, action, actor, detail=None):
    conn.execute("INSERT INTO audit_log (invoice_id, action, actor, detail, at) VALUES (?, ?, ?, ?, ?)",
                 (invoice_id, action, actor, detail, _now()))


def submit(conn, source, invoice, min_confidence=0.8):
    """Save an extracted invoice. Auto-approve only if it has no problems and high confidence."""
    issues = validate(invoice)
    clean = not issues and invoice.get("confidence", 0) >= min_confidence
    status = "auto_approved" if clean else "pending_review"
    with conn:
        cur = conn.execute(
            "INSERT INTO invoices (source, data, issues, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (source, json.dumps(invoice, default=str), json.dumps(issues), status, _now()))
        _log(conn, cur.lastrowid, status, "system", "; ".join(issues) or None)
    return cur.lastrowid, status, issues


def get(conn, invoice_id):
    row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["data"], result["issues"] = json.loads(row["data"]), json.loads(row["issues"])
    return result


def pending(conn):
    return [get(conn, r["id"]) for r in conn.execute(
        "SELECT id FROM invoices WHERE status = 'pending_review' ORDER BY id")]


def approve(conn, invoice_id, reviewer, corrections=None, force=False):
    """Apply the reviewer's corrections, check again, and approve.
    If problems remain the approval is refused, unless force=True (which is logged)."""
    record = get(conn, invoice_id)
    if record is None or record["status"] != "pending_review":
        raise ValueError("only an invoice waiting for review can be approved")
    data = dict(record["data"])
    changes = {k: (data.get(k), v) for k, v in (corrections or {}).items() if data.get(k) != v}
    data.update(corrections or {})
    issues = validate(data)
    if issues and not force:
        raise ValueError("still has problems: " + "; ".join(issues))
    with conn:
        conn.execute("UPDATE invoices SET data = ?, issues = ?, status = 'approved' WHERE id = ?",
                     (json.dumps(data, default=str), json.dumps(issues), invoice_id))
        detail = json.dumps(changes, default=str) if changes else None
        _log(conn, invoice_id, "approved_with_force" if issues else "approved", reviewer, detail)


def reject(conn, invoice_id, reviewer, reason):
    record = get(conn, invoice_id)
    if record is None or record["status"] != "pending_review":
        raise ValueError("only an invoice waiting for review can be rejected")
    with conn:
        conn.execute("UPDATE invoices SET status = 'rejected' WHERE id = ?", (invoice_id,))
        _log(conn, invoice_id, "rejected", reviewer, reason)


def audit_trail(conn, invoice_id):
    return [dict(r) for r in conn.execute(
        "SELECT action, actor, detail FROM audit_log WHERE invoice_id = ? ORDER BY id", (invoice_id,))]


def export_csv(conn, file):
    """Write approved invoices (automatic or reviewed) to a CSV file object."""
    writer = csv.writer(file)
    writer.writerow(["invoice_number", "date", "vendor", "total", "status"])
    for row in conn.execute("SELECT id FROM invoices WHERE status IN ('auto_approved', 'approved') ORDER BY id"):
        record = get(conn, row["id"])
        data = record["data"]
        writer.writerow([data.get("invoice_number"), data.get("date"), data.get("vendor"),
                         data.get("total"), record["status"]])
