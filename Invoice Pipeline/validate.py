"""Check an extracted invoice. Returns a list of problems (empty list = looks fine)."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

CENT = Decimal("0.01")


def _d(value):
    try:
        return Decimal(str(value)).quantize(CENT)
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate(invoice):
    issues = []
    for field in ("invoice_number", "date", "vendor", "total"):
        if invoice.get(field) in (None, ""):
            issues.append(f"missing {field}")

    if invoice.get("date"):
        try:
            datetime.strptime(invoice["date"], "%Y-%m-%d")
        except ValueError:
            issues.append("date is not a valid YYYY-MM-DD date")

    total, subtotal = _d(invoice.get("total")), _d(invoice.get("subtotal"))
    tax = _d(invoice.get("tax")) if invoice.get("tax") is not None else Decimal("0.00")
    if total is not None and total < 0:
        issues.append("total is negative")

    line_sum = Decimal("0.00")
    for n, item in enumerate(invoice.get("items") or [], 1):
        qty, price, amount = item.get("qty"), _d(item.get("unit_price")), _d(item.get("amount"))
        if qty is None or price is None or amount is None:
            issues.append(f"line {n} is incomplete")
            continue
        if _d(qty * price) != amount:
            issues.append(f"line {n}: {qty} x {price} is not {amount}")
        line_sum += amount

    has_items = bool(invoice.get("items"))
    if subtotal is not None and has_items and subtotal != line_sum:
        issues.append(f"subtotal {subtotal} does not match the lines ({line_sum})")
    base = subtotal if subtotal is not None else (line_sum if has_items else None)
    if total is not None and base is not None and tax is not None and total != base + tax:
        issues.append(f"total {total} does not equal {base} + tax {tax}")
    return issues
