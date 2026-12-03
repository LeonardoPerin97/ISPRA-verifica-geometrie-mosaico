"""Report regionali e riepilogo nazionale, comuni alle due fonti."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .avanzamento import barra, messaggio, per_regione
from .config import REGIONI
from .controlli import leggi_controlli
from .provenienza import richiedi_verifica_aggiornata
from .report_template import (
    dati_report_regionale, dettaglio_csv_report, scrivi_report_template,
    seleziona_record_report,
)
from .util import OK, errori_elementari, righe_meta, scrivi_excel

DESCRIZIONI = {
    "record_id": "Identificativo della riga di input; non sostituisce id_procedi.",
    "id_procedi": "Identificativo del procedimento. Più record possono avere lo stesso ID.",
    "cod_reg": "Codice regionale; 21 e 22 identificano le province autonome.",
    "nome_comun": "Nome del comune principale dichiarato, ricavato dal layer dei comuni.",
    "comune_ist": "Codice ISTAT del comune principale dichiarato.",
    "comune_i_1": "Codice ISTAT del primo comune secondario dichiarato.",
    "comune_i_2": "Codice ISTAT del secondo comune secondario dichiarato.",
    "comune_contenente_reale": "Codici dei comuni che coprono spazialmente il punto; ricerca limitata al sottoinsieme regionale (21/22 -> 04 nel layer comuni).",
    "nome_comune_contenente_reale": "Nomi dei comuni individuati spazialmente, anche in caso di più risultati.",
    "perimetrazione_contenente_reale": "ID delle perimetrazioni della Regione che coprono il punto; non costituisce una correzione automatica dell'associazione.",
    "x": "Coordinata Est nel CRS di analisi, in metri.",
    "y": "Coordinata Nord nel CRS di analisi, in metri.",
    "crs_coordinate": "CRS in cui sono espresse x e y.",
    "tipo_coordinate": "Coordinate reali, convenzionali oppure informazione non disponibile; nessuna categoria è esclusa automaticamente.",
    "distanza_da_comune_m": "Distanza minima dal comune principale, in metri; vuota se il controllo non è calcolabile.",
    "distanza_da_perimetrazione_m": "Distanza minima dalla perimetrazione associata, in metri; vuota se non calcolabile.",
    "tipo_errore_standard": "Esito considerando soltanto il comune principale.",
    "tipo_errore_con_secondari": "Esito che ammette i comuni secondari: rimuove soltanto gli errori di comune.",
    "tipo_errore": "Esito finale scelto dalla configurazione dell'esecuzione.",
    "esito_ok": "Vero per OK e OK_COMUNE_SECONDARIO.",
    "geom_stat": "Stato della geometria durante la preparazione dei dati trasmessi.",
    "match_perimetrazione": "Vero se esistono record di perimetrazione associati all'ID, anche con geometria inutilizzabile.",
    "match_comune": "Vero se il codice principale è presente nel layer dei comuni.",
    "esito_controllo_comuni_secondari": "Risultato del controllo aggiuntivo; la colonna non sovrascrive l'esito standard.",
}


def sintesi_regioni(df, col="tipo_errore"):
    rows = []
    for reg, g in df.groupby("cod_reg", dropna=False):
        n, ok = len(g), int(g[col].isin(OK).sum())
        rows.append(
            {
                "cod_reg": reg,
                "Regione": REGIONI.get(reg, "Non attribuibile"),
                "n_record": n,
                "n_procedimenti_distinti": g.id_procedi.nunique(),
                "n_record_senza_id": int(g.id_procedi.isna().sum()),
                "n_ok": ok,
                "n_da_verificare": n - ok,
                "percentuale_da_verificare": (n - ok) / n * 100 if n else None,
            }
        )
    return pd.DataFrame(rows)


def riepilogo_report(df, col):
    n = len(df)
    ok = int(df[col].isin(OK).sum())
    metrics = [
        ("Riepilogo dati", "Record controllati", n, n),
        (
            "Riepilogo dati",
            "Procedimenti distinti con ID",
            df.id_procedi.nunique(),
            None,
        ),
        ("Riepilogo dati", "Record senza ID", df.id_procedi.isna().sum(), n),
        ("Esito verifiche", "Record OK", ok, n),
        ("Esito verifiche", "Record da verificare", n - ok, n),
    ]
    for state, count in df[col].fillna("ESITO_NON_DISPONIBILE").value_counts().items():
        metrics.append(("Dettaglio esiti", state, count, n))
    return pd.DataFrame(
        [
            {
                "Sezione": section,
                "Indicatore": label,
                "Conteggio": int(count),
                "Denominatore": denom,
                "Percentuale": count / denom * 100 if denom else None,
            }
            for section, label, count, denom in metrics
        ]
    )


def crea_report(cfg, fonte="mosaico", modalita="finale", includi_recuperati=True):
    if fonte == "entrambe":
        return {
            f: crea_report(cfg, f, modalita, includi_recuperati=includi_recuperati)
            for f in barra(
                ("mosaico", "trasmessi"), "Fonti dei report", totale=2, unita="fonte"
            )
        }
    messaggio(f"Avvio report: fonte {fonte}, modalità {modalita}.")
    modes = {
        "finale": "tipo_errore",
        "standard": "tipo_errore_standard",
        "secondari": "tipo_errore_con_secondari",
    }
    if modalita not in modes:
        raise ValueError(f"Modalità non valida: {modalita}")
    col = modes[modalita]
    df, meta = leggi_controlli(cfg.path(f"output_{fonte}"))
    richiedi_verifica_aggiornata(cfg, fonte, meta)
    if col not in df:
        raise ValueError(f"Colonna {col} assente: rigenerare gli output di verifica.")
    folder = cfg.path(f"report_{fonte}")
    if modalita != "finale":
        folder = folder / modalita  # le modalità diverse non si sovrascrivono
    folder.mkdir(parents=True, exist_ok=True)
    template = Path(__file__).resolve().parents[2] / "templates" / "report_verifiche.xlsx"
    written = []
    gruppi = df.groupby("cod_reg", dropna=False)
    for reg, group in per_regione(
        gruppi,
        lambda item: item[0],
        f"Report {fonte}",
        totale=gruppi.ngroups,
        unita="regione",
    ):
        group = group.copy()
        group["esito_report"] = group[col]
        selected = seleziona_record_report(group, col, includi_recuperati)
        name = f"{reg}-{REGIONI.get(reg, 'Non_attribuibile').replace(' ', '_')}_elenco_record_da_verificare"
        dati = dati_report_regionale(group, col, meta, reg, fonte, modalita, includi_recuperati)
        scrivi_report_template(folder / f"{name}.xlsx", dati, template)
        dettaglio_csv_report(selected).to_csv(
            folder / f"{name}.csv", sep=";", index=False, encoding="utf-8-sig"
        )
        written.append(str(folder / f"{name}.xlsx"))
        messaggio(
            f"Report {reg} completato: {len(group)} record, {dati['n_critici']} con criticità, "
            f"{len(selected)} nell'elenco (recuperati inclusi: {dati['n_recuperati'] if includi_recuperati else 0})."
        )
    summary = sintesi_regioni(df, col)
    scrivi_excel(
        folder / "report_regioni_da_riepiloghi.xlsx",
        {
            "riepilogo_regioni": summary,
            "errori_elementari": errori_elementari(df, col),
            "metadati": righe_meta({**meta, "modalita_report": modalita}),
        },
    )
    messaggio(f"Report {fonte} completati. Output: {folder}")
    return summary, written
