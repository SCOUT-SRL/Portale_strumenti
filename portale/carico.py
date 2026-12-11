"""
Carico di Atelier-srv prima e durante le letture pesanti
========================================================
Regola (2026-10-30, dopo che una batteria di report aveva bloccato la fatturazione): una lettura pesante
non parte se il gestionale è sotto sforzo e si ferma da sola se lo diventa. Stessi criteri degli script di
Business (Restart/Business/business/carico.py), riscritti qui per il portale.

Si leggono solo le DMV, con l'utenza di monitoraggio (sola lettura + VIEW SERVER STATE) della sezione
`database_monitoring` di shared/secrets.yaml. Senza controllo non si lancia niente.

- prima di partire: media della CPU degli ultimi minuti, coda della CPU, richieste bloccate (da almeno
  BLOCCO_MIN_MS, o da una nostra lettura) o in attesa di memoria, altre nostre query (utenze scout_) in corso. Se c'è un motivo di stop si aspetta e si riprova
  (ATTESA_RIPROVA_S) fino a ATTESA_MASSIMA_S, poi si rinuncia con un messaggio;
- durante: ultima lettura della CPU, ogni 15 s in orario d'ufficio (07:30-18:00) e ogni 60 s fuori; al primo
  motivo di stop la query viene annullata sul server.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, time as ora

CPU_STOP, CPU_ATTENZIONE = 70, 50
ATTESE_DA_STOP = {"RESOURCE_SEMAPHORE"}
UFFICIO = (ora(7, 30), ora(18, 0))
OGNI_UFFICIO_S, OGNI_FUORI_S = 15, 60
ATTESA_RIPROVA_S, ATTESA_MASSIMA_S = 30, 600


class GestionaleOccupato(RuntimeError):
    """Lettura non partita o fermata perché il gestionale era sotto sforzo (messaggio per l'utente).
    `durante`: fermata mentre era in corso (si può ritentare)."""

    def __init__(self, messaggio: str, durante: bool = False):
        super().__init__(messaggio)
        self.durante = durante


RIPROVE_MAX = 5                 # nuovi tentativi dopo una lettura fermata (10/12/2026, richiesta utente)


SQL_CPU = """
SELECT TOP 5 record.value('(./Record/SchedulerMonitorEvent/SystemHealth/ProcessUtilization)[1]', 'int')
FROM (SELECT CONVERT(xml, record) AS record, timestamp FROM sys.dm_os_ring_buffers
      WHERE ring_buffer_type = N'RING_BUFFER_SCHEDULER_MONITOR' AND record LIKE N'%<SystemHealth>%') x
ORDER BY timestamp DESC"""
SQL_CODA = "SELECT SUM(runnable_tasks_count), COUNT(*) FROM sys.dm_os_schedulers WHERE status = 'VISIBLE ONLINE'"
SQL_RICHIESTE = """
SELECT s.login_name, r.wait_type, r.blocking_session_id, r.wait_time, b.login_name, r.session_id
FROM sys.dm_exec_requests r JOIN sys.dm_exec_sessions s ON s.session_id = r.session_id
LEFT JOIN sys.dm_exec_sessions b ON b.session_id = r.blocking_session_id
WHERE s.is_user_process = 1 AND r.session_id <> @@SPID"""
# Un blocco ferma la lettura solo se dura (le attese brevi tra le operazioni di Atelier sono normali) o se a
# bloccare è una nostra lettura (utenza scout_): decisione dell'utente del 10/12/2026, dopo le letture di 12 minuti
# del Prospetto saldi fermate da blocchi di pochi secondi.
BLOCCO_MIN_MS = 10_000


def stato_da_cursore(cur) -> dict:
    """CPU di SQL Server (ultimi 5 minuti, la prima è la più recente), coda, richieste attive."""
    cur.execute(SQL_CPU)
    cpu = [r[0] for r in cur.fetchall() if r[0] is not None]
    cur.execute(SQL_CODA)
    in_coda, cpu_logiche = cur.fetchone()
    cur.execute(SQL_RICHIESTE)
    richieste = [dict(login=r[0] or "", attesa=r[1], bloccata_da=r[2], attesa_ms=int(r[3] or 0),
                      bloccante=r[4] or "", sessione=r[5]) for r in cur.fetchall()]
    return dict(cpu=cpu, in_coda=int(in_coda or 0), cpu_logiche=int(cpu_logiche or 1), richieste=richieste)


def _nostra(login: str) -> bool:
    return login.lower().startswith("scout_")


def motivi_stop(s: dict, durante: bool) -> list:
    """Motivi per non partire (durante=False) o per fermare la nostra query (durante=True)."""
    stop = []
    cpu = s["cpu"]
    valore = (cpu[0] if durante else sum(cpu) / len(cpu)) if cpu else 0
    if valore >= CPU_STOP:
        stop.append(f"CPU del gestionale al {valore:.0f}%")
    if s["in_coda"] > s["cpu_logiche"]:
        stop.append(f"{s['in_coda']} attività in coda per la CPU")
    bloccate = [r for r in s["richieste"]
                if r["bloccata_da"] and r["bloccata_da"] != r.get("sessione")]     # non le attese tra i thread
    da_noi = [r for r in bloccate if _nostra(r.get("bloccante", ""))]
    lunghe = [r for r in bloccate if r not in da_noi and r.get("attesa_ms", 0) >= BLOCCO_MIN_MS]
    if da_noi:
        stop.append(f"{len(da_noi)} richieste bloccate dalle nostre letture")
    if lunghe:
        stop.append(f"{len(lunghe)} richieste bloccate da più di {BLOCCO_MIN_MS // 1000} secondi")
    memoria = [r for r in s["richieste"] if r["attesa"] in ATTESE_DA_STOP]
    if memoria:
        stop.append(f"{len(memoria)} richieste in attesa di memoria")
    if not durante:
        nostre = [r for r in s["richieste"] if _nostra(r["login"])]
        if nostre:
            stop.append(f"{len(nostre)} altre letture dei nostri strumenti in corso")
    return stop


def intervallo(adesso: datetime) -> int:
    return OGNI_UFFICIO_S if UFFICIO[0] <= adesso.time() < UFFICIO[1] else OGNI_FUORI_S


class Sorveglianza:
    """`leggi_stato()` restituisce lo stato del server (stato_da_cursore). Se la lettura non riesce, si
    considera un motivo di stop: senza controllo non si parte."""

    def __init__(self, leggi_stato, adesso=datetime.now, dormi=time.sleep,
                 attesa_riprova_s=ATTESA_RIPROVA_S, attesa_massima_s=ATTESA_MASSIMA_S, ogni_s=None):
        self._leggi = leggi_stato
        self.adesso = adesso
        self.dormi = dormi
        self.attesa_riprova_s = attesa_riprova_s
        self.attesa_massima_s = attesa_massima_s
        self.ogni_s = ogni_s              # intervallo fisso dei controlli durante la lettura (test)

    def controlla(self, durante: bool) -> list:
        try:
            return motivi_stop(self._leggi(), durante)
        except Exception as e:  # noqa: BLE001 - controllo non disponibile = non si parte / si ferma
            return [f"controllo del carico non disponibile ({type(e).__name__})"]

    def attendi_via_libera(self, passo=lambda testo: None) -> None:
        """Ritorna quando si può partire; GestionaleOccupato se dopo l'attesa massima non si può ancora."""
        attesi = 0
        while True:
            stop = self.controlla(durante=False)
            if not stop:
                return
            if attesi >= self.attesa_massima_s:
                raise GestionaleOccupato("Il gestionale è sotto sforzo da più di "
                                         f"{self.attesa_massima_s // 60} minuti ({'; '.join(stop)}): "
                                         "lettura non avviata. Riprovare più tardi.")
            passo(f"Gestionale occupato ({'; '.join(stop)}): nuovo controllo tra {self.attesa_riprova_s} secondi")
            self.dormi(self.attesa_riprova_s)
            attesi += self.attesa_riprova_s

    def esegui(self, lettura, annulla, passo=lambda testo: None,
               messaggio="Lettura dal gestionale, sotto controllo del carico"):
        """Esegue `lettura()` in un thread e la sorveglia: al primo motivo di stop chiama `annulla()` (che
        annulla la query sul server) e solleva GestionaleOccupato. Restituisce il risultato della lettura."""
        self.attendi_via_libera(passo)
        passo(messaggio)
        esito = {}

        def corri():
            try:
                esito["valore"] = lettura()
            except BaseException as e:  # noqa: BLE001 - si rilancia nel thread principale
                esito["errore"] = e

        th = threading.Thread(target=corri, name="lettura-sorvegliata", daemon=True)
        th.start()
        while True:
            th.join(self.ogni_s or intervallo(self.adesso()))
            if not th.is_alive():
                break
            stop = self.controlla(durante=True)
            if stop:
                annulla()
                th.join(60)
                raise GestionaleOccupato(f"Lettura fermata perché il gestionale è sotto sforzo ({'; '.join(stop)}). "
                                         "Riprovare più tardi.", durante=True)
        if "errore" in esito:
            raise esito["errore"]
        return esito["valore"]

    def esegui_con_riprova(self, prepara, passo=lambda testo: None,
                           messaggio="Lettura dal gestionale, sotto controllo del carico", riprove=RIPROVE_MAX):
        """Come `esegui`, ma se la lettura viene fermata mentre è in corso aspetta `attesa_riprova_s` e la rifà,
        fino a `riprove` volte. `prepara()` apre una connessione nuova e restituisce (lettura, annulla, chiudi)."""
        for tentativo in range(riprove + 1):
            lettura, annulla, chiudi = prepara()
            try:
                return self.esegui(lettura, annulla, passo, messaggio)
            except GestionaleOccupato as e:
                if not e.durante:
                    raise
                motivo = str(e).split(" Riprovare")[0]
                if tentativo >= riprove:
                    raise GestionaleOccupato(f"{motivo} Fermata {tentativo + 1} volte di seguito. Riprovare più "
                                             "tardi.", durante=True) from e
                passo(f"{motivo} Nuovo tentativo tra {self.attesa_riprova_s} secondi "
                      f"({tentativo + 1} di {riprove})")
                self.dormi(self.attesa_riprova_s)
            finally:
                chiudi()


def sorveglianza_da_config(cfg: dict) -> Sorveglianza | None:
    """Sorveglianza con l'utenza di `database_monitoring` (shared/secrets.yaml); None se manca la sezione."""
    db = cfg.get("database_monitoring")
    if not db or not db.get("user"):
        return None
    stato = {"cn": None}
    lock = threading.Lock()

    def leggi_stato():
        import pyodbc
        with lock:
            for tentativo in (1, 2):
                try:
                    if stato["cn"] is None:
                        stato["cn"] = pyodbc.connect(
                            f"DRIVER={{{db.get('driver', 'ODBC Driver 18 for SQL Server')}}};SERVER={db['server']};"
                            f"DATABASE={db.get('connection_db', 'master')};UID={db['user']};PWD={db['password']};"
                            "TrustServerCertificate=yes;APP=Portale_strumenti_carico", readonly=True, timeout=10)
                    return stato_da_cursore(stato["cn"].cursor())
                except Exception:  # noqa: BLE001 - connessione caduta: si riapre una volta
                    stato["cn"] = None
                    if tentativo == 2:
                        raise
        return None

    return Sorveglianza(leggi_stato)
