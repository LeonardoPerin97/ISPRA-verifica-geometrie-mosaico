"""Excel sintetici e distribuzioni dei confronti, una riga per procedimento."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .avanzamento import messaggio, per_regione
from .config import REGIONI
from .util import codice, normalizza_crs, scrivi_excel, testo

SOLO_MOSAICO = "PRESENTE_SOLO_NELLO_SHAPEFILE_UFFICIALE"
SOLO_TRASMESSI = "PRESENTE_SOLO_NEI_FILE_TRASMESSI"
SOGLIA_ZERO_M = 0.001
LIMITI_CLASSI_M = np.array(
    [0, 0.001, 1, 5, 10, 25, 50, 100, 200, 500, 1000, 5000, np.inf]
)
COLONNE_CRS = [
    "Regione",
    "Esito",
    "Numero",
    "Crs dati trasmessi",
    "D_min",
    "D_mediana",
    "D_media",
    "D_max",
]
COLONNE_DISTRIBUZIONI = [
    "Regione",
    "Crs dati trasmessi",
    "Classe distanza (m)",
    "Numero",
    "Percentuale",
    "Percentuale cumulata",
]


def _specifiche(layer):
    if layer == "punti":
        return (
            "distanza_m",
            "PRESENTE_IN_ENTRAMBI_COORDINATE_OK",
            "PRESENTE_IN_ENTRAMBI_COORDINATE_DIVERSE",
            "Distanza XY fra i punti",
        )
    if layer == "poligoni":
        return (
            "hausdorff_m",
            "PRESENTE_IN_ENTRAMBI_GEOMETRIA_OK",
            "PRESENTE_IN_ENTRAMBI_GEOMETRIA_DIVERSA",
            "Distanza di Hausdorff fra le geometrie",
        )
    raise ValueError("layer deve essere punti oppure poligoni")


def _nome_regione(reg):
    return f"{reg} - {REGIONI[reg]}" if reg in REGIONI else "Non attribuibile"


def _base_confronto(df, layer):
    metrica, ok, diversi, _ = _specifiche(layer)
    richieste = {"cod_reg", "id_procedi", "esito_confronto"}
    if not richieste.issubset(df.columns):
        raise ValueError(
            f"Colonne del confronto assenti: {sorted(richieste - set(df.columns))}"
        )
    base = df.copy()
    base["esito_confronto"] = base.esito_confronto.fillna("ESITO_NON_DISPONIBILE")
    ids = base.id_procedi.map(testo)
    if ids.isna().any() or ids.duplicated().any():
        raise ValueError(
            "Il riepilogo richiede una sola riga per ID non nullo, come prodotto dal confronto geometrico."
        )
    base["_reg"] = base.cod_reg.map(lambda v: codice(v, 2) or "NA")
    base["_regione"] = base._reg.map(_nome_regione)
    for col, assente in (
        ("presente_mosaico", SOLO_TRASMESSI),
        ("presente_trasmessi", SOLO_MOSAICO),
    ):
        base[col] = (
            base[col].eq(True) if col in base else base.esito_confronto.ne(assente)
        )
    origine = base.get(
        "crs_origine_trasmessi", pd.Series(index=base.index, dtype=object)
    )
    base["_crs"] = origine.map(normalizza_crs).fillna("NON_DISPONIBILE")
    base.loc[~base.presente_trasmessi, "_crs"] = "ASSENTE_NELLA_FONTE"
    valori = (
        pd.to_numeric(base[metrica], errors="coerce")
        if metrica in base
        else pd.Series(np.nan, index=base.index)
    )
    validi = (
        base.presente_mosaico
        & base.presente_trasmessi
        & base.esito_confronto.isin([ok, diversi])
        & np.isfinite(valori)
        & valori.ge(0)
    )
    base["_distanza"] = valori.where(validi)
    return base


def _etichetta_esito(esito, layer):
    _, ok, diversi, _ = _specifiche(layer)
    etichette = {
        ok: "Presente in entrambi: coordinate OK"
        if layer == "punti"
        else "Presente in entrambi: geometria OK",
        diversi: "Presente in entrambi: coordinate diverse"
        if layer == "punti"
        else "Presente in entrambi: geometria diversa",
        SOLO_MOSAICO: "Presente solo nello shapefile MOSAICO",
        SOLO_TRASMESSI: "Presente solo nei file trasmessi",
        "PRESENTE_IN_ENTRAMBI_AMBIGUO_DUPLICATI": "Presente in entrambi: duplicati ambigui",
        "PRESENTE_IN_ENTRAMBI_COORDINATE_NON_VALUTABILI": "Presente in entrambi: coordinate non valutabili",
        "PRESENTE_IN_ENTRAMBI_GEOMETRIA_NON_VALUTABILE": "Presente in entrambi: geometria non valutabile",
    }
    return etichette.get(esito, str(esito))


def riepiloghi_match(df, layer="punti"):
    """Statistiche sui valori originali; azzera solo D_* esportate inferiori a 1 mm."""
    base = _base_confronto(df, layer)
    _, ok, diversi, _ = _specifiche(layer)
    canonici = [ok, diversi, SOLO_MOSAICO, SOLO_TRASMESSI]
    altri = sorted(set(base.esito_confronto.dropna()) - set(canonici))
    stati = canonici + altri
    nomi = {SOLO_MOSAICO: "PRESENTE_SOLO_IN_MOSAICO"}
    colonne = ["REGIONE", "N PROCEDIMENTI MOSAICO"] + [nomi.get(s, s) for s in stati]
    righe = []
    for _, gruppo in base.groupby("_reg", sort=True):
        conteggi = gruppo.esito_confronto.value_counts()
        righe.append(
            [
                gruppo._regione.iloc[0],
                int(gruppo.presente_mosaico.sum()),
                *[int(conteggi.get(s, 0)) for s in stati],
            ]
        )
    counts = pd.DataFrame(righe, columns=colonne)

    righe_crs = []
    for (_, esito, crs), gruppo in base.groupby(
        ["_reg", "esito_confronto", "_crs"], dropna=False, sort=True
    ):
        valori = gruppo._distanza.dropna()
        statistiche = (
            [valori.min(), valori.median(), valori.mean(), valori.max()]
            if len(valori)
            else [np.nan] * 4
        )
        # Non arrotondare gli input delle statistiche né cambiare la classificazione.
        statistiche = [
            0.0 if pd.notna(v) and v < SOGLIA_ZERO_M else v for v in statistiche
        ]
        righe_crs.append(
            [
                gruppo._regione.iloc[0],
                _etichetta_esito(esito, layer),
                len(gruppo),
                crs,
                *statistiche,
            ]
        )
    crs = pd.DataFrame(righe_crs, columns=COLONNE_CRS)

    distribuzioni = []
    selezionati = base.loc[base.esito_confronto.eq(diversi) & base._distanza.notna()]
    for (_, origine), gruppo in selezionati.groupby(["_reg", "_crs"], sort=True):
        n = len(gruppo)
        frequenze, _ = np.histogram(gruppo._distanza.to_numpy(), bins=LIMITI_CLASSI_M)
        cumulata = 0
        for i, numero in enumerate(frequenze):
            cumulata += int(numero)
            lo, hi = LIMITI_CLASSI_M[i : i + 2]
            etichetta = f"[{lo:g}, {hi:g})" if np.isfinite(hi) else f"≥ {lo:g}"
            distribuzioni.append(
                [
                    gruppo._regione.iloc[0],
                    origine,
                    etichetta,
                    int(numero),
                    int(numero) / n,
                    cumulata / n,
                ]
            )
    return {
        "conteggi": counts,
        "CRS": crs,
        "distribuzioni": pd.DataFrame(distribuzioni, columns=COLONNE_DISTRIBUZIONI),
    }


def salva_riepilogo_match(cfg, df, layer="punti", invalidi=None):
    """Esporta un Excel aggiuntivo nelle cartelle già configurate del confronto."""
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    _, _, _, nome_metrica = _specifiche(layer)
    folder = cfg.path("confronto_punti" if layer == "punti" else "confronto_poligoni")
    path = folder / f"riepilogo_aggregato_confronto_{layer}.xlsx"
    tabelle = riepiloghi_match(df, layer)
    folder.mkdir(parents=True, exist_ok=True)
    # Anche la formattazione finale viene completata prima di sostituire il file.
    with tempfile.TemporaryDirectory(prefix=".aggregati_", dir=folder) as temporanea:
        tmp = Path(temporanea) / path.name
        scrivi_excel(tmp, tabelle)
        book = load_workbook(tmp)
        for ws in book:
            ws.sheet_view.showGridLines = False
            ws.freeze_panes = "B2"
            ws.row_dimensions[1].height = 72 if ws.title == "conteggi" else 34
            for cell in ws[1]:
                cell.alignment = Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                )
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(
                        vertical="center", wrap_text=isinstance(cell.value, str)
                    )
            for i in range(2, ws.max_row + 1):
                ws.row_dimensions[i].height = 32
        s = book["conteggi"]
        s.column_dimensions["A"].width = 31
        for cells in list(s.columns)[1:]:
            s.column_dimensions[cells[0].column_letter].width = 28
        s = book["CRS"]
        for col, larghezza in zip("ABCDEFGH", [31, 53, 12, 35, 17, 17, 17, 17]):
            s.column_dimensions[col].width = larghezza
        for row in s.iter_rows(min_row=2, min_col=5, max_col=8):
            for cell in row:
                cell.number_format = "[=0]0;0.000"
        note = [
            f"D_min, D_mediana, D_media e D_max: {nome_metrica}, in metri nel CRS {cfg.crs}.",
            "Statistiche per regione, esito e CRS originale dei trasmessi. Distanze mancanti, non finite o non confrontabili restano vuote.",
            "I valori D_* inferiori a 0,001 m sono esposti come 0. I calcoli usano le distanze originali; le tolleranze e gli esiti non cambiano.",
            "Numero conta gli ID del gruppo, anche se la distanza non è calcolabile. ASSENTE_NELLA_FONTE indica un ID assente nei trasmessi; NON_DISPONIBILE un CRS non documentato.",
            "I CRS riconosciuti ed equivalenti a un codice EPSG usano l'etichetta EPSG:codice. Le definizioni equivalenti confluiscono nello stesso gruppo; i CRS senza un equivalente riconosciuto restano descritti integralmente.",
            "Le distribuzioni comprendono soltanto gli esiti diversi con distanza calcolabile. Le classi sono chiuse a sinistra e aperte a destra; le percentuali si riferiscono al gruppo regione-CRS.",
        ]
        if invalidi is not None and "fonte" in invalidi:
            n_u, n_t = (
                int(invalidi.fonte.eq(f).sum()) for f in ("mosaico", "trasmessi")
            )
            note.append(
                f"Record senza ID esclusi dai conteggi per procedimento: MOSAICO {n_u}, trasmessi {n_t}. Dettaglio in record_senza_id del riepilogo completo."
            )
        ns = book.create_sheet("note")
        ns.append(["Descrizione"])
        for nota in note:
            ns.append([nota])
        ns.sheet_view.showGridLines = False
        ns.column_dimensions["A"].width = 125
        ns["A1"].font = Font(color="FFFFFF", bold=True)
        ns["A1"].fill = PatternFill("solid", fgColor="24536A")
        ns.row_dimensions[1].height = 28
        for row in ns.iter_rows(min_row=2):
            row[0].alignment = Alignment(vertical="center", wrap_text=True)
            ns.row_dimensions[row[0].row].height = 45
        s = book["distribuzioni"]
        for col, larghezza in zip("ABCDEF", [31, 35, 24, 14, 20, 25]):
            s.column_dimensions[col].width = larghezza
        for row in s.iter_rows(min_row=2, min_col=5, max_col=6):
            for cell in row:
                cell.number_format = "0.0%"
        book.save(tmp)
        book.close()
        os.replace(tmp, path)
    messaggio(f"Riepilogo aggregato {layer}: {path}")
    return path


def mostra_distribuzioni_match(df, layer="punti", cartella=None, mostra=True):
    """Istogramma e distribuzione cumulata per regione e CRS, solo esiti diversi."""
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator, PercentFormatter

    base = _base_confronto(df, layer)
    _, _, diversi, metrica = _specifiche(layer)
    selezione = base.loc[base.esito_confronto.eq(diversi) & base._distanza.notna()]
    if selezione.empty:
        messaggio(
            "Nessuna distanza calcolabile per gli esiti diversi: nessun grafico da produrre."
        )
        return []
    folder = Path(cartella) if cartella is not None else None
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
    paths = []
    gruppi = selezione.groupby(["_reg", "_crs"], sort=True)
    for (reg, crs), gruppo in per_regione(
        gruppi,
        lambda item: item[0][0],
        f"Distribuzioni {layer}",
        totale=gruppi.ngroups,
        unita="gruppo",
    ):
        valori = np.sort(gruppo._distanza.to_numpy())
        fig, assi = plt.subplots(1, 2, figsize=(12, 4.5))
        try:
            # Limita il numero di classi anche in presenza di valori estremi.
            n_classi = min(40, max(5, int(np.ceil(np.sqrt(len(valori))))))
            assi[0].hist(
                valori, bins=n_classi, color="#367B9C", alpha=0.8, edgecolor="white"
            )
            assi[0].set_ylabel("Numero di procedimenti")
            assi[0].yaxis.set_major_locator(MaxNLocator(integer=True))
            assi[0].set_title("Distribuzione delle distanze")
            margine = max(np.ptp(valori) * 0.05, valori[-1] * 0.01, 0.001)
            assi[1].step(
                np.r_[
                    max(0, valori[0] - margine),
                    valori,
                    valori[-1] + margine,
                ],
                np.r_[0, np.arange(1, len(valori) + 1) / len(valori), 1],
                where="post",
                color="#C57A38",
            )
            assi[1].set_ylim(0, 1.02)
            assi[1].yaxis.set_major_formatter(PercentFormatter(1))
            assi[1].set_title("Distribuzione cumulata")
            assi[1].set_ylabel("Percentuale di procedimenti")
            for ax in assi:
                ax.set_xlabel(f"{metrica} (m)")
                ax.grid(axis="y", alpha=0.2)
                ax.set_axisbelow(True)
            casi = (
                "1 procedimento"
                if len(valori) == 1
                else f"{len(valori):,} procedimenti"
            )
            fig.suptitle(f"{_nome_regione(reg)} — {crs} — {casi} con esito diverso")
            fig.tight_layout()
            if folder is not None:
                safe = "".join(c if c.isalnum() else "_" for c in crs)
                path = folder / f"{reg}_{safe}_distanze_{layer}.png"
                fig.savefig(path, dpi=160, bbox_inches="tight")
                paths.append(path)
            if mostra:
                plt.show()
        finally:
            plt.close(fig)
    return paths
