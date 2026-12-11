"""Pagina /amministrazione: gruppi del portale, gruppi dei reparti, permessi degli strumenti, prova utente,
esporta/importa (solo amministratori). I dati stanno in portale/archivio_permessi.py.

I moduli portano un codice legato alla sessione: una pagina esterna non può cambiare i permessi al posto
dell'amministratore collegato. Un utente nuovo (membro di un gruppo o abilitato a uno strumento) si controlla
in AD in sola lettura: un login scritto male non si salva."""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request, session,
                   url_for)

from portale.archivio_permessi import ErrorePermessi, utenti_validi

bp = Blueprint("amministrazione", __name__, url_prefix="/amministrazione")


def _p():
    return current_app.extensions["portale"]


def _archivio():
    return _p()["archivio_permessi"]


def _dominio() -> str:
    return (_p()["cfg"].get("accesso") or {}).get("dominio", "SCOUT")


@bp.before_request
def _solo_amministratori():
    if not _p()["permessi"].amministratore(session.get("login")):
        abort(403)
    if request.method == "POST":
        atteso = session.get("csrf_admin", "")
        if not atteso or not hmac.compare_digest(atteso, request.form.get("csrf", "")):
            abort(400)


def _codice() -> str:
    if "csrf_admin" not in session:
        session["csrf_admin"] = secrets.token_urlsafe(24)
    return session["csrf_admin"]


def _utenti_controllati(testo: str, gia: list) -> list[str]:
    """Utenti scritti dall'amministratore; quelli nuovi (non in `gia`) devono esistere in AD."""
    utenti = utenti_validi(testo, _dominio())
    noti = {u.lower() for u in gia or []}
    verifica = _p()["verifica_utente"]
    mancanti = []
    for u in utenti:
        if u in noti:
            continue
        try:
            if not verifica(u):
                mancanti.append(u)
        except OSError as e:
            raise ErrorePermessi(f"Non riesco a controllare in AD che {u} esista ({e}): riprovare più tardi.") from e
    if mancanti:
        raise ErrorePermessi("Utente inesistente nel dominio: " + ", ".join(mancanti) + ". Niente salvato.")
    return utenti


def _dopo(messaggio: str, ancora: str):
    flash(messaggio)
    _p()["ricarica_permessi"]()
    return redirect(url_for(".pagina") + "#" + ancora)


def _errore(e: Exception, ancora: str):
    flash(str(e), "errore")
    return redirect(url_for(".pagina") + "#" + ancora)


# ---------------------------------------------------------------- pagina

@bp.get("/")
def pagina():
    p = _p()
    cfg = _archivio().configurazione()
    perm = p["permessi"]
    nomi_rep = {r["id"]: r["nome"] for r in cfg["reparti"]}
    gruppi = []
    for nome, g in sorted(cfg["gruppi"].items(), key=lambda x: x[0].lower()):
        gruppi.append(dict(nome=nome, descrizione=g.get("descrizione", ""), membri=g.get("membri") or [],
                           usato=_archivio().dove_usato(nome)))
    strumenti = []
    for s in p["strumenti"]:
        r = cfg["strumenti"].get(s.id) or {}
        strumenti.append(dict(id=s.id, nome=s.nome, reparti=r.get("reparti") or [], sezioni=r.get("sezioni") or [],
                              gruppi=r.get("gruppi") or [], utenti=r.get("utenti") or [],
                              nomi_sezioni=[nomi_rep.get(x, x) for x in r.get("sezioni") or []]))
    return render_template("amministrazione.html", gruppi=gruppi, reparti=cfg["reparti"], strumenti=strumenti,
                           amministratori=sorted(cfg["amministratori"] or []), storia=p["registro"].modifiche(),
                           csrf=_codice(), prova=_prova_utente(request.args.get("prova", "").strip(), perm))


def _prova_utente(testo: str, perm):
    """Gruppi del portale dell'utente e strumenti che vede, col motivo. Sola lettura."""
    if not testo:
        return None
    try:
        login = utenti_validi(testo, _dominio())[0]
    except (ErrorePermessi, IndexError) as e:
        return dict(testo=testo, errore=str(e) or "Utente non valido.")
    try:
        esiste = _p()["verifica_utente"](login)
    except OSError:
        esiste = None
    strumenti = [dict(nome=s.nome, motivi=perm.motivi(login, s.id)) for s in _p()["strumenti"]]
    return dict(testo=testo, login=login, esiste=esiste, gruppi=perm.gruppi_di(login), strumenti=strumenti,
                sezioni=[nome for nome, _ in perm.home(login)], vede=sum(1 for s in strumenti if s["motivi"]))


# ---------------------------------------------------------------- gruppi

@bp.post("/gruppi/nuovo")
def nuovo_gruppo():
    try:
        membri = _utenti_controllati(request.form.get("membri", ""), [])
        nome = _archivio().crea_gruppo(request.form.get("nome", ""), request.form.get("descrizione", ""), membri,
                                       session["login"])
    except ErrorePermessi as e:
        return _errore(e, "gruppi")
    return _dopo(f"Gruppo {nome} creato.", "gruppi")


@bp.post("/gruppi/salva")
def salva_gruppo():
    nome = request.form.get("nome", "")
    gia = (_archivio().configurazione()["gruppi"].get(nome) or {}).get("membri") or []
    try:
        membri = _utenti_controllati(request.form.get("membri", ""), gia)
        cambi = _archivio().salva_gruppo(nome, request.form.get("nuovo_nome", nome), request.form.get("descrizione", ""),
                                         membri, session["login"])
    except ErrorePermessi as e:
        return _errore(e, "gruppi")
    return _dopo(("Gruppo salvato: " + ", ".join(cambi) + ".") if cambi else "Nessuna modifica.", "gruppi")


@bp.post("/gruppi/elimina")
def elimina_gruppo():
    nome = request.form.get("nome", "")
    try:
        usato = _archivio().elimina_gruppo(nome, session["login"], conferma=request.form.get("conferma") == "1")
    except ErrorePermessi as e:
        return _errore(e, "gruppi")
    return _dopo(f"Gruppo {nome} eliminato" + (f" (tolto anche da: {'; '.join(usato)})." if usato else "."), "gruppi")


# ---------------------------------------------------------------- reparti e strumenti

@bp.post("/reparto/<id_reparto>")
def salva_reparto(id_reparto):
    try:
        cambiato = _archivio().salva_reparto(id_reparto, request.form.getlist("gruppi"), session["login"])
    except ErrorePermessi as e:
        return _errore(e, f"r-{id_reparto}")
    return _dopo("Gruppi del reparto salvati." if cambiato else "Nessuna modifica.", f"r-{id_reparto}")


@bp.post("/strumento/<id_strumento>")
def salva_strumento(id_strumento):
    if id_strumento not in {s.id for s in _p()["strumenti"]}:
        abort(404)
    gia = (_archivio().configurazione()["strumenti"].get(id_strumento) or {}).get("utenti") or []
    try:
        valori = dict(reparti=request.form.getlist("reparti"), sezioni=request.form.getlist("sezioni"),
                      gruppi=request.form.getlist("gruppi"),
                      utenti=_utenti_controllati(request.form.get("utenti", ""), gia))
        cambi = _archivio().salva_strumento(id_strumento, valori, session["login"])
    except ErrorePermessi as e:
        return _errore(e, f"s-{id_strumento}")
    return _dopo(("Salvato: " + ", ".join(cambi) + ".") if cambi else "Nessuna modifica.", f"s-{id_strumento}")


# ---------------------------------------------------------------- copia di sicurezza

@bp.get("/esporta")
def esporta():
    dati = _archivio().esporta(session["login"])
    nome = f"permessi_portale_{datetime.now():%Y-%m-%d_%H%M}.json"
    return Response(dati, mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@bp.post("/importa")
def importa():
    f = request.files.get("file")
    if f is None or not f.filename:
        return _errore(ErrorePermessi("Scegliere il file esportato."), "copia")
    try:
        conti = _archivio().importa(f.read(), session["login"])
    except ErrorePermessi as e:
        return _errore(e, "copia")
    return _dopo(f"Permessi importati: {conti['gruppi']} gruppi, {conti['strumenti']} strumenti.", "copia")
