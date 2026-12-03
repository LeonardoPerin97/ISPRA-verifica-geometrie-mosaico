"""Riepiloghi e grafici dei risultati."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ..util import OK
from .tabella import dataframe_download_button

def mostra_totali(controlli_f, sintesi_f, errori_elementari_f, dettaglio_tipo_errore_f, testo_soglia):
    st.subheader("Totali")

    n_tot = len(controlli_f)
    n_ok = int(controlli_f["esito_ok"].sum())
    n_err = int((~controlli_f["esito_ok"]).sum())
    perc_err = 100 * n_err / n_tot if n_tot else 0

    n_con_perim = int(
        controlli_f["ha_perimetrazione"]
        .sum()
    )
    perc_con_perim = 100 * n_con_perim / n_tot if n_tot else 0

    c1, c2, c3, c4, c5 = st.columns(5)

    c1.metric("Record controllati", f"{n_tot:,}".replace(",", "."))
    c2.metric(
        "OK", f"{n_ok:,}".replace(",", "."),
        help="Include gli esiti OK e OK_COMUNE_SECONDARIO. Questi ultimi sono risolti tramite un comune secondario dichiarato.",
    )
    c3.metric(
        "Con errori o anomalie", f"{n_err:,}".replace(",", "."), f"{perc_err:.1f}%",
        help="Record con esito diverso da OK e OK_COMUNE_SECONDARIO. Comprende problemi di posizione, identificativi e geometrie.",
    )
    c4.metric("Con perimetrazione", f"{n_con_perim:,}".replace(",", "."), f"{perc_con_perim:.1f}%")
    c5.metric("Regioni incluse", controlli_f["cod_reg"].nunique())

    st.caption(
        f"ID distinti: {controlli_f.id_procedi.nunique():,} · "
        f"Record senza ID: {controlli_f.id_procedi.isna().sum():,}"
    )

    recuperati = int(controlli_f["tipo_errore"].eq("OK_COMUNE_SECONDARIO").sum())
    st.caption(
        f"Record OK risolti tramite un comune secondario inclusi nel totale OK — {recuperati:,}. "
        "I record con errori o anomalie comprendono problemi di posizione e altre criticità dei dati."
    )
    with st.expander("Come leggere gli esiti e i report"):
        st.markdown(
            "- **OK** comprende gli esiti `OK` e `OK_COMUNE_SECONDARIO`. "
            "Un record è risolto tramite un comune secondario quando quel controllo rimuove tutte le criticità residue.\n"
            "- **Con errori o anomalie** comprende gli altri esiti. Sono inclusi punti fuori dal comune "
            "o dalla perimetrazione, ID mancanti o duplicati, comuni non trovati e geometrie mancanti, "
            "non valide o incomplete.\n"
            "- **Elenco nei report esportati** comprende i record con criticità secondo la modalità "
            "scelta alla generazione del report. Se l'opzione di inclusione dei casi recuperati è attiva, "
            "l'elenco comprende anche gli esiti `OK_COMUNE_SECONDARIO`. "
            "Per questo il numero di righe nell'elenco può superare il contatore dei record con errori o anomalie."
        )

    st.divider()

    st.subheader("Riepilogo per regione")

    cols_show = [
        "regione_label",
        "n_record",
        "n_id_distinti",
        "n_record_senza_id",
        "n_ok",
        "n_errori",
        "perc_errori",
        "n_con_perimetrazione",
        "perc_con_perimetrazione",
        "n_fuori_comune",
        "n_fuori_perimetrazione",
    ]

    st.dataframe(
        sintesi_f[cols_show].rename(columns={
            "regione_label": "Regione", "n_record": "Record controllati",
            "n_id_distinti": "ID distinti", "n_record_senza_id": "Record senza ID",
            "n_ok": "OK", "n_errori": "Con errori o anomalie", "perc_errori": "% con errori o anomalie",
            "n_con_perimetrazione": "Con perimetrazione",
            "perc_con_perimetrazione": "% con perimetrazione",
            "n_fuori_comune": "Fuori comune", "n_fuori_perimetrazione": "Fuori perimetrazione",
        }).style.format({
            "% con errori o anomalie": "{:.2f}",
            "% con perimetrazione": "{:.2f}",
        }),
        width="stretch",
        hide_index=True,
    )

    dataframe_download_button(
        sintesi_f,
        "Scarica riepilogo per regione CSV",
        "riepilogo_regioni.csv"
    )

    st.subheader("Singole criticità")
    st.caption("Un record può avere più criticità e comparire in più categorie.")
    if errori_elementari_f.empty:
        st.info("Nessuna criticità per le regioni selezionate.")

    st.dataframe(
        errori_elementari_f,
        width="stretch",
        hide_index=True
    )

    dataframe_download_button(
        errori_elementari_f,
        "Scarica errori elementari CSV",
        "errori_elementari_regioni.csv"
    )

    st.divider()

    st.subheader("Distribuzione combinazioni di errore")

    st.caption(
        "Questa tabella conta le combinazioni effettive presenti nella colonna tipo_errore. "
        "Quindi distingue i casi solo fuori comune, solo fuori perimetrazione, "
        "e fuori sia dal comune sia dalla perimetrazione, oltre alle altre criticità. "
        + testo_soglia
    )

    distribuzione_errori = dettaglio_tipo_errore_f.copy()

    totali_regione = (
        distribuzione_errori
        .groupby("regione_label", dropna=False)["conteggio"]
        .sum()
        .reset_index(name="totale_regione")
    )

    distribuzione_errori = distribuzione_errori.merge(
        totali_regione,
        on="regione_label",
        how="left"
    )

    distribuzione_errori["percentuale_regione"] = (
        100 * distribuzione_errori["conteggio"] /
        distribuzione_errori["totale_regione"].replace(0, pd.NA)
    )

    cols_distribuzione = [
        "regione_label",
        "tipo_errore",
        "conteggio",
        "percentuale_regione",
    ]

    st.dataframe(
        distribuzione_errori[cols_distribuzione].style.format({
            "percentuale_regione": "{:.2f}"
        }),
        width="stretch",
        hide_index=True,
    )

    dataframe_download_button(
        distribuzione_errori[cols_distribuzione],
        "Scarica distribuzione combinazioni errore CSV",
        "distribuzione_combinazioni_errore_regioni.csv"
    )

    st.divider()
    st.subheader("Coordinate reali e convenzionali per regione")

    riepilogo_coord_regione = (
        controlli_f
        .groupby(["cod_reg", "nome_regione", "regione_label", "tipo_coordinate"], dropna=False)
        .agg(
            n_record=("id_procedi", "size"),
            n_perimetrazioni=("ha_perimetrazione", "sum"),
            n_ok=("esito_ok", "sum"),
            n_errori=("esito_ok", lambda s: (~s).sum()),
            n_errori_comuni=("errore_comune_effettivo", "sum"),
            n_errori_perimetrazioni=("errore_perimetrazione_effettivo", "sum"),
        )
        .reset_index()
    )

    ordine_tipo_coordinate = [
        "Coordinate reali",
        "Coordinate convenzionali",
        "Tipo coordinate non disponibile"
    ]

    riepilogo_coord_regione["tipo_coordinate"] = pd.Categorical(
        riepilogo_coord_regione["tipo_coordinate"],
        categories=ordine_tipo_coordinate,
        ordered=True
    )

    riepilogo_coord_regione = (
        riepilogo_coord_regione
        .sort_values(["cod_reg", "tipo_coordinate"])
        .reset_index(drop=True)
    )

    cols_coord = [
        "regione_label",
        "tipo_coordinate",
        "n_record",
        "n_perimetrazioni",
        "n_ok",
        "n_errori",
        "n_errori_comuni",
        "n_errori_perimetrazioni",
    ]

    st.dataframe(
        riepilogo_coord_regione[cols_coord],
        width="stretch",
        hide_index=True
    )

    dataframe_download_button(
        riepilogo_coord_regione[cols_coord],
        "Scarica riepilogo coordinate per regione CSV",
        "riepilogo_coordinate_per_regione.csv"
    )

    coord_plot = riepilogo_coord_regione[
        riepilogo_coord_regione["tipo_coordinate"].isin([
            "Coordinate reali",
            "Coordinate convenzionali"
        ])
    ].copy()

    colori_coord = {
        "Coordinate reali": "#00D33C",
        "Coordinate convenzionali": "#FF0000"
    }

    tot_coord_regione = (
        coord_plot
        .groupby(["cod_reg", "nome_regione", "regione_label"], dropna=False)["n_record"]
        .sum()
        .reset_index(name="n_totale_coord")
    )

    coord_regioni = coord_plot.merge(
        tot_coord_regione,
        on=["cod_reg", "nome_regione", "regione_label"],
        how="left"
    )

    coord_regioni["percentuale"] = (
        100 * coord_regioni["n_record"] /
        coord_regioni["n_totale_coord"].replace(0, pd.NA)
    )

    coord_italia = (
        coord_plot
        .groupby("tipo_coordinate", dropna=False, observed=False)["n_record"]
        .sum()
        .reset_index()
    )

    coord_italia["cod_reg"] = "99"
    coord_italia["nome_regione"] = "Italia"
    coord_italia["regione_label"] = "Italia"
    coord_italia["n_totale_coord"] = coord_italia["n_record"].sum()

    coord_italia["percentuale"] = (
        100 * coord_italia["n_record"] /
        coord_italia["n_totale_coord"].replace(0, pd.NA)
    )

    coord_plot_finale = pd.concat(
        [
            coord_regioni[
                [
                    "cod_reg",
                    "nome_regione",
                    "regione_label",
                    "tipo_coordinate",
                    "n_record",
                    "n_totale_coord",
                    "percentuale"
                ]
            ],
            coord_italia[
                [
                    "cod_reg",
                    "nome_regione",
                    "regione_label",
                    "tipo_coordinate",
                    "n_record",
                    "n_totale_coord",
                    "percentuale"
                ]
            ]
        ],
        ignore_index=True
    )

    ordine_regioni_coord = (
        tot_coord_regione
        .sort_values("cod_reg")["regione_label"]
        .tolist()
    )

    ordine_regioni_coord = ordine_regioni_coord + ["Italia"]

    coord_plot_finale["regione_label"] = pd.Categorical(
        coord_plot_finale["regione_label"],
        categories=ordine_regioni_coord,
        ordered=True
    )

    coord_plot_finale["tipo_coordinate"] = pd.Categorical(
        coord_plot_finale["tipo_coordinate"],
        categories=[
            "Coordinate reali",
            "Coordinate convenzionali"
        ],
        ordered=True
    )

    coord_plot_finale = coord_plot_finale.sort_values(
        ["regione_label", "tipo_coordinate"]
    )

    fig = px.bar(
        coord_plot_finale,
        x="regione_label",
        y="percentuale",
        color="tipo_coordinate",
        barmode="stack",
        color_discrete_map=colori_coord,
        title="Percentuale di coordinate reali e convenzionali per regione e totale Italia",
        labels={
            "regione_label": "Regione",
            "percentuale": "% record",
            "tipo_coordinate": "Tipo coordinate"
        },
        hover_data={
            "n_record": True,
            "n_totale_coord": True,
            "percentuale": ":.1f"
        }
    )

    fig.update_layout(
        xaxis_tickangle=-45,
        yaxis_title="% record",
        xaxis_title="Regione",
        legend_title_text="Tipo coordinate",
        yaxis=dict(range=[0, 100])
    )

    st.plotly_chart(fig, width="stretch")

def mostra_grafici(controlli_f, sintesi_f, errori_elementari_f, dettaglio_tipo_errore_f, testo_soglia):
    st.subheader("Grafici")

    if sintesi_f.empty:
        st.warning("Nessun dato dopo i filtri selezionati.")
        st.stop()

    tab1, tab2, tab3 = st.tabs([
        "OK / Errori",
        "Dettaglio errori comuni e perimetrazioni",
        "Distanze",
    ])

    with tab1:

        plot_df = sintesi_f.melt(
            id_vars=["cod_reg", "nome_regione", "regione_label"],
            value_vars=["n_ok", "n_errori"],
            var_name="esito",
            value_name="conteggio",
        )

        plot_df["esito"] = plot_df["esito"].map({
            "n_ok": "OK",
            "n_errori": "Errore"
        })

        fig = px.bar(
            plot_df,
            x="regione_label",
            y="conteggio",
            color="esito",
            barmode="stack",
            title="Numero di record OK e con errori per regione",
            labels={
                "regione_label": "Regione",
                "conteggio": "N record",
                "esito": "Esito"
            },
        )

        fig.update_layout(xaxis_tickangle=-45)
        st.plotly_chart(fig, width="stretch")

        graf_stato = controlli_f.copy()
        graf_stato["classe_operativa"] = "Errore non classificato"

        graf_stato.loc[
            graf_stato["tipo_errore"].eq("OK"),
            "classe_operativa"
        ] = "OK"

        graf_stato.loc[
            graf_stato["tipo_errore"].eq("OK_COMUNE_SECONDARIO"),
            "classe_operativa"
        ] = "OK comune secondario"
        graf_stato.loc[
            graf_stato["tipo_errore"].astype(str).str.contains("VICINO", na=False),
            "classe_operativa"
        ] = "Errore vicino"
        graf_stato.loc[
            graf_stato["tipo_errore"].astype(str).str.contains("LONTANO", na=False),
            "classe_operativa"
        ] = "Errore lontano"
        stato_regione = (
            graf_stato
            .groupby(["regione_label", "classe_operativa"], dropna=False)
            .size()
            .reset_index(name="conteggio")
        )

        ordine_classi = [
            "OK",
            "OK comune secondario",
            "Errore vicino",
            "Errore lontano",
            "Errore non classificato"
        ]

        stato_regione["classe_operativa"] = pd.Categorical(
            stato_regione["classe_operativa"],
            categories=ordine_classi,
            ordered=True
        )

        stato_regione = stato_regione.sort_values(
            ["regione_label", "classe_operativa"]
        )

        colori_classe_operativa = {
            "OK": "#00D33C",                       # verde acceso
            "OK comune secondario": "#66C2A5",     # verde acqua, distinto dagli OK standard
            "Errore vicino": "#FFEA00",            # giallo/arancio acceso
            "Errore lontano": "#FF0000",           # rosso acceso
            "Errore non classificato": "#7F7F7F"    # grigio medio
        }

        fig = px.bar(
            stato_regione,
            x="regione_label",
            y="conteggio",
            color="classe_operativa",
            title="OK, errori vicini e errori lontani per regione - numero assoluto",
            labels={
                "regione_label": "Regione",
                "conteggio": "N record",
                "classe_operativa": "Classe"
            },
            color_discrete_map=colori_classe_operativa,
        )

        fig.update_layout(
            xaxis_tickangle=-45,
            yaxis_title="N record",
            xaxis_title="Regione"
        )

        st.plotly_chart(fig, width="stretch")

        st.caption(
            testo_soglia
        )

        graf_stato["errore_vicino"] = (
            graf_stato["tipo_errore"]
            .astype(str)
            .str.contains("VICINO", na=False)
        )

        graf_stato["errore_lontano"] = (
            graf_stato["tipo_errore"]
            .astype(str)
            .str.contains("LONTANO", na=False)
        )

        perc_vicino_lontano = (
            graf_stato
            .groupby("regione_label", dropna=False)
            .agg(
                n_totale=("id_procedi", "size"),
                n_vicino=("errore_vicino", "sum"),
                n_lontano=("errore_lontano", "sum"),
            )
            .reset_index()
        )

        perc_vicino_lontano["perc_vicino"] = (
            100 * perc_vicino_lontano["n_vicino"] /
            perc_vicino_lontano["n_totale"].replace(0, pd.NA)
        )

        perc_vicino_lontano["perc_lontano"] = (
            100 * perc_vicino_lontano["n_lontano"] /
            perc_vicino_lontano["n_totale"].replace(0, pd.NA)
        )

        perc_vicino_lontano["perc_errori"] = (
            perc_vicino_lontano["perc_vicino"] +
            perc_vicino_lontano["perc_lontano"]
        )

        ordine_regioni = (
            perc_vicino_lontano
            .sort_values("perc_errori", ascending=False)["regione_label"]
            .tolist()
        )

        plot_perc = perc_vicino_lontano.melt(
            id_vars=["regione_label", "n_totale", "n_vicino", "n_lontano", "perc_errori"],
            value_vars=["perc_vicino", "perc_lontano"],
            var_name="tipo_distanza",
            value_name="percentuale"
        )

        plot_perc["tipo_distanza"] = plot_perc["tipo_distanza"].map({
            "perc_vicino": "Errore vicino",
            "perc_lontano": "Errore lontano"
        })

        plot_perc["regione_label"] = pd.Categorical(
            plot_perc["regione_label"],
            categories=ordine_regioni,
            ordered=True
        )

        graf_stato = controlli_f.copy()

        graf_stato["classe_operativa"] = "Errore non classificato"

        graf_stato.loc[
            graf_stato["tipo_errore"].eq("OK"),
            "classe_operativa"
        ] = "OK"

        graf_stato.loc[
            graf_stato["tipo_errore"].eq("OK_COMUNE_SECONDARIO"),
            "classe_operativa"
        ] = "OK comune secondario"

        graf_stato.loc[
            graf_stato["tipo_errore"].astype(str).str.contains("VICINO", na=False),
            "classe_operativa"
        ] = "Errore vicino"

        graf_stato.loc[
            graf_stato["tipo_errore"].astype(str).str.contains("LONTANO", na=False),
            "classe_operativa"
        ] = "Errore lontano"

        ordine_classi = [
            "OK",
            "OK comune secondario",
            "Errore vicino",
            "Errore lontano",
            "Errore non classificato"
        ]

        colori_classe_operativa = {
            "OK": "#00D33C",                       # verde acceso
            "OK comune secondario": "#66C2A5",     # verde acqua, distinto dagli OK standard
            "Errore vicino": "#FFEA00",            # giallo/arancio acceso
            "Errore lontano": "#FF0000",           # rosso acceso
            "Errore non classificato": "#7F7F7F"    # grigio medio
        }

        stato_regione = (
            graf_stato
            .groupby(["regione_label", "classe_operativa"], dropna=False)
            .size()
            .reset_index(name="conteggio")
        )

        tot_regione = (
            graf_stato
            .groupby("regione_label", dropna=False)
            .size()
            .reset_index(name="n_totale")
        )

        stato_regione = stato_regione.merge(
            tot_regione,
            on="regione_label",
            how="left"
        )

        stato_regione["percentuale"] = (
            100 * stato_regione["conteggio"] /
            stato_regione["n_totale"].replace(0, pd.NA)
        )

        stato_regione["classe_operativa"] = pd.Categorical(
            stato_regione["classe_operativa"],
            categories=ordine_classi,
            ordered=True
        )

        stato_regione["regione_label"] = pd.Categorical(
            stato_regione["regione_label"],
            ordered=True
        )

        stato_regione = stato_regione.sort_values(
            ["regione_label", "classe_operativa"]
        )

        fig = px.bar(
            stato_regione,
            x="regione_label",
            y="percentuale",
            color="classe_operativa",
            barmode="stack",
            title="OK, errori vicini e errori lontani per regione - percentuale",
            labels={
                "regione_label": "Regione",
                "percentuale": "% record",
                "classe_operativa": "Classe"
            },
            color_discrete_map=colori_classe_operativa,
            hover_data={
                "n_totale": True,
                "conteggio": True,
                "percentuale": ":.1f"
            }
        )

        fig.update_layout(
            xaxis_tickangle=-45,
            yaxis_title="% record",
            xaxis_title="Regione",
            legend_title_text="Classe",
            yaxis=dict(range=[0, 100])
        )

        st.plotly_chart(fig, width="stretch")

        tipo_plot = dettaglio_tipo_errore_f[
            ~dettaglio_tipo_errore_f["tipo_errore"].isin(OK)
        ].copy()

        if tipo_plot.empty:
            st.info("Nessun errore da mostrare con i filtri attuali.")
        else:
            fig = px.bar(
                tipo_plot,
                x="regione_label",
                y="conteggio",
                color="tipo_errore",
                title="Tipi di errore complessivi per regione",
                labels={
                    "regione_label": "Regione",
                    "conteggio": "Conteggio",
                    "tipo_errore": "Tipo errore"
                },
            )

            fig.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig, width="stretch")

            elem_plot = errori_elementari_f[
                errori_elementari_f["conteggio"] > 0
            ].copy()

            if not elem_plot.empty:
                fig2 = px.bar(
                    elem_plot,
                    x="regione_label",
                    y="conteggio",
                    color="errore",
                    title="Errori elementari per regione",
                    labels={
                        "regione_label": "Regione",
                        "conteggio": "Conteggio",
                        "errore": "Errore"
                    },
                )

                fig2.update_layout(xaxis_tickangle=-45)
                st.plotly_chart(fig2, width="stretch")

    with tab2:

        graf_errori_geo = controlli_f.copy()

        graf_errori_geo["errore_comune_vicino"] = (
            graf_errori_geo["tipo_errore"]
            .astype(str)
            .str.contains("PUNTO_FUORI_COMUNE_VICINO", regex=False, na=False)
        )

        graf_errori_geo["errore_comune_lontano"] = (
            graf_errori_geo["tipo_errore"]
            .astype(str)
            .str.contains("PUNTO_FUORI_COMUNE_LONTANO", regex=False, na=False)
        )

        graf_errori_geo["errore_perim_vicino"] = (
            graf_errori_geo["tipo_errore"]
            .astype(str)
            .str.contains("PUNTO_FUORI_PERIMETRAZIONE_VICINO", regex=False, na=False)
        )

        graf_errori_geo["errore_perim_lontano"] = (
            graf_errori_geo["tipo_errore"]
            .astype(str)
            .str.contains("PUNTO_FUORI_PERIMETRAZIONE_LONTANO", regex=False, na=False)
        )

        graf_errori_geo["ha_perimetrazione_associata"] = (
            graf_errori_geo["esito_perimetrazione_dichiarata"]
            .astype(str)
            .ne("SENZA_PERIMETRAZIONE_ASSOCIATA")
        )

        riep_errori_geo = (
            graf_errori_geo
            .groupby("regione_label", dropna=False)
            .agg(
                n_totale_punti=("id_procedi", "size"),

                n_punti_con_perimetrazione=(
                    "ha_perimetrazione_associata",
                    "sum"
                ),

                n_comune_vicino=(
                    "errore_comune_vicino",
                    "sum"
                ),

                n_comune_lontano=(
                    "errore_comune_lontano",
                    "sum"
                ),

                n_perim_vicino=(
                    "errore_perim_vicino",
                    "sum"
                ),

                n_perim_lontano=(
                    "errore_perim_lontano",
                    "sum"
                ),
            )
            .reset_index()
        )

        riep_errori_geo["perc_comune_vicino"] = (
            100 * riep_errori_geo["n_comune_vicino"] /
            riep_errori_geo["n_totale_punti"].replace(0, pd.NA)
        )

        riep_errori_geo["perc_comune_lontano"] = (
            100 * riep_errori_geo["n_comune_lontano"] /
            riep_errori_geo["n_totale_punti"].replace(0, pd.NA)
        )

        riep_errori_geo["perc_perim_vicino"] = (
            100 * riep_errori_geo["n_perim_vicino"] /
            riep_errori_geo["n_punti_con_perimetrazione"].replace(0, pd.NA)
        )

        riep_errori_geo["perc_perim_lontano"] = (
            100 * riep_errori_geo["n_perim_lontano"] /
            riep_errori_geo["n_punti_con_perimetrazione"].replace(0, pd.NA)
        )

        colori_vicino_lontano = {
            "Errore vicino": "#FFEA00",
            "Errore lontano": "#FF0000",
        }

        st.markdown("##### Errori vicini/lontani rispetto al comune dichiarato")

        st.caption(
            "Per i comuni, le percentuali sono calcolate sul totale dei punti controllati "
            "in ciascuna regione."
        )

        tab_comuni_abs, tab_comuni_perc = st.tabs([
            "Numero assoluto",
            "Percentuale"
        ])

        with tab_comuni_abs:

            plot_comuni_abs = riep_errori_geo.melt(
                id_vars=[
                    "regione_label",
                    "n_totale_punti",
                ],
                value_vars=[
                    "n_comune_vicino",
                    "n_comune_lontano",
                ],
                var_name="tipo_errore",
                value_name="conteggio"
            )

            plot_comuni_abs["tipo_errore"] = plot_comuni_abs["tipo_errore"].map({
                "n_comune_vicino": "Errore vicino",
                "n_comune_lontano": "Errore lontano",
            })

            ordine_regioni_comuni_abs = (
                plot_comuni_abs
                .groupby("regione_label", dropna=False)["conteggio"]
                .sum()
                .reset_index(name="tot_errori_comune")
                .sort_values("tot_errori_comune", ascending=False)["regione_label"]
                .tolist()
            )

            plot_comuni_abs["regione_label"] = pd.Categorical(
                plot_comuni_abs["regione_label"],
                categories=ordine_regioni_comuni_abs,
                ordered=True
            )

            fig = px.bar(
                plot_comuni_abs.sort_values("regione_label"),
                x="regione_label",
                y="conteggio",
                color="tipo_errore",
                barmode="stack",
                color_discrete_map=colori_vicino_lontano,
                title="Errori fuori comune vicini/lontani per regione - numero assoluto",
                labels={
                    "regione_label": "Regione",
                    "conteggio": "N errori",
                    "tipo_errore": "Tipo errore",
                },
                hover_data={
                    "n_totale_punti": True,
                    "conteggio": True,
                }
            )

            fig.update_layout(
                xaxis_tickangle=-45,
                yaxis_title="N errori",
                xaxis_title="Regione",
                legend_title_text="Tipo errore"
            )

            st.plotly_chart(fig, width="stretch")

        with tab_comuni_perc:

            plot_comuni_perc = riep_errori_geo.melt(
                id_vars=[
                    "regione_label",
                    "n_totale_punti",
                    "n_comune_vicino",
                    "n_comune_lontano",
                ],
                value_vars=[
                    "perc_comune_vicino",
                    "perc_comune_lontano",
                ],
                var_name="tipo_errore",
                value_name="percentuale"
            )

            plot_comuni_perc["tipo_errore"] = plot_comuni_perc["tipo_errore"].map({
                "perc_comune_vicino": "Errore vicino",
                "perc_comune_lontano": "Errore lontano",
            })

            ordine_regioni_comuni_perc = (
                plot_comuni_perc
                .groupby("regione_label", dropna=False)["percentuale"]
                .sum()
                .reset_index(name="perc_errori_comune")
                .sort_values("perc_errori_comune", ascending=False)["regione_label"]
                .tolist()
            )

            plot_comuni_perc["regione_label"] = pd.Categorical(
                plot_comuni_perc["regione_label"],
                categories=ordine_regioni_comuni_perc,
                ordered=True
            )

            fig = px.bar(
                plot_comuni_perc.sort_values("regione_label"),
                x="regione_label",
                y="percentuale",
                color="tipo_errore",
                barmode="stack",
                color_discrete_map=colori_vicino_lontano,
                title="Errori fuori comune vicini/lontani per regione - percentuale",
                labels={
                    "regione_label": "Regione",
                    "percentuale": "% sul totale dei punti regionali",
                    "tipo_errore": "Tipo errore",
                },
                hover_data={
                    "n_totale_punti": True,
                    "n_comune_vicino": True,
                    "n_comune_lontano": True,
                    "percentuale": ":.1f",
                }
            )

            fig.update_layout(
                xaxis_tickangle=-45,
                yaxis_title="% sul totale dei punti regionali",
                xaxis_title="Regione",
                legend_title_text="Tipo errore"
            )

            st.plotly_chart(fig, width="stretch")

        st.markdown("##### Errori vicini/lontani rispetto alla perimetrazione dichiarata")

        st.caption(
            "Per le perimetrazioni, le percentuali sono calcolate solo sui punti "
            "che hanno una perimetrazione associata nella regione."
        )

        tab_perim_abs, tab_perim_perc = st.tabs([
            "Numero assoluto",
            "Percentuale"
        ])

        with tab_perim_abs:

            plot_perim_abs = riep_errori_geo.melt(
                id_vars=[
                    "regione_label",
                    "n_punti_con_perimetrazione",
                ],
                value_vars=[
                    "n_perim_vicino",
                    "n_perim_lontano",
                ],
                var_name="tipo_errore",
                value_name="conteggio"
            )

            plot_perim_abs["tipo_errore"] = plot_perim_abs["tipo_errore"].map({
                "n_perim_vicino": "Errore vicino",
                "n_perim_lontano": "Errore lontano",
            })

            ordine_regioni_perim_abs = (
                plot_perim_abs
                .groupby("regione_label", dropna=False)["conteggio"]
                .sum()
                .reset_index(name="tot_errori_perim")
                .sort_values("tot_errori_perim", ascending=False)["regione_label"]
                .tolist()
            )

            plot_perim_abs["regione_label"] = pd.Categorical(
                plot_perim_abs["regione_label"],
                categories=ordine_regioni_perim_abs,
                ordered=True
            )

            fig = px.bar(
                plot_perim_abs.sort_values("regione_label"),
                x="regione_label",
                y="conteggio",
                color="tipo_errore",
                barmode="stack",
                color_discrete_map=colori_vicino_lontano,
                title="Errori fuori perimetrazione vicini/lontani per regione - numero assoluto",
                labels={
                    "regione_label": "Regione",
                    "conteggio": "N errori",
                    "tipo_errore": "Tipo errore",
                },
                hover_data={
                    "n_punti_con_perimetrazione": True,
                    "conteggio": True,
                }
            )

            fig.update_layout(
                xaxis_tickangle=-45,
                yaxis_title="N errori",
                xaxis_title="Regione",
                legend_title_text="Tipo errore"
            )

            st.plotly_chart(fig, width="stretch")

        with tab_perim_perc:

            plot_perim_perc = riep_errori_geo.melt(
                id_vars=[
                    "regione_label",
                    "n_punti_con_perimetrazione",
                    "n_perim_vicino",
                    "n_perim_lontano",
                ],
                value_vars=[
                    "perc_perim_vicino",
                    "perc_perim_lontano",
                ],
                var_name="tipo_errore",
                value_name="percentuale"
            )

            plot_perim_perc["tipo_errore"] = plot_perim_perc["tipo_errore"].map({
                "perc_perim_vicino": "Errore vicino",
                "perc_perim_lontano": "Errore lontano",
            })

            ordine_regioni_perim_perc = (
                plot_perim_perc
                .groupby("regione_label", dropna=False)["percentuale"]
                .sum()
                .reset_index(name="perc_errori_perim")
                .sort_values("perc_errori_perim", ascending=False)["regione_label"]
                .tolist()
            )

            plot_perim_perc["regione_label"] = pd.Categorical(
                plot_perim_perc["regione_label"],
                categories=ordine_regioni_perim_perc,
                ordered=True
            )

            fig = px.bar(
                plot_perim_perc.sort_values("regione_label"),
                x="regione_label",
                y="percentuale",
                color="tipo_errore",
                barmode="stack",
                color_discrete_map=colori_vicino_lontano,
                title="Errori fuori perimetrazione vicini/lontani per regione - percentuale",
                labels={
                    "regione_label": "Regione",
                    "percentuale": "% sui punti con perimetrazione associata",
                    "tipo_errore": "Tipo errore",
                },
                hover_data={
                    "n_punti_con_perimetrazione": True,
                    "n_perim_vicino": True,
                    "n_perim_lontano": True,
                    "percentuale": ":.1f",
                }
            )

            fig.update_layout(
                xaxis_tickangle=-45,
                yaxis_title="% sui punti con perimetrazione associata",
                xaxis_title="Regione",
                legend_title_text="Tipo errore"
            )

            st.plotly_chart(fig, width="stretch")

    with tab3:

        fuori_comune = controlli_f[
            controlli_f["esito_comune_dichiarato"]
            .astype(str)
            .str.contains("FUORI_COMUNE", na=False)
            & controlli_f["distanza_da_comune_m"].notna()
        ].copy()
        fuori_comune_plot = fuori_comune.copy()
        fuori_comune_plot["n_regione"] = (
            fuori_comune_plot
            .groupby("regione_label")["distanza_da_comune_m"]
            .transform("count")
        )

        fuori_perim = controlli_f[
            controlli_f["esito_perimetrazione_dichiarata"]
            .astype(str)
            .str.contains("FUORI_PERIMETRAZIONE", na=False)
            & controlli_f["distanza_da_perimetrazione_m"].notna()
        ].copy()

        if fuori_comune.empty:
            st.info("Nessuna distanza da comune da mostrare.")
        else:

            stats = (
                fuori_comune_plot
                .groupby("regione_label")["distanza_da_comune_m"]
                .agg(
                    q1=lambda x: x.quantile(0.25),
                    median="median",
                    q3=lambda x: x.quantile(0.75),
                    lowerfence="min",
                    upperfence="max",
                    n_regione="count"
                )
                .reset_index()
            )

            fig = go.Figure()

            fig.add_trace(
                go.Box(
                    x=stats["regione_label"],
                    q1=stats["q1"],
                    median=stats["median"],
                    q3=stats["q3"],
                    lowerfence=stats["lowerfence"],
                    upperfence=stats["upperfence"],
                    boxpoints=False,
                    customdata=stats[["n_regione", "lowerfence", "upperfence"]],
                    hovertemplate=(
                        "Regione: %{x}<br>"
                        "N punti fuori: %{customdata[0]}<br>"
                        "Min: %{customdata[1]:,.1f} m<br>"
                        "Q1: %{q1:,.1f} m<br>"
                        "Mediana: %{median:,.1f} m<br>"
                        "Q3: %{q3:,.1f} m<br>"
                        "Max: %{customdata[2]:,.1f} m"
                        "<extra></extra>"
                    )
                )
            )

            fig.update_layout(
                title="Boxplot distanze fuori comune",
                xaxis_title="Regione",
                yaxis_title="Distanza da comune (m)",
                xaxis_tickangle=-45
            )

            st.plotly_chart(fig, width="stretch")

        if fuori_perim.empty:
            st.info("Nessuna distanza da perimetrazione da mostrare.")
        else:

            stats = (
                fuori_perim
                .groupby("regione_label")["distanza_da_perimetrazione_m"]
                .agg(
                    q1=lambda x: x.quantile(0.25),
                    median="median",
                    q3=lambda x: x.quantile(0.75),
                    lowerfence="min",
                    upperfence="max",
                    n_regione="count"
                )
                .reset_index()
            )

            fig = go.Figure()

            fig.add_trace(
                go.Box(
                    x=stats["regione_label"],
                    q1=stats["q1"],
                    median=stats["median"],
                    q3=stats["q3"],
                    lowerfence=stats["lowerfence"],
                    upperfence=stats["upperfence"],
                    boxpoints=False,
                    customdata=stats[["n_regione", "lowerfence", "upperfence"]],
                    hovertemplate=(
                        "Regione: %{x}<br>"
                        "N punti fuori: %{customdata[0]}<br>"
                        "Min: %{customdata[1]:,.1f} m<br>"
                        "Q1: %{q1:,.1f} m<br>"
                        "Mediana: %{median:,.1f} m<br>"
                        "Q3: %{q3:,.1f} m<br>"
                        "Max: %{customdata[2]:,.1f} m"
                        "<extra></extra>"
                    )
                )
            )

            fig.update_layout(
                title="Boxplot distanze fuori perimetrazione",
                xaxis_title="Regione",
                yaxis_title="Distanza da perimetrazione (m)",
                xaxis_tickangle=-45
            )

            st.plotly_chart(fig, width="stretch")

        st.markdown("**Tabella distanze fuori comune**")

        st.dataframe(
            fuori_comune[[
                "regione_label",
                "id_procedi",
                "nome_comun",
                "comune_ist",
                "distanza_da_comune_m",
                "classe_distanza_comune",
                "tipo_errore",
            ]].sort_values("distanza_da_comune_m", ascending=False),
            width="stretch",
            hide_index=True,
        )

        st.markdown("**Tabella distanze fuori perimetrazione**")

        st.dataframe(
            fuori_perim[[
                "regione_label",
                "id_procedi",
                "distanza_da_perimetrazione_m",
                "classe_distanza_perimetrazione",
                "tipo_errore",
            ]].sort_values("distanza_da_perimetrazione_m", ascending=False),
            width="stretch",
            hide_index=True,
        )
