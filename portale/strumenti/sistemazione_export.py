"""
Sistemazione di export (macro registrate di Ester Galassi)
==========================================================
Rifà nel portale due macro registrate con il registratore di Excel, che lavorano per posizione di colonna:

- **Paypal** (CTRL+MAIUSC+Y): l'export CSV di PayPal aperto in Excel finisce tutto nella colonna A; la macro
  lo divide sulle virgole (testo tra virgolette, formato "Generale") e cancella le colonne K:AE, poi L:N,
  poi M:BF. Restano le colonne originali 1-10, 32 e 36.
- **VENDITEECOMMERCE** (CTRL+MAIUSC+C): sposta l'intestazione di E1 in D1 (sovrascrivendo D1), cancella la
  riga 2, sposta di una colonna a destra le celle E:I della (nuova) riga 2 e cancella la colonna E.
  Raddrizza un export con la prima riga di dati sfasata di una colonna.

Il "Generale" di Excel in italiano trasforma in numeri e date i testi che lo sembrano: qui lo stesso
(1.234,56 -> 1234,56; 01/12/2026 -> data; 16:10:05 -> ora), ma i codici con lo zero iniziale restano testo.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from portale.file_excel import ErroreFile, apri

PAYPAL_COLONNE = list(range(1, 11)) + [32, 36]       # colonne originali che la macro lascia (1 = A)

_NUMERO = re.compile(r"^-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?$")
_DATA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_ORA = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


@dataclass
class Esito:
    righe: int = 0
    colonne: list = field(default_factory=list)         # intestazioni del risultato
    avvisi: list = field(default_factory=list)


def valore_generale(s):
    """Testo -> valore come il formato Generale di Excel in italiano (con i codici a zero iniziale come testo)."""
    if s is None:
        return None
    t = s.strip()
    if t == "":
        return None
    if _NUMERO.match(t):
        intero = t.lstrip("-").split(",")[0].replace(".", "")
        if len(intero) > 1 and intero.startswith("0"):
            return s                                     # codice con zero iniziale: resta testo
        n = float(t.replace(".", "").replace(",", "."))
        return int(n) if "," not in t and abs(n) < 1e15 else n
    m = _DATA.match(t)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return s
    m = _ORA.match(t)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        from datetime import time
        return time(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    return s


def _testo_csv(contenuto: bytes) -> str:
    for cod in ("utf-8-sig", "cp1252"):
        try:
            return contenuto.decode(cod)
        except UnicodeDecodeError:
            continue
    raise ErroreFile("Il file CSV non è leggibile (codifica sconosciuta).")


def _estensione(nome_file: str) -> str:
    return nome_file.lower().rsplit(".", 1)[-1] if "." in nome_file else ""


def _larghezze(ws, massimo=60):
    larg = {}
    for riga in ws.iter_rows():
        for c in riga:
            if c.value is not None:
                v = c.value.strftime("%d/%m/%Y") if isinstance(c.value, datetime) else str(c.value)
                larg[c.column] = max(larg.get(c.column, 0), len(v))
    for col, n in larg.items():
        ws.column_dimensions[get_column_letter(col)].width = min(massimo, max(8, n + 2))


def _salva(wb) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- PayPal

def _righe_paypal(contenuto: bytes, nome_file: str) -> list:
    """Righe del CSV PayPal: dal file .csv, oppure dalla colonna A di un file Excel (CSV aperto in Excel)."""
    est = _estensione(nome_file)
    if est == "csv":
        testo = _testo_csv(contenuto)
    else:
        wb = apri(contenuto, nome_file, sola_lettura=True)
        ws = wb.active
        testo = "\n".join("" if r[0] is None else str(r[0]) for r in ws.iter_rows(max_col=1, values_only=True))
    return [r for r in csv.reader(io.StringIO(testo), delimiter=",", quotechar='"')]


def paypal(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    righe = _righe_paypal(contenuto, nome_file)
    while righe and not any(x.strip() for x in righe[-1]):
        righe.pop()
    if not righe:
        raise ErroreFile("Il file è vuoto.")
    esito = Esito()
    n_col = max(len(r) for r in righe)
    if n_col < max(PAYPAL_COLONNE):
        esito.avvisi.append(f"Il file ha {n_col} colonne: la macro ne prevede almeno {max(PAYPAL_COLONNE)}. "
                            "Il formato dell'export PayPal potrebbe essere cambiato: controllare le colonne.")
    wb = Workbook()
    ws = wb.active
    ws.title = "Paypal"
    for i, r in enumerate(righe):
        scelte = [r[c - 1] if c - 1 < len(r) else None for c in PAYPAL_COLONNE]
        ws.append(scelte if i == 0 else [valore_generale(v) for v in scelte])
    for c in ws[1]:
        c.font = Font(bold=True)
    for riga in ws.iter_rows(min_row=2):
        for c in riga:
            if isinstance(c.value, datetime):
                c.number_format = "dd/mm/yyyy"
            elif hasattr(c.value, "hour") and not isinstance(c.value, datetime):
                c.number_format = "hh:mm:ss"
    _larghezze(ws)
    ws.freeze_panes = "A2"
    esito.righe = len(righe) - 1
    esito.colonne = [c.value for c in ws[1]]
    return _salva(wb), esito


# ---------------------------------------------------------------- vendite e-commerce

def _foglio_vendite(contenuto: bytes, nome_file: str):
    if _estensione(nome_file) == "csv":
        testo = _testo_csv(contenuto)
        try:
            dialetto = csv.Sniffer().sniff(testo[:5000], delimiters=";,\t")
        except csv.Error:
            dialetto = csv.excel
            dialetto.delimiter = ";"
        wb = Workbook()
        ws = wb.active
        for r in csv.reader(io.StringIO(testo), dialetto):
            ws.append([valore_generale(v) for v in r])
        return wb, ws
    wb = apri(contenuto, nome_file)
    return wb, wb.active


def vendite_ecommerce(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    wb, ws = _foglio_vendite(contenuto, nome_file)
    if ws.max_row < 2 or ws.max_column < 5:
        raise ErroreFile("Il foglio ha meno di 2 righe o di 5 colonne: non è l'export delle vendite e-commerce.")
    esito = Esito()
    # E1 -> D1 (taglia e incolla: sovrascrive D1, svuota E1)
    ws.move_range("E1", cols=-1)
    # cancella la riga 2
    ws.delete_rows(2)
    # E2:I2 -> F2:J2 (taglia e incolla una colonna a destra: sovrascrive J2)
    ws.move_range("E2:I2", cols=1)
    # cancella la colonna E
    ws.delete_cols(5)
    _larghezze(ws)
    esito.righe = max(0, ws.max_row - 1)
    esito.colonne = [c.value for c in ws[1]]
    return _salva(wb), esito


def nome_risultato(nome_file: str) -> str:
    """Nome del file scaricato: stessa base, estensione .xlsx (.xlsm resta .xlsm)."""
    base, _, est = nome_file.rpartition(".")
    if not base:
        return nome_file + ".xlsx"
    return nome_file if est.lower() in ("xlsx", "xlsm") else base + ".xlsx"
