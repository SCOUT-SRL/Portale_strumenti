"""
Controllo capienza espositiva
=============================
Rifà nel portale la macro Controllo_capienza_espositiva_Ver3 (versione 3.0.2 del 18/12/2023).

Dati:
- esistenze dei negozi dalla vista Viste_di_servizio.dbo.Controllo_capienza_espositiva_Ver_2, letta a ogni
  richiesta come la macro (decisione del 01/12/2026): una riga per negozio e ModelloVariante, con
  Categoria, Stagione (NEW/OLD), BrandSuper, Esistenza (pezzi) e Conteggio (referenze, 1 o 0,5);
- capienze dal file TabellaCapienzaEspositiva caricato dall'utente a ogni uso (decisione del 01/12/2026):
  foglio "Capienza Espositiva" (o il primo), colonne NEGOZIO, CATEGORIA, CAPIENZA ESPOSITIVA dalla riga 2.

Prospetti (le tabelle pivot della macro, qui come tabelle già calcolate):
- CONTROLLO CAPIENZA ESPOSITIVA: per negozio e categoria (senza SUB-DUED) numero di referenze, capienza e
  differenza % = (referenze - capienza) / capienza, con il totale di ogni negozio e il totale generale;
- BRAND SUPER: per negozio e Brand Super pezzi e referenze, con il loro peso sul totale del negozio;
- STAGIONE: per negozio e tipo stagione (NEW/OLD) pezzi, referenze e peso dei pezzi; nella macro c'era il
  filtro per Brand Super, qui la colonna BRAND SUPER (TUTTI e ogni Brand Super) da filtrare;
- SUB-DUED: per negozio pezzi della categoria SUB-DUED, parametro di controllo (capienza) e differenza %;
- Esistenze_Controllo_Capienza: le righe della vista più le righe delle capienze (colonna Capienza), come
  il foglio dati della macro, per farci altre tabelle pivot.

Differenze volute rispetto alla macro: esclusi i negozi di servizio e gli altri della lista di
config_shared (es. ORDINI AFFILIATI, presente nella vista); la colonna della categoria si chiama
CATEGORIA (nella macro "GRUPPO SUPER"); differenza % vuota dove manca la capienza (nella macro 0%).
"""

from __future__ import annotations

import io
from collections import defaultdict
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from portale.file_excel import ErroreFile, apri, nome_intestazione

NOME = "Controllo capienza espositiva"
FOGLIO_CAPIENZE = "Capienza Espositiva"
SUBDUED = "SUB-DUED"
COLONNE_VISTA = ["Negozio", "BrandSuper", "ModelloVariante", "TabTaglie", "SiglaStagione", "Stagione", "Brand",
                 "Gruppo_Super", "Categoria", "GR_DES", "Settore", "Esistenza", "Conteggio"]


@dataclass
class Capienze:
    valori: dict                                   # (negozio, categoria) -> capienza
    avvisi: list = field(default_factory=list)
    righe: int = 0


@dataclass
class Prospetti:
    controllo: list
    brand_super: list
    stagione: list
    subdued: list
    righe_vista: int
    negozi: int
    esclusi: list
    avvisi: list = field(default_factory=list)
    righe: list = field(default_factory=list, repr=False)     # righe della vista senza i negozi esclusi


def _testo(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v) -> float:
    return float(v) if v not in (None, "") else 0.0


# ---------------------------------------------------------------- capienze dal file

def leggi_capienze(contenuto: bytes, nome_file: str) -> Capienze:
    wb = apri(contenuto, nome_file, sola_lettura=True)
    ws = next((w for w in wb.worksheets if w.title.strip().upper() == FOGLIO_CAPIENZE.upper()), wb.worksheets[0])
    intest = [nome_intestazione(ws.cell(1, c).value) for c in range(1, 4)]
    if intest[0] != "NEGOZIO" or intest[1] != "CATEGORIA" or not intest[2].startswith("CAPIENZA"):
        raise ErroreFile(f"Nel foglio '{ws.title}' la riga 1 deve avere NEGOZIO, CATEGORIA e CAPIENZA ESPOSITIVA "
                         "nelle colonne A, B e C (è il file TabellaCapienzaEspositiva).")
    valori, avvisi, n = {}, [], 0
    for r in range(2, ws.max_row + 1):
        negozio, categoria, cap = (ws.cell(r, c).value for c in (1, 2, 3))
        negozio, categoria = _testo(negozio).upper(), _testo(categoria).upper()
        if not negozio:
            continue
        try:
            cap = float(cap)
        except (TypeError, ValueError):
            avvisi.append(f"Riga {r}: capienza non numerica ({cap!r}) per {negozio} {categoria}, riga ignorata.")
            continue
        chiave = (negozio, categoria)
        if chiave in valori:
            avvisi.append(f"Riga {r}: {negozio} {categoria} ripetuto, capienze sommate (come la tabella pivot).")
        valori[chiave] = valori.get(chiave, 0.0) + cap
        n += 1
    if not valori:
        raise ErroreFile(f"Nel foglio '{ws.title}' non ci sono capienze sotto l'intestazione.")
    return Capienze(valori, avvisi, n)


# ---------------------------------------------------------------- calcolo dei prospetti

def _percento(a: float, b: float):
    return (a - b) / b if b else None


def calcola(righe: list, capienze: Capienze, esclusi_nomi: set) -> Prospetti:
    esclusi_nomi = {n.upper() for n in esclusi_nomi}
    esclusi = sorted({_testo(r["Negozio"]) for r in righe if _testo(r["Negozio"]).upper() in esclusi_nomi})
    righe = [r for r in righe if _testo(r["Negozio"]).upper() not in esclusi_nomi]
    ref = defaultdict(float)          # (negozio, categoria) -> referenze
    pezzi_cat = defaultdict(float)    # (negozio, categoria) -> pezzi
    bs = defaultdict(lambda: [0.0, 0.0])         # (negozio, brand super) -> [pezzi, referenze]
    st = defaultdict(lambda: [0.0, 0.0])         # (brand super|TUTTI, negozio, stagione) -> [pezzi, referenze]
    for r in righe:
        neg, cat = _testo(r["Negozio"]).upper(), _testo(r["Categoria"]).upper()
        e, c = _num(r["Esistenza"]), _num(r["Conteggio"])
        b, s = _testo(r["BrandSuper"]), _testo(r["Stagione"])
        ref[(neg, cat)] += c
        pezzi_cat[(neg, cat)] += e
        bs[(neg, b)][0] += e
        bs[(neg, b)][1] += c
        for chiave_bs in ("TUTTI", b):
            st[(chiave_bs, neg, s)][0] += e
            st[(chiave_bs, neg, s)][1] += c
    negozi_vista = {k[0] for k in ref}
    cap = {k: v for k, v in capienze.valori.items() if k[0] not in esclusi_nomi}
    avvisi = []
    senza_dati = sorted({n for n, _ in cap} - negozi_vista)
    if senza_dati:
        avvisi.append("Negozi del file capienze senza esistenze nella vista (nome diverso o chiuso?): "
                      + ", ".join(senza_dati))
    senza_cap = sorted(negozi_vista - {n for n, _ in cap})
    if senza_cap:
        avvisi.append("Negozi con esistenze ma senza capienze nel file: " + ", ".join(senza_cap))

    # CONTROLLO CAPIENZA ESPOSITIVA (senza SUB-DUED), totali per negozio e generale
    controllo = []
    chiavi = sorted({k for k in set(ref) | set(cap) if k[1] != SUBDUED})
    tot_r = tot_c = 0.0
    for neg in sorted({k[0] for k in chiavi}):
        sr = sc = 0.0
        for _, cat in [k for k in chiavi if k[0] == neg]:
            r_, c_ = ref.get((neg, cat), 0.0), cap.get((neg, cat))
            controllo.append(("riga", neg, cat, r_, c_, _percento(r_, c_) if c_ else None))
            sr += r_
            sc += c_ or 0.0
        controllo.append(("totale", f"Totale {neg}", "", sr, sc or None, _percento(sr, sc) if sc else None))
        tot_r += sr
        tot_c += sc
    controllo.append(("generale", "Totale complessivo", "", tot_r, tot_c or None, _percento(tot_r, tot_c) if tot_c else None))

    # BRAND SUPER: pezzi e referenze con il peso sul negozio (Brand Super vuoto escluso, come la macro)
    brand_super = []
    tot_p = tot_rf = 0.0
    for neg in sorted({k[0] for k in bs}):
        voci = sorted((b, v) for (n, b), v in bs.items() if n == neg and b)
        sp, srf = sum(v[0] for _, v in voci), sum(v[1] for _, v in voci)
        for b, (p, rf) in voci:
            brand_super.append(("riga", neg, b, p, p / sp if sp else None, rf, rf / srf if srf else None))
        brand_super.append(("totale", f"Totale {neg}", "", sp, 1.0 if sp else None, srf, 1.0 if srf else None))
        tot_p += sp
        tot_rf += srf
    brand_super.append(("generale", "Totale complessivo", "", tot_p, 1.0 if tot_p else None, tot_rf, 1.0 if tot_rf else None))

    # STAGIONE: per Brand Super (TUTTI prima), negozio e tipo stagione; peso dei pezzi sul negozio
    stagione = []
    elenco_bs = ["TUTTI"] + sorted({k[0] for k in st} - {"TUTTI"} - {""})
    for b in elenco_bs:
        for neg in sorted({k[1] for k in st if k[0] == b}):
            voci = sorted((s, v) for (bb, n, s), v in st.items() if bb == b and n == neg and s)
            sp = sum(v[0] for _, v in voci)
            for s, (p, rf) in voci:
                stagione.append(("riga", b, neg, s, p, rf, p / sp if sp else None))
            stagione.append(("totale", b, f"Totale {neg}", "", sp, sum(v[1] for _, v in voci), 1.0 if sp else None))

    # SUB-DUED: pezzi contro parametro di controllo, senza totali per negozio
    subdued = []
    chiavi_sd = sorted({k for k in set(pezzi_cat) | set(cap) if k[1] == SUBDUED})
    tp = tc = 0.0
    for neg, cat in chiavi_sd:
        p, c_ = pezzi_cat.get((neg, cat), 0.0), cap.get((neg, cat))
        subdued.append(("riga", neg, cat, p, c_, _percento(p, c_) if c_ else None))
        tp += p
        tc += c_ or 0.0
    subdued.append(("generale", "Totale complessivo", "", tp, tc or None, _percento(tp, tc) if tc else None))

    return Prospetti(controllo, brand_super, stagione, subdued, len(righe), len(negozi_vista), esclusi,
                     capienze.avvisi + avvisi, righe)


# ---------------------------------------------------------------- file Excel

_INTESTAZIONE = dict(font=Font(bold=True, color="FFFFFFFF"), fill=PatternFill("solid", fgColor="FF1F5F8B"),
                     alignment=Alignment(horizontal="center", vertical="center", wrap_text=True))
_TOTALE = dict(font=Font(bold=True), fill=PatternFill("solid", fgColor="FFDDEBF7"))
_GENERALE = dict(font=Font(bold=True), fill=PatternFill("solid", fgColor="FFB4C6E7"))
FMT_INTERO = '#,##0;-#,##0;"-"'
FMT_DECIMALE = '#,##0.0;-#,##0.0;"-"'
FMT_PERC = "0%"


def _cella(ws, valore, formato=None, stile=None):
    c = WriteOnlyCell(ws, value=valore)
    if formato and valore is not None:
        c.number_format = formato
    for k, v in (stile or {}).items():
        setattr(c, k, v)
    return c


def _foglio(wb, titolo, intestazioni, larghezze, righe, formati, nota):
    ws = wb.create_sheet(titolo)
    for i, w in enumerate(larghezze, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A3"
    ws.append([_cella(ws, nota, stile=dict(font=Font(italic=True, color="FF61707D")))])
    ws.append([_cella(ws, h, stile=_INTESTAZIONE) for h in intestazioni])
    for riga in righe:
        tipo, valori = riga[0], riga[1:]
        stile = _TOTALE if tipo == "totale" else _GENERALE if tipo == "generale" else None
        ws.append([_cella(ws, v, f, stile) for v, f in zip(valori, formati)])
    ws.auto_filter.ref = f"A2:{get_column_letter(len(intestazioni))}{len(righe) + 2}"
    return ws


def crea_excel(p: Prospetti, capienze: Capienze, quando: str) -> bytes:
    """Cartella con i quattro prospetti e il foglio dati (scrittura in streaming: la vista ha ~160.000 righe)."""
    wb = Workbook(write_only=True)
    nota = f"Esistenze lette dal gestionale il {quando}. Capienze dal file caricato."
    _foglio(wb, "CONTROLLO CAPIENZA ESPOSITIVA",
            ["NEGOZIO", "CATEGORIA", "NUMERO REFERENZE", "CAPIENZA ESP.", "DIFFERENZA %"], [26, 18, 17, 15, 14],
            p.controllo, [None, None, FMT_DECIMALE, FMT_INTERO, FMT_PERC], nota)
    _foglio(wb, "BRAND SUPER", ["NEGOZIO", "BRAND SUPER", "N. PEZZI", "PESO PEZZI", "N. REFERENZE", "PESO REFERENZE"],
            [26, 13, 12, 13, 15, 16], p.brand_super, [None, None, FMT_INTERO, FMT_PERC, FMT_DECIMALE, FMT_PERC], nota)
    _foglio(wb, "STAGIONE", ["BRAND SUPER", "NEGOZIO", "TIPO STAGIONE", "N. PEZZI", "N. REFERENZE", "PESO NEW/OLD"],
            [13, 26, 14, 12, 14, 14], p.stagione, [None, None, None, FMT_INTERO, FMT_DECIMALE, FMT_PERC],
            nota + " Filtrare la colonna BRAND SUPER (TUTTI = tutti i Brand Super).")
    _foglio(wb, "SUB-DUED", ["NEGOZIO", "CATEGORIA", "N. PEZZI", "PARAMETRO DI CONTROLLO", "DIFFERENZA %"],
            [26, 14, 12, 16, 13], p.subdued, [None, None, FMT_INTERO, FMT_INTERO, FMT_PERC], nota)

    # foglio dati: righe della vista + righe delle capienze (come la macro), per altre tabelle pivot
    ws = wb.create_sheet("Esistenze_Controllo_Capienza")
    intest = COLONNE_VISTA + ["Capienza"]
    for i, w in enumerate([24, 11, 20, 9, 12, 9, 22, 16, 16, 20, 12, 10, 10, 10], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.append([_cella(ws, h, stile=_INTESTAZIONE) for h in intest])
    n = 1
    esclusi = {e.upper() for e in p.esclusi}
    for (neg, cat), c in sorted(capienze.valori.items()):
        if neg in esclusi:
            continue
        valori = [None] * len(intest)
        valori[0], valori[8], valori[13] = neg, cat, c
        ws.append(valori)
        n += 1
    for r in p.righe:
        ws.append([r.get(k) for k in COLONNE_VISTA] + [None])
        n += 1
    ws.auto_filter.ref = f"A1:{get_column_letter(len(intest))}{n}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
