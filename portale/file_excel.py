"""Apertura dei file Excel caricati dagli utenti, comune a tutti gli strumenti (.xlsx, .xlsm, .xls)."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from portale import xls


class ErroreFile(Exception):
    """Il file non si può elaborare: il messaggio è per l'utente."""


def apri(contenuto: bytes, nome_file: str, sola_lettura: bool = False):
    est = nome_file.lower().rsplit(".", 1)[-1] if "." in nome_file else ""
    if est == "xls":
        try:
            return xls.converti(contenuto)
        except xls.ErroreXls as e:
            raise ErroreFile("Il file .xls non si legge come file Excel 97-2003 (a volte i programmi salvano "
                             "come .xls file che non lo sono): aprirlo in Excel, salvarlo come .xlsx e "
                             f"ricaricarlo. Dettaglio: {e}") from e
    if est not in ("xlsx", "xlsm"):
        raise ErroreFile("Caricare un file Excel .xlsx, .xlsm o .xls.")
    try:
        return load_workbook(io.BytesIO(contenuto), keep_vba=(est == "xlsm" and not sola_lettura),
                             data_only=sola_lettura)
    except Exception as e:  # noqa: BLE001 - qualsiasi file illeggibile
        raise ErroreFile(f"Il file non si apre come file Excel ({type(e).__name__}).") from e


def nome_intestazione(v) -> str:
    """Nome di colonna confrontabile: maiuscolo, senza spazi. None -> ''."""
    return str(v).strip().upper().replace(" ", "") if v is not None else ""
