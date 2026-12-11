"""
Accesso con l'utente Windows
============================
Il browser manda da solo l'utente di dominio (Negotiate: Kerberos dai PC del dominio, NTLM in ripiego)
ai siti della zona Intranet locale. Sul server il portale gira con l'utente di sistema (LocalSystem):
Kerberos cifra il ticket con la chiave del computer. Stesso schema provato per Liste residue (11/2026).

Dall'11/12/2026 i permessi sono del portale (dalla 0.12.0 assegnati ai singoli utenti), non dai gruppi AD:
all'accesso non si legge più niente da AD. NetUserGetGroups resta solo per controllare che un login scritto dall'amministratore esista.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import threading

from flask import Response, request, session

_CONTESTI: dict = {}
_LOCK = threading.Lock()


def login_da_principal(principal: str, dominio: str) -> str | None:
    """'SCOUT\\arossetto' o 'arossetto@SCOUT.LOC' -> 'arossetto'; None se di un altro dominio."""
    dom, _, login = (principal or "").rpartition("\\")
    if "@" in login and not dom:
        login, _, dom = login.partition("@")
        dom = dom.split(".")[0]
    if not login or (dominio and dom.upper() != dominio.upper()):
        return None
    return login.lower()


# ---------------------------------------------------------------- gruppi AD (API di Windows, nessun pacchetto)

class _DCInfo(ctypes.Structure):
    _fields_ = [("DomainControllerName", wt.LPWSTR), ("DomainControllerAddress", wt.LPWSTR),
                ("DomainControllerAddressType", wt.ULONG), ("DomainGuid", ctypes.c_byte * 16),
                ("DomainName", wt.LPWSTR), ("DnsForestName", wt.LPWSTR), ("Flags", wt.ULONG),
                ("DcSiteName", wt.LPWSTR), ("ClientSiteName", wt.LPWSTR)]


def gruppi_ad(login: str, dominio: str) -> list:
    """Gruppi globali dell'utente (membro diretto), letti dal controller di dominio."""
    netapi = ctypes.WinDLL("netapi32")
    info = ctypes.POINTER(_DCInfo)()
    r = netapi.DsGetDcNameW(None, dominio, None, None, 0, ctypes.byref(info))
    if r:
        raise OSError(f"DsGetDcName: errore {r}")
    dc = info.contents.DomainControllerName
    netapi.NetApiBufferFree(info)
    buf, letti, totali = ctypes.c_void_p(), wt.DWORD(), wt.DWORD()
    r = netapi.NetUserGetGroups(dc, login, 0, ctypes.byref(buf), wt.DWORD(0xFFFFFFFF),
                                ctypes.byref(letti), ctypes.byref(totali))
    if r:
        raise OSError(f"NetUserGetGroups({login}): errore {r}")
    try:
        arr = ctypes.cast(buf, ctypes.POINTER(wt.LPWSTR))
        return [arr[i] for i in range(letti.value)]
    finally:
        netapi.NetApiBufferFree(buf)


# ---------------------------------------------------------------- giro Negotiate

def _pagina(titolo: str, testo: str, stato: int, negotiate: bool = False) -> Response:
    html = ("<!doctype html><meta charset='utf-8'><title>Portale strumenti</title>"
            "<body style='font-family:Segoe UI,sans-serif;max-width:640px;margin:40px auto;padding:0 16px'>"
            f"<h1>{titolo}</h1>{testo}</body>")
    r = Response(html, stato, mimetype="text/html")
    if negotiate:
        r.headers.add("WWW-Authenticate", "Negotiate")
        r.headers.add("WWW-Authenticate", "NTLM")
    return r


def _chiedi(motivo: str = "") -> Response:
    return _pagina("Utente non riconosciuto",
                   "<p>Il browser non ha mandato l'utente Windows.</p><p>Se compare una finestra che chiede "
                   "utente e password, il sito non è nella zona Intranet del browser: avvisare l'IT.</p>"
                   + (f"<p><small>{motivo}</small></p>" if motivo else ""), 401, negotiate=True)


def negotiate():
    """Un passo del giro Negotiate/NTLM: (principal, None) a giro finito, altrimenti (None, risposta 401)."""
    import spnego

    schema, _, token = request.headers.get("Authorization", "").partition(" ")
    if schema.lower() not in ("negotiate", "ntlm") or not token:
        return None, _chiedi()
    chiave = (request.environ.get("REMOTE_ADDR"), request.environ.get("REMOTE_PORT"))
    with _LOCK:
        ctx = _CONTESTI.pop(chiave, None)
    if ctx is None:
        ctx = spnego.server(protocol="ntlm" if schema.lower() == "ntlm" else "negotiate")
    try:
        risposta = ctx.step(base64.b64decode(token))
    except Exception as e:  # noqa: BLE001 - il browser riprova da capo
        return None, _chiedi(f"{type(e).__name__}: {e}")
    if not ctx.complete:
        with _LOCK:
            if len(_CONTESTI) > 500:
                _CONTESTI.clear()
            _CONTESTI[chiave] = ctx
        r = Response("", 401)
        r.headers["WWW-Authenticate"] = f"{schema} {base64.b64encode(risposta).decode()}"
        return None, r
    return ctx.client_principal, None


ERRORE_UTENTE_INESISTENTE = 2221           # NERR_UserNotFound


def utente_esiste(login: str, dominio: str) -> bool:
    """L'utente c'è nel dominio? (sola lettura). OSError se il controller di dominio non risponde."""
    try:
        gruppi_ad(login, dominio)
        return True
    except OSError as e:
        if f"errore {ERRORE_UTENTE_INESISTENTE}" in str(e):
            return False
        raise


def installa(app, dominio: str, riconosci=None, verifica_utente=None):
    """Controllo davanti a tutte le pagine tranne /salute e /static. I permessi non dipendono da AD
    (gruppi del portale, 11/12/2026): AD serve solo a riconoscere l'utente e a controllare che un login
    inserito dall'amministratore esista. `riconosci(request) -> principal` e `verifica_utente(login) -> bool`
    sostituiscono, nei test e nella prova sul PC di sviluppo, il giro Negotiate e la lettura da AD."""
    app.extensions.setdefault("portale", {})["verifica_utente"] = \
        verifica_utente or (lambda login: utente_esiste(login, dominio))

    @app.before_request
    def _controlla():
        if request.path == "/salute" or request.path.startswith("/static/"):
            return None
        if session.get("login"):
            return None
        if riconosci is not None:
            principal = riconosci(request)
            if principal is None:
                return _chiedi()
        else:
            principal, risposta = negotiate()
            if risposta is not None:
                return risposta
        login = login_da_principal(principal, dominio)
        if login is None:
            return _pagina("Accesso non abilitato", f"<p>L'utente <b>{principal}</b> non è del dominio "
                           f"{dominio}.</p>", 403)
        session.permanent = True
        session["login"] = login
        return None
