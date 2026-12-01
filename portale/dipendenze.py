"""
Librerie del portale: controllo all'avvio e installazione dai pacchetti locali
==============================================================================
All'avvio del servizio si controlla che ci siano tutte le librerie di requirements.txt, con la
versione minima. Se ne manca qualcuna e il portale gira nel suo ambiente (.venv del server), si
installa **solo dai file di deploy/wheels** copiati con il programma (pip --no-index: mai da internet).
Fuori da un ambiente virtuale (PC di sviluppo) non si installa nulla: si segnala soltanto.

L'esito resta in ESITO: lo mostrano il log e la pagina /salute.
Solo libreria standard: deve funzionare anche quando le altre librerie mancano.
"""

from __future__ import annotations

import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

TIMEOUT_INSTALLAZIONE_S = 600
ESSENZIALI = {"flask", "waitress", "ruamel.yaml"}     # senza queste il portale non parte

ESITO: dict = {"ok": True, "mancanti": [], "installati": [], "errore": ""}

_RIGA = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:>=\s*([0-9][0-9.]*))?\s*$")


def leggi_requisiti(percorso: Path) -> list:
    """[(nome, versione minima o None)] da requirements.txt (solo righe 'nome' o 'nome>=x.y')."""
    out = []
    for riga in Path(percorso).read_text(encoding="utf-8").splitlines():
        riga = riga.split("#", 1)[0].strip()
        if not riga:
            continue
        m = _RIGA.match(riga)
        if not m:
            raise ValueError(f"riga di requirements.txt non gestita: {riga!r}")
        out.append((m.group(1).lower(), m.group(2)))
    return out


def _numeri(versione: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", versione)[:4])


def versione_installata(nome: str) -> str | None:
    try:
        return metadata.version(nome)
    except metadata.PackageNotFoundError:
        return None


def mancanti(requisiti: list, versione=versione_installata) -> list:
    """Requisiti assenti o con versione più vecchia del minimo: ['xlrd>=2.0 (assente)', ...]."""
    out = []
    for nome, minima in requisiti:
        v = versione(nome)
        if v is None:
            out.append(f"{nome} (assente)")
        elif minima and _numeri(v) < _numeri(minima):
            out.append(f"{nome} {v} (serve >= {minima})")
    return out


def in_ambiente_virtuale() -> bool:
    return sys.prefix != sys.base_prefix


def _pip_locale(requisiti_txt: Path, wheels: Path) -> tuple[bool, str]:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--find-links", str(wheels),
                        "-r", str(requisiti_txt), "--disable-pip-version-check", "-q"],
                       capture_output=True, text=True, timeout=TIMEOUT_INSTALLAZIONE_S)
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()[-2000:]


def assicura(requisiti_txt: Path, wheels: Path, log=print, versione=versione_installata,
             installa=_pip_locale, virtuale=None) -> dict:
    """Controlla e, se serve e si può, installa dai pacchetti locali. Aggiorna e restituisce ESITO."""
    requisiti = leggi_requisiti(requisiti_txt)
    prima = mancanti(requisiti, versione)
    ESITO.update(ok=True, mancanti=[], installati=[], errore="")
    if not prima:
        return ESITO
    log(f"Librerie mancanti: {', '.join(prima)}")
    virtuale = in_ambiente_virtuale() if virtuale is None else virtuale
    if not virtuale:
        ESITO["errore"] = "Fuori dall'ambiente virtuale: nessuna installazione automatica."
    elif not Path(wheels).is_dir():
        ESITO["errore"] = f"Manca la cartella dei pacchetti {wheels}: nessuna installazione automatica."
    else:
        log(f"Installazione dai pacchetti locali di {wheels} (nessun accesso a internet)")
        try:
            riuscita, testo = installa(Path(requisiti_txt), Path(wheels))
        except (OSError, subprocess.SubprocessError) as e:
            riuscita, testo = False, f"{type(e).__name__}: {e}"
        if not riuscita:
            ESITO["errore"] = f"Installazione non riuscita: {testo}"
        import importlib
        importlib.invalidate_caches()                  # le librerie appena installate si possono importare
    dopo = mancanti(requisiti, versione)
    ancora = {d.split(" ")[0] for d in dopo}
    ESITO["installati"] = [f"{n} {versione(n)}" for n in (p.split(" ")[0] for p in prima) if n not in ancora]
    ESITO["mancanti"] = dopo
    ESITO["ok"] = not dopo
    if ESITO["installati"]:
        log(f"Librerie installate: {', '.join(ESITO['installati'])}")
    if dopo:
        log(f"ATTENZIONE, librerie ancora mancanti: {', '.join(dopo)}. {ESITO['errore']}")
    return ESITO


def essenziali_mancanti() -> list:
    return [m for m in ESITO["mancanti"] if m.split(" ")[0] in ESSENZIALI]
