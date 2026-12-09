"""
Esporta foto da ordine
======================
Rifà nel portale la macro Esporta_foto_da_ordine: per ogni immagine di ogni foglio del file ordine salva un
JPG che si chiama come le colonne D ed E (Modello e Variante) della riga in cui sta l'angolo in alto a
sinistra dell'immagine. La macro li salvava in C:\\at98\\tempfoto; qui si scarica uno zip.

La macro ingrandiva l'immagine, la copiava in un grafico e ne esportava lo schermo; qui si prende
direttamente l'immagine contenuta nel file, a piena risoluzione, con il ritaglio fatto in Excel (srcRect).

Differenze volute: nomi senza caratteri non ammessi da Windows; immagine senza codice in D/E salvata come
senza_codice_<foglio>_riga<N>.jpg (la macro faceva ".jpg"); stesso nome con immagine diversa salvato come
<nome>_2.jpg (la macro sovrascriveva: restava l'ultima); stessa immagine ripetuta salvata una volta sola.
Si leggono solo .xlsx/.xlsm: nei .xls le immagini non si possono leggere.
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from openpyxl import load_workbook

from portale.file_excel import ErroreFile
from portale.strumenti.info_articoli_foto import testo_cella

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
      "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
_R_EMBED = "{%s}embed" % NS["r"]
_VIETATI = re.compile(r'[\\/:*?"<>|\r\n\t]+')
QUALITA_JPG = 92


@dataclass
class Immagine:
    foglio: str
    riga: int                 # 1-based, riga dell'angolo in alto a sinistra
    colonna: int
    dati: bytes
    nome_media: str
    ritaglio: tuple = (0, 0, 0, 0)     # sinistra, sopra, destra, sotto in frazioni (srcRect / 100000)


@dataclass
class Esito:
    righe: int = 0                      # foto nello zip (per il registro)
    colonne: list = field(default_factory=list)
    avvisi: list = field(default_factory=list)
    voci: list = field(default_factory=list)          # (etichetta, valore) per la pagina
    nomi: list = field(default_factory=list)


def _rels(z: zipfile.ZipFile, parte: str) -> dict:
    """Id -> percorso assoluto nella cartella zip, dalle relazioni della parte indicata."""
    cartella, nome = posixpath.split(parte)
    p = posixpath.join(cartella, "_rels", nome + ".rels")
    if p not in z.namelist():
        return {}
    out = {}
    for r in ET.fromstring(z.read(p)).findall("rel:Relationship", NS):
        dest = r.get("Target")
        dest = dest.lstrip("/") if dest.startswith("/") else posixpath.normpath(posixpath.join(cartella, dest))
        out[r.get("Id")] = (dest, r.get("Type", ""))
    return out


def leggi_immagini(contenuto: bytes) -> list:
    """Tutte le immagini dei fogli, con foglio e cella dell'angolo in alto a sinistra."""
    try:
        z = zipfile.ZipFile(io.BytesIO(contenuto))
    except zipfile.BadZipFile as e:
        raise ErroreFile("Il file non si apre come file Excel .xlsx.") from e
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rel_wb = _rels(z, "xl/workbook.xml")
    out = []
    for s in wb.findall("m:sheets/m:sheet", NS):
        parte = rel_wb.get(s.get("{%s}id" % NS["r"]), (None, ""))[0]
        if not parte or parte not in z.namelist():
            continue
        for disegno, tipo in _rels(z, parte).values():
            if not tipo.endswith("/drawing") or disegno not in z.namelist():
                continue
            rel_d = _rels(z, disegno)
            radice = ET.fromstring(z.read(disegno))
            for ancora in list(radice):
                da = ancora.find("xdr:from", NS)
                if da is None:                              # absoluteAnchor: posizione libera, senza cella
                    continue
                riga = int(da.find("xdr:row", NS).text) + 1
                col = int(da.find("xdr:col", NS).text) + 1
                for pic in ancora.iter("{%s}pic" % NS["xdr"]):
                    blip = pic.find(".//a:blip", NS)
                    media = rel_d.get(blip.get(_R_EMBED) if blip is not None else None, (None, ""))[0]
                    if not media or media not in z.namelist():
                        continue
                    sr = pic.find(".//a:srcRect", NS)
                    ritaglio = tuple(int(sr.get(k, 0)) / 100000 for k in ("l", "t", "r", "b")) if sr is not None else (0, 0, 0, 0)
                    out.append(Immagine(s.get("name"), riga, col, z.read(media), media, ritaglio))
    return out


def a_jpg(im: Immagine) -> bytes | None:
    """JPG dell'immagine con il ritaglio di Excel; None se il formato non si legge (es. EMF fuori da Windows)."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(im.dati)) as f:
            f.load()
            img = f
            l, t, r, b = im.ritaglio
            if any(im.ritaglio):
                w, h = img.size
                box = (round(w * l), round(h * t), round(w * (1 - r)), round(h * (1 - b)))
                if box[2] > box[0] and box[3] > box[1]:
                    img = img.crop(box)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                fondo = Image.new("RGB", img.size, (255, 255, 255))
                fondo.paste(img, mask=img.split()[-1])
                img = fondo
            elif img.mode != "RGB":
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=QUALITA_JPG)
            return buf.getvalue()
    except (OSError, ValueError):
        return None


def esporta(contenuto: bytes, nome_file: str) -> tuple[bytes, Esito]:
    est = nome_file.lower().rsplit(".", 1)[-1] if "." in nome_file else ""
    if est == "xls":
        raise ErroreFile("Dai file .xls (Excel 97-2003) le immagini non si possono leggere: aprirlo in Excel, "
                         "salvarlo come .xlsx e ricaricarlo.")
    if est not in ("xlsx", "xlsm"):
        raise ErroreFile("Caricare il file ordine in formato .xlsx o .xlsm.")
    immagini = leggi_immagini(contenuto)
    if not immagini:
        raise ErroreFile("Nel file non ci sono immagini.")
    try:
        wb = load_workbook(io.BytesIO(contenuto), data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ErroreFile(f"Il file non si apre come file Excel ({type(e).__name__}).") from e

    esito = Esito()
    usati: dict = {}                    # nome -> impronta dell'immagine salvata
    senza_codice, rinominate, ripetute, illeggibili = [], [], 0, []
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zout:
        for im in immagini:
            ws = wb[im.foglio]
            codice = testo_cella(ws.cell(im.riga, 4).value) + testo_cella(ws.cell(im.riga, 5).value)
            codice = _VIETATI.sub("_", codice).strip(" .")
            jpg = a_jpg(im)
            if jpg is None:
                illeggibili.append(f"{im.foglio} riga {im.riga} ({posixpath.basename(im.nome_media)})")
                continue
            if not codice:
                codice = _VIETATI.sub("_", f"senza_codice_{im.foglio}_riga{im.riga}")
                senza_codice.append(f"{im.foglio} riga {im.riga}")
            impronta = hashlib.sha1(jpg).hexdigest()
            nome, n = f"{codice}.jpg", 1
            while nome in usati and usati[nome] != impronta:
                n += 1
                nome = f"{codice}_{n}.jpg"
            if nome in usati:                               # stessa immagine con lo stesso nome: una volta sola
                ripetute += 1
                continue
            if n > 1:
                rinominate.append(nome)
            usati[nome] = impronta
            zout.writestr(nome, jpg)
            esito.nomi.append(nome)
    if not esito.nomi:
        raise ErroreFile("Nessuna immagine del file si è potuta convertire in JPG.")
    esito.righe = len(esito.nomi)
    esito.voci = [("Immagini nel file", len(immagini)), ("Foto nello zip", len(esito.nomi)),
                  ("Fogli con immagini", len({i.foglio for i in immagini}))]
    if ripetute:
        esito.voci.append(("Immagini ripetute (salvate una volta)", ripetute))
    if senza_codice:
        esito.avvisi.append(f"{len(senza_codice)} immagini senza Modello/Variante nelle colonne D ed E della loro "
                            "riga, salvate come senza_codice_…: " + ", ".join(senza_codice[:15])
                            + (" …" if len(senza_codice) > 15 else ""))
    if rinominate:
        esito.avvisi.append("Stesso codice con immagini diverse, salvate con _2, _3…: " + ", ".join(rinominate[:15]))
    if illeggibili:
        esito.avvisi.append("Immagini in un formato non convertibile, non esportate: " + ", ".join(illeggibili[:15]))
    return zbuf.getvalue(), esito


def nome_zip(nome_file: str) -> str:
    base = nome_file.rsplit(".", 1)[0] if "." in nome_file else nome_file
    return f"Foto {base}.zip"
