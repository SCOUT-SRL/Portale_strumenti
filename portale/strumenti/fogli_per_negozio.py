"""
Fogli per negozio
=================
Rifà nel portale la macro CreaFogliPerNegozio_ver_2e0 (componente Macro_marca). Sul foglio attivo del file:

1. sistema i nomi dei negozi nelle colonne con intestazione "Da" e "A" (riga 1, maiuscole e minuscole uguali):
   toglie gli spazi all'inizio e alla fine, scrive in maiuscolo e sostituisce i nomi dell'elenco in config.yaml
   (strumenti.fogli_per_negozio.nomi_negozi; se manca, l'elenco NOMI della macro: REGGIO -> REGGIO EMILIA,
   PISA2 -> PISA, ...); senza la colonna "A" sistema solo "Da", come la macro;
2. per ogni negozio della colonna "DA" (nell'ordine in cui compare) crea in fondo al file un foglio con il suo nome
   (se c'è già lo rifà) con la riga 1 e le righe di quel negozio, foto comprese, adattando le larghezze delle colonne;
   la colonna "FOTO", se c'è, tiene la larghezza del foglio di partenza;
3. toglie il filtro dal foglio di partenza.

Differenze volute: un nome di negozio non ammesso come nome di foglio (caratteri : \\ / ? * [ ] o più di 31) è
sistemato e segnalato (la macro si fermava con un errore); il foglio di partenza non si cancella mai, anche se ha il
nome di un negozio; le formule copiate si adattano alla nuova posizione come in Excel.
"""

from __future__ import annotations

import copy
import io
import re
from dataclasses import dataclass, field

from openpyxl.drawing.image import Image as XlImage
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter as L

from portale.file_excel import ErroreFile, apri

NOMI = {"REGGIOEMILIA": "REGGIO EMILIA", "REGGIO": "REGGIO EMILIA", "CAGLIARI2": "CAGLIARI", "IMOLA2": "IMOLA",
        "LIVORNO2": "LIVORNO", "LUCCA2": "LUCCA", "PARMA2": "PARMA", "PERUGIA2": "PERUGIA", "PIACENZA2": "PIACENZA",
        "PISA2": "PISA", "PISTOIA2": "PISTOIA", "PONTEDERA2": "PONTEDERA", "SIENA2": "SIENA"}
_VIETATI = re.compile(r"[\[\]:*?/\\]")


@dataclass
class Esito:
    righe: int = 0
    voci: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)
    unita: str = "righe copiate"


def _colonna(ws, nome: str) -> int | None:
    """Prima cella della riga 1 uguale a `nome` (cella intera, maiuscole e minuscole uguali), come Trova di Excel."""
    for c in ws[1]:
        if isinstance(c.value, str) and c.value.casefold() == nome.casefold():
            return c.column
    return None


def _ultima(ws, col: int) -> int:
    for r in range(ws.max_row, 0, -1):
        if ws.cell(r, col).value not in (None, ""):
            return r
    return 1


def prepara_nomi(nomi: dict | None) -> dict:
    """Elenco delle sostituzioni dalla configurazione (strumenti.fogli_per_negozio.nomi_negozi), con chiavi e
    valori senza spazi ai lati e in maiuscolo come le celle sistemate. Senza elenco in configurazione: NOMI."""
    if nomi is None:
        return NOMI
    return {str(k).strip(" ").upper(): str(v).strip(" ").upper() for k, v in nomi.items() if k is not None}


def sistema_nomi(ws, col: int, nomi: dict | None = None) -> int:
    """Spazi, maiuscole e nomi dell'elenco nella colonna `col` dalla riga 2. -> celle cambiate."""
    elenco = NOMI if nomi is None else nomi
    cambiate = 0
    for r in range(2, _ultima(ws, col) + 1):
        c = ws.cell(r, col)
        if isinstance(c.value, str) and c.value != "":
            nuovo = c.value.strip(" ").upper()
            nuovo = elenco.get(nuovo, nuovo)
            if nuovo != c.value:
                c.value = nuovo
                cambiate += 1
    return cambiate


def _testo_cella(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _nome_foglio(nome: str) -> str:
    return _VIETATI.sub("_", nome).strip("'")[:31] or "_"


def _copia_riga(src, dst, r_src: int, r_dst: int, valori=None) -> None:
    """Copia una riga con i formati. `valori` (foglio letto con i valori calcolati): le formule diventano valori,
    come fa Excel quando si copiano righe non vicine (la macro copia le righe filtrate)."""
    for c in src[r_src]:
        if c.value is None and not c.has_style:
            continue
        d = dst.cell(r_dst, c.column)
        v = c.value
        if valori is not None and isinstance(v, str) and v.startswith("="):
            calcolato = valori.cell(r_src, c.column).value
            if calcolato is not None:
                v = calcolato
        if isinstance(v, str) and v.startswith("=") and r_src != r_dst:
            try:
                v = Translator(v, origin=c.coordinate).translate_formula(d.coordinate)
            except Exception:  # noqa: BLE001 - formula non traducibile: si copia com'è
                pass
        d.value = v
        if c.has_style:
            d._style = copy.copy(c._style)
        if c.hyperlink:
            d.hyperlink = copy.copy(c.hyperlink)
    h = src.row_dimensions[r_src].height
    if h is not None:
        dst.row_dimensions[r_dst].height = h


def _fissa_immagini(ws) -> None:
    """openpyxl chiude il dato di un'immagine letta dal file dopo averlo usato una volta: lo si tiene in memoria
    così le immagini si possono copiare e il foglio di partenza si salva con le sue."""
    for img in ws._images:
        img.ref = io.BytesIO(img._data())


def _copia_immagini(src, dst, righe: dict) -> int:
    """Copia le immagini ancorate alle righe copiate (`righe`: riga di partenza -> riga nuova, da 1)."""
    n = 0
    for img in src._images:
        a = img.anchor
        da = getattr(a, "_from", None)
        if da is None or (da.row + 1) not in righe:
            continue
        nuova = XlImage(io.BytesIO(img.ref.getvalue()))
        nuova.width, nuova.height = img.width, img.height
        anc = copy.deepcopy(a)
        delta = righe[da.row + 1] - (da.row + 1)
        anc._from.row += delta
        if getattr(anc, "to", None) is not None:
            anc.to.row += delta
        nuova.anchor = anc
        dst.add_image(nuova)
        n += 1
    return n


def _larghezza_testo(t: str) -> float:
    """Larghezza in caratteri di Excel (Calibri 11), tarata su Adatta larghezza: maiuscole più larghe delle minuscole."""
    w = 0.0
    for ch in t:
        if ch.isupper():
            w += 1.15
        elif ch.isdigit():
            w += 0.95
        elif ch.islower():
            w += 0.85
        elif ch == " ":
            w += 0.45
        else:
            w += 0.6
    return w + 0.8


def _larghezze(dst, col_foto: int | None, larghezza_foto) -> None:
    """Come Adatta larghezza colonne di Excel (stima dal testo), poi la colonna FOTO come nel foglio di partenza."""
    massimi: dict = {}
    for riga in dst.iter_rows():
        for c in riga:
            if c.value not in (None, ""):
                t = _testo_cella(c.value)
                if t.startswith("="):
                    continue                       # formula: il valore non si conosce, si lascia com'è
                lungh = max(_larghezza_testo(x) for x in t.split("\n"))
                massimi[c.column] = max(massimi.get(c.column, 0), lungh)
    for col, lungh in massimi.items():
        dst.column_dimensions[L(col)].width = round(min(max(lungh, 2), 100), 2)
    if col_foto:
        dst.column_dimensions[L(col_foto)].width = larghezza_foto


def elabora(contenuto: bytes, nome_file: str, nomi: dict | None = None) -> tuple[bytes, Esito]:
    """`nomi`: sostituzioni dei nomi dei negozi già preparate con prepara_nomi (None = elenco NOMI)."""
    wb = apri(contenuto, nome_file)
    ws = wb.active
    col_da = _colonna(ws, "Da")
    if col_da is None:
        raise ErroreFile(f"La colonna 'DA' non è stata trovata nella riga 1 del foglio '{ws.title}'. Impossibile "
                         "procedere.")
    esito = Esito()
    cambiate = sistema_nomi(ws, col_da, nomi)
    col_a = _colonna(ws, "A")
    if col_a is None:
        esito.avvisi.append("La colonna con intestazione 'A' non è stata trovata: sistemata solo la colonna 'Da'.")
    else:
        cambiate += sistema_nomi(ws, col_a, nomi)
    ultima = _ultima(ws, col_da)
    if ultima < 2:
        raise ErroreFile("Nessun dato da elaborare trovato sotto l'intestazione (colonna 'DA' vuota).")
    negozi: list = []
    for r in range(2, ultima + 1):
        v = ws.cell(r, col_da).value
        if v is not None and _testo_cella(v).strip(" ") != "" and v not in negozi:
            negozi.append(v)
    col_foto = _colonna(ws, "FOTO")
    larghezza_foto = None
    if col_foto:
        dim = ws.column_dimensions.get(L(col_foto))
        larghezza_foto = dim.width if dim is not None and dim.width else ws.sheet_format.defaultColWidth or 8.43
    fogli, righe_tot, foto_tot = [], 0, 0
    _fissa_immagini(ws)
    valori = apri(contenuto, nome_file, sola_lettura=True)[ws.title]     # valori calcolati salvati da Excel
    for neg in negozi:
        nome = _testo_cella(neg)
        titolo = _nome_foglio(nome)
        if titolo != nome:
            esito.avvisi.append(f"Il negozio '{nome}' non va bene come nome di foglio: foglio '{titolo}'.")
        for altro in list(wb.worksheets):
            if altro is not ws and altro.title.casefold() == titolo.casefold():
                wb.remove(altro)                       # c'era già (macro rilanciata): si rifà
        if titolo.casefold() == ws.title.casefold():
            titolo = _nome_foglio(titolo[:29] + " 2")
            esito.avvisi.append(f"Il foglio di partenza si chiama come il negozio '{nome}': foglio '{titolo}'.")
        dst = wb.create_sheet(titolo)
        _copia_riga(ws, dst, 1, 1)
        chiave = nome.casefold()
        sue = [r for r in range(2, ultima + 1) if _testo_cella(ws.cell(r, col_da).value).casefold() == chiave]
        vicine = sue == list(range(sue[0], sue[-1] + 1))
        mappa = {}
        for r_dst, r in enumerate(sue, start=2):
            _copia_riga(ws, dst, r, r_dst, None if vicine else valori)
            mappa[r] = r_dst
        foto_tot += _copia_immagini(ws, dst, mappa)
        _larghezze(dst, col_foto, larghezza_foto)
        fogli.append(f"{titolo} ({len(mappa)})")
        righe_tot += len(mappa)
    ws.auto_filter.ref = None
    wb.active = wb.worksheets.index(ws)
    buf = io.BytesIO()
    wb.save(buf)
    esito.righe = righe_tot
    esito.voci = [("Foglio di partenza", ws.title), ("Fogli per negozio", len(fogli)), ("Righe copiate", righe_tot),
                  ("Foto copiate", foto_tot), ("Nomi di negozio sistemati (Da/A)", cambiate),
                  ("Fogli creati", ", ".join(fogli))]
    return buf.getvalue(), esito


def nome_risultato(nome_file: str) -> str:
    """Stesso nome del file caricato (la macro lavorava sul file aperto); .xls diventa .xlsx."""
    return nome_file[:-4] + ".xlsx" if nome_file.lower().endswith(".xls") else nome_file
