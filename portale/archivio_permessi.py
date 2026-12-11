"""
Archivio dei permessi (data/permessi.json)
==========================================
Gruppi del portale, gruppi assegnati ai reparti e permessi degli strumenti. Decisione dell'11/12/2026: si
gestiscono **solo** dalla pagina /amministrazione e sono scollegati dai gruppi AD. config.yaml serve una volta
sola: se il file non c'è, al primo avvio si riempie con `gruppi_iniziali`, i gruppi dei `reparti` e le regole
degli `strumenti` di config.yaml. Restano in config.yaml gli amministratori e l'elenco dei reparti (id, nome).

Ogni modifica si annota nel registro (tabella modifiche_permessi) e il file si riscrive per intero in modo
atomico. La pubblicazione non tocca data/: per una copia di sicurezza c'è "Esporta" nella pagina.
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

VERSIONE = 2
_SEPARATORI = re.compile(r"[,;\n\r]+")
_UTENTE = re.compile(r"^[a-z0-9._-]+$")
_NOME_GRUPPO = re.compile(r"^[\w .()'-]+$")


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
        u = u.strip().lower()
        if u.startswith(dominio.lower() + "\\"):
            u = u[len(dominio) + 1:]
        if "@" in u:
            u = u.split("@", 1)[0]
        if not _UTENTE.match(u):
            raise ErrorePermessi(f"Utente non valido: {u} (va scritto il nome di accesso a Windows, es. rmosca)")
        if u not in out:
            out.append(u)
    return out


def nome_gruppo_valido(nome: str) -> str:
    nome = " ".join((nome or "").split())
    if not nome or len(nome) > 60 or not _NOME_GRUPPO.match(nome):
        raise ErrorePermessi(f"Nome di gruppo non valido: '{nome}' (lettere, numeri, spazi, - _ . ( ) ', "
                             "al massimo 60 caratteri)")
    return nome


def _testo(v) -> str:
    return ", ".join(v) if isinstance(v, list) else str(v or "")


def _uguali(a, b) -> bool:
    return sorted(x.lower() for x in a or []) == sorted(x.lower() for x in b or [])


def _adesso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- archivio

class ArchivioPermessi:
    def __init__(self, percorso: Path, cfg: dict, strumenti: list, registro=None, dominio: str = "SCOUT"):
        """`cfg`: config.yaml intero. `strumenti`: elenco Strumento del portale."""
        self.percorso = Path(percorso)
        self.registro = registro
        self.dominio = dominio
        self.reparti_cfg = [dict(id=r["id"], nome=r["nome"]) for r in cfg.get("reparti") or []]
        self.ids_strumenti = [s.id for s in strumenti]
        self.amministratori = list((cfg.get("accesso") or {}).get("amministratori") or [])
        self._lock = threading.Lock()
        with self._lock:
            if not self._valido_su_disco():
                self._scrivi(self._da_config(cfg))
                self._annota("portale", "permessi", "importati", "", "da config.yaml",
                             "primo avvio: gruppi e permessi presi da config.yaml")

    # ------------------------------------------------ file
    def _valido_su_disco(self) -> bool:
        if not self.percorso.exists():
            return False
        try:
            d = json.loads(self.percorso.read_text(encoding="utf-8"))
        except ValueError:
            d = None
        if isinstance(d, dict) and d.get("versione") == VERSIONE:
            return True
        # file di una versione precedente o rovinato: si tiene da parte e si riparte da config.yaml
        os.replace(self.percorso, self.percorso.with_name(self.percorso.name + f".scartato-{datetime.now():%Y%m%d%H%M%S}"))
        return False

    def leggi(self) -> dict:
        return json.loads(self.percorso.read_text(encoding="utf-8"))

    def _scrivi(self, d: dict) -> None:
        self.percorso.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.percorso.with_name(self.percorso.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.percorso)

    def _da_config(self, cfg: dict) -> dict:
        gruppi = {}
        for nome, g in (cfg.get("gruppi_iniziali") or {}).items():
            gruppi[nome_gruppo_valido(nome)] = dict(descrizione=(g or {}).get("descrizione", ""),
                                                    membri=utenti_validi((g or {}).get("membri") or [], self.dominio))
        def assicura(nomi):                                  # un gruppo citato ma non definito: vuoto
            for n in nomi or []:
                if n.lower() not in {x.lower() for x in gruppi}:
                    gruppi[nome_gruppo_valido(n)] = dict(descrizione="", membri=[])
            return [self._nome_esatto(gruppi, n) for n in nomi or []]
        reparti = {r["id"]: assicura(r.get("gruppi")) for r in cfg.get("reparti") or []}
        strumenti = {}
        regole = cfg.get("strumenti") or {}
        for sid in self.ids_strumenti:
            r = regole.get(sid) or {}
            rep = list(r.get("reparti") or [])
            strumenti[sid] = dict(reparti=rep, sezioni=list(r.get("sezioni") or rep), gruppi=assicura(r.get("gruppi")),
                                  utenti=utenti_validi(r.get("utenti") or [], self.dominio))
        return dict(versione=VERSIONE, gruppi=gruppi, reparti=reparti, strumenti=strumenti)

    @staticmethod
    def _nome_esatto(gruppi: dict, nome: str) -> str:
        return next((n for n in gruppi if n.lower() == nome.lower()), nome)

    # ------------------------------------------------ per Permessi e per la pagina
    def configurazione(self) -> dict:
        """Dati nella forma che vuole Permessi."""
        d = self.leggi()
        return dict(amministratori=self.amministratori, gruppi=d["gruppi"],
                    reparti=[dict(r, gruppi=d["reparti"].get(r["id"], [])) for r in self.reparti_cfg],
                    strumenti=d["strumenti"])

    def dove_usato(self, nome: str, d: dict | None = None) -> list[str]:
        d = d or self.leggi()
        nomi_rep = {r["id"]: r["nome"] for r in self.reparti_cfg}
        out = [f"reparto {nomi_rep.get(rid, rid)}" for rid, g in d["reparti"].items()
               if nome.lower() in {x.lower() for x in g}]
        out += [f"strumento {sid}" for sid, r in d["strumenti"].items()
                if nome.lower() in {x.lower() for x in r.get("gruppi") or []}]
        return out

    # ------------------------------------------------ gruppi
    def crea_gruppo(self, nome: str, descrizione: str, membri: list, login: str) -> str:
        nome = nome_gruppo_valido(nome)
        with self._lock:
            d = self.leggi()
            if nome.lower() in {n.lower() for n in d["gruppi"]}:
                raise ErrorePermessi(f"Il gruppo {nome} esiste già.")
            d["gruppi"][nome] = dict(descrizione=(descrizione or "").strip(), membri=list(membri))
            self._scrivi(d)
        self._annota(login, f"gruppo {nome}", "creato", "", _testo(membri) or "(nessun membro)", descrizione or "")
        return nome

    def salva_gruppo(self, nome: str, nuovo_nome: str, descrizione: str, membri: list, login: str) -> list[str]:
        """Rinomina (anche nei reparti e negli strumenti), descrizione, membri. Restituisce i campi cambiati."""
        nuovo_nome = nome_gruppo_valido(nuovo_nome)
        descrizione = (descrizione or "").strip()
        cambi = []
        with self._lock:
            d = self.leggi()
            vecchio = self._nome_esatto(d["gruppi"], nome)
            if vecchio not in d["gruppi"]:
                raise ErrorePermessi(f"Il gruppo {nome} non esiste più.")
            g = d["gruppi"][vecchio]
            if nuovo_nome != vecchio:
                if nuovo_nome.lower() != vecchio.lower() and nuovo_nome.lower() in {n.lower() for n in d["gruppi"]}:
                    raise ErrorePermessi(f"Il gruppo {nuovo_nome} esiste già.")
                d["gruppi"] = {(nuovo_nome if n == vecchio else n): v for n, v in d["gruppi"].items()}
                for rid, lst in d["reparti"].items():
                    d["reparti"][rid] = [nuovo_nome if x == vecchio else x for x in lst]
                for r in d["strumenti"].values():
                    r["gruppi"] = [nuovo_nome if x == vecchio else x for x in r.get("gruppi") or []]
                cambi.append(("nome", vecchio, nuovo_nome))
            if descrizione != g.get("descrizione", ""):
                cambi.append(("descrizione", g.get("descrizione", ""), descrizione))
                g["descrizione"] = descrizione
            if not _uguali(g.get("membri"), membri):
                cambi.append(("membri", list(g.get("membri") or []), list(membri)))
                g["membri"] = list(membri)
            if cambi:
                self._scrivi(d)
        for campo, prima, dopo in cambi:
            self._annota(login, f"gruppo {nuovo_nome}", campo, _testo(prima), _testo(dopo))
        return [c for c, _, _ in cambi]

    def elimina_gruppo(self, nome: str, login: str, conferma: bool = False) -> list[str]:
        """Elimina il gruppo. Se è usato, senza `conferma` solleva ErrorePermessi con l'elenco; con `conferma`
        lo toglie anche da reparti e strumenti. Restituisce dove era usato."""
        with self._lock:
            d = self.leggi()
            esatto = self._nome_esatto(d["gruppi"], nome)
            if esatto not in d["gruppi"]:
                raise ErrorePermessi(f"Il gruppo {nome} non esiste più.")
            usato = self.dove_usato(esatto, d)
            if usato and not conferma:
                raise ErrorePermessi(f"Il gruppo {esatto} è usato in: " + "; ".join(usato)
                                     + ". Confermare l'eliminazione per toglierlo anche da lì.")
            membri = d["gruppi"].pop(esatto).get("membri") or []
            for rid, lst in d["reparti"].items():
                d["reparti"][rid] = [x for x in lst if x != esatto]
            for r in d["strumenti"].values():
                r["gruppi"] = [x for x in r.get("gruppi") or [] if x != esatto]
            self._scrivi(d)
        self._annota(login, f"gruppo {esatto}", "eliminato", _testo(membri) or "(nessun membro)", "",
                     ("era usato in: " + "; ".join(usato)) if usato else "")
        return usato

    # ------------------------------------------------ reparti e strumenti
    def _gruppi_esistenti(self, d: dict, nomi: list) -> list[str]:
        ignoti = [n for n in nomi if n.lower() not in {x.lower() for x in d["gruppi"]}]
        if ignoti:
            raise ErrorePermessi("Gruppo inesistente: " + ", ".join(ignoti))
        return [self._nome_esatto(d["gruppi"], n) for n in nomi]

    def salva_reparto(self, id_reparto: str, gruppi: list, login: str) -> bool:
        if id_reparto not in {r["id"] for r in self.reparti_cfg}:
            raise ErrorePermessi(f"Reparto sconosciuto: {id_reparto}")
        with self._lock:
            d = self.leggi()
            gruppi = self._gruppi_esistenti(d, gruppi)
            prima = d["reparti"].get(id_reparto, [])
            if _uguali(prima, gruppi):
                return False
            d["reparti"][id_reparto] = gruppi
            self._scrivi(d)
        self._annota(login, f"reparto {id_reparto}", "gruppi", _testo(prima), _testo(gruppi))
        return True

    def salva_strumento(self, id_strumento: str, valori: dict, login: str) -> list[str]:
        """`valori`: reparti, sezioni, gruppi, utenti. Restituisce i campi cambiati."""
        if id_strumento not in self.ids_strumenti:
            raise ErrorePermessi(f"Strumento sconosciuto: {id_strumento}")
        ids = {r["id"] for r in self.reparti_cfg}
        ignoti = [x for x in valori["reparti"] + valori["sezioni"] if x not in ids]
        if ignoti:
            raise ErrorePermessi("Reparto sconosciuto: " + ", ".join(ignoti))
        if not valori["sezioni"]:
            raise ErrorePermessi("Scegliere almeno una sezione della pagina iniziale dove far comparire lo strumento.")
        cambi = []
        with self._lock:
            d = self.leggi()
            nuovo = dict(valori, gruppi=self._gruppi_esistenti(d, valori["gruppi"]))
            r = d["strumenti"].setdefault(id_strumento, dict(reparti=[], sezioni=[], gruppi=[], utenti=[]))
            for campo in ("reparti", "sezioni", "gruppi", "utenti"):
                if not _uguali(r.get(campo), nuovo[campo]):
                    cambi.append((campo, list(r.get(campo) or []), nuovo[campo]))
                    r[campo] = list(nuovo[campo])
            if cambi:
                self._scrivi(d)
        for campo, prima, dopo in cambi:
            self._annota(login, f"strumento {id_strumento}", campo, _testo(prima), _testo(dopo))
        return [c for c, _, _ in cambi]

    # ------------------------------------------------ copia di sicurezza
    def esporta(self, login: str) -> bytes:
        d = self.leggi()
        d["esportato"] = dict(il=_adesso(), da=login)
        return json.dumps(d, ensure_ascii=False, indent=2).encode("utf-8")

    def importa(self, contenuto: bytes, login: str) -> dict:
        """Sostituisce tutto con un file esportato, dopo averlo controllato. Restituisce i conteggi."""
        try:
            d = json.loads(contenuto.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            raise ErrorePermessi(f"Il file non è un'esportazione dei permessi ({e}).") from e
        if not isinstance(d, dict) or d.get("versione") != VERSIONE:
            raise ErrorePermessi("Il file non è un'esportazione dei permessi di questa versione del portale.")
        try:
            gruppi = {nome_gruppo_valido(n): dict(descrizione=str((g or {}).get("descrizione") or ""),
                                                  membri=utenti_validi((g or {}).get("membri") or [], self.dominio))
                      for n, g in (d.get("gruppi") or {}).items()}
            pulito = dict(versione=VERSIONE, gruppi=gruppi, reparti={}, strumenti={})
            ids = {r["id"] for r in self.reparti_cfg}
            for rid, lst in (d.get("reparti") or {}).items():
                if rid in ids:
                    pulito["reparti"][rid] = self._gruppi_esistenti(pulito, list(lst or []))
            for sid, r in (d.get("strumenti") or {}).items():
                if sid not in self.ids_strumenti:
                    continue
                rep = [x for x in r.get("reparti") or [] if x in ids]
                pulito["strumenti"][sid] = dict(reparti=rep, sezioni=[x for x in r.get("sezioni") or [] if x in ids] or rep,
                                                gruppi=self._gruppi_esistenti(pulito, list(r.get("gruppi") or [])),
                                                utenti=utenti_validi(r.get("utenti") or [], self.dominio))
        except (AttributeError, TypeError) as e:
            raise ErrorePermessi(f"Il file non ha la forma di un'esportazione dei permessi ({e}).") from e
        with self._lock:
            self._scrivi(pulito)
        da = d.get("esportato") or {}
        self._annota(login, "permessi", "importati", "", f"{len(gruppi)} gruppi",
                     f"file esportato da {da.get('da', '?')} il {da.get('il', '?')}")
        return dict(gruppi=len(gruppi), strumenti=len(pulito["strumenti"]))

    def _annota(self, login, voce, campo, prima, dopo, nota=""):
        if self.registro is not None:
            self.registro.scrivi_modifica(login, voce, campo, prima or "", dopo or "", nota)
