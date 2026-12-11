"""Compatta intestazione: come la macro Compatta_righe_intestazione (confrontata in Excel il 10/12/2026)."""

import datetime as dt
import io
import re

import pytest
from conftest import FonteFinta
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.cell_range import CellRange
from PIL import Image

from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.immagini import inserisci
from portale.strumenti import compatta_intestazione as ci


def export(sopra=None, etichette=None, riga_et=4, righe=3, prepara=None):
    """Export come quello di Atelier: taglie nelle righe sopra, etichette con Evidence in D."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    sopra = {"C1": "Z", "C2": "E", "C3": "C", "E1": "3XS", "E2": "UNI", "E3": "21", "F1": "XXS", "F3": "22",
             "G3": "31"} if sopra is None else sopra
    for k, v in sopra.items():
        ws[k] = v
    for i, v in enumerate(etichette or ["Negozio", "ModelloVariante", "TG", "Evidence"], start=1):
        ws.cell(riga_et, i, v)
    for r in range(riga_et + 1, riga_et + 1 + righe):
        for c, v in enumerate(["ROMA", f"MV{r}", "Z", "0-Venduto", r, r + 1, r + 2], start=1):
            ws.cell(r, c, v)
    if prepara:
        prepara(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def elabora(dati=None, **k):
    out, esito = ci.elabora(dati or export(**k), "report.xlsx")
    return load_workbook(io.BytesIO(out)).active, esito


def test_intestazione_su_una_riga():
    ws, esito = elabora()
    assert [c.value for c in ws[1]][:7] == ["Negozio", "ModelloVariante", "TG", "Evidence", "3XS\nUNI\n21",
                                            "XXS\n22", 31]
    assert ws["A2"].value == "ROMA" and ws["B2"].value == "MV5" and ws.max_row == 4
    assert all(ws.cell(1, c).font.b and ws.cell(1, c).alignment.wrap_text for c in range(1, 8))
    assert ws.cell(1, 1).alignment.vertical == "center" and ws.row_dimensions[1].font.b
    assert ws.row_dimensions[1].ht is None                                 # l'altezza la adatta Excel
    assert esito.righe == 3 and ("Righe di intestazione tolte", 3) in esito.voci and not esito.avvisi


@pytest.mark.parametrize("testo, atteso", [
    ("21", 21), ("01", 1), ("-3", -3), ("1.5", 1.5), ("1E3", 1000), ("2,5", "2,5"), ("10,5", "10,5"),
    ("1/2", "1/2"), ("Vero", "Vero"), ("XXS\n22", "XXS\n22"), ("", None), ("UNI", "UNI"),
])
def test_valore_come_excel(testo, atteso):
    v = ci.valore_cella(testo)
    assert v == atteso and type(v) is type(atteso)


@pytest.mark.parametrize("v, atteso", [
    (10.5, "10,5"), (21.0, "21"), (True, "Vero"), (False, "Falso"), (dt.datetime(2026, 2, 1), "01/02/2026"),
    (dt.datetime(2026, 2, 1, 8, 30), "01/02/2026 08:30:00"), (None, ""), (7, "7"),
])
def test_testo_come_cstr(v, atteso):
    assert ci._cstr(v) == atteso


def test_valori_insidiosi_come_la_macro():
    # valori verificati con la macro vera in Excel; "1/2" e la data sono le differenze volute
    sopra = {"E3": " 3 ", "F3": 10.5, "G1": "  ", "G3": "S", "H2": True, "I3": "1/2", "J1": dt.datetime(2026, 2, 1)}
    ws, _ = elabora(sopra=sopra)
    assert [ws.cell(1, c).value for c in range(5, 11)] == [3, "10,5", "S", "Vero", "1/2", "01/02/2026"]


def test_etichette_sostituite_segnalate():
    ws, esito = elabora(sopra={"E3": "42"}, etichette=["Negozio", "MV", "TG", "Evidence", "Pieno", "Totale"])
    assert ws["E1"].value == 42 and ws["F1"].value == "Totale"           # la macro svuotava "Totale"
    assert "E: 'Pieno' → '42'" in esito.avvisi[0] and "F 'Totale'" in esito.avvisi[1]


def test_colonne_oltre_i_dati_e_prima_di_evidence():
    ws, esito = elabora(sopra={"A2": "titolo", "C1": "Z", "K2": "oltre"})
    assert ws["K1"].value == "oltre" and ws["A1"].value == "Negozio"     # prima di Evidence non si uniscono
    assert esito.righe == 7


def test_altezze_unioni_immagini_filtro_blocco():
    def prepara(ws):
        ws.row_dimensions[6].height = 30
        ws.merged_cells.add(CellRange("A1:B2"))                           # nelle righe tolte: sparisce
        ws.merge_cells("A7:B7")
        inserisci(ws, Image.new("RGB", (20, 20), "red"), 2, 6, 1, 1, 20, 20)
        inserisci(ws, Image.new("RGB", (20, 20), "blue"), 8, 1, 1, 1, 20, 20)
        ws.auto_filter.ref = "A4:G7"
        ws.freeze_panes = "E5"
    ws, _ = elabora(prepara=prepara)
    assert ws.row_dimensions[3].height == 30 and ws.row_dimensions[6].height is None
    assert [str(m) for m in ws.merged_cells.ranges] == ["A4:B4"]
    assert [im.anchor._from.row for im in ws._images] == [2]              # quella nelle righe tolte sparisce
    assert ws.auto_filter.ref == "A1:G4" and ws.freeze_panes == "E2"


def test_formule_segnalate():
    ws, esito = elabora(prepara=lambda ws: ws.cell(5, 8, "=E5*2"))
    assert any("formule" in a for a in esito.avvisi)


def test_errori():
    with pytest.raises(ErroreFile, match="Evidence"):
        elabora(etichette=["Negozio", "MV", "TG", "Ev"])
    with pytest.raises(ErroreFile, match="già su una sola riga"):
        elabora(sopra={}, riga_et=1)


def test_evidence_cercata_con_a1_per_ultima():
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["C3"] = "evidence", "EVIDENCE"
    assert ci.trova_chiave(ws).coordinate == "C3"
    ws["C3"] = None
    assert ci.trova_chiave(ws).coordinate == "A1"


def test_xls_e_nome_risultato():
    assert ci.nome_risultato("Report.xls") == "Report.xlsx" and ci.nome_risultato("R.xlsx") == "R.xlsx"


def test_pagina(tmp_path):
    cfg = {"accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "ordini_marca", "nome": "Ordini marca", "gruppi": ["Portale_Ordini_marca"]}],
           "strumenti": {"compatta_intestazione": {"reparti": ["ordini_marca"]}}}
    app = crea_app(dict(cfg, dati=str(tmp_path)), FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: ["Portale_Ordini_marca"] if l == "marca" else [])
    app.config["TESTING"] = True
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\marca"
    assert "Compatta intestazione" in c.get("/").get_data(as_text=True)
    t = c.post("/strumenti/compatta-intestazione/elabora", content_type="multipart/form-data",
               data={"file": (io.BytesIO(export()), "Soldout led.xlsx")}).get_data(as_text=True)
    assert "Righe di intestazione tolte" in t
    link = re.search(r'href="(/strumenti/compatta-intestazione/scarica/[0-9a-f]{32})"', t).group(1)
    f = c.get(link)
    assert "Soldout led.xlsx" in f.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(f.data)).active["E1"].value == "3XS\nUNI\n21"
    assert app.extensions["portale"]["registro"].ultimi()[0]["dettaglio"] == "3 colonne di intestazione"
    altro = app.test_client()
    altro.environ_base["HTTP_X_UTENTE"] = "SCOUT\\altro"
    assert altro.get("/strumenti/compatta-intestazione/").status_code == 403
