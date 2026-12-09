"""Sistemazione export PayPal e vendite e-commerce: stessi passaggi delle macro registrate."""

import io
import re
from datetime import datetime, time

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from conftest import FonteFinta
from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import sistemazione_export as se


# ------------------------------------------------------------------ formato Generale

@pytest.mark.parametrize("testo, atteso", [
    ("1.234,56", 1234.56), ("-10,00", -10.0), ("12", 12), ("1.234", 1234), ("0,5", 0.5),
    ("0012", "0012"), ("01/12/2026", datetime(2026, 12, 1)), ("16:10:05", time(16, 10, 5)),
    ("31/02/2026", "31/02/2026"), ("ABC 12", "ABC 12"), ("", None), ("  ", None), ("1.5", "1.5"),
])
def test_valore_generale(testo, atteso):
    assert se.valore_generale(testo) == atteso


# ------------------------------------------------------------------ PayPal

def csv_paypal(n_col=40, righe=2) -> bytes:
    intest = ",".join(f'"Col{i}"' for i in range(1, n_col + 1))
    out = [intest]
    for r in range(righe):
        valori = [f'"v{r}_{i}"' for i in range(1, n_col + 1)]
        valori[0] = '"01/12/2026"'
        valori[1] = '"16:10:05"'
        valori[7] = '"1.234,56"'
        valori[9] = '"-10,00"'
        if n_col >= 36:
            valori[31] = '"Rossi, Mario"'             # virgola dentro le virgolette
            valori[35] = '"0012"'
        out.append(",".join(valori))
    return ("﻿" + "\r\n".join(out) + "\r\n").encode("utf-8")


def test_paypal_colonne_tenute_e_valori():
    out, esito = se.paypal(csv_paypal(), "Download.CSV")
    ws = load_workbook(io.BytesIO(out)).active
    assert esito.colonne == [f"Col{i}" for i in list(range(1, 11)) + [32, 36]]
    assert esito.righe == 2 and not esito.avvisi
    r = [c.value for c in ws[2]]
    assert r[0] == datetime(2026, 12, 1) and r[1] == time(16, 10, 5)
    assert r[7] == 1234.56 and r[9] == -10.0
    assert r[10] == "Rossi, Mario" and r[11] == "0012"
    assert ws["A2"].number_format == "dd/mm/yyyy" and ws["A1"].font.b


def test_paypal_da_excel_colonna_a():
    wb = Workbook()
    for riga in csv_paypal().decode("utf-8-sig").splitlines():
        wb.active.append([riga])
    buf = io.BytesIO()
    wb.save(buf)
    _, esito = se.paypal(buf.getvalue(), "Download.xlsx")
    assert esito.colonne[-2:] == ["Col32", "Col36"] and esito.righe == 2


def test_paypal_formato_cambiato_avvisa():
    _, esito = se.paypal(csv_paypal(n_col=20), "x.csv")
    assert esito.avvisi and "20 colonne" in esito.avvisi[0]
    assert esito.colonne[-2:] == [None, None]


def test_paypal_vuoto_e_codifica_windows():
    with pytest.raises(ErroreFile, match="vuoto"):
        se.paypal(b"\r\n\r\n", "x.csv")
    _, esito = se.paypal('"Città","b"\r\n"Forlì","2"\r\n'.encode("cp1252"), "x.csv")
    assert esito.colonne[0] == "Città"


# ------------------------------------------------------------------ vendite e-commerce

def xlsx_vendite() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Data", "Ordine", "Cliente", "VECCHIA", "Totale", "IVA", "Pagamento", "Stato", "Corriere"])
    ws.append(["riga da togliere"])
    ws.append(["01/12", "O1", "Rossi", "x", 10, 2.2, "Carta", "Pagato", "BRT", "perso"])   # E..I sfasate
    ws.append(["02/12", "O2", "Bianchi", "y", "z", 20, 4.4, "PayPal", "Spedito", "GLS"])
    ws["A1"].font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_vendite_passaggi_della_macro():
    out, esito = se.vendite_ecommerce(xlsx_vendite(), "vendite.xlsx")
    ws = load_workbook(io.BytesIO(out)).active
    righe = [[c.value for c in r] for r in ws.iter_rows(max_col=9)]
    assert righe[0] == ["Data", "Ordine", "Cliente", "Totale", "IVA", "Pagamento", "Stato", "Corriere", None]
    assert righe[1] == ["01/12", "O1", "Rossi", "x", 10, 2.2, "Carta", "Pagato", "BRT"]   # J2 'perso' sovrascritto
    assert righe[2] == ["02/12", "O2", "Bianchi", "y", 20, 4.4, "PayPal", "Spedito", "GLS"]
    assert ws["A1"].font.b                                       # formattazione conservata
    assert esito.righe == 2 and esito.colonne[:4] == ["Data", "Ordine", "Cliente", "Totale"]


def test_vendite_da_csv():
    testo = "Data;Ordine;Cliente;VECCHIA;Totale;IVA\nriga2\n01/12/2026;O1;Rossi;x;10,5;2\n"
    out, _ = se.vendite_ecommerce(testo.encode("utf-8"), "vendite.csv")
    ws = load_workbook(io.BytesIO(out)).active
    assert [c.value for c in ws[1]][:5] == ["Data", "Ordine", "Cliente", "Totale", "IVA"]
    assert ws["A2"].value == datetime(2026, 12, 1) and ws["E2"].value == 10.5


def test_vendite_file_troppo_piccolo():
    wb = Workbook()
    wb.active.append(["a", "b"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="meno di 2 righe"):
        se.vendite_ecommerce(buf.getvalue(), "x.xlsx")


def test_nome_risultato():
    assert se.nome_risultato("Download.CSV") == "Download.xlsx"
    assert se.nome_risultato("vendite.xls") == "vendite.xlsx"
    assert se.nome_risultato("vendite.xlsx") == "vendite.xlsx"


# ------------------------------------------------------------------ pagine

CFG = {"accesso": {"dominio": "SCOUT", "amministratori": []},
       "reparti": [{"id": "amministrazione", "nome": "Amministrazione e e-commerce",
                    "gruppi": ["Portale_Amministrazione"]}],
       "strumenti": {"export_paypal": {"reparti": ["amministrazione"], "utenti": ["egalassi"]},
                     "vendite_ecommerce": {"reparti": ["amministrazione"], "utenti": ["egalassi"]}}}


@pytest.fixture
def client(tmp_path):
    app = crea_app(dict(CFG, dati=str(tmp_path)), FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: [])
    app.config["TESTING"] = True

    def _c(login):
        c = app.test_client()
        c.environ_base["HTTP_X_UTENTE"] = f"SCOUT\\{login}"
        return c
    return app, _c


def test_pagine_paypal_e_permessi(client):
    app, c = client
    ester = c("egalassi")
    home = ester.get("/").get_data(as_text=True)
    assert "Sistemazione export PayPal" in home and "Sistemazione vendite e-commerce" in home
    r = ester.post("/strumenti/export-paypal/elabora", data={"file": (io.BytesIO(csv_paypal()), "Download.CSV")},
                   content_type="multipart/form-data")
    testo = r.get_data(as_text=True)
    assert "Fatto" in testo and "Col36" in testo
    token = re.search(r"/scarica/([0-9a-f]{32})", testo).group(1)
    f = ester.get(f"/strumenti/export-paypal/scarica/{token}")
    assert f.status_code == 200 and "Download.xlsx" in f.headers["Content-Disposition"]
    assert c("altro").get("/strumenti/export-paypal/").status_code == 403
    assert c("altro").get(f"/strumenti/export-paypal/scarica/{token}").status_code == 403
    assert app.extensions["portale"]["registro"].ultimi()[0]["strumento"] == "export_paypal"


def test_pagina_vendite_file_sbagliato(client):
    _, c = client
    r = c("egalassi").post("/strumenti/vendite-ecommerce/elabora", data={"file": (io.BytesIO(b"x"), "a.txt")},
                           content_type="multipart/form-data")
    assert "Caricare un file Excel" in r.get_data(as_text=True)
