import pandas as pd

from mosaico_lib.controlli import esegui_verifica
from mosaico_lib.dashboard.riepiloghi import (
    calcola_errori_elementari, calcola_sintesi_regioni, filtra_regioni,
)
from mosaico_lib.preparazione import prepara_dati
from streamlit.testing.v1 import AppTest

from conftest import ROOT


def test_percentuali_record_e_id_distinti():
    frame = pd.DataFrame({
        "cod_reg": ["12"] * 4, "nome_regione": ["Lazio"] * 4, "regione_label": ["12 - Lazio"] * 4,
        "id_procedi": ["12_A", "12_A", None, "12_B"], "esito_ok": [True, False, False, True],
        "ha_perimetrazione": [True, True, False, False], "errore_comune_effettivo": [False] * 4,
        "errore_perimetrazione_effettivo": [False] * 4,
    })
    r = calcola_sintesi_regioni(frame).iloc[0]
    assert (r.n_record, r.n_id_distinti, r.n_record_senza_id) == (4, 2, 1)
    assert (r.n_ok, r.n_errori, r.perc_ok, r.perc_errori, r.perc_con_perimetrazione) == (2, 2, 50, 50, 50)
    assert filtra_regioni(frame, []).empty
    assert len(filtra_regioni(frame, ["12 - Lazio"])) == 4


def test_criticita_non_spaziali_e_sovrapposte():
    frame = pd.DataFrame({
        "cod_reg": ["12"] * 3, "nome_regione": ["Lazio"] * 3, "regione_label": ["12 - Lazio"] * 3,
        "tipo_errore": ["OK_COMUNE_SECONDARIO", "ID_PROCEDIMENTO_ASSENTE;PUNTO_GEOMETRIA_ASSENTE", "PUNTO_GEOMETRIA_ASSENTE"],
    })
    counts = calcola_errori_elementari(frame).set_index("errore").conteggio.to_dict()
    assert counts == {"ID_PROCEDIMENTO_ASSENTE": 1, "PUNTO_GEOMETRIA_ASSENTE": 2}


def test_dashboard_filtro_fonte_e_ricerca_indipendente(originali):
    path, cfg = originali
    prepara_dati(cfg)
    esegui_verifica(cfg, "entrambe")
    app = AppTest.from_file(str(ROOT / "scripts/verifica_geometrie_dashboard.py"), default_timeout=30).run()
    app.text_input[0].set_value(str(path))
    app.selectbox[0].set_value("mosaico").run()
    assert not app.exception and not app.error and not app.warning
    assert {m.label: m.value for m in app.metric}["Record controllati"] == "3"
    assert any("Record senza ID: 1" in c.value for c in app.caption)
    assert {m.label: m.value for m in app.metric}["Con errori o anomalie"] == "1"
    assert any("secondario inclusi nel totale OK — 1." in c.value for c in app.caption)
    assert any(e.label == "Come leggere gli esiti e i report" for e in app.expander)
    assert any("modalità " in m.value.replace("\n", " ") for m in app.markdown)

    assert any("200 m" in c.value for c in app.caption)
    app.multiselect[0].set_value([]).run()
    assert not app.exception and not app.error
    assert sum("Seleziona almeno una regione" in i.value for i in app.info) == 3
    app.session_state["sezione_dashboard"] = "Mappa da ID"
    app.run()
    assert app.session_state["sezione_dashboard"] == "Mappa da ID"
    app.text_area[0].set_value("12_A").run()
    assert app.session_state["sezione_dashboard"] == "Mappa da ID"
    assert not app.exception and not app.error
    assert {m.label: m.value for m in app.metric}["ID trovati"] == "1"
    app.text_area[0].set_value("12_A 12_B").run()
    assert not app.exception and not app.error
    assert app.session_state["sezione_dashboard"] == "Mappa da ID"
    assert {m.label: m.value for m in app.metric}["ID trovati"] == "2"
    app.text_area[0].set_value("").run()
    assert not app.exception and not app.error
    assert app.session_state["sezione_dashboard"] == "Mappa da ID"
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.session_state["sezione_dashboard"] == "Mappa da ID"

    app.selectbox[0].set_value("trasmessi").run()
    assert not app.exception and not app.error
    assert {m.label: m.value for m in app.metric}["Record controllati"] == "2"
