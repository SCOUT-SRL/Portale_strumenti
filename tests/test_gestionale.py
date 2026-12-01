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


def test_foto_leggibili_dal_pc(fonte, esempi):
    from portale.immagini import apri_foto
    foto = fonte.foto_varianti([m + v for m, v in esempi])
    assert any(apri_foto(p) is not None for p in foto.values())
