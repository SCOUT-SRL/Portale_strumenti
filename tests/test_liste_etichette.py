"""Liste di prelievo per zona (macro Liste_di_prelievo_splittate) ed Etichette ubicazioni
(macro Creazione_file_Ubicazioni): logica e pagine, con dati finti."""

import io
import re
import time
import zipfile

import pytest
from conftest import FonteFinta

from portale.app import crea_app
from portale.strumenti import etichette_ubicazioni as eu
from portale.strumenti import liste_prelievo as lp


def riga(lista, ubic, mv, taglia, qta):
    return dict(Lista=lista, Ubicazione1=ubic, ModelloVariante=mv, Taglia=taglia, MM_QTA=qta)


VISTA = [
    riga("12345 ZONA B", "L07.010.A.1", "M2BB", "M", 1.0),
    riga("12345 ZONA A", "L06.020.A.1", "M1AA", "S", 2.0),
    riga("12345 ZONA A", "l06.005.b.2", "M1BB", "42", 1.0),     # minuscole: Excel le ordina come maiuscole
    riga("12345 ZONA A", None, "M1CC", "UNI", 1.0),             # senza ubicazione: in fondo alla lista
    riga("12345 ZONA A", "L06.005.B.2", "M1DD", "35,5", 1.5),   # stessa ubicazione: resta dopo M1BB (vista)
    riga(None, "L01.001.A.1", "MXX", "S", 1.0),                 # senza lista: ignorata
    riga("", "L01.001.A.1", "MYY", "S", 1.0),
]


def _zip(contenuto):
    z = zipfile.ZipFile(io.BytesIO(contenuto))
    return {n: z.read(n) for n in z.namelist()}


# ------------------------------------------------------------------ liste: logica

def test_ordine_e_contenuto_come_la_macro():
    contenuto, esito = lp.crea(VISTA)
    file = _zip(contenuto)
    assert list(file) == ["12345 ZONA A.atecodtag", "12345 ZONA B.atecodtag"]
    assert file["12345 ZONA A.atecodtag"] == b"M1BB;42;1\r\nM1DD;35,5;1,5\r\nM1AA;S;2\r\nM1CC;UNI;1\r\n"
    assert file["12345 ZONA B.atecodtag"] == b"M2BB;M;1\r\n"
    assert esito.righe_vista == 7 and esito.senza_lista == 2
    assert esito.liste == [("12345 ZONA A.atecodtag", 4, 5.5), ("12345 ZONA B.atecodtag", 1, 1)]
    assert "2 righe senza il nome della lista" in esito.avvisi[0]


def test_nomi_di_file():
    usati = set()
    assert lp.nome_file('A/B:C*?"<>|', usati) == "A_B_C_.atecodtag"
    assert lp.nome_file("Lista 1", usati) == "Lista 1.atecodtag"
    assert lp.nome_file("LISTA 1", usati) == "LISTA 1_2.atecodtag"       # Windows non distingue: niente sovrascrittura
    assert lp.nome_file("  ", usati) == "lista.atecodtag"


def test_due_liste_che_differiscono_per_maiuscole():
    _, esito = lp.crea([riga("Zona a", "1", "M1", "S", 1), riga("ZONA A", "2", "M2", "S", 1)])
    assert [n for n, *_ in esito.liste] == ["Zona a.atecodtag", "ZONA A_2.atecodtag"]


def test_campo_con_separatore_e_quantita():
    contenuto, _ = lp.crea([riga("L", "1", 'M;1', 'T"', 3)])
    assert _zip(contenuto)["L.atecodtag"] == b'"M;1";"T""";3\r\n'
    assert lp._quantita(2.0) == "2" and lp._quantita(0.25) == "0,25" and lp._quantita(None) == ""


def test_vista_vuota():
    contenuto, esito = lp.crea([])
    assert esito.liste == [] and _zip(contenuto) == {}


def test_fonte_senza_sorveglianza_non_legge():
    from portale.carico import GestionaleOccupato
    from portale.fonte import FonteGestionale

    def mai():
        raise AssertionError("non doveva connettersi")
    with pytest.raises(GestionaleOccupato, match="non configurato"):
        FonteGestionale(mai).liste_prelievo_split(sorveglianza=None)


# ------------------------------------------------------------------ etichette: logica

def _richiesta(**k):
    v = dict(corsia="L06", da_pallet="1", da_semipallet="A", da_piano="1", a_pallet="2", a_semipallet="B",
             a_piano="5")
    v.update(k)
    return eu.leggi(v)


def test_etichette_come_la_macro():
    righe = eu.ubicazioni(_richiesta())
    assert len(righe) == 2 * 2 * 5
    assert righe[:6] == ["L06.001.A.1", "L06.001.A.2", "L06.001.A.3", "L06.001.A.4", "L06.001.A.5", "L06.001.B.1"]
    assert righe[-1] == "L06.002.B.5"
    assert eu.csv(righe[:2]) == b"L06.001.A.1\r\nL06.001.A.2\r\n"
    assert eu.nome_file(_richiesta()) == "Etichette Corsia L06.csv"


def test_semipallet():
    assert {r.split(".")[2] for r in eu.ubicazioni(_richiesta(a_semipallet="A"))} == {"A"}
    righe = eu.ubicazioni(_richiesta(da_semipallet="B", a_semipallet="A", a_pallet="1", a_piano="1"))
    assert righe == ["L06.001.B.1", "L06.001.A.1"]                       # come la macro: prima il "da"


def test_corsia_a_tre_cifre_e_minuscole():
    assert eu.ubicazioni(_richiesta(corsia="003", da_pallet="11", a_pallet="11", a_piano="1",
                                    a_semipallet="A"))[0] == "003.011.A.1"
    assert _richiesta(corsia=" l06 ").corsia == "L06"


@pytest.mark.parametrize("campi, messaggio", [
    (dict(corsia="L6"), "Corsia"),
    (dict(corsia=""), "Corsia"),
    (dict(da_pallet="x"), "Da posto pallet"),
    (dict(a_pallet=""), "A posto pallet"),
    (dict(a_pallet="1000"), "tra 1 e 999"),
    (dict(da_pallet="5", a_pallet="2"), "posto pallet"),
    (dict(da_piano="6"), "piano"),
    (dict(a_semipallet="C"), "A semipallet"),
    (dict(da_piano="-1"), "Da piano"),
])
def test_valori_non_validi(campi, messaggio):
    with pytest.raises(eu.ErroreValori, match=messaggio):
        _richiesta(**campi)


# ------------------------------------------------------------------ pagine

CFG = {"accesso": {"dominio": "SCOUT", "amministratori": []},
       "reparti": [{"id": "logistica", "nome": "Logistica", "gruppi": ["Portale_Logistica"]},
                   {"id": "ordini_marca", "nome": "Ordini marca", "gruppi": ["Portale_Ordini_marca"]}],
       "strumenti": {"liste_prelievo": {"reparti": ["logistica"]},
                     "etichette_ubicazioni": {"reparti": ["logistica", "ordini_marca"]}}}
GRUPPI = {"mmarangoni": ["Portale_Logistica"], "marca": ["Portale_Ordini_marca"], "altro": []}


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


def test_permessi(app_fonte):
    app = app_fonte(FonteFinta())
    home = _client(app, "marca").get("/").get_data(as_text=True)
    assert "Etichette ubicazioni" in home and "Liste di prelievo per zona" not in home
    assert _client(app, "marca").get("/strumenti/liste-prelievo/").status_code == 403
    assert _client(app, "altro").get("/strumenti/etichette-ubicazioni/").status_code == 403
    assert _client(app, "mmarangoni").get("/strumenti/liste-prelievo/").status_code == 200


def test_liste_giro_completo(app_fonte):
    from portale.carico import Sorveglianza
    from test_carico import stato
    fonte = FonteFinta(liste=VISTA)
    app = app_fonte(fonte, Sorveglianza(lambda: stato(), ogni_s=0.01))
    c = _client(app, "mmarangoni")
    r = c.post("/strumenti/liste-prelievo/avvia")
    assert r.status_code == 302
    url = r.headers["Location"]
    testo = _attendi(c, url)
    assert "File pronti" in testo and "12345 ZONA A.atecodtag" in testo and "senza il nome della lista" in testo
    token = re.search(r"/stato/([0-9a-f]{32})", url).group(1)
    f = c.get(f"/strumenti/liste-prelievo/scarica/{token}")
    assert f.status_code == 200 and f.mimetype == "application/zip"
    assert len(_zip(f.data)) == 2
    reg = app.extensions["portale"]["registro"].ultimi()[0]
    assert reg["login"] == "mmarangoni" and reg["esito"] == "ok" and "2 liste" in reg["dettaglio"]
    assert _client(app, "altro").get(url).status_code == 403


def test_liste_vuote(app_fonte):
    c = _client(app_fonte(FonteFinta()), "mmarangoni")
    testo = _attendi(c, c.post("/strumenti/liste-prelievo/avvia").headers["Location"])
    assert "Nessuna lista da prelevare" in testo and "Scarica" not in testo


def test_liste_gestionale_sotto_sforzo(app_fonte):
    from portale.carico import Sorveglianza
    from test_carico import stato
    sorv = Sorveglianza(lambda: stato(cpu=(95, 95)), dormi=lambda _s: None, attesa_riprova_s=30, attesa_massima_s=30)
    app = app_fonte(FonteFinta(liste=VISTA), sorv)
    c = _client(app, "mmarangoni")
    testo = _attendi(c, c.post("/strumenti/liste-prelievo/avvia").headers["Location"])
    assert "sotto sforzo" in testo and "Crea i file" in testo
    assert app.extensions["portale"]["registro"].ultimi()[0]["esito"] == "errore"


def test_etichette_pagine(app_fonte):
    app = app_fonte(FonteFinta())
    c = _client(app, "marca")
    pagina = c.get("/strumenti/etichette-ubicazioni/").get_data(as_text=True)
    assert 'name="da_piano" value="1"' in pagina and 'name="a_piano" value="5"' in pagina
    testo = c.post("/strumenti/etichette-ubicazioni/", data=dict(
        corsia="l06", da_pallet="7", da_semipallet="A", da_piano="1", a_pallet="8", a_semipallet="B",
        a_piano="5")).get_data(as_text=True)
    assert "20 etichette" in testo and "L06.007.A.1" in testo and "L06.008.B.5" in testo
    link = re.search(r'href="(/strumenti/etichette-ubicazioni/scarica\?[^"]+)"', testo).group(1).replace("&amp;", "&")
    f = c.get(link)
    assert f.status_code == 200 and 'filename="Etichette Corsia L06.csv"' in f.headers["Content-Disposition"]
    assert f.data.startswith(b"L06.007.A.1\r\n") and f.data.count(b"\r\n") == 20
    reg = app.extensions["portale"]["registro"].ultimi()[0]
    assert reg["strumento"] == "etichette_ubicazioni" and "20 etichette" in reg["dettaglio"]


def test_etichette_valori_sbagliati(app_fonte):
    c = _client(app_fonte(FonteFinta()), "marca")
    testo = c.post("/strumenti/etichette-ubicazioni/", data=dict(
        corsia="L06", da_pallet="9", da_semipallet="A", da_piano="1", a_pallet="3", a_semipallet="B",
        a_piano="5")).get_data(as_text=True)
    assert "non può essere oltre" in testo and 'value="9"' in testo                 # valori lasciati nel modulo
    assert c.get("/strumenti/etichette-ubicazioni/scarica?corsia=X").status_code == 400
