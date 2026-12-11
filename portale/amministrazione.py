"""Pagina /amministrazione (solo amministratori): dalla 0.12.0 niente gruppi, gli strumenti si assegnano agli
utenti. Tre modi di vedere la stessa cosa: la griglia utenti x strumenti, la scheda di un utente (cosa vede, con
"Entra come") e la scheda di uno strumento (sezioni della pagina iniziale e utenti). Più storico ed
esporta/importa. I dati stanno in portale/archivio_permessi.py.

I moduli portano un codice legato alla sessione: una pagina esterna non può cambiare i permessi al posto
dell'amministratore collegato. Un utente nuovo si controlla in AD in sola lettura: un login scritto male non si
salva."""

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


def codice_csrf() -> str:
    """Codice dei moduli di amministrazione (anche "Vedi come" in testata), legato alla sessione."""
    if "csrf_admin" not in session:
        session["csrf_admin"] = secrets.token_urlsafe(24)
    return session["csrf_admin"]


def _controlla_in_ad(utenti: list) -> None:
    """Gli utenti non ancora citati nei permessi devono esistere in AD."""
    noti = set(_p()["permessi"].utenti_noti())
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


def _un_utente(testo: str) -> str:
    try:
        return utenti_validi(testo, _dominio())[0]
    except IndexError:
        raise ErrorePermessi("Scrivere il nome di accesso dell'utente (es. rmosca).") from None


def _dopo(messaggio: str, ancora: str, **args):
    flash(messaggio)
    _p()["ricarica_permessi"]()
    return redirect(url_for(".pagina", **args) + "#" + ancora)


def _errore(e: Exception, ancora: str, **args):
    flash(str(e), "errore")
    return redirect(url_for(".pagina", **args) + "#" + ancora)


# ---------------------------------------------------------------- pagina

@bp.get("/")
def pagina():
    p = _p()
    perm = p["permessi"]
    cfg = _archivio().configurazione()
    nomi_rep = {r["id"]: r["nome"] for r in cfg["reparti"]}
    strumenti = []
    for s in p["strumenti"]:
        r = cfg["strumenti"].get(s.id) or {}
        strumenti.append(dict(id=s.id, nome=s.nome, sezioni=r.get("sezioni") or [], utenti=r.get("utenti") or [],
                              nomi_sezioni=[nomi_rep.get(x, x) for x in r.get("sezioni") or []]))
    griglia = [dict(login=u, ha=set(perm.strumenti_di(u)), amministratore=perm.amministratore(u))
               for u in perm.utenti_assegnati()]
    # colonne della griglia raggruppate per reparto (la prima sezione dello strumento)
    ordine = {r["id"]: i for i, r in enumerate(cfg["reparti"])}
    colonne = sorted(strumenti, key=lambda s: ordine.get((s["sezioni"] or [""])[0], len(ordine)))
    intestazioni = []
    for s in colonne:
        nome = (s["nomi_sezioni"] or ["Senza sezione"])[0]
        if intestazioni and intestazioni[-1][0] == nome:
            intestazioni[-1][1] += 1
        else:
            intestazioni.append([nome, 1])
    return render_template("amministrazione.html", strumenti=strumenti, colonne=colonne, intestazioni=intestazioni,
                           reparti=cfg["reparti"], griglia=griglia,
                           amministratori=sorted(cfg["amministratori"] or []), storia=p["registro"].modifiche(),
                           csrf=codice_csrf(), scheda=_scheda_utente(request.args.get("utente", "").strip(), perm))


def _scheda_utente(testo: str, perm):
    """Strumenti dell'utente (modificabili) e cosa vede nella pagina iniziale."""
    if not testo:
        return None
    try:
        login = _un_utente(testo)
    except ErrorePermessi as e:
        return dict(testo=testo, errore=str(e))
    if login in perm.utenti_noti():
        esiste = True
    else:
        try:
            esiste = _p()["verifica_utente"](login)
        except OSError:
            esiste = None
    return dict(testo=testo, login=login, esiste=esiste, amministratore=perm.amministratore(login),
                ha=set(perm.strumenti_di(login)), sezioni=[nome for nome, _ in perm.home(login)],
                vede=sum(1 for s in _p()["strumenti"] if perm.puo_usare(login, s.id)))


# ---------------------------------------------------------------- griglia e scheda utente

@bp.post("/griglia")
def salva_griglia():
    """Righe della griglia (campo `righe`) con le spunte `p` = "utente|strumento"; più l'eventuale utente nuovo
    con le sue spunte `nuovo`. Un utente senza spunte esce dalla griglia."""
    try:
        righe = utenti_validi(request.form.getlist("righe"), _dominio())
        assegnazioni = {u: [] for u in righe}
        for v in request.form.getlist("p"):
            u, _, sid = v.partition("|")
            if u in assegnazioni:
                assegnazioni[u].append(sid)
        testo_nuovo = request.form.get("nuovo_utente", "").strip()
        if testo_nuovo:
            nuovo = _un_utente(testo_nuovo)
            ids = request.form.getlist("nuovo")
            if not ids:
                raise ErrorePermessi(f"Spuntare almeno uno strumento per {nuovo}.")
            _controlla_in_ad([nuovo])
            assegnazioni[nuovo] = sorted(set(assegnazioni.get(nuovo, [])) | set(ids))
        cambiati = _archivio().salva_utenti(assegnazioni, session["login"])
    except ErrorePermessi as e:
        return _errore(e, "griglia")
    return _dopo(("Salvato: " + ", ".join(cambiati) + ".") if cambiati else "Nessuna modifica.", "griglia")


@bp.post("/utente")
def salva_utente():
    try:
        login = _un_utente(request.form.get("utente", ""))
        _controlla_in_ad([login])
        cambiati = _archivio().salva_utenti({login: request.form.getlist("strumenti")}, session["login"])
    except ErrorePermessi as e:
        return _errore(e, "utente", utente=request.form.get("utente", ""))
    return _dopo("Strumenti salvati." if cambiati else "Nessuna modifica.", "utente", utente=login)


# ---------------------------------------------------------------- strumenti

@bp.post("/strumento/<id_strumento>")
def salva_strumento(id_strumento):
    if id_strumento not in {s.id for s in _p()["strumenti"]}:
        abort(404)
    try:
        utenti = utenti_validi(request.form.get("utenti", ""), _dominio())
        _controlla_in_ad(utenti)
        cambi = _archivio().salva_strumento(id_strumento, request.form.getlist("sezioni"), utenti, session["login"])
    except ErrorePermessi as e:
        return _errore(e, f"s-{id_strumento}")
    return _dopo(("Salvato: " + ", ".join(cambi) + ".") if cambi else "Nessuna modifica.", f"s-{id_strumento}")


# ---------------------------------------------------------------- vedi come un altro utente

@bp.post("/vedi-come")
def vedi_come():
    """Da qui in poi pagina iniziale e strumenti seguono i permessi dell'utente scelto (solo lettura dei
    permessi: registro d'uso e lavori restano dell'amministratore). Utente fuori dai permessi: deve esistere in AD."""
    try:
        login = _un_utente(request.form.get("utente", ""))
    except ErrorePermessi as e:
        return _errore(e, "utente")
    if login == session.get("login"):
        session.pop("vedi_come", None)
        return redirect(url_for("home"))
    if login not in _p()["permessi"].utenti_noti():
        try:
            esiste = _p()["verifica_utente"](login)
        except OSError as e:
            return _errore(ErrorePermessi(f"Non riesco a controllare in AD che {login} esista ({e})."), "utente")
        if not esiste:
            return _errore(ErrorePermessi(f"{login} non esiste nel dominio."), "utente")
    session["vedi_come"] = login
    return redirect(url_for("home"))


@bp.post("/vedi-come/fine")
def fine_vedi_come():
    session.pop("vedi_come", None)
    dove = request.form.get("torna", "")
    return redirect(dove if dove.startswith("/") and not dove.startswith("//") else url_for("home"))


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
    return _dopo(f"Permessi importati: {conti['utenti']} utenti, {conti['strumenti']} strumenti.", "copia")
