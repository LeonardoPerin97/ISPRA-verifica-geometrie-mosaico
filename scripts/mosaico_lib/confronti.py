"""Confronti per ID con conteggi espliciti e nessun prodotto cartesiano."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import from_wkt

from .avanzamento import barra, messaggio, per_regione
from .controlli import leggi_controlli
from .preparazione import leggi_trasmessi
from .provenienza import leggi_preparazione, richiedi_verifica_aggiornata
from .riepiloghi_match import salva_riepilogo_match
from .util import (
    aggrega_poligoni,
    coord_conv,
    esito_normalizzato,
    id_completo,
    leggi_layer,
    normalizza_crs,
    punto_valido,
    regione_id,
    richiedi_colonne,
    righe_meta,
    scrivi_excel,
    split_errori,
    testo,
    trova_colonna,
)


def trasmessi_confronto(cfg, usa_preparati=True):
    if not usa_preparati:
        proc, perim, audit = leggi_trasmessi(cfg)
        if audit.get("stato", pd.Series(dtype=str)).eq("ERRORE_LETTURA").any():
            raise ValueError(
                "Lettura incompleta dei trasmessi. Eseguire la preparazione e controllare controlli_preparazione.xlsx."
            )
        return proc, perim
    folder = cfg.path("preparati")
    leggi_preparazione(cfg, obbligatoria=True)
    result = []
    for layer in barra(
        ("procedimenti", "perimetrazioni"),
        "Lettura dati trasmessi preparati",
        totale=2,
        unita="layer",
    ):
        messaggio(f"Lettura tracciabilità: {layer}...")
        df = pd.read_csv(
            folder / f"{layer}_trasmessi_tracciabilita.csv",
            sep=";",
            dtype={
                "id_procedi": str,
                "cod_reg": str,
                "comune_ist": str,
                "comune_i_1": str,
                "comune_i_2": str,
            },
        )
        geom = df.pop("geometry_wkt").map(
            lambda x: from_wkt(x) if pd.notna(x) else None
        )
        result.append(gpd.GeoDataFrame(df, geometry=geom, crs=cfg.crs))
    return tuple(result)


def mosaico_confronto(cfg, layer):
    key = (
        "procedimenti_mosaico" if layer == "procedimenti" else "perimetrazioni_mosaico"
    )
    df = leggi_layer(cfg.path(key), cfg, layer, "mosaico")
    col = trova_colonna(df.columns, ["id_procedi"])
    if col and col != "id_procedi":
        df = df.rename(columns={col: "id_procedi"})
    richiedi_colonne(df, ["id_procedi"], str(cfg.path(key)))
    df["id_procedi"] = df.id_procedi.map(id_completo)
    df["cod_reg"] = df.id_procedi.map(regione_id)
    return df


def _valori_distinti(values, normalizza=testo):
    """Una classe per l'insieme dei valori dell'ID, senza esplodere i record."""
    return ";".join(sorted({normalizza(v) or "NON_DISPONIBILE" for v in values}))


def _metadati_per_id(gdf, procedimenti=None):
    """CRS prima della riproiezione e tipo coordinate; eventuali valori multipli restano visibili."""
    df = pd.DataFrame({"id_procedi": gdf.id_procedi.to_numpy()})
    col_crs = trova_colonna(gdf.columns, ["crs_usato"])
    col_interpretato = trova_colonna(gdf.columns, ["crs_interpretato"])
    if col_crs or col_interpretato:
        # Nei preparati un CRS mancante resta sconosciuto: non usare il CRS uniforme.
        crs = gdf[col_crs].reset_index(drop=True).map(testo) if col_crs else pd.Series(None, index=df.index, dtype=object)
        if col_interpretato:
            crs = crs.fillna(gdf[col_interpretato].reset_index(drop=True).map(testo))
    else:
        origine = gdf.attrs.get("crs_origine_layer")
        if origine is None and isinstance(gdf, gpd.GeoDataFrame) and gdf.crs is not None:
            origine = gdf.crs.to_string()
        crs = pd.Series(origine, index=df.index, dtype=object)
    df["crs_origine"] = crs
    col_tipo = trova_colonna(gdf.columns, ["coord_conv", "tipo_coordinate", "coordConvReali"])
    df["coord_conv"] = gdf[col_tipo].reset_index(drop=True).map(coord_conv) if col_tipo else "NON_DISPONIBILE"
    col_file = trova_colonna(gdf.columns, ["file_origine"])
    df["file_origine"] = gdf[col_file].reset_index(drop=True).map(testo) if col_file else None
    tipo_proc = {}
    if procedimenti is not None and len(procedimenti):
        col = trova_colonna(procedimenti.columns, ["coord_conv", "tipo_coordinate", "coordConvReali"])
        if col:
            p = procedimenti.loc[procedimenti.id_procedi.isin(df.id_procedi), ["id_procedi", col]].copy()
            p["tipo"] = p[col].map(coord_conv)
            tipo_proc = p.dropna(subset=["id_procedi"]).groupby("id_procedi").tipo.agg(_valori_distinti).to_dict()
    result = {}
    for pid, group in df.dropna(subset=["id_procedi"]).groupby("id_procedi", sort=False):
        tipo = _valori_distinti(group.coord_conv)
        origine_tipo = "LAYER"
        if tipo == "NON_DISPONIBILE" and pid in tipo_proc:
            tipo, origine_tipo = tipo_proc[pid], "PROCEDIMENTO_ASSOCIATO"
        elif tipo == "NON_DISPONIBILE":
            origine_tipo = "NON_DISPONIBILE"
        result[pid] = {
            "crs_origine": _valori_distinti(group.crs_origine, normalizza_crs),
            "coord_conv": tipo,
            "tipo_coordinate": ";".join({"SI": "CONVENZIONALI", "NO": "REALI"}.get(x, x) for x in tipo.split(";")),
            "origine_tipo_coordinate": origine_tipo,
            "file_origine": ";".join(sorted(set(group.file_origine.dropna()))),
        }
    return result


def _aggiungi_metadati(row, nome, info):
    for field in ("crs_origine", "coord_conv", "tipo_coordinate", "origine_tipo_coordinate"):
        row[f"{field}_{nome}"] = info.get(field, "NON_DISPONIBILE") if info else "ASSENTE_NELLA_FONTE"


def _tipo_discordante(u, t):
    a, b = (x.get("coord_conv") if x else None for x in (u, t))
    return a != b if a in {"SI", "NO"} and b in {"SI", "NO"} else None


def indice_punti(gdf, descrizione="Preparazione punti"):
    result = {}
    metadata = _metadati_per_id(gdf)
    gruppi = gdf.dropna(subset=["id_procedi"]).groupby("id_procedi", sort=False)
    for pid, group in per_regione(
        gruppi,
        lambda item: regione_id(item[0]),
        descrizione,
        totale=gruppi.ngroups,
        unita="ID",
    ):
        geoms = [g for g in group.geometry if punto_valido(g)]
        unique = {g.wkb: g for g in geoms}
        result[pid] = {
            "geometry": next(iter(unique.values())) if len(unique) == 1 else None,
            "n_record": len(group),
            "n_validi": len(geoms),
            "n_geometrie_distinte": len(unique),
            **metadata[pid],
        }
    return result


def confronto_punti_frame(uff, trasmessi, tolleranza):
    uu, tt = (
        indice_punti(uff, "Punti MOSAICO"),
        indice_punti(trasmessi, "Punti trasmessi"),
    )
    rows = []
    ids = sorted(set(uu) | set(tt))
    for pid in per_regione(
        ids, regione_id, "Confronto punti", totale=len(ids), unita="ID"
    ):
        u, t = uu.get(pid), tt.get(pid)
        distance = None
        if t is None:
            state = "PRESENTE_SOLO_NELLO_SHAPEFILE_UFFICIALE"
        elif u is None:
            state = "PRESENTE_SOLO_NEI_FILE_TRASMESSI"
        elif u["n_geometrie_distinte"] > 1 or t["n_geometrie_distinte"] > 1:
            state = "PRESENTE_IN_ENTRAMBI_AMBIGUO_DUPLICATI"
        elif u["n_record"] != u["n_validi"] or t["n_record"] != t["n_validi"]:
            state = "PRESENTE_IN_ENTRAMBI_COORDINATE_NON_VALUTABILI"
        else:
            distance = float(u["geometry"].distance(t["geometry"]))
            state = (
                "PRESENTE_IN_ENTRAMBI_COORDINATE_OK"
                if distance <= tolleranza
                else "PRESENTE_IN_ENTRAMBI_COORDINATE_DIVERSE"
            )
        row = {
            "cod_reg": regione_id(pid) or "NA",
            "id_procedi": pid,
            "esito_confronto": state,
            "distanza_m": distance,
            "crs_analisi": uff.crs.to_string() if uff.crs is not None else None,
            "tipo_coordinate_discordante": _tipo_discordante(u, t),
        }
        for name, info in (("mosaico", u), ("trasmessi", t)):
            row[f"presente_{name}"] = info is not None
            for field in ("n_record", "n_validi", "n_geometrie_distinte"):
                row[f"{field}_{name}"] = info[field] if info else 0
            _aggiungi_metadati(row, name, info)
            row[f"file_origine_{name}"] = info.get("file_origine") if info else None
            geom = info["geometry"] if info else None
            row[f"x_{name}"] = geom.x if geom is not None else None
            row[f"y_{name}"] = geom.y if geom is not None else None
        rows.append(row)
    return (
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(columns=["cod_reg", "id_procedi", "esito_confronto"])
    )


def metriche_poligoni(u, t):
    inter, unione = u.intersection(t), u.union(t)
    diff = t.area - u.area
    diff_simm = u.symmetric_difference(t).area
    return {
        "area_ufficiale_mq": u.area,
        "area_trasmessa_mq": t.area,
        "area_intersezione_mq": inter.area,
        "area_unione_mq": unione.area,
        "area_diff_simm_mq": diff_simm,
        "diff_area_assoluta_mq": abs(diff),
        "diff_area_con_segno_mq": diff,
        "diff_area_percentuale_su_ufficiale": diff / u.area * 100 if u.area else None,
        "diff_area_assoluta_percentuale_su_ufficiale": abs(diff) / u.area * 100 if u.area else None,
        "diff_simm_percentuale_su_unione": diff_simm / unione.area * 100 if unione.area else None,
        "area_solo_trasmessa_mq": t.difference(u).area,
        "area_solo_ufficiale_mq": u.difference(t).area,
        "overlap_percentuale_su_ufficiale": inter.area / u.area * 100
        if u.area
        else None,
        "iou": inter.area / unione.area if unione.area else None,
        "distanza_centroidi_m": u.centroid.distance(t.centroid),
        "hausdorff_m": u.hausdorff_distance(t),
    }


def confronto_poligoni_frame(uff, trasmessi, cfg, procedimenti_mosaico=None, procedimenti_trasmessi=None):
    uu, tt = (
        aggrega_poligoni(uff, "id_procedi", "Perimetrazioni MOSAICO"),
        aggrega_poligoni(trasmessi, "id_procedi", "Perimetrazioni trasmesse"),
    )
    metadata_u = _metadati_per_id(uff, procedimenti_mosaico)
    metadata_t = _metadati_per_id(trasmessi, procedimenti_trasmessi)
    rows = []
    ids = sorted(set(uu) | set(tt))
    for pid in per_regione(
        ids, regione_id, "Confronto perimetrazioni", totale=len(ids), unita="ID"
    ):
        u, t = uu.get(pid), tt.get(pid)
        metrics = {}
        if t is None:
            state = "PRESENTE_SOLO_NELLO_SHAPEFILE_UFFICIALE"
        elif u is None:
            state = "PRESENTE_SOLO_NEI_FILE_TRASMESSI"
        elif any(
            x["geometry"] is None or x["n_utilizzabili"] != x["n_record"]
            for x in (u, t)
        ):
            state = "PRESENTE_IN_ENTRAMBI_GEOMETRIA_NON_VALUTABILE"
        else:
            metrics = metriche_poligoni(u["geometry"], t["geometry"])
            ok = metrics["area_diff_simm_mq"] <= cfg.valori["tolleranza_area_mq"] or (
                metrics["iou"] >= cfg.valori["soglia_iou"]
                and metrics["hausdorff_m"] <= cfg.valori["tolleranza_hausdorff_m"]
            )
            state = (
                "PRESENTE_IN_ENTRAMBI_GEOMETRIA_OK"
                if ok
                else "PRESENTE_IN_ENTRAMBI_GEOMETRIA_DIVERSA"
            )
        row = {
            "cod_reg": regione_id(pid) or "NA",
            "id_procedi": pid,
            "esito_confronto": state,
            **metrics,
            "crs_analisi": cfg.crs,
            "tipo_coordinate_discordante": _tipo_discordante(metadata_u.get(pid), metadata_t.get(pid)),
        }
        for name, info in (("mosaico", u), ("trasmessi", t)):
            row[f"presente_{name}"] = info is not None
            for key in ("n_record", "n_utilizzabili", "n_riparate"):
                row[f"{key}_{name}"] = info[key] if info else 0
            _aggiungi_metadati(row, name, (metadata_u if name == "mosaico" else metadata_t).get(pid))
        rows.append(row)
    return (
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(columns=["cod_reg", "id_procedi", "esito_confronto"])
    )


METRICHE_AREE = {
    "area_ufficiale_mq": ("m²", "Area dell'unione delle parti caricate per ID"),
    "area_trasmessa_mq": ("m²", "Area dell'unione delle parti trasmesse per ID"),
    "diff_area_con_segno_mq": ("m²", "Area trasmessa meno area caricata; positiva se la trasmessa è maggiore"),
    "diff_area_assoluta_mq": ("m²", "Valore assoluto della differenza delle aree totali, non della forma"),
    "diff_area_percentuale_su_ufficiale": ("%", "100 × differenza con segno / area caricata"),
    "diff_area_assoluta_percentuale_su_ufficiale": ("%", "100 × differenza assoluta delle aree / area caricata"),
    "area_intersezione_mq": ("m²", "Area comune alle due geometrie dello stesso ID"),
    "area_unione_mq": ("m²", "Area coperta da almeno una delle due geometrie dello stesso ID"),
    "area_diff_simm_mq": ("m²", "Area presente in una sola delle due geometrie; rileva differenze di forma e posizione"),
    "diff_simm_percentuale_su_unione": ("%", "100 × differenza simmetrica / area unione; equivale a 100 × (1 − IoU)"),
    "area_solo_trasmessa_mq": ("m²", "Area trasmessa esterna alla geometria caricata"),
    "area_solo_ufficiale_mq": ("m²", "Area caricata non coperta dalla geometria trasmessa"),
    "overlap_percentuale_su_ufficiale": ("%", "100 × intersezione / area caricata"),
    "iou": ("0–1", "Intersezione / unione: 1 indica coincidenza delle aree, 0 nessuna sovrapposizione"),
    "distanza_centroidi_m": ("m", "Distanza fra i centroidi delle due geometrie"),
    "hausdorff_m": ("m", "Distanza di Hausdorff fra le due geometrie, calcolata da GEOS sui vertici"),
}


def riepiloghi_confronto(df, layer="punti"):
    """Una misura per ID. Non replica gli ID con più CRS/tipi e non sostituisce distanze mancanti con zero."""
    if layer not in {"punti", "poligoni"}:
        raise ValueError("layer deve essere punti oppure poligoni")
    base = df.copy()
    dettagli = ["cod_reg", "crs_origine_trasmessi", "tipo_coordinate_trasmessi"]
    for col in dettagli:
        if col not in base:
            base[col] = "NON_DISPONIBILE"
        base[col] = base[col].fillna("NON_DISPONIBILE").replace("", "NON_DISPONIBILE")
    base["crs_origine_trasmessi"] = base.crs_origine_trasmessi.map(normalizza_crs)
    for col in ("presente_mosaico", "presente_trasmessi", "tipo_coordinate_discordante"):
        if col not in base:
            base[col] = False
    for col in ("presente_mosaico", "presente_trasmessi"):
        base[col] = base[col].eq(True)
    metrica_base = "distanza_m" if layer == "punti" else "area_diff_simm_mq"
    metriche = ["distanza_m"] if layer == "punti" else list(METRICHE_AREE)
    for col in metriche:
        value = pd.to_numeric(base[col], errors="coerce") if col in base else pd.Series(np.nan, index=base.index)
        base[col] = value.where(np.isfinite(value))
    base["_entrambi"] = base.presente_mosaico & base.presente_trasmessi
    base["_calcolabile"] = base._entrambi & base[metrica_base].notna()
    base["_non_calcolabile"] = ~base._calcolabile
    base["_non_valutabili_entrambi"] = base._entrambi & ~base._calcolabile
    base["_solo_mosaico"] = base.presente_mosaico & ~base.presente_trasmessi
    base["_solo_trasmessi"] = base.presente_trasmessi & ~base.presente_mosaico
    base["_compatibili"] = base._calcolabile & base.esito_confronto.isin([
        "PRESENTE_IN_ENTRAMBI_COORDINATE_OK", "PRESENTE_IN_ENTRAMBI_GEOMETRIA_OK"])
    base["_diversi"] = base._calcolabile & base.esito_confronto.isin([
        "PRESENTE_IN_ENTRAMBI_COORDINATE_DIVERSE", "PRESENTE_IN_ENTRAMBI_GEOMETRIA_DIVERSA"])
    base["_tipo_discordante"] = base.tipo_coordinate_discordante.eq(True)
    # Anche un numero finito fuori da un confronto valido resta escluso dalle statistiche.
    base.loc[~base._calcolabile, metriche] = np.nan

    def copertura(keys):
        out = base.groupby(keys, dropna=False, sort=True).agg(
            n_procedimenti=("id_procedi", "size"),
            n_presenti_entrambi=("_entrambi", "sum"),
            n_confrontabili=("_calcolabile", "sum"),
            n_non_confrontabili=("_non_calcolabile", "sum"),
            n_non_valutabili_entrambi=("_non_valutabili_entrambi", "sum"),
            n_solo_mosaico=("_solo_mosaico", "sum"),
            n_solo_trasmessi=("_solo_trasmessi", "sum"),
            n_compatibili=("_compatibili", "sum"),
            n_diversi=("_diversi", "sum"),
            n_tipo_coordinate_discordante=("_tipo_discordante", "sum"),
        ).reset_index()
        if layer == "poligoni":
            somme = base.groupby(keys, dropna=False, sort=True)[[
                "area_ufficiale_mq", "area_trasmessa_mq", "area_intersezione_mq",
                "area_unione_mq", "area_diff_simm_mq"]].sum(min_count=1).add_prefix("somma_per_id_").reset_index()
            den = somme.somma_per_id_area_unione_mq.where(somme.somma_per_id_area_unione_mq.gt(0))
            somme["iou_ponderato_per_area"] = somme.somma_per_id_area_intersezione_mq / den
            out = out.merge(somme, on=keys, validate="one_to_one")
        return out

    result = {}
    for keys, suffisso in ((["cod_reg"], "regione"), (dettagli, "CRS_tipo")):
        counts = copertura(keys)
        if layer == "punti":
            stats = base.groupby(keys, dropna=False, sort=True).distanza_m.agg(
                distanza_min_m="min", distanza_mediana_m="median", distanza_media_m="mean", distanza_max_m="max").reset_index()
            tabella = counts.merge(stats, on=keys, validate="one_to_one")
            prime = keys+["n_procedimenti", "n_confrontabili", "n_non_confrontabili",
                          "distanza_min_m", "distanza_mediana_m", "distanza_media_m", "distanza_max_m"]
            result[f"distanze_{suffisso}"] = tabella[prime+[c for c in tabella if c not in prime]]
        else:
            result[f"copertura_{suffisso}"] = counts
            long = base.melt(id_vars=keys, value_vars=metriche, var_name="metrica", value_name="valore")
            stats = long.groupby(keys+["metrica"], dropna=False, sort=True).valore.agg(
                n_valori="count", minimo="min", mediana="median", media="mean", massimo="max").reset_index()
            stats["unita"] = stats.metrica.map(lambda c: METRICHE_AREE[c][0])
            stats = stats.merge(counts[keys+["n_procedimenti", "n_confrontabili", "n_non_confrontabili"]],
                                on=keys, validate="many_to_one")
            result[f"metriche_{suffisso}"] = stats[[*keys, "metrica", "unita", "n_procedimenti", "n_confrontabili",
                                                     "n_non_confrontabili", "n_valori", "minimo", "mediana", "media", "massimo"]]
    result["esiti_CRS_tipo"] = base.groupby(dettagli+["esito_confronto"], dropna=False).size().reset_index(name="n_procedimenti")
    descrizioni = {"distanza_m": ("m", "Distanza XY fra i punti dello stesso ID nel CRS metrico di analisi")} if layer == "punti" else METRICHE_AREE
    note = [
        ("Raggruppamento", "Regione, CRS di origine dei trasmessi e tipo coordinate dei trasmessi; il CRS metrico dei calcoli è nei parametri e nel dettaglio"),
        ("Denominatore", "Una riga per ID nel confronto; n_confrontabili conta solo ID presenti in entrambe le fonti e con geometrie interamente utilizzabili"),
        ("Valori mancanti", "Minimo, mediana, media e massimo escludono i valori mancanti/non finiti; in assenza di valori validi restano vuoti, non zero"),
        ("Media", "Ogni ID confrontabile ha lo stesso peso nella media della metrica"),
        ("Metadati multipli", "Più CRS o tipi per lo stesso ID sono elencati separati da ; in una propria classe; l'ID non è replicato in più gruppi"),
        ("Etichetta CRS", "Le definizioni riconosciute ed equivalenti a un EPSG sono normalizzate prima dei raggruppamenti; le altre descrizioni restano complete. Le geometrie e il CRS dei calcoli non cambiano"),
        ("Tipo coordinate", "CONVENZIONALI=coord_conv SI; REALI=NO; NON_DISPONIBILE distinto da ASSENTE_NELLA_FONTE"),
        ("Tipo discordante", "Segnalato solo se entrambe le fonti dichiarano un solo tipo noto e differente; un tipo assente o multiplo non viene indovinato"),
    ]
    if layer == "poligoni":
        note += [
            ("Geometria confrontata", "Unione delle parti dello stesso ID in ciascuna fonte, riparata solo nella copia di analisi quando necessario"),
            ("Tipo coordinate dei poligoni", "Se assente nel layer poligonale viene ricavato dai procedimenti associati della stessa fonte; origine_tipo_coordinate documenta la provenienza"),
            ("Somme per ID", "Le somme delle aree riguardano le unioni per singolo ID: non sono una dissolvenza territoriale; sovrapposizioni tra ID diversi possono essere contate più volte"),
            ("IoU ponderato", "Somma delle intersezioni per ID / somma delle unioni per ID; distinto dalla media semplice degli IoU"),
        ]
    result["descrizione_metriche"] = pd.DataFrame([
        {"campo": c, "unita": u, "descrizione": d} for c, (u, d) in descrizioni.items()
    ] + [{"campo": c, "unita": "", "descrizione": d} for c, d in note])
    return result


def salva_confronto(cfg, df, layer, invalidi):
    df = df.copy()
    for col in ("crs_origine_mosaico", "crs_origine_trasmessi"):
        if col in df:
            df[col] = df[col].map(normalizza_crs)
    key = "confronto_punti" if layer == "punti" else "confronto_poligoni"
    folder = cfg.path(key)
    params = {
        k: cfg.valori[k]
        for k in (
            "crs_metrico",
            "tolleranza_punti_m",
            "tolleranza_area_mq",
            "soglia_iou",
            "tolleranza_hausdorff_m",
        )
    }
    summary = (
        df.groupby(["cod_reg", "esito_confronto"], dropna=False)
        .size()
        .reset_index(name="n_procedimenti")
    )
    extra = riepiloghi_confronto(df, layer)
    gruppi = df.groupby("cod_reg", dropna=False)
    for reg, group in per_regione(
        gruppi,
        lambda item: item[0],
        f"Esportazione confronto {layer}",
        totale=gruppi.ngroups,
        unita="regione",
    ):
        scrivi_excel(
            folder / f"{reg}_confronto_{layer}_trasmessi_vs_shapefile.xlsx",
            {
                "confronto": group,
                "riepilogo": summary[summary.cod_reg.eq(reg)],
                **{nome: tab.loc[tab.cod_reg.eq(reg)] if "cod_reg" in tab else tab for nome, tab in extra.items()},
                "parametri": righe_meta(params),
            },
        )
    sheets = {
        "riepilogo": summary,
        "confronto_completo": df,
        "record_senza_id": invalidi,
        "parametri": righe_meta(params),
        **extra,
    }
    if layer == "punti" and "crs_origine_trasmessi" in df:
        sheets["CRS"] = (
            df.groupby(
                ["cod_reg", "crs_origine_trasmessi", "esito_confronto"], dropna=False
            )
            .size()
            .reset_index(name="n_procedimenti")
        )
    file = (
        "riepilogo_esito_confronti.xlsx"
        if layer == "punti"
        else "riepilogo_esito_confronti_perimetrazioni.xlsx"
    )
    scrivi_excel(folder / file, sheets)
    salva_riepilogo_match(cfg, df, layer, invalidi)
    messaggio(f"Confronto {layer} completato: {len(df)} ID. Output: {folder}")
    return summary


def esegui_confronto_geometrie(cfg, layer="punti", usa_preparati=True):
    if layer not in {"punti", "poligoni"}:
        raise ValueError("layer deve essere punti oppure poligoni")
    messaggio(f"Avvio confronto geometrie: {layer}.")
    proc, perim = trasmessi_confronto(cfg, usa_preparati)
    t = proc if layer == "punti" else perim
    u = mosaico_confronto(cfg, "procedimenti" if layer == "punti" else "perimetrazioni")
    requested = cfg.regioni()
    if requested:
        t, u = t[t.cod_reg.isin(requested)].copy(), u[u.cod_reg.isin(requested)].copy()
    # Con preparati parziali limita il confronto alle regioni effettivamente richieste in preparazione.
    if usa_preparati:
        prep = leggi_preparazione(cfg, obbligatoria=True)
        selected = prep.get("regioni_richieste")
        if selected and not requested:
            t, u = (
                t[t.cod_reg.isin(selected)].copy(),
                u[u.cod_reg.isin(selected)].copy(),
            )
    if layer == "punti":
        df = confronto_punti_frame(u, t, cfg.valori["tolleranza_punti_m"])
    else:
        # Il tipo convenzionale/reale appartiene al punto, spesso non al poligono.
        # Legge solo gli attributi necessari, senza caricare o riproiettare altri punti.
        import pyogrio
        path_proc = cfg.path("procedimenti_mosaico")
        proc_mosaico = None
        if path_proc.is_file():
            fields = pyogrio.read_info(path_proc)["fields"]
            id_col = trova_colonna(fields, ["id_procedi", "id_procedimento"])
            tipo_col = trova_colonna(fields, ["coord_conv", "tipo_coordinate", "coordConvReali"])
            if id_col and tipo_col:
                messaggio("Lettura attributi dei procedimenti caricati per il tipo coordinate delle perimetrazioni...")
                proc_mosaico = pyogrio.read_dataframe(path_proc, columns=[id_col, tipo_col], read_geometry=False)
                proc_mosaico = proc_mosaico.rename(columns={id_col: "id_procedi", tipo_col: "coord_conv"})
                proc_mosaico["id_procedi"] = proc_mosaico.id_procedi.map(id_completo)
                proc_mosaico = proc_mosaico.loc[proc_mosaico.id_procedi.isin(u.id_procedi)]
        if proc_mosaico is None:
            messaggio("Tipo coordinate dei poligoni caricati: gli eventuali valori assenti nel layer restano NON_DISPONIBILE.")
        df = confronto_poligoni_frame(u, t, cfg, proc_mosaico, proc)
    invalid = pd.concat(
        [
            pd.DataFrame(x.loc[x.id_procedi.isna()].drop(columns="geometry")).assign(
                fonte=f
            )
            for x, f in ((u, "mosaico"), (t, "trasmessi"))
        ],
        ignore_index=True,
    )
    summary = salva_confronto(cfg, df, layer, invalid)
    return df, summary


def aggrega_esiti(df, descrizione="Aggregazione esiti"):
    rows = []
    gruppi = df.dropna(subset=["id_procedi"]).groupby(
        ["cod_reg", "id_procedi"], dropna=False
    )
    for (reg, pid), group in per_regione(
        gruppi, lambda item: item[0][0], descrizione, totale=gruppi.ngroups, unita="ID"
    ):
        # Confronta l'insieme degli esiti dei record, non la stringa concatenata.
        states = sorted(set(group.tipo_errore.map(esito_normalizzato)))
        rows.append(
            {
                "cod_reg": reg,
                "id_procedi": pid,
                "n_record": len(group),
                "esiti": " | ".join(states),
                "esiti_discordanti": len(states) > 1,
                "ok_tutti_record": all(x == "OK" for x in states),
                "errori_elementari": ";".join(
                    sorted({e for x in states for e in split_errori(x)})
                ),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "cod_reg",
            "id_procedi",
            "n_record",
            "esiti",
            "esiti_discordanti",
            "ok_tutti_record",
            "errori_elementari",
        ],
    )


def confronto_esiti_frame(trasmessi, mosaico):
    t, u = (
        aggrega_esiti(trasmessi, "Esiti trasmessi"),
        aggrega_esiti(mosaico, "Esiti MOSAICO"),
    )
    messaggio(
        "Confronto della presenza, degli esiti e delle transizioni tra le fonti..."
    )
    df = t.merge(
        u,
        how="outer",
        on=["cod_reg", "id_procedi"],
        suffixes=("_trasmessi", "_mosaico"),
        indicator=True,
        validate="one_to_one",
    )
    df["stato_presenza"] = (
        df["_merge"]
        .map(
            {
                "left_only": "SOLO_TRASMESSI",
                "right_only": "SOLO_MOSAICO",
                "both": "ENTRAMBI",
            }
        )
        .astype(str)
    )
    df["esito_confronto"] = [
        "NON_CONFRONTABILE_ASSENTE_IN_UNA_FONTE"
        if m != "both"
        else ("UGUALE" if a == b else "DIVERSO")
        for m, a, b in zip(df["_merge"], df.esiti_trasmessi, df.esiti_mosaico)
    ]
    df["differenze_errori_elementari"] = [
        ";".join(sorted(split_errori(a) ^ split_errori(b))) if m == "both" else None
        for m, a, b in zip(
            df["_merge"], df.errori_elementari_trasmessi, df.errori_elementari_mosaico
        )
    ]

    def transition(row):
        if row["_merge"] != "both":
            return row["stato_presenza"]
        return (
            ("OK" if row["ok_tutti_record_trasmessi"] else "PROBLEMA")
            + " -> "
            + ("OK" if row["ok_tutti_record_mosaico"] else "PROBLEMA")
        )

    df["transizione_trasmessi_mosaico"] = df.apply(transition, axis=1)
    return df.drop(columns="_merge")


def esegui_confronto_esiti(cfg):
    messaggio("Avvio confronto degli esiti delle verifiche.")
    t, mt = leggi_controlli(cfg.path("output_trasmessi"))
    u, mu = leggi_controlli(cfg.path("output_mosaico"))
    richiedi_verifica_aggiornata(cfg, "trasmessi", mt)
    richiedi_verifica_aggiornata(cfg, "mosaico", mu)
    for key in (
        "schema_version",
        "crs",
        "soglia_vicino_m",
        "soglia_centroide_m",
        "usa_comuni_secondari",
        "ambito_ricerca_spaziale",
    ):
        if key == "soglia_centroide_m" and key not in mt and key not in mu:
            continue  # Campo introdotto dopo i primi manifest.
        if key not in mt or key not in mu:
            raise ValueError(
                "Metadati di verifica assenti: rigenerare gli output con questa versione prima del confronto."
            )
        if mt[key] != mu[key]:
            raise ValueError(
                f"Configurazioni di verifica diverse per {key}: {mt[key]} / {mu[key]}. Rigenerare gli output con la stessa configurazione."
            )
    if set(t.cod_reg) != set(u.cod_reg):
        # La differenza di copertura è riportata, non cancellata con un'intersezione.
        messaggio("Le fonti coprono regioni differenti: consultare copertura_regioni.")
    df = confronto_esiti_frame(t, u)
    summary = (
        df.groupby(["cod_reg", "stato_presenza", "esito_confronto"], dropna=False)
        .size()
        .reset_index(name="n_procedimenti")
    )
    coverage = (
        pd.concat(
            [
                x.groupby("cod_reg").size().rename(f).to_frame()
                for x, f in ((t, "n_record_trasmessi"), (u, "n_record_mosaico"))
            ],
            axis=1,
        )
        .fillna(0)
        .reset_index()
    )
    missing = pd.concat(
        [
            x[x.id_procedi.isna()].assign(fonte=f)
            for x, f in ((t, "trasmessi"), (u, "mosaico"))
        ],
        ignore_index=True,
    )
    transitions = (
        df.groupby(["cod_reg", "transizione_trasmessi_mosaico"])
        .size()
        .reset_index(name="n_procedimenti")
    )
    scrivi_excel(
        cfg.path("confronto_esiti"),
        {
            "confronto": df,
            "riepilogo": summary,
            "transizioni": transitions,
            "copertura_regioni": coverage,
            "record_senza_id": missing,
            "metadati_trasmessi": righe_meta(mt),
            "metadati_mosaico": righe_meta(mu),
        },
    )
    messaggio(
        f"Confronto esiti completato: {len(df)} ID. Output: {cfg.path('confronto_esiti')}"
    )
    return df, summary
