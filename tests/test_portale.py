"""Portale: accesso, permessi per reparto/gruppo/utente, giro completo dello strumento, registro d'uso."""

import io
import re

import pytest
from openpyxl import load_workbook

from conftest import con_gruppi, FonteFinta, articolo, xlsx
from portale.accesso import login_da_principal
from portale.app import STRUMENTI, crea_app
from portale.permessi import Permessi

CFG = {
    "dati": None,
    "accesso": {"dominio": "SCOUT", "amministratori": ["capo"]},
    "reparti": [{"id": "prodotto", "nome": "Prodotto", "gruppi": ["Portale_Prodotto"]},
                {"id": "logistica", "nome": "Logistica", "gruppi": ["Portale_Logistica"]}],
    "strumenti": {"info_articoli_foto": {"reparti": ["prodotto"], "gruppi": ["Speciali"], "utenti": ["ospite"]}},
}
GRUPPI = {"capo": [], "prod": ["Domain Users", "portale_prodotto"], "logi": ["Portale_Logistica"],
          "spec": ["Speciali"], "ospite": [], "nessuno": ["Domain Users"]}


@pytest.fixture
def crea(tmp_path):
    def _crea(fonte=None):
        cfg = con_gruppi(dict(CFG, dati=str(tmp_path / "data")), GRUPPI)
        app = crea_app(cfg, fonte or FonteFinta({"M1AA": articolo("M1", "AA")}),
                       riconosci=lambda req: req.headers.get("X-Utente"))
        app.config["TESTING"] = True
        return app
    return _crea


def _client(app, login):
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = f"SCOUT\\{login}"
    return c


# ------------------------------------------------------------------ accesso e permessi

def test_login_da_principal():
    assert login_da_principal("SCOUT\\ARossetto", "SCOUT") == "arossetto"
    assert login_da_principal("arossetto@SCOUT.LOC", "SCOUT") == "arossetto"
    assert login_da_principal("ALTRO\\x", "SCOUT") is None
    assert login_da_principal("", "SCOUT") is None


def test_permessi():
    gruppi = {g: {"membri": m["membri"]} for g, m in con_gruppi({}, GRUPPI)["gruppi_iniziali"].items()}
    p = Permessi(dict(amministratori=["capo"], gruppi=gruppi, reparti=CFG["reparti"], strumenti=CFG["strumenti"]),
                 STRUMENTI)
    assert p.puo_usare("capo", "info_articoli_foto")                           # amministratore
    assert p.puo_usare("prod", "info_articoli_foto")                           # gruppo del reparto (maiuscole)
    assert p.puo_usare("spec", "info_articoli_foto")                           # gruppo dello strumento
    assert p.puo_usare("OSPITE", "info_articoli_foto")                         # utente dello strumento
    assert not p.puo_usare("logi", "info_articoli_foto")                       # altro reparto
    assert not p.puo_usare("nessuno", "info_articoli_foto")
    assert not p.puo_usare("capo", "inesistente")
    assert [r for r, _ in p.home("prod")] == ["Prodotto"]
    assert p.home("logi") == []
    assert p.gruppi_di("PROD") == ["Domain Users", "portale_prodotto"]


def test_senza_utente_chiede_negotiate(crea):
    r = crea().test_client().get("/")
    assert r.status_code == 401 and "Negotiate" in r.headers.getlist("WWW-Authenticate")


def test_salute_senza_accesso(crea):
    r = crea().test_client().get("/salute")
    assert r.status_code == 200 and r.json["stato"] == "ok"


def test_altro_dominio_rifiutato(crea):
    c = crea().test_client()
    c.environ_base["HTTP_X_UTENTE"] = "ALTRO\\prod"
    assert c.get("/").status_code == 403


def test_home_per_utente(crea):
    app = crea()
    assert "Info articoli e foto" in _client(app, "prod").get("/").get_data(as_text=True)
    testo = _client(app, "nessuno").get("/").get_data(as_text=True)
    assert "Nessuno strumento abilitato" in testo
    assert "Registro d" in _client(app, "capo").get("/").get_data(as_text=True)


def test_strumento_vietato_e_registro_solo_amministratori(crea):
    app = crea()
    assert _client(app, "logi").get("/strumenti/info-articoli-foto/").status_code == 403
    assert _client(app, "prod").get("/registro").status_code == 403
    assert _client(app, "capo").get("/registro").status_code == 200


# ------------------------------------------------------------------ giro completo

def _carica(c, contenuto, nome="elenco.xlsx"):
    return c.post("/strumenti/info-articoli-foto/analizza",
                  data={"file": (io.BytesIO(contenuto), nome)}, content_type="multipart/form-data")


def test_giro_completo_e_registro(crea):
    app = crea()
    c = _client(app, "prod")
    r = _carica(c, xlsx([["MODELLO", "VARIANTE", "BRAND"], ["M1", "AA"], ["M9", "ZZ"]]))
    testo = r.get_data(as_text=True)
    assert r.status_code == 200 and "MODELLO + VARIANTE" in testo and "BRAND" in testo
    token = re.search(r"/elabora/([0-9a-f]{32})", testo).group(1)
    r = c.post(f"/strumenti/info-articoli-foto/elabora/{token}", data={"foglio": "Foglio1", "foto": "no"})
    testo = r.get_data(as_text=True)
    assert "Fatto" in testo and "M9ZZ" in testo
    r = c.get(f"/strumenti/info-articoli-foto/scarica/{token}")
    assert r.status_code == 200 and "elenco.xlsx" in r.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(r.data)).active["C2"].value == "BRAND M1"
    # un altro utente non vede il lavoro
    altro = _client(app, "spec")
    assert altro.get(f"/strumenti/info-articoli-foto/scarica/{token}").status_code == 404
    # registro
    righe = app.extensions["portale"]["registro"].ultimi()
    assert righe[0]["login"] == "prod" and righe[0]["esito"] == "ok" and righe[0]["file"] == "elenco.xlsx"


def test_file_sbagliato_resta_sulla_pagina(crea):
    c = _client(crea(), "prod")
    r = _carica(c, b"abc", "vecchio.xls")
    assert r.status_code == 200 and "Excel 97-2003" in r.get_data(as_text=True)
    r = _carica(c, b"abc", "testo.txt")
    assert r.status_code == 200 and "Caricare un file Excel" in r.get_data(as_text=True)


def test_xls_si_scarica_come_xlsx(crea):
    from pathlib import Path
    c = _client(crea(), "prod")
    testo = _carica(c, (Path(__file__).parent / "dati" / "elenco_97.xls").read_bytes(), "Ordine.xls").get_data(as_text=True)
    token = re.search(r"/elabora/([0-9a-f]{32})", testo).group(1)
    c.post(f"/strumenti/info-articoli-foto/elabora/{token}", data={"foglio": "Elenco"})
    r = c.get(f"/strumenti/info-articoli-foto/scarica/{token}")
    assert r.status_code == 200 and "Ordine.xlsx" in r.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(r.data)).active["C3"].value == "BRAND M1"


def test_errore_del_database_registrato(crea):
    class Rotta(FonteFinta):
        def dati_articoli(self, codici, per_mv):
            raise RuntimeError("timeout")
    app = crea(Rotta())
    c = _client(app, "prod")
    testo = _carica(c, xlsx([["MODELLOVARIANTE"], ["M1AA"]])).get_data(as_text=True)
    token = re.search(r"/elabora/([0-9a-f]{32})", testo).group(1)
    r = c.post(f"/strumenti/info-articoli-foto/elabora/{token}", data={"foglio": "Foglio1"})
    assert "non riuscita" in r.get_data(as_text=True)
    assert app.extensions["portale"]["registro"].ultimi()[0]["esito"] == "errore"


def test_token_non_valido(crea):
    c = _client(crea(), "prod")
    assert c.get("/strumenti/info-articoli-foto/scarica/..%2F..%2Fconfig").status_code == 404
    assert c.get("/strumenti/info-articoli-foto/anteprima/" + "0" * 32).status_code == 404
