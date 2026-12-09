"""
Riepilogo ordine fornitore
==========================
Rifà nel portale la macro Riepilogo_ordine (versione 1.2 del 05/02/2021). Nel file ordine (un foglio per
fascia: A, B, ...; intestazioni in riga 20, dati dalla riga 21; tracciato FOTO, N. ORDINE, DATA DELIVERY,
MODELLO, VARIANTE, STAGIONE, GRUPPO, SETTORE, DESCRIZIONE, COLORE, COLORE SUPER, TESSUTO, COMPOSIZIONE,
TIPOLOGIA TAGLIA, 27 colonne taglia, TOT_Q, ACQ., VEN., TOT_P nelle colonne A:AS) crea il foglio "Riepilogo":
per ogni riga del foglio NEGOZI (AZIENDA, NEGOZI, FASCIA, CONSEGNA) le righe del foglio della sua fascia,
con azienda e consegna, una dopo l'altra.

Colonne del Riepilogo (ricavate ripetendo gli inserimenti, i tagli e le cancellazioni di colonne della macro):
A FOTO (formula =MODELLO&VARIANTE), B N. ORDINE, C DATA DOCUMENTO (la data della prima riga per tutte, come la
macro), D DATA EVASIONE, E STAGIONE, F SETTORE, G GRUPPO, H MODELLO, I VARIANTE, J COLORE, K DESCRIZIONE,
L TESSUTO, M AZIENDA, N NEGOZIO (vi finisce la CONSEGNA del foglio NEGOZI, come nella macro), O TIPOLOGIA TAGLIA,
P:AP le 27 taglie (intestazione "."), AQ TOT_Q, AR ACQ., AS % SCONTO (=$F$9, lo sconto del riquadro INFO
FORNITORE copiato in E7:F10), AT PREZZO ACQUISTO NETTO (=ROUND(ACQ*(1-SCONTO),2)), AU VEN., AV TOT_P.
Nome "Database" sulla tabella da A20.

Differenze: i valori delle righe copiate sono quelli calcolati nel file (le formule dei fogli fascia non si
ricopiano: Excel le spostava aggiustandole); formattazione ricopiata cella per cella in modo semplificato;
nomi dei fogli INFO FORNITORE e NEGOZI senza distinzione di maiuscole; fascia inesistente segnalata (la macro
si fermava con un errore). Il file si scarica con il Riepilogo aggiunto (un Riepilogo già presente si
sostituisce, come la macro).
"""

from __future__ import annotations

import io
from copy import copy
from dataclasses import dataclass, field

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from portale.file_excel import ErroreFile, apri

RIGA_INTEST, PRIMA_RIGA = 20, 21
SORGENTE = [get_column_letter(c) for c in range(2, 46)]          # B:AS dei fogli fascia
NUOVE = {"AZIENDA", "NEGOZIO", "FOTO", "DATA DOCUMENTO", "% SCONTO", "PREZZO ACQUISTO NETTO"}


def colonne_riepilogo() -> list:
    """Colonne finali: lettera della colonna del foglio fascia, oppure il nome di una colonna nuova.
    Stessa sequenza di operazioni della macro."""
    c = list(SORGENTE)                       # copia di B1:AS20 in A1 del Riepilogo
    c.insert(11, "AZIENDA")                  # inserisci colonna L
    c.insert(12, "NEGOZIO")                  # inserisci colonna M
    c.insert(0, "FOTO")                      # inserisci colonna A
    c.insert(2, "DATA DOCUMENTO")            # inserisci colonna C
    for da, a in ((6, 4), (8, 5), (8, 6), (10, 9)):   # taglia G->E, I->F, I->G, K->J
        c.insert(a, c.pop(da))
    del c[11]                                # cancella L (COLORE SUPER)
    c[13] = ("NEGOZIO", c[14])               # O1:O19 copiate in N1:N19 ...
    del c[14]                                # ... e cancella O (COMPOSIZIONE)
    c.insert(44, "% SCONTO")                 # inserisci AS:AT
    c.insert(45, "PREZZO ACQUISTO NETTO")
    return c


@dataclass
class Esito:
    righe: int = 0
    avvisi: list = field(default_factory=list)
    voci: list = field(default_factory=list)


def _foglio(wb, nome):
    return next((w for w in wb.worksheets if w.title.strip().upper() == nome.upper()), None)


def _vuota(v) -> bool:
    return v is None or (isinstance(v, str) and v == "")


def _righe_fascia(ws) -> int:
    """Righe del foglio fascia come la macro: da D21 in giù finché MODELLO è pieno (1 se D22 è vuota)."""
    if _vuota(ws.cell(PRIMA_RIGA + 1, 4).value):
        return 1
    n = PRIMA_RIGA
    while not _vuota(ws.cell(n + 1, 4).value):
        n += 1
    return n - PRIMA_RIGA + 1


def _fine_contigua(ws, col: int, da: int) -> int:
    """Come Range(cella).End(xlDown): ultima riga piena contigua dalla riga `da`."""
    r = da
    while not _vuota(ws.cell(r + 1, col).value):
        r += 1
    return r


def _stile(dest, src):
    if src is not None and src.has_style:
        dest._style = copy(src._style)


def elabora(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    wb = apri(contenuto, nome_file)
    wbv = apri(contenuto, nome_file, sola_lettura=True)      # valori calcolati
    info, negozi, a = _foglio(wb, "INFO FORNITORE"), _foglio(wb, "NEGOZI"), _foglio(wb, "A")
    if info is None:
        raise ErroreFile("Non è presente il foglio INFO FORNITORE.")
    if negozi is None:
        raise ErroreFile("Non è presente il foglio NEGOZI.")
    if a is None:
        raise ErroreFile("Non è presente il foglio A (la prima fascia).")
    if _vuota(a.cell(PRIMA_RIGA, 4).value):
        raise ErroreFile("È necessaria la presenza del modello in tutte le righe dell'ordine (D21 del foglio A è vuota).")

    vecchio = _foglio(wb, "Riepilogo")
    if vecchio is not None:
        wb.remove(vecchio)
    ws = wb.create_sheet("Riepilogo", wb.sheetnames.index(negozi.title) + 1)
    av, esito = wbv[a.title], Esito()
    colonne = colonne_riepilogo()
    idx = {k: i + 1 for i, k in enumerate(colonne) if isinstance(k, str)}
    idx["NEGOZIO"] = 14

    # intestazione (righe 1-20) dal foglio A
    for j, k in enumerate(colonne, 1):
        src_col = k[1] if isinstance(k, tuple) else (k if k not in NUOVE else None)
        for r in range(1, RIGA_INTEST + 1):
            if src_col is None and r == RIGA_INTEST:
                continue
            if src_col is None:
                continue
            if isinstance(k, tuple) and r == RIGA_INTEST:
                continue
            s = a[f"{src_col}{r}"]
            d = ws.cell(r, j, av[f"{src_col}{r}"].value)
            _stile(d, s)
    for nome, testo in (("AZIENDA", "AZIENDA"), ("NEGOZIO", "NEGOZIO"), ("FOTO", "FOTO"),
                        ("DATA DOCUMENTO", "DATA DOCUMENTO"), ("% SCONTO", "% SCONTO"),
                        ("PREZZO ACQUISTO NETTO", "PREZZO ACQUISTO NETTO")):
        c = ws.cell(RIGA_INTEST, idx[nome], testo)
        _stile(c, a["B20"])
    ws.cell(RIGA_INTEST, 4).value = "DATA EVASIONE"
    for j in range(column_index_from_string("P"), column_index_from_string("AP") + 1):
        ws.cell(RIGA_INTEST, j).value = "."

    # righe: per ogni negozio le righe della sua fascia, una dopo l'altra
    r_dest, mancanti, n_negozi = PRIMA_RIGA, [], 0
    rn = 2
    while not _vuota(negozi.cell(rn, 1).value):
        azienda, consegna = (wbv[negozi.title].cell(rn, c).value for c in (1, 4))
        fascia = wbv[negozi.title].cell(rn, 3).value
        if isinstance(fascia, float) and fascia.is_integer():
            fascia = int(fascia)
        fs = _foglio(wb, str(fascia).strip()) if fascia is not None else None
        if fs is None:
            mancanti.append(f"riga {rn} del foglio NEGOZI: fascia '{fascia}' senza foglio")
            rn += 1
            continue
        fv = wbv[fs.title]
        n = _righe_fascia(fs)
        for i in range(n):
            rs = PRIMA_RIGA + i
            for j, k in enumerate(colonne, 1):
                if isinstance(k, tuple) or k in ("AZIENDA", "NEGOZIO"):
                    v = azienda if k == "AZIENDA" else consegna
                    d = ws.cell(r_dest, j, v)
                    _stile(d, fs[f"L{rs}"])
                elif k not in NUOVE:
                    d = ws.cell(r_dest, j, fv[f"{k}{rs}"].value)
                    _stile(d, fs[f"{k}{rs}"])
            r_dest += 1
        n_negozi += 1
        rn += 1
    ultima = r_dest - 1
    if ultima < PRIMA_RIGA:
        raise ErroreFile("Nessuna riga copiata: controllare il foglio NEGOZI (fasce) e i fogli fascia.")

    # colonne calcolate dalla macro
    col = idx  # nomi delle colonne nuove -> numero
    h, i_ = get_column_letter(colonne.index("D") + 1), get_column_letter(colonne.index("E") + 1)   # MODELLO, VARIANTE
    for r in range(PRIMA_RIGA, _fine_contigua(ws, colonne.index("D") + 1, PRIMA_RIGA) + 1):
        c = ws.cell(r, col["FOTO"], f"={h}{r}&{i_}{r}")
        _stile(c, ws.cell(r, 2))
    data_doc = ws.cell(PRIMA_RIGA, 4).value               # D21 (DATA EVASIONE della prima riga) per tutte
    for r in range(PRIMA_RIGA, _fine_contigua(ws, colonne.index("F") + 1, PRIMA_RIGA) + 1):   # fino a STAGIONE
        c = ws.cell(r, col["DATA DOCUMENTO"], data_doc)
        _stile(c, ws.cell(PRIMA_RIGA, 4))
    acq = get_column_letter(colonne.index("AQ") + 1)          # ACQ.
    sconto = get_column_letter(col["% SCONTO"])
    for r in range(PRIMA_RIGA, _fine_contigua(ws, colonne.index("AQ") + 1, PRIMA_RIGA) + 1):
        ws.cell(r, col["% SCONTO"], "=$F$9")
    for r in range(PRIMA_RIGA, _fine_contigua(ws, colonne.index("AR") + 1, PRIMA_RIGA) + 1):   # fino a VEN.
        ws.cell(r, col["PREZZO ACQUISTO NETTO"], f"=ROUND({acq}{r}*(1-{sconto}{r}),2)")

    # riquadro INFO FORNITORE A1:B4 in E7:F10
    iv = wbv[info.title]
    for dr in range(4):
        for dc in range(2):
            d = ws.cell(7 + dr, 5 + dc, iv.cell(1 + dr, 1 + dc).value)
            _stile(d, info.cell(1 + dr, 1 + dc))

    # larghezze (Adatta di Excel, approssimato) e nome "Database"
    for j in list(range(1, 16)) + [col["% SCONTO"], col["PREZZO ACQUISTO NETTO"]]:
        lung = max((len(str(ws.cell(r, j).value)) for r in range(RIGA_INTEST, ultima + 1)
                    if ws.cell(r, j).value is not None and not str(ws.cell(r, j).value).startswith("=")), default=8)
        ws.column_dimensions[get_column_letter(j)].width = min(50, max(8, lung + 2))
    ultima_col = len(colonne)
    fine_db = _fine_contigua(ws, ultima_col, RIGA_INTEST)
    rif = f"Riepilogo!$A${RIGA_INTEST}:${get_column_letter(ultima_col)}${fine_db}"
    if "Database" in wb.defined_names:
        del wb.defined_names["Database"]
    wb.defined_names["Database"] = DefinedName("Database", attr_text=rif)
    wb.active = wb.sheetnames.index("Riepilogo")
    for w in wb.worksheets:
        w.sheet_view.tabSelected = w.title == "Riepilogo"

    esito.righe = ultima - PRIMA_RIGA + 1
    esito.voci = [("Negozi del foglio NEGOZI", n_negozi), ("Righe nel Riepilogo", esito.righe)]
    if mancanti:
        esito.avvisi.append("Righe del foglio NEGOZI saltate: " + "; ".join(mancanti))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), esito


def nome_risultato(nome_file: str) -> str:
    base, _, est = nome_file.rpartition(".")
    return nome_file if est.lower() in ("xlsx", "xlsm") else (base or nome_file) + ".xlsx"
