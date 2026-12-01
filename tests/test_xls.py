"""File .xls (Excel 97-2003): conversione e giro completo. Il file di prova è stato salvato da Excel."""

import io
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from conftest import FonteFinta, articolo, foto_finta
from portale import xls
from portale.strumenti import info_articoli_foto as iaf

XLS = (Path(__file__).parent / "dati" / "elenco_97.xls").read_bytes()


def test_conversione_valori_e_formati():
    wb = xls.converti(XLS)
    assert wb.sheetnames == ["Elenco", "Altro"] and wb.active.title == "Elenco"
    ws = wb["Elenco"]
    assert ws["A1"].value == "Ordine di prova" and "A1:F1" in {str(r) for r in ws.merged_cells.ranges}
    assert ws.row_dimensions[1].height == 30
    assert [ws.cell(2, c).value for c in range(1, 7)] == ["MODELLO", "VARIANTE", "BRAND", "Prezzo", "Data", "FOTO"]
    assert ws["A2"].font.b and ws["A2"].fill.fgColor.rgb == "FFFFFF00"
    assert ws["D3"].value == 1234.5 and ws["D3"].number_format == "#,##0.00"
    assert ws["E3"].value == datetime(2026, 12, 1)                  # formula: resta il valore, come data
    assert ws["B4"].value == "01"                                   # testo con zero iniziale conservato
    assert ws.column_dimensions["A"].width == pytest.approx(18, abs=1)
    assert ws.column_dimensions["C"].width == pytest.approx(25, abs=1)


def test_xls_finto_messaggio_chiaro():
    with pytest.raises(iaf.ErroreFile, match="salvarlo come .xlsx"):
        iaf.apri(b"<html><table><tr><td>MODELLO</td></tr></table></html>", "export.xls")


def test_giro_completo_su_xls(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA"), "M201": articolo("M2", "01")},
                       foto={"M1AA": foto_finta(tmp_path, "a.jpg")})
    a = iaf.analizza(iaf.apri(XLS, "elenco_97.xls"), contenuto=XLS)
    assert a.riga_intestazione == 2 and a.codici == ["M1AA", "M201"] and a.colonna_foto == 6
    assert any("si restituisce come .xlsx" in av for av in a.avvisi)
    out, rp = iaf.elabora(XLS, "elenco_97.xls", fonte)
    ws = load_workbook(io.BytesIO(out)).active
    assert ws["C3"].value == "BRAND M1" and ws["C4"].value == "BRAND M2"
    assert rp.foto_inserite == 1 and rp.senza_foto == ["M201"]
    assert ws["D3"].number_format == "#,##0.00"


def test_nome_scaricato():
    assert xls.nome_xlsx("Ordine Marzo.XLS") == "Ordine Marzo.xlsx"
    assert xls.nome_xlsx("elenco.xlsx") == "elenco.xlsx"
