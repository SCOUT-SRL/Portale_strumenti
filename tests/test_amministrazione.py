"""Pagina dei permessi dalla 0.12.0 (niente gruppi, strumenti assegnati agli utenti): primo avvio da config.yaml,
conversione del file della 0.10/0.11 con i gruppi, griglia utenti x strumenti, scheda utente, scheda strumento,
controllo degli utenti in AD, storico, esporta/importa, accessi, "Vedi come"."""

import io
import json
import re
from pathlib import Path

import pytest

from conftest import FonteFinta, articolo, verifica_finta
from portale.app import STRUMENTI, crea_app
from portale.archivio_permessi import ArchivioPermessi, ErrorePermessi, elenco, espandi_gruppi, utenti_validi
from portale.permessi import Permessi

IDS = [s.id for s in STRUMENTI]

CFG = {
    "accesso": {"dominio": "SCOUT", "amministratori": ["capo"]},
    "reparti": [{"id": "prodotto", "nome": "Prodotto"}, {"id": "logistica", "nome": "Logistica"}],
    "strumenti": {"info_articoli_foto": {"sezioni": ["prodotto"], "utenti": ["prod", "ospite", "SCOUT\\Fantasma"]},
                  "controllo_capienza": {"sezioni": ["logistica"], "utenti": ["ospite"]}},
}

# file della 0.10/0.11 (versione 2): gruppi, gruppi dei reparti, gruppi e utenti degli strumenti
V2 = {"versione": 2,
      "gruppi": {"Prodotto": {"descrizione": "", "membri": ["prod", "doppio"]},
                 "Capienza": {"descrizione": "", "membri": ["doppio", "visual"]},
                 "Vuoto": {"descrizione": "", "membri": []}},
      "reparti": {"prodotto": ["Prodotto"], "logistica": ["Vuoto"]},
      "strumenti": {"info_articoli_foto": {"reparti": ["prodotto"], "sezioni": ["prodotto"], "gruppi": [],
                                           "utenti": ["ospite"]},
                    "controllo_capienza": {"reparti": [], "sezioni": ["logistica"], "gruppi": ["Capienza"],
                                           "utenti": []},
                    "spostamenti": {"reparti": ["logistica"], "sezioni": ["logistica"], "gruppi": [], "utenti": []}}}


@pytest.fixture
def crea(tmp_path):
    chiamate = []

    def verifica(login):
        chiamate.append(login)
        return verifica_finta(login)

    def _crea(cfg=None):
        app = crea_app(dict(cfg or CFG, dati=str(tmp_path / "data")), FonteFinta({"M1AA": articolo("M1", "AA")}),
                       riconosci=lambda req: req.headers.get("X-Utente"), verifica_utente=verifica)
        app.config["TESTING"] = True
        app.chiamate_ad = chiamate
        return app
    return _crea


def _client(app, login):
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = f"SCOUT\\{login}"
    return c


def _csrf(c):
    pagina = c.get("/amministrazione/").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', pagina).group(1)


def _vede(app, login, id_strumento="info_articoli_foto"):
    return app.extensions["portale"]["permessi"].puo_usare(login, id_strumento)


def _file(tmp_path):
    return json.loads((tmp_path / "data" / "permessi.json").read_text(encoding="utf-8"))


def _post(c, url, **dati):
    return c.post(url, data=dict(dati, csrf=_csrf(c)), follow_redirects=True)


def _storia(app):
    return app.extensions["portale"]["registro"].modifiche()


# ------------------------------------------------------------------ valori

def test_elenco_separatori_spazi_e_doppioni():
    assert elenco(" A , b;\nB\r\n  c  d ,, ") == ["A", "b", "c d"]


def test_utenti_tolgono_dominio_e_maiuscole():
    assert utenti_validi("SCOUT\\RMosca, rmosca, egalassi@scout.loc") == ["rmosca", "egalassi"]
    assert utenti_validi(["CBolla"]) == ["cbolla"]
    with pytest.raises(ErrorePermessi):
        utenti_validi("Roberta Mosca")


def test_espandi_gruppi_stessi_accessi_della_versione_con_gruppi():
    s = espandi_gruppi(V2["gruppi"], V2["reparti"], V2["strumenti"], IDS)
    assert s["info_articoli_foto"] == {"sezioni": ["prodotto"], "utenti": ["doppio", "ospite", "prod"]}
    assert s["controllo_capienza"] == {"sezioni": ["logistica"], "utenti": ["doppio", "visual"]}
    assert s["spostamenti"] == {"sezioni": ["logistica"], "utenti": []}                  # gruppo vuoto
    assert s["prospetto_saldi"] == {"sezioni": [], "utenti": []}                          # non citato
    # sezioni mancanti = reparti (vecchio config.yaml); nomi di gruppo senza maiuscole
    s = espandi_gruppi({"G": {"membri": ["A"]}}, {"prodotto": ["g"]}, {"esporta_foto": {"reparti": ["prodotto"]}}, IDS)
    assert s["esporta_foto"] == {"sezioni": ["prodotto"], "utenti": ["a"]}


# ------------------------------------------------------------------ primo avvio e conversione

def test_primo_avvio_prende_tutto_da_config(crea, tmp_path):
    app = crea()
    d = _file(tmp_path)
    assert d["versione"] == 3 and set(d) == {"versione", "strumenti"}
    assert d["strumenti"]["info_articoli_foto"] == {"sezioni": ["prodotto"], "utenti": ["fantasma", "ospite", "prod"]}
    assert d["strumenti"]["spostamenti"] == {"sezioni": [], "utenti": []}
    assert _vede(app, "prod") and _vede(app, "OSPITE", "controllo_capienza") and not _vede(app, "prod", "controllo_capienza")
    m = _storia(app)
    assert len(m) == 1 and m[0]["campo"] == "importati"


def test_primo_avvio_da_config_vecchio_con_gruppi(crea, tmp_path):
    vecchio = {"accesso": CFG["accesso"],
               "reparti": [{"id": "prodotto", "nome": "Prodotto", "gruppi": ["Prodotto"]}],
               "gruppi_iniziali": {"Prodotto": {"membri": ["prod"]}},
               "strumenti": {"info_articoli_foto": {"reparti": ["prodotto"], "utenti": ["ospite"]}}}
    app = crea(vecchio)
    assert _file(tmp_path)["strumenti"]["info_articoli_foto"]["utenti"] == ["ospite", "prod"]
    assert _vede(app, "prod")


def test_file_con_i_gruppi_si_converte_e_resta_la_copia(crea, tmp_path):
    (tmp_path / "data").mkdir()
    testo = json.dumps(V2, ensure_ascii=False)
    (tmp_path / "data" / "permessi.json").write_text(testo, encoding="utf-8")
    app = crea()
    d = _file(tmp_path)
    assert d["versione"] == 3
    assert d["strumenti"]["info_articoli_foto"]["utenti"] == ["doppio", "ospite", "prod"]   # non da config.yaml
    assert _vede(app, "doppio") and _vede(app, "doppio", "controllo_capienza") and _vede(app, "visual", "controllo_capienza")
    assert not _vede(app, "visual") and not _vede(app, "fantasma")
    copie = list((tmp_path / "data").glob("permessi.json.v2-*"))
    assert len(copie) == 1 and copie[0].read_text(encoding="utf-8") == testo
    m = _storia(app)
    assert [x["campo"] for x in m] == ["convertiti"] and m[0]["prima"] == "3 gruppi"
    crea()                                                    # al riavvio niente nuova conversione
    assert len(list((tmp_path / "data").glob("permessi.json.v2-*"))) == 1


def test_dopo_il_primo_avvio_config_non_conta_piu(crea, tmp_path):
    app = crea()
    _post(_client(app, "capo"), "/amministrazione/griglia", righe=["prod"], p=["prod|controllo_capienza"])
    altro = dict(CFG, strumenti={"info_articoli_foto": {"sezioni": ["prodotto"], "utenti": ["logi"]}})
    app2 = crea(altro)                                        # riavvio con un config.yaml diverso
    assert _vede(app2, "prod", "controllo_capienza") and not _vede(app2, "logi")
    assert [m["campo"] for m in _storia(app2)].count("importati") == 1


def test_file_rovinato_si_mette_da_parte(crea, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "permessi.json").write_text('{"strumenti": {}}', encoding="utf-8")
    app = crea()
    assert _vede(app, "prod")
    assert list((tmp_path / "data").glob("permessi.json.scartato-*"))


def test_config_yaml_vero_come_la_produzione(tmp_path):
    """config.yaml = permessi in produzione dall'11/12/2026: chi ha la macro a menu nel censimento del 01/12
    (Macro_Excel_e_utenti_2026-12-01.docx), Controllo capienza al gruppo AD ricopiato."""
    from shared.config_loader import ConfigLoader
    cfg = ConfigLoader(Path(__file__).resolve().parent.parent / "config.yaml").load()
    a = ArchivioPermessi(tmp_path / "p.json", cfg, STRUMENTI)
    p = Permessi(a.configurazione(), STRUMENTI)
    d = a.leggi()["strumenti"]
    conti = {i: len(d[i]["utenti"]) for i in IDS}
    assert conti == {"info_articoli_foto": 17, "controllo_capienza": 9, "export_paypal": 1, "vendite_ecommerce": 1,
                     "riepilogo_ordine": 7, "atecodtag": 7, "esporta_foto": 6, "liste_prelievo": 1,
                     "etichette_ubicazioni": 3, "spostamenti": 5, "fogli_per_negozio": 4, "compatta_intestazione": 1,
                     "prospetto_saldi": 1, "salva_atecod": 1}
    assert len(p.utenti_assegnati()) == 23
    assert p.strumenti_di("rmosca") == ["info_articoli_foto", "controllo_capienza", "riepilogo_ordine", "atecodtag",
                                        "esporta_foto", "spostamenti", "fogli_per_negozio", "prospetto_saldi"]
    assert p.strumenti_di("marca") == ["etichette_ubicazioni"] and p.strumenti_di("logistica") == ["etichette_ubicazioni"]
    assert p.strumenti_di("mmarangoni") == ["liste_prelievo"] and p.strumenti_di("compatta_intestazione") == []
    assert d["compatta_intestazione"]["utenti"] == ["cbolla"] and p.puo_usare("tfabrizi", "controllo_capienza")
    assert p.puo_usare("b2b", "salva_atecod") and p.puo_usare("egalassi", "export_paypal")
    assert all(d[i]["sezioni"] for i in IDS)                  # ogni strumento compare da qualche parte
    assert "gruppi_iniziali" not in cfg and all("gruppi" not in r for r in cfg["reparti"])


# ------------------------------------------------------------------ accessi

def test_solo_amministratori(crea):
    app = crea()
    assert _client(app, "prod").get("/amministrazione/").status_code == 403
    assert _client(app, "prod").post("/amministrazione/griglia", data={"righe": "prod"}).status_code == 403
    assert _client(app, "prod").get("/amministrazione/esporta").status_code == 403
    assert "Permessi</a>" in _client(app, "capo").get("/").get_data(as_text=True)
    assert "Permessi</a>" not in _client(app, "prod").get("/").get_data(as_text=True)


def test_senza_codice_del_modulo_rifiutato(crea, tmp_path):
    c = _client(crea(), "capo")
    c.get("/amministrazione/")
    r = c.post("/amministrazione/griglia", data={"righe": ["prod"]})
    assert r.status_code == 400 and "prod" in _file(tmp_path)["strumenti"]["info_articoli_foto"]["utenti"]


def test_all_accesso_non_si_legge_ad(crea):
    app = crea()
    _client(app, "prod").get("/")
    _client(app, "capo").get("/amministrazione/")
    assert app.chiamate_ad == []


# ------------------------------------------------------------------ griglia

def test_griglia_mostra_utenti_e_spunte(crea):
    html = _client(crea(), "capo").get("/amministrazione/").get_data(as_text=True)
    corpo = html.split('id="griglia"')[1].split('id="utente"')[0]
    assert re.search(r'value="prod\|info_articoli_foto"\s+title="[^"]*" checked', corpo)
    assert re.search(r'value="prod\|controllo_capienza"\s+title="[^"]*" >', corpo)
    assert corpo.count('name="righe"') == 3                  # fantasma, ospite, prod (capo non assegnato)
    assert ">Prodotto</th>" in corpo and ">Logistica</th>" in corpo and 'name="nuovo_utente"' in corpo


def test_griglia_aggiunge_toglie_e_rimuove(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _post(c, "/amministrazione/griglia", righe=["fantasma", "ospite", "prod"],
              p=["prod|info_articoli_foto", "prod|controllo_capienza", "ospite|info_articoli_foto"])
    assert "Salvato: fantasma, ospite, prod." in r.get_data(as_text=True)
    assert _vede(app, "prod", "controllo_capienza") and not _vede(app, "ospite", "controllo_capienza")
    assert not _vede(app, "fantasma")                         # senza spunte: fuori dal portale
    assert "fantasma" not in app.extensions["portale"]["permessi"].utenti_assegnati()
    assert app.chiamate_ad == []                              # tutti già noti
    voci = {m["voce"]: m for m in _storia(app)}
    assert voci["utente prod"]["nota"] == "aggiunti: Controllo capienza espositiva"
    assert voci["utente ospite"]["nota"] == "tolti: Controllo capienza espositiva"
    assert voci["utente fantasma"]["dopo"] == "" and voci["utente fantasma"]["prima"] == "Info articoli e foto"
    r = _post(c, "/amministrazione/griglia", righe=["ospite", "prod"],
              p=["prod|info_articoli_foto", "prod|controllo_capienza", "ospite|info_articoli_foto"])
    assert "Nessuna modifica." in r.get_data(as_text=True)


def test_griglia_non_tocca_gli_utenti_non_inviati(crea, tmp_path):
    app = crea()
    _post(_client(app, "capo"), "/amministrazione/griglia", righe=["prod"])
    assert not _vede(app, "prod") and _vede(app, "ospite") and _vede(app, "ospite", "controllo_capienza")


def test_griglia_nuovo_utente(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _post(c, "/amministrazione/griglia", righe=["prod"], p=["prod|info_articoli_foto"],
              nuovo_utente="SCOUT\\Mario.Rossi", nuovo=["controllo_capienza"])
    assert "Salvato: mario.rossi." in r.get_data(as_text=True)
    assert app.chiamate_ad == ["mario.rossi"] and _vede(app, "mario.rossi", "controllo_capienza")
    assert not _vede(app, "mario.rossi")
    assert "Controllo capienza espositiva" in _client(app, "mario.rossi").get("/").get_data(as_text=True)


@pytest.mark.parametrize("nuovo,spunte,messaggio", [
    ("fantasma2", ["controllo_capienza"], "Utente inesistente nel dominio: fantasma2"),
    ("dcgiu", ["controllo_capienza"], "Non riesco a controllare in AD"),
    ("mario.rossi", [], "Spuntare almeno uno strumento per mario.rossi"),
    ("Roberta Mosca", ["controllo_capienza"], "Utente non valido"),
])
def test_griglia_nuovo_utente_rifiutato_non_salva_niente(crea, tmp_path, nuovo, spunte, messaggio):
    c = _client(crea(), "capo")
    prima = _file(tmp_path)
    r = _post(c, "/amministrazione/griglia", righe=["prod"], p=[], nuovo_utente=nuovo, nuovo=spunte)
    assert messaggio in r.get_data(as_text=True)
    assert _file(tmp_path) == prima                           # neanche prod è stato tolto


def test_griglia_strumento_sconosciuto(crea, tmp_path):
    c = _client(crea(), "capo")
    r = _post(c, "/amministrazione/griglia", righe=["prod"], p=["prod|inventato"])
    assert "Strumento sconosciuto: inventato" in r.get_data(as_text=True)
    assert "prod" in _file(tmp_path)["strumenti"]["info_articoli_foto"]["utenti"]


# ------------------------------------------------------------------ scheda utente

def _scheda(html):
    return html.split('id="utente"')[1].split('id="strumenti"')[0]


def test_scheda_utente_mostra_e_salva(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    corpo = _scheda(c.get("/amministrazione/?utente=SCOUT%5COspite").get_data(as_text=True))
    assert "<strong>ospite</strong> vede\n    2 strumenti" in corpo and "nelle sezioni Prodotto, Logistica" in corpo
    assert re.search(r'value="info_articoli_foto"\s+checked', corpo) and "Entra come ospite" in corpo
    assert app.chiamate_ad == []
    r = _post(c, "/amministrazione/utente", utente="ospite", strumenti=["controllo_capienza", "spostamenti"])
    assert "Strumenti salvati." in r.get_data(as_text=True)
    assert not _vede(app, "ospite") and _vede(app, "ospite", "spostamenti")
    assert "(amministratore: vede tutto)" in _scheda(c.get("/amministrazione/?utente=capo").get_data(as_text=True))


def test_scheda_utente_nuovo_inesistente_o_scritto_male(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    corpo = _scheda(c.get("/amministrazione/?utente=fantasma2").get_data(as_text=True))
    assert "fantasma2 non esiste nel dominio" in corpo and "Entra come" not in corpo
    assert "Non sono riuscito a controllare" in c.get("/amministrazione/?utente=dcgiu").get_data(as_text=True)
    assert "Utente non valido" in c.get("/amministrazione/?utente=Roberta+Mosca").get_data(as_text=True)
    r = _post(c, "/amministrazione/utente", utente="fantasma2", strumenti=["spostamenti"])
    assert "Utente inesistente nel dominio: fantasma2" in r.get_data(as_text=True)
    r = _post(c, "/amministrazione/utente", utente="mario.rossi", strumenti=["spostamenti"])
    assert _vede(app, "mario.rossi", "spostamenti")
    with c.session_transaction() as s:
        assert s["login"] == "capo"


# ------------------------------------------------------------------ scheda strumento

def _strumento(c, sid="info_articoli_foto", sezioni=("prodotto",), utenti="ospite"):
    return _post(c, f"/amministrazione/strumento/{sid}", sezioni=list(sezioni), utenti=utenti)


def test_strumento_sezioni_e_utenti(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _strumento(c, sezioni=["logistica"], utenti="ospite, mario.rossi")
    assert "Salvato: sezioni, utenti." in r.get_data(as_text=True)
    assert _vede(app, "mario.rossi") and not _vede(app, "prod")
    assert app.chiamate_ad == ["mario.rossi"]                 # 'ospite' c'era già
    assert [n for n, _ in app.extensions["portale"]["permessi"].home("mario.rossi")] == ["Logistica"]
    assert "Nessuna modifica." in _strumento(c, sezioni=["logistica"], utenti="ospite, mario.rossi").get_data(as_text=True)
    voce = _storia(app)[0]
    assert voce["voce"] == "strumento Info articoli e foto"


def test_strumento_valori_sbagliati(crea, tmp_path):
    c = _client(crea(), "capo")
    assert "almeno una sezione" in _strumento(c, sezioni=[]).get_data(as_text=True)
    assert "Reparto sconosciuto" in _strumento(c, sezioni=["inventato"]).get_data(as_text=True)
    assert "Utente non valido" in _strumento(c, utenti="Roberta Mosca").get_data(as_text=True)
    assert "Utente inesistente" in _strumento(c, utenti="ospite, fantasma2").get_data(as_text=True)
    assert _file(tmp_path)["strumenti"]["info_articoli_foto"]["utenti"] == ["fantasma", "ospite", "prod"]
    assert c.post("/amministrazione/strumento/inesistente", data={"csrf": _csrf(c)}).status_code == 404


# ------------------------------------------------------------------ esporta / importa

def _importa(c, contenuto):
    return c.post("/amministrazione/importa", data={"csrf": _csrf(c), "file": (io.BytesIO(contenuto), "p.json")},
                  content_type="multipart/form-data", follow_redirects=True)


def test_esporta_e_importa(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = c.get("/amministrazione/esporta")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    copia = r.data
    assert json.loads(copia)["esportato"]["da"] == "capo"
    _post(c, "/amministrazione/griglia", righe=["prod"])
    assert not _vede(app, "prod")
    assert "Permessi importati: 3 utenti, 14 strumenti." in _importa(c, copia).get_data(as_text=True)
    assert _vede(app, "prod") and _storia(app)[0]["campo"] == "importati"


def test_importa_esportazione_con_i_gruppi(crea, tmp_path):
    app = crea()
    r = _importa(_client(app, "capo"), json.dumps(V2).encode())
    assert "Permessi importati: 4 utenti" in r.get_data(as_text=True)
    assert _vede(app, "doppio", "controllo_capienza") and not _vede(app, "fantasma")


def test_importa_file_sbagliati(crea, tmp_path):
    c = _client(crea(), "capo")
    prima = _file(tmp_path)
    for contenuto in (b"non json", b'{"versione": 1}', json.dumps(
            {"versione": 3, "strumenti": {"info_articoli_foto": {"utenti": ["Roberta Mosca"]}}}).encode()):
        assert 'class="avviso errore"' in _importa(c, contenuto).get_data(as_text=True)
    assert _file(tmp_path) == prima


# ------------------------------------------------------------------ vedi come un altro utente

def _home(c):
    return c.get("/").get_data(as_text=True)


def test_vedi_come_segue_i_permessi_dell_altro_utente(crea):
    app = crea()
    c = _client(app, "capo")
    assert "Controllo capienza espositiva" in _home(c)                 # amministratore: vede tutto
    r = _post(c, "/amministrazione/vedi-come", utente="SCOUT\\Prod")
    html = r.get_data(as_text=True)
    assert "Stai vedendo il portale come <strong>prod</strong>" in html
    assert "Info articoli e foto" in html and "Controllo capienza espositiva" not in html
    assert c.get("/strumenti/info-articoli-foto/").status_code == 200
    r = c.get("/strumenti/controllo-capienza/")
    assert r.status_code == 403 and "abilitati per prod" in r.get_data(as_text=True)
    assert "Permessi</a>" in _home(c) and c.get("/amministrazione/").status_code == 200   # si può sempre uscire
    r = c.post("/amministrazione/vedi-come/fine", data={"csrf": _csrf(c), "torna": "/strumenti/controllo-capienza/"},
               follow_redirects=True)
    assert r.status_code == 200 and "Stai vedendo il portale come" not in r.get_data(as_text=True)


def test_vedi_come_utente_senza_permessi_o_inesistente(crea):
    app = crea()
    c = _client(app, "capo")
    html = _post(c, "/amministrazione/vedi-come", utente="mario.rossi").get_data(as_text=True)
    assert "come <strong>mario.rossi</strong>" in html and "Nessuno strumento abilitato" in html
    assert app.chiamate_ad == ["mario.rossi"]                          # fuori dai permessi: controllato in AD
    html = _post(c, "/amministrazione/vedi-come", utente="fantasma2").get_data(as_text=True)
    assert "come <strong>mario.rossi</strong>" in html                 # scelta precedente invariata
    c2 = _client(app, "capo")
    html = _post(c2, "/amministrazione/vedi-come", utente="fantasma3").get_data(as_text=True)
    assert "fantasma3 non esiste nel dominio" in html and "Stai vedendo" not in html
    html = _post(c2, "/amministrazione/vedi-come", utente="fantasma").get_data(as_text=True)
    assert "come <strong>fantasma</strong>" in html                    # già nei permessi: non si ricontrolla
    html = _post(c2, "/amministrazione/vedi-come", utente="Roberta Mosca").get_data(as_text=True)
    assert "Utente non valido" in html


def test_vedi_come_se_stesso_torna_normale(crea):
    c = _client(crea(), "capo")
    _post(c, "/amministrazione/vedi-come", utente="prod")
    html = _post(c, "/amministrazione/vedi-come", utente="capo").get_data(as_text=True)
    assert "Stai vedendo" not in html and "Controllo capienza espositiva" in html


def test_vedi_come_solo_amministratori(crea):
    app = crea()
    c = _client(app, "prod")
    assert c.post("/amministrazione/vedi-come", data={"utente": "ospite"}).status_code == 403
    with c.session_transaction() as s:                                 # anche con la sessione manomessa
        s["vedi_come"] = "ospite"
    html = _home(c)
    assert "Info articoli e foto" in html and "Stai vedendo" not in html and "Vedi come" not in html
    assert "Controllo capienza espositiva" not in html
    assert "utenti-noti" in _home(_client(app, "capo"))


def test_vedi_come_registro_a_nome_dell_amministratore(crea):
    app = crea()
    c = _client(app, "capo")
    _post(c, "/amministrazione/vedi-come", utente="prod")
    from conftest import xlsx
    r = c.post("/strumenti/info-articoli-foto/analizza",
               data={"file": (io.BytesIO(xlsx([["MODELLOVARIANTE", "DESCRIZIONE"], ["M1AA"]])), "e.xlsx")},
               content_type="multipart/form-data")
    token = re.search(r"elabora/([\w-]+)", r.get_data(as_text=True)).group(1)
    c.post(f"/strumenti/info-articoli-foto/elabora/{token}", data={})
    riga = app.extensions["portale"]["registro"].ultimi()[0]
    assert riga["login"] == "capo" and riga["dettaglio"].startswith("[come prod]")
