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


def _t(v) -> str:
    return "" if v is None else str(v).strip()


class FonteGestionale:
    """Anagrafica e foto dal gestionale. `connetti()` restituisce una connessione pyodbc."""

    def __init__(self, connetti):
        self._connetti = connetti

    def _leggi(self, sql: str, parametri: tuple = ()):
        cn = self._connetti()
        try:
            cn.timeout = TIMEOUT_S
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
