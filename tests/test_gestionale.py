"""Letture vere dal gestionale, in sola lettura e leggere (pochi codici). Solo con: pytest --db"""

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def fonte():
    from shared.config_loader import ConfigLoader
    from portale.fonte import FonteGestionale, connessione_da_config
    cfg = ConfigLoader(BASE / "config.yaml").load()
    return FonteGestionale(connessione_da_config(cfg["database"], "Portale_strumenti_test"))


@pytest.fixture(scope="module")
def esempi(fonte):
    """Due ModelliVariante recenti con foto, letti dal gestionale."""
    righe = fonte._leggi(
        "SELECT TOP 2 A.MD_CODICE AS m, A.VA_CODICE AS v FROM at98db.dbo.Articoli A WITH(NOLOCK) "
        "INNER JOIN at98db.dbo.Riferimenti R WITH(NOLOCK) ON R.RF_TABELLA = 'ARTICOLI' AND R.RF_RECORD_ID = A.VA_ID "
        "AND R.RF_TIPO = 'P0' AND R.RF_CANCELLATO = 0 ORDER BY A.VA_ID DESC")
    assert len(righe) == 2
    return [(r["m"].strip(), r["v"].strip()) for r in righe]


def test_dati_articoli_campi(fonte, esempi):
    codici = [m + v for m, v in esempi]
    dati = fonte.dati_articoli(codici, per_modello_variante=False)
    assert set(dati) == set(codici)
    campi = next(iter(dati.values()))
    from portale.strumenti.info_articoli_foto import CAMPI_ANAGRAFICA
    assert set(CAMPI_ANAGRAFICA) <= set(campi)


def test_dati_per_modello_e_variante(fonte, esempi):
    dati = fonte.dati_articoli([m + v for m, v in esempi], per_modello_variante=True)
    assert set(dati) == {m + v for m, v in esempi}


def test_foto_varianti_e_modelli(fonte, esempi):
    codici = [m + v for m, v in esempi]
    foto = fonte.foto_varianti(codici)
    assert foto and all(p for p in foto.values())
    modelli = fonte.foto_modelli([esempi[0][0]])
    assert esempi[0][0] in modelli
    assert all(f in ("MODELLO", "VARIANTE") for _, f in modelli[esempi[0][0]])


def test_nomi_negozi_esclusi(fonte):
    # ORDINI AFFILIATI (90000060) compare nella vista della capienza e va escluso
    assert "ORDINI AFFILIATI" in fonte.nomi_negozi([90000060, 57])


def test_colonne_vista_capienza(fonte):
    """Solo i metadati della vista (pesante, oltre un minuto): le colonne attese dallo strumento ci sono."""
    from portale.strumenti.controllo_capienza import COLONNE_VISTA
    righe = fonte._leggi("SELECT c.name FROM Viste_di_servizio.sys.columns c "
                         "WHERE c.object_id = OBJECT_ID('Viste_di_servizio.dbo.Controllo_capienza_espositiva_Ver_2')")
    assert set(COLONNE_VISTA) <= {r["name"] for r in righe}


def test_colonne_vista_liste_prelievo(fonte):
    """Solo i metadati (tempo della vista non misurato): ci sono le colonne lette dallo strumento."""
    from portale.fonte import VISTA_LISTE_SPLIT
    righe = fonte._leggi("SELECT c.name FROM Viste_di_servizio.sys.columns c "
                         "WHERE c.object_id = OBJECT_ID(?)", ("Viste_di_servizio.dbo." + VISTA_LISTE_SPLIT,))
    assert {"Lista", "Ubicazione1", "ModelloVariante", "Taglia", "MM_QTA"} <= {r["name"] for r in righe}


def test_colonne_vista_prospetto_esistenze(fonte):
    """Solo i metadati (vista pesante, 85 s): ci sono le colonne che config.yaml fa aggiornare nel FILE DEI SALDI."""
    from shared.config_loader import ConfigLoader
    from portale.strumenti.prospetto_saldi import Regole, norm
    regole = Regole.da_config(ConfigLoader(BASE / "config.yaml").load()["strumenti"]["prospetto_saldi"])
    righe = fonte._leggi("SELECT c.name FROM Viste_di_servizio.sys.columns c "
                         "WHERE c.object_id = OBJECT_ID('Viste_di_servizio.dbo.Prospetto_Esistenze')")
    nomi = {norm(r["name"]) for r in righe}
    assert {norm(n) for n in [regole.chiave] + regole.aggiornate} <= nomi


def test_tabelle_taglie(fonte):
    """Taglie attive in ordine TR_ORDINE: la S come nella TabelleTaglie.xls, la F con le mezze misure."""
    t = fonte.tabelle_taglie()
    assert len(t) > 30
    assert t["S"][:3] == ["27/30", "31/34", "35/38"]
    assert t["F"][:3] == ["35", "35,5", "36"]


def test_controllo_del_carico_vero():
    """Utenza di monitoraggio di shared/secrets.yaml: legge lo stato del server (solo DMV)."""
    from shared.config_loader import ConfigLoader
    from portale.carico import sorveglianza_da_config
    s = sorveglianza_da_config(ConfigLoader(BASE / "config.yaml").load())
    assert s is not None, "manca database_monitoring in shared/secrets.yaml"
    stato = s._leggi()
    assert stato["cpu"] and stato["cpu_logiche"] >= 1
    assert not any("non disponibile" in m for m in s.controlla(durante=False))


def test_foto_leggibili_dal_pc(fonte, esempi):
    from portale.immagini import apri_foto
    foto = fonte.foto_varianti([m + v for m, v in esempi])
    assert any(apri_foto(p) is not None for p in foto.values())
