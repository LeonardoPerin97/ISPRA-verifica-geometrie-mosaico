"""Dashboard di consultazione: avviare con streamlit run."""

from pathlib import Path

import streamlit as st

from mosaico_lib.config import carica_config
from mosaico_lib.dashboard.dati import carica_controlli, firma_files
from mosaico_lib.dashboard.mappa import mostra_mappa
from mosaico_lib.dashboard.riepiloghi import (
    calcola_dettaglio_tipo_errore,
    calcola_errori_elementari,
    calcola_sintesi_regioni,
    filtra_regioni,
)
from mosaico_lib.dashboard.riepiloghi_ui import mostra_grafici, mostra_totali
from mosaico_lib.dashboard.tabella import mostra_record
from mosaico_lib.provenienza import avviso_verifica


NOMI_FONTI = {"trasmessi": "Dati trasmessi", "mosaico": "Dati caricati in MOSAICO"}


def main():
    st.set_page_config(page_title="Dashboard verifica geometrie", page_icon="🗺️", layout="wide")
    st.title("Verifica geometrie MOSAICO")
    st.caption("Consulta i risultati delle verifiche. La dashboard non rielabora gli input.")

    with st.sidebar:
        st.header("Input")
        config_path = st.text_input(
            "File di configurazione", value=str(Path(__file__).resolve().parents[1] / "config.json")
        )
        fonte = st.selectbox("Fonte dei dati", list(NOMI_FONTI), format_func=NOMI_FONTI.get)
        if st.button("Ricarica dati"):
            st.cache_data.clear()
            st.cache_resource.clear()
            st.rerun()

    try:
        cfg = carica_config(config_path)
        cartella = cfg.path(f"output_{fonte}")
        firma = firma_files(sorted(cartella.glob("*.xlsx")) + [cartella / "esecuzione.json"])
        controlli = carica_controlli(str(cartella), firma)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.error(f"Risultati non disponibili per questa fonte: {exc}")
        return

    if controlli.empty:
        st.info("L'esecuzione selezionata non contiene record.")
        return

    meta = controlli.attrs.get("metadati_output", {})
    regioni = sorted(controlli.regione_label.dropna().unique())
    data = meta.get("data_utc", "non registrata")
    st.caption(f"Fonte: {NOMI_FONTI[fonte]} · Generazione (UTC): {data} · Copertura: {len(regioni)} gruppi territoriali")
    if messaggio := avviso_verifica(cfg, fonte, meta):
        st.warning(messaggio)

    with st.sidebar:
        st.header("Filtri")
        selezione = st.multiselect(
            "Regione", regioni, default=regioni, key=f"regioni_{fonte}_{cartella}",
            help="Limita riepiloghi, grafici e tabella. La ricerca per ID usa tutti i record della fonte.",
        )

    tab_totali, tab_grafici, tab_record, tab_mappa = st.tabs(
        ["Totali e riepiloghi", "Grafici", "Tabella record", "Mappa da ID"],
        key="sezione_dashboard",
        on_change="rerun",
    )
    filtrati = filtra_regioni(controlli, selezione)
    if filtrati.empty:
        for tab in (tab_totali, tab_grafici, tab_record):
            with tab:
                st.info("Seleziona almeno una regione per mostrare i risultati.")
    else:
        soglia = meta.get("soglia_vicino_m")
        testo_soglia = (
            f"La soglia dell'esecuzione è {soglia:g} m: vicino fino alla soglia inclusa, lontano oltre la soglia."
            if isinstance(soglia, (int, float)) else
            "La soglia dell'esecuzione non è registrata nei metadati."
        )
        sintesi = calcola_sintesi_regioni(filtrati)
        dettaglio = calcola_dettaglio_tipo_errore(filtrati)
        criticita = calcola_errori_elementari(filtrati)
        with tab_totali:
            mostra_totali(filtrati, sintesi, criticita, dettaglio, testo_soglia)
        with tab_grafici:
            mostra_grafici(filtrati, sintesi, criticita, dettaglio, testo_soglia)
        with tab_record:
            mostra_record(filtrati)

    with tab_mappa:
        mostra_mappa(
            controlli, config_path, fonte, tuple(map(str, cfg.layer_paths(fonte))),
            meta.get("crs") or cfg.crs,
        )


if __name__ == "__main__":
    main()
