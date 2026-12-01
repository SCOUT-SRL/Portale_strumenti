"""Controllo delle librerie all'avvio e installazione solo dai pacchetti locali."""

import pytest

from portale import dipendenze as dip


@pytest.fixture
def req(tmp_path):
    p = tmp_path / "requirements.txt"
    p.write_text("# commento\nflask>=3.1\n\nxlrd>=2.0   # .xls\npillow\n", encoding="utf-8")
    return p


@pytest.fixture
def wheels(tmp_path):
    d = tmp_path / "wheels"
    d.mkdir()
    return d


@pytest.fixture(autouse=True)
def esito_pulito():
    yield
    dip.ESITO.update(ok=True, mancanti=[], installati=[], errore="")


def _versioni(**v):
    return lambda nome: v.get(nome)


def test_lettura_requisiti(req):
    assert dip.leggi_requisiti(req) == [("flask", "3.1"), ("xlrd", "2.0"), ("pillow", None)]


def test_riga_non_gestita(tmp_path):
    p = tmp_path / "r.txt"
    p.write_text("flask==3.1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        dip.leggi_requisiti(p)


def test_tutto_presente_nessuna_installazione(req, wheels):
    chiamate = []
    e = dip.assicura(req, wheels, log=lambda *_: None, versione=_versioni(flask="3.1.2", xlrd="2.0.2", pillow="12"),
                     installa=lambda *a: chiamate.append(a) or (True, ""), virtuale=True)
    assert e["ok"] and e["mancanti"] == [] and chiamate == []


def test_versione_vecchia_conta_come_mancante():
    assert dip.mancanti([("flask", "3.1"), ("xlrd", "2.0")], _versioni(flask="3.0.9", xlrd="2.0.2")) == \
        ["flask 3.0.9 (serve >= 3.1)"]
    assert dip.mancanti([("x", "2.10")], _versioni(x="2.9")) == ["x 2.9 (serve >= 2.10)"]


def test_mancante_si_installa_dai_pacchetti_locali(req, wheels):
    installate = {"flask": "3.1.2", "pillow": "12"}
    chiamate = []

    def installa(r, w):
        chiamate.append((r, w))
        installate["xlrd"] = "2.0.2"
        return True, ""

    e = dip.assicura(req, wheels, log=lambda *_: None, versione=installate.get, installa=installa, virtuale=True)
    assert chiamate == [(req, wheels)]
    assert e["ok"] and e["installati"] == ["xlrd 2.0.2"] and e["mancanti"] == []


def test_installazione_non_riuscita(req, wheels):
    e = dip.assicura(req, wheels, log=lambda *_: None, versione=_versioni(flask="3.1.2", pillow="12"),
                     installa=lambda r, w: (False, "No matching distribution found for xlrd"), virtuale=True)
    assert not e["ok"] and e["mancanti"] == ["xlrd (assente)"] and "No matching distribution" in e["errore"]
    assert dip.essenziali_mancanti() == []                      # xlrd non è essenziale: il portale parte


def test_fuori_dal_venv_non_installa(req, wheels):
    chiamate = []
    e = dip.assicura(req, wheels, log=lambda *_: None, versione=_versioni(pillow="12"),
                     installa=lambda *a: chiamate.append(a) or (True, ""), virtuale=False)
    assert chiamate == [] and not e["ok"] and "ambiente virtuale" in e["errore"]
    assert dip.essenziali_mancanti() == ["flask (assente)"]


def test_senza_cartella_pacchetti_non_installa(req, tmp_path):
    chiamate = []
    e = dip.assicura(req, tmp_path / "non_esiste", log=lambda *_: None, versione=_versioni(),
                     installa=lambda *a: chiamate.append(a) or (True, ""), virtuale=True)
    assert chiamate == [] and "Manca la cartella" in e["errore"]


def test_requisiti_veri_del_progetto_leggibili():
    from pathlib import Path
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    nomi = [n for n, _ in dip.leggi_requisiti(req)]
    assert {"flask", "waitress", "openpyxl", "xlrd", "pyspnego"} <= set(nomi)


def test_ogni_requisito_ha_il_suo_pacchetto_in_wheels():
    """Ogni libreria di requirements.txt deve avere il file in deploy/wheels (sul server non c'è internet)."""
    from pathlib import Path
    base = Path(__file__).resolve().parent.parent
    wheels = base / "deploy" / "wheels"
    if not wheels.is_dir():
        pytest.skip("deploy/wheels non presente (non va nel repository)")
    nomi_file = [f.name.lower().replace("-", "_") for f in wheels.glob("*.whl")]
    for nome, _ in dip.leggi_requisiti(base / "requirements.txt"):
        n = nome.replace("-", "_").replace(".", "_")
        assert any(f.startswith(n + "_") or f.startswith(n + "-") for f in nomi_file), f"manca il pacchetto di {nome}"


def test_salute_mostra_le_librerie(tmp_path):
    from conftest import FonteFinta
    from portale.app import crea_app
    dip.ESITO.update(ok=False, mancanti=["xlrd (assente)"], installati=[], errore="Installazione non riuscita")
    app = crea_app({"dati": str(tmp_path), "accesso": {"dominio": "SCOUT"}}, FonteFinta(),
                   riconosci=lambda r: None, gruppi_di=lambda l: [])
    j = app.test_client().get("/salute").json
    assert j["ok"] is False and j["librerie"]["mancanti"] == ["xlrd (assente)"]
