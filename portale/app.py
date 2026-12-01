"""
Portale strumenti
=================
Strumenti web al posto delle macro Excel, divisi per reparto e visibili in base ai gruppi AD.
Ogni strumento si registra con un Blueprint (portale/strumenti/) e una voce in STRUMENTI.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, render_template, session

from portale import accesso
from portale.lavori import Lavori
from portale.permessi import Permessi, Strumento
from portale.registro import Registro

VERSIONE = "0.1.2"

STRUMENTI = [
    Strumento("info_articoli_foto", "Info articoli e foto",
              "Compila le colonne di anagrafica di un elenco di articoli e mette le foto: nella colonna FOTO "
              "o sotto ogni variante.", "info_articoli_foto.pagina"),
]


def _chiave_sessione(cartella: Path) -> bytes:
    f = cartella / "chiave_sessione"
    if not f.exists():
        f.write_bytes(secrets.token_bytes(32))
    return f.read_bytes()


def crea_app(cfg: dict, fonte, riconosci=None, gruppi_di=None) -> Flask:
    """`cfg`: configurazione (config.yaml + shared). `fonte`: letture dal gestionale (FonteGestionale o finta)."""
    base = Path(__file__).resolve().parent.parent
    app = Flask(__name__, template_folder=str(base / "templates"), static_folder=str(base / "static"))
    dati = Path(cfg.get("dati") or base / "data")
    if not dati.is_absolute():
        dati = base / dati
    dati.mkdir(parents=True, exist_ok=True)
    app.secret_key = _chiave_sessione(dati)
    app.permanent_session_lifetime = timedelta(hours=10)
    app.config["MAX_CONTENT_LENGTH"] = int(cfg.get("web", {}).get("max_mb", 50)) * 1024 * 1024

    acc = cfg.get("accesso") or {}
    app.extensions["portale"] = dict(
        permessi=Permessi(dict(amministratori=acc.get("amministratori"), reparti=cfg.get("reparti"),
                               strumenti=cfg.get("strumenti")), STRUMENTI),
        registro=Registro(dati / "portale.sqlite"),
        lavori=Lavori(dati / "lavori"),
        fonte=fonte,
    )
    accesso.installa(app, acc.get("dominio", "SCOUT"), riconosci=riconosci, gruppi_di=gruppi_di)

    @app.context_processor
    def _comuni():
        return dict(utente=session.get("login"), versione=VERSIONE,
                    amministratore=app.extensions["portale"]["permessi"].amministratore(session.get("login")))

    @app.get("/salute")
    def salute():
        from portale.dipendenze import ESITO
        ok = bool(ESITO["ok"])
        return {"ok": ok, "stato": "ok" if ok else "librerie mancanti", "versione": VERSIONE,
                "librerie": {"mancanti": ESITO["mancanti"], "installate_all_avvio": ESITO["installati"],
                             "errore": ESITO["errore"]}}

    @app.get("/")
    def home():
        p = app.extensions["portale"]["permessi"]
        return render_template("home.html", reparti=p.home(session["login"], session.get("gruppi")))

    @app.get("/registro")
    def registro():
        if not app.extensions["portale"]["permessi"].amministratore(session.get("login")):
            abort(403)
        return render_template("registro.html", righe=app.extensions["portale"]["registro"].ultimi(),
                               gruppi=session.get("gruppi"))

    @app.errorhandler(403)
    def _vietato(_e):
        return render_template("messaggio.html", titolo="Strumento non disponibile",
                               testo="Questo strumento non è tra quelli abilitati per il tuo utente."), 403

    @app.errorhandler(404)
    def _manca(_e):
        return render_template("messaggio.html", titolo="Pagina non trovata",
                               testo="La pagina o il file richiesto non c'è più (i file si conservano 4 ore)."), 404

    @app.errorhandler(413)
    def _grande(_e):
        return render_template("messaggio.html", titolo="File troppo grande",
                               testo="Il file supera il limite consentito."), 413

    from portale.strumenti.web_info_articoli_foto import bp as bp_info
    app.register_blueprint(bp_info)
    return app


def puo_usare(id_strumento: str) -> None:
    """Da chiamare all'inizio di ogni pagina di uno strumento: 403 se l'utente non è abilitato."""
    from flask import current_app
    p = current_app.extensions["portale"]["permessi"]
    if not p.puo_usare(session.get("login"), session.get("gruppi"), id_strumento):
        abort(403)
