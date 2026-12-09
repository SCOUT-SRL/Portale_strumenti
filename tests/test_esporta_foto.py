"""Esporta foto da ordine: un JPG per immagine, nome dalle colonne D ed E della sua riga."""

import io
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from PIL import Image

from conftest import FonteFinta
from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.strumenti import esporta_foto as ef


def _png(colore, w=60, h=90, alfa=False):
    buf = io.BytesIO()
    Image.new("RGBA" if alfa else "RGB", (w, h), colore + ((0,) if alfa else ())).save(buf, "PNG")
    buf.seek(0)
    return buf


def file_ordine() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ordine"
    ws.append(["Fornitore", "Negozio", "Foto", "MODELLO", "VARIANTE"])
    ws.append([None, None, None, "M1", "AA"])
    ws.append([None, None, None, "M2", "B/B"])          # carattere non ammesso nei nomi di file
    ws.append([None, None, None, "M1", "AA"])           # stesso codice, immagine diversa
    ws.append([None, None, None, "M3", 1.0])            # variante numerica
    ws.add_image(XlImage(_png((200, 0, 0))), "C2")
    ws.add_image(XlImage(_png((0, 200, 0), alfa=True)), "C3")
    ws.add_image(XlImage(_png((0, 0, 200))), "C4")
    ws.add_image(XlImage(_png((200, 0, 0))), "C2")      # stessa immagine e stesso codice: una volta sola
    ws.add_image(XlImage(_png((90, 90, 90))), "C5")
    altro = wb.create_sheet("Note")
    altro.add_image(XlImage(_png((10, 10, 10))), "A7")   # nessun codice in D7/E7
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _zip(dati):
    return zipfile.ZipFile(io.BytesIO(dati))


def test_lettura_immagini_e_celle():
    ims = ef.leggi_immagini(file_ordine())
    assert [(i.foglio, i.riga, i.colonna) for i in ims] == [
        ("Ordine", 2, 3), ("Ordine", 3, 3), ("Ordine", 4, 3), ("Ordine", 2, 3), ("Ordine", 5, 3), ("Note", 7, 1)]


def test_esporta_nomi_e_regole():
    dati, esito = ef.esporta(file_ordine(), "Ordine ONLY.xlsx")
    z = _zip(dati)
    assert sorted(z.namelist()) == sorted(["M1AA.jpg", "M2B_B.jpg", "M1AA_2.jpg", "M31.jpg",
                                           "senza_codice_Note_riga7.jpg"])
    with Image.open(io.BytesIO(z.read("M2B_B.jpg"))) as im:          # PNG trasparente -> JPG su fondo bianco
        assert im.format == "JPEG" and im.mode == "RGB" and im.getpixel((5, 5)) == (255, 255, 255)
    with Image.open(io.BytesIO(z.read("M1AA.jpg"))) as im:
        r, g, b = im.getpixel((5, 5))
        assert r > 180 and g < 40                                      # la prima, rossa
    voci = dict(esito.voci)
    assert voci["Immagini nel file"] == 6 and voci["Foto nello zip"] == 5
    assert voci["Immagini ripetute (salvate una volta)"] == 1
    assert any("senza Modello/Variante" in a for a in esito.avvisi)
    assert any("M1AA_2.jpg" in a for a in esito.avvisi)
    assert ef.nome_zip("Ordine ONLY.xlsx") == "Foto Ordine ONLY.zip"


def test_ritaglio_fatto_in_excel():
    """tests/dati/oggetti_excel.xlsx: foto 200x300 px, ritagliata in Excel di 30 pt in alto. Excel misura il
    ritaglio sulla dimensione originale (300 px = 225 pt): 30/225 = 13,3%, restano 260 px."""
    f = (Path(__file__).parent / "dati" / "oggetti_excel.xlsx").read_bytes()
    ims = ef.leggi_immagini(f)
    assert len(ims) == 1 and ims[0].ritaglio[1] == pytest.approx(30 / 225, abs=0.001)
    with Image.open(io.BytesIO(ef.a_jpg(ims[0]))) as im:
        assert im.size == (200, 260)


def test_file_sbagliati():
    with pytest.raises(ErroreFile, match="xls"):
        ef.esporta(b"x", "vecchio.xls")
    wb = Workbook()
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ErroreFile, match="non ci sono immagini"):
        ef.esporta(buf.getvalue(), "vuoto.xlsx")
    with pytest.raises(ErroreFile):
        ef.esporta(b"non zip", "finto.xlsx")


def test_pagina_zip(tmp_path):
    cfg = {"dati": str(tmp_path), "accesso": {"dominio": "SCOUT", "amministratori": []},
           "reparti": [{"id": "ordini_marca", "nome": "Ordini marca", "gruppi": ["Portale_Ordini_marca"]}],
           "strumenti": {"esporta_foto": {"reparti": ["ordini_marca"]}}}
    app = crea_app(cfg, FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: ["Portale_Ordini_marca"] if l == "cbolla" else [])
    c = app.test_client()
    c.environ_base["HTTP_X_UTENTE"] = "SCOUT\\cbolla"
    r = c.post("/strumenti/esporta-foto/elabora", data={"file": (io.BytesIO(file_ordine()), "Ordine.xlsx")},
               content_type="multipart/form-data")
    testo = r.get_data(as_text=True)
    assert "Foto nello zip" in testo and "M1AA.jpg" in testo
    token = re.search(r"/scarica/([0-9a-f]{32})", testo).group(1)
    f = c.get(f"/strumenti/esporta-foto/scarica/{token}")
    assert f.status_code == 200 and f.mimetype == "application/zip" and "Foto Ordine.zip" in f.headers["Content-Disposition"]
    assert len(_zip(f.data).namelist()) == 5
    assert app.extensions["portale"]["registro"].ultimi()[0]["dettaglio"] == "5 foto"
    altro = app.test_client()
    altro.environ_base["HTTP_X_UTENTE"] = "SCOUT\\nessuno"
    assert altro.get("/strumenti/esporta-foto/").status_code == 403
