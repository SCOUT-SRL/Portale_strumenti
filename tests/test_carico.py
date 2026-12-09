"""Controllo del carico del gestionale prima e durante le letture pesanti."""

import threading
import time
from datetime import datetime

import pytest

from portale import carico
from portale.carico import GestionaleOccupato, Sorveglianza, motivi_stop


def stato(cpu=(10, 10, 10), coda=0, cpu_logiche=24, richieste=()):
    return dict(cpu=list(cpu), in_coda=coda, cpu_logiche=cpu_logiche, richieste=list(richieste))


def richiesta(login="atelier98", attesa=None, bloccata_da=0):
    return dict(login=login, attesa=attesa, bloccata_da=bloccata_da)


# ------------------------------------------------------------------ soglie

def test_tranquillo():
    assert motivi_stop(stato(), durante=False) == []


def test_cpu_media_prima_ultima_durante():
    s = stato(cpu=(90, 10, 10, 10, 10))           # picco appena arrivato: media 26%, ultima 90%
    assert motivi_stop(s, durante=False) == []
    assert "CPU del gestionale al 90%" in motivi_stop(s, durante=True)
    assert motivi_stop(stato(cpu=(80, 75, 70)), durante=False) == ["CPU del gestionale al 75%"]


def test_coda_blocchi_memoria():
    s = stato(coda=30, richieste=[richiesta(bloccata_da=55), richiesta(attesa="RESOURCE_SEMAPHORE")])
    m = motivi_stop(s, durante=True)
    assert len(m) == 3 and any("coda" in x for x in m) and any("bloccate" in x for x in m)


def test_altre_letture_nostre_fermano_solo_la_partenza():
    s = stato(richieste=[richiesta("scout_readonly")])
    assert motivi_stop(s, durante=False) == ["1 altre letture dei nostri strumenti in corso"]
    assert motivi_stop(s, durante=True) == []      # durante: è la nostra lettura


def test_intervallo_ufficio():
    assert carico.intervallo(datetime(2026, 12, 1, 10, 0)) == 15
    assert carico.intervallo(datetime(2026, 12, 1, 19, 0)) == 60


# ------------------------------------------------------------------ attesa del via libera

def test_aspetta_e_riparte():
    sequenza = iter([stato(cpu=(90, 90)), stato(cpu=(90, 90)), stato()])
    dormite, messaggi = [], []
    s = Sorveglianza(lambda: next(sequenza), dormi=dormite.append, attesa_riprova_s=30, attesa_massima_s=600)
    s.attendi_via_libera(messaggi.append)
    assert dormite == [30, 30] and len(messaggi) == 2 and "Gestionale occupato" in messaggi[0]


def test_rinuncia_dopo_attesa_massima():
    s = Sorveglianza(lambda: stato(cpu=(95, 95)), dormi=lambda _s: None, attesa_riprova_s=30, attesa_massima_s=90)
    with pytest.raises(GestionaleOccupato, match="lettura non avviata"):
        s.attendi_via_libera()


def test_senza_controllo_non_parte():
    def rotto():
        raise ConnectionError("monitor giù")
    s = Sorveglianza(rotto, dormi=lambda _s: None, attesa_riprova_s=30, attesa_massima_s=30)
    with pytest.raises(GestionaleOccupato, match="controllo del carico non disponibile"):
        s.attendi_via_libera()


# ------------------------------------------------------------------ durante la lettura

def test_lettura_tranquilla():
    s = Sorveglianza(lambda: stato(), ogni_s=0.01)
    assert s.esegui(lambda: (time.sleep(0.05), [1, 2])[1], lambda: None) == [1, 2]


def test_messaggio_della_lettura():
    """Il messaggio mostrato durante la lettura è quello dello strumento (era fisso sulle esistenze)."""
    passi = []
    Sorveglianza(lambda: stato(), ogni_s=0.01).esegui(lambda: [], lambda: None, passi.append, "Lettura delle liste")
    assert passi[-1] == "Lettura delle liste"
    passi.clear()
    Sorveglianza(lambda: stato(), ogni_s=0.01).esegui(lambda: [], lambda: None, passi.append)
    assert "esistenze" not in passi[-1]


def test_lettura_fermata_e_annullata():
    controlli = iter([stato(), stato(), stato(cpu=(95,))])         # partenza ok, poi un controllo ok, poi stop
    annullata = threading.Event()

    def lettura():
        annullata.wait(5)                                            # la query finisce solo se annullata
        raise RuntimeError("Operation canceled")

    s = Sorveglianza(lambda: next(controlli), ogni_s=0.01)
    with pytest.raises(GestionaleOccupato, match="Lettura fermata"):
        s.esegui(lettura, annullata.set)
    assert annullata.is_set()


def test_errore_della_lettura_si_propaga():
    def lettura():
        raise ValueError("vista sparita")
    with pytest.raises(ValueError, match="vista sparita"):
        Sorveglianza(lambda: stato(), ogni_s=0.01).esegui(lettura, lambda: None)


def test_fonte_senza_sorveglianza_non_legge():
    from portale.fonte import FonteGestionale

    def mai():
        raise AssertionError("non doveva connettersi")
    with pytest.raises(GestionaleOccupato, match="non configurato"):
        FonteGestionale(mai).esistenze_capienza(sorveglianza=None)


def test_sorveglianza_da_config():
    assert carico.sorveglianza_da_config({}) is None
    assert isinstance(carico.sorveglianza_da_config({"database_monitoring": {"server": "s", "user": "u",
                                                                             "password": "p"}}), Sorveglianza)
