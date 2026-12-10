"""
File FasceNegozi in uso per gli Spostamenti (decisione utente 10/12/2026)
=========================================================================
Predefinito: `risorse/FasceNegozi.xlsx`, copia di C:\\Distribuzione\\FasceNegozi.xlsx dal PC CBOLLA-PORT
(salvato il 07/09/2026), la più aggiornata. Se un operatore carica un file nuovo, quello diventa il file in uso
per tutti (data/fasce_negozi/), con chi l'ha caricato e quando; altrimenti la procedura usa quello in uso.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from portale.strumenti.spostamenti import leggi_fasce

NOME = "FasceNegozi.xlsx"
# Il predefinito l'ha importato gvalente il 10/12/2026 (copia da CBOLLA-PORT); in pagina: chi ha caricato e quando
ORIGINE_PREDEFINITO = "gvalente importato il 10/12/2026"


class FasceNegozi:
    def __init__(self, cartella_dati: Path, predefinito: Path):
        self.cartella = Path(cartella_dati) / "fasce_negozi"
        self.predefinito = Path(predefinito)
        self._lock = threading.Lock()

    def attuale(self) -> tuple[bytes, dict]:
        """(contenuto, info) del file in uso: l'ultimo caricato, altrimenti il predefinito."""
        f, i = self.cartella / NOME, self.cartella / "info.json"
        with self._lock:
            if f.exists() and i.exists():
                return f.read_bytes(), json.loads(i.read_text(encoding="utf-8"))
        contenuto = self.predefinito.read_bytes()
        return contenuto, dict(origine=ORIGINE_PREDEFINITO, file=NOME, negozi=len(leggi_fasce(contenuto, NOME)))

    def salva(self, contenuto: bytes, nome_file: str, login: str) -> dict:
        """Controlla il file (ErroreFile se non va) e lo rende quello in uso per tutti."""
        negozi = len(leggi_fasce(contenuto, nome_file))
        info = dict(origine=f"{login} importato il {datetime.now():%d/%m/%Y}", file=nome_file, negozi=negozi)
        with self._lock:
            self.cartella.mkdir(parents=True, exist_ok=True)
            tmp = self.cartella / (NOME + ".tmp")
            tmp.write_bytes(contenuto)
            os.replace(tmp, self.cartella / NOME)
            (self.cartella / "info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        return info
