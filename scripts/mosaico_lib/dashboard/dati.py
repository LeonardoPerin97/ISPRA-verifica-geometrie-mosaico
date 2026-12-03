"""Lettura e cache per le due fonti dei risultati."""

from pathlib import Path

import pandas as pd
import streamlit as st

from ..config import Config, REGIONI, carica_config
from ..controlli import carica_dati, leggi_controlli
from ..util import OK, codice, id_completo, testo

COLONNE_ATTESE_CONTROLLI = [
    "cod_reg",
    "id_procedi",
    "match_perimetrazione",
    "esito_comune_dichiarato",
    "esito_perimetrazione_dichiarata",
    "esito_ricerca_comune_reale",
    "esito_ricerca_perimetrazione_reale",
    "nome_comun",
    "comune_ist",
    "comune_contenente_reale",
    "nome_comune_contenente_reale",
    "perimetrazione_contenente_reale",
    "x",
    "y",
    "tipo_coordinate",
    "distanza_da_comune_m",
    "classe_distanza_comune",
    "distanza_da_perimetrazione_m",
    "classe_distanza_perimetrazione",
    "comune_i_1",
    "comune_i_2",
    "esito_controllo_comuni_secondari",
    "comuni_secondari_contenenti_punto",
    "tipo_errore",
]

def firma_files(paths):
    """Invalida la cache quando cambiano gli input della fonte selezionata."""
    return tuple(
        (str(p), p.stat().st_mtime_ns, p.stat().st_size)
        for p in paths if p.is_file()
    )

def firma_shapefile(paths):
    membri = []
    for value in paths:
        p = Path(value)
        membri.extend(sorted(p.parent.glob(p.stem + ".*")) if p.suffix.lower() == ".shp" else [p])
    return firma_files(membri)

@st.cache_resource(show_spinner="Lettura shapefile...")
def carica_layer_mappa(config_path, fonte, paths, firma):
    """Carica e normalizza i tre layer della stessa fonte degli esiti."""
    cfg = carica_config(config_path)
    chiavi = (
        "procedimenti_mosaico" if fonte == "mosaico" else "procedimenti_trasmessi",
        "perimetrazioni_mosaico" if fonte == "mosaico" else "perimetrazioni_trasmesse",
        "comuni",
    )
    percorsi = {**cfg.valori["percorsi"], **dict(zip(chiavi, paths))}
    config_mappa = Config(cfg.root, {**cfg.valori, "percorsi": percorsi})
    return carica_dati(config_mappa, fonte)

@st.cache_data(show_spinner="Lettura dei file output_*.xlsx...")
def carica_controlli(data_dir: str, firma=()) -> pd.DataFrame:
    dati, meta = leggi_controlli(data_dir)
    dati["file_origine"] = dati["file_output"]
    colonne_output = COLONNE_ATTESE_CONTROLLI + ["file_origine"]
    out = dati.reindex(columns=colonne_output).copy()

    out["cod_reg"] = out["cod_reg"].apply(lambda v: codice(v, 2))
    out["nome_regione"] = out["cod_reg"].map(REGIONI).fillna(out["cod_reg"])
    out["id_procedi"] = out["id_procedi"].map(id_completo)

    if "comune_ist" in out.columns:
        out["comune_ist"] = out["comune_ist"].map(lambda v: codice(v, 6))

    if "comune_contenente_reale" in out.columns:
        out["comune_contenente_reale"] = out["comune_contenente_reale"].map(testo)

    out["regione_label"] = (
        out["cod_reg"].fillna("NA")
        + " - "
        + out["nome_regione"].fillna("Non definita")
    )

    out["tipo_errore"] = out["tipo_errore"].fillna("NON_DEFINITO").astype(str)

    out["esito_ok"] = out["tipo_errore"].isin(OK)

    out["esito_sintetico"] = out["esito_ok"].map({True: "OK", False: "Errore"})

    out["esito_dettaglio"] = out["tipo_errore"].map({
        "OK": "OK",
        "OK_COMUNE_SECONDARIO": "OK comune secondario",
    }).fillna("Errore")

    tipo = out["tipo_errore"].fillna("").astype(str)

    out["errore_comune_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_COMUNE", regex=False, na=False)
    )

    out["errore_perimetrazione_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_PERIMETRAZIONE", regex=False, na=False)
    )

    out["errore_comune_vicino_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_COMUNE_VICINO", regex=False, na=False)
    )

    out["errore_comune_lontano_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_COMUNE_LONTANO", regex=False, na=False)
    )

    out["errore_perim_vicino_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_PERIMETRAZIONE_VICINO", regex=False, na=False)
    )

    out["errore_perim_lontano_effettivo"] = (
        (~out["esito_ok"])
        & tipo.str.contains("PUNTO_FUORI_PERIMETRAZIONE_LONTANO", regex=False, na=False)
    )

    for c in ["distanza_da_comune_m", "distanza_da_perimetrazione_m", "x", "y"]:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce")

    out["ha_perimetrazione"] = dati["match_perimetrazione"].eq(True) if "match_perimetrazione" in dati else out["esito_perimetrazione_dichiarata"].notna() & out["esito_perimetrazione_dichiarata"].ne("SENZA_PERIMETRAZIONE_ASSOCIATA")
    out.attrs = {"metadati_output": meta}
    return out
