"""Salva come .atecod: come la macro SalvaAtecod (riga 1 tolta, colonna A, CSV di Excel salvato da macro)."""

import io
import re

import pytest
from conftest import FonteFinta
from openpyxl import Workbook

from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import salva_atecod as sa


def elenco(valori, intestazione="Barcode", altre=True, prepara=None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append([intestazione, "Descrizione", "Qta"])
    for i, v in enumerate(valori, start=2):
        ws.cell(i, 1, v)
        if altre:
            ws.cell(i, 2, f"descr {i}")
            ws.cell(i, 3, i)
    if prepara:
        prepara(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def righe(dati: bytes) -> list:
    assert dati.endswith(b"\r\n")
    return dati[:-2].decode("cp1252").split("\r\n")


def test_colonna_a_senza_intestazione():
    dati, esito = sa.elabora(elenco(["FLP2831ST0142109", "8001234567890", "0123"]), "Ordine b2b.xlsx")
    assert righe(dati) == ["FLP2831ST0142109", "8001234567890", "0123"]
    assert esito.righe == 3 and ("Intestazione tolta (riga 1)", "Barcode") in esito.voci and not esito.avvisi


def test_valori_come_il_csv_di_excel():
    # verificati con Excel (stessi passi della macro) salvo la lingua: la macro salva in formato americano
    dati, esito = sa.elabora(elenco([123, 12345678901, 99999999999, 2.5, 0.1 + 0.2, "con, virgola",
                                     'con "virgolette"', "più €", None, "dopo vuota", True, -7, " spazi "]), "x.xlsx")
    assert righe(dati) == ["123", "12345678901", "99999999999", "2.5", "0.3", '"con, virgola"',
                           '"con ""virgolette"""', "più €", "", "dopo vuota", "TRUE", "-7", " spazi "]
    assert any("righe vuote" in a for a in esito.avvisi)


def test_formati_dei_numeri():
    def prepara(ws):
        ws["A2"].number_format = "000000"
        ws["A3"].number_format = "@"
        ws["A4"].number_format = "0.00"
        ws["A5"].number_format = "#,##0"
    dati, esito = sa.elabora(elenco([7, 42, 3.14159, 1234], prepara=prepara), "x.xlsx")
    assert righe(dati) == ["000007", "42", "3.14", "1234"]
    assert any("formato particolare" in a for a in esito.avvisi)               # #,##0 non gestito: segnalato


@pytest.mark.parametrize("v, atteso", [
    (8001234567890, "8.00123E+12"), (1234567890123456, "1.23457E+15"), (100000000000, "1E+11"),
    (1e-5, "0.00001"), (1e-10, "1E-10"), (-2.25, "-2.25"), (123456.789, "123456.789"), (0.5, "0.5"),
])
def test_formato_generale(v, atteso):
    assert sa.generale(v) == atteso


def test_codici_lunghi_numerici_scritti_per_intero():
    # la macro scriveva 8.00123E+12 (formato generale di Excel): qui per intero, e si segnala
    dati, esito = sa.elabora(elenco([8001234567890, "8001234567891", 8001234567892.0, 12345678901]), "x.xlsx")
    assert righe(dati) == ["8001234567890", "8001234567891", "8001234567892", "12345678901"]
    avviso = next(a for a in esito.avvisi if "più di 11 cifre" in a)
    assert "per intero" in avviso and "riga 2" in avviso and "riga 4" in avviso and "riga 5" not in avviso
    assert not any("più di 15 cifre" in a for a in esito.avvisi)


def test_codici_oltre_15_cifre_segnalati_come_imprecisi():
    dati, esito = sa.elabora(elenco([12345678901234567]), "x.xlsx")
    assert righe(dati) == ["12345678901234570"]          # il file conserva solo 15 cifre significative
    assert any("più di 15 cifre" in a and "riga 2" in a for a in esito.avvisi)


def test_numeri_lunghi_con_decimali_restano_come_excel():
    assert sa._numero(123456789012.5, "General") == "1.23457E+11"
    assert sa._numero(8001234567890, "0.00") == "8001234567890.00"


def test_righe_vuote_in_fondo_e_colonne_oltre_ba():
    def prepara(ws):
        ws["B10"] = "solo descrizione"                                          # non conta: colonna B tolta
        ws["BB3"] = "oltre"
    dati, esito = sa.elabora(elenco(["A1", "A2"], prepara=prepara), "x.xlsx")
    assert righe(dati) == ["A1,", "A2,oltre"]
    assert any("oltre la colonna BA" in a for a in esito.avvisi)


def test_caratteri_fuori_dal_set_windows():
    dati, esito = sa.elabora(elenco(["ŁÓDŹ"]), "x.xlsx")
    assert righe(dati) == ["?ÓD?"] and any("sostituiti con '?'" in a for a in esito.avvisi)


def test_elenco_vuoto():
    with pytest.raises(ErroreFile, match="non ci sono codici"):
        sa.elabora(elenco([None, None]), "x.xlsx")


def test_nome_risultato():
    assert sa.nome_risultato("Ordine cliente.xlsx") == "Ordine cliente.atecod"
    assert sa.nome_risultato("vecchio.xls") == "vecchio.atecod"


def test_pagina(tmp_path):
    cfg = {"accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "b2b", "nome": "B2B", "gruppi": ["Portale_B2B"]}],
           "strumenti": {"salva_atecod": {"reparti": ["b2b"], "utenti": ["b2b"]}}}
    app = crea_app(dict(cfg, dati=str(tmp_path)), FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"))
    app.config["TESTING"] = True
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\b2b"
    t = c.post("/strumenti/salva-atecod/elabora", content_type="multipart/form-data",
               data={"file": (io.BytesIO(elenco(["C1", "C2"])), "Ordine 12.xlsx")}).get_data(as_text=True)
    link = re.search(r'href="(/strumenti/salva-atecod/scarica/[0-9a-f]{32})"', t).group(1)
    f = c.get(link)
    assert "Ordine 12.atecod" in f.headers["Content-Disposition"] and f.data == b"C1\r\nC2\r\n"
    assert app.extensions["portale"]["registro"].ultimi()[0]["dettaglio"] == "2 righe nel file .atecod"
    altro = app.test_client()
    altro.environ_base["HTTP_X_UTENTE"] = "SCOUT\\altro"
    assert altro.get("/strumenti/salva-atecod/").status_code == 403
