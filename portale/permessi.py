"""
Reparti, strumenti e permessi
=============================
I gruppi sono **del portale** (decisione dell'11/12/2026), scollegati da Active Directory: si creano e si
riempiono dalla pagina /amministrazione. Uno strumento si può usare se l'utente:
- è tra gli amministratori (config.yaml: vedono tutto);
- è in un gruppo del portale assegnato a uno dei `reparti` dello strumento;
- è in un gruppo del portale assegnato allo strumento, o tra i suoi `utenti`.
Lo strumento compare nella pagina iniziale nelle sue `sezioni` (reparti). Nomi di gruppi e utenti senza
distinzione di maiuscole. I dati vengono da portale/archivio_permessi.py.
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
        """`cfg`: amministratori, gruppi {nome: {membri: [...]}}, reparti [{id, nome, gruppi}],
        strumenti {id: {reparti, sezioni, gruppi, utenti}}."""
        self.amministratori = {u.lower() for u in cfg.get("amministratori") or []}
        self.nomi_gruppi = {}
        self._membri = {}
        for nome, g in (cfg.get("gruppi") or {}).items():
            self.nomi_gruppi[nome.lower()] = nome
            self._membri[nome.lower()] = {m.lower() for m in (g or {}).get("membri") or []}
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

    def gruppi_di(self, login: str) -> list[str]:
        """Gruppi del portale di cui l'utente è membro (nomi come scritti)."""
        login = (login or "").lower()
        return sorted((self.nomi_gruppi[g] for g, m in self._membri.items() if login in m), key=str.lower)

    def motivi(self, login: str, id_strumento: str) -> list[str]:
        """Perché l'utente può usare lo strumento (vuoto: non può). Usato anche dalla prova utente."""
        if id_strumento not in self.regole:
            return []
        login = (login or "").lower()
        if login in self.amministratori:
            return ["amministratore"]
        suoi = {g for g, m in self._membri.items() if login in m}
        r = self.regole[id_strumento]
        out = []
        if login in r["utenti"]:
            out.append("utente abilitato allo strumento")
        out += [f"gruppo {self.nomi_gruppi[g]} dello strumento" for g in sorted(suoi & r["gruppi"])]
        for rep in self.reparti:
            if rep["id"] in r["reparti"]:
                out += [f"reparto {rep['nome']} (gruppo {self.nomi_gruppi[g]})" for g in sorted(suoi & rep["gruppi"])]
        return out

    def puo_usare(self, login: str, id_strumento: str) -> bool:
        return bool(self.motivi(login, id_strumento))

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

    def amministratore(self, login: str) -> bool:
        return (login or "").lower() in self.amministratori
