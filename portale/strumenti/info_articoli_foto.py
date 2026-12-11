"""
Info articoli e foto
====================
Rifà nel portale le macro Info_Articoli_con_Foto (con i nomi Info_Articoli_con_Foto_in_colonna e
Inserisci_Foto_in_colonna) e Inserisci_Foto_sotto_Varianti (con Separa_Blocchi_Articoli).

Sul foglio caricato:
- trova la riga d'intestazione (prima riga, tra le prime 30 e le colonne A:AZ, con una cella MODELLO,
  altrimenti MODELLOVARIANTE) e il codice di ogni riga: MODELLO+VARIANTE, oppure MODELLOVARIANTE,
  oppure solo MODELLO;
- compila le colonne che hanno lo stesso nome di un campo dell'anagrafica (maiuscole e spazi non contano),
  tranne quelle del codice;
- foto, come deciso il 01/12/2026: se c'è la colonna FOTO la compila (foto alta 3,4 cm, larga al massimo
  3,9 cm, al centro della cella, righe alte 100 punti, colonna larga almeno 21, la macro 15); se non c'è, a richiesta
  mette le foto sotto ogni blocco di righe con lo stesso codice (almeno 8 righe vuote fra un blocco e
  l'altro, foto alta 7 righe nella colonna del codice).
- foto del codice: quella della variante; per i codici senza foto e senza anagrafica, trattati come
  Modello, la foto del Modello o in mancanza quella della prima variante (versione di novembre 2026).

Il file non si modifica sul posto: si scarica il risultato. Immagini, grafici e commenti già presenti
restano; caselle di testo e forme disegnate si perdono (limite di openpyxl): l'analisi lo segnala prima.
Le foto già presenti nella colonna FOTO (o, foto sotto, nella colonna del codice) si tolgono prima di
rimetterle: rielaborare un file già elaborato non raddoppia le foto.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field

from openpyxl.utils import get_column_letter

from portale import immagini
from portale.file_excel import ErroreFile, apri, nome_intestazione  # noqa: F401 - usati anche dalle pagine

NOME = "Info articoli e foto"
RIGHE_RICERCA_INTESTAZIONE = 30
COLONNE_RICERCA_INTESTAZIONE = 52          # A:AZ, come la macro
ALTEZZA_RIGA_FOTO = 100                     # punti
ALTEZZA_FOTO_CM, LARGHEZZA_MAX_FOTO_CM = 3.4, 3.9
LARGHEZZA_MIN_COLONNA_FOTO = 21             # caratteri = 152 px: ci sta la foto larga 3,9 cm (147 px). La
                                            # macro (1.2, luglio 2025) usava 15 e le orizzontali uscivano (11/12/2026)
RIGHE_VUOTE_TRA_BLOCCHI = 8
RIGHE_FOTO_SOTTO = 7

# Campi restituiti da Viste_di_servizio.dbo.GetDataByArticleKeys, come nomi d'intestazione
# (maiuscolo, senza spazi). Servono solo per l'anteprima: in elaborazione contano i campi letti.
CAMPI_ANAGRAFICA = ["MODELLOVARIANTE", "MODELLO", "VARIANTE", "SIGLASTAGIONE", "STAGIONE", "BRAND", "GRUPPO",
                    "SETTORE", "DESCRIZIONEMODELLO", "DESCRIZIONE", "COLORE", "TESSUTO", "TABTAGLIA",
                    "TIPOLOGIATAGLIA", "ACQUISTOLORDO", "VENDITA", "VALUE"]


def testo_cella(v) -> str:
    """Valore della cella come lo legge la macro (Trim): 1.0 -> '1', None -> ''."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


@dataclass
class Analisi:
    fogli: list
    foglio: str
    riga_intestazione: int              # 0 = non trovata
    modo: str                           # 'modello+variante' | 'modellovariante' | 'modello' | 'colonna A'
    colonne_codice: list                # numeri di colonna che formano il codice
    intestazioni: dict                  # NOME -> colonna (prima occorrenza)
    prima_riga: int
    ultima_riga: int
    codici: list                        # codici distinti, nell'ordine del foglio
    colonna_foto: int                   # 0 = nessuna colonna FOTO
    colonne_da_compilare: list          # intestazioni che corrispondono a campi dell'anagrafica
    avvisi: list = field(default_factory=list)

    @property
    def righe(self) -> int:
        return max(0, self.ultima_riga - self.prima_riga + 1)


@dataclass
class Riepilogo:
    righe: int = 0
    codici: int = 0
    codici_trovati: int = 0
    celle_compilate: int = 0
    colonne_compilate: list = field(default_factory=list)
    foto_inserite: int = 0
    codici_come_modello: int = 0
    con_foto_modello: int = 0
    con_foto_prima_variante: int = 0
    senza_foto: list = field(default_factory=list)
    non_trovati: list = field(default_factory=list)
    righe_vuote_inserite: int = 0
    modo_foto: str = ""
    foto_tolte: int = 0                 # foto già presenti tolte prima di rimetterle


# ---------------------------------------------------------------- lettura del file

def oggetti_persi(contenuto: bytes) -> list:
    """Oggetti del file che openpyxl non riscrive. Provato il 01/12/2026 su un file fatto con Excel: immagini
    (anche ritagliate), grafici e commenti restano; caselle di testo e forme disegnate si perdono."""
    try:
        z = zipfile.ZipFile(io.BytesIO(contenuto))
    except zipfile.BadZipFile:
        return []
    persi = []
    disegni = [n for n in z.namelist() if n.startswith("xl/drawings/") and n.endswith(".xml")]
    if any(b"<xdr:sp>" in z.read(n) or b"<xdr:sp " in z.read(n) for n in disegni):
        persi.append("caselle di testo o forme disegnate")
    if any(n.startswith("xl/ctrlProps/") for n in z.namelist()):
        persi.append("controlli (pulsanti, caselle di controllo)")
    return persi


def togli_immagini(ws, colonna: int, da_riga: int = 1, a_riga: int | None = None) -> int:
    """Toglie le immagini con l'angolo in alto a sinistra nella colonna (e nelle righe) indicate."""
    prima = len(ws._images)
    ws._images = [im for im in ws._images
                  if not (im.anchor._from.col + 1 == colonna and im.anchor._from.row + 1 >= da_riga
                          and (a_riga is None or im.anchor._from.row + 1 <= a_riga))]
    return prima - len(ws._images)


def _trova_riga_intestazione(ws) -> int:
    for cercata in ("MODELLO", "MODELLOVARIANTE"):
        for r in range(1, RIGHE_RICERCA_INTESTAZIONE + 1):
            for c in range(1, COLONNE_RICERCA_INTESTAZIONE + 1):
                if nome_intestazione(ws.cell(r, c).value) == cercata:   # spazi ignorati: "Modello Variante" vale
                    return r
    return 0


def _ultima_riga(ws, col: int, da: int) -> int:
    ultima = da - 1
    for r in range(da, ws.max_row + 1):
        if testo_cella(ws.cell(r, col).value):
            ultima = r
    return ultima


def codice_riga(ws, r: int, colonne: list) -> str:
    return "".join(testo_cella(ws.cell(r, c).value) for c in colonne)


def analizza(wb, foglio: str | None = None, contenuto: bytes | None = None) -> Analisi:
    ws = wb[foglio] if foglio and foglio in wb.sheetnames else wb.active
    riga = _trova_riga_intestazione(ws)
    intest = {}
    if riga:
        for c in range(1, ws.max_column + 1):
            n = nome_intestazione(ws.cell(riga, c).value)
            if n and n not in intest:
                intest[n] = c
    if riga and "MODELLO" in intest and "VARIANTE" in intest:
        modo, cod = "modello+variante", [intest["MODELLO"], intest["VARIANTE"]]
    elif riga and "MODELLOVARIANTE" in intest:
        modo, cod = "modellovariante", [intest["MODELLOVARIANTE"]]
    elif riga and "MODELLO" in intest:
        modo, cod = "modello", [intest["MODELLO"]]
    else:                                            # come Inserisci_Foto_sotto_Varianti: codice in colonna A
        modo, cod, riga = "colonna A", [1], 1
    prima = riga + 1
    ultima = _ultima_riga(ws, cod[0], prima)
    codici = []
    visti = set()
    for r in range(prima, ultima + 1):
        k = codice_riga(ws, r, cod)
        if k and k not in visti:
            visti.add(k)
            codici.append(k)
    da_compilare = [n for n, c in intest.items() if n in CAMPI_ANAGRAFICA and c not in cod] if modo != "colonna A" else []
    a = Analisi(fogli=list(wb.sheetnames), foglio=ws.title, riga_intestazione=riga, modo=modo, colonne_codice=cod,
                intestazioni=intest if modo != "colonna A" else {}, prima_riga=prima, ultima_riga=ultima,
                codici=codici, colonna_foto=intest.get("FOTO", 0) if modo != "colonna A" else 0,
                colonne_da_compilare=da_compilare)
    if modo == "colonna A":
        a.avvisi.append("Nessuna intestazione MODELLO o MODELLOVARIANTE nelle prime 30 righe: il codice si legge "
                        "dalla colonna A a partire dalla riga 2 e si possono solo mettere le foto sotto i blocchi.")
    if not codici:
        a.avvisi.append("Nessun codice da elaborare sotto l'intestazione.")
    if contenuto is not None and contenuto[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":     # .xls (OLE)
        a.avvisi.append("File .xls (Excel 97-2003): si restituisce come .xlsx. Si conservano valori, formati "
                        "dei numeri, caratteri, colori di sfondo, larghezze, altezze e celle unite; non bordi, "
                        "formule (resta il valore), immagini e commenti.")
    elif contenuto is not None:
        persi = oggetti_persi(contenuto)
        if persi:
            a.avvisi.append("Il file contiene " + ", ".join(persi) + ": nel file elaborato non ci saranno più. "
                            "Immagini, grafici e commenti restano.")
    if any("," in k for k in codici):
        a.avvisi.append("Alcuni codici contengono una virgola: la funzione del gestionale li spezza, per loro "
                        "anagrafica e foto non si trovano.")
    return a


# ---------------------------------------------------------------- foto dei codici

def percorsi_foto(fonte, codici: list, dati: dict) -> tuple[dict, dict]:
    """codice -> (percorso, foto PIL) e codice -> 'MODELLO'/'VARIANTE' per i codici trattati come Modello.
    Prima la foto della variante; per i codici senza foto e senza anagrafica i candidati del Modello,
    nell'ordine di priorità, fino al primo file che si apre."""
    trovate, come_modello = {}, {}
    for k, p in fonte.foto_varianti(codici).items():
        foto = immagini.apri_foto(p) if p else None
        if foto is not None:
            trovate[k] = (p, foto)
    mancanti = [k for k in codici if k not in trovate and k not in dati]
    if mancanti:
        for chiave, candidati in fonte.foto_modelli(mancanti).items():
            for p, origine in candidati:
                foto = immagini.apri_foto(p)
                if foto is not None:
                    trovate[chiave] = (p, foto)
                    come_modello[chiave] = origine
                    break
    return trovate, come_modello


# ---------------------------------------------------------------- inserimento di righe

def inserisci_righe(ws, prima_di: int, quante: int) -> None:
    """Righe vuote prima della riga `prima_di`: sposta celle, altezze delle righe e celle unite."""
    ws.insert_rows(prima_di, quante)
    altezze = {r: d.height for r, d in ws.row_dimensions.items() if r >= prima_di and d.height}
    for r in sorted(altezze, reverse=True):
        ws.row_dimensions[r].height = None
    for r, h in altezze.items():
        ws.row_dimensions[r + quante].height = h
    for rng in list(ws.merged_cells.ranges):
        if rng.min_row >= prima_di:
            rng.shift(0, quante)


def separa_blocchi(ws, colonne: list, prima: int, ultima: int) -> tuple[int, int]:
    """Almeno RIGHE_VUOTE_TRA_BLOCCHI righe vuote fra un blocco di righe con lo stesso codice e il
    successivo (Separa_Blocchi_Articoli). Restituisce (righe inserite, nuova ultima riga)."""
    inserite, r = 0, prima
    while r <= ultima and not codice_riga(ws, r, colonne):
        r += 1
    while r <= ultima:
        fine = r
        while fine + 1 <= ultima and codice_riga(ws, fine + 1, colonne) == codice_riga(ws, r, colonne):
            fine += 1
        succ = fine + 1
        while succ <= ultima and not codice_riga(ws, succ, colonne):
            succ += 1
        if succ > ultima:
            break
        vuote = succ - fine - 1
        if vuote < RIGHE_VUOTE_TRA_BLOCCHI:
            n = RIGHE_VUOTE_TRA_BLOCCHI - vuote
            inserisci_righe(ws, succ, n)
            inserite += n
            ultima += n
            succ += n
        r = succ
    return inserite, ultima


# ---------------------------------------------------------------- elaborazione

def elabora(contenuto: bytes, nome_file: str, fonte, foglio: str | None = None,
            foto_sotto: bool = False) -> tuple[bytes, Riepilogo]:
    """Elabora il file e restituisce il file nuovo e il riepilogo.
    `fonte`: dati_articoli(codici, per_modello_variante), foto_varianti(codici), foto_modelli(codici)."""
    wb = apri(contenuto, nome_file)
    a = analizza(wb, foglio)
    ws = wb[a.foglio]
    rp = Riepilogo(righe=a.righe, codici=len(a.codici))
    if not a.codici:
        raise ErroreFile("Nessun codice da elaborare sotto l'intestazione.")
    if a.modo == "colonna A" and not a.colonna_foto and not foto_sotto:
        raise ErroreFile("Senza intestazione MODELLO o MODELLOVARIANTE si possono solo mettere le foto sotto i "
                         "blocchi di righe.")
    if a.colonna_foto:
        rp.modo_foto = "colonna"
    elif foto_sotto:
        rp.modo_foto = "sotto"

    dati = {}
    if a.modo != "colonna A":
        dati = fonte.dati_articoli(a.codici, a.modo == "modello+variante")
    rp.codici_trovati = sum(1 for k in a.codici if k in dati)
    foto, come_modello = ({}, {})
    if rp.modo_foto:
        foto, come_modello = percorsi_foto(fonte, a.codici, dati)
    rp.codici_come_modello = len(come_modello)
    rp.con_foto_modello = sum(1 for v in come_modello.values() if v == "MODELLO")
    rp.con_foto_prima_variante = rp.codici_come_modello - rp.con_foto_modello

    # anagrafica
    compilate = set()
    for r in range(a.prima_riga, a.ultima_riga + 1):
        k = codice_riga(ws, r, a.colonne_codice)
        if not k or k not in dati:
            continue
        for nome, col in a.intestazioni.items():
            if col in a.colonne_codice or nome not in dati[k]:
                continue
            ws.cell(r, col).value = dati[k][nome]
            rp.celle_compilate += 1
            compilate.add(nome)
    rp.colonne_compilate = [n for n in a.intestazioni if n in compilate]

    senza = []
    if rp.modo_foto == "colonna":
        col = a.colonna_foto
        lett = get_column_letter(col)
        dim = ws.column_dimensions[lett]
        if (dim.width or immagini.LARGHEZZA_COLONNA_STD) < LARGHEZZA_MIN_COLONNA_FOTO:
            dim.width = LARGHEZZA_MIN_COLONNA_FOTO
        rp.foto_tolte = togli_immagini(ws, col, a.prima_riga, a.ultima_riga)   # file già elaborato: niente doppioni
        for r in range(a.prima_riga, a.ultima_riga + 1):
            ws.row_dimensions[r].height = ALTEZZA_RIGA_FOTO
        h_max = ALTEZZA_FOTO_CM * immagini.PX_PER_CM
        w_max = LARGHEZZA_MAX_FOTO_CM * immagini.PX_PER_CM
        for r in range(a.prima_riga, a.ultima_riga + 1):
            k = codice_riga(ws, r, a.colonne_codice)
            if not k:
                continue
            if k not in foto:
                if k not in senza:
                    senza.append(k)
                continue
            w, h = immagini.misura(foto[k][1], h_max, w_max)
            x = (immagini.px_colonna(ws, col) - w) / 2
            y = (immagini.px_riga(ws, r) - h) / 2
            immagini.inserisci(ws, foto[k][1], col, r, x, y, w, h)
            rp.foto_inserite += 1
    elif rp.modo_foto == "sotto":
        col = a.colonne_codice[0]
        rp.foto_tolte = togli_immagini(ws, col)          # come Inserisci_Foto_sotto_Varianti
        rp.righe_vuote_inserite, ultima = separa_blocchi(ws, a.colonne_codice, a.prima_riga, a.ultima_riga)
        for r in range(a.prima_riga, ultima + 1):
            k = codice_riga(ws, r, a.colonne_codice)
            if not k or k == codice_riga(ws, r + 1, a.colonne_codice):
                continue                               # non è l'ultima riga del blocco
            if k not in foto:
                if k not in senza:
                    senza.append(k)
                continue
            h = sum(immagini.px_riga(ws, r + 1 + j) for j in range(RIGHE_FOTO_SOTTO))
            w, h = immagini.misura(foto[k][1], h)
            immagini.inserisci(ws, foto[k][1], col, r + 1, 0, 0, w, h)
            rp.foto_inserite += 1
    rp.senza_foto = senza
    if a.modo != "colonna A":
        rp.non_trovati = [k for k in a.codici if k not in dati and k not in come_modello]

    for w in wb.worksheets:
        w.sheet_view.tabSelected = w.title == a.foglio
    wb.active = wb.sheetnames.index(a.foglio)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), rp
