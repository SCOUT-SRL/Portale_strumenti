"""
Ordinamento come quello di Excel (Dati > Ordina), per rifare le macro che ordinano i fogli.

- Crescente: numeri, poi testo, poi VERO/FALSO, poi errori (#N/D...); le celle vuote sempre in fondo, anche
  nel decrescente (che inverte tutto il resto).
- Testo confrontato come fa Windows per la lingua italiana senza distinguere maiuscole e minuscole
  (CompareStringEx, "ordinamento per parola": trattini e apostrofi pesano meno delle lettere, come in Excel).
- Ordinamento stabile: a parità di chiavi resta l'ordine di partenza (come Excel).
"""

from __future__ import annotations

import ctypes
import functools
import sys


class ErroreExcel(str):
    """Valore di errore di una cella (es. '#N/A'): si scrive in Excel come errore, non come testo."""


NA = ErroreExcel("#N/A")

if sys.platform == "win32":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CompareStringEx.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_int,
                                     ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_void_p]
    _NORM_IGNORECASE = 0x00000001

    def confronta_testo(a: str, b: str) -> int:
        r = _k32.CompareStringEx("it-IT", _NORM_IGNORECASE, a, -1, b, -1, None, None, None)
        if r == 0:                                   # errore della chiamata: confronto semplice
            a2, b2 = a.casefold(), b.casefold()
            return (a2 > b2) - (a2 < b2)
        return r - 2                                 # 1 minore, 2 uguale, 3 maggiore
else:  # pragma: no cover - il portale gira su Windows
    def confronta_testo(a: str, b: str) -> int:
        def k(s):
            return (s.replace("-", "").replace("'", "").casefold(), s.casefold())
        a2, b2 = k(a), k(b)
        return (a2 > b2) - (a2 < b2)


def _classe(v) -> int:
    if v is None or (isinstance(v, str) and not isinstance(v, ErroreExcel) and v == ""):
        return 9                                     # vuota
    if isinstance(v, ErroreExcel):
        return 3
    if isinstance(v, bool):
        return 2
    if isinstance(v, (int, float)):
        return 0
    return 1


def confronta(a, b) -> int:
    """Ordine crescente di Excel fra due valori di cella."""
    ca, cb = _classe(a), _classe(b)
    if ca != cb:
        return -1 if ca < cb else 1
    if ca == 0:
        return (a > b) - (a < b)
    if ca == 1:
        return confronta_testo(str(a), str(b))
    if ca == 2:
        return (a > b) - (a < b)
    return 0


def ordina(righe: list, chiavi: list) -> list:
    """`chiavi`: [(funzione riga -> valore, decrescente)], nell'ordine di priorità. Ordinamento stabile."""
    def cmp(r1, r2):
        for f, disc in chiavi:
            a, b = f(r1), f(r2)
            va, vb = _classe(a) == 9, _classe(b) == 9
            if va or vb:                             # vuote sempre in fondo
                if va and vb:
                    continue
                return 1 if va else -1
            c = confronta(a, b)
            if c:
                return -c if disc else c
        return 0
    return sorted(righe, key=functools.cmp_to_key(cmp))


def uguali(a, b) -> bool:
    """Uguaglianza come l'operatore = di Excel: testo senza distinguere maiuscole e minuscole."""
    if isinstance(a, str) and isinstance(b, str):
        return a.casefold() == b.casefold()
    return a == b


def testo(v) -> str:
    """Come la concatenazione (&) di Excel con le impostazioni italiane: 2.0 -> '2', 2.5 -> '2,5'."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "VERO" if v else "FALSO"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v).replace(".", ",")
    return str(v)
