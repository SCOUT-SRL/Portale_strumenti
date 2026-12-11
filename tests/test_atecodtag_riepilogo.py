"""File .atecodtag per negozio e Riepilogo ordine fornitore."""

import io
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from conftest import con_gruppi, FonteFinta
from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import atecodtag as at
from portale.strumenti import riepilogo_ordine as ro

TABELLE = {"S": ["XS", "S", "M", "L", "XL"], "F": ["35", "35,5", "36"], "UN": ["UNI"]}


# ================================================================== .atecodtag

def file_riepilogo(righe, a1="ModelloVariante", foglio="Riepilogo") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = foglio
    ws.append([a1, "x", "x", "x", "x", "x", "x", "TabTaglia", "Negozio"] + [f"P{i}" for i in range(1, 31)])
    for mv, tab, neg, qta in righe:
        riga = [mv, None, None, None, None, None, None, tab, neg] + [None] * 30
        for pos, q in qta.items():
            riga[8 + pos] = q
        ws.append(riga)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


RIGHE = [("MV1 ", "S", "BOLOGNA", {1: 2, 3: 1.0}),        # spazio finale tenuto, 1.0 -> "1"
         ("MV2", "F", "BOLOGNA", {2: 1, 4: 5}),            # posizione 4 oltre le 3 taglie della F
         ("MV3", "S", "ROMA", {5: 3, 1: 0}),               # quantità 0: non scritta
         ("MV9", "ZZ", "ROMA", {1: 1}),                    # tabella sconosciuta
         ("MV4", "UN", "BOLOGNA", {1: 1})]                 # BOLOGNA ricompare più avanti


def test_atecodtag_contenuto_esatto():
    dati, esito = at.crea(file_riepilogo(RIGHE), "Redistribuzione.xlsx", TABELLE)
    z = zipfile.ZipFile(io.BytesIO(dati))
    assert sorted(z.namelist()) == ["BOLOGNA.atecodtag", "ROMA.atecodtag"]
    assert z.read("BOLOGNA.atecodtag") == b"MV1 ;XS;2\r\nMV1 ;M;1\r\nMV2;35,5;1\r\nMV4;UNI;1\r\n"
    assert z.read("ROMA.atecodtag") == b"MV3;XL;3\r\n"
    assert dict(esito.voci) == {"Righe del Riepilogo lette": 5, "Negozi": 2, "Righe scritte (taglie)": 5}
    assert len(esito.avvisi) == 1 and "ZZ" in esito.avvisi[0] and "posizione 4" in esito.avvisi[0]


def test_atecodtag_si_ferma_alla_prima_riga_senza_negozio():
    righe = RIGHE[:1] + [("MVX", "S", None, {1: 1})] + [("MVY", "S", "MILANO", {1: 1})]
    dati, esito = at.crea(file_riepilogo(righe), "r.xlsx", TABELLE)
    assert zipfile.ZipFile(io.BytesIO(dati)).namelist() == ["BOLOGNA.atecodtag"]


def test_atecodtag_foglio_non_compatibile():
    with pytest.raises(ErroreFile, match="non compatibile"):
        at.crea(file_riepilogo(RIGHE, a1="Negozio"), "r.xlsx", TABELLE)
    with pytest.raises(ErroreFile, match="non compatibile"):
        at.crea(file_riepilogo(RIGHE, foglio="Foglio1"), "r.xlsx", TABELLE)
    with pytest.raises(ErroreFile, match="Nessuna quantità"):
        at.crea(file_riepilogo([("MV1", "S", "BOLOGNA", {})]), "r.xlsx", TABELLE)


# ================================================================== Riepilogo ordine

TRACCIATO = (["FOTO", "N. ORDINE", "DATA DELIVERY", "MODELLO", "VARIANTE", "STAGIONE", "GRUPPO", "SETTORE",
              "DESCRIZIONE", "COLORE", "COLORE SUPER", "TESSUTO", "COMPOSIZIONE", "TIPOLOGIA TAGLIA"]
             + [f"T{i}" for i in range(1, 28)] + ["TOT_Q", "ACQ.", "VEN.", "TOT_P"])


def test_colonne_come_la_macro():
    attese = (["FOTO", "B", "DATA DOCUMENTO", "C", "F", "H", "G", "D", "E", "J", "I", "L", "AZIENDA", ("NEGOZIO", "M"),
               "N"] + [get_column_letter(c) for c in range(15, 42)] + ["AP", "AQ", "% SCONTO", "PREZZO ACQUISTO NETTO",
                                                                       "AR", "AS"])
    assert ro.colonne_riepilogo() == attese and len(attese) == 48


def _fascia(wb, nome, righe):
    ws = wb.create_sheet(nome)
    ws["B3"] = f"Intestazione fascia {nome}"
    for c, h in enumerate(TRACCIATO, 1):
        ws.cell(20, c, h)
    for i, (modello, variante, ordine) in enumerate(righe):
        r = 21 + i
        valori = {"N. ORDINE": ordine, "DATA DELIVERY": f"0{i + 1}/03/2027", "MODELLO": modello, "VARIANTE": variante,
                  "STAGIONE": "27PE", "GRUPPO": "TOP", "SETTORE": "MEN", "DESCRIZIONE": f"descr {modello}",
                  "COLORE": "BLU", "COLORE SUPER": "BLU SUPER", "TESSUTO": "COTONE", "COMPOSIZIONE": "100% CO",
                  "TIPOLOGIA TAGLIA": "S", "T1": 1, "T3": 2, "TOT_Q": 3, "ACQ.": 10.0, "VEN.": 29.9, "TOT_P": 30.0}
        for c, h in enumerate(TRACCIATO, 1):
            if h in valori:
                ws.cell(r, c, valori[h])


def file_ordine() -> bytes:
    wb = Workbook()
    wb.active.title = "INFO FORNITORE"
    for r, (k, v) in enumerate([("Fornitore", "ONLY"), ("Stagione", "27PE"), ("Sconto", 0.1), ("Note", "x")], 1):
        wb.active.cell(r, 1, k)
        wb.active.cell(r, 2, v)
    neg = wb.create_sheet("Negozi")
    neg.append(["AZIENDA", "NEGOZI", "FASCIA", "CONSEGNA"])
    for riga in [("AZ1", "BOLOGNA", "A", "CONS BO"), ("AZ2", "MILANO", "B", "CONS MI"),
                 ("AZ3", "ROMA", "A", "CONS RM"), ("AZ4", "TORINO", "Z", "CONS TO")]:
        neg.append(riga)
    _fascia(wb, "A", [("M1", "AA", "O-1"), ("M2", "BB", "O-1")])
    _fascia(wb, "B", [("M3", "CC", "O-2")])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_riepilogo_completo():
    out, esito = ro.elabora(file_ordine(), "Ordine ONLY.xlsx")
    wb = load_workbook(io.BytesIO(out))
    assert wb.sheetnames == ["INFO FORNITORE", "Negozi", "Riepilogo", "A", "B"]
    ws = wb["Riepilogo"]
    intest = [ws.cell(20, c).value for c in range(1, 49)]
    assert intest[:15] == ["FOTO", "N. ORDINE", "DATA DOCUMENTO", "DATA EVASIONE", "STAGIONE", "SETTORE", "GRUPPO",
                           "MODELLO", "VARIANTE", "COLORE", "DESCRIZIONE", "TESSUTO", "AZIENDA", "NEGOZIO",
                           "TIPOLOGIA TAGLIA"]
    assert intest[15:42] == ["."] * 27
    assert intest[42:] == ["TOT_Q", "ACQ.", "% SCONTO", "PREZZO ACQUISTO NETTO", "VEN.", "TOT_P"]
    # 2 righe di A per BOLOGNA, 1 di B per MILANO, 2 di A per ROMA; TORINO (fascia Z) saltato con avviso
    assert [ws.cell(r, 8).value for r in range(21, 26)] == ["M1", "M2", "M3", "M1", "M2"]
    assert [ws.cell(r, 13).value for r in range(21, 26)] == ["AZ1", "AZ1", "AZ2", "AZ3", "AZ3"]
    assert [ws.cell(r, 14).value for r in range(21, 26)] == ["CONS BO", "CONS BO", "CONS MI", "CONS RM", "CONS RM"]
    assert ws["A21"].value == "=H21&I21" and ws["A25"].value == "=H25&I25"
    assert [ws.cell(r, 3).value for r in range(21, 26)] == ["01/03/2027"] * 5      # data della prima riga per tutte
    assert ws["D22"].value == "02/03/2027"
    assert ws["P21"].value == 1 and ws["R21"].value == 2 and ws["AQ21"].value == 3 and ws["AR21"].value == 10.0
    assert ws["AS21"].value == "=$F$9" and ws["AT21"].value == "=ROUND(AR21*(1-AS21),2)"
    assert ws["AU21"].value == 29.9 and ws["AV21"].value == 30.0
    assert ws["E9"].value == "Sconto" and ws["F9"].value == 0.1                     # INFO FORNITORE in E7:F10
    assert ws["B3"].value == "Intestazione fascia A" and ws["A3"].value is None    # B di A resta in B (N. ORDINE)
    assert wb.defined_names["Database"].attr_text == "Riepilogo!$A$20:$AV$25"
    assert esito.righe == 5 and any("TORINO" in a or "riga 5" in a for a in esito.avvisi)


def test_riepilogo_rifatto_sostituisce_il_vecchio():
    una, _ = ro.elabora(file_ordine(), "o.xlsx")
    due, _ = ro.elabora(una, "o.xlsx")
    assert load_workbook(io.BytesIO(due)).sheetnames.count("Riepilogo") == 1


def test_riepilogo_controlli():
    wb = load_workbook(io.BytesIO(file_ordine()))
    del wb["INFO FORNITORE"]
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="INFO FORNITORE"):
        ro.elabora(buf.getvalue(), "o.xlsx")
    wb = load_workbook(io.BytesIO(file_ordine()))
    wb["A"]["D21"] = None
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="modello"):
        ro.elabora(buf.getvalue(), "o.xlsx")


# ================================================================== pagine

def test_pagine(tmp_path):
    cfg = {"dati": str(tmp_path), "accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "ordini_marca", "nome": "Ordini marca", "gruppi": ["G"]}],
           "strumenti": {"riepilogo_ordine": {"reparti": ["ordini_marca"]}, "atecodtag": {"reparti": ["ordini_marca"]}}}
    fonte = FonteFinta()
    app = crea_app(con_gruppi(cfg, {"cbolla": ["G"]}), fonte, riconosci=lambda r: r.headers.get("X-Utente"))
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\cbolla"
    r = c.post("/strumenti/atecodtag/elabora", data={"file": (io.BytesIO(file_riepilogo(RIGHE)), "Redist.xlsx")},
               content_type="multipart/form-data")
    testo = r.get_data(as_text=True)
    assert "BOLOGNA.atecodtag" in testo and ("taglie",) in fonte.chiamate
    token = re.search(r"/scarica/([0-9a-f]{32})", testo).group(1)
    f = c.get(f"/strumenti/atecodtag/scarica/{token}")
    assert f.mimetype == "application/zip" and "atecodtag Redist.zip" in f.headers["Content-Disposition"]
    r = c.post("/strumenti/riepilogo-ordine/elabora", data={"file": (io.BytesIO(file_ordine()), "Ordine.xlsx")},
               content_type="multipart/form-data")
    testo = r.get_data(as_text=True)
    assert "Righe nel Riepilogo" in testo
    token = re.search(r"/scarica/([0-9a-f]{32})", testo).group(1)
    f = c.get(f"/strumenti/riepilogo-ordine/scarica/{token}")
    assert "Riepilogo" in load_workbook(io.BytesIO(f.data)).sheetnames
