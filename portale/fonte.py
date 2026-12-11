"""
Letture dal gestionale, in sola lettura
=======================================
Connessione con l'utenza di sola lettura di `shared/secrets.yaml` (sezione `database`), mai
credenziali nel codice. Tutte le query con WITH(NOLOCK) o tramite le funzioni di Viste_di_servizio.
"""

from __future__ import annotations

TIMEOUT_S = 120
BLOCCO = 500                     # codici per chiamata: la lista passa come un solo parametro di testo

SQL_DATI = "SELECT * FROM Viste_di_servizio.dbo.GetDataByArticleKeys(?)"
SQL_FOTO_VARIANTI = "SELECT ModelloVariante, Pathname FROM Viste_di_servizio.dbo.GetDatiVariantiByRfNome(?)"

# Codici senza foto e senza anagrafica, trattati come Modello (macro Info_Articoli_con_Foto, 11/2026):
# prima le foto del Modello (P0 prima di P), poi quelle delle varianti (solo P0, escluse le _n_P/_n_D).
# Il codice vale anche con il trattino finale (MD_CODICE = codice + '-'). Al massimo 20 candidati per codice.
SQL_FOTO_MODELLI = """
WITH K AS (
    SELECT DISTINCT LTRIM(RTRIM(value)) AS Chiave
    FROM STRING_SPLIT(CAST(? AS nvarchar(max)), CHAR(9))
    WHERE LTRIM(RTRIM(value)) <> ''
), C AS (
    SELECT K.Chiave, R.RF_RIFERIMENTO AS Pathname, 'MODELLO' AS Fonte,
           CASE WHEN M.MD_CODICE = K.Chiave THEN 0 ELSE 1 END AS PrioCodice, 0 AS PrioFonte,
           CASE WHEN M.MD_CANCELLATO = 0 THEN 0 ELSE 1 END AS PrioCancellato,
           CASE WHEN R.RF_TIPO = 'P0' THEN 0 ELSE 1 END AS PrioTipo,
           CAST(N'' AS nvarchar(100)) AS Variante, R.RF_ID AS Id
    FROM K
    INNER JOIN at98db.dbo.Modelli M WITH(NOLOCK) ON M.MD_CODICE IN (K.Chiave, K.Chiave + '-')
    INNER JOIN at98db.dbo.Riferimenti R WITH(NOLOCK) ON R.RF_TABELLA = 'MODELLI' AND R.RF_RECORD_ID = M.MD_ID
    WHERE R.RF_CANCELLATO = 0 AND R.RF_TIPO IN ('P0', 'P')
      AND LTRIM(RTRIM(ISNULL(R.RF_RIFERIMENTO, ''))) <> ''
    UNION ALL
    SELECT K.Chiave, R.RF_RIFERIMENTO, 'VARIANTE',
           CASE WHEN A.MD_CODICE = K.Chiave THEN 0 ELSE 1 END, 1, 0, 0, A.VA_CODICE, R.RF_ID
    FROM K
    INNER JOIN at98db.dbo.Articoli A WITH(NOLOCK) ON A.MD_CODICE IN (K.Chiave, K.Chiave + '-')
    INNER JOIN at98db.dbo.Varianti V WITH(NOLOCK) ON V.VA_ID = A.VA_ID
    INNER JOIN at98db.dbo.Riferimenti R WITH(NOLOCK) ON R.RF_TABELLA = 'ARTICOLI' AND R.RF_RECORD_ID = A.VA_ID
    WHERE V.VA_CANCELLATO = 0 AND R.RF_CANCELLATO = 0
      AND R.RF_NOME <> '' AND R.RF_TIPO = 'P0'
      AND R.RF_RIFERIMENTO NOT LIKE '%_[0-9]_P.jpg'
      AND R.RF_RIFERIMENTO NOT LIKE '%_[0-9]_D.jpg'
), Z AS (
    SELECT C.*, ROW_NUMBER() OVER (PARTITION BY C.Chiave
           ORDER BY C.PrioCodice, C.PrioFonte, C.PrioCancellato, C.PrioTipo, C.Variante, C.Id) AS Rn
    FROM C
)
SELECT Chiave, Pathname, Fonte FROM Z WHERE Rn <= 20 ORDER BY Chiave, Rn
"""


SQL_ESISTENZE_CAPIENZA = "SELECT * FROM Viste_di_servizio.dbo.Controllo_capienza_espositiva_Ver_2"
TIMEOUT_ESISTENZE_CAPIENZA_S = 900
# Vista della macro Liste_di_prelievo_splittate (ver. 1.0): la macro legge proprio quella "per_prove"
# (modificata il 13/12/2024; la Liste_di_prelievo_per_split del 25/01/2024 ha in più TE_NDOC). Definizione
# non leggibile con scout_readonly.
VISTA_LISTE_SPLIT = "Liste_di_prelievo_per_split_prelievi_per_prove"
TIMEOUT_LISTE_SPLIT_S = 600
# Vista del Prospetto saldi (prima letta da sincronizza_saldi.py): una riga per ModelloVariante con anagrafica,
# esistenze, ordinato e vendite. 85 s e 11.973 righe il 10/11/2026; 738 s e 11.992 righe il 10/12/2026 alle 14:30
# (nessuna richiesta bloccata durante la lettura: tempo della vista, da indagare). Vista ottimizzata dall'utente il
# 10/12/2026 (Prospetto_esistenze_per_saldi_Roberta/modifica_vista_2026-12_ottimizzazione.sql): 235 s alle 17:00.
SQL_PROSPETTO_ESISTENZE = "SELECT * FROM Viste_di_servizio.dbo.Prospetto_Esistenze"
TIMEOUT_PROSPETTO_ESISTENZE_S = 1800


def _t(v) -> str:
    return "" if v is None else str(v).strip()


class FonteGestionale:
    """Anagrafica e foto dal gestionale. `connetti()` restituisce una connessione pyodbc."""

    def __init__(self, connetti):
        self._connetti = connetti

    def _leggi(self, sql: str, parametri: tuple = (), timeout: int = TIMEOUT_S):
        cn = self._connetti()
        try:
            cn.timeout = timeout
            cur = cn.cursor()
            cur.execute(sql, parametri)
            nomi = [d[0] for d in cur.description]
            return [dict(zip(nomi, r)) for r in cur.fetchall()]
        finally:
            cn.close()

    @staticmethod
    def _blocchi(codici, sep=","):
        codici = list(codici)
        for i in range(0, len(codici), BLOCCO):
            yield sep.join(codici[i:i + BLOCCO])

    def dati_articoli(self, codici, per_modello_variante: bool) -> dict:
        """codice -> {CAMPO: valore}, campi col nome d'intestazione (maiuscolo, senza spazi).
        Il codice è Modello+Variante se `per_modello_variante`, altrimenti ModelloVariante."""
        out = {}
        for parte in self._blocchi(codici):
            for r in self._leggi(SQL_DATI, (parte,)):
                if len(r) <= 1:
                    continue
                k = (_t(r.get("Modello")) + _t(r.get("Variante"))) if per_modello_variante else _t(r.get("ModelloVariante"))
                if k and k not in out:
                    out[k] = {str(n).upper().replace(" ", ""): v for n, v in r.items()}
        return out

    def foto_varianti(self, codici) -> dict:
        """ModelloVariante -> percorso della foto. La funzione spezza l'elenco sulle virgole."""
        out = {}
        for parte in self._blocchi([c for c in codici if "," not in c]):
            for r in self._leggi(SQL_FOTO_VARIANTI, (parte,)):
                k, p = _t(r.get("ModelloVariante")), _t(r.get("Pathname"))
                if k and p and k not in out:
                    out[k] = p
        return out

    def esistenze_capienza(self, sorveglianza=None, passo=lambda testo: None) -> list:
        """Righe della vista della macro Controllo_capienza_espositiva_Ver3: una per negozio e ModelloVariante
        con Categoria, Stagione (NEW/OLD), BrandSuper, Esistenza (pezzi) e Conteggio (referenze: 1 o 0,5).
        Pesante (67 s il 01/12/2026): parte solo col via libera del controllo del carico e viene annullata
        sul server se il gestionale va sotto sforzo (portale/carico.py). Senza controllo non parte."""
        return self._leggi_pesante(SQL_ESISTENZE_CAPIENZA, TIMEOUT_ESISTENZE_CAPIENZA_S, sorveglianza, passo,
                                   "Lettura delle esistenze dal gestionale, sotto controllo del carico "
                                   "(di solito uno o due minuti)")

    def liste_prelievo_split(self, sorveglianza=None, passo=lambda testo: None) -> list:
        """Righe della vista della macro Liste_di_prelievo_splittate: Lista (nome del file), Ubicazione1,
        ModelloVariante, Taglia, MM_QTA. 5 s e 3.953 righe il 09/12/2026: si legge comunque col controllo del
        carico."""
        return self._leggi_pesante(
            f"SELECT Lista, Ubicazione1, ModelloVariante, Taglia, MM_QTA FROM Viste_di_servizio.dbo.{VISTA_LISTE_SPLIT}",
            TIMEOUT_LISTE_SPLIT_S, sorveglianza, passo,
            "Lettura delle liste di prelievo dal gestionale, sotto controllo del carico (pochi secondi)")

    def prospetto_esistenze(self, sorveglianza=None, passo=lambda testo: None) -> list:
        """Righe della vista Prospetto_Esistenze (FILE DEI SALDI), col controllo del carico."""
        return self._leggi_pesante(SQL_PROSPETTO_ESISTENZE, TIMEOUT_PROSPETTO_ESISTENZE_S, sorveglianza, passo,
                                   "Lettura del prospetto esistenze dal gestionale, sotto controllo del carico "
                                   "(di solito 4-6 minuti)")

    def _leggi_pesante(self, sql: str, timeout: int, sorveglianza, passo, messaggio: str) -> list:
        """Lettura che parte solo col via libera del controllo del carico e viene annullata sul server se il
        gestionale va sotto sforzo (portale/carico.py); annullata, si rifà dopo 30 s fino a RIPROVE_MAX volte,
        con il file dell'utente già caricato. Senza controllo non parte."""
        from portale.carico import GestionaleOccupato
        if sorveglianza is None:
            raise GestionaleOccupato("Controllo del carico del gestionale non configurato (sezione "
                                     "database_monitoring di shared/secrets.yaml): lettura non avviata. Avvisare l'IT.")
        def prepara():
            """Connessione nuova a ogni tentativo: dopo l'annullamento la vecchia non si riusa."""
            cn = self._connetti()
            cn.timeout = timeout
            cur = cn.cursor()

            def lettura():
                cur.execute(sql)
                nomi = [d[0] for d in cur.description]
                return [dict(zip(nomi, r)) for r in cur.fetchall()]

            return lettura, cur.cancel, cn.close

        return sorveglianza.esegui_con_riprova(prepara, passo, messaggio)

    def tabelle_taglie(self) -> dict:
        """Sigla della tabella taglie -> taglie nell'ordine delle colonne (posizione 1 = prima taglia).
        Regola verificata il 01/12/2026 sulla TabelleTaglie.xls usata dalla macro Crea_file_atecodtag: taglie
        NON cancellate in ordine di TR_ORDINE (31 tabelle su 35 identiche; le altre 4 cambiate nel gestionale
        dopo il 2023 e rimaste vecchie nella copia locale)."""
        out: dict = {}
        for r in self._leggi(
                "SELECT T.ta_sigla AS sigla, R.TR_DES AS taglia FROM at98db.dbo.Taglie T WITH(NOLOCK) "
                "JOIN at98db.dbo.Taglie_righe R WITH(NOLOCK) ON R.TR_ID_TAGLIE = T.TA_ID "
                "WHERE R.TR_CANCELLATO = 0 ORDER BY T.ta_sigla, R.TR_ORDINE, R.TR_ID"):
            sigla = _t(r["sigla"])
            if sigla:
                out.setdefault(sigla, []).append(_t(r["taglia"]))
        return out

    def nomi_negozi(self, ids) -> set:
        """Nomi (NE_DES) dei negozi con questi NE_ID: servono per escludere quelli di servizio e gli altri
        della lista di config_shared quando una vista restituisce solo il nome."""
        ids = [int(i) for i in ids]
        if not ids:
            return set()
        segnaposto = ",".join("?" * len(ids))
        return {_t(r["NE_DES"]) for r in self._leggi(
            f"SELECT NE_DES FROM at98db.dbo.Negozi WITH(NOLOCK) WHERE NE_ID IN ({segnaposto})", tuple(ids))}

    def foto_modelli(self, codici) -> dict:
        """codice -> [(percorso, 'MODELLO'|'VARIANTE'), ...] in ordine di priorità."""
        out: dict = {}
        for parte in self._blocchi(codici, "\t"):
            for r in self._leggi(SQL_FOTO_MODELLI, (parte,)):
                k, p = _t(r.get("Chiave")), _t(r.get("Pathname"))
                if k and p:
                    out.setdefault(k, []).append((p, _t(r.get("Fonte"))))
        return out


def connessione_da_config(db: dict, app_name: str = "Portale_strumenti"):
    def connetti():
        import pyodbc
        return pyodbc.connect(
            f"DRIVER={{{db['driver']}}};SERVER={db['server']};DATABASE=Viste_di_servizio;"
            f"UID={db['user']};PWD={db['password']};TrustServerCertificate=yes;APP={app_name}",
            readonly=True, timeout=30)
    return connetti
