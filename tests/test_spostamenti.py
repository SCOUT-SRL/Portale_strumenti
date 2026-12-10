"""Spostamenti tra negozi (macro Spostamento_PreparazioneProspetto_ver_1e2 e Spostamenti_genera_file) e
ordinamento come Excel. Dati finti; il confronto con la macro vera è descritto nel README."""

import io
import re

import pytest
from conftest import FonteFinta
from openpyxl import Workbook, load_workbook

from portale.app import crea_app
from portale.file_excel import ErroreFile
from portale.ordina_excel import NA, confronta, confronta_testo, ordina
from portale.ordina_excel import testo as come_testo
from portale.strumenti import spostamenti as sp

TAGLIE = ["S", "M\n25", 10.5]


def report(righe, info=("Brand", "TG"), taglie=TAGLIE):
    wb = Workbook()
    ws = wb.active
    ws.append(["Negozio", "ModelloVariante", *info, "Evidence", *taglie])
    for r in righe:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def fasce(coppie=(("BOLOGNA", "2A"), ("ROMA", "A"), ("FORLI", "B"), ("MODENA", "B"))):
    wb = Workbook()
    ws = wb.active
    ws.title = "Foglio1"
    ws.append(["Negozio", "FasciaPrezzo"])
    for c in coppie:
        ws.append(list(c))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def es(neg, mv, brand, valori):
    return [neg, mv, brand, "Z", "1-Esistenza", *valori]


def ve(neg, mv, brand, valori, ev="0-Venduto"):
    return [neg, mv, brand, "Z", ev, *valori]


RIGHE = [
    es("ROMA", "MV1", "LEVI'S", [1, 2, 0]), ve("ROMA", "MV1", "LEVI'S", [1, 1, 0]),          # venduto 2
    es("BOLOGNA", "MV1", "LEVI'S", [0, 1, 1]), ve("BOLOGNA", "MV1", "LEVI'S", [2, 0, 0]),    # venduto 2, fascia 2A
    es("FORLI", "MV1", "LEVI'S", [3, -1, 0]), ve("FORLI", "MV1", "LEVI'S", [5, 0, -2]),      # venduto 5 (neg -> 0)
    es("CENTERGROSS", "MV1", "LEVI'S", [9, 9, 9]), ve("CENTERGROSS", "MV1", "LEVI'S", [1, 0, 0]),
    es("C/LAVORO", "MV1", "LEVI'S", [7, 7, 7]), ve("C/LAVORO", "MV1", "LEVI'S", [0, 0, 0]),
    es("MODENA", "MV0", "ADIDAS", [2, 0, 0]), ve("MODENA", "MV0", "ADIDAS", [0, 0, 1]),
    es("PISA", "MV0", "ADIDAS", [1, 1, 0]), ve("PISA", "MV0", "ADIDAS", [3, 0, 0]),          # senza fascia
]


def prepara(righe=RIGHE, **k):
    dati, esito = sp.prepara(report(righe, **k), "Soldout.xlsx", fasce(), "FasceNegozi.xlsx")
    return load_workbook(io.BytesIO(dati)), esito


# ------------------------------------------------------------------ ordinamento come Excel

def test_ordine_excel():
    assert confronta(2, "a") < 0 and confronta("a", True) < 0 and confronta(True, NA) < 0
    assert confronta_testo("abc", "ABC") == 0 and confronta_testo("A1", "B0") < 0
    righe = [{"v": None}, {"v": "b"}, {"v": 3}, {"v": NA}, {"v": "A"}]
    asc = [r["v"] for r in ordina(righe, [(lambda r: r["v"], False)])]
    disc = [r["v"] for r in ordina(righe, [(lambda r: r["v"], True)])]
    assert asc == [3, "A", "b", NA, None] and disc == [NA, "b", "A", 3, None]       # vuote sempre in fondo
    stab = ordina([{"k": 1, "i": 0}, {"k": 1, "i": 1}, {"k": 0, "i": 2}], [(lambda r: r["k"], False)])
    assert [r["i"] for r in stab] == [2, 0, 1]
    assert come_testo(2.0) == "2" and come_testo(2.5) == "2,5" and come_testo(None) == ""


# ------------------------------------------------------------------ fase 1

def _dettaglio(ws):
    return [r for r in ws.iter_rows(min_row=4, values_only=True) if r[0]]


def test_ordine_e_valori_come_la_macro():
    wb, esito = prepara()
    ws = wb["Foglio1"]
    intest = [c.value for c in ws[1]]
    assert intest[:11] == ["Negozio", "ModelloVariante", "A Negozio", "Fasce", "Brand", "TG", "Prima riga",
                           "Ultima Riga", "Evidence", "Venduto", "S"]
    assert intest[10:] == TAGLIE * 5
    righe = _dettaglio(ws)
    # Brand ADIDAS prima di LEVI'S; in MV1: venduto decrescente (FORLI 5, poi ROMA/BOLOGNA 2 -> fascia 2A prima
    # di A), Z_CENTERGROSS con venduto negativo in fondo; C/LAVORO tolto
    assert [r[0] for r in righe] == ["PISA", "MODENA", "FORLI", "BOLOGNA", "ROMA", "Z_CENTERGROSS"]
    assert [r[9] for r in righe] == [3, 1, 5, 2, 2, -1]
    assert righe[0][3] == "#N/A" and righe[1][3] == "B" and righe[3][3] == "2A"
    assert righe[2][10:13] == (3, 0, 0)                     # esistenza negativa -> 0
    assert righe[2][13:16] == (3, 0, 0)                     # Disponibilità = copia delle esistenze
    assert ("Negozi tolti", "C/LAVORO (2)") in esito.voci
    assert any("PISA" in a for a in esito.avvisi) and not any("Z_CENTERGROSS" in a for a in esito.avvisi)


def test_subtotali_aree_e_formule():
    wb, _ = prepara()
    ws = wb["Foglio1"]
    assert ws["B2"].value == "Preparato" and ws["K2"].value == "=SUBTOTAL(9,K4:K10)"
    assert ws["B3"].value == "MV0 Totale" and ws["K3"].value == "=SUBTOTAL(9,K4:K5)"
    assert ws["B6"].value == "MV1 Totale" and ws["K6"].value == "=SUBTOTAL(9,K7:K10)"
    assert [ws.row_dimensions[r].outline_level for r in range(2, 8)] == [0, 1, 2, 2, 1, 2]
    assert ws["G7"].value == 7 and ws["H7"].value == 10        # Prima riga / Ultima Riga del gruppo MV1
    assert sorted(str(m) for m in ws.merged_cells.ranges) == ["N2:P3", "Q2:S2", "T2:V3", "W2:Y3"]
    assert ws["N2"].value == "Disponibilità" and ws["Q2"].value == "Scenario"
    assert ws["T2"].value == "Da Spedire" and ws["W2"].value == "Da Ricevere"
    assert ws["Q7"].value == ('=IF($A7="","",IF($A7=$C7,"Errore",IF($C7<>"",K7-N7,'
                              'SUMIFS(N$7:N$10,$A$7:$A$10,$A7)+SUMIFS(N$7:N$10,$C$7:$C$10,$A7))))')
    assert ws["T7"].value == '=IF($C7<>"",N7,"")'
    assert ws["W7"].value == "=SUMIF($C$7:$C$10,$A7,N$7:N$10)"
    assert ws["Q6"].fill.fgColor.rgb == sp.ARANCIO and ws["T6"].fill.fgColor.theme == 4
    assert all(ws.column_dimensions[c].hidden for c in "DEFGHIJ") and not ws.column_dimensions["K"].hidden
    assert ws.freeze_panes == "D3" and ws.sheet_view.showZeros is False
    f2 = wb["Foglio2"]
    assert [c.value for c in f2[1]][:7] == ["Negozio", "ModelloVariante", "Ctrl", "Brand", "TG", "Evidence", "Somma"]
    assert f2["C2"].value == "BOLOGNA_LEVI'S_MV1" and f2["G2"].value == "=SUM(H2:J2)"


def test_sellout_con_acquisito():
    """Sellout: 2-Esistenza, 1-Venduto (rinominato 0-Venduto) e 0-Acquisito; le esistenze restano nel prospetto."""
    righe = []
    for neg, v in (("ROMA", 1), ("BOLOGNA", 4)):
        righe += [ve(neg, "MV1", "X", [5, 5, 5], "0-Acquisito"), ve(neg, "MV1", "X", [v, 0, 0], "1-Venduto"),
                  ve(neg, "MV1", "X", [1, 1, 1], "2-Esistenza")]
    wb, esito = prepara(righe)
    det = _dettaglio(wb["Foglio1"])
    assert [(r[0], r[8], r[9]) for r in det] == [("BOLOGNA", "2-Esistenza", 4), ("ROMA", "2-Esistenza", 1)]
    assert ("Righe di venduto (Foglio2)", 4) in esito.voci


def test_senza_brand_e_venduto_mancante():
    righe = [[n, "MV1", "Z", "1-Esistenza", 1, 0, 0] for n in ("ROMA", "FORLI")] + [
        ["ROMA", "MV1", "Z", "0-Venduto", 2, 0, 0]]
    wb, esito = prepara(righe, info=("TG",))
    det = _dettaglio(wb["Foglio1"])
    assert [(r[0], r[8]) for r in det] == [("FORLI", "#N/A"), ("ROMA", 2)]   # #N/D prima nel decrescente
    assert wb["Foglio2"]["C2"].value == "ROMA_MV1"
    assert any("senza la riga di venduto" in a for a in esito.avvisi)


@pytest.mark.parametrize("righe, intest, messaggio", [
    ([es("ROMA", "MV1", "X", [1, 1, 1])], None, "righe di venduto"),
    ([ve("ROMA", "MV1", "X", [1, 1, 1])], None, "solo righe di venduto"),
    ([], None, "riga 2 è vuota"),
    ([es("ROMA", "MV1", "X", [1, 1, 1])], ["Negozi", "ModelloVariante"], "A1"),
])
def test_report_non_compatibile(righe, intest, messaggio):
    dati = report(righe)
    if intest:
        wb = load_workbook(io.BytesIO(dati))
        wb.active["A1"] = intest[0]
        buf = io.BytesIO()
        wb.save(buf)
        dati = buf.getvalue()
    with pytest.raises(ErroreFile, match=messaggio):
        sp.prepara(dati, "r.xlsx", fasce(), "f.xlsx")


def test_troppe_taglie():
    with pytest.raises(ErroreFile, match="eccessivo"):
        sp.prepara(report([es("ROMA", "M", "X", [1] * 31)], taglie=[str(i) for i in range(31)]), "r.xlsx",
                   fasce(), "f.xlsx")


# ------------------------------------------------------------------ fase 2

def compila(dati_prospetto, modifiche):
    wb = load_workbook(io.BytesIO(dati_prospetto))
    ws = wb["Foglio1"]
    for cella, v in modifiche.items():
        ws[cella] = v
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _prospetto(info=("Brand", "TG")):
    return sp.prepara(report(RIGHE, info=info), "Soldout.xlsx", fasce(), "F.xlsx")[0]


def test_fase2_come_la_macro():
    # righe: 4 PISA, 5 MODENA (MV0) | 7 FORLI, 8 BOLOGNA, 9 ROMA, 10 Z_CENTERGROSS (MV1)
    dati = compila(_prospetto(), {"C7": "ROMA", "N7": 2, "C10": "BOLOGNA", "C4": "MODENA", "C8": ""})
    out, esito = sp.genera(dati, "p.xlsx")
    wb = load_workbook(io.BytesIO(out))
    assert wb.sheetnames == ["FORLI", "PISA", "Z_CENTERGROSS"]
    ws = wb["FORLI"]
    assert [c.value for c in ws[1]] == ["Negozio", "ModelloVariante", "A Negozio", "Brand", "TG", "S", "M\n25",
                                        "10,5"]
    assert [c.value for c in ws[2]] == ["FORLI", "MV1", "ROMA", "LEVI'S", "Z", 2, 0, 0]
    assert ws["F2"].number_format == sp.FORMATO_TAGLIE and ws["A1"].font.b
    assert [c.value for c in wb["Z_CENTERGROSS"][2]][:3] == ["Z_CENTERGROSS", "MV1", "BOLOGNA"]
    assert esito.voci[0] == ("Righe da spedire", 3)


def test_fase2_colonna_ta():
    dati = sp.prepara(report(RIGHE, info=("Brand", "ta")), "S.xlsx", fasce(), "F.xlsx")[0]
    dati = compila(dati, {"C7": "ROMA", "N7": 1, "C9": "BOLOGNA"})
    wb = load_workbook(io.BytesIO(sp.genera(dati, "p.xlsx")[0]))
    assert wb["FORLI"]["E2"].value == "Parziale" and wb["ROMA"]["E2"].value in (None, "")


def test_fase2_ordinata_per_destinazione_e_con_valori_salvati():
    dati = compila(_prospetto(), {"C9": "Z_CENTERGROSS", "C8": "FORLI", "C7": "BOLOGNA", "T7": 9})
    wb = load_workbook(io.BytesIO(sp.genera(dati, "p.xlsx")[0]))
    assert wb["FORLI"]["F2"].value == 9                       # valore scritto a mano nell'area Da Spedire


@pytest.mark.parametrize("modifiche, messaggio", [
    ({"C7": "PARIGI"}, "C7: 'PARIGI' non è tra i negozi"),
    ({"C7": "FORLI"}, "uguale al negozio della riga"),
    ({"C7": "romaa"}, "'romaa' non è tra i negozi"),
    ({}, "Nessun dato valido"),
    ({"C7": "ROMA", "N7": 0, "O7": 0, "P7": 0}, "Nessun dato valido"),
])
def test_fase2_errori(modifiche, messaggio):
    with pytest.raises(ErroreFile, match=re.escape(messaggio)):
        sp.genera(compila(_prospetto(), modifiche), "p.xlsx")


def test_fase2_file_sbagliato():
    with pytest.raises(ErroreFile, match="Foglio1"):
        sp.genera(report(RIGHE), "f.xlsx")


# ------------------------------------------------------------------ pagine

CFG = {"accesso": {"dominio": "SCOUT", "amministratori": []},
       "reparti": [{"id": "distribuzione", "nome": "Distribuzione", "gruppi": ["Portale_Distribuzione"]}],
       "strumenti": {"spostamenti": {"reparti": ["distribuzione"]}}}
GRUPPI = {"cbolla": ["Portale_Distribuzione"], "altro": []}


@pytest.fixture
def client(tmp_path):
    app = crea_app(dict(CFG, dati=str(tmp_path)), FonteFinta(), riconosci=lambda r: r.headers.get("X-Utente"),
                   gruppi_di=lambda l: GRUPPI.get(l, []))
    app.config["TESTING"] = True

    def _c(login):
        c = app.test_client()
        c.environ_base["HTTP_X_UTENTE"] = f"SCOUT\\{login}"
        return c
    _c.app = app
    return _c


def test_pagine_due_fasi(client):
    c = client("cbolla")
    assert client("altro").get("/strumenti/spostamenti/").status_code == 403
    assert "Fase 1" in c.get("/strumenti/spostamenti/").get_data(as_text=True)
    r = c.post("/strumenti/spostamenti/prepara", content_type="multipart/form-data",
               data={"file": (io.BytesIO(report(RIGHE)), "Soldout.xlsx"), "fasce": (io.BytesIO(fasce()), "F.xlsx")})
    testo_pagina = r.get_data(as_text=True)
    assert "Fase 1 fatta" in testo_pagina and "Soldout_lavorato.xlsx" in testo_pagina and "PISA" in testo_pagina
    link = re.search(r'href="(/strumenti/spostamenti/scarica/1/[0-9a-f]{32})"', testo_pagina).group(1)
    f = c.get(link)
    assert f.status_code == 200 and "Soldout_lavorato.xlsx" in f.headers["Content-Disposition"]
    assert client("altro").get(link).status_code == 403
    dati = compila(f.data, {"C7": "ROMA"})
    r = c.post("/strumenti/spostamenti/genera", content_type="multipart/form-data",
               data={"file": (io.BytesIO(dati), "Soldout_lavorato.xlsx")})
    testo_pagina = r.get_data(as_text=True)
    assert "Fase 2 fatta" in testo_pagina
    link = re.search(r'href="(/strumenti/spostamenti/scarica/2/[0-9a-f]{32})"', testo_pagina).group(1)
    f = c.get(link)
    assert "Riepiloghi_Spostamenti.xlsx" in f.headers["Content-Disposition"]
    assert load_workbook(io.BytesIO(f.data)).sheetnames == ["FORLI"]
    assert c.get(link.replace("/2/", "/1/")).status_code == 404               # token di un'altra fase
    reg = client.app.extensions["portale"]["registro"].ultimi()
    assert reg[0]["dettaglio"].startswith("fase 2") and reg[1]["dettaglio"].startswith("fase 1")


def test_pagine_errori_nella_fase_giusta(client):
    c = client("cbolla")
    t = c.post("/strumenti/spostamenti/genera", content_type="multipart/form-data",
               data={"file": (io.BytesIO(compila(_prospetto(), {"C7": "PARIGI"})), "p.xlsx")}).get_data(as_text=True)
    assert "PARIGI" in t and t.index("PARIGI") > t.index("Fase 2")
    t = c.post("/strumenti/spostamenti/prepara", content_type="multipart/form-data", data={}).get_data(as_text=True)
    assert "Scegliere il report Soldout" in t


# ------------------------------------------------------------------ fasce in uso (decisione 10/12/2026)

def test_fasce_predefinite_senza_caricare(client):
    """Senza file nuovo si usa quello in uso: all'inizio la copia di CBOLLA-PORT in risorse/."""
    c = client("cbolla")
    pagina = c.get("/strumenti/spostamenti/").get_data(as_text=True)
    assert "gvalente importato il 10/12/2026" in pagina and "66 negozi" in pagina
    t = c.post("/strumenti/spostamenti/prepara", content_type="multipart/form-data",
               data={"file": (io.BytesIO(report(RIGHE)), "S.xlsx")}).get_data(as_text=True)
    assert "Fase 1 fatta" in t and "PISA" in t                   # PISA non c'è nel file (c'è PISA2)
    f = c.get("/strumenti/spostamenti/fasce")
    assert f.status_code == 200 and "FasceNegozi.xlsx" in f.headers["Content-Disposition"]
    assert len(sp.leggi_fasce(f.data, "F.xlsx")) == 66


def test_fasce_nuove_diventano_quelle_in_uso(client):
    c = client("cbolla")
    t = c.post("/strumenti/spostamenti/prepara", content_type="multipart/form-data",
               data={"file": (io.BytesIO(report(RIGHE)), "S.xlsx"),
                     "fasce": (io.BytesIO(fasce()), "Fasce dicembre.xlsx")}).get_data(as_text=True)
    assert "Da ora il file delle fasce in uso per tutti è Fasce dicembre.xlsx (4 negozi)" in t
    pagina = client("cbolla").get("/strumenti/spostamenti/").get_data(as_text=True)
    from datetime import date
    assert f"cbolla importato il {date.today():%d/%m/%Y}" in pagina and "4 negozi" in pagina
    # file non valido: errore e nessuna modifica a quello in uso
    t = c.post("/strumenti/spostamenti/prepara", content_type="multipart/form-data",
               data={"file": (io.BytesIO(report(RIGHE)), "S.xlsx"),
                     "fasce": (io.BytesIO(b"x"), "rotto.xlsx")}).get_data(as_text=True)
    assert "File FasceNegozi non valido" in t
    assert "4 negozi" in c.get("/strumenti/spostamenti/").get_data(as_text=True)


# ------------------------------------------------------------------ proposte accettate il 10/12/2026

def test_report_ori_con_taglie_sopra():
    """Report "ori": taglie di ogni tabella nelle righe sopra l'intestazione; si uniscono dall'alto in basso."""
    wb = Workbook()
    ws = wb.active
    ws.append([None, None, None, "Z", None, "3XS", "XXS"])
    ws.append([None, None, None, "E", None, "UNI", None])
    ws.append([None, None, None, "C", None, "21", "22"])
    ws.append(["Negozio", "ModelloVariante", "Brand", "TG", "Evidence"])
    ws.append(es("ROMA", "MV1", "X", [1, 2]))
    ws.append(ve("ROMA", "MV1", "X", [1, 0]))
    buf = io.BytesIO()
    wb.save(buf)
    info, taglie, righe, _, sopra = sp.leggi_report(buf.getvalue(), "ori.xlsx")
    assert taglie == ["3XS\nUNI\n21", "XXS\n22"] and sopra == 3 and info == ["Brand", "TG"]
    assert righe[0].valori == [1, 2]
    _, esito = sp.prepara(buf.getvalue(), "ori.xlsx", fasce(), "f.xlsx")
    assert any("righe 1-3" in a for a in esito.avvisi)
    assert sp._intest_unita([None, "31"]) == 31 and sp._intest_unita(["10,5"]) == 10.5


def test_fase2_corregge_maiuscole():
    out, esito = sp.genera(compila(_prospetto(), {"C7": "roma", "C9": " Bologna "}), "p.xlsx")
    wb = load_workbook(io.BytesIO(out))
    assert wb["FORLI"]["C2"].value == "ROMA" and wb["ROMA"]["C2"].value == "BOLOGNA"
    assert "Corretti 2 nomi" in esito.avvisi[0] and "C7 'roma' → 'ROMA'" in esito.avvisi[0]
    with pytest.raises(ErroreFile, match="uguale al negozio della riga"):
        sp.genera(compila(_prospetto(), {"C7": "forli"}), "p.xlsx")
