"""
Reparti, strumenti e permessi
=============================
Dalla 0.12.0 (decisione dell'11/12/2026) niente gruppi: ogni strumento ha l'elenco dei suoi **utenti**, gestito
dalla pagina /amministrazione. Uno strumento si può usare se l'utente è tra i suoi utenti o è amministratore
(config.yaml: vedono tutto). I reparti sono solo le sezioni della pagina iniziale: lo strumento compare nelle sue
`sezioni`, e ognuno vede i reparti dove ha almeno uno strumento. Nomi di accesso senza distinzione di maiuscole.
I dati vengono da portale/archivio_permessi.py.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Strumento:
    id: str
    nome: str
    descrizione: str
    endpoint: str              # endpoint Flask della pagina dello strumento


class Permessi:
    def __init__(self, cfg: dict, strumenti: list):
        """`cfg`: amministratori, reparti [{id, nome}], strumenti {id: {sezioni, utenti}}."""
        self.amministratori = {u.lower() for u in cfg.get("amministratori") or []}
        self.reparti = [dict(id=r["id"], nome=r["nome"]) for r in cfg.get("reparti") or []]
        self.strumenti = {s.id: s for s in strumenti}
        regole = cfg.get("strumenti") or {}
        self.regole = {}
        for s in strumenti:
            r = regole.get(s.id) or {}
            self.regole[s.id] = dict(sezioni=list(r.get("sezioni") or []),
                                     utenti={u.lower() for u in r.get("utenti") or []})

    def assegnato(self, login: str, id_strumento: str) -> bool:
        """Lo strumento è assegnato all'utente (senza contare gli amministratori)."""
        r = self.regole.get(id_strumento)
        return bool(r) and (login or "").lower() in r["utenti"]

    def strumenti_di(self, login: str) -> list[str]:
        """Id degli strumenti assegnati all'utente, nell'ordine del portale."""
        return [i for i in self.regole if self.assegnato(login, i)]

    def puo_usare(self, login: str, id_strumento: str) -> bool:
        return id_strumento in self.regole and (self.amministratore(login) or self.assegnato(login, id_strumento))

    def home(self, login: str) -> list:
        """[(reparto, [strumenti visibili])] nell'ordine della configurazione, senza reparti vuoti.
        Uno strumento di più sezioni compare in ognuna."""
        out = []
        for rep in self.reparti:
            visibili = [self.strumenti[i] for i, r in self.regole.items()
                        if rep["id"] in r["sezioni"] and self.puo_usare(login, i)]
            if visibili:
                out.append((rep["nome"], visibili))
        return out

    def elenco(self, login: str) -> list:
        """Pagina iniziale (decisione dell'11/12/2026): un solo elenco alfabetico, ogni strumento una volta con i
        nomi dei suoi reparti. [(strumento, [reparti])]."""
        nomi = {r["id"]: r["nome"] for r in self.reparti}
        visibili = [(self.strumenti[i], [nomi[x] for x in r["sezioni"] if x in nomi])
                    for i, r in self.regole.items() if self.puo_usare(login, i)]
        return sorted(visibili, key=lambda v: v[0].nome.casefold())

    def utenti_noti(self) -> list[str]:
        """Tutti gli utenti citati nei permessi (utenti degli strumenti e amministratori)."""
        tutti = set(self.amministratori)
        for r in self.regole.values():
            tutti |= r["utenti"]
        return sorted(tutti)

    def utenti_assegnati(self) -> list[str]:
        """Utenti con almeno uno strumento (righe della griglia), senza gli amministratori se non assegnati."""
        tutti = set()
        for r in self.regole.values():
            tutti |= r["utenti"]
        return sorted(tutti)

    def amministratore(self, login: str) -> bool:
        return (login or "").lower() in self.amministratori
