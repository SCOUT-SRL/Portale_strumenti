"""Controllo capienza espositiva: stessi prospetti della macro Ver3, con dati finti."""

import io
import re
import time

import pytest
from openpyxl import Workbook, load_workbook

from conftest import FonteFinta
from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import controllo_capienza as cc


def riga(negozio, mv, cat, esistenza, conteggio=1.0, bs="S", stagione="NEW"):
    return {"Negozio": negozio, "BrandSuper": bs, "ModelloVariante": mv, "TabTaglie": "C", "SiglaStagione": "26PE",
            "Stagione": stagione, "Brand": "B", "Gruppo_Super": "TOP", "Categoria": cat, "GR_DES": "X",
            "Settore": "MEN", "Esistenza": float(esistenza), "Conteggio": conteggio}


VISTA = [
    riga("BOLOGNA", "A1", "ABBIGLIAMENTO", 10, 1.0, "S", "NEW"),
    riga("BOLOGNA", "A2", "ABBIGLIAMENTO", 4, 0.5, "X", "OLD"),
    riga("BOLOGNA", "A3", "ACCESSORI", 6, 1.0, "S", "NEW"),
    riga("BOLOGNA", "A4", "BAMBINO", 2, 1.0, "X", "NEW"),            # nessuna capienza BAMBINO a Bologna
    riga("BOLOGNA", "A5", "SUB-DUED", 5, 1.0, "Z", "OLD"),
    riga("MILANO", "A1", "ABBIGLIAMENTO", 8, 1.0, "S", "NEW"),
    riga("ORDINI AFFILIATI", "A1", "ABBIGLIAMENTO", 100, 1.0, "S", "NEW"),
]
CAPIENZE = [("NEGOZIO", "CATEGORIA", "CAPIENZA ESPOSITIVA"),
            ("BOLOGNA", "ABBIGLIAMENTO", 2), ("BOLOGNA", "ACCESSORI", 1), ("BOLOGNA", "SUB-DUED", 4),
            ("MILANO", "ABBIGLIAMENTO", 1), ("MILANO", "ACCESSORI", 3),        # Milano senza accessori in vista
            ("ROMA", "ABBIGLIAMENTO", 10)]                                  # Roma senza esistenze


def file_capienze(righe=CAPIENZE, foglio="Capienza Espositiva", primo_foglio=None) -> bytes:
    wb = Workbook()
    ws = wb.active
    if primo_foglio:
        ws.title = primo_foglio
        ws = wb.create_sheet(foglio)
    else:
        ws.title = foglio
    for r in righe:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ file delle capienze

def test_lettura_capienze_e_foglio_giusto():
    c = cc.leggi_capienze(file_capienze(primo_foglio="Note"), "Tabella.xlsx")
    assert c.valori[("BOLOGNA", "ABBIGLIAMENTO")] == 2 and c.righe == 6 and not c.avvisi


def test_capienze_intestazione_sbagliata():
    with pytest.raises(ErroreFile, match="NEGOZIO, CATEGORIA"):
        cc.leggi_capienze(file_capienze([("Negozio", "Qta")]), "x.xlsx")


def test_capienze_righe_non_numeriche_e_ripetute():
    righe = CAPIENZE[:2] + [("BOLOGNA", "ACCESSORI", "tanti"), ("BOLOGNA", "ABBIGLIAMENTO", 3), (None, None, None)]
    c = cc.leggi_capienze(file_capienze(righe), "x.xlsx")
    assert c.valori == {("BOLOGNA", "ABBIGLIAMENTO"): 5}
    assert any("non numerica" in a for a in c.avvisi) and any("ripetuto" in a for a in c.avvisi)


def test_capienze_vuote():
    with pytest.raises(ErroreFile, match="non ci sono capienze"):
        cc.leggi_capienze(file_capienze(CAPIENZE[:1]), "x.xlsx")


# ------------------------------------------------------------------ calcolo

@pytest.fixture
def prospetti():
    return cc.calcola([dict(r) for r in VISTA], cc.leggi_capienze(file_capienze(), "x.xlsx"), {"ORDINI AFFILIATI"})


def test_controllo_capienza(prospetti):
    righe = {(r[1], r[2]): r[3:] for r in prospetti.controllo}
    assert righe[("BOLOGNA", "ABBIGLIAMENTO")] == (1.5, 2, -0.25)          # (1 + 0,5 - 2) / 2
    assert righe[("BOLOGNA", "ACCESSORI")] == (1.0, 1, 0.0)
    assert righe[("BOLOGNA", "BAMBINO")] == (1.0, None, None)              # senza capienza: differenza vuota
    assert ("BOLOGNA", "SUB-DUED") not in righe                            # SUB-DUED escluso, come la macro
    assert righe[("MILANO", "ACCESSORI")] == (0.0, 3, -1.0)                # capienza senza esistenze
    assert righe[("ROMA", "ABBIGLIAMENTO")] == (0.0, 10, -1.0)
    assert righe[("Totale BOLOGNA", "")] == (3.5, 3, pytest.approx(1 / 6))
    tot = prospetti.controllo[-1]
    assert tot[0] == "generale" and tot[3] == 4.5 and tot[4] == 17
    assert not any("ORDINI" in str(r[1]) for r in prospetti.controllo)


def test_brand_super(prospetti):
    righe = {(r[1], r[2]): r[3:] for r in prospetti.brand_super}
    # Bologna: pezzi S 16, X 6, Z 5 (27); referenze S 2, X 1,5, Z 1 (4,5)
    assert righe[("BOLOGNA", "S")] == (16, pytest.approx(16 / 27), 2.0, pytest.approx(2 / 4.5))
    assert righe[("BOLOGNA", "Z")][0] == 5
    assert righe[("Totale BOLOGNA", "")] == (27, 1.0, 4.5, 1.0)
    assert prospetti.brand_super[-1][3] == 35                              # 27 + 8, senza ORDINI AFFILIATI


def test_stagione_con_tutti_e_per_brand_super(prospetti):
    righe = {(r[1], r[2], r[3]): r[4:] for r in prospetti.stagione}
    assert righe[("TUTTI", "BOLOGNA", "NEW")] == (18, 3.0, pytest.approx(18 / 27))
    assert righe[("TUTTI", "BOLOGNA", "OLD")] == (9, 1.5, pytest.approx(9 / 27))
    assert righe[("X", "BOLOGNA", "OLD")] == (4, 0.5, pytest.approx(4 / 6))
    assert prospetti.stagione[0][1] == "TUTTI"


def test_subdued(prospetti):
    assert prospetti.subdued[0] == ("riga", "BOLOGNA", "SUB-DUED", 5, 4, 0.25)
    assert prospetti.subdued[-1][0] == "generale" and prospetti.subdued[-1][3] == 5


def test_esclusi_e_avvisi(prospetti):
    assert prospetti.esclusi == ["ORDINI AFFILIATI"] and prospetti.righe_vista == 6 and prospetti.negozi == 2
    assert any("ROMA" in a and "senza esistenze" in a for a in prospetti.avvisi)


def test_file_excel(prospetti):
    c = cc.leggi_capienze(file_capienze(), "x.xlsx")
    wb = load_workbook(io.BytesIO(cc.crea_excel(prospetti, c, "01/12/2026 16:10")))
    assert wb.sheetnames == ["CONTROLLO CAPIENZA ESPOSITIVA", "BRAND SUPER", "STAGIONE", "SUB-DUED",
                             "Esistenze_Controllo_Capienza"]
    ws = wb["CONTROLLO CAPIENZA ESPOSITIVA"]
    assert "01/12/2026 16:10" in ws["A1"].value
    assert [c.value for c in ws[2]] == ["NEGOZIO", "CATEGORIA", "NUMERO REFERENZE", "CAPIENZA ESP.", "DIFFERENZA %"]
    assert [c.value for c in ws[3]] == ["BOLOGNA", "ABBIGLIAMENTO", 1.5, 2, -0.25]
    assert ws["E3"].number_format == "0%"
    totale = next(r for r in ws.iter_rows(min_row=3) if r[0].value == "Totale BOLOGNA")
    assert totale[0].font.b
    dati = wb["Esistenze_Controllo_Capienza"]
    assert dati.max_row == 1 + 6 + 6                     # intestazione + 6 capienze + 6 righe di vista
    assert dati["A2"].value == "BOLOGNA" and dati["N2"].value == 2 and dati["I2"].value == "ABBIGLIAMENTO"


# ------------------------------------------------------------------ pagine

CFG = {"accesso": {"dominio": "SCOUT", "amministratori": ["capo"]},
       "reparti": [{"id": "visual", "nome": "Visual e negozi", "gruppi": ["Portale_Visual"]}],
       "strumenti": {"controllo_capienza": {"sezioni": ["visual"], "reparti": [],
                                            "gruppi": ["Controllo_capienza_espositiva"]}},
       "negozi_servizio_da_escludere": [90000060], "negozi_altro_da_escludere": [35]}
GRUPPI = {"cbolla": ["Controllo_capienza_espositiva"], "visual": ["Portale_Visual"], "capo": []}


@pytest.fixture
def app_fonte(tmp_path):
    def _crea(fonte, sorveglianza=None):
        app = crea_app(dict(CFG, dati=str(tmp_path / "data")), fonte,
                       riconosci=lambda req: req.headers.get("X-Utente"), gruppi_di=lambda l: GRUPPI.get(l, []),
                       sorveglianza=sorveglianza)
        app.config["TESTING"] = True
        return app
    return _crea


def _client(app, login):
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = f"SCOUT\\{login}"
    return c


def _attendi(c, url, secondi=10):
    fine = time.time() + secondi
    while time.time() < fine:
        testo = c.get(url).get_data(as_text=True)
        if "Elaborazione in corso" not in testo and "In coda" not in testo:
            return testo
        time.sleep(0.1)
    raise AssertionError("elaborazione non finita")


def test_permessi_gruppo_esistente(app_fonte):
    app = app_fonte(FonteFinta())
    assert "Controllo capienza espositiva" in _client(app, "cbolla").get("/").get_data(as_text=True)
    assert "Visual e negozi" in _client(app, "cbolla").get("/").get_data(as_text=True)
    assert _client(app, "visual").get("/strumenti/controllo-capienza/").status_code == 403   # solo il gruppo


def test_giro_completo(app_fonte):
    fonte = FonteFinta(esistenze=VISTA, negozi={90000060: "ORDINI AFFILIATI", 35: "FANO"})
    app = app_fonte(fonte)
    c = _client(app, "cbolla")
    r = c.post("/strumenti/controllo-capienza/avvia", data={"file": (io.BytesIO(file_capienze()), "Tabella.xlsx")},
               content_type="multipart/form-data")
    assert r.status_code == 302
    url = r.headers["Location"]
    testo = _attendi(c, url)
    assert "Prospetto pronto" in testo and "ORDINI AFFILIATI" in testo and "ROMA" in testo
    token = re.search(r"/stato/([0-9a-f]{32})", url).group(1)
    f = c.get(f"/strumenti/controllo-capienza/scarica/{token}")
    assert f.status_code == 200 and "Controllo capienza espositiva" in f.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(f.data)).sheetnames[0] == "CONTROLLO CAPIENZA ESPOSITIVA"
    assert ("negozi", [90000060, 35]) in fonte.chiamate
    reg = app.extensions["portale"]["registro"].ultimi()[0]
    assert reg["login"] == "cbolla" and reg["esito"] == "ok" and reg["strumento"] == "controllo_capienza"
    assert _client(app, "capo").get(url).status_code == 404          # il lavoro è di chi l'ha avviato


def test_file_capienze_sbagliato_subito(app_fonte):
    fonte = FonteFinta(esistenze=VISTA)
    c = _client(app_fonte(fonte), "cbolla")
    r = c.post("/strumenti/controllo-capienza/avvia", data={"file": (io.BytesIO(b"x"), "a.txt")},
               content_type="multipart/form-data")
    assert r.status_code == 200 and "Caricare un file Excel" in r.get_data(as_text=True)
    assert ("esistenze",) not in fonte.chiamate                          # la vista pesante non parte


def test_con_controllo_del_carico_tranquillo(app_fonte):
    from portale.carico import Sorveglianza
    from test_carico import stato
    fonte = FonteFinta(esistenze=VISTA)
    c = _client(app_fonte(fonte, Sorveglianza(lambda: stato(), ogni_s=0.01)), "cbolla")
    r = c.post("/strumenti/controllo-capienza/avvia", data={"file": (io.BytesIO(file_capienze()), "T.xlsx")},
               content_type="multipart/form-data")
    assert "Prospetto pronto" in _attendi(c, r.headers["Location"])


def test_gestionale_sotto_sforzo_non_parte(app_fonte):
    from portale.carico import Sorveglianza
    from test_carico import stato
    fonte = FonteFinta(esistenze=VISTA)
    sorv = Sorveglianza(lambda: stato(cpu=(95, 95)), dormi=lambda _s: None, attesa_riprova_s=30, attesa_massima_s=30)
    app = app_fonte(fonte, sorv)
    c = _client(app, "cbolla")
    r = c.post("/strumenti/controllo-capienza/avvia", data={"file": (io.BytesIO(file_capienze()), "T.xlsx")},
               content_type="multipart/form-data")
    testo = _attendi(c, r.headers["Location"])
    assert "sotto sforzo" in testo and "Riprovare più tardi" in testo
    reg = app.extensions["portale"]["registro"].ultimi()[0]
    assert reg["esito"] == "errore" and "sotto sforzo" in reg["dettaglio"]


def test_errore_del_gestionale(app_fonte):
    class Rotta(FonteFinta):
        def esistenze_capienza(self):
            raise RuntimeError("timeout")
    app = app_fonte(Rotta())
    c = _client(app, "cbolla")
    r = c.post("/strumenti/controllo-capienza/avvia", data={"file": (io.BytesIO(file_capienze()), "T.xlsx")},
               content_type="multipart/form-data")
    testo = _attendi(c, r.headers["Location"])
    assert "non riuscita" in testo
    assert app.extensions["portale"]["registro"].ultimi()[0]["esito"] == "errore"
