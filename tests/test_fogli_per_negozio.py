"""Fogli per negozio (macro CreaFogliPerNegozio_ver_2e0). Dati finti; il confronto con la macro vera è nel README."""

import io
import re

import pytest
from conftest import FonteFinta
from openpyxl import Workbook, load_workbook
from PIL import Image

from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.immagini import inserisci
from portale.strumenti import fogli_per_negozio as fp

DA = [" ravenna ", "PISA2", "Reggio", None, "RAVENNA", "C/LAVORO", "pisa2"]
A = ["PESARO", "napoli", " Bologna", "PISA2", "Lucca2", "PARMA2", None]


def lista(da=DA, a=A, colonna_a="A", foto=True, titolo="Foglio1"):
    wb = Workbook()
    ws = wb.active
    ws.title = titolo
    ws.append(["FOTO", "MODELLO VARIANTE", "Da", colonna_a, "PEZZI", "TOTALE"])
    for i, (d, x) in enumerate(zip(da, a), start=2):
        ws.append([None, f"MV{i}", d, x, i, f"=E{i}*2"])
        ws.row_dimensions[i].height = 50
        if foto:
            inserisci(ws, Image.new("RGB", (40, 50), "red"), 1, i, 2, 2, 40, 50)
    ws.column_dimensions["A"].width = 15
    ws.auto_filter.ref = f"A1:F{ws.max_row}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def elabora(dati=None, **k):
    out, esito = fp.elabora(dati or lista(**k), "lista.xlsx")
    return load_workbook(io.BytesIO(out)), esito


def test_fogli_come_la_macro():
    wb, esito = elabora()
    assert wb.sheetnames == ["Foglio1", "RAVENNA", "PISA", "REGGIO EMILIA", "C_LAVORO"]
    src = wb["Foglio1"]
    assert [src.cell(r, 3).value for r in range(2, 9)] == ["RAVENNA", "PISA", "REGGIO EMILIA", None, "RAVENNA",
                                                           "C/LAVORO", "PISA"]
    assert [src.cell(r, 4).value for r in range(2, 9)] == ["PESARO", "NAPOLI", "BOLOGNA", "PISA", "LUCCA", "PARMA", None]
    assert src.auto_filter.ref is None and wb.active.title == "Foglio1" and len(src._images) == 7
    rav = wb["RAVENNA"]
    assert [c.value for c in rav[1]] == ["FOTO", "MODELLO VARIANTE", "Da", "A", "PEZZI", "TOTALE"]
    assert [rav.cell(r, 2).value for r in (2, 3)] == ["MV2", "MV6"]
    assert sorted(im.anchor._from.row + 1 for im in rav._images) == [2, 3]
    assert rav.column_dimensions["A"].width == 15 and rav.row_dimensions[2].height == 50
    assert rav.column_dimensions["B"].width > 10                       # adattata al testo
    assert [wb["PISA"].cell(r, 2).value for r in (2, 3)] == ["MV3", "MV8"]
    assert ("Foto copiate", 6) in esito.voci and ("Nomi di negozio sistemati (Da/A)", 9) in esito.voci
    assert any("C/LAVORO" in a and "C_LAVORO" in a for a in esito.avvisi)


def test_formule_righe_vicine_e_lontane():
    wb, _ = elabora(da=["ROMA", "ROMA", "MILANO", "ROMA"], a=["X"] * 4)
    # ROMA: righe 2,3,5 non vicine -> come Excel (copia di righe filtrate) le formule restano solo se il file non ha
    # i valori calcolati (file non salvato da Excel); MILANO: una riga, formula adattata alla nuova posizione
    assert wb["MILANO"]["F2"].value == "=E2*2"
    src, dst, val = Workbook().active, Workbook().active, Workbook().active
    src["A5"], val["A5"] = "=B5*2", 8
    fp._copia_riga(src, dst, 5, 2, val)
    assert dst["A2"].value == 8
    fp._copia_riga(src, dst, 5, 3)
    assert dst["A3"].value == "=B3*2"


def test_rilanciata_rifa_i_fogli():
    out, _ = fp.elabora(lista(), "lista.xlsx")
    wb, _ = elabora(out)
    assert wb.sheetnames == ["Foglio1", "RAVENNA", "PISA", "REGGIO EMILIA", "C_LAVORO"]
    assert wb["RAVENNA"].max_row == 3


def test_foglio_di_partenza_con_nome_di_negozio():
    wb, esito = elabora(titolo="ROMA", da=["ROMA", "MILANO"], a=["X", "Y"])
    assert wb.sheetnames == ["ROMA", "ROMA 2", "MILANO"]
    assert any("foglio di partenza" in a for a in esito.avvisi)


def test_senza_colonna_a():
    wb, esito = elabora(colonna_a="A NEGOZIO")
    assert wb["Foglio1"]["D3"].value == "napoli"                        # non sistemata, come la macro
    assert any("'A' non è stata trovata" in a for a in esito.avvisi)


@pytest.mark.parametrize("k, messaggio", [
    (dict(da=[None, None], a=["X", "Y"]), "Nessun dato"),
])
def test_errori(k, messaggio):
    with pytest.raises(ErroreFile, match=messaggio):
        elabora(**k)


def test_senza_colonna_da():
    wb = Workbook()
    wb.active.append(["MODELLO", "NEGOZIO"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="colonna 'DA'"):
        fp.elabora(buf.getvalue(), "x.xlsx")


def test_elenco_nomi_dalla_configurazione():
    nomi = fp.prepara_nomi({" udine2 ": "Udine", "PISA2": "PISA"})       # chiavi e valori come le celle sistemate
    assert nomi == {"UDINE2": "UDINE", "PISA2": "PISA"}
    out, _ = fp.elabora(lista(da=["udine2", "REGGIO"], a=["PISA2", "X"]), "l.xlsx", nomi)
    wb = load_workbook(io.BytesIO(out))
    assert wb.sheetnames == ["Foglio1", "UDINE", "REGGIO"]               # REGGIO non è più nell'elenco
    assert fp.prepara_nomi(None) is fp.NOMI and fp.prepara_nomi({}) == {}


def test_config_yaml_ha_l_elenco_della_macro():
    from pathlib import Path

    from shared.config_loader import ConfigLoader
    cfg = ConfigLoader(Path(__file__).resolve().parent.parent / "config.yaml").load()
    assert fp.prepara_nomi(cfg["strumenti"]["fogli_per_negozio"]["nomi_negozi"]) == fp.NOMI


def test_nome_risultato():
    assert fp.nome_risultato("Lista.xlsx") == "Lista.xlsx" and fp.nome_risultato("Lista.xls") == "Lista.xlsx"


def test_pagina(tmp_path):
    cfg = {"accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "distribuzione", "nome": "Distribuzione", "gruppi": ["Portale_Distribuzione"]}],
           "strumenti": {"fogli_per_negozio": {"reparti": ["distribuzione"],
                                               "nomi_negozi": {"RAVENNA": "RAVENNA CENTRO"}}}}
    app = crea_app(dict(cfg, dati=str(tmp_path)), FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: ["Portale_Distribuzione"] if l == "cbolla" else [])
    app.config["TESTING"] = True
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\cbolla"
    t = c.post("/strumenti/fogli-per-negozio/elabora", content_type="multipart/form-data",
               data={"file": (io.BytesIO(lista()), "Spostamenti week 50.xlsx")}).get_data(as_text=True)
    assert "Fogli per negozio" in t and "RAVENNA CENTRO (2)" in t     # elenco nomi dalla configurazione
    link = re.search(r'href="(/strumenti/fogli-per-negozio/scarica/[0-9a-f]{32})"', t).group(1)
    f = c.get(link)
    assert "Spostamenti week 50.xlsx" in f.headers["Content-Disposition"]
    assert app.extensions["portale"]["registro"].ultimi()[0]["dettaglio"] == "6 righe copiate"
    altro = app.test_client()
    altro.environ_base["HTTP_X_UTENTE"] = "SCOUT\\altro"
    assert altro.get("/strumenti/fogli-per-negozio/").status_code == 403
