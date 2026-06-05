import re
import pdfplumber
import pytesseract
from pdf2image import convert_from_path
from pathlib import Path

MIN_CHARS = 200  # mínimo de caracteres para considerar que pdfplumber extrajo bien el texto


def _clean(text: str) -> str:
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _extract_pdfplumber(pdf_path: str) -> str:
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    return _clean("\n".join(pages))


def _extract_tesseract(pdf_path: str) -> str:
    images = convert_from_path(pdf_path, dpi=300)
    pages = []
    for img in images:
        text = pytesseract.image_to_string(img, lang="spa", config="--psm 3")
        pages.append(text)
    return _clean("\n".join(pages))


def extract_text(pdf_path: str) -> str:
    try:
        text = _extract_pdfplumber(pdf_path)
        if len(text) >= MIN_CHARS:
            return text
    except Exception:
        pass
    return _extract_tesseract(pdf_path)
