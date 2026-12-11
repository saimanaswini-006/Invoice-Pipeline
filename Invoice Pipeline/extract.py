"""Pull structured fields out of invoice text.

- RegexExtractor : works offline on one fixed invoice layout (see samples/). Used by the tests.
- LLMExtractor   : asks a language model for JSON. NOT TESTED against a real model (needs an API
                   key and internet). Whatever the model returns is validated like any other result.
"""
import json
import os
import re
import urllib.request
from decimal import Decimal, InvalidOperation

NUM = r"([\d,]+(?:\.\d+)?)"
FIELDS = ["invoice_number", "date", "vendor", "total", "items"]


def to_decimal(text):
    try:
        return Decimal(str(text).replace(",", ""))
    except InvalidOperation:
        return None


class RegexExtractor:
    def extract(self, text):
        def find(pattern):
            m = re.search(pattern, text, re.I | re.M)
            return m.group(1).strip() if m else None

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        vendor = lines[0] if lines and not re.match(r"invoice", lines[0], re.I) else None
        items = []
        for m in re.finditer(rf"^\s*(\d+)\s*x\s*(.+?)\s*@\s*{NUM}\s*=\s*{NUM}\s*$", text, re.I | re.M):
            items.append({"description": m.group(2), "qty": int(m.group(1)),
                          "unit_price": to_decimal(m.group(3)), "amount": to_decimal(m.group(4))})

        invoice = {
            "invoice_number": find(r"Invoice\s*(?:No|Number|#)\s*[:#]?\s*([A-Za-z0-9\-/]+)"),
            "date": find(r"Date\s*:\s*(\d{4}-\d{2}-\d{2})"),
            "vendor": vendor,
            "items": items,
            "subtotal": to_decimal(find(rf"Subtotal\s*:\s*{NUM}") or ""),
            "tax": to_decimal(find(rf"Tax[^:\n]*:\s*{NUM}") or ""),
            "total": to_decimal(find(rf"^\s*Total\s*:\s*{NUM}") or ""),
            "currency": find(r"Currency\s*:\s*([A-Z]{3})"),
        }
        found = sum(1 for f in FIELDS if invoice.get(f))
        invoice["confidence"] = found / len(FIELDS)
        return invoice


def parse_llm_json(reply):
    """Read the JSON object out of a model reply (it may add text or ```json fences).
    Returns a dict, or None if the reply has no valid JSON. Amounts become Decimals."""
    start, end = reply.find("{"), reply.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(reply[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    for key in ("subtotal", "tax", "total"):
        if data.get(key) is not None:
            data[key] = to_decimal(data[key])
    for item in data.get("items") or []:
        for key in ("unit_price", "amount"):
            if item.get(key) is not None:
                item[key] = to_decimal(item[key])
    data.setdefault("items", [])
    found = sum(1 for f in FIELDS if data.get(f))
    data["confidence"] = found / len(FIELDS)
    return data


PROMPT = (
    "Extract this invoice as JSON with the keys invoice_number, date (YYYY-MM-DD), vendor, "
    "items (list of {description, qty, unit_price, amount}), subtotal, tax, total, currency. "
    "Use null for anything that is not on the invoice. Reply with JSON only.\n\n"
)


class LLMExtractor:
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key=None, model=None, timeout=60):
        self.api_key = api_key or os.environ["ANTHROPIC_API_KEY"]
        self.model = model or os.environ["ANTHROPIC_MODEL"]
        self.timeout = timeout

    def extract(self, text):
        body = {"model": self.model, "max_tokens": 1000,
                "messages": [{"role": "user", "content": PROMPT + text}]}
        request = urllib.request.Request(
            self.URL, data=json.dumps(body).encode(), method="POST",
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            data = json.load(response)
        reply = "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")
        parsed = parse_llm_json(reply)
        return parsed if parsed is not None else {"items": [], "confidence": 0.0}   # goes to human review
