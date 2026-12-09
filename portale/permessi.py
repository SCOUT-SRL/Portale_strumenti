"""
Reparti, strumenti e permessi
=============================
Uno strumento compare nelle `sezioni` (reparti della pagina iniziale) indicate in configurazione e si
può usare se l'utente:
- è tra gli amministratori (vedono tutto);
- è in un gruppo AD di uno dei `reparti` dello strumento;
- è in un gruppo AD o nell'elenco utenti indicati per quello strumento.
Senza `sezioni` lo strumento compare nei suoi `reparti`. I nomi dei gruppi non distinguono maiuscole e
minuscole. La configurazione sta in config.yaml.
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
        self.amministratori = {u.lower() for u in cfg.get("amministratori") or []}
        self.reparti = [dict(id=r["id"], nome=r["nome"], gruppi={g.lower() for g in r.get("gruppi") or []})
                        for r in cfg.get("reparti") or []]
        self.strumenti = {s.id: s for s in strumenti}
        regole = cfg.get("strumenti") or {}
        self.regole = {}
        for s in strumenti:
            r = regole.get(s.id) or {}
            reparti = list(r.get("reparti") or [])
            self.regole[s.id] = dict(reparti=reparti, sezioni=list(r.get("sezioni") or reparti),
                                     gruppi={g.lower() for g in r.get("gruppi") or []},
                                     utenti={u.lower() for u in r.get("utenti") or []})

    def puo_usare(self, login: str, gruppi, id_strumento: str) -> bool:
        if id_strumento not in self.regole:
            return False
        login = (login or "").lower()
        if login in self.amministratori:
            return True
        g = {x.lower() for x in gruppi or []}
        r = self.regole[id_strumento]
        if login in r["utenti"] or g & r["gruppi"]:
            return True
        return any(rep["id"] in r["reparti"] and g & rep["gruppi"] for rep in self.reparti)

    def home(self, login: str, gruppi) -> list:
        """[(reparto, [strumenti visibili])] nell'ordine della configurazione, senza reparti vuoti.
        Uno strumento di più sezioni compare in ognuna."""
        out = []
        for rep in self.reparti:
            visibili = [self.strumenti[i] for i, r in self.regole.items()
                        if rep["id"] in r["sezioni"] and self.puo_usare(login, gruppi, i)]
            if visibili:
                out.append((rep["nome"], visibili))
        return out

    def amministratore(self, login: str) -> bool:
        return (login or "").lower() in self.amministratori
