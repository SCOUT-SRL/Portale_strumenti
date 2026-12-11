"""
Archivio dei permessi (data/permessi.json)
==========================================
Dalla 0.12.0 (decisione dell'11/12/2026) niente gruppi: per ogni strumento le `sezioni` della pagina iniziale
e gli `utenti` che possono usarlo. Si gestiscono **solo** dalla pagina /amministrazione.

config.yaml serve una volta sola: se il file non c'è, al primo avvio si riempie con gli `utenti` e le `sezioni`
degli `strumenti` di config.yaml (accetta anche il vecchio formato con gruppi e reparti, che si scioglie in
utenti). Un file della 0.10/0.11 (versione 2, con i gruppi) si converte da solo al primo avvio: ognuno tiene
esattamente gli strumenti che vedeva, e il file vecchio resta accanto come permessi.json.v2-<data>.

Ogni modifica si annota nel registro (tabella modifiche_permessi) e il file si riscrive per intero in modo
atomico. La pubblicazione non tocca data/: per una copia di sicurezza c'è "Esporta" nella pagina.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

VERSIONE = 3
_SEPARATORI = re.compile(r"[,;\n\r]+")
_UTENTE = re.compile(r"^[a-z0-9._-]+$")


class ErrorePermessi(ValueError):
    """Valore non accettabile: si mostra all'amministratore e non si salva niente."""


# ---------------------------------------------------------------- valori scritti dall'amministratore

def elenco(testo: str) -> list[str]:
    """Voci separate da virgola, punto e virgola o a capo; spazi tolti, doppioni (maiuscole comprese) tolti."""
    visti, out = set(), []
    for v in _SEPARATORI.split(testo or ""):
        v = " ".join(v.split())
        if v and v.lower() not in visti:
            visti.add(v.lower())
            out.append(v)
    return out


def utenti_validi(testo, dominio: str = "SCOUT") -> list[str]:
    """Nomi di accesso minuscoli; accetta anche DOMINIO\\nome e nome@dominio."""
    voci = elenco(testo) if isinstance(testo, str) else list(testo or [])
    out = []
    for u in voci:
        u = str(u).strip().lower()
        if u.startswith(dominio.lower() + "\\"):
            u = u[len(dominio) + 1:]
        if "@" in u:
            u = u.split("@", 1)[0]
        if not _UTENTE.match(u):
            raise ErrorePermessi(f"Utente non valido: {u} (va scritto il nome di accesso a Windows, es. rmosca)")
        if u not in out:
            out.append(u)
    return out


def _testo(v) -> str:
    return ", ".join(v) if isinstance(v, list) else str(v or "")


def _uguali(a, b) -> bool:
    return sorted(x.lower() for x in a or []) == sorted(x.lower() for x in b or [])


def _adesso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def espandi_gruppi(gruppi: dict, gruppi_reparti: dict, strumenti: dict, ids: list, dominio: str = "SCOUT") -> dict:
    """Formato con gruppi (0.10/0.11 e vecchio config.yaml) -> {id: {sezioni, utenti}} con gli stessi accessi:
    utenti diretti + membri dei gruppi dello strumento + membri dei gruppi dei suoi reparti.
    `gruppi` {nome: {membri}}, `gruppi_reparti` {id_reparto: [gruppi]}, `strumenti` {id: {reparti, sezioni, gruppi, utenti}}."""
    membri = {n.lower(): utenti_validi((g or {}).get("membri") or [], dominio) for n, g in (gruppi or {}).items()}
    rep = {rid: [g.lower() for g in lst or []] for rid, lst in (gruppi_reparti or {}).items()}
    out = {}
    for sid in ids:
        r = (strumenti or {}).get(sid) or {}
        reparti = list(r.get("reparti") or [])
        nomi = [g.lower() for g in r.get("gruppi") or []] + [g for rid in reparti for g in rep.get(rid, [])]
        utenti = utenti_validi(r.get("utenti") or [], dominio)
        for g in nomi:
            utenti += [u for u in membri.get(g, []) if u not in utenti]
        out[sid] = dict(sezioni=list(r.get("sezioni") or reparti), utenti=sorted(utenti))
    return out


# ---------------------------------------------------------------- archivio

class ArchivioPermessi:
    def __init__(self, percorso: Path, cfg: dict, strumenti: list, registro=None, dominio: str = "SCOUT"):
        """`cfg`: config.yaml intero. `strumenti`: elenco Strumento del portale."""
        self.percorso = Path(percorso)
        self.registro = registro
        self.dominio = dominio
        self.reparti_cfg = [dict(id=r["id"], nome=r["nome"]) for r in cfg.get("reparti") or []]
        self.ids_strumenti = [s.id for s in strumenti]
        self.nomi_strumenti = {s.id: s.nome for s in strumenti}
        self.amministratori = list((cfg.get("accesso") or {}).get("amministratori") or [])
        self._lock = threading.Lock()
        with self._lock:
            stato = self._stato_su_disco()
            if stato == "v2":
                self._converti_v2()
            elif stato != "ok":
                self._scrivi(self._da_config(cfg))
                self._annota("portale", "permessi", "importati", "", "da config.yaml",
                             "primo avvio: permessi presi da config.yaml")

    # ------------------------------------------------ file
    def _stato_su_disco(self) -> str:
        if not self.percorso.exists():
            return "manca"
        try:
            d = json.loads(self.percorso.read_text(encoding="utf-8"))
        except ValueError:
            d = None
        if isinstance(d, dict) and d.get("versione") == VERSIONE:
            return "ok"
        if isinstance(d, dict) and d.get("versione") == 2:
            return "v2"
        # file rovinato o sconosciuto: si tiene da parte e si riparte da config.yaml
        os.replace(self.percorso, self.percorso.with_name(self.percorso.name + f".scartato-{datetime.now():%Y%m%d%H%M%S}"))
        return "manca"

    def _converti_v2(self) -> None:
        """Gruppi della 0.10/0.11 sciolti in utenti per strumento; il file vecchio resta come copia."""
        vecchio = json.loads(self.percorso.read_text(encoding="utf-8"))
        shutil.copy2(self.percorso, self.percorso.with_name(self.percorso.name + f".v2-{datetime.now():%Y%m%d%H%M%S}"))
        strumenti = espandi_gruppi(vecchio.get("gruppi"), vecchio.get("reparti"), vecchio.get("strumenti"),
                                   self.ids_strumenti, self.dominio)
        self._scrivi(dict(versione=VERSIONE, strumenti=strumenti))
        self._annota("portale", "permessi", "convertiti", f"{len(vecchio.get('gruppi') or {})} gruppi",
                     "utenti per strumento", "0.12.0: gruppi sciolti, ognuno tiene gli strumenti che vedeva")

    def leggi(self) -> dict:
        return json.loads(self.percorso.read_text(encoding="utf-8"))

    def _scrivi(self, d: dict) -> None:
        self.percorso.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.percorso.with_name(self.percorso.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.percorso)

    def _da_config(self, cfg: dict) -> dict:
        gruppi_reparti = {r["id"]: r.get("gruppi") or [] for r in cfg.get("reparti") or []}
        strumenti = espandi_gruppi(cfg.get("gruppi_iniziali"), gruppi_reparti, cfg.get("strumenti"),
                                   self.ids_strumenti, self.dominio)
        return dict(versione=VERSIONE, strumenti=strumenti)

    # ------------------------------------------------ per Permessi e per la pagina
    def configurazione(self) -> dict:
        """Dati nella forma che vuole Permessi."""
        d = self.leggi()
        return dict(amministratori=self.amministratori, reparti=self.reparti_cfg, strumenti=d["strumenti"])

    def _nomi(self, ids) -> list[str]:
        return [self.nomi_strumenti.get(i, i) for i in ids]

    # ------------------------------------------------ assegnazioni per utente
    def salva_utenti(self, assegnazioni: dict, login: str) -> list[str]:
        """`assegnazioni` {utente: [id strumenti]}: per ogni utente indicato gli strumenti diventano esattamente
        quelli (lista vuota = tolto da tutti). Gli altri utenti non cambiano. Restituisce gli utenti cambiati."""
        ignoti = sorted({i for ids in assegnazioni.values() for i in ids if i not in self.ids_strumenti})
        if ignoti:
            raise ErrorePermessi("Strumento sconosciuto: " + ", ".join(ignoti))
        cambi = []
        with self._lock:
            d = self.leggi()
            for utente, ids in assegnazioni.items():
                u = utenti_validi([utente], self.dominio)[0]
                prima = [i for i in self.ids_strumenti if u in (d["strumenti"].get(i) or {}).get("utenti", [])]
                dopo = [i for i in self.ids_strumenti if i in set(ids)]
                if prima == dopo:
                    continue
                for i in self.ids_strumenti:
                    r = d["strumenti"].setdefault(i, dict(sezioni=[], utenti=[]))
                    lst = [x for x in r.get("utenti") or [] if x != u]
                    if i in dopo:
                        lst.append(u)
                    r["utenti"] = sorted(lst)
                cambi.append((u, prima, dopo))
            if cambi:
                self._scrivi(d)
        for u, prima, dopo in cambi:
            aggiunti = [i for i in dopo if i not in prima]
            tolti = [i for i in prima if i not in dopo]
            nota = "; ".join(x for x in (("aggiunti: " + _testo(self._nomi(aggiunti))) if aggiunti else "",
                                         ("tolti: " + _testo(self._nomi(tolti))) if tolti else "") if x)
            self._annota(login, f"utente {u}", "strumenti", _testo(self._nomi(prima)), _testo(self._nomi(dopo)), nota)
        return [u for u, _, _ in cambi]

    # ------------------------------------------------ strumenti
    def salva_strumento(self, id_strumento: str, sezioni: list, utenti: list, login: str) -> list[str]:
        """Sezioni della pagina iniziale e utenti dello strumento. Restituisce i campi cambiati."""
        if id_strumento not in self.ids_strumenti:
            raise ErrorePermessi(f"Strumento sconosciuto: {id_strumento}")
        ids = {r["id"] for r in self.reparti_cfg}
        ignoti = [x for x in sezioni if x not in ids]
        if ignoti:
            raise ErrorePermessi("Reparto sconosciuto: " + ", ".join(ignoti))
        if not sezioni:
            raise ErrorePermessi("Scegliere almeno una sezione della pagina iniziale dove far comparire lo strumento.")
        nuovo = dict(sezioni=list(sezioni), utenti=sorted(utenti))
        cambi = []
        with self._lock:
            d = self.leggi()
            r = d["strumenti"].setdefault(id_strumento, dict(sezioni=[], utenti=[]))
            for campo in ("sezioni", "utenti"):
                if not _uguali(r.get(campo), nuovo[campo]):
                    cambi.append((campo, list(r.get(campo) or []), nuovo[campo]))
                    r[campo] = list(nuovo[campo])
            if cambi:
                self._scrivi(d)
        for campo, prima, dopo in cambi:
            self._annota(login, f"strumento {self.nomi_strumenti[id_strumento]}", campo, _testo(prima), _testo(dopo))
        return [c for c, _, _ in cambi]

    # ------------------------------------------------ copia di sicurezza
    def esporta(self, login: str) -> bytes:
        d = self.leggi()
        d["esportato"] = dict(il=_adesso(), da=login)
        return json.dumps(d, ensure_ascii=False, indent=2).encode("utf-8")

    def importa(self, contenuto: bytes, login: str) -> dict:
        """Sostituisce tutto con un file esportato, dopo averlo controllato (anche un'esportazione della 0.10/0.11,
        con i gruppi, che si scioglie in utenti). Restituisce i conteggi."""
        try:
            d = json.loads(contenuto.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            raise ErrorePermessi(f"Il file non è un'esportazione dei permessi ({e}).") from e
        if not isinstance(d, dict) or d.get("versione") not in (2, VERSIONE):
            raise ErrorePermessi("Il file non è un'esportazione dei permessi del portale.")
        ids = {r["id"] for r in self.reparti_cfg}
        try:
            if d["versione"] == 2:
                strumenti = espandi_gruppi(d.get("gruppi"), d.get("reparti"), d.get("strumenti"),
                                           self.ids_strumenti, self.dominio)
            else:
                strumenti = {sid: dict(sezioni=list(r.get("sezioni") or []),
                                       utenti=sorted(utenti_validi(r.get("utenti") or [], self.dominio)))
                             for sid, r in (d.get("strumenti") or {}).items() if sid in self.ids_strumenti}
            for r in strumenti.values():
                r["sezioni"] = [x for x in r["sezioni"] if x in ids]
        except (AttributeError, TypeError) as e:
            raise ErrorePermessi(f"Il file non ha la forma di un'esportazione dei permessi ({e}).") from e
        pulito = dict(versione=VERSIONE, strumenti=strumenti)
        with self._lock:
            self._scrivi(pulito)
        utenti = {u for r in strumenti.values() for u in r["utenti"]}
        da = d.get("esportato") or {}
        self._annota(login, "permessi", "importati", "", f"{len(utenti)} utenti, {len(strumenti)} strumenti",
                     f"file esportato da {da.get('da', '?')} il {da.get('il', '?')}")
        return dict(utenti=len(utenti), strumenti=len(strumenti))

    def _annota(self, login, voce, campo, prima, dopo, nota=""):
        if self.registro is not None:
            self.registro.scrivi_modifica(login, voce, campo, prima or "", dopo or "", nota)
