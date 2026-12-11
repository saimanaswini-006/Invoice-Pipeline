"""Turn a scanned invoice (image) into text. NOT TESTED here: it needs the Tesseract program
installed on your computer plus:  pip install pillow pytesseract
The rest of the pipeline works on plain text, so it is tested without OCR."""


def image_to_text(path):
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        raise RuntimeError("OCR needs: pip install pillow pytesseract, and the Tesseract program installed")
    return pytesseract.image_to_string(Image.open(path))
