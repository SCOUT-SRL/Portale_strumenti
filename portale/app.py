"""
Portale strumenti
=================
Strumenti web al posto delle macro Excel, divisi per reparto e visibili a chi li ha assegnati (pagina Permessi).
Ogni strumento si registra con un Blueprint (portale/strumenti/) e una voce in STRUMENTI.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, render_template, session

from portale import accesso
from portale.attivita import Attivita
from portale.lavori import Lavori
from portale.permessi import Permessi, Strumento
from portale.archivio_permessi import ArchivioPermessi
from portale.registro import Registro

VERSIONE = "0.12.1"

STRUMENTI = [
    Strumento("info_articoli_foto", "Info articoli e foto",
              "Compila le colonne di anagrafica di un elenco di articoli e mette le foto: nella colonna FOTO "
              "o sotto ogni variante.", "info_articoli_foto.pagina"),
    Strumento("controllo_capienza", "Controllo capienza espositiva",
              "Confronta le esistenze dei negozi con la capienza espositiva per categoria, con i prospetti per "
              "Brand Super, stagione e Sub-dued.", "controllo_capienza.pagina"),
    Strumento("export_paypal", "Sistemazione export PayPal",
              "Divide in colonne l'export CSV di PayPal e tiene solo le colonne usate.", "export_paypal.pagina"),
    Strumento("vendite_ecommerce", "Sistemazione vendite e-commerce",
              "Raddrizza l'export delle vendite e-commerce (prima riga di dati sfasata).", "vendite_ecommerce.pagina"),
    Strumento("riepilogo_ordine", "Riepilogo ordine fornitore",
              "Aggiunge al file ordine il foglio Riepilogo: le righe di ogni fascia per ogni negozio, con sconto e "
              "prezzo netto.", "riepilogo_ordine.pagina"),
    Strumento("atecodtag", "File .atecodtag per negozio",
              "Dal Riepilogo della redistribuzione crea i file .atecodtag da importare in Atelier, uno per negozio.",
              "atecodtag.pagina"),
    Strumento("esporta_foto", "Esporta foto da ordine",
              "Salva le foto del file ordine come JPG con il nome Modello+Variante (colonne D ed E), in uno zip.",
              "esporta_foto.pagina"),
    Strumento("liste_prelievo", "Liste di prelievo per zona",
              "Legge dal gestionale le liste di prelievo divise per zona e crea un file .atecodtag per lista.",
              "liste_prelievo.pagina"),
    Strumento("etichette_ubicazioni", "Etichette ubicazioni",
              "Da corsia, posti pallet, semipallet e piani crea il CSV delle etichette di ubicazione.",
              "etichette_ubicazioni.pagina"),
    Strumento("spostamenti", "Spostamenti tra negozi",
              "Dal report Soldout prepara il prospetto degli spostamenti; dal prospetto compilato crea il file con "
              "un foglio per negozio che spedisce.", "spostamenti.pagina"),
    Strumento("fogli_per_negozio", "Fogli per negozio",
              "Divide una lista in un foglio per ogni negozio della colonna DA, con le foto, e sistema i nomi dei "
              "negozi nelle colonne Da e A.", "fogli_per_negozio.pagina"),
    Strumento("compatta_intestazione", "Compatta intestazione",
              "Porta su una riga sola l'intestazione di un export di Atelier con le taglie nelle righe sopra "
              "(dalla cella Evidence).", "compatta_intestazione.pagina"),
    Strumento("prospetto_saldi", "Prospetto saldi",
              "Aggiorna il FILE DEI SALDI con esistenze, ordinato e vendite dal gestionale: righe aggiornate, "
              "azzerate e nuove.", "prospetto_saldi.pagina"),
    Strumento("salva_atecod", "Salva come .atecod",
              "Dall'elenco Excel (codici in colonna A, intestazione in riga 1) crea il file .atecod da caricare in "
              "Atelier.", "salva_atecod.pagina"),
]


def _chiave_sessione(cartella: Path) -> bytes:
    f = cartella / "chiave_sessione"
    if not f.exists():
        f.write_bytes(secrets.token_bytes(32))
    return f.read_bytes()


def crea_app(cfg: dict, fonte, riconosci=None, verifica_utente=None, sorveglianza=None) -> Flask:
    """`cfg`: configurazione (config.yaml + shared). `fonte`: letture dal gestionale (FonteGestionale o finta).
    `sorveglianza`: controllo del carico del gestionale per le letture pesanti (portale/carico.py).
    `riconosci`/`verifica_utente`: al posto di Negotiate e di AD nei test (vedi accesso.installa)."""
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
    dominio = acc.get("dominio", "SCOUT")
    registro = Registro(dati / "portale.sqlite")
    archivio = ArchivioPermessi(dati / "permessi.json", cfg, STRUMENTI, registro, dominio)

    def ricarica_permessi() -> None:
        app.extensions["portale"]["permessi"] = Permessi(archivio.configurazione(), STRUMENTI)

    app.extensions["portale"] = dict(
        permessi=Permessi(archivio.configurazione(), STRUMENTI),
        archivio_permessi=archivio,
        ricarica_permessi=ricarica_permessi,
        strumenti=STRUMENTI,
        registro=registro,
        lavori=Lavori(dati / "lavori"),
        attivita=Attivita(),
        fonte=fonte,
        sorveglianza=sorveglianza,
        cfg=cfg,
    )
    accesso.installa(app, dominio, riconosci=riconosci, verifica_utente=verifica_utente)

    @app.context_processor
    def _comuni():
        p = app.extensions["portale"]["permessi"]
        admin = p.amministratore(session.get("login"))
        extra = {}
        if admin:                                            # "Vedi come" in alto a destra
            from portale.amministrazione import codice_csrf
            extra = dict(vedi_come=login_permessi() if session.get("vedi_come") else None,
                         utenti_noti=p.utenti_noti(), csrf_admin=codice_csrf())
        return dict(utente=session.get("login"), versione=VERSIONE, amministratore=admin, **extra)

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
        return render_template("home.html", strumenti=p.elenco(login_permessi()))

    @app.get("/registro")
    def registro():
        if not app.extensions["portale"]["permessi"].amministratore(session.get("login")):
            abort(403)
        return render_template("registro.html", righe=app.extensions["portale"]["registro"].ultimi())

    @app.errorhandler(403)
    def _vietato(_e):
        chi = login_permessi()
        testo = (f"Questo strumento non è tra quelli abilitati per {chi}." if chi != session.get("login")
                 else "Questo strumento non è tra quelli abilitati per il tuo utente.")
        return render_template("messaggio.html", titolo="Strumento non disponibile", testo=testo), 403

    @app.errorhandler(404)
    def _manca(_e):
        return render_template("messaggio.html", titolo="Pagina non trovata",
                               testo="La pagina o il file richiesto non c'è più (i file si conservano 4 ore)."), 404

    @app.errorhandler(413)
    def _grande(_e):
        return render_template("messaggio.html", titolo="File troppo grande",
                               testo="Il file supera il limite consentito."), 413

    from portale.strumenti.web_controllo_capienza import bp as bp_capienza
    from portale.strumenti.web_etichette_ubicazioni import bp as bp_etichette
    from portale.strumenti.web_info_articoli_foto import bp as bp_info
    from portale.strumenti.web_liste_prelievo import bp as bp_liste
    app.register_blueprint(bp_info)
    app.register_blueprint(bp_capienza)
    app.register_blueprint(bp_liste)
    app.register_blueprint(bp_etichette)
    from portale.strumenti.web_spostamenti import bp as bp_spostamenti
    app.register_blueprint(bp_spostamenti)
    from portale.strumenti.web_prospetto_saldi import bp as bp_saldi
    app.register_blueprint(bp_saldi)
    _registra_conversioni(app)
    from portale.amministrazione import bp as bp_admin
    app.register_blueprint(bp_admin)
    return app


def _registra_conversioni(app) -> None:
    """Strumenti "carica e scarica" senza scelte (macro registrate)."""
    from portale.strumenti import sistemazione_export as se
    from portale.strumenti.web_conversione import crea_blueprint
    app.register_blueprint(crea_blueprint(
        "export_paypal", "/strumenti/export-paypal", "Sistemazione export PayPal",
        ["Carica l'export CSV scaricato da PayPal (va bene anche lo stesso file aperto in Excel e salvato).",
         "Lo strumento divide le righe in colonne (testo tra virgolette, numeri e date in formato italiano) "
         "e tiene le colonne <b>1-10, 32 e 36</b>, come la macro <i>Paypal</i>."],
        ".csv,.xlsx,.xls", se.paypal, se.nome_risultato))
    app.register_blueprint(crea_blueprint(
        "vendite_ecommerce", "/strumenti/vendite-ecommerce", "Sistemazione vendite e-commerce",
        ["Carica l'export delle vendite e-commerce.",
         "Come la macro <i>VENDITEECOMMERCE</i>: l'intestazione della colonna E va in D, si toglie la riga 2, "
         "la prima riga di dati (E:I) si sposta di una colonna a destra e si toglie la colonna E."],
        ".xlsx,.xls,.csv", se.vendite_ecommerce, se.nome_risultato))
    from portale.strumenti import atecodtag as at
    from portale.strumenti import riepilogo_ordine as ro
    app.register_blueprint(crea_blueprint(
        "riepilogo_ordine", "/strumenti/riepilogo-ordine", "Riepilogo ordine fornitore",
        ["Carica il file ordine con i fogli delle fasce (A, B, …; intestazioni in riga 20), il foglio <b>NEGOZI</b> "
         "(azienda, negozio, fascia, consegna) e il foglio <b>INFO FORNITORE</b>.",
         "Come la macro <i>Riepilogo_ordine</i> si aggiunge il foglio <b>Riepilogo</b>: le righe di ogni fascia per "
         "ogni negozio, con azienda, consegna, % sconto e prezzo di acquisto netto. Si scarica il file completo."],
        ".xlsx,.xlsm,.xls", ro.elabora, ro.nome_risultato, bottone="Crea il Riepilogo",
        scarica_testo="Scarica il file con il Riepilogo"))

    def _atecodtag(contenuto, nome_file):
        return at.crea(contenuto, nome_file, app.extensions["portale"]["fonte"].tabelle_taglie())

    app.register_blueprint(crea_blueprint(
        "atecodtag", "/strumenti/atecodtag", "File .atecodtag per negozio",
        ["Carica il file con il foglio <b>Riepilogo</b> della redistribuzione (ModelloVariante in A1, tabella "
         "taglie in H, negozio in I, quantità per posizione di taglia da J).",
         "Come la macro <i>Crea_file_atecodtag</i> si ottiene un file <b>NEGOZIO.atecodtag</b> per negozio "
         "(ModelloVariante;taglia;quantità) da importare in Atelier, tutti in uno zip. Le taglie si leggono dal "
         "gestionale: non serve più <i>C:\\Distribuzione\\TabelleTaglie.xls</i>."],
        ".xlsx,.xlsm,.xls", _atecodtag, at.nome_zip, mimetype="application/zip", bottone="Crea i file",
        scarica_testo="Scarica lo zip dei file .atecodtag"))
    from portale.strumenti import fogli_per_negozio as fpn
    regola_fpn = (app.extensions["portale"]["cfg"].get("strumenti") or {}).get("fogli_per_negozio") or {}
    nomi_fpn = fpn.prepara_nomi(regola_fpn.get("nomi_negozi"))

    def _fogli_per_negozio(contenuto, nome_file):
        return fpn.elabora(contenuto, nome_file, nomi_fpn)

    app.register_blueprint(crea_blueprint(
        "fogli_per_negozio", "/strumenti/fogli-per-negozio", "Fogli per negozio",
        ["Carica il file con la lista: nel foglio attivo, intestazioni in riga 1 con le colonne <b>DA</b> e <b>A</b> "
         "(e, se c'è, <b>FOTO</b>).",
         "Come la macro <i>CreaFogliPerNegozio</i>: i nomi dei negozi nelle colonne Da e A diventano maiuscoli e "
         "senza spazi in più (REGGIO → REGGIO EMILIA, PISA2 → PISA, IMOLA2 → IMOLA…), poi per ogni negozio della "
         "colonna DA si aggiunge un foglio con le sue righe e le foto. Si scarica il file completo."],
        ".xlsx,.xlsm,.xls", _fogli_per_negozio, fpn.nome_risultato, bottone="Crea i fogli",
        scarica_testo="Scarica il file con i fogli per negozio"))
    from portale.strumenti import salva_atecod as sa
    app.register_blueprint(crea_blueprint(
        "salva_atecod", "/strumenti/salva-atecod", "Salva come .atecod",
        ["Carica il file Excel con i codici nella colonna <b>A</b> e l'intestazione nella riga 1.",
         "Come la macro <i>SalvaAtecod</i>: si toglie la riga 1, si tengono i codici della colonna A e si scarica "
         "<b>&lt;nome del file&gt;.atecod</b>, da mettere in <i>C:\\AT98\\Import</i> e caricare in Atelier come "
         "prima."],
        ".xlsx,.xlsm,.xls", sa.elabora, sa.nome_risultato, mimetype="text/plain", bottone="Crea il file .atecod",
        scarica_testo="Scarica il file .atecod"))
    from portale.strumenti import compatta_intestazione as ci
    app.register_blueprint(crea_blueprint(
        "compatta_intestazione", "/strumenti/compatta-intestazione", "Compatta intestazione",
        ["Carica l'export di Atelier con l'intestazione su più righe (le taglie di ogni tabella nelle righe sopra "
         "le etichette Negozio, ModelloVariante, …, <b>Evidence</b>).",
         "Come la macro <i>Compatta_righe_intestazione</i>: per ogni colonna dopo Evidence le righe sopra si uniscono "
         "dall'alto in basso, andando a capo, nella riga delle etichette; le righe sopra si tolgono e l'intestazione "
         "diventa la riga 1, in grassetto. Si scarica il file con lo stesso nome."],
        ".xlsx,.xlsm,.xls", ci.elabora, ci.nome_risultato, bottone="Compatta l'intestazione",
        scarica_testo="Scarica il file compattato"))
    from portale.strumenti import esporta_foto as ef
    app.register_blueprint(crea_blueprint(
        "esporta_foto", "/strumenti/esporta-foto", "Esporta foto da ordine",
        ["Carica il file ordine (.xlsx). Ogni immagine di ogni foglio diventa un JPG che si chiama come le colonne "
         "<b>D</b> ed <b>E</b> (Modello e Variante) della sua riga, come la macro <i>Esporta_foto_da_ordine</i>.",
         "Si scarica uno zip con le foto a piena qualità, da estrarre dove servono (la macro le metteva in "
         "<i>C:\\at98\\tempfoto</i>)."],
        ".xlsx,.xlsm", ef.esporta, ef.nome_zip, mimetype="application/zip", bottone="Esporta le foto",
        scarica_testo="Scarica lo zip delle foto"))


def login_permessi() -> str | None:
    """Utente di cui valgono i permessi: quello simulato con "Vedi come" (solo se chi è collegato è
    amministratore), altrimenti chi è collegato. Registro d'uso e lavori restano sempre a chi è collegato."""
    from flask import current_app
    reale = session.get("login")
    come = session.get("vedi_come")
    if come and current_app.extensions["portale"]["permessi"].amministratore(reale):
        return come
    return reale


def puo_usare(id_strumento: str) -> None:
    """Da chiamare all'inizio di ogni pagina di uno strumento: 403 se l'utente non è abilitato."""
    from flask import current_app
    p = current_app.extensions["portale"]["permessi"]
    if not p.puo_usare(login_permessi(), id_strumento):
        abort(403)
