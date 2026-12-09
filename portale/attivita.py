"""
Elaborazioni lunghe in background
=================================
Per gli strumenti che leggono viste pesanti (oltre un minuto): la richiesta avvia l'elaborazione in un
thread e la pagina di stato si aggiorna da sola. Le letture pesanti passano da un solo semaforo: una alla
volta in tutto il portale, le altre aspettano in coda (il gestionale non va caricato con letture parallele).
"""

from __future__ import annotations

import threading
import time
import traceback

PESANTI = threading.Semaphore(1)


class Attivita:
    def __init__(self):
        self._stati: dict = {}
        self._lock = threading.Lock()

    def stato(self, token: str) -> dict | None:
        with self._lock:
            s = self._stati.get(token)
            return dict(s) if s else None

    def _aggiorna(self, token: str, **campi) -> None:
        with self._lock:
            self._stati.setdefault(token, {}).update(campi)

    def avvia(self, token: str, lavoro, pesante: bool = True, logger=None) -> None:
        """`lavoro(passo)` fa l'elaborazione; `passo(testo)` aggiorna il messaggio mostrato all'utente."""
        self._aggiorna(token, fase="in coda" if pesante else "in corso", messaggio="In attesa del turno",
                       inizio=time.time(), fine=None, errore=None)

        def corri():
            try:
                if pesante:
                    with PESANTI:
                        self._aggiorna(token, fase="in corso", messaggio="Avvio")
                        lavoro(lambda testo: self._aggiorna(token, messaggio=testo))
                else:
                    self._aggiorna(token, fase="in corso")
                    lavoro(lambda testo: self._aggiorna(token, messaggio=testo))
                self._aggiorna(token, fase="fatto", fine=time.time())
            except Exception as e:  # noqa: BLE001 - l'errore si mostra all'utente e si registra
                if logger:
                    logger.error("attività %s: %s", token, traceback.format_exc())
                self._aggiorna(token, fase="errore", errore=str(e) or type(e).__name__, fine=time.time())

        threading.Thread(target=corri, name=f"attivita-{token[:8]}", daemon=True).start()
