import sys
from pathlib import Path

from pdf_reader import extract_text
from entity_extractor import detect_document_type, extract_terceros, deduplicate
from excel_writer import create_excel

PDF_DIR    = Path("/app/Pdf")
OUTPUT_DIR = Path("/app/output")


def process_contraparte(folder: Path) -> None:
    name = folder.name
    print(f"\n[{name}]")

    pdfs = sorted(folder.glob("*.pdf")) + sorted(folder.glob("*.PDF"))
    if not pdfs:
        print("  Sin PDFs.")
        return

    all_terceros = []
    for pdf in pdfs:
        print(f"  Leyendo: {pdf.name}")
        try:
            text     = extract_text(str(pdf))
            doc_type = detect_document_type(text, pdf.name)
            terceros = extract_terceros(text, doc_type)
            print(f"    Tipo: {doc_type} | Terceros: {len(terceros)}")
            all_terceros.extend(terceros)
        except Exception as e:
            print(f"    ERROR en {pdf.name}: {e}")

    if not all_terceros:
        print("  Sin terceros extraídos.")
        return

    final = deduplicate(all_terceros)
    output_path = OUTPUT_DIR / f"lista - {name}.xlsx"
    create_excel(final, str(output_path))


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not PDF_DIR.exists():
        print(f"Error: carpeta {PDF_DIR} no encontrada.")
        sys.exit(1)

    folders = [d for d in sorted(PDF_DIR.iterdir()) if d.is_dir()]
    if not folders:
        print("No se encontraron carpetas en Pdf/")
        sys.exit(1)

    print(f"Procesando {len(folders)} contraparte(s)...\n")
    for folder in folders:
        process_contraparte(folder)

    print("\nListo.")


if __name__ == "__main__":
    main()
