# Portale strumenti

Strumenti web al posto delle macro Excel dei colleghi, divisi per reparto e visibili in base ai gruppi AD.
Nasce dal censimento delle macro della sede (`Varie/Macro_resoconto_per_postazione`, catalogo del
01/12/2026): 16 macro da portare nel portale. **Ogni strumento si rifà da zero**, senza appoggiarsi ai
tool già esistenti che fanno cose simili (decisione del 01/12/2026).

- Flask + Waitress, porta **8123**, su mexal-srv (`E:\Apps\PortaleStrumenti`, servizio `PortaleStrumenti`).
- Accesso con l'utente Windows (Negotiate/Kerberos, servizio come LocalSystem), nessuna password.
- Gestionale in **sola lettura** con l'utenza di `shared/secrets.yaml`; nessuna credenziale nel codice.

## Reparti e permessi (`config.yaml`)

Uno strumento si vede se l'utente è tra gli `amministratori`, oppure è in un gruppo AD di uno dei
reparti dello strumento, oppure è in un gruppo/utente indicato per quello strumento.

| Reparto | Gruppo AD proposto |
|---|---|
| Prodotto | `Portale_Prodotto` |
| Ordini marca | `Portale_Ordini_marca` |
| Distribuzione e spostamenti | `Portale_Distribuzione` |
| Visual e negozi | `Portale_Visual` |
| Logistica | `Portale_Logistica` |
| B2B | `Portale_B2B` |
| Amministrazione e e-commerce | `Portale_Amministrazione` |

I gruppi li crea l'IT. Si leggono all'accesso (NetUserGetGroups sul controller di dominio): contano
i **membri diretti**, i gruppi annidati non si leggono. Dopo una modifica dei gruppi l'utente la vede
alla sessione successiva (chiudendo il browser, o al più dopo 10 ore).

Il **registro d'uso** (`/registro`, solo amministratori) dice chi ha usato quale strumento, su quale
file, con che esito e in quanto tempo.

## Strumenti

| Strumento | Sostituisce | Reparti | Stato |
|---|---|---|---|
| Info articoli e foto | Info_Articoli_con_Foto (anche `_in_colonna`, Inserisci_Foto_in_colonna), Inserisci_Foto_sotto_Varianti, Separa_Blocchi_Articoli | Prodotto, Ordini marca | 0.1.1, da provare |

### Info articoli e foto

Carichi il file → anteprima (foglio, riga d'intestazione, colonne che verranno compilate, avvisi) →
elabora → scarichi il file con lo stesso nome. Regole prese dalle macro (versione di novembre 2026, la
più completa, più la larghezza minima della colonna FOTO della 1.2 di luglio 2025):

- intestazione: prima riga (tra le prime 30, colonne A:AZ) con MODELLO, altrimenti MODELLOVARIANTE
  (spazi e maiuscole non contano). Codice: MODELLO+VARIANTE, altrimenti MODELLOVARIANTE, altrimenti MODELLO;
- compila le colonne che si chiamano come un campo di `Viste_di_servizio.dbo.GetDataByArticleKeys`
  (tranne quelle del codice): MODELLOVARIANTE, MODELLO, VARIANTE, SIGLASTAGIONE, STAGIONE, BRAND,
  GRUPPO, SETTORE, DESCRIZIONEMODELLO, DESCRIZIONE, COLORE, TESSUTO, TABTAGLIA, TIPOLOGIATAGLIA,
  ACQUISTOLORDO, VENDITA, VALUE;
- foto (decisione del 01/12/2026: un solo strumento): **con la colonna FOTO** la compila (foto alta
  3,4 cm, larga al massimo 3,9 cm, al centro della cella, righe alte 100 punti, colonna larga almeno 15);
  **senza**, chiede se mettere le foto sotto ogni blocco di righe con lo stesso codice (almeno 8 righe
  vuote fra i blocchi, foto alta 7 righe nella colonna del codice). Senza intestazione il codice si
  legge dalla colonna A, come Inserisci_Foto_sotto_Varianti;
- foto del codice: quella della variante (`GetDatiVariantiByRfNome`); i codici senza foto e senza
  anagrafica si trattano come Modello: foto del Modello, altrimenti della prima variante;
- foto ancorate "sposta e ridimensiona con le celle" (seguono ordinamenti e filtri) e salvate al
  doppio della misura a video: file leggeri (40 foto ≈ 360 KB).

Differenze rispetto alle macro, volute o inevitabili:
- non chiede la password SQL e non serve nulla sul PC;
- il file non si modifica sul posto: si scarica quello elaborato;
- immagini, grafici e tabelle pivot **già presenti** nel file non vengono riscritti (limite di
  openpyxl): l'anteprima lo segnala prima di elaborare;
- file `.xls` (Excel 97-2003) accettati dalla 0.1.1: si convertono (`portale/xls.py`, con xlrd) e si
  scaricano come `.xlsx` con lo stesso nome. Si conservano valori, date, formati dei numeri, caratteri,
  colori di sfondo, allineamento, larghezze, altezze e celle unite; non bordi, formule (resta il valore),
  immagini e commenti. Un ".xls" che in realtà è HTML o testo dà un messaggio chiaro;
- codici con la virgola senza anagrafica e foto: le funzioni del gestionale spezzano l'elenco sulle virgole.

Prova reale del 01/12/2026 (40 articoli recenti): colonna FOTO 3,4 s, 40 foto; foto sotto 1,0 s.

## Test

```powershell
python -m pytest -q             # veloci, dati finti (48 test; tests/dati/elenco_97.xls salvato da Excel)
python -m pytest -q --db        # più le letture vere dal gestionale, sola lettura (4 test)
```

## Prova sul PC di sviluppo

```powershell
python main.py --host 127.0.0.1 --prova-utente gvalente     # http://127.0.0.1:8123, gruppi AD veri
```

## Installazione su mexal-srv

1. Dal PC di sviluppo: `powershell -File deploy\pubblica.ps1` (copia in `\\mexal-srv\e$\Apps\PortaleStrumenti`,
   `shared\secrets.yaml` solo se manca).
2. Sul server, come amministratore: `deploy\installa_servizio.bat` (prima volta) oppure riavvio del
   servizio `PortaleStrumenti` (aggiornamenti).
3. Controllo: `http://mexal-srv:8123/salute`, poi la pagina con un utente di prova.

**Librerie all'avvio** (dalla 0.1.2, `portale/dipendenze.py`): all'avvio del servizio si controllano le
librerie di `requirements.txt` con la versione minima. Nel `.venv` del server quelle mancanti si installano
**solo dai pacchetti di `deploy\wheels`** (pip `--no-index`, mai da internet); sul PC di sviluppo (fuori
da un ambiente virtuale) si segnala soltanto. Esito nel log e in `/salute` (`ok: false` e l'elenco se
manca ancora qualcosa); senza Flask, Waitress o ruamel.yaml il servizio non parte e lo scrive nel log.
Per aggiornare con una libreria nuova basta quindi: wheel in `deploy\wheels` + riga in `requirements.txt`,
`pubblica.ps1`, riavvio del servizio. Un test controlla che ogni requisito abbia il suo pacchetto in wheels.

`deploy\wheels` contiene i pacchetti per Python 3.14 del server (gli stessi di Liste residue, più
xlrd): PyPI non è raggiungibile dalla rete aziendale. `xlrd-2.0.2-py2.py3-none-any.whl` è ricostruito
dai file installati sul PC di sviluppo (pacchetto solo Python), con installazione offline verificata.

## Proposte in sospeso

- Pagina di amministrazione per reparti e permessi (oggi in `config.yaml`).
- Colonna FOTO larga almeno 21 invece di 15: le foto orizzontali (3,9 cm) oggi escono dalla colonna,
  come nella macro.
