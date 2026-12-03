"""Conteggi degli shapefile di input, senza modifiche o deduplicazioni dei dati.

I riepiloghi tabellari usano pandas; le etichette CRS usano il modulo comune
basato su pyproj. La lettura geografica viene importata quando si caricano i layer.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd


CAMPI_CHIAVE = (
    "cod_reg", "id_procedi", "geometria", "comune_ist", "comune_i_1",
    "comune_i_2", "coord_conv",
)
CAMPI_BASE = ("cod_reg", "id_procedi", "geometria")


def _ciclo(iterabile, descrizione, barra=None, **kwargs):
    return barra(iterabile, descrizione, **kwargs) if barra else iterabile


def descrivi_crs(value):
    """Identità, nome, tipo e unità dichiarati; non assegna CRS di default."""
    info = {
        "crs_originale": str(value) if value is not None else "ASSENTE",
        "crs_identificativo": None, "nome_crs": None, "tipo_crs": None,
        "unita_assi": None, "stato_crs": "ASSENTE",
    }
    if value is None:
        return info
    from .crs import crs_da_definizione, normalizza_crs

    try:
        crs = crs_da_definizione(value)
        if crs is None:
            raise ValueError("Definizione CRS non riconosciuta")
        authority = crs.to_authority()
        label = normalizza_crs(value)
        info.update({
            "crs_identificativo": label if label and label.startswith("EPSG:") else ":".join(authority) if authority else "CRS_PERSONALIZZATO",
            "nome_crs": crs.name,
            "tipo_crs": "Proiettato" if crs.is_projected else "Geografico" if crs.is_geographic else "Altro",
            "unita_assi": "; ".join(dict.fromkeys(a.unit_name for a in crs.axis_info if a.unit_name)),
            "stato_crs": "DICHIARATO",
        })
    except (ValueError, RuntimeError) as exc:
        info["stato_crs"] = "NON_RICONOSCIUTO"
        info["nome_crs"] = str(exc)
    return info


def normalizza_layer(gdf, fonte, layer, path, nomi_regioni, barra=None):
    """Mantiene tutte le righe; le geometrie sono confrontate per WKB esatto."""
    from .util import codice, coord_conv, id_completo, regione_id, trova_colonna

    aliases = {
        "cod_reg": ["cod_reg", "codice_regione", "istat_regi"],
        "id_procedi": ["id_procedi", "id_procedimento"],
        "comune_ist": ["comune_ist", "codiceComunePrincipale"],
        "comune_i_1": ["comune_i_1", "comune_i1", "codicePrimoComuneSecondario"],
        "comune_i_2": ["comune_i_2", "comune_i2", "codiceSecondoComuneSecondario"],
        "coord_conv": ["coord_conv", "tipo_coordinate", "coordConvReali"],
    }
    columns = {k: trova_colonna(gdf.columns, v) for k, v in aliases.items()}
    result = pd.DataFrame(index=range(len(gdf)))
    for key, col in columns.items():
        values = gdf[col].reset_index(drop=True) if col is not None else None
        result[key] = values
    declared = result.cod_reg.map(lambda value: codice(value, 2))
    ids = result.id_procedi.map(id_completo)
    prefix = ids.map(regione_id)
    valid_declared = declared.where(declared.isin(nomi_regioni))
    valid_prefix = prefix.where(prefix.isin(nomi_regioni))
    result["cod_reg"] = valid_declared.fillna(valid_prefix).where(
        lambda s: s.notna(), None
    )
    result["regione_dichiarata"] = declared
    result["regione_id_diversa"] = (
        valid_declared.notna() & valid_prefix.notna() & valid_declared.ne(valid_prefix)
    )
    result["regione_dichiarata_non_riconosciuta"] = (
        declared.notna() & ~declared.isin(nomi_regioni)
    )
    result["id_procedi"] = [
        id_completo(value, region)
        for value, region in zip(ids, result.cod_reg)
    ]
    for key in ("comune_ist", "comune_i_1", "comune_i_2"):
        result[key] = result[key].map(lambda value: codice(value, 6))
    result["coord_conv"] = result.coord_conv.map(coord_conv).replace(
        "NON_DISPONIBILE", None
    )
    geometries = []
    for geom in _ciclo(
        gdf.geometry, f"Esplorazione {fonte}: {layer}", barra,
        totale=len(gdf), lascia=False,
    ):
        missing = geom is None or pd.isna(geom)
        geometries.append({
            "geometria": None if missing else geom.wkb,
            "geometria_nulla": bool(missing),
            "geometria_vuota": False if missing else bool(geom.is_empty),
            "geometria_valida": False if missing else bool(geom.is_valid),
            "tipo_geometria": None if missing else geom.geom_type,
        })
    for key in (
        "geometria", "geometria_nulla", "geometria_vuota",
        "geometria_valida", "tipo_geometria",
    ):
        result[key] = [r[key] for r in geometries]
    for key in ("geometria_nulla", "geometria_vuota", "geometria_valida"):
        result[key] = result[key].astype(bool)
    result["fonte"] = fonte
    result["layer"] = layer
    result["file_input"] = str(path)
    result["riga_input"] = range(1, len(result) + 1)
    result.attrs["campi_origine"] = {
        **{k: columns.get(k) for k in CAMPI_CHIAVE if k != "geometria"},
        "geometria": gdf.geometry.name,
    }
    return result


def carica_input_esplorazione(cfg, fonti=("trasmessi", "caricati")):
    """Legge solo i quattro input configurati; non rilegge Excel, ZIP o comuni."""
    import geopandas as gpd
    from .avanzamento import barra, messaggio
    from .config import REGIONI

    if not fonti or set(fonti) - {"trasmessi", "caricati"}:
        raise ValueError("FONTI deve contenere trasmessi e/o caricati")
    datasets, metadata = {}, []
    for fonte in dict.fromkeys(fonti):
        from .provenienza import leggi_preparazione

        prep = leggi_preparazione(cfg) if fonte == "trasmessi" else None
        source = "mosaico" if fonte == "caricati" else "trasmessi"
        paths = cfg.layer_paths(source)
        for layer, path in zip(("procedimenti", "perimetrazioni"), paths[:2]):
            if not path.is_file():
                raise FileNotFoundError(f"Input {fonte}/{layer} assente: {path}")
            messaggio(f"Lettura esplorativa: {fonte}, {layer}: {path.name}")
            gdf = gpd.read_file(path)
            datasets[(fonte, layer)] = normalizza_layer(
                gdf, fonte, layer, path, REGIONI, barra
            )
            crs_info = descrivi_crs(gdf.crs)
            datasets[(fonte, layer)].attrs["crs_info"] = crs_info
            metadata.append({
                "fonte": fonte, "layer": layer, "file_input": str(path),
                "n_record_shapefile": len(gdf),
                **crs_info,
                "campi_shapefile": "; ".join(map(str, gdf.columns)),
                "regioni_preparazione": (
                    "; ".join(prep.get("regioni_richieste") or [])
                    or "Tutte le regioni richieste"
                ) if prep else "Manifest non disponibile/non applicabile",
                "copie_punti_gia_escluse": prep.get(
                    "n_copie_punti_escluse", prep.get("n_copie_identiche_escluse")
                ) if prep and layer == "procedimenti" else None,
                "copie_perimetrazioni_gia_escluse": prep.get("n_copie_perimetrazioni_escluse")
                if prep and layer == "perimetrazioni" else None,
            })
    return datasets, pd.DataFrame(metadata)


def _complete(frame, layer):
    required = (
        (*CAMPI_BASE, "comune_ist", "coord_conv")
        if layer == "procedimenti" else CAMPI_BASE
    )
    return frame[list(required)].notna().all(axis=1) & ~frame.geometria_vuota


def _metriche(frame, layer):
    complete = _complete(frame, layer)
    nonempty = ~frame.geometria_nulla & ~frame.geometria_vuota
    geometries = frame.loc[nonempty]
    frequencies = geometries.geometria.value_counts()
    shared = geometries.groupby("geometria")["id_procedi"].nunique()
    shared = shared.index[shared.gt(1)]
    same_id = frame.id_procedi.notna() & frame.cod_reg.notna() & frame.duplicated(
        ["cod_reg", "id_procedi"], keep=False
    )
    distinct_complete = len(frame.loc[complete].drop_duplicates(list(CAMPI_CHIAVE)))
    return {
        "n_record": len(frame),
        "n_id_non_nulli": int(frame.id_procedi.notna().sum()),
        "n_id_distinti_non_nulli": frame.id_procedi.nunique(),
        "n_id_ripetuti": frame.loc[same_id, "id_procedi"].nunique(),
        "n_record_id_ripetuto": int(same_id.sum()),
        "n_geometrie_nulle": int(frame.geometria_nulla.sum()),
        "n_geometrie_vuote": int((~frame.geometria_nulla & frame.geometria_vuota).sum()),
        "n_geometrie_non_nulle": int((~frame.geometria_nulla).sum()),
        "n_geometrie_non_vuote": int(nonempty.sum()),
        "n_geometrie_distinte_non_vuote": frame.loc[nonempty, "geometria"].nunique(),
        "n_record_geometria_unica": int(frequencies.eq(1).sum()),
        "n_geometrie_ripetute_distinte": int(frequencies.gt(1).sum()),
        "n_record_geometria_ripetuta": int(frequencies.loc[frequencies.gt(1)].sum()),
        "n_ripetizioni_geometria": len(geometries) - len(frequencies),
        "n_geometrie_con_id_diversi": len(shared),
        "n_id_con_geometria_condivisa": geometries.loc[
            geometries.geometria.isin(shared), "id_procedi"
        ].nunique(),
        "n_id_senza_geometria_non_vuota": frame.id_procedi.nunique()
        - geometries.id_procedi.nunique(),
        "n_geometrie_valide_non_vuote": int((nonempty & frame.geometria_valida).sum()),
        "n_comune_principale_non_nullo": int(frame.comune_ist.notna().sum()),
        "n_tipo_coordinate_noto": int(frame.coord_conv.notna().sum()),
        "n_combinazioni_distinte": len(frame.drop_duplicates(list(CAMPI_CHIAVE))),
        "n_record_completi": int(complete.sum()),
        "n_combinazioni_distinte_complete": distinct_complete,
        "n_copie_identiche_complete": int(complete.sum()) - distinct_complete,
        "n_regione_id_diversa": int(frame.regione_id_diversa.sum()),
    }


def analizza_input(datasets, nomi_regioni, regioni=None, barra=None):
    """Riepiloghi e dettaglio; i conteggi sono separati per regione e fonte."""
    if not datasets:
        raise ValueError("Nessun input da analizzare")
    requested = list(nomi_regioni) if regioni is None else list(dict.fromkeys(regioni))
    if not requested or set(requested) - set(nomi_regioni):
        raise ValueError("Elenco REGIONI non valido")
    summaries, fields, copies, repeated, missing, schemas, crs_rows = [], [], [], [], [], [], []
    repeated_geometries, repeated_geometry_records = [], []
    include_unknown = any(frame.cod_reg.isna().any() for frame in datasets.values())
    for (fonte, layer), original in _ciclo(
        datasets.items(), "Esplorazione: fonti e layer", barra,
        totale=len(datasets), unita="layer",
    ):
        frame = original.loc[
            original.cod_reg.isin(requested) | original.cod_reg.isna()
        ].copy()
        origins = original.attrs.get("campi_origine", {})
        for key in CAMPI_CHIAVE:
            schemas.append({
                "fonte": fonte, "layer": layer, "campo": key,
                "colonna_shapefile": origins.get(key),
                "nota": (
                    "Se assente, regione ricavata dal prefisso dell'ID"
                    if key == "cod_reg" else
                    "Facoltativo nei punti" if key in {"comune_i_1", "comune_i_2"} else
                    "Non richiesto per le perimetrazioni"
                    if layer == "perimetrazioni" and key not in CAMPI_BASE else ""
                ),
            })
        codes = requested + ([None] if include_unknown else [])
        for code in _ciclo(
            codes, f"Regioni {fonte}: {layer}", barra,
            totale=len(codes), unita="regione", lascia=False,
        ):
            group = frame.loc[frame.cod_reg.eq(code) if code else frame.cod_reg.isna()]
            base = {
                "fonte": fonte, "layer": layer,
                "cod_reg": code or "NON_ATTRIBUIBILE",
                "regione": nomi_regioni.get(code, "Non attribuibile"),
            }
            summaries.append({**base, **_metriche(group, layer)})
            if len(group):
                crs_rows.append({
                    **base, "n_record": len(group),
                    "n_id_distinti_non_nulli": group.id_procedi.nunique(),
                    **original.attrs.get("crs_info", {
                        "crs_originale": None, "crs_identificativo": None,
                        "nome_crs": None, "tipo_crs": None, "unita_assi": None,
                        "stato_crs": "NON_DOCUMENTATO",
                    }),
                })
            for key in CAMPI_CHIAVE:
                fields.append({
                    **base, "campo": key, "colonna_shapefile": origins.get(key),
                    "n_record": len(group),
                    "n_non_nulli": int(group[key].notna().sum()),
                    "n_distinti_non_nulli": group[key].nunique(),
                    "n_nulli": int(group[key].isna().sum()),
                })
        valid_id = frame.loc[
            frame.id_procedi.notna() & frame.cod_reg.notna()
            & frame.duplicated(["cod_reg", "id_procedi"], keep=False)
        ]
        for (code, pid), group in valid_id.groupby(["cod_reg", "id_procedi"], sort=False):
            if len(group) > 1:
                repeated.append({
                    "fonte": fonte, "layer": layer, "cod_reg": code,
                    "regione": nomi_regioni[code], "id_procedi": pid,
                    "n_record": len(group),
                    "n_geometrie_distinte_non_nulle": group.geometria.nunique(),
                    "n_combinazioni_distinte": len(group.drop_duplicates(list(CAMPI_CHIAVE))),
                    "n_record_completi": int(_complete(group, layer).sum()),
                })
        nonempty = frame.loc[~frame.geometria_nulla & ~frame.geometria_vuota]
        same_geometry = nonempty.loc[
            nonempty.duplicated(["cod_reg", "geometria"], keep=False)
        ]
        geometry_groups = same_geometry.groupby(["cod_reg", "geometria"], dropna=False, sort=False)
        for (code, wkb), group in _ciclo(
            geometry_groups,
            f"Geometrie ripetute {fonte}: {layer}", barra,
            totale=geometry_groups.ngroups,
            lascia=False,
        ):
            ids = sorted(group.id_procedi.dropna().unique())
            no_id = int(group.id_procedi.isna().sum())
            different_ids = len(ids) > 1
            digest = hashlib.sha256(wkb).hexdigest()
            repeated_geometries.append({
                "fonte": fonte, "layer": layer,
                "cod_reg": code if pd.notna(code) else "NON_ATTRIBUIBILE",
                "regione": nomi_regioni.get(code, "Non attribuibile"),
                "impronta_geometria": digest,
                "n_record": len(group), "n_ripetizioni": len(group) - 1,
                "n_id_distinti_non_nulli": len(ids), "n_record_id_mancante": no_id,
                "id_procedimenti": "; ".join(ids),
                "condivisa_da_id_diversi": different_ids,
                "tipo_ripetizione": (
                    "ID_DIVERSI" if different_ids else
                    "STESSO_ID" if len(ids) == 1 and no_id == 0 else
                    "UN_ID_E_ID_MANCANTI" if len(ids) == 1 else "SOLO_ID_MANCANTI"
                ),
                "righe_input": "; ".join(map(str, group.riga_input)),
            })
            detail = group.copy()
            detail["impronta_geometria"] = digest
            detail["n_record_stessa_geometria"] = len(group)
            detail["n_id_stessa_geometria"] = len(ids)
            detail["condivisa_da_id_diversi"] = different_ids
            repeated_geometry_records.append(detail.drop(columns="geometria"))
        complete = frame.loc[_complete(frame, layer)]
        duplicated = complete.duplicated(list(CAMPI_CHIAVE), keep=False)
        if duplicated.any():
            grouped = complete.loc[duplicated].groupby(list(CAMPI_CHIAVE), dropna=False, sort=False)
            for key, group in grouped:
                copies.append({
                    "fonte": fonte, "layer": layer,
                    **dict(zip(CAMPI_CHIAVE, key)),
                    "n_record": len(group), "n_copie_in_eccesso": len(group) - 1,
                    "righe_input": "; ".join(map(str, group.riga_input)),
                })
        incomplete = frame.loc[~_complete(frame, layer)].copy()
        if len(incomplete):
            required = list(CAMPI_BASE) + (
                ["comune_ist", "coord_conv"] if layer == "procedimenti" else []
            )
            incomplete["motivo"] = [
                "; ".join(
                    [key + " mancante" for key in required if pd.isna(row[key])]
                    + (["geometria vuota"] if row["geometria_vuota"] else [])
                ) for row in incomplete.to_dict("records")
            ]
            missing.append(incomplete)
    summary = pd.DataFrame(summaries)
    metrics = ["n_record", "n_id_distinti_non_nulli", "n_combinazioni_distinte_complete"]
    comparison = summary.pivot(
        index=["cod_reg", "regione", "layer"], columns="fonte", values=metrics
    )
    comparison.columns = [f"{metric}_{fonte}" for metric, fonte in comparison.columns]
    comparison = comparison.reset_index()
    if {"trasmessi", "caricati"} <= set(summary.fonte):
        for metric in metrics:
            comparison[f"{metric}_caricati_meno_trasmessi"] = (
                comparison[f"{metric}_caricati"] - comparison[f"{metric}_trasmessi"]
            )
    result = {
        "riepilogo_regionale": summary,
        "confronto_fonti": comparison,
        "campi_per_regione": pd.DataFrame(fields),
        "schema_campi": pd.DataFrame(schemas),
        "crs_per_regione": pd.DataFrame(crs_rows, columns=[
            "fonte", "layer", "cod_reg", "regione", "n_record", "n_id_distinti_non_nulli",
            "crs_originale", "crs_identificativo", "nome_crs", "tipo_crs",
            "unita_assi", "stato_crs",
        ]),
        "id_ripetuti": pd.DataFrame(repeated, columns=[
            "fonte", "layer", "cod_reg", "regione", "id_procedi", "n_record",
            "n_geometrie_distinte_non_nulle", "n_combinazioni_distinte",
            "n_record_completi",
        ]),
        "combinazioni_ripetute": pd.DataFrame(copies, columns=[
            "fonte", "layer", *CAMPI_CHIAVE, "n_record", "n_copie_in_eccesso",
            "righe_input",
        ]),
        "geometrie_ripetute": pd.DataFrame(repeated_geometries, columns=[
            "fonte", "layer", "cod_reg", "regione", "impronta_geometria",
            "n_record", "n_ripetizioni", "n_id_distinti_non_nulli",
            "n_record_id_mancante", "id_procedimenti", "condivisa_da_id_diversi",
            "tipo_ripetizione", "righe_input",
        ]),
        "record_geometrie_ripetute": pd.concat(repeated_geometry_records, ignore_index=True)
        if repeated_geometry_records else pd.DataFrame(columns=[
            "fonte", "layer", "cod_reg", "id_procedi", "file_input", "riga_input",
            "comune_ist", "comune_i_1", "comune_i_2", "coord_conv", "impronta_geometria",
            "n_record_stessa_geometria", "n_id_stessa_geometria", "condivisa_da_id_diversi",
        ]),
        "record_incompleti": pd.concat(missing, ignore_index=True)
        if missing else pd.DataFrame(columns=[
            "fonte", "layer", "file_input", "riga_input", *CAMPI_CHIAVE, "motivo",
        ]),
    }
    for name in ("combinazioni_ripetute", "record_incompleti"):
        table = result[name]
        if "geometria" in table:
            table["impronta_geometria"] = table.geometria.map(
                lambda wkb: hashlib.sha256(wkb).hexdigest() if isinstance(wkb, bytes) else None
            )
            result[name] = table.drop(columns="geometria")
    return result


def riepiloga_crs_origine(cfg, regioni=None):
    """CRS di origine dai soli CSV di tracciabilità; base di conteggio esplicita."""
    fields = ["cod_reg", "id_procedi", "sistema_riferimento", "crs_interpretato", "crs_usato"]
    columns = [
        "fonte", "layer", "cod_reg", "crs_origine", "n_record",
        "n_id_distinti_non_nulli", "n_record_override_crs", "file_tracciabilita",
    ]
    from .crs import normalizza_crs

    groups, statuses = [], []
    for layer in ("procedimenti", "perimetrazioni"):
        path = cfg.path("preparati") / f"{layer}_trasmessi_tracciabilita.csv"
        status = {"layer": layer, "file_tracciabilita": str(path), "stato": "ASSENTE", "nota": "CSV non disponibile; CRS di origine non ricostruibili dallo shapefile preparato"}
        if path.is_file():
            try:
                frame = pd.read_csv(path, sep=";", dtype=str, usecols=lambda col: col in fields)
                missing = set(fields) - set(frame.columns)
                if missing:
                    status.update(stato="COLONNE_ASSENTI", nota=", ".join(sorted(missing)))
                else:
                    frame["cod_reg"] = frame.cod_reg.str.strip().str.zfill(2)
                    if regioni is not None:
                        frame = frame.loc[frame.cod_reg.isin(regioni) | frame.cod_reg.isna()]
                    frame["crs_origine"] = frame.crs_usato.map(normalizza_crs).fillna(
                        frame.crs_interpretato.map(normalizza_crs)
                    )
                    unresolved = frame.crs_origine.isna()
                    frame.loc[unresolved, "crs_origine"] = frame.loc[
                        unresolved, "sistema_riferimento"
                    ].map(lambda value: "ASSENTE" if pd.isna(value) else "NON_RICONOSCIUTO")
                    frame["override"] = frame.crs_interpretato.isna() & frame.crs_usato.notna()
                    frame["cod_reg"] = frame.cod_reg.fillna("NON_ATTRIBUIBILE")
                    grouped = frame.groupby(["cod_reg", "crs_origine"], sort=False).agg(
                        n_record=("id_procedi", "size"),
                        n_id_distinti_non_nulli=("id_procedi", "nunique"),
                        n_record_override_crs=("override", "sum"),
                    ).reset_index()
                    grouped["fonte"] = "trasmessi"
                    grouped["layer"] = layer
                    grouped["file_tracciabilita"] = str(path)
                    groups.append(grouped[columns])
                    status.update(stato="LETTO", nota=f"{len(frame)} record nella tracciabilità selezionata")
            except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
                status.update(stato="ERRORE_LETTURA", nota=str(exc))
        statuses.append(status)
    summary = pd.concat(groups, ignore_index=True) if groups else pd.DataFrame(columns=columns)
    return summary, pd.DataFrame(statuses)


def esporta_esplorazione(tabelle, cartella):
    """CSV completi, senza il limite di righe usato per la visualizzazione."""
    folder = Path(cartella)
    folder.mkdir(parents=True, exist_ok=True)
    for name, table in tabelle.items():
        table.to_csv(folder / f"{name}.csv", sep=";", index=False, encoding="utf-8-sig")
    return folder
