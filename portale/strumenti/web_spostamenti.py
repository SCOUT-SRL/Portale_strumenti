"""Pagina di Spostamenti tra negozi: fase 1 (report + fasce -> prospetto) e fase 2 (prospetto compilato -> riepiloghi)."""

from __future__ import annotations

import io
import time
from pathlib import Path

from flask import Blueprint, abort, current_app, render_template, request, send_file, session

from portale.app import puo_usare
from portale.file_excel import ErroreFile
from portale.strumenti import spostamenti as sp
from portale.strumenti.fasce_negozi import NOME as NOME_FASCE
from portale.strumenti.fasce_negozi import FasceNegozi

PREDEFINITO = Path(__file__).resolve().parents[2] / "risorse" / NOME_FASCE

ID = "spostamenti"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/spostamenti")
PAGINA = "strumenti/spostamenti.html"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FASI = {1: ("prospetto", sp.nome_prospetto), 2: ("riepiloghi", sp.nome_riepiloghi)}


@bp.before_request
def _permesso():
    puo_usare(ID)


def _fasce() -> FasceNegozi:
    p = current_app.extensions["portale"]
    if "fasce_negozi" not in p:
        p["fasce_negozi"] = FasceNegozi(p["lavori"].cartella.parent, PREDEFINITO)
    return p["fasce_negozi"]


def _pagina(**k):
    return render_template(PAGINA, fasce=_fasce().attuale()[1], **k)


@bp.get("/")
def pagina():
    return _pagina()


@bp.get("/fasce")
def scarica_fasce():
    contenuto, _info = _fasce().attuale()
    return send_file(io.BytesIO(contenuto), as_attachment=True, download_name=NOME_FASCE, mimetype=XLSX)


def _esegui(fase: int, nome_file: str, contenuto: bytes, lavoro, avvisi=()):
    p = current_app.extensions["portale"]
    inizio = time.monotonic()
    try:
        risultato, esito = lavoro()
    except ErroreFile as e:
        p["registro"].scrivi(session["login"], ID, nome_file, "errore", f"fase {fase}: {e}")
        return _pagina(**{f"errore{fase}": str(e)})
    except Exception as e:  # noqa: BLE001 - file inatteso: si registra e si mostra
        current_app.logger.exception("%s fase %s %s", ID, fase, nome_file)
        p["registro"].scrivi(session["login"], ID, nome_file, "errore", f"fase {fase}: {type(e).__name__}: {e}")
        return _pagina(**{f"errore{fase}": f"Il file non si è potuto elaborare ({type(e).__name__}). "
                                           "È il file giusto?"})
    esito.avvisi[:0] = list(avvisi)
    token = p["lavori"].nuovo(session["login"], f"{ID}_{fase}", nome_file, contenuto)
    p["lavori"].salva_risultato(token, risultato)
    p["registro"].scrivi(session["login"], ID, nome_file, "ok", f"fase {fase}: {esito.righe} righe",
                         time.monotonic() - inizio)
    return _pagina(fatto=fase, token=token, file=nome_file, esito=esito, nome=FASI[fase][1](nome_file))


@bp.post("/prepara")
def prepara():
    f, nuove = request.files.get("file"), request.files.get("fasce")
    if not f or not f.filename:
        return _pagina(errore1="Scegliere il report Soldout.")
    contenuto = f.read()
    avvisi = []
    if nuove and nuove.filename:                       # file nuovo: diventa quello in uso per tutti
        try:
            info = _fasce().salva(nuove.read(), nuove.filename, session["login"])
        except ErroreFile as e:
            return _pagina(errore1=f"File FasceNegozi non valido: {e} Nessuna modifica al file in uso.")
        current_app.extensions["portale"]["registro"].scrivi(session["login"], ID, nuove.filename, "ok",
                                                             f"nuovo FasceNegozi in uso ({info['negozi']} negozi)")
        avvisi.append(f"Da ora il file delle fasce in uso per tutti è {nuove.filename} ({info['negozi']} negozi).")
    c_fasce, info = _fasce().attuale()
    return _esegui(1, f.filename, contenuto, lambda: sp.prepara(contenuto, f.filename, c_fasce, NOME_FASCE), avvisi)


@bp.post("/genera")
def genera():
    f = request.files.get("file")
    if not f or not f.filename:
        return _pagina(errore2="Scegliere il prospetto compilato.")
    contenuto = f.read()
    return _esegui(2, f.filename, contenuto, lambda: sp.genera(contenuto, f.filename))


@bp.get("/scarica/<int:fase>/<token>")
def scarica(fase, token):
    if fase not in FASI:
        abort(404)
    p = current_app.extensions["portale"]
    info = p["lavori"].info(token, session["login"], f"{ID}_{fase}")
    risultato = p["lavori"].risultato(token) if info else None
    if not risultato:
        abort(404)
    return send_file(risultato, as_attachment=True, download_name=FASI[fase][1](info["file"]), mimetype=XLSX)
