"""
Salva come .atecod
==================
Rifà nel portale la macro SalvaAtecod (PERSONAL.XLSB del profilo condiviso b2b, PC VENDITA). Sul foglio attivo:
toglie la riga 1 (intestazioni), toglie le colonne da B a BA e salva come CSV di Excel (formato americano: virgola
come separatore, punto per i decimali, testo ANSI, righe CRLF) con il nome del file e l'estensione .atecod, che la
macro scriveva in C:\\AT98\\Import per caricarlo in Atelier. In pratica resta la colonna A: un codice per riga.

Come Excel: righe vuote in mezzo scritte vuote, valori con virgola o virgolette tra virgolette, numeri come li
mostra il formato della cella (generale, "0", "000…", testo). Le colonne oltre BA (rarissime) finiscono accanto alla
A, come nella macro, e si segnalano. La macro accettava solo .xlsx: qui anche .xlsm e .xls.

Verifica del 10/12/2026: stessi passi fatti fare a Excel via COM su un file di prova; uguali testi, righe vuote,
accentati e €, virgolette, zeri davanti, righe finali. Da PowerShell Excel salva però all'italiana (virgola
decimale, VERO, separatore ;) anche con Local:=False: per numeri decimali, VERO/FALSO e testi con la virgola vale il
formato americano che Microsoft documenta per le macro (SaveAs senza Local), non verificato con la macro stessa,
che scrive solo in C:\\AT98\\Import (intoccabile). Differenza voluta (11/12/2026): un codice numerico intero di più di
11 cifre (EAN scritto come numero) si scrive per intero; la macro lo scriveva come 8.00123E+12. Si segnala.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from openpyxl.utils import column_index_from_string

from portale.file_excel import ErroreFile, apri

ULTIMA_TOLTA = column_index_from_string("BA")
_ZERI = re.compile(r"^0+$")
_DECIMALI = re.compile(r"^0\.0+$")


@dataclass
class Esito:
    righe: int = 0
    voci: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)
    unita: str = "righe nel file .atecod"


def _scientifico(v: float) -> str:
    """1.23457E+15, 1E+11, 1E-10: come il formato generale di Excel quando il numero non sta in 11 caratteri."""
    m, e = f"{v:.5E}".split("E")
    m = m.rstrip("0").rstrip(".")
    return f"{m}E{e[0]}{int(e[1:]):02d}"


def generale(v) -> str:
    """Numero nel formato generale di Excel (al massimo 11 caratteri, poi notazione scientifica), col punto."""
    if isinstance(v, int) or float(v).is_integer():
        n = int(v)
        return str(n) if len(str(abs(n))) <= 11 else _scientifico(float(n))
    a = abs(v)
    if a >= 1e11 or a < 1e-9:
        return _scientifico(v)
    cifre_intere = len(str(int(a)))
    t = f"{a:.{max(0, 10 - cifre_intere)}f}".rstrip("0").rstrip(".")
    if t in ("0", ""):
        return _scientifico(v)
    return ("-" if v < 0 else "") + t


def lungo_intero(v) -> bool:
    """Numero intero di più di 11 cifre (un EAN scritto come numero): Excel lo scriverebbe come 8.00123E+12."""
    return not isinstance(v, bool) and isinstance(v, (int, float)) and float(v).is_integer() \
        and len(str(abs(int(v)))) > 11


def _numero(v, formato: str):
    """Testo del numero come lo scrive il CSV di Excel salvato da una macro (formato americano).
    Differenza voluta: gli interi lunghi (EAN) si scrivono per intero, la macro li scriveva come 8.00123E+12
    e Atelier non li riconosceva (proposta accettata l'11/12/2026)."""
    f = (formato or "General").strip()
    if lungo_intero(v) and not _DECIMALI.match(f):
        return str(int(v))
    if _ZERI.match(f):                                       # "0", "000000": intero con zeri davanti
        return str(round(v)).zfill(len(f)) if v >= 0 else "-" + str(round(-v)).zfill(len(f))
    if _DECIMALI.match(f):                                   # "0.00"
        return f"{v:.{len(f) - 2}f}"
    return generale(v)


def testo_cella(cella) -> tuple[str, bool]:
    """(testo, formato non gestito) di una cella, come la scrive Excel nel CSV."""
    v = cella.value
    if v is None:
        return "", False
    if isinstance(v, bool):
        return ("TRUE" if v else "FALSE"), False
    if isinstance(v, (int, float)):
        f = cella.number_format or "General"
        gestito = f in ("General", "@") or bool(_ZERI.match(f)) or bool(_DECIMALI.match(f))
        return _numero(v, f if gestito else "General"), not gestito
    if isinstance(v, (dt.datetime, dt.date)):                # Excel scrive la data col formato della cella:
        return f"{v.month}/{v.day}/{v.year}", True           # caso raro in un elenco di codici, si segnala
    return str(v), False


def _campo(t: str) -> str:
    if any(c in t for c in ',"\n\r'):
        return '"' + t.replace('"', '""') + '"'
    return t


def elabora(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    wb = apri(contenuto, nome_file)
    ws = wb.active
    esito = Esito()
    colonne = [1] + list(range(ULTIMA_TOLTA + 1, ws.max_column + 1))
    righe, non_gestiti, oltre, interi, imprecisi = [], 0, 0, [], []
    for r in range(2, ws.max_row + 1):                       # la riga 1 si toglie
        campi = []
        for c in colonne:
            t, strano = testo_cella(ws.cell(r, c))
            non_gestiti += strano
            oltre += c > 1 and t != ""
            v = ws.cell(r, c).value
            if lungo_intero(v):
                interi.append(f"riga {r}")
                if len(t) > 15:                              # oltre 15 cifre Excel ha già perso le ultime
                    imprecisi.append(f"riga {r}")
            campi.append(t)
        righe.append(campi)
    while righe and not any(righe[-1]):                      # come Excel: niente righe vuote in fondo
        righe.pop()
    while len(colonne) > 1 and not any(rr[-1] for rr in righe):
        colonne.pop()
        righe = [rr[:-1] for rr in righe]
    if not righe:
        raise ErroreFile(f"Nel foglio '{ws.title}' non ci sono codici nella colonna A dalla riga 2.")
    testo = "".join(",".join(_campo(t) for t in rr) + "\r\n" for rr in righe)
    dati = testo.encode("cp1252", errors="replace")
    persi = sum(1 for ch in testo if ch.encode("cp1252", errors="replace") == b"?" and ch != "?")
    esito.righe = len(righe)
    vuote = sum(1 for rr in righe if not any(rr))
    esito.voci = [("Foglio", ws.title), ("Intestazione tolta (riga 1)", ws.cell(1, 1).value or "(vuota)"),
                  ("Righe nel file .atecod", len(righe))]
    if vuote:
        esito.avvisi.append(f"{vuote} righe vuote in mezzo all'elenco: scritte vuote, come faceva la macro.")
    if oltre:
        esito.avvisi.append(f"{oltre} celle oltre la colonna BA: finite accanto alla colonna A (separate da "
                            "virgola), come nella macro. Controllare il file.")
    if non_gestiti:
        esito.avvisi.append(f"{non_gestiti} date o numeri con un formato particolare (scritti in formato "
                            "generale): controllare che i codici siano giusti.")
    if interi:
        esito.avvisi.append(f"{len(interi)} codici numerici con più di 11 cifre (EAN scritti come numero) scritti per "
                            "intero: la macro li scriveva come 8.00123E+12 e Atelier non li riconosceva. "
                            + ", ".join(interi[:15]))
    if imprecisi:
        esito.avvisi.append(f"{len(imprecisi)} codici numerici con più di 15 cifre: Excel ne ha già perso le ultime "
                            "cifre quando sono stati scritti come numero. Vanno riscritti come testo nel file di "
                            "partenza. " + ", ".join(imprecisi[:15]))
    if persi:
        esito.avvisi.append(f"{persi} caratteri non scrivibili nel file (fuori dal set Windows) sostituiti con '?', "
                            "come in Excel.")
    return dati, esito


def nome_risultato(nome_file: str) -> str:
    base = nome_file.rpartition(".")[0] or nome_file
    return base + ".atecod"
