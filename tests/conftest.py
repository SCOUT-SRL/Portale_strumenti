"""Batteria di test del Portale strumenti.
    pytest                 # test veloci con dati finti (sempre)
    pytest --db            # anche le letture vere dal gestionale, in sola lettura (quando si toccano le query)
"""

import io
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))


def pytest_addoption(parser):
    parser.addoption("--db", action="store_true", help="esegue anche i test sul gestionale vero (sola lettura)")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--db"):
        return
    salta = pytest.mark.skip(reason="serve --db")
    for it in items:
        if "db" in it.keywords:
            it.add_marker(salta)


def foto_finta(cartella: Path, nome: str, w=400, h=600, colore=(200, 30, 30)) -> str:
    from PIL import Image
    p = cartella / nome
    Image.new("RGB", (w, h), colore).save(p, "JPEG")
    return str(p)


class FonteFinta:
    """Stesse risposte della FonteGestionale, da dizionari. Registra le chiamate."""

    def __init__(self, articoli=None, foto=None, modelli=None, esistenze=None, negozi=None, liste=None,
                 prospetto=None):
        self.articoli = articoli or {}      # ModelloVariante -> dict campi (come la funzione: nomi con spazi)
        self.foto = foto or {}              # ModelloVariante -> percorso
        self.modelli = modelli or {}        # codice -> [(percorso, fonte)]
        self.esistenze = esistenze or []    # righe della vista Controllo_capienza_espositiva_Ver_2
        self.negozi = negozi or {}          # NE_ID -> NE_DES
        self.liste = liste or []            # righe della vista Liste_di_prelievo_per_split_prelievi_per_prove
        self.prospetto = prospetto or []    # righe della vista Prospetto_Esistenze
        self.chiamate = []

    def prospetto_esistenze(self, sorveglianza=None, passo=lambda testo: None):
        self.chiamate.append(("prospetto",))
        if sorveglianza is not None:
            return sorveglianza.esegui(lambda: [dict(r) for r in self.prospetto], lambda: None, passo)
        return [dict(r) for r in self.prospetto]

    def esistenze_capienza(self, sorveglianza=None, passo=lambda testo: None):
        self.chiamate.append(("esistenze",))
        if sorveglianza is not None:
            return sorveglianza.esegui(lambda: [dict(r) for r in self.esistenze], lambda: None, passo)
        return [dict(r) for r in self.esistenze]

    def liste_prelievo_split(self, sorveglianza=None, passo=lambda testo: None):
        self.chiamate.append(("liste",))
        if sorveglianza is not None:
            return sorveglianza.esegui(lambda: [dict(r) for r in self.liste], lambda: None, passo)
        return [dict(r) for r in self.liste]

    def tabelle_taglie(self):
        self.chiamate.append(("taglie",))
        return {"S": ["XS", "S", "M", "L", "XL"], "F": ["35", "35,5", "36"], "UN": ["UNI"]}

    def nomi_negozi(self, ids):
        self.chiamate.append(("negozi", list(ids)))
        return {self.negozi[i] for i in ids if i in self.negozi}

    def dati_articoli(self, codici, per_modello_variante):
        self.chiamate.append(("dati", list(codici), per_modello_variante))
        out = {}
        for mv, campi in self.articoli.items():
            k = (campi["Modello"] + campi["Variante"]) if per_modello_variante else mv
            if k in codici:
                out[k] = {n.upper().replace(" ", ""): v for n, v in campi.items()}
        return out

    def foto_varianti(self, codici):
        self.chiamate.append(("foto", list(codici)))
        return {k: v for k, v in self.foto.items() if k in codici and "," not in k}

    def foto_modelli(self, codici):
        self.chiamate.append(("modelli", list(codici)))
        return {k: v for k, v in self.modelli.items() if k in codici}


def con_gruppi(cfg: dict, gruppi_per_utente: dict) -> dict:
    """Configurazione di prova nel vecchio formato con i gruppi, da {login: [gruppi]} (gruppi_iniziali): al primo
    avvio l'archivio dei permessi li scioglie in utenti per strumento (0.12.0)."""
    gi: dict = {}
    for login, gruppi in gruppi_per_utente.items():
        for g in gruppi:
            chiave = next((k for k in gi if k.lower() == g.lower()), g)
            gi.setdefault(chiave, {"membri": []})["membri"].append(login)
    return dict(cfg, gruppi_iniziali=gi)


def verifica_finta(login: str) -> bool:
    """Al posto del controllo in AD: esistono tutti tranne 'fantasma...'; 'dcgiu' simula il controller che non risponde."""
    if login == "dcgiu":
        raise OSError("DsGetDcName: errore 1355")
    return not login.startswith("fantasma")


def articolo(modello, variante, **campi):
    base = {"ModelloVariante": modello + variante, "Modello Variante": modello + variante, "Modello": modello,
            "Variante": variante, "Brand": "BRAND " + modello, "Colore": "COLORE " + variante, "Stagione": "26PE",
            "ACQUISTOLORDO": 10.5, "VENDITA": 29.9}
    base.update(campi)
    return base


def xlsx(righe, titolo_righe=0, larghezze=None, nome_foglio="Foglio1", altri_fogli=()) -> bytes:
    """File Excel: `titolo_righe` righe di titolo sopra, poi le righe date (la prima è l'intestazione)."""
    wb = Workbook()
    ws = wb.active
    ws.title = nome_foglio
    for i in range(titolo_righe):
        ws.cell(i + 1, 1, f"Titolo {i + 1}")
    for r, riga in enumerate(righe, start=titolo_righe + 1):
        for c, v in enumerate(riga, start=1):
            ws.cell(r, c, v)
    for lettera, w in (larghezze or {}).items():
        ws.column_dimensions[lettera].width = w
    for nome in altri_fogli:
        wb.create_sheet(nome)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
