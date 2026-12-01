"""Foto dentro un foglio Excel con openpyxl: misure di righe e colonne in pixel, immagini ridotte
e ancorate a due celle ("sposta e ridimensiona con le celle", come la macro: seguono ordinamenti e filtri)."""

from __future__ import annotations

import io

from openpyxl.drawing.image import Image as XlImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.utils import get_column_letter

EMU_PER_PX = 9525
PX_PER_CM = 96 / 2.54
PX_PER_PT = 96 / 72
LARGHEZZA_COLONNA_STD = 8.43      # caratteri, colonna mai ridimensionata
ALTEZZA_RIGA_STD = 15.0           # punti
RISOLUZIONE = 2                   # la foto si salva al doppio della misura a video: nitida anche con lo zoom


def px_colonna(ws, col: int) -> int:
    """Larghezza in pixel della colonna (formula di Excel per il carattere Calibri 11)."""
    dim = ws.column_dimensions.get(get_column_letter(col))
    larg = dim.width if dim is not None and dim.width else (ws.sheet_format.defaultColWidth or LARGHEZZA_COLONNA_STD)
    return int(larg * 7 + 5)


def pt_riga(ws, row: int) -> float:
    dim = ws.row_dimensions.get(row)
    if dim is not None and dim.height:
        return float(dim.height)
    return float(ws.sheet_format.defaultRowHeight or ALTEZZA_RIGA_STD)


def px_riga(ws, row: int) -> float:
    return pt_riga(ws, row) * PX_PER_PT


def _marcatore(ws, col: int, row: int, x_px: float, y_px: float) -> AnchorMarker:
    """Punto a x_px/y_px dall'angolo in alto a sinistra della cella (col,row): scorre colonne e righe."""
    while x_px >= px_colonna(ws, col):
        x_px -= px_colonna(ws, col)
        col += 1
    while y_px >= px_riga(ws, row):
        y_px -= px_riga(ws, row)
        row += 1
    return AnchorMarker(col=col - 1, colOff=int(x_px * EMU_PER_PX), row=row - 1, rowOff=int(y_px * EMU_PER_PX))


def apri_foto(percorso: str):
    """Immagine PIL della foto, o None se il file non c'e' o non si apre."""
    from PIL import Image
    try:
        with Image.open(percorso) as im:
            im.load()
            return im.convert("RGB") if im.mode not in ("RGB", "L") else im.copy()
    except (OSError, ValueError):
        return None


def misura(foto, altezza_px: float, larghezza_max_px: float | None = None) -> tuple[float, float]:
    """Larghezza e altezza a video mantenendo le proporzioni: prima l'altezza, poi il limite di larghezza."""
    w0, h0 = foto.size
    h = altezza_px
    w = w0 * h / h0
    if larghezza_max_px and w > larghezza_max_px:
        w = larghezza_max_px
        h = h0 * w / w0
    return w, h


def inserisci(ws, foto, col: int, row: int, x_px: float, y_px: float, w_px: float, h_px: float) -> None:
    """Aggiunge la foto (ridotta) con l'angolo a x_px/y_px dalla cella (col,row), grande w_px x h_px."""
    from PIL import Image
    piccola = foto.copy()
    piccola.thumbnail((max(1, int(w_px * RISOLUZIONE)), max(1, int(h_px * RISOLUZIONE))), Image.LANCZOS)
    buf = io.BytesIO()
    piccola.save(buf, format="JPEG", quality=85)
    buf.seek(0)
    img = XlImage(buf)
    img.width, img.height = w_px, h_px
    da = _marcatore(ws, col, row, max(0.0, x_px), max(0.0, y_px))
    a = _marcatore(ws, col, row, max(0.0, x_px) + w_px, max(0.0, y_px) + h_px)
    img.anchor = TwoCellAnchor(editAs="twoCell", _from=da, to=a)
    ws.add_image(img)
