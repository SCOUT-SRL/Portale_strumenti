"""Registro d'uso: chi ha usato quale strumento, quando, su quale file e con che esito (SQLite in data/)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS uso (
    id INTEGER PRIMARY KEY,
    quando TEXT NOT NULL,
    login TEXT NOT NULL,
    strumento TEXT NOT NULL,
    file TEXT,
    esito TEXT NOT NULL,          -- 'ok' | 'errore'
    dettaglio TEXT,
    secondi REAL
);
CREATE INDEX IF NOT EXISTS ix_uso_quando ON uso(quando);
CREATE TABLE IF NOT EXISTS modifiche_permessi (
    id INTEGER PRIMARY KEY,
    quando TEXT NOT NULL,
    login TEXT NOT NULL,
    voce TEXT NOT NULL,           -- 'reparto <id>' | 'strumento <id>'
    campo TEXT NOT NULL,          -- gruppi | reparti | utenti
    prima TEXT,
    dopo TEXT,
    nota TEXT
);
"""


class Registro:
    def __init__(self, percorso: Path):
        self.percorso = Path(percorso)
        self.percorso.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as cn:
            cn.executescript(_SCHEMA)

    def _conn(self):
        return sqlite3.connect(self.percorso, timeout=10)

    def scrivi(self, login: str, strumento: str, file: str, esito: str, dettaglio: str = "",
               secondi: float | None = None) -> None:
        with self._lock, self._conn() as cn:
            cn.execute("INSERT INTO uso (quando, login, strumento, file, esito, dettaglio, secondi) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (datetime.now().isoformat(timespec="seconds"), login, strumento, file, esito,
                        dettaglio, secondi))

    def scrivi_modifica(self, login: str, voce: str, campo: str, prima: str, dopo: str, nota: str = "") -> None:
        with self._lock, self._conn() as cn:
            cn.execute("INSERT INTO modifiche_permessi (quando, login, voce, campo, prima, dopo, nota) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (datetime.now().isoformat(timespec="seconds"), login, voce, campo, prima, dopo, nota))

    def modifiche(self, quante: int = 100) -> list:
        with self._conn() as cn:
            cn.row_factory = sqlite3.Row
            return [dict(r) for r in cn.execute("SELECT * FROM modifiche_permessi ORDER BY id DESC LIMIT ?",
                                                (quante,))]

    def ultimi(self, quanti: int = 200) -> list:
        with self._conn() as cn:
            cn.row_factory = sqlite3.Row
            return [dict(r) for r in cn.execute("SELECT * FROM uso ORDER BY id DESC LIMIT ?", (quanti,))]
