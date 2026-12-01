"""
File .xls (Excel 97-2003) convertiti in cartella di lavoro openpyxl
===================================================================
openpyxl legge solo .xlsx/.xlsm: i .xls si leggono con xlrd (con i formati) e si ricopiano in una
cartella nuova, foglio per foglio: valori, date, formati numerici, carattere (grassetto, corsivo,
sottolineato, dimensione, colore), colore di sfondo, allineamento e testo a capo, larghezza delle
colonne, altezza delle righe, celle unite. Non si ricopiano bordi, immagini, grafici, commenti,
formule (resta il valore calcolato) e convalide. Il risultato si scarica come .xlsx.
"""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_ORIZZONTALE = {1: "left", 2: "center", 3: "right", 4: "fill", 5: "justify", 6: "centerContinuous",
                7: "distributed"}
_VERTICALE = {0: "top", 1: "center", 2: "bottom", 3: "justify", 4: "distributed"}


class ErroreXls(Exception):
    pass


def _rgb(book, indice):
    rgb = book.colour_map.get(indice) if indice is not None else None
    return "FF%02X%02X%02X" % rgb if rgb else None


def _cache_stili(book):
    """XF -> (formato numerico, Font, Fill, Alignment), calcolati una volta per cartella."""
    out = {}
    for i, xf in enumerate(book.xf_list):
        fmt = book.format_map.get(xf.format_key)
        formato = fmt.format_str if fmt and fmt.format_str and fmt.format_str != "General" else None
        f = book.font_list[xf.font_index]
        colore = _rgb(book, f.colour_index)
        font = Font(name=f.name or None, sz=f.height / 20 if f.height else None, b=bool(f.bold),
                    i=bool(f.italic), u="single" if f.underline_type else None,
                    color=colore if colore and colore != "FF000000" else None)
        bg = xf.background
        sfondo = _rgb(book, bg.pattern_colour_index) if bg.fill_pattern == 1 else None
        fill = PatternFill("solid", fgColor=sfondo) if sfondo and sfondo != "FFFFFFFF" else None
        al = xf.alignment
        allin = Alignment(horizontal=_ORIZZONTALE.get(al.hor_align), vertical=_VERTICALE.get(al.vert_align),
                          wrap_text=bool(al.text_wrapped) or None)
        out[i] = (formato, font, fill, allin)
    return out


def converti(contenuto: bytes):
    """Cartella openpyxl dal contenuto di un file .xls. ErroreXls se non è un vero .xls."""
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=contenuto, formatting_info=True, on_demand=False)
    except xlrd.XLRDError as e:
        raise ErroreXls(str(e)) from e
    except Exception as e:  # noqa: BLE001 - file rovinato o di altro tipo
        raise ErroreXls(f"{type(e).__name__}: {e}") from e
    stili = _cache_stili(book)
    wb = Workbook()
    wb.remove(wb.active)
    for sh in book.sheets():
        ws = wb.create_sheet(sh.name[:31] or f"Foglio{len(wb.sheetnames) + 1}")
        for r in range(sh.nrows):
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_EMPTY:
                    continue
                v = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        v = xlrd.xldate.xldate_as_datetime(v, book.datemode)
                    except (ValueError, OverflowError):
                        pass
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    v = bool(v)
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    v = xlrd.error_text_from_code.get(v, "#ERR")
                elif cell.ctype == xlrd.XL_CELL_BLANK:
                    v = None
                dest = ws.cell(r + 1, c + 1, v)
                stile = stili.get(cell.xf_index)
                if stile:
                    formato, font, fill, allin = stile
                    if formato:
                        dest.number_format = formato
                    dest.font = font
                    if fill:
                        dest.fill = fill
                    dest.alignment = allin
        for c, info in sh.colinfo_map.items():
            if info.width:
                ws.column_dimensions[get_column_letter(c + 1)].width = round(info.width / 256, 2)
            if info.hidden:
                ws.column_dimensions[get_column_letter(c + 1)].hidden = True
        for r, info in sh.rowinfo_map.items():
            if info.has_default_height == 0 and info.height:
                ws.row_dimensions[r + 1].height = info.height / 20
            if info.hidden:
                ws.row_dimensions[r + 1].hidden = True
        for r1, r2, c1, c2 in sh.merged_cells:
            ws.merge_cells(start_row=r1 + 1, end_row=r2, start_column=c1 + 1, end_column=c2)
    if not wb.sheetnames:
        raise ErroreXls("nessun foglio")
    # foglio attivo: quello mostrato all'apertura (WINDOW2 "sheet_visible" in xlrd)
    attivo = next((i for i, sh in enumerate(book.sheets()) if getattr(sh, "sheet_visible", 0)), 0)
    wb.active = attivo
    return wb


def nome_xlsx(nome_file: str) -> str:
    """'ordine.xls' -> 'ordine.xlsx'; gli altri nomi restano uguali."""
    return nome_file[:-4] + ".xlsx" if nome_file.lower().endswith(".xls") else nome_file
