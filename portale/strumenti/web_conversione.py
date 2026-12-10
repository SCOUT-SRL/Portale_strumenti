"""Pagine per gli strumenti "carica un file, scarica il file sistemato" (elaborazione immediata, senza scelte)."""

from __future__ import annotations

import time

from flask import Blueprint, abort, current_app, render_template, request, send_file, session

from portale.app import puo_usare
from portale.file_excel import ErroreFile


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def crea_blueprint(id_strumento: str, prefisso: str, titolo: str, spiegazione: list, accetta: str,
                   elabora, nome_risultato, mimetype: str = XLSX, bottone: str = "Sistema il file",
                   scarica_testo: str = "Scarica il file sistemato") -> Blueprint:
    """`elabora(contenuto, nome_file) -> (bytes, esito)` con esito.righe e esito.avvisi; per il riepilogo
    esito.voci [(etichetta, valore)] oppure esito.colonne (intestazioni del risultato)."""
    bp = Blueprint(id_strumento, __name__, url_prefix=prefisso)
    contesto = dict(titolo=titolo, spiegazione=spiegazione, accetta=accetta, id_strumento=id_strumento,
                    bottone=bottone, scarica_testo=scarica_testo)

    @bp.before_request
    def _permesso():
        puo_usare(id_strumento)

    @bp.get("/")
    def pagina():
        return render_template("strumenti/conversione.html", fase="carica", **contesto)

    @bp.post("/elabora")
    def elabora_file():
        p = current_app.extensions["portale"]
        f = request.files.get("file")
        if not f or not f.filename:
            return render_template("strumenti/conversione.html", fase="carica", errore="Scegliere un file.", **contesto)
        contenuto, inizio = f.read(), time.monotonic()
        try:
            risultato, esito = elabora(contenuto, f.filename)
        except ErroreFile as e:
            p["registro"].scrivi(session["login"], id_strumento, f.filename, "errore", str(e))
            return render_template("strumenti/conversione.html", fase="carica", errore=str(e), **contesto)
        except Exception as e:  # noqa: BLE001 - file inatteso: si registra e si mostra
            current_app.logger.exception("%s %s", id_strumento, f.filename)
            p["registro"].scrivi(session["login"], id_strumento, f.filename, "errore", f"{type(e).__name__}: {e}")
            return render_template("strumenti/conversione.html", fase="carica", **contesto,
                                   errore=f"Il file non si è potuto sistemare ({type(e).__name__}). È il file giusto?")
        token = p["lavori"].nuovo(session["login"], id_strumento, f.filename, contenuto)
        p["lavori"].salva_risultato(token, risultato)
        p["registro"].scrivi(session["login"], id_strumento, f.filename, "ok",
                             f"{esito.righe} {getattr(esito, 'unita', None) or ('foto' if getattr(esito, 'voci', None) else 'righe')}",
                             time.monotonic() - inizio)
        return render_template("strumenti/conversione.html", fase="fatto", token=token, file=f.filename,
                               esito=esito, **contesto)

    @bp.get("/scarica/<token>")
    def scarica(token):
        p = current_app.extensions["portale"]
        info = p["lavori"].info(token, session["login"], id_strumento)
        risultato = p["lavori"].risultato(token) if info else None
        if not risultato:
            abort(404)
        return send_file(risultato, as_attachment=True, download_name=nome_risultato(info["file"]),
                         mimetype=mimetype)

    return bp
