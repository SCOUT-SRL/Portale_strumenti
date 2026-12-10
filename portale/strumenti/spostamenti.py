"""
Spostamenti tra negozi
======================
Rifà nel portale le due macro della procedura Spostamenti (componente Macro_marca):

- **Fase 1** — Spostamento_PreparazioneProspetto_ver_1e2 (versione 1.2 del 01/10/2025): dal report Soldout di
  Atelier "Venduto con Esistenza" (una riga di esistenza e una di venduto per negozio e ModelloVariante, intestazione
  in riga 1 con Negozio in A1 e ModelloVariante in B1) prepara il prospetto da compilare: per ogni ModelloVariante
  i negozi in ordine di venduto e fascia, con le aree Esistenze, Disponibilità, Scenario, Da Spedire e Da Ricevere.
- **Fase 2** — Spostamenti_genera_file: dal prospetto compilato (colonna "A Negozio" e Disponibilità) crea
  Riepiloghi_Spostamenti.xlsx, un foglio per negozio che spedisce, con le righe da spedire ordinate per destinazione.

Passi della fase 1, come la macro:
1. ordina per Negozio (decrescente), toglie i negozi di servizio/chiusi (elenco della macro), CENTERGROSS diventa
   Z_CENTERGROSS (così, a parità di venduto, va in fondo);
2. ordina per Evidence (decrescente): le righe da "0-Venduto" (anche "1-Venduto", rinominato) in giù vanno nel
   Foglio2, con la colonna Somma; le esistenze e i venduti negativi diventano 0;
3. per ogni riga di esistenza: Venduto = Somma della riga di venduto con la stessa chiave Negozio_Brand_ModelloVariante
   (Negozio_ModelloVariante senza colonna Brand), negativo per Z_CENTERGROSS; Fasce dal file FasceNegozi;
4. ordina per Brand, ModelloVariante, Venduto (decrescente), Fascia; subtotali delle esistenze per ModelloVariante
   (riga sopra il gruppo, "<ModelloVariante> Totale"; riga 2 = totale generale con "Preparato" in B2);
5. aree: Disponibilità = copia delle esistenze (si modifica a mano); Scenario = esistenza - disponibilità per chi
   spedisce, altrimenti disponibilità propria + quelle spedite al negozio; Da Spedire = disponibilità se "A Negozio"
   è compilata; Da Ricevere = disponibilità delle righe che hanno questo negozio in "A Negozio".

Differenze volute (vedi README): Fasce, Prima riga e Ultima Riga scritte come valori (la macro lasciava un
collegamento al file C:\\Distribuzione\\FasceNegozi.xlsx e formule); formule di Scenario e Da Ricevere con gli
intervalli del gruppo scritti direttamente (stesso risultato, senza INDIRETTO/SCARTO che rallentano Excel);
il file FasceNegozi si carica insieme al report (decisione 10/12/2026).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Color, Font, PatternFill
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.properties import Outline

from portale.file_excel import ErroreFile, apri
from portale.ordina_excel import NA, ErroreExcel, confronta_testo, ordina, testo, uguali

NEGOZI_ESCLUSI = ("C/LAVORO", "C/VENDITA RC", "C/VISIONE", "CAMPIONARIO", "C/DEPOSITO", "MODENA2", "PARMA",
                  "CAPI FALLATI", "AMAZON FULFILLMENT CENTER", "CAGLIARI2", "FANO", "MILANO2", "PORTISCO",
                  "SNATT LOGISTICA", "E-COMMERCE", "ORDINI AFFILIATI", "ZTEST_ECOMMERCE")
CENTERGROSS, Z_CENTERGROSS = "CENTERGROSS", "Z_CENTERGROSS"
MAX_TAGLIE = 30
ARANCIO, AZZURRO, ROSSO = "FFFFC000", "FF00B0F0", "FFFF0000"
ESCLUSE_RIEPILOGO = ("Prima riga", "Ultima Riga", "Evidence", "Venduto", "Fasce")


@dataclass
class Esito:
    righe: int = 0
    voci: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)


def _str(v) -> str:
    return "" if v is None else str(v)


def _num(v) -> float:
    """Val() di VBA sulle celle: numeri come sono, testo numerico convertito, il resto 0."""
    if isinstance(v, bool):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


# ================================================================== FASE 1

@dataclass
class Riga:
    negozio: object
    mv: object
    info: list
    evidence: object
    valori: list
    venduto: object = None
    fascia: object = None


def leggi_fasce(contenuto: bytes, nome_file: str) -> dict:
    """FasceNegozi.xlsx: foglio Foglio1 (o il primo), Negozio in A e FasciaPrezzo in B dalla riga 2.
    Come CERCA.VERT: maiuscole e minuscole uguali, vale la prima riga trovata."""
    wb = apri(contenuto, nome_file, sola_lettura=True)
    ws = wb["Foglio1"] if "Foglio1" in wb.sheetnames else wb.worksheets[0]
    fasce: dict = {}
    for r in ws.iter_rows(min_row=2, max_col=2, values_only=True):
        if r and r[0] not in (None, ""):
            fasce.setdefault(testo(r[0]).casefold(), r[1] if len(r) > 1 else None)
    if not fasce:
        raise ErroreFile("Nel file delle fasce non ci sono negozi (Negozio in colonna A, fascia in B, dalla riga 2).")
    return fasce


RIGHE_SOPRA_MAX = 20


def _riga_intestazione(tutte: list) -> int:
    """Indice (da 0) della riga con Negozio e ModelloVariante: 0 nel report normale; più in basso nel report "ori"
    di Atelier, che mette le taglie di ogni tabella in righe sopra l'intestazione."""
    for i, r in enumerate(tutte[:RIGHE_SOPRA_MAX + 1]):
        if len(r) > 1 and _str(r[0]).strip() == "Negozio" and _str(r[1]).strip() == "ModelloVariante":
            return i
    raise ErroreFile("File non compatibile: servono 'Negozio' in A1 e 'ModelloVariante' in B1 (report Soldout di "
                     "Atelier con doppia griglia e scelta colonna inferiore su griglia taglie).")


def _intest_unita(valori: list):
    """Intestazione di una colonna taglia dalle righe sopra (dall'alto in basso), come quella del report normale."""
    pieni = [v for v in valori if v not in (None, "")]
    if len(pieni) > 1:
        return "\n".join(testo(v) for v in pieni)
    if not pieni:
        return None
    v = pieni[0]
    if isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):          # come lo scriverebbe Excel: numero
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\d+,\d+", v.strip()):
        return float(v.replace(",", "."))
    return v


def leggi_report(contenuto: bytes, nome_file: str):
    """-> (intestazioni aggiuntive, taglie, righe, righe con valori oltre l'intestazione, righe di taglie unite)."""
    wb = apri(contenuto, nome_file, sola_lettura=True)
    tutte = [list(r) for r in wb.active.iter_rows(values_only=True)]
    h = _riga_intestazione(tutte)
    if h + 1 >= len(tutte) or tutte[h + 1][0] in (None, ""):
        raise ErroreFile(f"Foglio non compatibile: la riga {h + 2} è vuota. Il file è già stato elaborato?")
    larg = max(len(r) for r in tutte[:h + 1])
    sopra = [r + [None] * (larg - len(r)) for r in tutte[:h + 1]]
    intest = []
    for c in range(larg):
        if sopra[h][c] in (None, ""):
            break
        intest.append(sopra[h][c])
    nomi = [_str(x).strip() for x in intest]
    if "Evidence" not in nomi:
        raise ErroreFile("Manca la colonna 'Evidence' del report Soldout.")
    ev = nomi.index("Evidence")
    intest = intest[:ev + 1]
    for c in range(ev + 1, larg):                  # taglie: intestazione della riga, o unita dalle righe sopra
        v = sopra[h][c] if h == 0 else _intest_unita([sopra[i][c] for i in range(h + 1)])
        if v in (None, ""):
            break
        intest.append(v)
    taglie = intest[ev + 1:]
    if not 0 < len(taglie) <= MAX_TAGLIE:
        raise ErroreFile(f"Numero di colonne taglia non valido o eccessivo ({len(taglie)}, al massimo {MAX_TAGLIE}).")
    righe, oltre = [], 0
    for r in tutte[h + 1:]:
        if not r or r[0] in (None, ""):
            continue
        r = list(r) + [None] * (len(intest) - len(r))
        righe.append(Riga(r[0], r[1], list(r[2:ev]), r[ev], list(r[ev + 1:len(intest)])))
        if any(isinstance(v, (int, float)) and v for v in r[len(intest):]):
            oltre += 1
    return intest[2:ev], taglie, righe, oltre, h


def _venduto_rinominato(v):
    return re.sub(r"(?i)1-venduto", "0-Venduto", v) if isinstance(v, str) else v


@dataclass
class Prospetto:
    info: list                  # intestazioni delle colonne aggiuntive (tra ModelloVariante ed Evidence)
    taglie: list
    righe: list                 # righe di esistenza in ordine finale
    vendute: list               # righe del Foglio2 (venduto), in ordine di Ctrl
    chiavi_venduto: list        # Ctrl delle righe del Foglio2
    esclusi: dict
    senza_venduto: int
    senza_fascia: list
    evidenze: list


def calcola(info, taglie, righe, fasce: dict) -> Prospetto:
    righe = ordina(righe, [(lambda r: r.negozio, True)])
    esclusi: dict = {}
    tenute = []
    for r in righe:
        if isinstance(r.negozio, str) and r.negozio in NEGOZI_ESCLUSI:
            esclusi[r.negozio] = esclusi.get(r.negozio, 0) + 1
            continue
        if r.negozio == CENTERGROSS:
            r.negozio = Z_CENTERGROSS
        tenute.append(r)
    nomi_info = [_str(h).strip() for h in info]
    i_brand = nomi_info.index("Brand") if "Brand" in nomi_info else None

    def ctrl(r):
        parti = [r.negozio] + ([r.info[i_brand]] if i_brand is not None else []) + [r.mv]
        return "_".join(testo(p) for p in parti)

    tenute = ordina(tenute, [(lambda r: r.evidence, True)])       # come la macro: prima si ordina, poi si rinomina
    for r in tenute:
        r.valori = [0 if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0 else v for v in r.valori]
        r.negozio, r.mv = _venduto_rinominato(r.negozio), _venduto_rinominato(r.mv)
        r.info = [_venduto_rinominato(v) for v in r.info]
        r.evidence = _venduto_rinominato(r.evidence)
    primo = next((i for i, r in enumerate(tenute) if isinstance(r.evidence, str) and "0-venduto" in r.evidence.lower()),
                 None)
    if primo is None:
        raise ErroreFile("Nel report non ci sono righe di venduto (Evidence '0-Venduto'): serve il Soldout 'Venduto con "
                         "Esistenza'.")
    esistenze, vendute = tenute[:primo], tenute[primo:]
    if not esistenze:
        raise ErroreFile("Nel report ci sono solo righe di venduto: mancano le esistenze.")
    vendute = ordina(vendute, [(ctrl, False)])
    somme: dict = {}
    for r in vendute:
        somme.setdefault(ctrl(r).casefold(), sum(_num(v) for v in r.valori if isinstance(v, (int, float))))
    senza_venduto = 0
    for r in esistenze:
        v = somme.get(ctrl(r).casefold())
        if v is None:
            r.venduto, senza_venduto = NA, senza_venduto + 1
        else:
            v = int(v) if float(v).is_integer() else v
            r.venduto = -v if r.negozio == Z_CENTERGROSS else v
        f = fasce.get(testo(r.negozio).casefold(), NA)
        r.fascia = NA if f is NA else (f if f not in (None, "") else 0)    # CERCA.VERT di una cella vuota = 0
    senza_fascia = sorted({testo(r.negozio) for r in esistenze if r.fascia is NA and r.negozio != Z_CENTERGROSS})
    chiavi = ([(lambda r: r.info[i_brand], False)] if i_brand is not None else []) + [
        (lambda r: r.mv, False), (lambda r: r.venduto, True), (lambda r: r.fascia, False)]
    esistenze = ordina(esistenze, chiavi)
    evidenze = sorted({_str(r.evidence) for r in esistenze})
    return Prospetto(info, taglie, esistenze, vendute, [ctrl(r) for r in vendute], esclusi, senza_venduto,
                     senza_fascia, evidenze)


def _gruppi(righe):
    """Gruppi consecutivi con lo stesso ModelloVariante (= di Excel: maiuscole e minuscole uguali)."""
    gruppi = []
    for r in righe:
        if gruppi and uguali(gruppi[-1][0].mv, r.mv):
            gruppi[-1].append(r)
        else:
            gruppi.append([r])
    return gruppi


def _riempi(colore=None, tema=None):
    c = Color(theme=tema) if tema is not None else Color(rgb=colore)
    return PatternFill(fill_type="solid", fgColor=c)


def _riempi_cf(colore=None, tema=None):
    c = Color(theme=tema) if tema is not None else Color(rgb=colore)
    return PatternFill(fill_type="solid", bgColor=c, fgColor=c)


def crea_prospetto(p: Prospetto) -> bytes:
    n, ni = len(p.taglie), len(p.info)
    wb = Workbook()
    ws = wb.active
    ws.title = "Foglio1"
    # colonne
    c_info = 5
    c_prima = c_info + ni
    c_ultima, c_ev, c_vend = c_prima + 1, c_prima + 2, c_prima + 3
    c_esi = c_vend + 1
    c_disp, c_sce, c_dsp, c_dri = c_esi + n, c_esi + 2 * n, c_esi + 3 * n, c_esi + 4 * n
    intest = (["Negozio", "ModelloVariante", "A Negozio", "Fasce"] + list(p.info)
              + ["Prima riga", "Ultima Riga", "Evidence", "Venduto"] + list(p.taglie) * 5)
    ws.append(intest)
    gruppi = _gruppi(p.righe)
    # posizioni: riga 2 totale generale, poi per gruppo una riga di subtotale e le righe del gruppo
    r = 3
    pos = []
    for g in gruppi:
        pos.append((r, r + 1, r + len(g)))
        r += 1 + len(g)
    ultima = r - 1
    E, D = (lambda k: L(c_esi + k)), (lambda k: L(c_disp + k))

    ws.cell(2, 2, "Preparato")
    for k in range(n):
        ws.cell(2, c_esi + k, f"=SUBTOTAL(9,{E(k)}4:{E(k)}{ultima})")
    for g, (rs, p0, p1) in zip(gruppi, pos):
        ws.cell(rs, 2, f"{testo(g[0].mv)} Totale")
        ws.row_dimensions[rs].outline_level = 1
        for k in range(n):
            ws.cell(rs, c_esi + k, f"=SUBTOTAL(9,{E(k)}{p0}:{E(k)}{p1})")
            ws.cell(rs, c_sce + k).fill = _riempi(ARANCIO)
            ws.cell(rs, c_dsp + k).fill = _riempi(tema=4)
        for i, x in enumerate(g):
            rr = p0 + i
            ws.row_dimensions[rr].outline_level = 2
            ws.cell(rr, 1, x.negozio)
            ws.cell(rr, 2, x.mv)
            ws.cell(rr, 4, x.fascia)
            for j, v in enumerate(x.info):
                ws.cell(rr, c_info + j, v)
            ws.cell(rr, c_prima, p0)
            ws.cell(rr, c_ultima, p1)
            ws.cell(rr, c_ev, x.evidence)
            ws.cell(rr, c_vend, x.venduto)
            for k, v in enumerate(x.valori):
                ws.cell(rr, c_esi + k, v)
                ws.cell(rr, c_disp + k, v)
                e, d = f"{E(k)}{rr}", f"{D(k)}{rr}"
                dg = f"{D(k)}${p0}:{D(k)}${p1}"
                ws.cell(rr, c_sce + k, f'=IF($A{rr}="","",IF($A{rr}=$C{rr},"Errore",IF($C{rr}<>"",{e}-{d},'
                                       f'SUMIFS({dg},$A${p0}:$A${p1},$A{rr})+SUMIFS({dg},$C${p0}:$C${p1},$A{rr}))))')
                ws.cell(rr, c_dsp + k, f'=IF($C{rr}<>"",{d},"")')
                ws.cell(rr, c_dri + k, f"=SUMIF($C${p0}:$C${p1},$A{rr},{dg})")
    # intestazioni delle aree (righe 2-3) come la macro
    for col, testo_area, righe_area in ((c_disp, "Disponibilità", 2), (c_sce, "Scenario", 1),
                                        (c_dsp, "Da Spedire", 2), (c_dri, "Da Ricevere", 2)):
        for rr in (2, 3):
            for k in range(n):
                ws.cell(rr, col + k).value = None
        ws.merge_cells(start_row=2, start_column=col, end_row=1 + righe_area, end_column=col + n - 1)
        ws.cell(2, col, testo_area).alignment = Alignment(horizontal="center",
                                                          vertical="bottom" if righe_area == 1 else "top")
    for rr in (2, 3):
        for k in range(n):
            ws.cell(rr, c_sce + k).fill = _riempi(ARANCIO)
            ws.cell(rr, c_dsp + k).fill = _riempi(tema=4)
    # formattazioni condizionali sulle righe dei negozi
    blocchi = [f"{{c0}}{p0}:{{c1}}{p1}" for _, p0, p1 in pos]
    if blocchi:
        disp = " ".join(b.format(c0=D(0), c1=D(n - 1)) for b in blocchi)
        ws.conditional_formatting.add(disp, CellIsRule(operator="greaterThan", formula=[f"{E(0)}{pos[0][1]}"],
                                                       fill=_riempi_cf(ROSSO)))
        ws.conditional_formatting.add(disp, CellIsRule(operator="lessThan", formula=[f"{E(0)}{pos[0][1]}"],
                                                       fill=_riempi_cf(AZZURRO)))
        dsp = " ".join(b.format(c0=L(c_dsp), c1=L(c_dsp + n - 1)) for b in blocchi)
        prima = f"{E(0)}{pos[0][1]}", f"{D(0)}{pos[0][1]}"
        ws.conditional_formatting.add(dsp, FormulaRule(formula=[f"{prima[0]}<{prima[1]}"], fill=_riempi_cf(tema=5)))
        ws.conditional_formatting.add(dsp, FormulaRule(formula=[f"{prima[0]}>{prima[1]}"], fill=_riempi_cf(AZZURRO)))
    # aspetto
    righe_intest = max((_str(h).count("\n") + 1 for h in p.taglie), default=1)
    ws.row_dimensions[1].height = 15 * max(1, righe_intest)
    for c in range(c_esi, c_dri + n):
        ws.cell(1, c).alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[L(c)].width = 3.0
    larghezza = max([len(testo(x.negozio)) for x in p.righe] + [8])
    ws.column_dimensions["A"].width = min(larghezza + 2, 30)
    ws.column_dimensions["B"].width = min(max([len(testo(x.mv)) for x in p.righe] + [15]) + 2, 45)
    ws.column_dimensions["C"].width = 14
    for c in range(4, c_vend + 1):
        ws.column_dimensions[L(c)].hidden = True
    ws.sheet_properties.outlinePr = Outline(summaryBelow=False, summaryRight=True)
    ws.sheet_view.showZeros = False
    ws.freeze_panes = "D3"
    # Foglio2: le righe di venduto, come le lascia la macro
    w2 = wb.create_sheet("Foglio2")
    w2.append(["Negozio", "ModelloVariante", "Ctrl"] + list(p.info) + ["Evidence", "Somma"] + list(p.taglie))
    c_s = 4 + ni + 1
    for i, (x, k) in enumerate(zip(p.vendute, p.chiavi_venduto), start=2):
        w2.append([x.negozio, x.mv, k] + list(x.info) + [x.evidence, f"=SUM({L(c_s + 1)}{i}:{L(c_s + n)}{i})"]
                  + list(x.valori))
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def prepara(contenuto: bytes, nome_file: str, fasce_contenuto: bytes, fasce_nome: str) -> tuple[bytes, Esito]:
    """Fase 1: report Soldout + FasceNegozi -> prospetto da compilare."""
    fasce = leggi_fasce(fasce_contenuto, fasce_nome)
    info, taglie, righe, oltre, sopra = leggi_report(contenuto, nome_file)
    p = calcola(info, taglie, righe, fasce)
    esito = Esito(righe=len(p.righe))
    esito.voci = [("Righe del report", len(righe)), ("Righe di esistenza nel prospetto", len(p.righe)),
                  ("ModelliVariante", len(_gruppi(p.righe))), ("Negozi", len({testo(r.negozio) for r in p.righe})),
                  ("Righe di venduto (Foglio2)", len(p.vendute)), ("Colonne taglia", len(taglie))]
    if p.esclusi:
        esito.voci.append(("Negozi tolti", ", ".join(f"{k} ({v})" for k, v in p.esclusi.items())))
    if p.senza_fascia:
        esito.avvisi.append("Negozi senza fascia nel file FasceNegozi (Fasce = #N/D, vanno in fondo a parità di "
                            "venduto): " + ", ".join(p.senza_fascia))
    if p.senza_venduto:
        esito.avvisi.append(f"{p.senza_venduto} righe di esistenza senza la riga di venduto corrispondente: Venduto "
                            "= #N/D, come nella macro.")
    if len(p.evidenze) > 1:
        esito.avvisi.append("Nelle righe di esistenza ci sono più tipi di Evidence: " + ", ".join(p.evidenze))
    if sopra:
        esito.avvisi.append(f"Report con le taglie nelle righe 1-{sopra} sopra l'intestazione: intestazioni delle "
                            "taglie ricostruite unendo quelle righe (non serve più sistemarlo a mano).")
    if oltre:
        esito.avvisi.append(f"{oltre} righe hanno valori oltre l'ultima colonna con intestazione: ignorati.")
    return crea_prospetto(p), esito


def nome_prospetto(nome_file: str) -> str:
    base = nome_file.rsplit(".", 1)[0] if "." in nome_file else nome_file
    return f"{base}_lavorato.xlsx"


# ================================================================== FASE 2

_VIETATI_FOGLIO = re.compile(r"[\[\]:*?/\\]")
FORMATO_TAGLIE = '0;\\-0;"-"'


def _intest_taglia(h):
    """Come la macro, che riscrive le intestazioni come testo: 11 resta numero, 10.5 diventa il testo '10,5'."""
    if isinstance(h, str):
        return h.strip(" ")
    if isinstance(h, float) and not h.is_integer():
        return testo(h)
    return int(h) if isinstance(h, float) else h


def _valore(cf, cv, calcolo=None):
    """Valore di una cella: costante così com'è; formula -> valore salvato da Excel, altrimenti `calcolo()`."""
    v = cf.value
    if isinstance(v, str) and v.startswith("="):
        if cv.value is not None:
            return cv.value
        return calcolo() if calcolo else None
    return v


def genera(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    """Fase 2: prospetto compilato -> Riepiloghi_Spostamenti.xlsx (un foglio per negozio che spedisce)."""
    try:
        wf = load_workbook(io.BytesIO(contenuto))
        wv = load_workbook(io.BytesIO(contenuto), data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ErroreFile(f"Il file non si apre come file Excel ({type(e).__name__}).") from e
    if "Foglio1" not in wf.sheetnames:
        raise ErroreFile("Manca il foglio 'Foglio1' del prospetto (quello preparato con la fase 1).")
    ws, wd = wf["Foglio1"], wv["Foglio1"]
    intest = [c.value for c in ws[1]]
    while intest and intest[-1] in (None, ""):
        intest.pop()
    nomi = [_str(h).strip() for h in intest]
    for col in ("Negozio", "A Negozio", "ModelloVariante", "Venduto"):
        if col not in nomi:
            raise ErroreFile(f"Manca la colonna '{col}': il file non è un prospetto degli spostamenti.")
    c_neg, c_dest, c_vend = nomi.index("Negozio") + 1, nomi.index("A Negozio") + 1, nomi.index("Venduto") + 1
    tot = len(intest) - c_vend
    if tot <= 0 or tot % 5:
        raise ErroreFile("Le colonne taglia dopo 'Venduto' non sono cinque aree uguali (Esistenze, Disponibilità, "
                         "Scenario, Da Spedire, Da Ricevere): prospetto non compatibile.")
    n = tot // 5
    c_esi, c_disp, c_dsp = c_vend + 1, c_vend + 1 + n, c_vend + 1 + 3 * n
    ultima = max((r for r in range(2, ws.max_row + 1) if _str(ws.cell(r, 1).value).strip()), default=1)
    # controllo della colonna "A Negozio" (come la macro: maiuscole e minuscole contano)
    validi = {_str(ws.cell(r, c_neg).value).strip() for r in range(2, ultima + 1)} - {""}
    per_maiuscole: dict = {}
    for v in validi:
        per_maiuscole.setdefault(v.casefold(), []).append(v)
    errori, corretti, destinazioni = [], [], {}
    for r in range(2, ultima + 1):
        dest = _str(ws.cell(r, c_dest).value).strip()
        if not dest:
            continue
        mitt = _str(ws.cell(r, c_neg).value).strip()
        cella = f"{L(c_dest)}{r}"
        if dest not in validi and len(per_maiuscole.get(dest.casefold(), [])) == 1:
            giusto = per_maiuscole[dest.casefold()][0]           # differisce solo per maiuscole: si corregge
            corretti.append(f"{cella} '{dest}' → '{giusto}'")
            dest = giusto
        if dest not in validi:
            errori.append(f"cella {cella}: '{dest}' non è tra i negozi della colonna Negozio")
        elif dest == mitt:
            errori.append(f"cella {cella}: '{dest}' è uguale al negozio della riga")
        destinazioni[r] = dest
    if errori:
        raise ErroreFile("Colonna 'A Negozio' da correggere (scrivere uno dei negozi della colonna Negozio, diverso da "
                         "quello della riga, oppure lasciare vuoto): " + "; ".join(errori[:20])
                         + (f" … e altre {len(errori) - 20}" if len(errori) > 20 else ""))
    i_ta = nomi.index("ta") + 1 if "ta" in nomi else None
    tenere = [c for c in range(1, c_vend + 1) if nomi[c - 1] not in ESCLUSE_RIEPILOGO]
    intest_out = [nomi[c - 1] for c in tenere] + [_intest_taglia(h) for h in intest[c_dsp - 1:c_dsp - 1 + n]]
    per_mitt: dict = {}
    for r in range(2, ultima + 1):
        mitt = _str(ws.cell(r, c_neg).value).strip()
        dest = destinazioni.get(r, "")
        if not mitt:
            continue                                   # righe dei subtotali
        disp = [_valore(ws.cell(r, c_disp + k), wd.cell(r, c_disp + k)) for k in range(n)]
        dsp = [_valore(ws.cell(r, c_dsp + k), wd.cell(r, c_dsp + k), (lambda k=k: disp[k] if dest else ""))
               for k in range(n)]
        if int(sum(_num(v) for v in dsp)) <= 0 or not dest:
            continue
        riga = []
        for c in tenere:
            v = _valore(ws.cell(r, c), wd.cell(r, c))
            if c == c_dest and dest != _str(v).strip():
                v = dest                               # nome corretto (maiuscole)
            if c == i_ta:
                esi = sum(_num(_valore(ws.cell(r, c_esi + k), wd.cell(r, c_esi + k))) for k in range(n))
                sd = sum(_num(v) for v in disp)
                v = "Parziale" if esi > sd else ("***" if esi < sd else "")
            riga.append(v)
        per_mitt.setdefault(mitt, {}).setdefault(dest, []).append(riga + dsp)
    if not per_mitt:
        raise ErroreFile("Nessun dato valido da spedire: nessuna riga con 'A Negozio' compilata e quantità da spedire.")
    wb = Workbook()
    wb.remove(wb.active)
    i_dest = intest_out.index("A Negozio")
    righe_tot = 0
    for mitt in sorted(per_mitt, key=lambda s: s.upper()):
        nome = _VIETATI_FOGLIO.sub("_", mitt)[:31]
        w = wb.create_sheet(nome)
        w.append(intest_out)
        for c in w[1]:
            c.font = Font(bold=True)
        righe = [x for gruppo in per_mitt[mitt].values() for x in gruppo]
        righe = ordina(righe, [(lambda x: x[i_dest], False)])
        for x in righe:
            w.append(x)
        righe_tot += len(righe)
        for k in range(len(intest_out) - n, len(intest_out)):
            for c in w.iter_rows(min_row=2, min_col=k + 1, max_col=k + 1):
                c[0].number_format = FORMATO_TAGLIE
        for k, h in enumerate(intest_out, start=1):
            lungh = max([len(_str(h).split("\n")[0])] + [len(_str(x[k - 1])) for x in righe])
            w.column_dimensions[L(k)].width = min(max(lungh + 2, 4), 45)
    buf = io.BytesIO()
    wb.save(buf)
    esito = Esito(righe=righe_tot)
    coppie = sum(len(d) for d in per_mitt.values())
    esito.voci = [("Righe da spedire", righe_tot), ("Negozi che spediscono (fogli)", len(per_mitt)),
                  ("Coppie negozio → destinazione", coppie)]
    if corretti:
        esito.avvisi.append(f"Corretti {len(corretti)} nomi in 'A Negozio' scritti con maiuscole/minuscole diverse: "
                            + "; ".join(corretti[:20]) + (" …" if len(corretti) > 20 else ""))
    return buf.getvalue(), esito


def nome_riepiloghi(_nome_file: str) -> str:
    return "Riepiloghi_Spostamenti.xlsx"
