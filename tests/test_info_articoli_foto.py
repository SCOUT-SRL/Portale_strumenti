"""Info articoli e foto: stesso comportamento delle macro, con dati finti."""

import io

import pytest
from openpyxl import Workbook, load_workbook

from conftest import FonteFinta, articolo, foto_finta, xlsx
from portale.strumenti import info_articoli_foto as iaf


def _apri(contenuto):
    return load_workbook(io.BytesIO(contenuto))


def _ancore(ws):
    """[(colonna, riga) dell'angolo in alto a sinistra, 1-based] delle immagini."""
    return sorted((im.anchor._from.col + 1, im.anchor._from.row + 1) for im in ws._images)


# ------------------------------------------------------------------ analisi

def test_intestazione_sotto_il_titolo_e_modello_variante():
    f = xlsx([["MODELLO", "VARIANTE", "BRAND", "Altro"], ["M1", "AA", None, "x"], ["M1", "BB"], ["M1", "AA"]],
             titolo_righe=2)
    a = iaf.analizza(iaf.apri(f, "a.xlsx"))
    assert a.riga_intestazione == 3 and a.modo == "modello+variante"
    assert a.codici == ["M1AA", "M1BB"] and a.righe == 3
    assert a.colonne_da_compilare == ["BRAND"] and a.colonna_foto == 0


def test_intestazioni_senza_spazi_e_maiuscole():
    f = xlsx([["Modello Variante", "brand", "Descrizione Modello", "foto"], ["M1AA"]])
    a = iaf.analizza(iaf.apri(f, "a.xlsx"))
    assert a.modo == "modellovariante"
    assert a.colonne_da_compilare == ["BRAND", "DESCRIZIONEMODELLO"] and a.colonna_foto == 4


def test_solo_modello():
    a = iaf.analizza(iaf.apri(xlsx([["MODELLO", "COLORE"], ["M1"]]), "a.xlsx"))
    assert a.modo == "modello" and a.codici == ["M1"]


def test_senza_intestazione_codice_dalla_colonna_a():
    a = iaf.analizza(iaf.apri(xlsx([["Codice", "Qta"], ["M1AA", 1], ["M1AA", 2], ["M2BB", 1]]), "a.xlsx"))
    assert a.modo == "colonna A" and a.prima_riga == 2 and a.codici == ["M1AA", "M2BB"]
    assert a.colonne_da_compilare == [] and a.avvisi


def test_numeri_letti_come_testo():
    a = iaf.analizza(iaf.apri(xlsx([["MODELLO", "VARIANTE"], ["M1", 1.0], [12345, "01"]]), "a.xlsx"))
    assert a.codici == ["M11", "1234501"]


def test_file_xls_e_non_excel():
    with pytest.raises(iaf.ErroreFile, match="xlsx"):
        iaf.apri(b"qualsiasi", "vecchio.xls")
    with pytest.raises(iaf.ErroreFile):
        iaf.apri(b"non sono un excel", "finto.xlsx")


def test_immagini_presenti_nessun_avviso(tmp_path):
    from openpyxl.drawing.image import Image as XlImage
    wb = Workbook()
    ws = wb.active
    ws.append(["MODELLOVARIANTE"])
    ws.append(["M1AA"])
    ws.add_image(XlImage(foto_finta(tmp_path, "x.jpg")), "C3")
    buf = io.BytesIO()
    wb.save(buf)
    a = iaf.analizza(iaf.apri(buf.getvalue(), "a.xlsx"), contenuto=buf.getvalue())
    assert not any("perdono" in av or "non ci saranno" in av for av in a.avvisi)


def test_file_di_excel_con_casella_di_testo():
    """File fatto con Excel: immagine ritagliata, grafico, casella di testo, commento (tests/dati/oggetti_excel.xlsx)."""
    from pathlib import Path
    f = (Path(__file__).parent / "dati" / "oggetti_excel.xlsx").read_bytes()
    a = iaf.analizza(iaf.apri(f, "o.xlsx"), contenuto=f)
    assert any("caselle di testo" in av for av in a.avvisi)
    out, _ = iaf.elabora(f, "o.xlsx", FonteFinta({"M1AA": articolo("M1", "AA")}))
    ws = _apri(out).active
    assert len(ws._images) == 1 and len(ws._charts) == 1 and ws["A2"].comment is not None


def test_rielaborare_non_raddoppia_le_foto(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, foto={"M1AA": foto_finta(tmp_path, "1.jpg")})
    f = xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"], ["M1AA"]])
    una, _ = iaf.elabora(f, "a.xlsx", fonte)
    due, rp = iaf.elabora(una, "a.xlsx", fonte)
    assert len(_apri(due).active._images) == 2 and rp.foto_tolte == 2


def test_foto_sotto_toglie_le_vecchie_della_colonna(tmp_path):
    fonte = FonteFinta(foto={"M1AA": foto_finta(tmp_path, "1.jpg")})
    una, _ = iaf.elabora(xlsx([["MODELLOVARIANTE"], ["M1AA"]]), "a.xlsx", fonte, foto_sotto=True)
    due, rp = iaf.elabora(una, "a.xlsx", fonte, foto_sotto=True)
    assert len(_apri(due).active._images) == 1 and rp.foto_tolte == 1


def test_scelta_del_foglio():
    f = xlsx([["MODELLOVARIANTE"], ["M1AA"]], altri_fogli=["Secondo"])
    a = iaf.analizza(iaf.apri(f, "a.xlsx"), "Secondo")
    assert a.foglio == "Secondo" and a.fogli == ["Foglio1", "Secondo"] and a.modo == "colonna A"


# ------------------------------------------------------------------ anagrafica

def test_compila_colonne_e_non_tocca_il_codice():
    fonte = FonteFinta({"M1AA": articolo("M1", "AA"), "M2BB": articolo("M2", "BB")})
    f = xlsx([["MODELLO", "VARIANTE", "BRAND", "Colore", "ACQUISTOLORDO", "NOTE"],
              ["M1", "AA", None, None, None, "mia nota"], ["M9", "ZZ"], ["M2", "BB"]])
    out, rp = iaf.elabora(f, "a.xlsx", fonte)
    ws = _apri(out).active
    assert [c.value for c in ws[2]] == ["M1", "AA", "BRAND M1", "COLORE AA", 10.5, "mia nota"]
    assert ws["C3"].value is None and ws["C4"].value == "BRAND M2"
    assert rp.codici_trovati == 2 and rp.non_trovati == ["M9ZZ"] and rp.modo_foto == ""
    assert rp.colonne_compilate == ["BRAND", "COLORE", "ACQUISTOLORDO"]
    assert fonte.chiamate[0] == ("dati", ["M1AA", "M9ZZ", "M2BB"], True)
    assert not any(c[0] == "foto" for c in fonte.chiamate)          # senza colonna FOTO niente foto


def test_modellovariante_compila_anche_modello():
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")})
    out, _ = iaf.elabora(xlsx([["MODELLOVARIANTE", "MODELLO", "Variante X"], ["M1AA"]]), "a.xlsx", fonte)
    ws = _apri(out).active
    assert [c.value for c in ws[2]] == ["M1AA", "M1", None]


def test_modello_e_variante_hanno_la_precedenza_su_modellovariante():
    # come la macro: con MODELLO e VARIANTE il codice si legge da quelle due colonne
    a = iaf.analizza(iaf.apri(xlsx([["MODELLOVARIANTE", "MODELLO", "VARIANTE"], ["M1AA", "M1", "AA"]]), "a.xlsx"))
    assert a.modo == "modello+variante" and a.codici == ["M1AA"]


# ------------------------------------------------------------------ foto nella colonna FOTO

def test_foto_in_colonna(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA"), "M2BB": articolo("M2", "BB")},
                       foto={"M1AA": foto_finta(tmp_path, "m1.jpg"), "M2BB": str(tmp_path / "manca.jpg")})
    f = xlsx([["MODELLO", "VARIANTE", "FOTO"], ["M1", "AA"], ["M2", "BB"], ["M1", "AA"]], larghezze={"C": 5})
    out, rp = iaf.elabora(f, "a.xlsx", fonte)
    ws = _apri(out).active
    assert rp.foto_inserite == 2 and rp.senza_foto == ["M2BB"]      # file mancante = senza foto
    assert _ancore(ws) == [(3, 2), (3, 4)]
    assert all(im.anchor.tagname == "twoCellAnchor" and im.anchor.editAs == "twoCell" for im in ws._images)
    assert all(ws.row_dimensions[r].height == 100 for r in (2, 3, 4))
    assert ws.column_dimensions["C"].width == 21                     # larghezza minima della colonna FOTO


def test_foto_orizzontale_sta_nella_colonna_minima(tmp_path):
    # colonna stretta portata a 21 (152 px): la foto orizzontale larga 3,9 cm (147 px) non ne esce più
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, foto={"M1AA": foto_finta(tmp_path, "o.jpg", 1200, 400)})
    out, _ = iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"]], larghezze={"B": 5}), "a.xlsx", fonte)
    a = _apri(out).active._images[0].anchor
    assert a._from.col == a.to.col == 1 and a._from.colOff >= 0


def test_colonna_foto_gia_larga_non_si_stringe(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, foto={"M1AA": foto_finta(tmp_path, "v.jpg")})
    out, _ = iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"]], larghezze={"B": 30}), "a.xlsx", fonte)
    assert _apri(out).active.column_dimensions["B"].width == 30


def test_foto_misura_e_centrata(tmp_path):
    # foto verticale 400x600: alta 3,4 cm (128,5 px), larga 85,7 px; colonna larga 30 = 215 px
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, foto={"M1AA": foto_finta(tmp_path, "v.jpg")})
    out, _ = iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"]], larghezze={"B": 30}), "a.xlsx", fonte)
    im = _apri(out).active._images[0]
    da = im.anchor._from
    assert da.col == 1 and da.row == 1
    x = da.colOff / 9525
    assert abs(x - (215 - 85.7) / 2) < 1.5
    y = da.rowOff / 9525
    assert abs(y - (133.3 - 128.5) / 2) < 1.5


def test_foto_larga_limitata_a_39_cm(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, foto={"M1AA": foto_finta(tmp_path, "o.jpg", 1200, 400)})
    out, _ = iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"]], larghezze={"B": 40}), "a.xlsx", fonte)
    im = _apri(out).active._images[0]
    a = im.anchor
    larghezza = (a.to.colOff - a._from.colOff) / 9525 if a.to.col == a._from.col else None
    assert larghezza is not None and abs(larghezza - 3.9 / 2.54 * 96) < 1.5


def test_codice_come_modello_foto_del_modello_o_prima_variante(tmp_path):
    fonte = FonteFinta({}, foto={},
                       modelli={"M1": [(str(tmp_path / "manca.jpg"), "MODELLO"), (foto_finta(tmp_path, "a.jpg"), "MODELLO")],
                                "M2": [(foto_finta(tmp_path, "b.jpg"), "VARIANTE")]})
    out, rp = iaf.elabora(xlsx([["MODELLO", "FOTO"], ["M1"], ["M2"], ["M3"]]), "a.xlsx", fonte)
    assert rp.foto_inserite == 2 and rp.codici_come_modello == 2
    assert rp.con_foto_modello == 1 and rp.con_foto_prima_variante == 1
    assert rp.senza_foto == ["M3"] and rp.non_trovati == ["M3"]
    assert ("modelli", ["M1", "M2", "M3"]) in fonte.chiamate


def test_codice_con_anagrafica_non_cerca_foto_modello(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")}, modelli={"M1AA": [(foto_finta(tmp_path, "a.jpg"), "MODELLO")]})
    _, rp = iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"], ["M1AA"]]), "a.xlsx", fonte)
    assert rp.foto_inserite == 0 and rp.senza_foto == ["M1AA"]
    assert not any(c[0] == "modelli" for c in fonte.chiamate)


# ------------------------------------------------------------------ foto sotto le varianti

def _blocchi():
    # M1AA x2, una riga vuota, M2BB x1, 10 righe vuote, M3CC x2
    righe = [["MODELLOVARIANTE", "Negozio"], ["M1AA", "BO"], ["M1AA", "MI"], [None], ["M2BB", "RM"]]
    righe += [[None]] * 10 + [["M3CC", "TO"], ["M3CC", "PR"]]
    return righe


def test_foto_sotto_separa_i_blocchi_e_mette_le_foto(tmp_path):
    fonte = FonteFinta({"M1AA": articolo("M1", "AA")},
                       foto={"M1AA": foto_finta(tmp_path, "1.jpg"), "M2BB": foto_finta(tmp_path, "2.jpg"),
                             "M3CC": foto_finta(tmp_path, "3.jpg")})
    out, rp = iaf.elabora(xlsx(_blocchi()), "a.xlsx", fonte, foto_sotto=True)
    ws = _apri(out).active
    # dopo M1AA (righe 2-3) servono 8 vuote: ce n'era 1, ne entrano 7 -> M2BB alla riga 12
    assert ws["A12"].value == "M2BB" and ws["B12"].value == "RM"
    assert all(ws.cell(r, 1).value is None for r in range(4, 12))
    # tra M2BB e M3CC c'erano già 10 righe vuote: nessuna aggiunta
    assert ws["A23"].value == "M3CC" and ws["A24"].value == "M3CC"
    assert rp.righe_vuote_inserite == 7 and rp.foto_inserite == 3 and rp.modo_foto == "sotto"
    assert _ancore(ws) == [(1, 4), (1, 13), (1, 25)]                 # riga sotto l'ultima di ogni blocco
    im = sorted(ws._images, key=lambda i: i.anchor._from.row)[0]
    assert im.anchor.to.row - im.anchor._from.row == 7               # alta 7 righe


def test_foto_sotto_sposta_le_altezze_delle_righe(tmp_path):
    righe = [["MODELLOVARIANTE"], ["M1AA"], ["M2BB"]]
    wb = load_workbook(io.BytesIO(xlsx(righe)))
    wb.active.row_dimensions[3].height = 40
    buf = io.BytesIO()
    wb.save(buf)
    fonte = FonteFinta({}, foto={})
    out, rp = iaf.elabora(buf.getvalue(), "a.xlsx", fonte, foto_sotto=True)
    ws = _apri(out).active
    assert ws["A11"].value == "M2BB" and ws.row_dimensions[11].height == 40
    assert rp.senza_foto == ["M1AA", "M2BB"]


def test_senza_intestazione_solo_foto_sotto(tmp_path):
    fonte = FonteFinta(foto={"M1AA": foto_finta(tmp_path, "1.jpg")})
    f = xlsx([["Codice"], ["M1AA"], ["M2BB"]])
    with pytest.raises(iaf.ErroreFile):
        iaf.elabora(f, "a.xlsx", fonte)
    out, rp = iaf.elabora(f, "a.xlsx", fonte, foto_sotto=True)
    assert rp.foto_inserite == 1 and not any(c[0] == "dati" for c in fonte.chiamate)


def test_nessun_codice():
    with pytest.raises(iaf.ErroreFile, match="Nessun codice"):
        iaf.elabora(xlsx([["MODELLOVARIANTE", "FOTO"]]), "a.xlsx", FonteFinta())


def test_xlsm_resta_xlsm_e_foglio_scelto_attivo():
    f = xlsx([["x"]], altri_fogli=["Dati"])
    wb = load_workbook(io.BytesIO(f))
    wb["Dati"].append(["MODELLOVARIANTE", "BRAND"])
    wb["Dati"].append(["M1AA"])
    buf = io.BytesIO()
    wb.save(buf)
    out, _ = iaf.elabora(buf.getvalue(), "a.xlsx", FonteFinta({"M1AA": articolo("M1", "AA")}), foglio="Dati")
    wb2 = _apri(out)
    assert wb2.active.title == "Dati" and wb2["Dati"]["B2"].value == "BRAND M1"
