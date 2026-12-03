"""Calcoli dei riepiloghi Streamlit, indipendenti dall'interfaccia."""

import pandas as pd

from ..util import errori_elementari

REGIONE = ["cod_reg", "nome_regione", "regione_label"]


def filtra_regioni(df, selezione):
    return df.loc[df["regione_label"].isin(selezione)]


def calcola_sintesi_regioni(df):
    gruppi = df.groupby(REGIONE, dropna=False)
    sintesi = gruppi.agg(
        n_record=("id_procedi", "size"),
        n_id_distinti=("id_procedi", "nunique"),
        n_record_con_id=("id_procedi", "count"),
        n_ok=("esito_ok", "sum"),
        n_con_perimetrazione=("ha_perimetrazione", "sum"),
        n_fuori_comune=("errore_comune_effettivo", "sum"),
        n_fuori_perimetrazione=("errore_perimetrazione_effettivo", "sum"),
    ).reset_index()
    sintesi["n_record_senza_id"] = sintesi.n_record - sintesi.pop("n_record_con_id")
    sintesi["n_errori"] = sintesi.n_record - sintesi.n_ok
    sintesi["n_senza_perimetrazione"] = sintesi.n_record - sintesi.n_con_perimetrazione
    for percentuale, contatore in {
        "perc_ok": "n_ok",
        "perc_errori": "n_errori",
        "perc_con_perimetrazione": "n_con_perimetrazione",
    }.items():
        sintesi[percentuale] = 100 * sintesi[contatore] / sintesi.n_record
    return sintesi.sort_values("cod_reg")


def calcola_errori_elementari(df):
    colonne = [*REGIONE, "errore", "conteggio"]
    tabelle = []
    for (cod, nome, label), gruppo in df.groupby(REGIONE, dropna=False):
        conteggi = errori_elementari(gruppo).rename(columns={"Errore": "errore", "Conteggio": "conteggio"})
        if not conteggi.empty:
            tabelle.append(conteggi.assign(cod_reg=cod, nome_regione=nome, regione_label=label))
    return pd.concat(tabelle, ignore_index=True)[colonne] if tabelle else pd.DataFrame(columns=colonne)


def calcola_dettaglio_tipo_errore(df):
    return (
        df.groupby([*REGIONE, "tipo_errore"], dropna=False)
        .size()
        .reset_index(name="conteggio")
        .sort_values(["cod_reg", "conteggio"], ascending=[True, False])
    )
