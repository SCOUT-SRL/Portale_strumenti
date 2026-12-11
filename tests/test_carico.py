"""Controllo del carico del gestionale prima e durante le letture pesanti."""

import threading
import time
from datetime import datetime

import pytest

from portale import carico
from portale.carico import GestionaleOccupato, Sorveglianza, motivi_stop


def stato(cpu=(10, 10, 10), coda=0, cpu_logiche=24, richieste=()):
    return dict(cpu=list(cpu), in_coda=coda, cpu_logiche=cpu_logiche, richieste=list(richieste))


def richiesta(login="atelier98", attesa=None, bloccata_da=0, attesa_ms=60_000, bloccante="atelier98", sessione=99):
    return dict(login=login, attesa=attesa, bloccata_da=bloccata_da, attesa_ms=attesa_ms, bloccante=bloccante,
                sessione=sessione)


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


def test_blocchi_brevi_tra_altri_non_fermano():
    brevi = [richiesta(bloccata_da=55, attesa_ms=3_000), richiesta(bloccata_da=56, attesa_ms=9_999)]
    assert motivi_stop(stato(richieste=brevi), durante=True) == []
    assert motivi_stop(stato(richieste=brevi), durante=False) == []


def test_blocchi_lunghi_o_causati_da_noi_fermano():
    s = stato(richieste=[richiesta(bloccata_da=55, attesa_ms=10_000),
                         richiesta(bloccata_da=113, attesa_ms=500, bloccante="scout_readonly")])
    assert motivi_stop(s, durante=True) == ["1 richieste bloccate dalle nostre letture",
                                            "1 richieste bloccate da più di 10 secondi"]


def test_attese_tra_i_thread_della_stessa_query_non_contano():
    s = stato(richieste=[richiesta(bloccata_da=99, sessione=99, attesa_ms=60_000)])
    assert motivi_stop(s, durante=True) == []


def test_stato_da_cursore_legge_durata_e_bloccante():
    class Cur:
        def __init__(self):
            self.ultima = ""

        def execute(self, sql):
            self.ultima = sql

        def fetchall(self):
            if "ring_buffers" in self.ultima:
                return [(12,), (None,)]
            return [("atelier98", "LCK_M_S", 113, 2500, "scout_readonly", 70), ("x", None, 0, 0, None, 71)]

        def fetchone(self):
            return (0, 24)

    s = carico.stato_da_cursore(Cur())
    assert s["cpu"] == [12] and s["richieste"][0] == dict(login="atelier98", attesa="LCK_M_S", bloccata_da=113,
                                                          attesa_ms=2500, bloccante="scout_readonly", sessione=70)
    assert motivi_stop(s, durante=True) == ["1 richieste bloccate dalle nostre letture"]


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


def _prepara_fermabile(esiti, chiuse):
    """Tentativi di lettura: 'stop' = resta appesa finché non viene annullata, altrimenti restituisce il valore."""
    seq = iter(esiti)

    def prepara():
        esito, annullata = next(seq), threading.Event()

        def lettura():
            if esito == "stop":
                annullata.wait(5)
                raise RuntimeError("Operation canceled")
            return esito
        return lettura, annullata.set, lambda: chiuse.append(1)
    return prepara


def test_lettura_fermata_si_rifa_dopo_30_secondi():
    # 1° tentativo: partenza ok, poi blocchi -> fermato; 2°: partenza ok e lettura finita
    controlli = iter([stato(), stato(richieste=[richiesta(bloccata_da=60), richiesta(bloccata_da=61)]),
                      stato(), stato(), stato()])
    dormite, passi, chiuse = [], [], []
    s = Sorveglianza(lambda: next(controlli), dormi=dormite.append, attesa_riprova_s=30, ogni_s=0.01)
    assert s.esegui_con_riprova(_prepara_fermabile(["stop", ["riga"]], chiuse), passi.append) == ["riga"]
    assert dormite == [30] and len(chiuse) == 2                          # una connessione nuova per tentativo
    assert any("2 richieste bloccate" in p and "Nuovo tentativo tra 30 secondi (1 di 5)" in p for p in passi)


def test_lettura_fermata_troppe_volte_rinuncia():
    s = Sorveglianza(lambda: stato(cpu=(10,)), dormi=lambda _s: None, ogni_s=0.01)
    stati = iter([stato(), stato(cpu=(95,))] * 3)
    s._leggi = lambda: next(stati)
    chiuse = []
    with pytest.raises(GestionaleOccupato, match="Fermata 3 volte di seguito") as e:
        s.esegui_con_riprova(_prepara_fermabile(["stop"] * 3, chiuse), riprove=2)
    assert e.value.durante and len(chiuse) == 3


def test_non_partita_non_si_rifa():
    s = Sorveglianza(lambda: stato(cpu=(95, 95)), dormi=lambda _s: None, attesa_riprova_s=30, attesa_massima_s=30)
    chiuse = []
    with pytest.raises(GestionaleOccupato, match="lettura non avviata") as e:
        s.esegui_con_riprova(_prepara_fermabile([["x"]] * 6, chiuse))
    assert not e.value.durante and len(chiuse) == 1


def test_fonte_rifa_la_lettura_con_connessione_nuova():
    from portale.fonte import FonteGestionale
    aperte = []

    class Cursore:
        def __init__(self, n):
            self.n, self.annullato = n, threading.Event()
            self.description = [("ModelloVariante",)]

        def execute(self, sql):
            if self.n == 1:                                              # il primo tentativo resta appeso
                self.annullato.wait(5)
                raise RuntimeError("Operation canceled")

        def fetchall(self):
            return [("MV1",)]

        def cancel(self):
            self.annullato.set()

    class Conn:
        def __init__(self):
            aperte.append(self)
            self.chiusa, self.cur = False, Cursore(len(aperte))

        def cursor(self):
            return self.cur

        def close(self):
            self.chiusa = True

    controlli = iter([stato(), stato(cpu=(95,)), stato(), stato(), stato()])
    s = Sorveglianza(lambda: next(controlli), dormi=lambda _s: None, ogni_s=0.01)
    assert FonteGestionale(Conn).prospetto_esistenze(sorveglianza=s) == [{"ModelloVariante": "MV1"}]
    assert len(aperte) == 2 and all(c.chiusa for c in aperte)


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
