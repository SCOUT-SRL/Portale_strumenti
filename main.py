"""
Avvio del Portale strumenti
===========================
    python main.py                                   # servizio (waitress), accesso con l'utente Windows
    python main.py --host 127.0.0.1 --prova-utente gvalente
                                                     # prova sul PC di sviluppo: utente fisso, gruppi AD veri

All'avvio si controllano le librerie di requirements.txt: nel .venv del server quelle mancanti si
installano dai pacchetti di deploy/wheels (mai da internet). Vedi portale/dipendenze.py.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))


def _log():
    cartella = BASE / "log"
    cartella.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(cartella / "portale.log", encoding="utf-8"),
                                  logging.StreamHandler()])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--prova-utente", help="solo con --host 127.0.0.1: utente fisso al posto dell'accesso Windows")
    args = ap.parse_args()
    _log()

    # prima di importare le librerie: controllo ed eventuale installazione dai pacchetti locali
    from portale import dipendenze
    dipendenze.assicura(BASE / "requirements.txt", BASE / "deploy" / "wheels", log=logging.info)
    if dipendenze.essenziali_mancanti():
        logging.error("Il portale non può partire senza: %s", ", ".join(dipendenze.essenziali_mancanti()))
        sys.exit(1)

    from shared.config_loader import ConfigLoader
    from portale.app import crea_app
    from portale.fonte import FonteGestionale, connessione_da_config

    cfg = ConfigLoader(BASE / "config.yaml").load()
    web = cfg.get("web") or {}
    host = args.host or web.get("host", "0.0.0.0")
    port = args.port or int(web.get("port", 8123))
    riconosci = None
    if args.prova_utente:
        if host != "127.0.0.1":
            sys.exit("--prova-utente solo con --host 127.0.0.1")
        riconosci = lambda _req: f"{(cfg.get('accesso') or {}).get('dominio', 'SCOUT')}\\{args.prova_utente}"  # noqa: E731

    from portale.carico import sorveglianza_da_config
    sorveglianza = sorveglianza_da_config(cfg)
    if sorveglianza is None:
        logging.warning("Manca la sezione database_monitoring in shared/secrets.yaml: le letture pesanti "
                        "(Controllo capienza) non partiranno")
    app = crea_app(cfg, FonteGestionale(connessione_da_config(cfg["database"])), riconosci=riconosci,
                   sorveglianza=sorveglianza)

    from waitress import serve
    logging.info("Portale strumenti su http://%s:%s", host, port)
    serve(app, host=host, port=port, threads=int(web.get("threads", 8)))


if __name__ == "__main__":
    main()
