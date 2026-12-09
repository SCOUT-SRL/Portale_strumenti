"""Pagine di Etichette ubicazioni: modulo -> anteprima con il conteggio -> scarica il CSV."""

from __future__ import annotations

from flask import Blueprint, Response, current_app, render_template, request, session

from portale.app import puo_usare
from portale.strumenti import etichette_ubicazioni as eu

ID = "etichette_ubicazioni"
bp = Blueprint(ID, __name__, url_prefix="/strumenti/etichette-ubicazioni")
PAGINA = "strumenti/etichette_ubicazioni.html"
CAMPI = ("corsia", "da_pallet", "da_semipallet", "da_piano", "a_pallet", "a_semipallet", "a_piano")
PREDEFINITI = dict(corsia="", da_pallet="", da_semipallet="A", da_piano="1", a_pallet="", a_semipallet="B",
                   a_piano="5")                                   # come i valori proposti dalla macro


@bp.before_request
def _permesso():
    puo_usare(ID)


def _valori(sorgente) -> dict:
    return {k: (sorgente.get(k) or "").strip() for k in CAMPI}


@bp.get("/")
def pagina():
    return render_template(PAGINA, v=PREDEFINITI)


@bp.post("/")
def anteprima():
    v = _valori(request.form)
    try:
        r = eu.leggi(v)
    except eu.ErroreValori as e:
        return render_template(PAGINA, v=v, errore=str(e))
    righe = eu.ubicazioni(r)
    v["corsia"] = r.corsia
    return render_template(PAGINA, v=v, righe=righe, nome=eu.nome_file(r))


@bp.get("/scarica")
def scarica():
    v = _valori(request.args)
    try:
        r = eu.leggi(v)
    except eu.ErroreValori as e:
        return render_template(PAGINA, v=v, errore=str(e)), 400
    righe = eu.ubicazioni(r)
    nome = eu.nome_file(r)
    current_app.extensions["portale"]["registro"].scrivi(
        session["login"], ID, nome, "ok", f"{len(righe)} etichette, da {righe[0]} a {righe[-1]}")
    return Response(eu.csv(righe), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})
