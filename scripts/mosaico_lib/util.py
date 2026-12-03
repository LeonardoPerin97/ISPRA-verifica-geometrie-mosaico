"""Normalizzazioni, geometrie ed esportazioni comuni alla pipeline."""

from __future__ import annotations

from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata

import geopandas as gpd
import pandas as pd
from shapely import make_valid, union_all

from .avanzamento import barra, dettaglio, messaggio
from .crs import normalizza_crs

OK = {"OK", "OK_COMUNE_SECONDARIO"}
ERRORI_COMUNE = {
    "COMUNE_NON_DICHIARATO",
    "COMUNE_NON_TROVATO",
    "COMUNE_GEOMETRIA_NON_VALIDA",
    "COMUNE_GEOMETRIA_INCOMPLETA",
    "PUNTO_FUORI_COMUNE_VICINO",
    "PUNTO_FUORI_COMUNE_LONTANO",
    "PUNTO_FUORI_COMUNE_DICHIARATO",
}


def testo(value):
    if value is None or pd.isna(value):
        return None
    value = str(value).strip()
    if value.lower() in {"", "nan", "none", "null", "<na>", "nat"}:
        return None
    return value


def codice(value, lunghezza=None):
    value = testo(value)
    if value is None:
        return None
    # Excel/DBF possono restituire codici interi come 58091.0.
    if re.fullmatch(r"\d+\.0+", value):
        value = value.split(".")[0]
    return value.zfill(lunghezza) if lunghezza and value.isdigit() else value


def id_completo(value, regione=None):
    value = codice(value)
    if value is None:
        return None
    if re.fullmatch(r"\d{2}_.+", value):
        return value
    return f"{regione}_{value}" if regione else value


def regione_id(value):
    value = testo(value)
    return value[:2] if value and re.fullmatch(r"\d{2}_.+", value) else None


def nome_normalizzato(value):
    s = (
        unicodedata.normalize("NFKD", str(value))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    return re.sub(r"[^a-z0-9]", "", s)


def trova_colonna(columns, aliases):
    normalized = {nome_normalizzato(c): c for c in columns}
    return next(
        (
            normalized[nome_normalizzato(a)]
            for a in aliases
            if nome_normalizzato(a) in normalized
        ),
        None,
    )


def coord_conv(value):
    value = nome_normalizzato(codice(value) or "")
    if "convenz" in value or value in {"si", "s", "yes", "y", "true", "1"}:
        return "SI"
    if "real" in value or value in {"no", "n", "false", "0"}:
        return "NO"
    return "NON_DISPONIBILE"


def numero(value):
    value = testo(value)
    if value is None:
        return None
    value = value.replace(" ", "").replace("\u00a0", "")
    if "," in value and "." in value:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    else:
        value = value.replace(",", ".")
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except ValueError:
        return None


def punto_valido(g):
    return (
        g is not None
        and not g.is_empty
        and g.geom_type == "Point"
        and g.is_valid
        and math.isfinite(g.x)
        and math.isfinite(g.y)
    )


def poligono_analisi(g):
    """Ripara soltanto la copia di analisi e conserva solo le componenti areali."""
    if g is None or g.is_empty:
        return None, "ASSENTE"
    repaired = not g.is_valid
    try:
        valid = make_valid(g) if repaired else g

        def parts(x):
            if x.geom_type == "Polygon":
                return [x]
            if x.geom_type in {"MultiPolygon", "GeometryCollection"}:
                return [p for child in x.geoms for p in parts(child)]
            return []

        areas = parts(valid)
        if not areas:
            return None, "NON_POLIGONALE"
        result = union_all(areas)
        if result.is_empty or not result.is_valid or result.area <= 0:
            return None, "NON_VALIDA"
        return (
            result,
            "RIPARATA"
            if repaired or valid.geom_type == "GeometryCollection"
            else "VALIDA",
        )
    except Exception as exc:
        return None, f"ERRORE_GEOMETRIA:{type(exc).__name__}"


def aggrega_poligoni(gdf, key, descrizione="Aggregazione poligoni"):
    """Una voce per ID; distingue assenza, invalidità e geometrie solo parziali."""
    result = {}
    gruppi = gdf.dropna(subset=[key]).groupby(key, sort=False)
    for value, group in barra(gruppi, descrizione, totale=gruppi.ngroups, unita="ID"):
        valid, states = zip(*(poligono_analisi(g) for g in group.geometry))
        usable = [g for g in valid if g is not None]
        result[value] = {
            "geometry": union_all(usable) if usable else None,
            "n_record": len(group),
            "n_utilizzabili": len(usable),
            "n_riparate": sum(
                x == "RIPARATA" or ("geom_stat" in group and str(s) == "RIPARATA")
                for x, s in zip(
                    states, group.get("geom_stat", pd.Series([None] * len(group)))
                )
            ),
            "stati": ";".join(sorted(set(states))),
        }
    return result


def split_errori(value):
    return frozenset(
        x.strip()
        for x in (testo(value) or "").split(";")
        if x.strip() and x.strip() not in OK
    )


def esito_normalizzato(value):
    if testo(value) is None:
        return "ESITO_NON_DISPONIBILE"
    errors = split_errori(value)
    return ";".join(sorted(errors)) if errors else "OK"


def errori_elementari(df, col="tipo_errore"):
    counts = Counter(e for value in df[col] for e in split_errori(value))
    return pd.DataFrame(sorted(counts.items()), columns=["Errore", "Conteggio"])


def tabella_excel(df):
    out = pd.DataFrame(df).copy()
    for col in out.columns:
        if isinstance(out[col].dtype, gpd.array.GeometryDtype):
            out[col] = out[col].map(lambda g: g.wkt if g is not None else None)
        elif out[col].dtype == object:
            out[col] = out[col].map(
                lambda x: (
                    ";".join(map(str, x)) if isinstance(x, (set, tuple, list)) else x
                )
            )
    return out


def scrivi_excel(path, sheets):
    """Scrive prima un file temporaneo; un errore non lascia un Excel a metà."""
    from openpyxl.styles import Font, PatternFill, Alignment

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".xlsx", prefix=".tmp_", dir=path.parent)
    os.close(fd)
    messaggio(f"Scrittura Excel: {path.name}")
    try:
        with pd.ExcelWriter(tmp, engine="openpyxl") as writer:
            avanzamento = barra(
                sheets.items(),
                f"Excel: {path.name}",
                totale=len(sheets),
                unita="foglio",
                lascia=False,
            )
            for name, df in avanzamento:
                dettaglio(avanzamento, f"Foglio: {name}")
                frame = tabella_excel(df)
                frame.to_excel(writer, sheet_name=name, index=False)
                ws = writer.sheets[name]
                ws.freeze_panes = "A2"
                ws.auto_filter.ref = ws.dimensions
                for cell in ws[1]:
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.fill = PatternFill("solid", fgColor="24536A")
                    cell.alignment = Alignment(vertical="center", wrap_text=True)
                for cells in ws.columns:
                    # Un campione basta a dimensionare la colonna senza una seconda scansione completa.
                    width = max(len(str(c.value or "")) for c in list(cells)[:101]) + 2
                    ws.column_dimensions[cells[0].column_letter].width = min(
                        max(width, 12), 48
                    )
                for row in ws.iter_rows(min_row=2):
                    for cell in row:
                        if isinstance(cell.value, str):
                            cell.data_type = "s"  # gli identificativi restano testo, anche se iniziano con '='.
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def scrivi_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def leggi_layer(path, cfg, nome_layer, fonte=None):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{nome_layer}: file non trovato: {path}")
    messaggio(f"Lettura {nome_layer}: {path.name}...")
    gdf = gpd.read_file(path)
    gdf.columns = [str(c).strip() for c in gdf.columns]
    if gdf.crs is None:
        overrides = cfg.valori.get("crs_mancante_per_layer", {})
        key = f"{nome_layer}_{fonte}" if fonte else nome_layer
        crs = overrides.get(key, overrides.get(nome_layer))
        if not crs:
            raise ValueError(
                f"CRS assente in {path}. Specificarlo in crs_mancante_per_layer[{key!r}]."
            )
        gdf = gdf.set_crs(crs)
    messaggio(f"{nome_layer}: {len(gdf)} record. Uniformazione del CRS a {cfg.crs}...")
    result = gdf.to_crs(cfg.crs)
    # Il CRS dello shapefile prima della riproiezione non va confuso con cfg.crs.
    result.attrs["crs_origine_layer"] = normalizza_crs(gdf.crs)
    result.attrs["crs_origine_layer_wkt"] = gdf.crs.to_wkt()
    messaggio(f"{nome_layer}: lettura completata.")
    return result


def richiedi_colonne(df, columns, contesto):
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"{contesto}: colonne mancanti: {sorted(missing)}")


def righe_meta(meta):
    return pd.DataFrame(
        [
            (k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
            for k, v in meta.items()
        ],
        columns=["Parametro", "Valore"],
    )
