"""
Liste di prelievo per zona
==========================
Rifà nel portale la macro Liste_di_prelievo_splittate (ver. 1.0). La macro:

1. carica in un foglio la vista Viste_di_servizio.dbo.Liste_di_prelievo_per_split_prelievi_per_prove
   (colonne Lista, Ubicazione1, ModelloVariante, Taglia, MM_QTA);
2. ordina per Ubicazione1 e poi per Lista (l'ordinamento di Excel è stabile: risultato = per Lista, e dentro
   ogni lista per ubicazione; maiuscole e minuscole uguali, celle vuote in fondo);
3. per ogni gruppo di righe con la stessa Lista copia ModelloVariante, Taglia e MM_QTA in un file nuovo e
   lo salva come C:\\AT98\\Import\\<Lista>.atecodtag (CSV MS-DOS con le impostazioni italiane: separatore ";",
   decimali con la virgola, righe chiuse da CRLF, senza intestazione);
4. si ferma alla prima Lista vuota (in fondo, dopo l'ordinamento).

Qui i file escono tutti insieme in uno zip. Differenze volute: righe con Lista vuota contate e segnalate
(la macro le ignorava in silenzio); caratteri non ammessi nei nomi di file sostituiti con "_"; due liste che
darebbero lo stesso nome di file (Windows non distingue le maiuscole) finiscono in file distinti con "_2"
invece di sovrascriversi. Testo in cp1252 come gli altri .atecodtag del portale (la macro usava la codifica
MS-DOS: per codici, taglie e quantità, che sono caratteri ASCII, i due file sono identici).
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

_VIETATI = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


@dataclass
class Esito:
    righe_vista: int = 0
    liste: list = field(default_factory=list)          # (nome file, righe, pezzi)
    senza_lista: int = 0
    avvisi: list = field(default_factory=list)


def _testo(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _quantita(v) -> str:
    """Come la scrive Excel nel CSV con le impostazioni italiane: 2 -> '2', 1.5 -> '1,5'."""
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):
        f = float(v)
        return str(int(f)) if f.is_integer() else repr(f).replace(".", ",")
    return str(v)


def _campo(s: str) -> str:
    """Campo del CSV: tra virgolette solo se contiene il separatore o le virgolette (come Excel)."""
    if ";" in s or '"' in s:
        return '"' + s.replace('"', '""') + '"'
    return s


def _chiave(v) -> tuple:
    """Ordinamento di Excel per il testo: vuote in fondo, maiuscole e minuscole uguali."""
    s = _testo(v).strip()
    return (s == "", s.casefold())


def ordina(righe: list) -> list:
    """Per Lista e, a parità, per Ubicazione1; a parità di entrambe resta l'ordine della vista."""
    return sorted(righe, key=lambda r: (_chiave(r.get("Lista")), _chiave(r.get("Ubicazione1"))))


def nome_file(lista: str, usati: set) -> str:
    base = _VIETATI.sub("_", lista).strip().rstrip(".") or "lista"
    nome, n = base, 1
    while (nome + ".atecodtag").casefold() in usati:
        n += 1
        nome = f"{base}_{n}"
    usati.add((nome + ".atecodtag").casefold())
    return nome + ".atecodtag"


def crea(righe: list) -> tuple[bytes, Esito]:
    """Zip con un file .atecodtag per lista. `righe`: dizionari con le colonne della vista."""
    esito = Esito(righe_vista=len(righe))
    gruppi: dict = {}
    for r in ordina(righe):
        lista = _testo(r.get("Lista"))
        if not lista.strip():
            esito.senza_lista += 1
            continue
        gruppi.setdefault(lista, []).append(r)
    zbuf = io.BytesIO()
    usati: set = set()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        for lista, gruppo in gruppi.items():
            nome = nome_file(lista, usati)
            testo = "".join(";".join(_campo(x) for x in (_testo(r.get("ModelloVariante")), _testo(r.get("Taglia")),
                                                          _quantita(r.get("MM_QTA")))) + "\r\n" for r in gruppo)
            z.writestr(nome, testo.encode("cp1252", errors="replace"))
            pezzi = sum(float(r["MM_QTA"]) for r in gruppo if isinstance(r.get("MM_QTA"), (int, float)))
            esito.liste.append((nome, len(gruppo), int(pezzi) if float(pezzi).is_integer() else pezzi))
    if esito.senza_lista:
        esito.avvisi.append(f"{esito.senza_lista} righe senza il nome della lista: non scritte (la macro le "
                            "ignorava allo stesso modo).")
    return zbuf.getvalue(), esito
