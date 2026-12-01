"""Pagine di Info articoli e foto: carica il file -> anteprima e scelte -> elabora -> scarica."""

from __future__ import annotations

import time

from flask import Blueprint, current_app, abort, render_template, request, send_file, session

from portale import xls
from portale.app import puo_usare
from portale.strumenti import info_articoli_foto as iaf

ID = "info_articoli_foto"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/info-articoli-foto")


def _portale():
    return current_app.extensions["portale"]


@bp.before_request
def _permesso():
    puo_usare(ID)


@bp.get("/")
def pagina():
    return render_template("strumenti/info_articoli_foto.html", fase="carica")


def _mostra_analisi(token: str, info: dict, foglio: str | None, errore: str | None = None):
    contenuto = _portale()["lavori"].originale(token)
    wb = iaf.apri(contenuto, info["file"])
    a = iaf.analizza(wb, foglio, contenuto)
    return render_template("strumenti/info_articoli_foto.html", fase="anteprima", token=token, file=info["file"],
                           a=a, errore=errore)


@bp.post("/analizza")
def analizza():
    f = request.files.get("file")
    if not f or not f.filename:
        return render_template("strumenti/info_articoli_foto.html", fase="carica", errore="Scegliere un file.")
    contenuto = f.read()
    try:
        iaf.apri(contenuto, f.filename)
    except iaf.ErroreFile as e:
        return render_template("strumenti/info_articoli_foto.html", fase="carica", errore=str(e))
    token = _portale()["lavori"].nuovo(session["login"], ID, f.filename, contenuto)
    return _mostra_analisi(token, dict(file=f.filename), None)


@bp.get("/anteprima/<token>")
def anteprima(token):
    info = _portale()["lavori"].info(token, session["login"], ID)
    if not info:
        abort(404)
    return _mostra_analisi(token, info, request.args.get("foglio"))


@bp.post("/elabora/<token>")
def elabora(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    if not info:
        abort(404)
    foglio = request.form.get("foglio")
    foto_sotto = request.form.get("foto") == "sotto"
    inizio = time.monotonic()
    try:
        risultato, rp = iaf.elabora(p["lavori"].originale(token), info["file"], p["fonte"], foglio, foto_sotto)
    except iaf.ErroreFile as e:
        p["registro"].scrivi(session["login"], ID, info["file"], "errore", str(e), time.monotonic() - inizio)
        return _mostra_analisi(token, info, foglio, errore=str(e))
    except Exception as e:  # noqa: BLE001 - errore imprevisto (database, file): si registra e si mostra
        current_app.logger.exception("elaborazione %s", info["file"])
        p["registro"].scrivi(session["login"], ID, info["file"], "errore", f"{type(e).__name__}: {e}",
                             time.monotonic() - inizio)
        return _mostra_analisi(token, info, foglio, errore=f"Elaborazione non riuscita ({type(e).__name__}). "
                                                           "Riprovare; se si ripete, avvisare l'IT.")
    p["lavori"].salva_risultato(token, risultato)
    p["registro"].scrivi(session["login"], ID, info["file"], "ok",
                         f"{rp.righe} righe, {rp.codici} codici, {rp.foto_inserite} foto",
                         time.monotonic() - inizio)
    return render_template("strumenti/info_articoli_foto.html", fase="fatto", token=token, file=info["file"], rp=rp)


@bp.get("/scarica/<token>")
def scarica(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    risultato = p["lavori"].risultato(token) if info else None
    if not risultato:
        abort(404)
    return send_file(risultato, as_attachment=True, download_name=xls.nome_xlsx(info["file"]),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
