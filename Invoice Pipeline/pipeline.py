import os

from . import review
from .extract import RegexExtractor


def process_text(conn, text, source="text", extractor=None):
    """Extract -> validate -> auto-approve or send to human review. Returns (id, status, issues)."""
    invoice = (extractor or RegexExtractor()).extract(text)
    return review.submit(conn, source, invoice)


def process_file(conn, path, extractor=None):
    """.txt files are read directly; images go through OCR (not tested here)."""
    if path.lower().endswith(".txt"):
        with open(path) as f:
            text = f.read()
    else:
        from .ocr import image_to_text
        text = image_to_text(path)
    return process_text(conn, text, source=os.path.basename(path), extractor=extractor)
