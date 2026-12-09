"""Pagine di Controllo capienza espositiva: carica le capienze -> lettura delle esistenze in background -> scarica."""

from __future__ import annotations

import json
import time
from datetime import datetime

from flask import Blueprint, abort, current_app, redirect, render_template, request, send_file, session, url_for

from portale.app import puo_usare
from portale.carico import GestionaleOccupato
from portale.file_excel import ErroreFile
from portale.strumenti import controllo_capienza as cc

ID = "controllo_capienza"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/controllo-capienza")


def _portale():
    return current_app.extensions["portale"]


@bp.before_request
def _permesso():
    puo_usare(ID)


@bp.get("/")
def pagina():
    return render_template("strumenti/controllo_capienza.html", fase="carica")


@bp.post("/avvia")
def avvia():
    p = _portale()
    f = request.files.get("file")
    if not f or not f.filename:
        return render_template("strumenti/controllo_capienza.html", fase="carica",
                               errore="Scegliere il file delle capienze.")
    contenuto = f.read()
    try:
        capienze = cc.leggi_capienze(contenuto, f.filename)
    except ErroreFile as e:
        p["registro"].scrivi(session["login"], ID, f.filename, "errore", str(e))
        return render_template("strumenti/controllo_capienza.html", fase="carica", errore=str(e))
    login, nome_file = session["login"], f.filename
    token = p["lavori"].nuovo(login, ID, nome_file, contenuto)
    cfg = p["cfg"]
    ids_esclusi = list(cfg.get("negozi_servizio_da_escludere") or []) + list(cfg.get("negozi_altro_da_escludere") or [])
    fonte, lavori, registro, app = p["fonte"], p["lavori"], p["registro"], current_app._get_current_object()
    sorveglianza = p["sorveglianza"]

    def lavoro(passo):
        inizio = time.monotonic()
        try:
            passo("Controllo del carico del gestionale")
            righe = fonte.esistenze_capienza(sorveglianza=sorveglianza, passo=passo)
            quando = datetime.now().strftime("%d/%m/%Y %H:%M")
            passo("Calcolo dei prospetti")
            esclusi = fonte.nomi_negozi(ids_esclusi)
            prospetti = cc.calcola(righe, capienze, esclusi)
            passo("Scrittura del file Excel")
            lavori.salva_risultato(token, cc.crea_excel(prospetti, capienze, quando))
            riepilogo = dict(quando=quando, righe=prospetti.righe_vista, negozi=prospetti.negozi,
                             capienze=capienze.righe, esclusi=prospetti.esclusi, avvisi=prospetti.avvisi,
                             secondi=round(time.monotonic() - inizio))
            (lavori.cartella / token / "riepilogo.json").write_text(json.dumps(riepilogo), encoding="utf-8")
            registro.scrivi(login, ID, nome_file, "ok",
                            f"{prospetti.righe_vista} righe, {prospetti.negozi} negozi", time.monotonic() - inizio)
        except GestionaleOccupato as e:                 # messaggio già pensato per l'utente
            registro.scrivi(login, ID, nome_file, "errore", str(e), time.monotonic() - inizio)
            raise
        except Exception as e:
            registro.scrivi(login, ID, nome_file, "errore", f"{type(e).__name__}: {e}", time.monotonic() - inizio)
            raise RuntimeError("Lettura o elaborazione non riuscita. Riprovare più tardi; se si ripete, "
                               f"avvisare l'IT ({type(e).__name__}).") from e

    p["attivita"].avvia(token, lavoro, pesante=True, logger=app.logger)
    return redirect(url_for(f"{ID}.stato", token=token))


@bp.get("/stato/<token>")
def stato(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    if not info:
        abort(404)
    st = p["attivita"].stato(token)
    riepilogo_file = p["lavori"].cartella / token / "riepilogo.json"
    if p["lavori"].risultato(token) and riepilogo_file.exists():
        rp = json.loads(riepilogo_file.read_text(encoding="utf-8"))
        return render_template("strumenti/controllo_capienza.html", fase="fatto", token=token, file=info["file"], rp=rp)
    if st is None:                                  # portale riavviato durante l'elaborazione
        return render_template("strumenti/controllo_capienza.html", fase="carica",
                               errore="L'elaborazione si è interrotta (portale riavviato): ricaricare il file.")
    if st["fase"] == "errore":
        return render_template("strumenti/controllo_capienza.html", fase="carica", errore=st["errore"])
    trascorsi = int(time.time() - st["inizio"])
    return render_template("strumenti/controllo_capienza.html", fase="attesa", token=token, st=st, trascorsi=trascorsi)


@bp.get("/scarica/<token>")
def scarica(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    risultato = p["lavori"].risultato(token) if info else None
    if not risultato:
        abort(404)
    nome = f"Controllo capienza espositiva {datetime.now():%Y-%m-%d}.xlsx"
    return send_file(risultato, as_attachment=True, download_name=nome,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
