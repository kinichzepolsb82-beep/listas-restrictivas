"""Generación del archivo Excel con formato visual corporativo."""

from pathlib import Path
from typing import List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from models import TerceroRow

HEADER_COLOR = "2E6DA4"
ROW_COLOR = "BDD7EE"

COLUMNS = ["TIPO DOC", "DOCUMENTO", "NOMBRE", "CARGO", "N.C", "SITUACIÓN"]
COL_WIDTHS = [12, 22, 44, 36, 16, 46]
CENTER_COLS = {1, 2, 5}


def _fill(color: str) -> PatternFill:
    return PatternFill(start_color=color, end_color=color, fill_type="solid")


def _border() -> Border:
    side = Side(style="thin", color="FFFFFF")
    return Border(left=side, right=side, top=side, bottom=side)


def write_excel(rows: List[TerceroRow], output_path: Path) -> Path:
    """
    Genera un Excel formateado con los terceros extraídos.

    Args:
        rows: Lista de TerceroRow a escribir.
        output_path: Ruta de destino del archivo .xlsx.

    Returns:
        La misma ruta de destino confirmando que se escribió.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Listas Restrictivas"

    header_fill = _fill(HEADER_COLOR)
    row_fill = _fill(ROW_COLOR)
    border = _border()
    header_font = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
    data_font = Font(name="Calibri", size=10, color="000000")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    # Cabecera
    for col_idx, (col_name, col_width) in enumerate(zip(COLUMNS, COL_WIDTHS), start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center
        cell.border = border
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width
    ws.row_dimensions[1].height = 22

    # Filas de datos
    for row_idx, t in enumerate(rows, start=2):
        values = [t.tipo_doc, t.documento, t.nombre, t.cargo, t.nc, t.situacion]
        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.fill = row_fill
            cell.font = data_font
            cell.border = border
            cell.alignment = center if col_idx in CENTER_COLS else left
        ws.row_dimensions[row_idx].height = 18

    ws.freeze_panes = "A2"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path
