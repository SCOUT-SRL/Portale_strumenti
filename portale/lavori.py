"""File caricati e risultati, in una cartella per lavoro (data/lavori/<token>), legati a chi li ha caricati.
Si cancellano dopo LAVORI_ORE ore."""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path

LAVORI_ORE = 4
_TOKEN = re.compile(r"^[0-9a-f]{32}$")


class Lavori:
    def __init__(self, cartella: Path):
        self.cartella = Path(cartella)
        self.cartella.mkdir(parents=True, exist_ok=True)

    def pulisci(self) -> None:
        limite = time.time() - LAVORI_ORE * 3600
        for d in self.cartella.iterdir():
            if d.is_dir() and d.stat().st_mtime < limite:
                shutil.rmtree(d, ignore_errors=True)

    def nuovo(self, login: str, strumento: str, nome_file: str, contenuto: bytes) -> str:
        self.pulisci()
        token = uuid.uuid4().hex
        d = self.cartella / token
        d.mkdir()
        (d / "originale").write_bytes(contenuto)
        (d / "info.json").write_text(json.dumps(dict(login=login, strumento=strumento, file=nome_file)),
                                     encoding="utf-8")
        return token

    def info(self, token: str, login: str, strumento: str) -> dict | None:
        """Dati del lavoro, solo se è di questo utente e di questo strumento."""
        if not _TOKEN.match(token or ""):
            return None
        f = self.cartella / token / "info.json"
        if not f.exists():
            return None
        info = json.loads(f.read_text(encoding="utf-8"))
        if info.get("login") != login or info.get("strumento") != strumento:
            return None
        return info

    def originale(self, token: str) -> bytes:
        return (self.cartella / token / "originale").read_bytes()

    def salva_risultato(self, token: str, contenuto: bytes) -> None:
        (self.cartella / token / "risultato").write_bytes(contenuto)

    def risultato(self, token: str) -> Path | None:
        p = self.cartella / token / "risultato"
        return p if p.exists() else None
