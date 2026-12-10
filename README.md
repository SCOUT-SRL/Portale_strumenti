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
| Controllo capienza espositiva | Controllo_capienza_espositiva_Ver3 | Visual e negozi (solo gruppo AD `Controllo_capienza_espositiva`) | 0.2.1, da provare |
| Sistemazione export PayPal | Paypal (Ester Galassi) | Amministrazione e e-commerce + utente `egalassi` | 0.3.0, da provare |
| Sistemazione vendite e-commerce | VENDITEECOMMERCE (Ester Galassi) | Amministrazione e e-commerce + utente `egalassi` | 0.3.0, da provare |
| Esporta foto da ordine | Esporta_foto_da_ordine | Ordini marca, Prodotto | 0.4.0, da provare con un file ordine vero |
| Riepilogo ordine fornitore | Riepilogo_ordine | Ordini marca, Prodotto | 0.5.0, da provare con un file ordine vero |
| File .atecodtag per negozio | Crea_file_atecodtag | Ordini marca, Distribuzione | 0.5.0, da provare |
| Liste di prelievo per zona | Liste_di_prelievo_splittate (Marcello Marangoni) | Logistica | 0.6.0, vista mai eseguita: da provare |
| Etichette ubicazioni | Creazione_file_Ubicazioni (profili Logistica, marca, marca2) | Logistica, Ordini marca | 0.6.0, da provare |
| Fogli per negozio | CreaFogliPerNegozio_ver_2e0 (Bolla, Visani, Mosca) | Distribuzione | 0.8.0, confrontato con la macro vera |
| Spostamenti tra negozi (fase 1 e 2) | Spostamento_PreparazioneProspetto_ver_1e2, Spostamenti_genera_file (Bolla, La Valle, Visani, Mosca, Costella) | Distribuzione | 0.7.0, confrontato con la macro vera |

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
- oggetti già presenti nel file (provato il 01/12/2026 su un file fatto con Excel): immagini (anche
  ritagliate), grafici e commenti **restano**; caselle di testo, forme disegnate e controlli (pulsanti) si
  **perdono** (limite di openpyxl) e l'anteprima lo segnala. Correzione della 0.3.1: prima l'avviso diceva,
  sbagliando, che si perdevano le immagini;
- le foto già presenti nella colonna FOTO si tolgono prima di rimetterle (nella macro si sovrapponevano):
  rielaborare un file già fatto non raddoppia le foto; con le foto sotto si tolgono quelle della colonna
  del codice, come Inserisci_Foto_sotto_Varianti;
- file `.xls` (Excel 97-2003) accettati dalla 0.1.1: si convertono (`portale/xls.py`, con xlrd) e si
  scaricano come `.xlsx` con lo stesso nome. Si conservano valori, date, formati dei numeri, caratteri,
  colori di sfondo, allineamento, larghezze, altezze e celle unite; non bordi, formule (resta il valore),
  immagini e commenti. Un ".xls" che in realtà è HTML o testo dà un messaggio chiaro;
- codici con la virgola senza anagrafica e foto: le funzioni del gestionale spezzano l'elenco sulle virgole.

Prova reale del 01/12/2026 (40 articoli recenti): colonna FOTO 3,4 s, 40 foto; foto sotto 1,0 s.

### Controllo capienza espositiva

Decisioni dell'utente (01/12/2026): esistenze lette **a ogni richiesta** come la macro; file delle capienze
**caricato dall'utente** a ogni uso (il portale su mexal-srv non ha accesso alla cartella, riservata a IT e al
gruppo `Controllo_capienza_espositiva`); strumento visibile **solo al gruppo AD esistente**
`Controllo_capienza_espositiva` (membri diretti: il gruppo annidato "Titolari" non conta), mostrato nella
sezione Visual e negozi (`sezioni` in config.yaml).

- Esistenze: `Viste_di_servizio.dbo.Controllo_capienza_espositiva_Ver_2`, **pesante**: 67 s e 161.556 righe
  il 01/12/2026 alle 16:09. Si legge in background (pagina di stato che si aggiorna da sola) e una sola lettura
  pesante alla volta in tutto il portale (`portale/attivita.py`): le altre aspettano in coda.
- Capienze: foglio "Capienza Espositiva" (o il primo), colonne NEGOZIO, CATEGORIA, CAPIENZA ESPOSITIVA dalla
  riga 2; anche .xls. Righe non numeriche ignorate e righe ripetute sommate, con avviso.
- Prospetti come le tabelle pivot della macro, già calcolati: CONTROLLO CAPIENZA ESPOSITIVA (referenze contro
  capienza per categoria, senza SUB-DUED, totali per negozio), BRAND SUPER (pezzi, referenze, pesi sul
  negozio), STAGIONE (NEW/OLD con colonna BRAND SUPER da filtrare al posto del filtro della pivot, TUTTI
  in testa), SUB-DUED (pezzi contro parametro di controllo), più il foglio dati Esistenze_Controllo_Capienza
  (vista + righe delle capienze) per altre pivot.
- **Controllo del carico** (0.2.1, `portale/carico.py`, proposta approvata il 01/12/2026): stessi criteri
  degli script di Business. Prima di partire: CPU media degli ultimi minuti < 70%, nessuna coda della CPU,
  nessuna richiesta bloccata o in attesa di memoria, nessun'altra lettura dei nostri strumenti (utenze
  `scout_`); se no si aspetta e si riprova ogni 30 s fino a 10 minuti, poi si rinuncia con un messaggio.
  Durante la lettura il controllo si ripete (15 s in orario d'ufficio, 60 s fuori) e al primo motivo di stop
  la query viene **annullata sul server**. Utenza `scout_monitoring_readonly` (solo DMV), sezione
  `database_monitoring` di `shared/secrets.yaml`: **senza, la lettura non parte**. Sul server il file
  `secrets.yaml` va completato a mano se esisteva già (`pubblica.ps1` lo copia solo se manca).
- Differenze volute: esclusi i negozi di servizio/altro di `config_shared` (nella vista c'è ORDINI AFFILIATI);
  colonna CATEGORIA (nella macro "GRUPPO SUPER"); differenza % vuota dove manca la capienza (macro: 0%).
- Prova reale (01/12/2026): calcolo 0,4 s, file Excel 31 s e 8 MB; referenze e pezzi uguali a un conteggio
  indipendente su tutti i 39 negozi.

### Sistemazione export PayPal e vendite e-commerce

Macro registrate di Ester Galassi, rifatte per posizione di colonna come gli originali
(`portale/strumenti/sistemazione_export.py`, pagina comune "carica e scarica" in `web_conversione.py`).
Visibili al reparto Amministrazione e e-commerce e, da subito, all'utente `egalassi` (in AD è nel gruppo
`Amministrazione`, che si potrebbe usare come gruppo del reparto).

- **PayPal**: l'export CSV (o lo stesso aperto in Excel e salvato: si legge la colonna A) si divide sulle
  virgole con le virgolette, valori come il formato Generale italiano (1.234,56 → numero, gg/mm/aaaa →
  data, hh:mm:ss → ora); restano le colonne originali **1-10, 32 e 36**. Se il file ha meno di 36 colonne
  compare un avviso (formato PayPal cambiato?).
- **Vendite e-commerce**: E1 → D1, via la riga 2, E2:I2 → F2:J2, via la colonna E, sul foglio caricato
  (formattazione conservata); va bene anche un CSV (separatore riconosciuto da solo).
- Verifica del 01/12/2026: gli stessi passaggi eseguiti in Excel (Testo in colonne, taglia/incolla,
  cancellazioni) sugli stessi file di prova danno lo **stesso risultato cella per cella**. Unica differenza
  voluta: i codici con lo zero iniziale (es. `0012`) restano testo, Excel li trasforma in numero (12).
- Le macro lavorano per posizione: **mancano file veri** di PayPal e delle vendite e-commerce per confermare
  quali colonne sono (da chiedere a Ester Galassi).

### Esporta foto da ordine

Come la macro: ogni immagine di ogni foglio diventa un JPG con il nome delle colonne **D + E** (Modello e
Variante) della riga del suo angolo in alto a sinistra. Si scarica uno zip ("Foto <file>.zip"); la macro
salvava in `C:\at98\tempfoto` (Nicola Visani `C:\Salva_foto`). `portale/strumenti/esporta_foto.py` legge i
disegni del file direttamente (zip/XML): immagine originale a piena risoluzione con il **ritaglio fatto in
Excel** (srcRect, misurato da Excel sulla dimensione originale), PNG trasparenti su fondo bianco.

Differenze volute: caratteri non ammessi nei nomi sostituiti con `_`; immagine senza codice in D/E salvata
come `senza_codice_<foglio>_riga<N>.jpg` (la macro: ".jpg"); stesso codice con immagine diversa →
`<codice>_2.jpg` (la macro sovrascriveva, restava l'ultima); stessa immagine ripetuta → una volta sola; solo
.xlsx/.xlsm (dai .xls le immagini non si leggono). Prova del 01/12/2026 su una copia di un file ordine
dell'Ufficio Prodotto: 32 immagini su 32 da 11 fogli in 2 s (tutte "senza codice": in quei file D/E sono
vuote, non è il file per cui è fatta la macro). **Manca la prova su un file ordine di Ordini marca.**

### Riepilogo ordine fornitore e file .atecodtag

**Non sono due passi della stessa procedura** (il catalogo li dava in sequenza: sbagliato). Riepilogo_ordine
lavora sul file ordine dei brand (fogli fascia A, B, … con intestazioni in riga 20, NEGOZI, INFO FORNITORE);
Crea_file_atecodtag vuole il foglio "Riepilogo" con ModelloVariante in A1, cioè quello della
**Redistribuzione** (Redistribuzione_PreparazioneProspetto, tralasciata dall'utente il 01/12/2026).

- **Riepilogo ordine** (`riepilogo_ordine.py`): le colonne finali si ricavano ripetendo su una mappa gli
  inserimenti, tagli e cancellazioni di colonne della macro (`colonne_riepilogo()`, test che la confronta con
  la sequenza ricavata a mano). Colonne: A FOTO (=MODELLO&VARIANTE), B N. ORDINE, C DATA DOCUMENTO (data della
  prima riga per tutte, come la macro), D DATA EVASIONE, E STAGIONE, F SETTORE, G GRUPPO, H MODELLO, I VARIANTE,
  J COLORE, K DESCRIZIONE, L TESSUTO, M AZIENDA, N NEGOZIO (contiene la CONSEGNA del foglio NEGOZI: così nella
  macro), O TIPOLOGIA TAGLIA, P:AP taglie ("."), AQ TOT_Q, AR ACQ., AS % SCONTO (=$F$9), AT PREZZO ACQUISTO
  NETTO, AU VEN., AV TOT_P; INFO FORNITORE A1:B4 in E7:F10; nome "Database". Verificato in Excel: formule
  calcolate senza errori. Differenze: valori calcolati al posto delle formule dei fogli fascia, formattazione
  semplificata, fascia senza foglio segnalata (la macro si fermava). **Manca la prova su un file ordine vero.**
- **File .atecodtag** (`atecodtag.py`): una riga `ModelloVariante;taglia;quantità` per taglia con quantità > 0,
  testo Windows con CRLF come i file veri della macro (C:\Distribuzione, 01/2024). Le taglie si leggono dal
  gestionale (`FonteGestionale.tabelle_taglie`: taglie non cancellate in ordine di TR_ORDINE). Confronto del
  01/12/2026 con la `TabelleTaglie.xls` del 19/09/2023: 31 tabelle su 35 uguali; **F (scarpe: mancano le mezze
  misure), AB (manca 46/49), AF (ridefinita) e C sono superate nel file** → con la copia locale la macro
  scrive taglie sbagliate per quelle tabelle. Differenze volute: tabella sconosciuta o posizione oltre l'ultima
  taglia segnalate e non scritte; negozio che ricompare più avanti nello stesso file.

### Liste di prelievo per zona

`liste_prelievo.py` + `web_liste_prelievo.py`. Un pulsante: si legge (in background, col controllo del carico,
una lettura pesante alla volta) la vista della macro `Viste_di_servizio.dbo.Liste_di_prelievo_per_split_prelievi_per_prove`
(Lista, Ubicazione1, ModelloVariante, Taglia, MM_QTA) e si scarica uno zip con un `<Lista>.atecodtag` per lista,
da estrarre in `C:\AT98\Import`. Come la macro: per Lista e dentro la lista per ubicazione (ordinamento di
Excel: maiuscole = minuscole, vuote in fondo, a parità resta l'ordine della vista), righe
`ModelloVariante;Taglia;quantità` con la virgola nei decimali e CRLF, senza intestazione (formato verificato
byte per byte con Excel, `SaveAs` CSV MS-DOS locale). Differenze: righe senza Lista contate e segnalate;
caratteri non ammessi nel nome sostituiti con `_`; due liste che darebbero lo stesso file (Windows non
distingue le maiuscole) in file distinti con `_2`.

**Da chiarire**: la vista si chiama "per_prove" (modificata il 13/12/2024; esiste anche
`Liste_di_prelievo_per_split` del 25/01/2024 con in più TE_NDOC); la definizione non è leggibile con
`scout_readonly`. Prima prova dal portale il 09/12/2026: 5 s, 3.953 righe, 31 liste. Nome della vista in
`fonte.VISTA_LISTE_SPLIT`.

Zone (ricavate dai dati del 09/12, Lista = negozio + zona): **Primo** = corsie L01-L07, **Secondo** = L08-L21,
**Marca** = M02-M06, **xxxxxxxxxx** = tutto il resto, cioè le ubicazioni fuori dalle tre zone: R13, R02,
B01-B05, ROXI0xx, e valori non da ubicazione ("NON PRELEVARE", "debby"...). Il nome "xxxxxxxxxx" viene
dalla vista, non dal portale.

### Etichette ubicazioni

`etichette_ubicazioni.py` + `web_etichette_ubicazioni.py`. Modulo con corsia, da/a posto pallet, semipallet e
piano (predefiniti della macro: A, 1, B, 5), anteprima con il numero di etichette e la prima/ultima, poi
`Etichette Corsia <corsia>.csv`: un'ubicazione per riga `corsia.pallet(3 cifre).semipallet.piano`, per ogni
posto pallet tutti i semipallet e tutti i piani (come la macro). CSV identico a quello salvato da Excel
(verificato byte per byte). Controlli in più: corsia di 3 caratteri lettere/cifre (in `UBICA` si usano sia
`L06` sia `003`, anche se il messaggio della macro chiedeva lettera + 2 cifre), pallet 1-999, piani 0-99,
"da" non oltre "a" (la macro creava un file vuoto), semipallet A/B anche per il "da". Nessuna lettura dal
gestionale.

### Spostamenti tra negozi

`spostamenti.py` + `web_spostamenti.py` (+ `portale/ordina_excel.py`, ordinamento come Excel). Una pagina con le due
fasi della procedura del componente `Macro_marca.xlam` (codice letto dalla copia dell'utente, uguale per righe a
quella dei colleghi):

- **Fase 1** (Spostamento_PreparazioneProspetto_ver_1e2, 1.2 del 01/10/2025): report Soldout "Venduto con Esistenza"
  (anche il Sellout con Acquisito/Venduto/Esistenza, e il report "ori" con le taglie su più righe sopra l'intestazione,
  che si uniscono come faceva a mano l'operatore) + **FasceNegozi in uso** → `<report>_lavorato.xlsx`:
  negozi dell'elenco della macro tolti, CENTERGROSS → Z_CENTERGROSS con venduto negativo, ordine Brand / ModelloVariante /
  Venduto decrescente / Fascia, subtotali per ModelloVariante, aree Esistenze, Disponibilità (da modificare), Scenario,
  Da Spedire, Da Ricevere con le stesse formattazioni; Foglio2 con le righe di venduto.
- **Fase 2** (Spostamenti_genera_file): prospetto compilato → `Riepiloghi_Spostamenti.xlsx`, un foglio per negozio che
  spedisce (ordine alfabetico), righe con "A Negozio" e quantità > 0 ordinate per destinazione, colonna `ta`
  (Parziale / ***) se presente.

**Verifica del 10/12/2026 con la macro vera** (Excel via COM, `Macro_marca.xlam` in copia, messaggi chiusi in automatico;
file temporanei della macro in C:\Distribuzione tolti subito): su due report reali (Led "Venduto con Esistenza", 253
righe; Sellout tutti i negozi, 6.732 righe, 52 negozi) il prospetto del portale, ricalcolato da Excel, è **uguale cella
per cella** a quello della macro, anche dopo le stesse modifiche (A Negozio, disponibilità ridotta, negozio uguale a se
stesso); i Riepiloghi della fase 2 sono **uguali** (fogli, ordine, righe, formati). Tempi: macro 3½ minuti sul Sellout,
portale 7 secondi.

Differenze volute:
- la macro non scrive le formule di **Da Ricevere sulla seconda riga del primo ModelloVariante** (formula copiata dalla
  riga 2 e poi dalla 4: difetto); il portale le scrive su tutte le righe;
- Fasce, Prima riga e Ultima Riga scritte come valori (la macro lasciava il collegamento a
  C:\Distribuzione\FasceNegozi.xlsx e le formule); Scenario e Da Ricevere con gli intervalli del gruppo scritti
  direttamente invece di INDIRETTO/SCARTO (stessi risultati verificati, Excel molto più veloce);
- formattazione condizionale della Disponibilità solo sulle righe dei negozi (nella macro anche sui subtotali, con una
  regola "nessun colore" che la annullava);
- fase 2: tutti gli errori della colonna "A Negozio" elencati insieme (la macro si fermava al primo); il valore
  "Da Spedire" si legge dalla cella (se scritto a mano) o si ricalcola dalla Disponibilità se il file non è stato
  salvato da Excel; niente file di log dei tempi in C:\Distribuzione.

**FasceNegozi** (decisione utente 10/12/2026): predefinito `risorse/FasceNegozi.xlsx`, copia di
C:\Distribuzione\FasceNegozi.xlsx dal PC CBOLLA-PORT (07/09/2026, 66 negozi: la più aggiornata; la copia del PC
gvalente era del 2023, senza LECCE/PRATO/TERNI/CADRIANO/CASTELGUELFO2 e con 10 fasce diverse). Se l'operatore carica un
file nuovo, quello diventa il file in uso **per tutti** (`data/fasce_negozi/`; la pagina mostra "<utente> importato
il <data>", per il predefinito "gvalente importato il 10/12/2026"; scaricabile dalla pagina); altrimenti si usa quello
in uso. Il file si legge dal foglio Foglio1 o, se manca, dal primo foglio (quello di
CBOLLA-PORT ha solo "Foglio2": con la macro, che cerca Foglio1, il collegamento non avrebbe trovato le fasce).
Nel gestionale `Negozi.NE_CLASSERIASSORTIMENTO` coincide con la copia 2023 solo per 46 negozi su 66: non usato.

**Proposte accettate il 10/12/2026**: report "ori" accettato (intestazioni unite dall'alto in basso; verificato: dal
`Led_Venduto con Esistenza_ori.xlsx` originale esce lo stesso prospetto del file sistemato a mano); nella fase 2 un nome
in "A Negozio" che differisce solo per maiuscole/minuscole (o spazi) da un solo negozio della colonna Negozio si
corregge da solo, con l'elenco delle correzioni (la macro si fermava con un errore).

Comportamenti della macro mantenuti da sapere: i negozi senza fascia hanno Fasce #N/D e vanno in fondo a parità di
venduto; le righe di esistenza senza la riga di venduto hanno Venduto #N/D e vanno in cima (decrescente: errori prima).
Da verificare: nel file fasce c'è "UDINE2", in anagrafica il negozio è "UDINE 2" (non comparirebbe con la fascia).

### Fogli per negozio

`fogli_per_negozio.py` (pagina "carica e scarica" di `web_conversione.py`). Sul foglio attivo: nomi nelle colonne
"Da" e "A" senza spazi ai lati, in maiuscolo e con le sostituzioni della macro (REGGIOEMILIA/REGGIO → REGGIO EMILIA,
CAGLIARI2, IMOLA2, LIVORNO2, LUCCA2, PARMA2, PERUGIA2, PIACENZA2, PISA2, PISTOIA2, PONTEDERA2, SIENA2 → senza il 2).
L'elenco delle sostituzioni sta in `config.yaml` (`strumenti.fogli_per_negozio.nomi_negozi`, nome scritto → nome del
negozio, maiuscole indifferenti; vale dal riavvio del portale): si aggiorna lì quando cambiano i negozi, senza
toccare il codice. Se la voce manca si usa l'elenco della macro (`NOMI` nel modulo). Poi per ogni negozio della colonna DA, nell'ordine in cui compare, un foglio in fondo al file (rifatto se c'era già)
con la riga 1 e le sue righe, formati, altezze e **foto**; larghezze adattate al testo, colonna FOTO larga come nel
foglio di partenza; filtro tolto dal foglio di partenza. Si scarica il file con lo stesso nome.

**Verifica del 10/12/2026 con la macro vera** (Excel via COM su un file di prova con 18 righe, 15 foto, nomi da
sistemare, una formula e il filtro; nessun file vero con la colonna DA compilata: `SPOSTAMENTO+RICHIESTE WEEK 29.xlsx`
ne ha una sola): fogli, ordine, valori, nomi sistemati, foto e loro posizione, larghezza FOTO, altezze, filtro
**uguali**. Come Excel, le formule delle righe non vicine diventano valori (copia di righe filtrate), quelle di un
blocco unico restano formule adattate. Le larghezze "adattate" sono una stima dal testo (entro un carattere da Excel).

Differenze volute: nome di negozio non valido come nome di foglio sistemato e segnalato (la macro si fermava con un
errore); il foglio di partenza non si cancella anche se ha il nome di un negozio.

## Test

```powershell
python -m pytest -q             # veloci, dati finti (177 test; in tests/dati file salvati da Excel:
                                # elenco_97.xls e oggetti_excel.xlsx con foto ritagliata, grafico, casella di testo)
python -m pytest -q --db        # più le letture vere dal gestionale, sola lettura e leggere (9 test:
                                # le viste pesanti di capienza e liste NON si eseguono, solo i metadati;
                                # il controllo del carico legge solo le DMV)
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

- Capienza: colori sulla differenza % (tolleranza ±15%) — **scartata** dall'utente il 01/12/2026.
- Capienza: lettura del file dalla cartella condivisa con permesso di sola lettura a `MEXAL-SRV$`
  (scartata il 01/12/2026: si carica il file a ogni uso).

- Pagina di amministrazione per reparti e permessi (oggi in `config.yaml`).
- Colonna FOTO larga almeno 21 invece di 15: le foto orizzontali (3,9 cm) oggi escono dalla colonna,
  come nella macro.
