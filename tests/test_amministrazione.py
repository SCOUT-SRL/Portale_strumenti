"""Pagina dei permessi con i gruppi del portale (scollegati da AD): primo avvio da config.yaml, gruppi,
reparti, strumenti, controllo degli utenti in AD, prova utente, storico, esporta/importa, accessi."""

import json
import re
from pathlib import Path

import pytest

from conftest import FonteFinta, articolo, verifica_finta
from portale.app import STRUMENTI, crea_app
from portale.archivio_permessi import (ArchivioPermessi, ErrorePermessi, elenco, nome_gruppo_valido,
                                       utenti_validi)

CFG = {
    "accesso": {"dominio": "SCOUT", "amministratori": ["capo"]},
    "reparti": [{"id": "prodotto", "nome": "Prodotto", "gruppi": ["Prodotto"]},
                {"id": "logistica", "nome": "Logistica", "gruppi": ["Logistica", "Senza definizione"]}],
    "gruppi_iniziali": {"Prodotto": {"descrizione": "Ufficio prodotto", "membri": ["prod", "SCOUT\\Fantasma"]},
                        "Logistica": {"membri": ["logi"]},
                        "Capienza": {"membri": ["ospite"]}},
    "strumenti": {"info_articoli_foto": {"reparti": ["prodotto"], "gruppi": [], "utenti": ["ospite"]},
                  "controllo_capienza": {"sezioni": ["logistica"], "reparti": [], "gruppi": ["Capienza"],
                                         "utenti": []}},
}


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


def _strumento(c, sid="info_articoli_foto", reparti=("prodotto",), sezioni=("prodotto",), gruppi=(), utenti="ospite"):
    return _post(c, f"/amministrazione/strumento/{sid}", reparti=list(reparti), sezioni=list(sezioni),
                 gruppi=list(gruppi), utenti=utenti)


# ------------------------------------------------------------------ valori

def test_elenco_separatori_spazi_e_doppioni():
    assert elenco(" A , b;\nB\r\n  c  d ,, ") == ["A", "b", "c d"]


def test_utenti_tolgono_dominio_e_maiuscole():
    assert utenti_validi("SCOUT\\RMosca, rmosca, egalassi@scout.loc") == ["rmosca", "egalassi"]
    assert utenti_validi(["CBolla"]) == ["cbolla"]
    with pytest.raises(ErrorePermessi):
        utenti_validi("Roberta Mosca")


def test_nomi_dei_gruppi():
    assert nome_gruppo_valido("  Ordini   marca ") == "Ordini marca"
    for sbagliato in ("", "a/b", "x" * 61, "gruppo*"):
        with pytest.raises(ErrorePermessi):
            nome_gruppo_valido(sbagliato)


# ------------------------------------------------------------------ primo avvio

def test_primo_avvio_prende_tutto_da_config(crea, tmp_path):
    app = crea()
    d = _file(tmp_path)
    assert d["versione"] == 2
    assert d["gruppi"]["Prodotto"] == {"descrizione": "Ufficio prodotto", "membri": ["prod", "fantasma"]}
    assert d["gruppi"]["Senza definizione"] == {"descrizione": "", "membri": []}     # citato ma non definito
    assert d["reparti"] == {"prodotto": ["Prodotto"], "logistica": ["Logistica", "Senza definizione"]}
    assert d["strumenti"]["controllo_capienza"]["sezioni"] == ["logistica"]
    assert d["strumenti"]["info_articoli_foto"]["sezioni"] == ["prodotto"]             # = reparti se manca
    assert _vede(app, "prod") and _vede(app, "ospite") and not _vede(app, "logi")
    assert _vede(app, "ospite", "controllo_capienza")
    m = app.extensions["portale"]["registro"].modifiche()
    assert len(m) == 1 and m[0]["campo"] == "importati"


def test_dopo_il_primo_avvio_config_non_conta_piu(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    _post(c, "/amministrazione/gruppi/salva", nome="Prodotto", nuovo_nome="Prodotto", descrizione="", membri="logi")
    altro = dict(CFG, gruppi_iniziali={"Prodotto": {"membri": ["prod"]}})
    app2 = crea(altro)                                       # riavvio con un config.yaml diverso
    assert _vede(app2, "logi") and not _vede(app2, "prod")
    storia = app2.extensions["portale"]["registro"].modifiche()
    assert [m["campo"] for m in storia].count("importati") == 1        # niente nuova importazione


def test_file_di_versione_vecchia_si_mette_da_parte(crea, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "permessi.json").write_text('{"reparti": {}, "strumenti": {}}', encoding="utf-8")
    app = crea()
    assert _vede(app, "prod")
    assert list((tmp_path / "data").glob("permessi.json.scartato-*"))


def test_config_yaml_vero_gruppi_dalle_macro(tmp_path):
    from shared.config_loader import ConfigLoader
    cfg = ConfigLoader(Path(__file__).resolve().parent.parent / "config.yaml").load()
    a = ArchivioPermessi(tmp_path / "p.json", cfg, STRUMENTI)
    from portale.permessi import Permessi
    p = Permessi(a.configurazione(), STRUMENTI)
    d = a.leggi()
    assert sorted(d["gruppi"]) == ["Capienza espositiva", "Distribuzione", "Logistica", "Ordini marca", "Prodotto"]
    assert d["gruppi"]["Ordini marca"]["membri"] == ["cbolla", "fnanetti", "nvisani", "ndelfrate", "ordinimarca",
                                                     "rmosca", "scostella"]
    assert len(d["gruppi"]["Capienza espositiva"]["membri"]) == 9
    assert [s.id for s in STRUMENTI if p.puo_usare("rmosca", s.id) and not p.puo_usare("cbolla", s.id)] == \
        ["prospetto_saldi"]                                   # Prospetto saldi solo a lei
    assert p.puo_usare("marca", "etichette_ubicazioni") and not p.puo_usare("marca", "riepilogo_ordine")
    assert p.puo_usare("mmarangoni", "liste_prelievo") and p.puo_usare("tfabrizi", "controllo_capienza")
    assert p.puo_usare("b2b", "salva_atecod") and p.puo_usare("egalassi", "export_paypal")
    for s in STRUMENTI:                                       # ogni strumento compare da qualche parte
        assert d["strumenti"][s.id]["sezioni"], s.id


# ------------------------------------------------------------------ accessi

def test_solo_amministratori(crea):
    app = crea()
    assert _client(app, "prod").get("/amministrazione/").status_code == 403
    assert _client(app, "prod").post("/amministrazione/gruppi/nuovo", data={"nome": "x"}).status_code == 403
    assert _client(app, "prod").get("/amministrazione/esporta").status_code == 403
    assert "Permessi</a>" in _client(app, "capo").get("/").get_data(as_text=True)
    assert "Permessi</a>" not in _client(app, "prod").get("/").get_data(as_text=True)


def test_senza_codice_del_modulo_rifiutato(crea, tmp_path):
    c = _client(crea(), "capo")
    c.get("/amministrazione/")
    r = c.post("/amministrazione/gruppi/nuovo", data={"nome": "Nuovo", "membri": "logi"})
    assert r.status_code == 400 and "Nuovo" not in _file(tmp_path)["gruppi"]


def test_all_accesso_non_si_legge_ad(crea):
    app = crea()
    _client(app, "prod").get("/")
    _client(app, "capo").get("/amministrazione/")
    assert app.chiamate_ad == []


# ------------------------------------------------------------------ gruppi

def test_crea_gruppo_e_assegna_al_reparto(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _post(c, "/amministrazione/gruppi/nuovo", nome="Magazzino", descrizione="prova", membri="SCOUT\\Mario.Rossi")
    assert "Gruppo Magazzino creato." in r.get_data(as_text=True)
    assert app.chiamate_ad == ["mario.rossi"]
    assert not _vede(app, "mario.rossi")
    _post(c, "/amministrazione/reparto/prodotto", gruppi=["Prodotto", "Magazzino"])
    assert _vede(app, "mario.rossi")
    storia = app.extensions["portale"]["registro"].modifiche()
    assert (storia[1]["voce"], storia[1]["campo"], storia[1]["dopo"]) == ("gruppo Magazzino", "creato", "mario.rossi")
    assert (storia[0]["voce"], storia[0]["dopo"]) == ("reparto prodotto", "Prodotto, Magazzino")


def test_utente_inesistente_o_ad_irraggiungibile_non_si_salva(crea, tmp_path):
    c = _client(crea(), "capo")
    r = _post(c, "/amministrazione/gruppi/nuovo", nome="X", membri="logi, fantasma")
    assert "Utente inesistente nel dominio: fantasma" in r.get_data(as_text=True)
    r = _post(c, "/amministrazione/gruppi/nuovo", nome="X", membri="dcgiu")
    assert "Non riesco a controllare in AD" in r.get_data(as_text=True)
    r = _post(c, "/amministrazione/gruppi/nuovo", nome="prodotto", membri="")
    assert "esiste già" in r.get_data(as_text=True)
    assert "X" not in _file(tmp_path)["gruppi"]


def test_membri_gia_presenti_non_si_ricontrollano(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    # 'fantasma' era già nel gruppo (da config.yaml): si può salvare il gruppo aggiungendo solo 'logi'
    r = _post(c, "/amministrazione/gruppi/salva", nome="Prodotto", nuovo_nome="Prodotto",
              descrizione="Ufficio prodotto", membri="prod, fantasma, logi")
    assert "Gruppo salvato: membri." in r.get_data(as_text=True)
    assert app.chiamate_ad == ["logi"] and _vede(app, "logi")


def test_rinomina_vale_anche_in_reparti_e_strumenti(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    _post(c, "/amministrazione/gruppi/salva", nome="Capienza", nuovo_nome="Capienza espositiva", descrizione="",
          membri="ospite")
    d = _file(tmp_path)
    assert "Capienza" not in d["gruppi"] and d["strumenti"]["controllo_capienza"]["gruppi"] == ["Capienza espositiva"]
    assert _vede(app, "ospite", "controllo_capienza")
    _post(c, "/amministrazione/gruppi/salva", nome="Prodotto", nuovo_nome="Ufficio prodotto", descrizione="",
          membri="prod, fantasma")
    assert _file(tmp_path)["reparti"]["prodotto"] == ["Ufficio prodotto"] and _vede(app, "prod")


def test_eliminare_un_gruppo_usato_chiede_conferma(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _post(c, "/amministrazione/gruppi/elimina", nome="Prodotto")
    assert "è usato in: reparto Prodotto" in r.get_data(as_text=True) and "Prodotto" in _file(tmp_path)["gruppi"]
    r = _post(c, "/amministrazione/gruppi/elimina", nome="Prodotto", conferma="1")
    assert "tolto anche da: reparto Prodotto" in r.get_data(as_text=True)
    d = _file(tmp_path)
    assert "Prodotto" not in d["gruppi"] and d["reparti"]["prodotto"] == []
    assert not _vede(app, "prod")
    r = _post(c, "/amministrazione/gruppi/elimina", nome="Senza definizione")
    assert "Gruppo Senza definizione eliminato." not in r.get_data(as_text=True)          # usato in Logistica
    _post(c, "/amministrazione/reparto/logistica", gruppi=["Logistica"])
    r = _post(c, "/amministrazione/gruppi/elimina", nome="Senza definizione")
    assert "Gruppo Senza definizione eliminato." in r.get_data(as_text=True)


# ------------------------------------------------------------------ reparti e strumenti

def test_reparto_con_gruppo_inesistente(crea, tmp_path):
    c = _client(crea(), "capo")
    r = _post(c, "/amministrazione/reparto/prodotto", gruppi=["Inventato"])
    assert "Gruppo inesistente: Inventato" in r.get_data(as_text=True)
    assert _file(tmp_path)["reparti"]["prodotto"] == ["Prodotto"]


def test_strumento_sezioni_gruppi_utenti(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = _strumento(c, reparti=["logistica"], sezioni=["logistica"], gruppi=["Capienza"], utenti="ospite, mario.rossi")
    assert "Salvato: reparti, sezioni, gruppi, utenti." in r.get_data(as_text=True)
    assert _vede(app, "logi") and not _vede(app, "prod") and _vede(app, "mario.rossi")
    assert "Info articoli e foto" in _client(app, "logi").get("/").get_data(as_text=True)
    assert app.chiamate_ad == ["mario.rossi"]                       # 'ospite' c'era già
    r = _strumento(c, reparti=["logistica"], sezioni=["logistica"], gruppi=["Capienza"], utenti="ospite, mario.rossi")
    assert "Nessuna modifica." in r.get_data(as_text=True)


def test_strumento_senza_sezioni_o_con_valori_sbagliati(crea, tmp_path):
    c = _client(crea(), "capo")
    assert "almeno una sezione" in _strumento(c, sezioni=[]).get_data(as_text=True)
    assert "Reparto sconosciuto" in _strumento(c, reparti=["inventato"]).get_data(as_text=True)
    assert "Utente non valido" in _strumento(c, utenti="Roberta Mosca").get_data(as_text=True)
    assert "Gruppo inesistente" in _strumento(c, gruppi=["Nessuno"]).get_data(as_text=True)
    assert _file(tmp_path)["strumenti"]["info_articoli_foto"]["reparti"] == ["prodotto"]
    assert c.post("/amministrazione/strumento/inesistente", data={"csrf": _csrf(c)}).status_code == 404


# ------------------------------------------------------------------ prova utente

def _righe_prova(html):
    corpo = html.split('id="prova"')[1].split('id="gruppi"')[0]
    return {m[0]: (m[1], re.sub(r"\s+", " ", m[2]).strip())
            for m in re.findall(r"<tr><td>([^<]+)</td><td>(sì|no)</td><td>([^<]*)</td></tr>", corpo)}, corpo


def test_prova_utente_mostra_gruppi_e_motivi(crea):
    c = _client(crea(), "capo")
    righe, corpo = _righe_prova(c.get("/amministrazione/?prova=SCOUT%5COspite").get_data(as_text=True))
    assert righe["Info articoli e foto"] == ("sì", "utente abilitato allo strumento")
    assert righe["Controllo capienza espositiva"] == ("sì", "gruppo Capienza dello strumento")
    assert righe["Spostamenti tra negozi"][0] == "no"
    assert "<strong>ospite</strong> vede 2 strumenti" in corpo and "Gruppi del portale: Capienza." in corpo
    righe, _ = _righe_prova(c.get("/amministrazione/?prova=prod").get_data(as_text=True))
    assert righe["Info articoli e foto"] == ("sì", "reparto Prodotto (gruppo Prodotto)")
    righe, _ = _righe_prova(c.get("/amministrazione/?prova=capo").get_data(as_text=True))
    assert all(v == ("sì", "amministratore") for v in righe.values())


def test_prova_utente_inesistente_scritto_male_o_ad_giu(crea):
    c = _client(crea(), "capo")
    assert "fantasma non esiste nel dominio" in c.get("/amministrazione/?prova=fantasma").get_data(as_text=True)
    assert "Non sono riuscito a controllare" in c.get("/amministrazione/?prova=dcgiu").get_data(as_text=True)
    assert "Utente non valido" in c.get("/amministrazione/?prova=Roberta+Mosca").get_data(as_text=True)
    with c.session_transaction() as s:
        assert s["login"] == "capo"


# ------------------------------------------------------------------ esporta / importa

def test_esporta_e_importa(crea, tmp_path):
    app = crea()
    c = _client(app, "capo")
    r = c.get("/amministrazione/esporta")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    copia = r.data
    assert json.loads(copia)["esportato"]["da"] == "capo"
    _post(c, "/amministrazione/gruppi/elimina", nome="Prodotto", conferma="1")
    assert not _vede(app, "prod")
    import io
    r = c.post("/amministrazione/importa", data={"csrf": _csrf(c), "file": (io.BytesIO(copia), "p.json")},
               content_type="multipart/form-data", follow_redirects=True)
    assert "Permessi importati: 4 gruppi" in r.get_data(as_text=True)
    assert _vede(app, "prod") and _file(tmp_path)["reparti"]["prodotto"] == ["Prodotto"]
    assert app.extensions["portale"]["registro"].modifiche()[0]["campo"] == "importati"


def test_importa_file_sbagliati(crea, tmp_path):
    import io
    c = _client(crea(), "capo")
    prima = _file(tmp_path)
    for contenuto in (b"non json", b'{"versione": 1}', json.dumps(
            {"versione": 2, "gruppi": {}, "reparti": {"prodotto": ["Manca"]}, "strumenti": {}}).encode()):
        r = c.post("/amministrazione/importa", data={"csrf": _csrf(c), "file": (io.BytesIO(contenuto), "p.json")},
                   content_type="multipart/form-data", follow_redirects=True)
        assert 'class="avviso errore"' in r.get_data(as_text=True)
    assert _file(tmp_path) == prima
