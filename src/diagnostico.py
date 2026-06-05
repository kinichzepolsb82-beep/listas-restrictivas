import sys
sys.path.insert(0, "/app/src")
from pdf_reader import extract_text
from pathlib import Path

for pdf in sorted(Path("/app/Pdf").rglob("*.pdf")):
    print(f"\n{'='*60}")
    print(f"ARCHIVO: {pdf.name}")
    print(f"{'='*60}")
    text = extract_text(str(pdf))
    print(text[:4000])
    print(f"\n[Total caracteres: {len(text)}]")
