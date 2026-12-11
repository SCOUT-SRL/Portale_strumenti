"""
Compatta intestazione
=====================
Rifà nel portale la macro Compatta_righe_intestazione (componente Macro_marca). Sul foglio attivo di un export di
Atelier con l'intestazione su più righe (le taglie di ogni tabella nelle righe sopra le etichette):

1. trova la cella "Evidence" (cella intera, maiuscole e minuscole uguali): la sua riga è quella delle etichette;
2. per ogni colonna dopo "Evidence", fino all'ultima usata nelle righe di intestazione, unisce dall'alto in basso i
   valori delle righe sopra (spazi ai lati tolti, celle vuote saltate) con un a capo e li scrive nella riga delle
   etichette; se sopra non c'è niente l'etichetta resta com'è (la macro la svuotava: differenza voluta, 10/12/2026);
3. toglie le righe sopra: le etichette diventano la riga 1, in grassetto, testo a capo, centrato in verticale
   (l'altezza la adatta Excel all'apertura).

Come la macro (verificato facendola girare in Excel): un valore unico che è un numero intero o con il punto ("21",
"01", " 3 ", "1.5", "-3") diventa un numero; un numero con decimali scritto come numero diventa testo con la
virgola (10,5); VERO/FALSO diventano "Vero"/"Falso".
Differenze volute: "1/2" resta testo (la macro lo trasformava nella data 2 gennaio) e una data resta "gg/mm/aaaa"
(la macro scambiava giorno e mese); celle con errore (#N/D...) lette come testo (la macro si fermava).
"""

from __future__ import annotations

import copy
import datetime as dt
import io
import re
from dataclasses import dataclass, field

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter as L

from portale.file_excel import ErroreFile, apri

ETICHETTA_CHIAVE = "Evidence"
SEPARATORE = "\n"
_INTERO = re.compile(r"[+-]?\d+")
_DECIMALE = re.compile(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?")


@dataclass
class Esito:
    righe: int = 0
    voci: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)
    unita: str = "colonne di intestazione"


def _cstr(v) -> str:
    """Testo del valore come CStr di VBA con le impostazioni italiane."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Vero" if v else "Falso"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v).replace(".", ",")
    if isinstance(v, dt.datetime):
        if v.time() == dt.time(0):
            return v.strftime("%d/%m/%Y")
        return v.strftime("%d/%m/%Y %H:%M:%S")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, dt.time):
        return v.strftime("%H:%M:%S")
    return str(v)


def valore_cella(testo: str):
    """Come Excel scrive il testo assegnato a una cella dalla macro: numeri riconosciuti, il resto testo."""
    if testo == "":
        return None
    if _INTERO.fullmatch(testo):
        return int(testo)
    if _DECIMALE.fullmatch(testo):
        n = float(testo)
        return int(n) if n.is_integer() and abs(n) < 1e15 else n
    return testo


def trova_chiave(ws):
    """Prima cella "Evidence" cercando per righe da B1, con A1 per ultima (come Trova di Excel)."""
    chiave = ETICHETTA_CHIAVE.casefold()
    a1 = None
    for riga in ws.iter_rows():
        for c in riga:
            if isinstance(c.value, str) and c.value.casefold() == chiave:
                if c.row == 1 and c.column == 1:
                    a1 = c
                    continue
                return c
    return a1


def _ultima_colonna(ws, riga: int) -> int:
    ultima = 0
    for c in ws[riga]:
        if c.value not in (None, ""):
            ultima = c.column
    return ultima


def _sposta_righe(ws, k: int) -> list:
    """Dopo ws.delete_rows(1, k): righe (altezze), unioni, immagini, blocco riquadri e filtro come in Excel.
    -> avvisi per ciò che non si sposta."""
    avvisi = []
    dims = {r: d for r, d in ws.row_dimensions.items()}
    ws.row_dimensions.clear()
    for r, d in sorted(dims.items()):
        if r > k:
            nuova = copy.copy(d)
            nuova.index = r - k
            ws.row_dimensions[r - k] = nuova
    for m in list(ws.merged_cells.ranges):
        ws.merged_cells.remove(m)
        if m.min_row > k:
            m.shift(row_shift=-k)
            ws.merged_cells.add(m)
    for img in list(ws._images):
        da = getattr(img.anchor, "_from", None)
        if da is None:
            continue
        if da.row < k:
            ws._images.remove(img)
            continue
        da.row -= k
        a = getattr(img.anchor, "to", None)
        if a is not None:
            a.row -= k
    if ws.freeze_panes:
        col = re.match(r"[A-Z]+", ws.freeze_panes).group(0)
        riga = int(ws.freeze_panes[len(col):])
        ws.freeze_panes = None if riga - k <= 1 and col == "A" else f"{col}{max(1, riga - k)}"
    if ws.auto_filter.ref:
        m = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", ws.auto_filter.ref)
        if m and int(m.group(2)) > k:
            ws.auto_filter.ref = f"{m.group(1)}{int(m.group(2)) - k}:{m.group(3)}{int(m.group(4)) - k}"
        else:
            ws.auto_filter.ref = None
    formule = sum(1 for riga in ws.iter_rows() for c in riga if c.data_type == "f")
    if formule:
        avvisi.append(f"Il foglio ha {formule} formule: i riferimenti non sono stati spostati, controllarle.")
    if len(ws.conditional_formatting) or ws.data_validations.dataValidation:
        avvisi.append("Il foglio ha formattazioni condizionali o convalide dei dati: non sono state spostate.")
    return avvisi


def elabora(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    wb = apri(contenuto, nome_file)
    ws = wb.active
    chiave = trova_chiave(ws)
    if chiave is None:
        raise ErroreFile(f"Non ho trovato l'etichetta \"{ETICHETTA_CHIAVE}\" nel foglio '{ws.title}': impossibile "
                         "individuare l'intestazione.")
    riga_et, col_ev = chiave.row, chiave.column
    if riga_et == 1:
        raise ErroreFile("L'intestazione è già su una sola riga (riga 1): niente da fare.")
    ultima = max([col_ev] + [_ultima_colonna(ws, r) for r in range(1, riga_et + 1)])
    esito = Esito()
    cambiate, tenute, errori = [], [], 0
    for c in range(col_ev + 1, ultima + 1):
        parti = []
        for r in range(1, riga_et):
            cella = ws.cell(r, c)
            errori += cella.data_type == "e"
            v = _cstr(cella.value).strip(" ")
            if v:
                parti.append(v)
        if not parti:                   # niente sopra: l'etichetta resta (la macro la svuotava; proposta accettata)
            if ws.cell(riga_et, c).value not in (None, ""):
                tenute.append(f"{L(c)} '{_cstr(ws.cell(riga_et, c).value)}'")
            continue
        nuovo = valore_cella(SEPARATORE.join(parti))
        dest = ws.cell(riga_et, c)
        if dest.value not in (None, "") and dest.value != nuovo:
            cambiate.append(f"{L(c)}: '{_cstr(dest.value)}' → '{_cstr(nuovo)}'")
        dest.value = nuovo
    k = riga_et - 1
    ws.delete_rows(1, k)
    esito.avvisi += _sposta_righe(ws, k)
    rd = ws.row_dimensions[1]
    rd.ht = None          # altezza adattata da Excel all'apertura, come dopo la macro (openpyxl non distingue
    #                       le altezze scelte a mano da quelle adattate)
    rd.font = Font(b=True)
    rd.alignment = Alignment(wrap_text=True, vertical="center")
    # celle già presenti nella riga 1 (anche vuote): le altre prendono il formato della riga, come in Excel
    for cella in [c for (r, _), c in sorted(ws._cells.items()) if r == 1]:
        f = copy.copy(cella.font)
        f.b = True
        cella.font = f
        a = copy.copy(cella.alignment)
        a.wrap_text, a.vertical = True, "center"
        cella.alignment = a
    if cambiate:
        esito.avvisi.append(f"{len(cambiate)} etichette della riga {riga_et} sostituite dall'unione delle righe sopra "
                            "(come la macro): " + "; ".join(cambiate[:15]) + (" …" if len(cambiate) > 15 else ""))
    if tenute:
        esito.avvisi.append(f"{len(tenute)} etichette senza niente sopra lasciate com'erano (la macro le svuotava): "
                            + ", ".join(tenute[:15]) + (" …" if len(tenute) > 15 else ""))
    if errori:
        esito.avvisi.append(f"{errori} celle di intestazione con un errore (#N/D…) unite come testo.")
    esito.righe = ultima - col_ev
    esito.voci = [("Foglio", ws.title), ("Riga delle etichette (ora riga 1)", riga_et),
                  ("Righe di intestazione tolte", k), ("Colonne unite (dopo Evidence)", esito.righe)]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), esito


def nome_risultato(nome_file: str) -> str:
    """Stesso nome del file caricato (la macro lavorava sul file aperto); .xls diventa .xlsx."""
    return nome_file[:-4] + ".xlsx" if nome_file.lower().endswith(".xls") else nome_file
