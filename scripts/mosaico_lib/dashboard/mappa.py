"""Mappa Folium per gli ID cercati nella fonte selezionata."""

from pathlib import Path
import re

import folium
import geopandas as gpd
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from .dati import carica_layer_mappa, firma_files, firma_shapefile

def prepara_gdf_per_folium(gdf):
    """
    Rende un GeoDataFrame compatibile con Folium/GeoJSON.

    Folium non digerisce bene Timestamp, date, NA pandas e altri oggetti.
    Qui convertiamo tutte le colonne non geometriche in stringa,
    lasciando intatta la geometria.
    """

    if gdf is None or gdf.empty:
        return gdf

    gdf2 = gdf.copy()

    geom_col = gdf2.geometry.name

    for col in gdf2.columns:
        if col == geom_col:
            continue

        gdf2[col] = gdf2[col].apply(
            lambda x: "" if pd.isna(x) else str(x)
        )

    return gdf2

def parse_lista_id_procedi(testo: str) -> list[str]:
    """
    Accetta ID separati da virgola, punto e virgola, spazio o a capo.
    Restituisce una lista pulita senza duplicati, mantenendo l'ordine.
    """

    if testo is None:
        return []

    pezzi = re.split(r"[\s,;]+", str(testo).strip())

    ids = []
    visti = set()

    for x in pezzi:
        x = str(x).strip()
        if not x:
            continue

        if x not in visti:
            ids.append(x)
            visti.add(x)

    return ids

def mappa_interattiva_multi_id(
    rec,
    procedimenti=None,
    perimetrazioni=None,
    comuni=None,
    ids_procedi=None,
    crs_xy_excel="EPSG:32632"
):
    """
    Crea una mappa Folium interattiva con più id_procedi insieme.

    Usa:
    - i punti x/y dal file Excel;
    - opzionalmente gli shapefile originali per aggiungere:
        - comune dichiarato;
        - perimetrazione associata.

    Parametri:
    - rec: dataframe con i record Excel trovati;
    - procedimenti, perimetrazioni, comuni: GeoDataFrame opzionali;
    - ids_procedi: lista di id_procedi da visualizzare;
    - crs_xy_excel: CRS delle coordinate x/y nel file Excel.
    """

    if rec.empty:
        st.warning("Nessun record disponibile per costruire la mappa.")
        return

    ids_procedi = [str(x).strip() for x in ids_procedi or [] if str(x).strip()]

    if not ids_procedi:
        st.warning("Nessun id_procedi valido.")
        return

    rec_map = rec.copy()

    rec_map["id_procedi"] = rec_map["id_procedi"].astype(str).str.strip()

    rec_map = rec_map[
        rec_map["id_procedi"].isin(ids_procedi)
    ].copy()

    if rec_map.empty:
        st.warning("Nessuno degli ID indicati ha coordinate disponibili nei file Excel caricati.")
        return

    rec_map = rec_map[
        rec_map["x"].notna() & rec_map["y"].notna()
    ].copy()

    if rec_map.empty:
        st.warning("Gli ID trovati non hanno coordinate x/y disponibili.")
        return

    punti_gdf = gpd.GeoDataFrame(
        rec_map,
        geometry=gpd.points_from_xy(rec_map["x"], rec_map["y"]),
        crs=crs_xy_excel,
    ).to_crs(epsg=4326)

    lat_centro = punti_gdf.geometry.y.mean()
    lon_centro = punti_gdf.geometry.x.mean()

    m = folium.Map(
        location=[lat_centro, lon_centro],
        zoom_start=11,
        tiles="OpenStreetMap"
    )

    bounds_layers = []

    fg_punti = folium.FeatureGroup(name="Punti procedimento", show=True)
    fg_comuni = folium.FeatureGroup(name="Comuni dichiarati", show=True)
    fg_perim = folium.FeatureGroup(name="Perimetrazioni associate", show=True)

    colori = [
        "blue", "red", "green", "purple", "orange",
        "darkred", "cadetblue", "darkgreen", "black"
    ]

    for i, row in punti_gdf.reset_index(drop=True).iterrows():
        id_corrente = str(row["id_procedi"]).strip()

        colore = colori[i % len(colori)]

        lat = row.geometry.y
        lon = row.geometry.x

        bounds_layers.append([lat, lon])

        popup_html = f"""
        <b>id_procedi:</b> {id_corrente}<br>
        <b>Regione:</b> {row.get("regione_label", "")}<br>
        <b>Comune dichiarato:</b> {row.get("nome_comun", "")}<br>
        <b>Tipo errore:</b> {row.get("tipo_errore", "")}<br>
        """

        folium.CircleMarker(
            location=[lat, lon],
            radius=6,
            color=colore,
            weight=2,
            fill=True,
            fill_color=colore,
            fill_opacity=0.9,
            popup=folium.Popup(popup_html, max_width=350),
            tooltip=f"id_procedi: {id_corrente}",
        ).add_to(fg_punti)

        comune_ist = None

        if "comune_ist" in row.index and pd.notna(row["comune_ist"]):
            comune_ist = str(row["comune_ist"]).strip().zfill(6)

        elif procedimenti is not None and "id_procedi" in procedimenti.columns:
            proc_match = procedimenti[
                procedimenti["id_procedi"].astype(str).str.strip() == id_corrente
            ].copy()

            if not proc_match.empty and "comune_ist" in proc_match.columns:
                comune_ist = str(proc_match.iloc[0]["comune_ist"]).strip().zfill(6)

        if comuni is not None and comune_ist is not None and "istat_comu" in comuni.columns:
            comune_layer = comuni[
                comuni["istat_comu"].astype(str).str.strip().str.zfill(6) == comune_ist
            ].copy()

            if not comune_layer.empty:
                comune_layer = comune_layer[comune_layer.geometry.notna()].copy()

                if not comune_layer.empty:
                    comune_layer = comune_layer.dissolve(by="istat_comu", as_index=False)
                    comune_layer = comune_layer.to_crs(epsg=4326)

                    comune_layer_folium = prepara_gdf_per_folium(comune_layer)

                    folium.GeoJson(
                        comune_layer_folium,
                        name=f"Comune {id_corrente}",
                        style_function=lambda x, colore=colore: {
                            "color": colore,
                            "weight": 3,
                            "fillOpacity": 0.04,
                        },
                        tooltip=folium.GeoJsonTooltip(
                            fields=[
                                c for c in ["istat_comu", "nome_comun"]
                                if c in comune_layer.columns
                            ],
                            aliases=[
                                c for c in ["istat_comu", "nome_comun"]
                                if c in comune_layer.columns
                            ],
                            sticky=True
                        ) if any(
                            c in comune_layer.columns
                            for c in ["istat_comu", "nome_comun"]
                        ) else None
                    ).add_to(fg_comuni)

                    minx, miny, maxx, maxy = comune_layer.total_bounds
                    bounds_layers.extend([[miny, minx], [maxy, maxx]])

        if perimetrazioni is not None and "id_procedi" in perimetrazioni.columns:
            perim_layer = perimetrazioni[
                perimetrazioni["id_procedi"].astype(str).str.strip() == id_corrente
            ].copy()

            if not perim_layer.empty:
                perim_layer = perim_layer[perim_layer.geometry.notna()].copy()

                if not perim_layer.empty:
                    perim_layer = perim_layer.dissolve(by="id_procedi", as_index=False)
                    perim_layer = perim_layer.to_crs(epsg=4326)

                    perim_layer_folium = prepara_gdf_per_folium(perim_layer)

                    folium.GeoJson(
                        perim_layer_folium,
                        name=f"Perimetrazione {id_corrente}",
                        style_function=lambda x, colore=colore: {
                            "color": colore,
                            "weight": 3,
                            "fillOpacity": 0.15,
                        },
                        tooltip=folium.GeoJsonTooltip(
                            fields=[
                                c for c in ["id_procedi"]
                                if c in perim_layer.columns
                            ],
                            aliases=[
                                c for c in ["id_procedi"]
                                if c in perim_layer.columns
                            ],
                            sticky=True
                        ) if "id_procedi" in perim_layer.columns else None
                    ).add_to(fg_perim)

                    minx, miny, maxx, maxy = perim_layer.total_bounds
                    bounds_layers.extend([[miny, minx], [maxy, maxx]])

    fg_punti.add_to(m)
    fg_comuni.add_to(m)
    fg_perim.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)

    if bounds_layers:
        m.fit_bounds(bounds_layers)

    st_folium(
        m,
        width=None,
        height=700,
        returned_objects=[]
    )

def mostra_mappa(controlli, config_path, fonte, percorsi_layer, crs_xy_output):
    st.subheader("Mappa da id_procedi")

    st.markdown(
        "Cerca gli ID su tutti i record caricati e mostra una mappa "
        "interattiva unica con punti, comuni dichiarati e perimetrazioni."
    )

    chiave_input = f"{Path(config_path).expanduser().resolve()}_{fonte}"
    procedimenti_path = st.text_input(
        "Shapefile procedimenti",
        value=percorsi_layer[0],
        key=f"procedimenti_path_{chiave_input}",
    )

    perimetrazioni_path = st.text_input(
        "Shapefile perimetrazioni",
        value=percorsi_layer[1],
        key=f"perimetrazioni_path_{chiave_input}",
    )

    comuni_path = st.text_input(
        "Shapefile comuni",
        value=percorsi_layer[2],
        key=f"comuni_path_{chiave_input}",
    )

    st.markdown("**id_procedi**")
    id_input = st.text_area(
        "id_procedi",
        value="",
        key=f"id_mappa_{chiave_input}",
        help=(
            "Puoi inserire uno o più ID separati da virgola, punto e virgola, spazio o a capo."
        ),
        height=100,
        label_visibility="collapsed"
    )

    ids_input = parse_lista_id_procedi(id_input)

    st.caption(f"ID inseriti: {len(ids_input)}")

    if ids_input:
        controlli_tmp = controlli.copy()
        controlli_tmp["id_procedi"] = controlli_tmp["id_procedi"].astype(str).str.strip()

        rec = controlli_tmp[
            controlli_tmp["id_procedi"].isin(ids_input)
        ].copy()

        ids_trovati = sorted(rec["id_procedi"].astype(str).str.strip().unique().tolist())
        ids_non_trovati = [x for x in ids_input if x not in ids_trovati]

        if rec.empty:
            st.warning("Nessuno degli ID indicati è stato trovato nei file Excel caricati.")
        else:
            c1, c2, c3 = st.columns(3)

            c1.metric("ID richiesti", f"{len(ids_input):,}".replace(",", "."))
            c2.metric("ID trovati", f"{len(ids_trovati):,}".replace(",", "."))
            c3.metric("ID non trovati", f"{len(ids_non_trovati):,}".replace(",", "."))

            if ids_non_trovati:
                with st.expander("Mostra ID non trovati"):
                    st.write(ids_non_trovati)

            st.markdown("**Record nel file Excel di output**")

            st.dataframe(
                rec,
                width="stretch",
                hide_index=True
            )

            if not procedimenti_path or not perimetrazioni_path or not comuni_path:
                st.warning("Indica tutti e tre gli shapefile.")
            else:
                paths_mappa = (procedimenti_path, perimetrazioni_path, comuni_path)
                try:
                    procedimenti, perimetrazioni, comuni = carica_layer_mappa(
                        config_path, fonte, paths_mappa,
                        firma_files([Path(config_path)]) + firma_shapefile(paths_mappa),
                    )
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    st.error(f"Impossibile caricare gli shapefile della fonte selezionata: {exc}")
                    return

                if procedimenti is None or perimetrazioni is None or comuni is None:
                    st.error("Almeno uno shapefile non è stato letto. Controlla i percorsi.")
                else:
                    procedimenti_tmp = procedimenti.copy()
                    procedimenti_tmp["id_procedi"] = procedimenti_tmp["id_procedi"].astype(str).str.strip()

                    procedimenti_sel = procedimenti_tmp[
                        procedimenti_tmp["id_procedi"].isin(ids_input)
                    ].copy()

                    st.markdown("**Record nello shapefile Procedimenti**")

                    if procedimenti_sel.empty:
                        st.warning("Nessuno degli ID selezionati è stato trovato nello shapefile Procedimenti.")
                    else:
                        procedimenti_sel_tab = pd.DataFrame(procedimenti_sel.copy())
                        if "geometry" in procedimenti_sel_tab.columns:
                            procedimenti_sel_tab["geometry_wkt"] = procedimenti_sel_tab["geometry"].astype(str)
                            procedimenti_sel_tab = procedimenti_sel_tab.drop(columns=["geometry"])

                        st.dataframe(
                            procedimenti_sel_tab,
                            width="stretch",
                            hide_index=True
                        )

                    st.markdown("**Mappa**")

                    mappa_interattiva_multi_id(
                        rec=rec,
                        procedimenti=procedimenti,
                        perimetrazioni=perimetrazioni,
                        comuni=comuni,
                        ids_procedi=ids_input,
                        crs_xy_excel=crs_xy_output
                    )
