"""
Prospetto saldi
===============
Rifà nel portale la macro AggiornaProspettoSaldi (che chiudeva il file e lanciava sincronizza_saldi.py sul PC,
con Python installato e la password digitata). Il FILE DEI SALDI si carica, il portale legge la vista
Viste_di_servizio.dbo.Prospetto_Esistenze (col controllo del carico) e restituisce `<nome>_aggiornato`:

- la riga di ogni ModelloVariante presente nella vista prende i valori delle colonne aggiornate (esistenze,
  ordinato, vendite e date, elenco in config.yaml);
- un ModelloVariante del file che non è più nella vista ha le esistenze a 0 e le date vuote;
- un ModelloVariante della vista che non è nel file si aggiunge in fondo, in ordine di codice, con il formato
  dell'ultima riga, tutte le colonne che hanno lo stesso nome nella vista e le formule delle colonne calcolate
  (stessa formula sulle ultime due righe); la tabella Excel e il filtro si allargano alle righe nuove.

Colonne riconosciute per nome nella riga 1 (maiuscole e spazi ai lati indifferenti, vale la prima se ripetuta).
Se il file o la vista non hanno una colonna attesa ci si ferma senza scrivere nulla. Il collegamento del file alla
query (tabella "da query" di Excel) si toglie, come faceva lo script: Excel altrimenti segnala il file come rovinato.
Le colonne scritte a mano restano come sono.
"""

from __future__ import annotations

import copy
import datetime as dt
import decimal
import io
from dataclasses import dataclass, field

from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter as L
from openpyxl.utils import range_boundaries

from portale.file_excel import ErroreFile, apri

CHIAVE = "ModelloVariante"
ESISTENZE = ["Esi_Tot", "Scout_e_Unic", "Outlet", "Affiliati", "ORDINI 27PE",
             "VEND.SCOUT-UNIC DAL 01-04-26", "VEND.TOT DAL 01-04-26"]
DATE = ["DATA LAST ACQ"]
ELENCO_MAX = 30


@dataclass
class Regole:
    """Colonne aggiornate dalla vista: `esistenze` (0 se il ModelloVariante non c'è più) e `date` (vuote)."""
    chiave: str = CHIAVE
    esistenze: list = field(default_factory=lambda: list(ESISTENZE))
    date: list = field(default_factory=lambda: list(DATE))

    @classmethod
    def da_config(cls, regola: dict | None) -> "Regole":
        r = regola or {}
        esistenze, date = r.get("colonne_esistenze"), r.get("colonne_data")      # elenco vuoto = nessuna colonna
        return cls(chiave=r.get("colonna_chiave") or CHIAVE,
                   esistenze=list(ESISTENZE if esistenze is None else esistenze),
                   date=list(DATE if date is None else date))

    @property
    def aggiornate(self) -> list:
        return self.esistenze + self.date


@dataclass
class Esito:
    righe: int = 0
    voci: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)
    unita: str = "righe nel file"
    modifiche: list = field(default_factory=list)   # (ModelloVariante, tipo, riga, colonna, vecchio, nuovo)


@dataclass
class FileSaldi:
    wb: object
    ws: object
    colonne: dict          # nome normalizzato -> colonna (prima occorrenza)
    righe: dict            # ModelloVariante -> [righe]
    ultima: int            # ultima riga con un ModelloVariante
    avvisi: list


def norm(nome) -> str:
    return "" if nome is None else str(nome).strip().casefold()


def _chiave(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _elenco(voci) -> str:
    voci = list(voci)
    return ", ".join(voci[:ELENCO_MAX]) + (f" … (altri {len(voci) - ELENCO_MAX})" if len(voci) > ELENCO_MAX else "")


def leggi_file(contenuto: bytes, nome_file: str, regole: Regole) -> FileSaldi:
    """Apre il FILE DEI SALDI e controlla le colonne. Errore per l'utente se manca qualcosa."""
    wb = apri(contenuto, nome_file)
    chiave = norm(regole.chiave)
    if len(wb.worksheets) == 1:
        ws = wb.worksheets[0]
    else:
        ws = next((w for w in wb.worksheets if any(norm(c.value) == chiave for c in w[1])), None)
        if ws is None:
            raise ErroreFile(f"Nessun foglio ha la colonna '{regole.chiave}' nella riga 1.")
    colonne = {}
    for c in ws[1]:
        n = norm(c.value)
        if n and n not in colonne:
            colonne[n] = c.column
    mancanti = [n for n in [regole.chiave] + regole.aggiornate if norm(n) not in colonne]
    if mancanti:
        raise ErroreFile(f"Nel foglio '{ws.title}' mancano le colonne: {', '.join(mancanti)}. Le intestazioni vanno "
                         "nella riga 1, con gli stessi nomi della vista Prospetto_Esistenze.")
    col_k = colonne[chiave]
    righe, ultima = {}, 1
    for r in range(2, ws.max_row + 1):
        k = _chiave(ws.cell(r, col_k).value)
        if k:
            righe.setdefault(k, []).append(r)
            ultima = r
    if not righe:
        raise ErroreFile(f"Il foglio '{ws.title}' non ha righe con il {regole.chiave}.")
    avvisi = []
    doppi = [k for k, rr in righe.items() if len(rr) > 1]
    if doppi:
        avvisi.append(f"{len(doppi)} ModelliVariante ripetuti nel file: aggiornate tutte le loro righe. "
                      + _elenco(doppi))
    return FileSaldi(wb, ws, colonne, righe, ultima, avvisi)


def _valore(v):
    """Valore della vista come si scrive in Excel."""
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, str) and v.strip() == "":
        return None
    return v


def _uguali(a, b) -> bool:
    """Valore del file e valore nuovo sono la stessa cosa (vuoti, numeri uguali, testi uguali)."""
    vuoto = lambda x: x is None or (isinstance(x, str) and x.strip() == "")  # noqa: E731
    if vuoto(a) or vuoto(b):
        return vuoto(a) and vuoto(b)
    if isinstance(a, (dt.date, dt.datetime)) or isinstance(b, (dt.date, dt.datetime)):
        return a == b
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _formula_calcolata(ws, riga: int, col: int):
    """Formula della colonna se le ultime due righe hanno la stessa formula (colonna calcolata)."""
    if riga < 3:
        return None
    v, sopra = ws.cell(riga, col).value, ws.cell(riga - 1, col).value
    if not (isinstance(v, str) and v.startswith("=") and isinstance(sopra, str) and sopra.startswith("=")):
        return None
    try:
        if Translator(sopra, origin=f"{L(col)}{riga - 1}").translate_formula(f"{L(col)}{riga}") != v:
            return None
    except Exception:  # noqa: BLE001 - formula non traducibile: non si copia
        return None
    return v


def _copia_stile(da, a) -> None:
    if da.has_style:
        a._style = copy.copy(da._style)


def _allarga(ws, ultima_prima: int, ultima_dopo: int) -> list:
    """Tabelle e filtro che finivano sull'ultima riga arrivano fino alle righe nuove."""
    avvisi = []

    def allargato(ref):
        c1, r1, c2, r2 = range_boundaries(ref)
        return f"{L(c1)}{r1}:{L(c2)}{ultima_dopo}" if r2 == ultima_prima else None

    for t in ws.tables.values():
        nuovo = allargato(t.ref)
        if not nuovo:
            continue
        if t.totalsRowCount:
            avvisi.append(f"La tabella '{t.displayName}' ha la riga dei totali: non allargata alle righe nuove.")
            continue
        t.ref = nuovo
        if t.autoFilter is not None:
            t.autoFilter.ref = nuovo
    if ws.auto_filter.ref:
        nuovo = allargato(ws.auto_filter.ref)
        if nuovo:
            ws.auto_filter.ref = nuovo
    return avvisi


def _scollega_query(wb) -> bool:
    """Toglie il collegamento alla query esterna (openpyxl non salva la sua parte: Excel lo darebbe rovinato)."""
    tolto = False
    for ws in wb.worksheets:
        for t in ws.tables.values():
            if t.tableType == "queryTable":
                t.tableType = None
                tolto = True
            for c in t.tableColumns:
                if c.queryTableFieldId is not None:
                    c.queryTableFieldId = None
                    tolto = True
        for nome in [n for n in ws.defined_names if n.startswith("ExternalData")]:
            del ws.defined_names[nome]
    for nome in [n for n in wb.defined_names if n.startswith("ExternalData")]:
        del wb.defined_names[nome]
    return tolto


def aggiorna(fs: FileSaldi, righe_vista: list, regole: Regole) -> Esito:
    """Applica la vista al file letto (in memoria)."""
    esito = Esito(avvisi=list(fs.avvisi))
    if not righe_vista:
        raise ErroreFile("La vista Prospetto_Esistenze non ha restituito righe: file non aggiornato. Avvisare l'IT.")
    nomi_vista = {norm(n): n for n in righe_vista[0]}
    mancanti = [n for n in [regole.chiave] + regole.aggiornate if norm(n) not in nomi_vista]
    if mancanti:
        raise ErroreFile(f"La vista Prospetto_Esistenze non ha le colonne: {', '.join(mancanti)}. Vista e "
                         "configurazione del portale vanno cambiate insieme: avvisare l'IT.")
    k_vista = nomi_vista[norm(regole.chiave)]
    vista, doppi = {}, 0
    for r in righe_vista:
        k = _chiave(r.get(k_vista))
        if not k:
            continue
        if k in vista:
            doppi += 1
            continue
        vista[k] = {norm(n): _valore(v) for n, v in r.items()}
    if doppi:
        esito.avvisi.append(f"{doppi} righe della vista con un ModelloVariante ripetuto: tenuta la prima.")

    ws, col = fs.ws, fs.colonne
    esistenze = {norm(n) for n in regole.esistenze}
    aggiornate = [norm(n) for n in regole.aggiornate]

    def nuovo_valore(n, riga_vista):
        v = riga_vista.get(n)
        if v is None:
            return 0 if n in esistenze else None
        return v

    intest = {n: ws.cell(1, c).value for n, c in col.items()}
    modificate, invariate = 0, 0
    for k in sorted(set(fs.righe) & set(vista)):
        cambiata = False
        for r in fs.righe[k]:
            for n in aggiornate:
                cella = ws.cell(r, col[n])
                v = nuovo_valore(n, vista[k])
                if not _uguali(cella.value, v):
                    esito.modifiche.append((k, "Aggiornata", r, intest[n], cella.value, v))
                    cella.value = v
                    cambiata = True
        modificate += cambiata
        invariate += not cambiata

    tolte = sorted(set(fs.righe) - set(vista))
    for k in tolte:
        for r in fs.righe[k]:
            for n in aggiornate:
                cella = ws.cell(r, col[n])
                v = 0 if n in esistenze else None
                if not _uguali(cella.value, v):
                    esito.modifiche.append((k, "Azzerata", r, intest[n], cella.value, v))
                cella.value = v

    nuove = sorted(set(vista) - set(fs.righe))
    modello = fs.ultima
    formule = {c: f for c in col.values() if (f := _formula_calcolata(ws, modello, c))}
    riga = modello
    for k in nuove:
        riga += 1
        for n, c in col.items():
            dest = ws.cell(riga, c)
            _copia_stile(ws.cell(modello, c), dest)
            if n == norm(regole.chiave):
                dest.value = k
            elif n in vista[k]:
                dest.value = nuovo_valore(n, vista[k])
            elif c in formule:
                dest.value = Translator(formule[c], origin=f"{L(c)}{modello}").translate_formula(f"{L(c)}{riga}")
            if n in aggiornate:
                esito.modifiche.append((k, "Aggiunta", riga, intest[n], None, dest.value))
        if ws.row_dimensions[modello].height is not None:
            ws.row_dimensions[riga].height = ws.row_dimensions[modello].height
    if nuove:
        esito.avvisi += _allarga(ws, modello, riga)
    if _scollega_query(fs.wb):
        esito.avvisi.append("Il file era collegato alla query del gestionale: collegamento tolto, come faceva lo "
                            "script (il file si aggiorna da qui, non con \"Aggiorna tutto\" di Excel).")
    senza_nome = [n for n in nomi_vista if n not in col]
    if tolte:
        esito.avvisi.append(f"{len(tolte)} ModelliVariante non più nella vista: esistenze a 0 e date vuote. "
                            + _elenco(tolte))
    if nuove:
        esito.avvisi.append(f"{len(nuove)} ModelliVariante nuovi aggiunti in fondo: " + _elenco(nuove))
    esito.righe = sum(len(v) for v in fs.righe.values()) + len(nuove)
    esito.voci = [("Foglio", ws.title), ("Righe della vista", len(vista)), ("Aggiornate (valori cambiati)", modificate),
                  ("Già allineate", invariate), ("Azzerate (non più nella vista)", len(tolte)),
                  ("Aggiunte (nuove nella vista)", len(nuove)), ("Righe nel file aggiornato", esito.righe)]
    if senza_nome:
        esito.voci.append(("Colonne della vista che il file non ha (non scritte)", len(senza_nome)))
    return esito


def crea_modifiche(esito: Esito, quando: str = "") -> bytes:
    """Elenco delle modifiche, una riga per cella cambiata (valore nel file → valore nuovo), come il log
    dettagliato di sincronizza_saldi.py."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Modifiche"
    ws.append(["ModelloVariante", "Tipo", "Riga nel file", "Colonna", "Valore prima", "Valore nuovo"])
    for c in ws[1]:
        c.font = Font(bold=True)
    riga = 1
    for m in sorted(esito.modifiche, key=lambda m: (m[1] != "Aggiornata", m[1], m[0], m[2])):
        riga += 1
        for col, v in enumerate(m, start=1):
            c = ws.cell(riga, col, v)
            if isinstance(v, str) and v.startswith("="):
                c.data_type = "s"                   # una formula del file si mostra come testo
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{max(riga, 2)}"
    for lettera, larghezza in zip("ABCDEF", (28, 12, 12, 30, 16, 16)):
        ws.column_dimensions[lettera].width = larghezza
    r = wb.create_sheet("Riepilogo")
    if quando:
        r.append(["Dati letti", quando])
    for etichetta, valore in esito.voci:
        r.append([etichetta, valore])
    r.column_dimensions["A"].width = 45
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def nome_modifiche(nome_file: str) -> str:
    return nome_file.rpartition(".")[0] + "_modifiche.xlsx" if "." in nome_file else nome_file + "_modifiche.xlsx"


def elabora(contenuto: bytes, nome_file: str, righe_vista: list, regole: Regole | None = None) -> tuple[bytes, Esito]:
    regole = regole or Regole()
    fs = leggi_file(contenuto, nome_file, regole)
    esito = aggiorna(fs, righe_vista, regole)
    buf = io.BytesIO()
    fs.wb.save(buf)
    return buf.getvalue(), esito


def nome_risultato(nome_file: str) -> str:
    """<nome>_aggiornato con la stessa estensione (.xls diventa .xlsx), come lo script."""
    base, _, est = nome_file.rpartition(".")
    if not base:
        return nome_file + "_aggiornato.xlsx"
    est = "xlsx" if est.lower() == "xls" else est
    return f"{base}_aggiornato.{est}"
