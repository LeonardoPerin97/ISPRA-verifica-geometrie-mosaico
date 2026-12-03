"""Tabella dei record e download."""

import pandas as pd
import streamlit as st
from st_aggrid import AgGrid, GridOptionsBuilder, GridUpdateMode

def dataframe_download_button(df: pd.DataFrame, label: str, file_name: str):
    csv = df.to_csv(index=False).encode("utf-8-sig")

    st.download_button(
        label=label,
        data=csv,
        file_name=file_name,
        mime="text/csv",
    )

def mostra_record(controlli_f):
    st.subheader("Tabella dei singoli record")

    tab = controlli_f.copy()

    st.markdown("##### Colonne da visualizzare")

    colonne_compatte = [
        "regione_label",
        "id_procedi",
        "perimetrazione_contenente_reale",
        "nome_comun",
        "nome_comune_contenente_reale",
        "tipo_errore",
        "tipo_coordinate"
    ]

    colonne_tutte = tab.columns.tolist()

    colonne_compatte = [
        c for c in colonne_compatte
        if c in colonne_tutte
    ]

    modalita_colonne = st.radio(
        "Modalità visualizzazione colonne",
        options=[
            "Compatta",
            "Completa",
            "Personalizzata"
        ],
        horizontal=True,
        index=0
    )

    if modalita_colonne == "Compatta":
        colonne_scelte = colonne_compatte

    elif modalita_colonne == "Completa":
        colonne_scelte = colonne_tutte

    else:
        colonne_scelte = st.multiselect(
            "Scegli le colonne da mostrare",
            options=colonne_tutte,
            default=colonne_compatte,
        )

    if len(colonne_scelte) == 0:
        st.warning("Seleziona almeno una colonna da visualizzare.")
    else:
        tab_view = tab[colonne_scelte].copy()

        gb = GridOptionsBuilder.from_dataframe(tab_view)

        gb.configure_default_column(
            filter=True,
            sortable=True,
            resizable=True,
            floatingFilter=True,
        )

        gb.configure_pagination(
            enabled=False
        )

        gb.configure_side_bar()

        grid_options = gb.build()

        grid_options["enableCellTextSelection"] = True

        grid_response = AgGrid(
            tab_view,
            gridOptions=grid_options,
            update_mode=GridUpdateMode.NO_UPDATE,
            fit_columns_on_grid_load=False,
            height=600,
            theme="streamlit",
        )
        tab_filtrata_aggrid = pd.DataFrame(grid_response["data"])

        st.write(
            f"Record presenti nella tabella: "
            f"**{len(tab_filtrata_aggrid):,}**".replace(",", ".")
        )

    dataframe_download_button(
        tab_filtrata_aggrid,
        "Scarica record visualizzati CSV",
        "record_visualizzati.csv"
    )
