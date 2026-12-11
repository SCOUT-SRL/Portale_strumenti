"""Pagine di Prospetto saldi: carica il FILE DEI SALDI -> lettura della vista in background -> scarica."""

from __future__ import annotations

import io
import json
import time
from datetime import datetime

from flask import Blueprint, abort, current_app, redirect, render_template, request, send_file, session, url_for

from portale.app import puo_usare
from portale.carico import GestionaleOccupato
from portale.file_excel import ErroreFile
from portale.strumenti import prospetto_saldi as ps

ID = "prospetto_saldi"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/prospetto-saldi")
MIME = {"xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _portale():
    return current_app.extensions["portale"]


def _regole() -> ps.Regole:
    return ps.Regole.da_config((_portale()["cfg"].get("strumenti") or {}).get(ID))


def _pagina(**k):
    return render_template("strumenti/prospetto_saldi.html", regole=_regole(), **k)


@bp.before_request
def _permesso():
    puo_usare(ID)


@bp.get("/")
def pagina():
    return _pagina(fase="carica")


@bp.post("/avvia")
def avvia():
    p = _portale()
    f = request.files.get("file")
    if not f or not f.filename:
        return _pagina(fase="carica", errore="Scegliere il FILE DEI SALDI.")
    contenuto, nome_file, login = f.read(), f.filename, session["login"]
    regole = _regole()
    try:
        fs = ps.leggi_file(contenuto, nome_file, regole)      # controllo subito, prima della lettura pesante
    except ErroreFile as e:
        p["registro"].scrivi(login, ID, nome_file, "errore", str(e))
        return _pagina(fase="carica", errore=str(e))
    token = p["lavori"].nuovo(login, ID, nome_file, contenuto)
    fonte, lavori, registro, sorveglianza = p["fonte"], p["lavori"], p["registro"], p["sorveglianza"]
    app = current_app._get_current_object()

    def lavoro(passo):
        inizio = time.monotonic()
        try:
            passo("Controllo del carico del gestionale")
            righe = fonte.prospetto_esistenze(sorveglianza=sorveglianza, passo=passo)
            quando = datetime.now().strftime("%d/%m/%Y %H:%M")
            passo("Aggiornamento del file")
            esito = ps.aggiorna(fs, righe, regole)
            buf = io.BytesIO()
            fs.wb.save(buf)
            (lavori.cartella / token / "modifiche.xlsx").write_bytes(ps.crea_modifiche(esito, quando))
            lavori.salva_risultato(token, buf.getvalue())
            riepilogo = dict(quando=quando, voci=esito.voci, avvisi=esito.avvisi, nome=ps.nome_risultato(nome_file),
                             nome_modifiche=ps.nome_modifiche(nome_file), modifiche=len(esito.modifiche),
                             secondi=round(time.monotonic() - inizio))
            (lavori.cartella / token / "riepilogo.json").write_text(json.dumps(riepilogo), encoding="utf-8")
            registro.scrivi(login, ID, nome_file, "ok", f"{esito.righe} righe nel file", time.monotonic() - inizio)
        except (GestionaleOccupato, ErroreFile) as e:          # messaggio già pensato per l'utente
            registro.scrivi(login, ID, nome_file, "errore", str(e), time.monotonic() - inizio)
            raise RuntimeError(str(e)) from e
        except Exception as e:
            registro.scrivi(login, ID, nome_file, "errore", f"{type(e).__name__}: {e}", time.monotonic() - inizio)
            raise RuntimeError("Lettura o aggiornamento non riuscito. Riprovare più tardi; se si ripete, "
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
        return _pagina(fase="fatto", token=token, file=info["file"], rp=rp)
    if st is None:                                  # portale riavviato durante l'elaborazione
        return _pagina(fase="carica", errore="L'elaborazione si è interrotta (portale riavviato): ricaricare il file.")
    if st["fase"] == "errore":
        return _pagina(fase="carica", errore=st["errore"])
    return _pagina(fase="attesa", token=token, st=st, trascorsi=int(time.time() - st["inizio"]))


@bp.get("/scarica/<token>")
def scarica(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    risultato = p["lavori"].risultato(token) if info else None
    if not risultato:
        abort(404)
    nome = ps.nome_risultato(info["file"])
    mime = MIME.get(nome.rsplit(".", 1)[-1].lower(), XLSX)
    return send_file(risultato, as_attachment=True, download_name=nome, mimetype=mime)


@bp.get("/modifiche/<token>")
def modifiche(token):
    p = _portale()
    info = p["lavori"].info(token, session["login"], ID)
    f = p["lavori"].cartella / token / "modifiche.xlsx" if info else None
    if not f or not f.exists():
        abort(404)
    return send_file(f, as_attachment=True, download_name=ps.nome_modifiche(info["file"]), mimetype=XLSX)
