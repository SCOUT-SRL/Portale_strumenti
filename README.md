# Portale strumenti

Strumenti web al posto delle macro Excel dei colleghi, divisi per reparto e visibili a chi li ha assegnati (pagina Permessi).
Nasce dal censimento delle macro della sede (`Varie/Macro_resoconto_per_postazione`, catalogo del
01/12/2026): 16 macro da portare nel portale. **Ogni strumento si rifà da zero**, senza appoggiarsi ai
tool già esistenti che fanno cose simili (decisione del 01/12/2026).

- Flask + Waitress, porta **8123**, su mexal-srv (`E:\Apps\PortaleStrumenti`, servizio `PortaleStrumenti`).
- Accesso con l'utente Windows (Negotiate/Kerberos, servizio come LocalSystem), nessuna password.
- Gestionale in **sola lettura** con l'utenza di `shared/secrets.yaml`; nessuna credenziale nel codice.

## Permessi per utente (pagina "Permessi")

**Dalla 0.12.0 (11/12/2026) niente gruppi: ogni strumento si assegna alle singole persone** (decisione dell'utente,
i gruppi della 0.10/0.11 creavano confusione). Si gestisce **solo** dalla pagina `/amministrazione` (voce "Permessi",
solo amministratori). AD serve per riconoscere chi entra (accesso Windows) e per controllare, in sola lettura, che un
login inserito esista; all'accesso non si legge niente da AD.

Uno strumento lo vede chi è tra i suoi **utenti** o è **amministratore** (`config.yaml` → `accesso.amministratori`:
vede tutto). **Pagina iniziale** (0.12.1, decisione dell'11/12/2026): un solo elenco alfabetico degli strumenti che
l'utente può usare, ognuno una volta sola, con i suoi reparti scritti piccoli sulla scheda (prima ogni strumento si
ripeteva sotto ogni reparto). I reparti dello strumento (almeno uno) si scelgono nella scheda strumento.

Nella pagina, tre modi di guardare la stessa cosa:
- **Utenti e strumenti**: griglia con una riga per utente e una colonna per strumento (colonne raggruppate per
  reparto), una spunta per incrocio, un solo "Salva". Per togliere una persona dal portale si tolgono tutte le sue
  spunte; l'ultima riga aggiunge un utente nuovo con i suoi strumenti. In fondo, quanti utenti ha ogni strumento.
- **Scheda utente**: un nome di accesso → strumenti spuntabili, quanti ne vede e in quali sezioni, se esiste in AD,
  "Entra come …".
- **Scheda strumento**: sezioni della pagina iniziale e utenti (elenco scritto).
- **Storico**: ogni modifica con chi, quando, prima e dopo, e per gli utenti "aggiunti: … / tolti: …" (tabella
  `modifiche_permessi` di `portale.sqlite`).
- **Esporta / importa**: copia di sicurezza in .json; importare sostituisce tutto, dopo un controllo del file (va bene
  anche un'esportazione della 0.10/0.11 con i gruppi: si sciolgono in utenti).

Controlli: un utente **nuovo** deve esistere nel dominio, altrimenti non si salva niente; se il controller di dominio
non risponde si riprova più tardi. Utenti scritti anche come `SCOUT\Nome` o `nome@dominio`: si salvano come nome di
accesso minuscolo. Le modifiche valgono subito. I moduli portano un codice legato alla sessione (un'altra pagina non
può cambiare i permessi al posto dell'amministratore).

**Dove stanno i dati**: `data\permessi.json` (versione 3: per ogni strumento `sezioni` e `utenti`; la pubblicazione
non tocca `data\`). Al **primo avvio**, se il file non c'è, si riempie da `config.yaml` (`sezioni` e `utenti` degli
strumenti) e lo storico lo annota; dopo, quelle voci non contano più. Un file della 0.10/0.11 (versione 2, con i
gruppi) **si converte da solo** al primo avvio della 0.12.0: ognuno tiene esattamente gli strumenti che vedeva, il file
vecchio resta accanto come `permessi.json.v2-<data>` e lo storico annota "convertiti". Un file rovinato si mette da
parte (`permessi.json.scartato-<data>`) e si riparte da `config.yaml`. Restano validi da `config.yaml`: amministratori
ed elenco dei reparti (id, nome).

**Permessi in produzione dall'11/12/2026**: ogni strumento a chi ha la macro a menu nel censimento del 01/12/2026
(`Varie/Macro_resoconto_per_postazione/Macro_Excel_e_utenti_2026-12-01.docx`), 23 persone. Eccezione voluta:
Controllo capienza ai 9 membri del gruppo AD `Controllo_capienza_espositiva` (decisione del 01/12; la macro la usano
in 5). La conversione dei gruppi della 0.10.0 aveva dato 38 permessi in più (un gruppo di reparto riceveva tutti gli
strumenti del reparto, es. il profilo `logistica` anche le Liste di prelievo che usa solo `mmarangoni`): tolti
l'11/12 dalla pagina Permessi su richiesta dell'utente (nello storico). `config.yaml` = stesso elenco.

**Vedi come** (0.11.0, richiesta dell'11/12/2026): in alto a destra, accanto al proprio nome, l'amministratore sceglie
un utente (elenco di chi compare nei permessi, o un login scritto a mano, che deve esistere in AD) e vede il portale
come lui: pagina iniziale e accesso agli strumenti seguono i permessi di quell'utente, con una fascia gialla
"Stai vedendo il portale come …" e il tasto "Torna a …". Menu Permessi e Registro restano all'amministratore. Se in
quel momento usa uno strumento, il registro d'uso lo scrive a nome dell'amministratore con "[come …]" nel dettaglio.
Dalla scheda utente c'è anche "Entra come …". Chi non è amministratore non può attivarlo (verificato anche con la
sessione manomessa).

Il **registro d'uso** (`/registro`, solo amministratori) dice chi ha usato quale strumento, su quale
file, con che esito e in quanto tempo.

## Strumenti

| Strumento | Sostituisce | Reparti | Stato |
|---|---|---|---|
| Info articoli e foto | Info_Articoli_con_Foto (anche `_in_colonna`, Inserisci_Foto_in_colonna), Inserisci_Foto_sotto_Varianti, Separa_Blocchi_Articoli | Prodotto, Ordini marca | 0.1.1, da provare |
| Controllo capienza espositiva | Controllo_capienza_espositiva_Ver3 | Visual e negozi (9 utenti, ex gruppo AD Controllo_capienza_espositiva) | 0.2.1, da provare |
| Sistemazione export PayPal | Paypal (Ester Galassi) | Amministrazione e e-commerce + utente `egalassi` | 0.3.0, da provare |
| Sistemazione vendite e-commerce | VENDITEECOMMERCE (Ester Galassi) | Amministrazione e e-commerce + utente `egalassi` | 0.3.0, da provare |
| Esporta foto da ordine | Esporta_foto_da_ordine | Ordini marca, Prodotto | 0.4.0, da provare con un file ordine vero |
| Riepilogo ordine fornitore | Riepilogo_ordine | Ordini marca, Prodotto | 0.5.0, da provare con un file ordine vero |
| File .atecodtag per negozio | Crea_file_atecodtag | Ordini marca, Distribuzione | 0.5.0, da provare |
| Liste di prelievo per zona | Liste_di_prelievo_splittate (Marcello Marangoni) | Logistica | 0.6.0, vista mai eseguita: da provare |
| Etichette ubicazioni | Creazione_file_Ubicazioni (profili Logistica, marca, marca2) | Logistica, Ordini marca | 0.6.0, da provare |
| Fogli per negozio | CreaFogliPerNegozio_ver_2e0 (Bolla, Visani, Mosca) | Distribuzione | 0.8.0, confrontato con la macro vera |
| Compatta intestazione | Compatta_righe_intestazione (Macro_marca) | Ordini marca | 0.9.0, confrontato con la macro vera |
| Prospetto saldi | AggiornaProspettoSaldi + sincronizza_saldi.py (Roberta Mosca) | Ordini marca + utente `rmosca` | 0.9.0, provato con la vista vera |
| Salva come .atecod | SalvaAtecod (profilo condiviso b2b, PC VENDITA) | B2B + utente `b2b` | 0.9.0, confrontato con Excel (salvo la lingua) |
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
  3,4 cm, larga al massimo 3,9 cm, al centro della cella, righe alte 100 punti, colonna larga almeno 21: la macro usava 15 e le foto orizzontali uscivano dalla colonna);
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
sezione Visual e negozi. Dall'11/12/2026 il gruppo AD è ricopiato nel gruppo del portale "Capienza espositiva"
(9 membri) e non lo segue più: si aggiorna dalla pagina Permessi.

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
  la query viene **annullata sul server**. Dal 10/12/2026 (decisione utente) una richiesta bloccata conta solo se
  è ferma da almeno 10 s (`BLOCCO_MIN_MS`) o se a bloccarla è una nostra lettura (utenza `scout_`); le attese
  tra i thread della stessa query non contano. Sempre dal 10/12/2026 (richiesta utente) una lettura annullata **si rifà da
  sola dopo 30 s**, con una connessione nuova e il file già caricato, fino a 5 volte (`RIPROVE_MAX`); la pagina
  d'attesa mostra il motivo e il tentativo. Vale per tutte le letture pesanti (capienza, liste, prospetto saldi).
  Utenza `scout_monitoring_readonly` (solo DMV), sezione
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

### Compatta intestazione

`compatta_intestazione.py` (pagina "carica e scarica"), dalla macro `Compatta_righe_intestazione` di Macro_marca.xlam
(uguale in PERSONAL.XLSB). Sul foglio attivo di un export di Atelier con le taglie nelle righe sopra le etichette:
trova la cella "Evidence" (cella intera, maiuscole indifferenti, A1 per ultima come Trova); per ogni colonna dopo
Evidence fino all'ultima usata nelle righe di intestazione unisce dall'alto in basso i valori delle righe sopra (spazi
ai lati tolti, vuote saltate) con un a capo e li scrive nella riga delle etichette; toglie le righe sopra; riga 1 in
grassetto, a capo, centrata in verticale (altezza lasciata a Excel, che la adatta all'apertura: verificato). Altezze
delle righe, celle unite, immagini, filtro e blocco riquadri seguono lo spostamento; formule, formattazioni
condizionali e convalide non si spostano e vengono segnalate (gli export di Atelier non ne hanno).

Come la macro (che scrive il testo in cella e lascia a Excel l'interpretazione, all'americana): un valore unico intero
o con il punto ("21", "01", " 3 ", "1.5", "-3", "1E3") diventa numero; "2,5" resta testo; un numero con decimali
diventa testo con la virgola ("10,5"); VERO diventa "Vero". Un'etichetta della riga Evidence con sopra qualcosa viene
sostituita, come nella macro, e il portale lo segnala. **Senza niente sopra l'etichetta resta** (la macro la svuotava:
proposta accettata il 10/12/2026, segnalata nell'esito).

**Verifica del 10/12/2026 con la macro vera** (Excel via COM): sull'export vero `led_ori` (Soldout, 508 righe, 54
colonne) risultato **identico** cella per cella, formati e altezza della riga 1 (31,5) compresi; su un file di prova con
valori insidiosi uguale tranne le differenze volute: "1/2" resta testo (la macro lo trasformava nella data 2 gennaio) e
una data resta "gg/mm/aaaa" (la macro scambiava giorno e mese); celle con errore unite come testo (la macro si fermava).
Spostamenti accetta già il report con le taglie sopra: per quello non serve compattare prima.

### Prospetto saldi

`prospetto_saldi.py` + `web_prospetto_saldi.py`. Sostituisce la macro `AggiornaProspettoSaldi`, che salvava e
chiudeva il FILE DEI SALDI e lanciava `sincronizza_saldi.py` (Varie/Prospetto_esistenze_per_saldi_Roberta) sul PC di
Roberta: serviva Python installato e la password dell'utenza `scout` digitata. Nel portale si carica il file, si legge
la vista `Viste_di_servizio.dbo.Prospetto_Esistenze` (85 s, 11.973 righe il 10/11/2026) in background col controllo
del carico, si scarica `<nome>_aggiornato` (.xlsx, o .xlsm con le macro se il file le ha). Rifatto da zero con le
regole dello script:

- chiave `ModelloVariante` (riga 1, maiuscole e spazi ai lati indifferenti, vale la prima colonna se ripetuta);
- **riga nel file e nella vista**: si scrivono le colonne aggiornate (vuoto nella vista = 0 per le esistenze);
  "aggiornata" se almeno un valore cambia (numeri confrontati come numeri, vuoti uguali tra loro);
- **nel file ma non nella vista**: esistenze a 0, date vuote, il resto della riga intatto;
- **nella vista ma non nel file**: in fondo in ordine di codice, stile dell'ultima riga, tutte le colonne che hanno lo
  stesso nome nella vista (anche l'anagrafica), formule delle colonne calcolate (stessa formula sulle ultime due
  righe), colonne manuali vuote; tabella Excel e filtro allargati (non le tabelle con la riga dei totali);
- collegamento alla query tolto (tabella "da query"): openpyxl non salva la sua parte e Excel darebbe il file per
  rovinato, come già faceva lo script. Verificato: il file aggiornato si apre in Excel senza messaggi.

Le colonne aggiornate stanno in `config.yaml` (`strumenti.prospetto_saldi`: `colonne_esistenze`, `colonne_data`):
**vista, FILE DEI SALDI e questo elenco si cambiano insieme** (es. `ORDINI 27PE` alla stagione dopo). Se manca una
colonna nel file ci si ferma subito, prima di leggere il gestionale; se manca nella vista, si ferma senza scrivere.
Il test `--db` controlla che la vista abbia le colonne dell'elenco (solo i metadati, nessuna riga letta).

Accanto al file aggiornato si scarica **`<nome>_modifiche.xlsx`** (proposta accettata il 10/12/2026, al posto del
log dettagliato dello script): foglio *Modifiche* con una riga per cella cambiata (ModelloVariante, tipo
Aggiornata/Azzerata/Aggiunta, riga nel file, colonna, valore prima, valore nuovo; filtro e riga bloccata) e foglio
*Riepilogo* con i conteggi. Le celle già uguali non compaiono. Sul file vero: 25.423 celle in 1,6 s.

**Prova con la vista vera del 10/12/2026** (copia del FILE DEI SALDI del 10/11, controllo del carico attivo): un
primo tentativo fermato dopo pochi secondi (4 richieste bloccate sul server: non si è visto da chi, subito dopo
nessun blocco); il secondo **738 s** per 11.992 righe (a novembre 85 s), con un registro dei blocchi ogni 3 s: la
nostra sessione non ha mai bloccato nessuno. Aggiornamento in 11 s: 11.230 righe aggiornate, 708 azzerate, 762
aggiunte, 12.700 righe; Excel lo apre senza messaggi. Limite della lettura portato a 1800 s. Attenzione: la vista
legge FATTI_ORD_CON, FATTI_ACQ_ESI e FATTI_VEC senza NOLOCK, ma quelle viste lo usano già al loro interno.
**Vista ottimizzata il 10/12/2026** (script in `Prospetto_esistenze_per_saldi_Roberta`, lanciato dall'utente): un
solo passaggio su Movimenti/Testate e ordinato dai documenti della stagione, stesso risultato verificato riga per
riga; **235 s** alle 17:00 senza bloccare nessuno (prima 738-1305 s, e alle 16:07 la lettura lunga aveva fatto
attendere Atelier e FATTURE02/03 su un lock di schema di Varianti).

Differenze volute dallo script: ModelloVariante ripetuto nel file → aggiornate tutte le sue righe e segnalato (lo
script ne aggiornava una sola); celle svuotate come vuote, non come testo "".

### Salva come .atecod

`salva_atecod.py` (pagina "carica e scarica"). Codice della macro letto il 10/12/2026 da una copia in sola lettura del
PERSONAL.XLSB del profilo b2b (PC VENDITA, autorizzata dall'utente): `SalvaAtecod` toglie la riga 1, toglie le colonne
B:BA e fa `SaveAs "C:\AT98\Import\<nome>.atecod", xlCSV`. Il portale scrive lo stesso CSV (una riga per codice della
colonna A, CRLF, ANSI) e lo fa scaricare con lo stesso nome; va messo in `C:\AT98\Import` come prima.

Confronto con Excel (stessi passi via COM su un file di prova): uguali codici di testo, righe vuote in mezzo e in
fondo, accentati ed €, virgolette, formato "000000". Da PowerShell Excel salva all'italiana anche con `Local:=False`,
quindi per decimali, VERO/FALSO e testi con la virgola si è seguito il formato americano che Microsoft documenta per
le macro (non verificabile con la macro stessa: scrive solo in `C:\AT98\Import`). Un codice numerico di più di 11 cifre
(EAN scritto come numero) nella macro esce come `8.00123E+12` e Atelier non lo riconosce: dalla 0.10.0 (proposta
accettata l'11/12/2026) il portale lo scrive **per intero** e lo segnala. Oltre 15 cifre Excel ha già perso le ultime
cifre nel file di partenza: si segnala che vanno riscritte come testo.

## Test

```powershell
python -m pytest -q             # veloci, dati finti (292 test; in tests/dati file salvati da Excel:
                                # elenco_97.xls e oggetti_excel.xlsx con foto ritagliata, grafico, casella di testo)
python -m pytest -q --db        # più le letture vere dal gestionale, sola lettura e leggere (9 test:
                                # le viste pesanti di capienza e liste NON si eseguono, solo i metadati;
                                # il controllo del carico legge solo le DMV)
```

## Prova sul PC di sviluppo

```powershell
python main.py --host 127.0.0.1 --prova-utente gvalente     # http://127.0.0.1:8123, permessi di data/permessi.json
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

- Pagina di amministrazione per reparti e permessi — **fatta** nella 0.10.0 (11/12/2026), vedi sopra.
- Colonna FOTO larga almeno 21 invece di 15 — **fatta** nella 0.10.0: le foto orizzontali (3,9 cm) non escono
  più dalla colonna (nella macro uscivano).
- Pagina dei permessi: "prova utente" — **fatta** nella 0.10.0 (11/12/2026), vedi sopra.
