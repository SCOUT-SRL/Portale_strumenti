"""Pagine di Liste di prelievo per zona: un pulsante -> lettura della vista in background -> zip dei file."""

from __future__ import annotations

import json
import time
from datetime import datetime

from flask import Blueprint, abort, current_app, redirect, render_template, send_file, session, url_for

from portale.app import puo_usare
from portale.carico import GestionaleOccupato
from portale.strumenti import liste_prelievo as lp

ID = "liste_prelievo"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/liste-prelievo")
PAGINA = "strumenti/liste_prelievo.html"


def _portale():
    return current_app.extensions["portale"]


@bp.before_request
def _permesso():
    puo_usare(ID)


@bp.get("/")
def pagina():
    return render_template(PAGINA, fase="avvio")


@bp.post("/avvia")
def avvia():
    p = _portale()
    login = session["login"]
    token = p["lavori"].nuovo(login, ID, "", b"")
    fonte, lavori, registro, app = p["fonte"], p["lavori"], p["registro"], current_app._get_current_object()
    sorveglianza = p["sorveglianza"]

    def lavoro(passo):
        inizio = time.monotonic()
        try:
            passo("Controllo del carico del gestionale")
            righe = fonte.liste_prelievo_split(sorveglianza=sorveglianza, passo=passo)
            quando = datetime.now().strftime("%d/%m/%Y %H:%M")
            passo("Creazione dei file")
            contenuto, esito = lp.crea(righe)
            lavori.salva_risultato(token, contenuto)
            riepilogo = dict(quando=quando, righe=esito.righe_vista, liste=esito.liste, avvisi=esito.avvisi,
                             secondi=round(time.monotonic() - inizio))
            (lavori.cartella / token / "riepilogo.json").write_text(json.dumps(riepilogo), encoding="utf-8")
            registro.scrivi(login, ID, "", "ok", f"{esito.righe_vista} righe, {len(esito.liste)} liste",
                            time.monotonic() - inizio)
        except GestionaleOccupato as e:
            registro.scrivi(login, ID, "", "errore", str(e), time.monotonic() - inizio)
            raise
        except Exception as e:
            registro.scrivi(login, ID, "", "errore", f"{type(e).__name__}: {e}", time.monotonic() - inizio)
            raise RuntimeError("Lettura o elaborazione non riuscita. Riprovare più tardi; se si ripete, "
                               f"avvisare l'IT ({type(e).__name__}).") from e

    p["attivita"].avvia(token, lavoro, pesante=True, logger=app.logger)
    return redirect(url_for(f"{ID}.stato", token=token))


@bp.get("/stato/<token>")
def stato(token):
    p = _portale()
    if not p["lavori"].info(token, session["login"], ID):
        abort(404)
    st = p["attivita"].stato(token)
    riepilogo_file = p["lavori"].cartella / token / "riepilogo.json"
    if p["lavori"].risultato(token) and riepilogo_file.exists():
        rp = json.loads(riepilogo_file.read_text(encoding="utf-8"))
        return render_template(PAGINA, fase="fatto", token=token, rp=rp)
    if st is None:
        return render_template(PAGINA, fase="avvio", errore="L'elaborazione si è interrotta (portale riavviato): "
                                                           "riprovare.")
    if st["fase"] == "errore":
        return render_template(PAGINA, fase="avvio", errore=st["errore"])
    return render_template(PAGINA, fase="attesa", token=token, st=st, trascorsi=int(time.time() - st["inizio"]))


@bp.get("/scarica/<token>")
def scarica(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    risultato = p["lavori"].risultato(token) if info else None
    if not risultato:
        abort(404)
    return send_file(risultato, as_attachment=True, download_name=f"Liste di prelievo {datetime.now():%Y-%m-%d %H%M}.zip",
                     mimetype="application/zip")
