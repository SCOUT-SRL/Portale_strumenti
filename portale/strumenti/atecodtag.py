"""
File .atecodtag per negozio
===========================
Rifà nel portale la macro Crea_file_atecodtag (versione 1.1 del 22/09/2022). Dal foglio "Riepilogo" (A1 =
"ModelloVariante": quello della redistribuzione) crea per ogni negozio un file <NEGOZIO>.atecodtag da
importare in Atelier, una riga per taglia con quantità > 0:  ModelloVariante;taglia;quantità

Colonne del Riepilogo usate dalla macro: A ModelloVariante, H tabella taglie (sigla), I negozio, J... le
quantità per posizione di taglia (J = posizione 1, fino a 30). Si legge dalla riga 2 finché la colonna I è
piena.

La macro traduceva la posizione in taglia con C:\\Distribuzione\\TabelleTaglie.xls, una copia su ogni PC
(quella del 2023 aveva 4 tabelle su 35 non più uguali al gestionale, tra cui le scarpe F senza le mezze
misure). Qui le tabelle si leggono dal gestionale: taglie non cancellate in ordine di TR_ORDINE.

Differenze volute: righe con tabella taglie sconosciuta o posizione oltre l'ultima taglia segnalate e non
scritte (la macro le saltava in silenzio o scriveva la taglia vuota); un negozio che ricompare più avanti
nel foglio va nello stesso file (la macro si fermava con un errore).
Formato come i file della macro: testo Windows (cp1252), righe chiuse da CRLF, senza intestazione.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field

from portale.file_excel import ErroreFile, apri, nome_intestazione

COL_MV, COL_TABELLA, COL_NEGOZIO, PRIMA_QTA, POSIZIONI = 1, 8, 9, 10, 30
_VIETATI = re.compile(r'[\\/:*?"<>|]+')


@dataclass
class Esito:
    righe: int = 0
    avvisi: list = field(default_factory=list)
    voci: list = field(default_factory=list)
    nomi: list = field(default_factory=list)


def _testo(v) -> str:
    """Come la concatenazione di VBA: 2.0 -> '2', None -> ''; i testi restano come sono."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _numero(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def righe_per_negozio(ws, tabelle: dict) -> tuple[OrderedDict, list, int]:
    per_negozio: OrderedDict = OrderedDict()
    problemi = []
    r = 2
    while _testo(ws.cell(r, COL_NEGOZIO).value).strip():
        negozio = _testo(ws.cell(r, COL_NEGOZIO).value)
        mv = _testo(ws.cell(r, COL_MV).value)
        sigla = _testo(ws.cell(r, COL_TABELLA).value).strip()
        righe = per_negozio.setdefault(negozio, [])
        taglie = tabelle.get(sigla)
        if taglie is None:
            if any(_numero(ws.cell(r, PRIMA_QTA + p).value) > 0 for p in range(POSIZIONI)):
                problemi.append(f"riga {r} {mv}: tabella taglie '{sigla}' sconosciuta")
        else:
            for p in range(POSIZIONI):
                q = ws.cell(r, PRIMA_QTA + p).value
                if _numero(q) > 0:
                    if p < len(taglie):
                        righe.append(f"{mv};{taglie[p]};{_testo(q)}")
                    else:
                        problemi.append(f"riga {r} {mv}: quantità in posizione {p + 1}, la tabella '{sigla}' "
                                        f"ha {len(taglie)} taglie")
        r += 1
    return per_negozio, problemi, r - 2


def crea(contenuto: bytes, nome_file: str, tabelle: dict) -> tuple[bytes, Esito]:
    wb = apri(contenuto, nome_file, sola_lettura=True)
    ws = next((w for w in wb.worksheets if w.title.strip().lower() == "riepilogo"), None)
    if ws is None or nome_intestazione(ws.cell(1, COL_MV).value) != "MODELLOVARIANTE":
        raise ErroreFile("Serve il foglio 'Riepilogo' con 'ModelloVariante' nella cella A1 (il riepilogo della "
                         "redistribuzione): foglio non compatibile con la procedura.")
    per_negozio, problemi, lette = righe_per_negozio(ws, tabelle)
    if not per_negozio:
        raise ErroreFile("Nel Riepilogo non ci sono righe con il negozio (colonna I) a partire dalla riga 2.")
    esito = Esito()
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        for negozio, righe in per_negozio.items():
            if not righe:
                continue
            nome = _VIETATI.sub("_", negozio).strip() + ".atecodtag"
            z.writestr(nome, "".join(r + "\r\n" for r in righe).encode("cp1252", errors="replace"))
            esito.nomi.append(f"{nome} ({len(righe)} righe)")
            esito.righe += len(righe)
    if not esito.nomi:
        raise ErroreFile("Nessuna quantità maggiore di zero da scrivere.")
    esito.voci = [("Righe del Riepilogo lette", lette), ("Negozi", len(esito.nomi)),
                  ("Righe scritte (taglie)", esito.righe)]
    if problemi:
        esito.avvisi.append(f"{len(problemi)} righe non scritte: " + "; ".join(problemi[:15])
                            + (" …" if len(problemi) > 15 else ""))
    return zbuf.getvalue(), esito


def nome_zip(nome_file: str) -> str:
    base = nome_file.rsplit(".", 1)[0] if "." in nome_file else nome_file
    return f"atecodtag {base}.zip"
