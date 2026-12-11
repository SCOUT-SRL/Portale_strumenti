"""Prospetto saldi: aggiornamento del FILE DEI SALDI dalla vista Prospetto_Esistenze (regole di sincronizza_saldi)."""

import io
import re
import time
from decimal import Decimal

import pytest
from conftest import FonteFinta
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.table import Table, TableColumn

from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import prospetto_saldi as ps

INTEST = ["Brand", "ModelloVariante", "Descrizione Modello", "Esi_Tot", "Scout_e_Unic", "Outlet", "Affiliati",
          "ORDINI 27PE", "VEND.SCOUT-UNIC DAL 01-04-26", "VEND.TOT DAL 01-04-26", "DATA LAST ACQ", "NOTE", "MARKUP"]


def file_saldi(righe, tabella=True, query=False, formula=True, estensione="xlsx") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Prospetto_esistenze"
    ws.append(INTEST)
    for i, (brand, mv, esi) in enumerate(righe, start=2):
        ws.append([brand, mv, f"descr {mv}", esi, esi, 0, 0, 1, 2, 3, "01/10/2026", f"nota {mv}",
                   f"=D{i}*2" if formula else 5])
        ws.cell(i, 4).font = Font(color="FF0000")
    ultima = len(righe) + 1
    if tabella:
        t = Table(displayName="Tabella_Prospetto_esistenze", ref=f"A1:M{ultima}")
        t._initialise_columns()
        if query:
            t.tableType = "queryTable"
            for n, c in enumerate(t.tableColumns, start=1):
                c.queryTableFieldId = n
        ws.add_table(t)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def vista(*righe):
    """Righe della vista come le restituisce pyodbc (Decimal per i numeri, testo per la data)."""
    out = []
    for mv, esi, brand in righe:
        out.append({"Brand": brand, "ModelloVariante": mv, "Descrizione Modello": f"nuova {mv}",
                    "Esi_Tot": Decimal(esi), "Scout_e_Unic": Decimal(esi), "Outlet": Decimal(0),
                    "Affiliati": None, "ORDINI 27PE": Decimal(1), "VEND.SCOUT-UNIC DAL 01-04-26": Decimal("2"),
                    "VEND.TOT DAL 01-04-26": Decimal(3), "DATA LAST ACQ": "05/12/2026", "Colonna in più": "x"})
    return out


def elabora(dati, righe_vista, regole=None):
    out, esito = ps.elabora(dati, "FILE DEI SALDI.xlsx", righe_vista, regole)
    return load_workbook(io.BytesIO(out)).active, esito


def voce(esito, inizio):
    return next(v for k, v in esito.voci if k.startswith(inizio))


def test_aggiorna_azzera_aggiunge():
    dati = file_saldi([("A", "MV1", 5), ("B", "MV2", 3), ("C", "MV9", 4)])
    ws, esito = elabora(dati, vista(("MV2", 7, "B"), ("MV1", 5, "A"), ("MV5", 2, "E"), ("MV3", 1, "D")))
    # MV1: Esi uguale ma Affiliati NULL -> 0 (era 0), data cambiata -> aggiornata
    assert [ws.cell(r, 2).value for r in range(2, 7)] == ["MV1", "MV2", "MV9", "MV3", "MV5"]
    assert ws["D3"].value == 7 and ws["E3"].value == 7 and ws["K3"].value == "05/12/2026"
    assert ws["C3"].value == "descr MV2"                                   # anagrafica delle righe esistenti intatta
    assert ws["L3"].value == "nota MV2"                                    # colonne manuali intatte
    assert [ws.cell(4, c).value for c in range(4, 12)] == [0, 0, 0, 0, 0, 0, 0, None]   # MV9 non più nella vista
    assert ws["L4"].value == "nota MV9"
    # righe nuove in ordine di codice, con le colonne della vista, la formula e lo stile dell'ultima riga
    assert ws["A5"].value == "D" and ws["C5"].value == "nuova MV3" and ws["D5"].value == 1
    assert ws["L5"].value is None and ws["M5"].value == "=D5*2" and ws["M6"].value == "=D6*2"
    assert ws["D6"].font.color.rgb == "00FF0000"
    assert ws.tables["Tabella_Prospetto_esistenze"].ref == "A1:M6"
    assert voce(esito, "Aggiornate") == 2 and voce(esito, "Azzerate") == 1 and voce(esito, "Aggiunte") == 2
    assert voce(esito, "Righe nel file") == 5 and esito.righe == 5
    assert any("MV9" in a for a in esito.avvisi) and any("MV3, MV5" in a for a in esito.avvisi)


def test_elenco_delle_modifiche():
    dati = file_saldi([("A", "MV1", 5), ("B", "MV2", 3), ("C", "MV9", 4)])
    _, esito = elabora(dati, vista(("MV2", 7, "B"), ("MV1", 5, "A"), ("MV3", 1, "D")))
    m = {(k, tipo, col): (prima, dopo) for k, tipo, _, col, prima, dopo in esito.modifiche}
    assert m[("MV2", "Aggiornata", "Esi_Tot")] == (3, 7)
    assert ("MV1", "Aggiornata", "Esi_Tot") not in m                         # valore uguale: non elencato
    assert m[("MV1", "Aggiornata", "DATA LAST ACQ")] == ("01/10/2026", "05/12/2026")
    assert m[("MV9", "Azzerata", "Esi_Tot")] == (4, 0) and ("MV9", "Azzerata", "Outlet") not in m  # era già 0
    assert m[("MV9", "Azzerata", "DATA LAST ACQ")] == ("01/10/2026", None)
    assert m[("MV3", "Aggiunta", "Esi_Tot")] == (None, 1)
    wb = load_workbook(io.BytesIO(ps.crea_modifiche(esito, "10/12/2026 15:00")))
    righe = list(wb["Modifiche"].iter_rows(values_only=True))
    assert righe[0] == ("ModelloVariante", "Tipo", "Riga nel file", "Colonna", "Valore prima", "Valore nuovo")
    assert len(righe) == len(esito.modifiche) + 1 and righe[1][1] == "Aggiornata"
    assert ("MV2", "Aggiornata", 3, "Esi_Tot", 3, 7) in righe
    assert wb["Riepilogo"]["B1"].value == "10/12/2026 15:00"
    assert ps.nome_modifiche("FILE DEI SALDI.xlsx") == "FILE DEI SALDI_modifiche.xlsx"


def test_rilanciato_tutto_allineato():
    dati = file_saldi([("A", "MV1", 5), ("B", "MV2", 3)])
    v = vista(("MV1", 5, "A"), ("MV2", 3, "B"), ("MV3", 4, "C"))
    out, _ = ps.elabora(dati, "f.xlsx", v)
    _, esito = elabora(out, v)
    assert voce(esito, "Aggiornate") == 0 and voce(esito, "Già allineate") == 3 and voce(esito, "Aggiunte") == 0


@pytest.mark.parametrize("a, b, uguali", [
    (5, Decimal(5), True), (5.0, 5, True), (None, "", True), ("", None, True), (None, 0, False),
    ("01/10/2026", "01/10/2026", True), (" x ", "x", True), (3, 4, False),
])
def test_confronto_tollerante(a, b, uguali):
    assert ps._uguali(a, ps._valore(b)) is uguali


def test_formula_scritta_a_mano_non_si_copia():
    dati = file_saldi([("A", "MV1", 5), ("B", "MV2", 3)], formula=False)
    ws, _ = elabora(dati, vista(("MV1", 5, "A"), ("MV2", 3, "B"), ("MV3", 1, "C")))
    assert ws["M4"].value is None


def test_collegamento_alla_query_tolto():
    dati = file_saldi([("A", "MV1", 5)], query=True)
    ws, esito = elabora(dati, vista(("MV1", 6, "A")))
    t = ws.tables["Tabella_Prospetto_esistenze"]
    assert t.tableType is None and all(c.queryTableFieldId is None for c in t.tableColumns)
    assert any("collegamento tolto" in a for a in esito.avvisi)


def test_filtro_del_foglio_allargato():
    wb = load_workbook(io.BytesIO(file_saldi([("A", "MV1", 5)], tabella=False)))
    wb.active.auto_filter.ref = "A1:M2"
    buf = io.BytesIO()
    wb.save(buf)
    ws, _ = elabora(buf.getvalue(), vista(("MV1", 5, "A"), ("MV2", 1, "B")))
    assert ws.auto_filter.ref == "A1:M3"


def test_colonne_mancanti_nel_file():
    wb = Workbook()
    wb.active.append(["ModelloVariante", "Esi_Tot"])
    wb.active.append(["MV1", 1])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="mancano le colonne: Scout_e_Unic"):
        ps.elabora(buf.getvalue(), "f.xlsx", vista(("MV1", 1, "A")))


def test_colonne_mancanti_nella_vista_e_vista_vuota():
    v = vista(("MV1", 1, "A"))
    del v[0]["Outlet"]
    with pytest.raises(ErroreFile, match="non ha le colonne: Outlet"):
        elabora(file_saldi([("A", "MV1", 5)]), v)
    with pytest.raises(ErroreFile, match="non ha restituito righe"):
        elabora(file_saldi([("A", "MV1", 5)]), [])


def test_nomi_colonne_indifferenti_a_maiuscole_e_ripetuti():
    v = [{k.upper(): x for k, x in r.items()} for r in vista(("MV1", 9, "A"), ("MV1", 1, "A"))]
    ws, esito = elabora(file_saldi([("A", "MV1", 5), ("A", "MV1", 5)]), v)
    assert ws["D2"].value == 9 and ws["D3"].value == 9                    # file: tutte le righe ripetute
    assert any("ripetuti nel file" in a for a in esito.avvisi)
    assert any("vista con un ModelloVariante ripetuto" in a for a in esito.avvisi)


def test_regole_dalla_configurazione():
    r = ps.Regole.da_config({"colonne_esistenze": ["Esi_Tot"], "colonne_data": []})
    assert r.aggiornate == ["Esi_Tot"]
    ws, _ = elabora(file_saldi([("A", "MV1", 5)]), vista(("MV1", 8, "A")), r)
    assert ws["D2"].value == 8 and ws["E2"].value == 5                    # Scout_e_Unic non più aggiornata
    assert ps.Regole.da_config(None).aggiornate == ps.ESISTENZE + ps.DATE


def test_config_yaml_come_lo_script():
    from pathlib import Path

    from shared.config_loader import ConfigLoader
    cfg = ConfigLoader(Path(__file__).resolve().parent.parent / "config.yaml").load()
    r = ps.Regole.da_config(cfg["strumenti"]["prospetto_saldi"])
    assert r.esistenze == ps.ESISTENZE and r.date == ps.DATE and r.chiave == "ModelloVariante"


def test_nome_risultato():
    assert ps.nome_risultato("FILE DEI SALDI.xlsx") == "FILE DEI SALDI_aggiornato.xlsx"
    assert ps.nome_risultato("Saldi.xlsm") == "Saldi_aggiornato.xlsm"


def _app(tmp_path, fonte):
    cfg = {"accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "ordini_marca", "nome": "Ordini marca", "gruppi": []}],
           "strumenti": {"prospetto_saldi": {"reparti": ["ordini_marca"], "utenti": ["rmosca"]}}}

    class Sorv:
        def esegui(self, lettura, annulla, passo, messaggio=""):
            passo(messaggio)
            return lettura()

    app = crea_app(dict(cfg, dati=str(tmp_path)), fonte, riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: [], sorveglianza=Sorv())
    app.config["TESTING"] = True
    return app


def _attendi(c, url):
    for _ in range(100):
        t = c.get(url).get_data(as_text=True)
        if "Elaborazione in corso" not in t and "In coda" not in t:
            return t
        time.sleep(0.05)
    raise AssertionError("elaborazione non finita")


def test_pagina(tmp_path):
    fonte = FonteFinta(prospetto=vista(("MV1", 9, "A"), ("MV2", 1, "B")))
    app = _app(tmp_path, fonte)
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\rmosca"
    assert "ORDINI 27PE" in c.get("/strumenti/prospetto-saldi/").get_data(as_text=True)
    r = c.post("/strumenti/prospetto-saldi/avvia", content_type="multipart/form-data",
               data={"file": (io.BytesIO(file_saldi([("A", "MV1", 5)])), "FILE DEI SALDI.xlsx")})
    t = _attendi(c, r.headers["Location"])
    assert "Prospetto aggiornato" in t and "FILE DEI SALDI_aggiornato.xlsx" in t
    link = re.search(r'href="(/strumenti/prospetto-saldi/scarica/[0-9a-f]{32})"', t).group(1)
    f = c.get(link)
    assert "FILE DEI SALDI_aggiornato.xlsx" in f.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(f.data)).active["D2"].value == 9
    link_m = re.search(r'href="(/strumenti/prospetto-saldi/modifiche/[0-9a-f]{32})"', t).group(1)
    fm = c.get(link_m)
    assert "FILE DEI SALDI_modifiche.xlsx" in fm.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(fm.data))["Modifiche"]["A2"].value == "MV1"
    assert fonte.chiamate == [("prospetto",)]
    assert app.extensions["portale"]["registro"].ultimi()[0]["dettaglio"] == "2 righe nel file"
    altro = app.test_client()
    altro.environ_base["HTTP_X_UTENTE"] = "SCOUT\\altro"
    assert altro.get("/strumenti/prospetto-saldi/").status_code == 403


def test_pagina_file_sbagliato_non_legge_il_gestionale(tmp_path):
    fonte = FonteFinta(prospetto=vista(("MV1", 9, "A")))
    c = _app(tmp_path, fonte).test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\rmosca"
    wb = Workbook()
    wb.active.append(["Codice"])
    buf = io.BytesIO()
    wb.save(buf)
    t = c.post("/strumenti/prospetto-saldi/avvia", content_type="multipart/form-data",
               data={"file": (io.BytesIO(buf.getvalue()), "x.xlsx")}).get_data(as_text=True)
    assert "mancano le colonne" in t and fonte.chiamate == []
