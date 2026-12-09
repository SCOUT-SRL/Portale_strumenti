"""
Etichette ubicazioni
====================
Rifà nel portale la macro Creazione_file_Ubicazioni. Dai valori inseriti (corsia, da/a posto pallet,
da/a semipallet, da/a piano) crea il CSV "Etichette Corsia <corsia>.csv" con un'ubicazione per riga:

    <corsia>.<posto pallet su 3 cifre>.<semipallet>.<piano>      es. L06.007.A.5

Ordine della macro: per ogni posto pallet, per ogni semipallet (quello "da" e, se diverso, quello "a"),
tutti i piani da/a. Quindi ogni posto pallet ha gli stessi semipallet e piani, anche il primo e l'ultimo.
CSV come lo salvava Excel: una colonna, senza intestazione, testo Windows, righe chiuse da CRLF.

Controlli in più rispetto alla macro (che si fermava solo su corsia o campi vuoti, posto pallet "da" non
numerico e semipallet "a" diverso da A/B):
- corsia di 3 caratteri, lettere o cifre: nel gestionale si usano le forme L06 e 003 (il messaggio della
  macro chiedeva "una lettera maiuscola seguita da due cifre"); si scrive in maiuscolo;
- posti pallet da 1 a 999 (la macro ne teneva le ultime 3 cifre) e piani numeri interi da 0 a 99;
- "da" non oltre "a" (la macro creava un file vuoto);
- semipallet A o B anche per il "da".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_CORSIA = re.compile(r"^[A-Z0-9]{3}$")
SEMIPALLET = ("A", "B")


class ErroreValori(ValueError):
    pass


@dataclass
class Richiesta:
    corsia: str
    da_pallet: int
    da_semipallet: str
    da_piano: int
    a_pallet: int
    a_semipallet: str
    a_piano: int


def _intero(valore, nome: str, minimo: int, massimo: int) -> int:
    s = str(valore if valore is not None else "").strip()
    if not re.fullmatch(r"\d+", s):
        raise ErroreValori(f"{nome}: inserire un numero intero.")
    n = int(s)
    if not minimo <= n <= massimo:
        raise ErroreValori(f"{nome}: il valore deve essere tra {minimo} e {massimo}.")
    return n


def leggi(valori: dict) -> Richiesta:
    """Controlla i valori del modulo (testi) e li converte."""
    corsia = str(valori.get("corsia") or "").strip().upper()
    if not _CORSIA.match(corsia):
        raise ErroreValori("Corsia: 3 caratteri, lettere o cifre (es. L06 oppure 003).")
    semi = {}
    for k, nome in (("da_semipallet", "Da semipallet"), ("a_semipallet", "A semipallet")):
        s = str(valori.get(k) or "").strip().upper()
        if s not in SEMIPALLET:
            raise ErroreValori(f"{nome}: A oppure B.")
        semi[k] = s
    r = Richiesta(corsia=corsia,
                  da_pallet=_intero(valori.get("da_pallet"), "Da posto pallet", 1, 999),
                  da_semipallet=semi["da_semipallet"],
                  da_piano=_intero(valori.get("da_piano"), "Da piano", 0, 99),
                  a_pallet=_intero(valori.get("a_pallet"), "A posto pallet", 1, 999),
                  a_semipallet=semi["a_semipallet"],
                  a_piano=_intero(valori.get("a_piano"), "A piano", 0, 99))
    if r.da_pallet > r.a_pallet:
        raise ErroreValori("Il posto pallet \"da\" non può essere oltre quello \"a\".")
    if r.da_piano > r.a_piano:
        raise ErroreValori("Il piano \"da\" non può essere oltre quello \"a\".")
    return r


def ubicazioni(r: Richiesta) -> list[str]:
    semi = [r.da_semipallet] if r.da_semipallet == r.a_semipallet else [r.da_semipallet, r.a_semipallet]
    return [f"{r.corsia}.{pallet:03d}.{s}.{piano}"
            for pallet in range(r.da_pallet, r.a_pallet + 1)
            for s in semi
            for piano in range(r.da_piano, r.a_piano + 1)]


def csv(righe: list[str]) -> bytes:
    return "".join(x + "\r\n" for x in righe).encode("cp1252")


def nome_file(r: Richiesta) -> str:
    return f"Etichette Corsia {r.corsia}.csv"
