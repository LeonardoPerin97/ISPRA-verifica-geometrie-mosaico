"""Lettura unica di Excel/XML/SHP e ZIP, usata da preparazione e confronti.

I record con ID, coordinate o CRS problematici vengono conservati e segnalati.
Le copie geometriche identiche nella stessa regione sono riunite con tracciabilità.
Le diverse trasmissioni con dati discordanti restano distinte.
"""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import tempfile
import zipfile

from defusedxml import ElementTree as ET
import geopandas as gpd
import pandas as pd
from pyproj import CRS, Transformer
from shapely.geometry import Point, MultiPolygon

from .avanzamento import barra, dettaglio, messaggio, per_regione
from .config import REGIONI
from .crs import interpreta_crs, normalizza_crs
from .provenienza import impronta_preparati, provenienza_preparazione
from .util import (
    codice,
    coord_conv,
    id_completo,
    nome_normalizzato,
    numero,
    regione_id,
    scrivi_excel,
    scrivi_json,
    testo,
    trova_colonna,
)

ALIASES = {
    "id_procedi": [
        "id_procedi",
        "id_procedimento",
        "codice_regionale",
        "codiceRegionale",
        "codice_procedimento",
        "codiceProcedimento",
        "Codice del procedimento",
        "cod_reg",
        "codice",
    ],
    "comune_ist": [
        "comune_ist",
        "codiceComunePrincipale",
        "codice_comune",
        "codice_istat_comune",
        "comuneIstat",
        "istat_comune",
        "istatComune",
        "comune",
        "istat",
    ],
    "comune_i_1": [
        "comune_i_1",
        "comune_i1",
        "codicePrimoComuneSecondario",
        "comune_secondario_1",
        "codice_comune_secondario_1",
        "istat_comune_secondario_1",
    ],
    "comune_i_2": [
        "comune_i_2",
        "comune_i2",
        "codiceSecondoComuneSecondario",
        "comune_secondario_2",
        "codice_comune_secondario_2",
        "istat_comune_secondario_2",
    ],
    "coord_conv": [
        "coord_conv",
        "tipo_coordinate",
        "tipoCoordinate",
        "coordConvReali",
        "coordinate_reali_convenzionali",
        "coordinateRealiConvenzionali",
    ],
    "x_originale": [
        "x",
        "coord_x",
        "coordinata_x",
        "coordinataX",
        "longitudine",
        "longitude",
        "lon",
    ],
    "y_originale": [
        "y",
        "coord_y",
        "coordinata_y",
        "coordinataY",
        "latitudine",
        "latitude",
        "lat",
    ],
    "sistema_riferimento": [
        "sistema_riferimento",
        "sistemaRiferimento",
        "Sistema di riferimento",
        "sistemaCoordinate",
        "sistema_coordinate",
        "crs",
        "epsg",
        "srs",
        "srid",
    ],
}
BASE_COLUMNS = [
    "record_id",
    "cod_reg",
    "id_procedi",
    "comune_ist",
    "comune_i_1",
    "comune_i_2",
    "coord_conv",
    "geom_stat",
    "file_origine",
    "file_interno_zip",
    "riga_origine",
    "sistema_riferimento",
    "crs_interpretato",
    "crs_usato",
    "x_originale",
    "y_originale",
    "x",
    "y",
    "geometry",
]


@lru_cache(maxsize=64)
def transformer(source, target):
    return Transformer.from_crs(source, target, always_xy=True)


def trasforma_punto(x, y, source, target):
    x, y = numero(x), numero(y)
    if x is None or y is None:
        return None, "COORDINATE_MANCANTI_O_NON_NUMERICHE"
    if source is None:
        return None, "CRS_ASSENTE_O_NON_RICONOSCIUTO"
    try:
        if CRS(source).is_geographic and not (-180 <= x <= 180 and -90 <= y <= 90):
            return None, "COORDINATE_GEOGRAFICHE_NON_VALIDE"
        xx, yy = transformer(source, target).transform(x, y, errcheck=True)
        if not math.isfinite(xx) or not math.isfinite(yy):
            return None, "TRASFORMAZIONE_NON_FINITA"
        return Point(xx, yy), "OK"
    except Exception:
        return None, "TRASFORMAZIONE_FALLITA"


def trova_cartella_regione(cfg, code):
    base = cfg.path("dati_trasmessi")
    explicit = cfg.valori.get("cartelle_regioni", {}).get(code)
    if explicit:
        p = Path(explicit).expanduser()
        p = p if p.is_absolute() else base / p
        if not p.is_dir():
            raise FileNotFoundError(p)
        return p
    if not base.is_dir():
        raise FileNotFoundError(base)
    name = nome_normalizzato(REGIONI[code])
    matches = [
        p
        for p in sorted(base.iterdir())
        if p.is_dir()
        and (
            re.match(rf"^0?{int(code)}(?:\D|$)", p.name)
            or nome_normalizzato(p.name) == name
        )
    ]
    if len(matches) > 1:
        raise ValueError(
            f"Più cartelle per la regione {code}: {[p.name for p in matches]}. Specificare cartelle_regioni nel config."
        )
    return matches[0] if matches else None


def estrai_zip_sicuro(path, destination):
    # Normalizza anche la radice prima del confronto: su Windows il percorso
    # temporaneo può contenere alias brevi (8.3) o junction risolti da resolve().
    destination = Path(destination).expanduser().resolve()
    with zipfile.ZipFile(path) as archive:
        elementi = archive.infolist()
        for info in barra(
            elementi,
            f"Estrazione ZIP: {Path(path).name}",
            totale=len(elementi),
            unita="elemento",
            lascia=False,
        ):
            name = info.filename.replace("\\", "/")
            member = PurePosixPath(name)
            windows_member = PureWindowsPath(name)
            if member.is_absolute() or windows_member.drive or windows_member.root:
                raise ValueError(f"Percorso non ammesso nello ZIP: {name}")
            target = destination.joinpath(*member.parts).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"Percorso non ammesso nello ZIP: {name}")
            if target == destination or info.is_dir() or name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)


@contextmanager
def file_disponibili(folder):
    """Estrazione temporanea, mai dentro dati_originali; supporta ZIP annidati."""
    with tempfile.TemporaryDirectory(prefix="mosaico_zip_") as temp:
        files = []

        def visit(base, original=None, chain="", depth=0):
            if depth > 5:
                raise ValueError("ZIP annidati oltre cinque livelli")
            for path in sorted(base.rglob("*")):
                if (
                    not path.is_file()
                    or path.name.startswith(("~$", "._"))
                    or "__MACOSX" in path.parts
                ):
                    continue
                internal = (
                    f"{chain}{path.relative_to(base).as_posix()}" if original else ""
                )
                if path.suffix.lower() == ".zip":
                    dest = Path(temp) / str(len(list(Path(temp).iterdir())))
                    dest.mkdir()
                    estrai_zip_sicuro(path, dest)
                    visit(
                        dest,
                        original or path,
                        f"{internal}!/" if original else "",
                        depth + 1,
                    )
                elif path.suffix.lower() in {
                    ".xlsx",
                    ".xls",
                    ".xml",
                    ".shp",
                    ".gpkg",
                    ".geojson",
                }:
                    files.append((path, str(original or path), internal))

        visit(Path(folder))
        yield files


def _descrizione_codice_template(value):
    normalizzato = nome_normalizzato(testo(value) or "")
    return (
        normalizzato.startswith(
            ("codiceassegnatodallaregione", "codiceunivocodelprocedimento")
        )
        and "procedimento" in normalizzato
        and ("anagrafe" in normalizzato or "bancadati" in normalizzato)
    )


def _istruzione_template(value):
    normalizzato = nome_normalizzato(testo(value) or "")
    return normalizzato.startswith(
        "inquestofogliovannoinseritiidatiprincipalideiprocedimenti"
    ) or normalizzato == "identificazionedelprocedimentoeluogo"


def _esempio_template(row):
    # LI666 da solo può essere un vero ID. Si riconosce soltanto l'intero
    # esempio del template, con tre comuni e due alternative di coordinate/CRS.
    return (
        nome_normalizzato(testo(row.get("id_procedi")) or "") == "li666"
        and codice(row.get("comune_ist"), 6) == "049009"
        and codice(row.get("comune_i_1"), 6) == "049008"
        and codice(row.get("comune_i_2"), 6) == "049017"
        and all(
            "oppure" in nome_normalizzato(testo(row.get(key)) or "")
            for key in ("x_originale", "y_originale")
        )
        and all(
            epsg in nome_normalizzato(testo(row.get("sistema_riferimento")) or "")
            for epsg in ("epsg4326", "epsg32632")
        )
    )


def _valore_precompilato_vuoto(value, ammetti_no=False):
    value = testo(value)
    if value is None:
        return True
    normalizzato = nome_normalizzato(value)
    if normalizzato in {"false", "nondisponibile"} or (
        ammetti_no and normalizzato == "no"
    ):
        return True
    return numero(value) == 0


def _pulisci_righe_excel(raw, result, path, posizione_tipo_coordinate=None):
    """Separa le istruzioni note e le righe vuote senza filtrare per coordinate/CRS."""
    motivi = pd.Series(None, index=result.index, dtype="object")
    descrizioni = result["id_procedi"].map(_descrizione_codice_template)
    motivi.loc[result["id_procedi"].map(_istruzione_template)] = (
        "ISTRUZIONI_O_TITOLO_TEMPLATE"
    )
    motivi.loc[descrizioni] = "DESCRIZIONE_CAMPO_CODICE_TEMPLATE"
    candidati_esempio = result["id_procedi"].map(
        lambda value: nome_normalizzato(testo(value) or "") == "li666"
    )
    for idx, row in result.loc[candidati_esempio].iterrows():
        if _esempio_template(row):
            motivi.at[idx] = "ESEMPIO_COMPILAZIONE_TEMPLATE"
    intestazioni_id = {
        nome_normalizzato(x)
        for x in ALIASES["id_procedi"]
        + [
            "C",
            "Codice regionale del procedimento",
            "Codice regionale procedimento",
            "Codice regionale del procedimento [C]",
            "Codice regionale [C]",
            "Codice del procedimento",
        ]
    }

    def codice_intestazione(value):
        return nome_normalizzato(testo(value) or "") in intestazioni_id

    if descrizioni.any():
        prima_posizione = next(i for i, flag in enumerate(descrizioni) if flag)
        precedenti = result.iloc[:prima_posizione]
        # Il blocco iniziale viene escluso solo se non contiene ID di dati.
        # Un ID reale prima di un testo descrittivo rimane sempre nei record.
        solo_intestazioni = all(
            testo(value) is None
            or codice_intestazione(value)
            or pd.notna(motivi.at[idx])
            for idx, value in precedenti["id_procedi"].items()
        )
        coordinate_prima = any(
            (numero(row.get("x_originale")) not in (None, 0))
            or (numero(row.get("y_originale")) not in (None, 0))
            for row in precedenti.to_dict("records")
        )
        if solo_intestazioni and not coordinate_prima:
            iniziali = precedenti.index[motivi.loc[precedenti.index].isna()]
            motivi.loc[iniziali] = "INTESTAZIONE_O_ISTRUZIONI_TEMPLATE"

    # Intestazioni ripetute: oltre al codice, richiede almeno due altri nomi di campo.
    # Il solo ID 'codice' non basta per eliminare una riga di dati.
    for idx in result.index[
        result["id_procedi"].map(codice_intestazione) & motivi.isna()
    ]:
        labels = sum(
            nome_normalizzato(testo(result.at[idx, key]) or "")
            in {nome_normalizzato(x) for x in aliases}
            for key, aliases in ALIASES.items()
            if key != "id_procedi"
        )
        if labels >= 2:
            motivi.at[idx] = "INTESTAZIONE_RIPETUTA_TEMPLATE"

    senza_id = result["id_procedi"].map(testo).isna() & motivi.isna()
    candidati = raw.loc[senza_id]
    for row in barra(
        candidati.itertuples(index=True, name=None),
        f"Righe vuote: {Path(path).name}",
        totale=len(candidati),
        lascia=False,
    ):
        if all(
            _valore_precompilato_vuoto(
                value, ammetti_no=pos == posizione_tipo_coordinate
            )
            for pos, value in enumerate(row[1:])
        ):
            motivi.at[row[0]] = "RIGA_VUOTA_O_SOLO_VALORI_PRECOMPILATI"

    scartate = result.loc[motivi.notna()].copy()
    scartate["motivo_esclusione"] = motivi.loc[motivi.notna()]
    pulite = result.loc[motivi.isna()].copy()
    pulite.attrs["righe_escluse"] = [
        {key: testo(value) for key, value in row.items()}
        for row in scartate.to_dict("records")
    ]
    pulite.attrs["n_righe_lette"] = len(result)
    pulite.attrs["n_righe_vuote"] = int(
        motivi.eq("RIGA_VUOTA_O_SOLO_VALORI_PRECOMPILATI").sum()
    )
    pulite.attrs["n_righe_template"] = len(scartate) - pulite.attrs["n_righe_vuote"]
    return pulite


def leggi_excel(path, cfg):
    opts = cfg.valori["excel"]
    with pd.ExcelFile(path) as book:
        sheet = next(
            (
                s
                for s in book.sheet_names
                if nome_normalizzato(s) == nome_normalizzato(opts["foglio"])
            ),
            None,
        )
        if sheet is None:
            return None, "FOGLIO_PROCEDIMENTO_ASSENTE"
        df = pd.read_excel(
            book, sheet_name=sheet, header=opts["riga_intestazione"], dtype=str
        )
    result = pd.DataFrame(index=df.index)
    used = {}
    posizione_tipo_coordinate = None
    for key, aliases in ALIASES.items():
        col = trova_colonna(df.columns, aliases)
        if col is not None:
            result[key] = df[col]
            used[key] = str(col)
            if key == "coord_conv":
                posizione_tipo_coordinate = df.columns.get_loc(col)
        elif opts.get("usa_posizioni_template") and opts["posizioni"].get(
            key, len(df.columns)
        ) < len(df.columns):
            pos = opts["posizioni"][key]
            result[key] = df.iloc[:, pos]
            used[key] = f"posizione {pos + 1}: {df.columns[pos]}"
            if key == "coord_conv":
                posizione_tipo_coordinate = pos
        else:
            result[key] = None
            used[key] = "ASSENTE"
    if used["id_procedi"] == "ASSENTE":
        raise ValueError("Non è stata individuata la colonna del codice procedimento")
    result["riga_origine"] = df.index + opts["riga_intestazione"] + 2
    result = _pulisci_righe_excel(df, result, path, posizione_tipo_coordinate)
    note = (
        f"Colonne: {used}. Righe lette: {result.attrs['n_righe_lette']}; "
        f"istruzioni/intestazioni escluse: {result.attrs['n_righe_template']}; "
        f"righe vuote/precompilate escluse: {result.attrs['n_righe_vuote']}; "
        f"record conservati: {len(result)}."
    )
    return result, note


def leggi_xml(path):
    root = ET.parse(path).getroot()
    rows = []
    for elem in root.iter():
        if nome_normalizzato(elem.tag.split("}")[-1]) not in {
            "procedimentoins",
            "procedimento",
        }:
            continue
        data = {
            child.tag.split("}")[-1]: child.text.strip()
            for child in elem.iter()
            if child.text and child.text.strip() and len(child) == 0
        }
        row = {}
        for key, aliases in ALIASES.items():
            col = trova_colonna(data, aliases)
            row[key] = data.get(col)
        row["riga_origine"] = len(rows) + 1  # numero del nodo, non riga fisica dell'XML
        rows.append(row)
    if not rows:
        return None, "NODI_PROCEDIMENTO_NON_TROVATI"
    return pd.DataFrame(rows), "ProcedimentoIns/Procedimento"


def standardizza_tabella(df, code, cfg, original, internal):
    result = []
    override = cfg.valori.get("crs_origine_per_regione", {}).get(code)
    for row in barra(
        df.to_dict("records"),
        f"Coordinate {code} - {REGIONI[code]}",
        totale=len(df),
        lascia=False,
    ):
        source = interpreta_crs(row.get("sistema_riferimento"))
        effective = source or interpreta_crs(override)
        geom, state = trasforma_punto(
            row.get("x_originale"), row.get("y_originale"), effective, cfg.crs
        )
        result.append(
            {
                **row,
                "id_procedi": id_completo(row.get("id_procedi"), code),
                "cod_reg": code,
                "coord_conv": coord_conv(row.get("coord_conv")),
                "comune_ist": codice(row.get("comune_ist"), 6),
                "comune_i_1": codice(row.get("comune_i_1"), 6),
                "comune_i_2": codice(row.get("comune_i_2"), 6),
                "crs_interpretato": source,
                "crs_usato": effective,
                "override_crs": source is None and effective is not None,
                "file_origine": original,
                "file_interno_zip": internal,
                "geom_stat": state,
                "geometry": geom,
                "x": geom.x if geom is not None else None,
                "y": geom.y if geom is not None else None,
            }
        )
    return result


def leggi_vettore(path, code, cfg, original, internal, layer=None):
    import pyogrio

    gdf = gpd.read_file(path, layer=layer)
    kinds = set(gdf.geometry.geom_type.dropna())
    if kinds & {"Point", "MultiPoint"} and kinds & {"Polygon", "MultiPolygon"}:
        raise ValueError(
            "Layer misto di punti e poligoni: separare i tipi in layer distinti prima della preparazione."
        )
    if not kinds:
        dichiarato = pyogrio.read_info(path, layer=layer).get("geometry_type") or ""
        tipo = dichiarato.lower()
        if "point" in tipo:
            kinds = {"Point"}
        elif "polygon" in tipo:
            kinds = {"Polygon"}
        else:
            return [], [], f"TIPO_GEOMETRIA_NON_DETERMINABILE ({dichiarato or 'non dichiarato'})"
    is_point = bool(kinds & {"Point", "MultiPoint"})
    aliases = (
        ALIASES["id_procedi"]
        if is_point
        else cfg.valori["campi_perimetrazioni_trasmesse"]
    )
    col_id = trova_colonna(gdf.columns, aliases)
    if col_id is None:
        return [], [], f"CAMPO_ID_ASSENTE ({list(gdf.columns)})"
    # Gli shapefile dei comuni non sono perimetrazioni anche se contengono COD_REG.
    if not is_point and nome_normalizzato(path.stem).startswith(("comuni", "comune")):
        return [], [], "LAYER_COMUNI_IGNORATO"
    source_originale = gdf.crs.to_string() if gdf.crs else None
    source = normalizza_crs(gdf.crs) if gdf.crs else None
    effective = source or interpreta_crs(
        cfg.valori.get("crs_origine_per_regione", {}).get(code)
    )
    transformed = None
    if effective is not None:
        try:
            transformed = gdf.set_crs(effective, allow_override=True).to_crs(cfg.crs)
        except Exception:
            # Si tenta per record solo se la trasformazione vettoriale fallisce.
            transformed = None
    points, polygons = [], []
    cols = {key: trova_colonna(gdf.columns, names) for key, names in ALIASES.items()}
    for idx, row in barra(
        gdf.iterrows(), f"Layer {code}: {path.name}", totale=len(gdf), lascia=False
    ):
        geom, state = row.geometry, "OK"
        if effective is None:
            geom, state = None, "CRS_ASSENTE_O_NON_RICONOSCIUTO"
        elif geom is None or geom.is_empty:
            geom, state = None, "GEOMETRIA_ASSENTE"
        else:
            try:
                geom = (
                    transformed.loc[idx].geometry
                    if transformed is not None
                    else gpd.GeoSeries([geom], crs=effective).to_crs(cfg.crs).iloc[0]
                )
                if not all(math.isfinite(x) for x in geom.bounds):
                    geom, state = None, "TRASFORMAZIONE_NON_FINITA"
            except Exception:
                geom, state = None, "TRASFORMAZIONE_FALLITA"
        record = {
            "id_procedi": id_completo(row[col_id], code),
            "cod_reg": code,
            "file_origine": original,
            "file_interno_zip": internal,
            "riga_origine": idx + 1,
            "layer_origine": layer,
            "sistema_riferimento": source_originale,
            "crs_interpretato": source,
            "crs_usato": effective,
            "geom_stat": state,
            "geometry": geom,
        }
        if is_point:
            for key in ("comune_ist", "comune_i_1", "comune_i_2"):
                record[key] = codice(row[cols[key]], 6) if cols[key] else None
            record["coord_conv"] = (
                coord_conv(row[cols["coord_conv"]])
                if cols["coord_conv"]
                else "NON_DISPONIBILE"
            )
            record["x_originale"] = (
                row.geometry.x
                if row.geometry is not None
                and row.geometry.geom_type == "Point"
                and not row.geometry.is_empty
                else None
            )
            record["y_originale"] = (
                row.geometry.y
                if row.geometry is not None
                and row.geometry.geom_type == "Point"
                and not row.geometry.is_empty
                else None
            )
            record["x"] = (
                geom.x
                if geom is not None and geom.geom_type == "Point" and not geom.is_empty
                else None
            )
            record["y"] = (
                geom.y
                if geom is not None and geom.geom_type == "Point" and not geom.is_empty
                else None
            )
            points.append(record)
        elif not kinds or kinds & {"Polygon", "MultiPolygon", "GeometryCollection"}:
            polygons.append(record)
    return (
        points,
        polygons,
        f"CRS dichiarato: {source}; CRS usato: {effective}; layer: {layer}",
    )


def _duplicati_regionali(frame):
    return frame.id_procedi.notna() & frame.duplicated(
        subset=["cod_reg", "id_procedi"], keep=False
    )


def _deduplica_geometrie_identiche(frame, layer):
    """Conserva una sola copia con stessa regione, ID, geometria e attributi."""
    if layer not in {"procedimenti", "perimetrazioni"}:
        raise ValueError(f"Layer non riconosciuto: {layer}")
    fields = [
        "cod_reg",
        "id_procedi",
        "comune_ist",
        "comune_i_1",
        "comune_i_2",
        "coord_conv",
        "geometry",
    ]
    candidates = frame.loc[
        frame.geom_stat.eq("OK") & frame.id_procedi.notna(), fields
    ]
    expected = {"Point"} if layer == "procedimenti" else {
        "Polygon", "MultiPolygon", "GeometryCollection"
    }
    seen, excluded, kept_indices = {}, [], []
    for idx, region, pid, comune, comune1, comune2, tipo, geom in barra(
        candidates.itertuples(index=True, name=None),
        f"Copie identiche: {layer}",
        totale=len(candidates),
        lascia=False,
    ):
        if geom is None or geom.is_empty or geom.geom_type not in expected:
            continue
        key = (
            testo(region),
            testo(pid),
            geom.wkb,
            codice(comune, 6),
            codice(comune1, 6),
            codice(comune2, 6),
            testo(tipo),
        )
        if key in seen:
            excluded.append(idx)
            kept_indices.append(seen[key])
        else:
            seen[key] = idx
    copies = pd.DataFrame(frame.loc[excluded].drop(columns="geometry")).copy()
    copies["geometry_wkt"] = [frame.at[idx, "geometry"].wkt for idx in excluded]
    copies["motivo_esclusione"] = "COPIA_IDENTICA_DELLO_STESSO_PROCEDIMENTO"
    copies["layer"] = layer
    for source, destination in (
        ("record_id", "record_id_conservato"),
        ("file_origine", "file_conservato"),
        ("file_interno_zip", "file_interno_zip_conservato"),
        ("riga_origine", "riga_conservata"),
    ):
        copies[destination] = [frame.at[idx, source] for idx in kept_indices]
    return frame.drop(index=excluded).copy(), copies.reset_index(drop=True)


def _deduplica_punti_identici(frame):
    return _deduplica_geometrie_identiche(frame, "procedimenti")


def leggi_trasmessi(cfg, regioni=None):
    points, polygons, audit = [], [], []
    righe_escluse = []
    regioni_da_leggere = cfg.regioni(regioni) or list(REGIONI)
    ciclo_regioni = barra(
        regioni_da_leggere,
        "Preparazione: Regioni",
        totale=len(regioni_da_leggere),
        unita="regione",
    )
    for posizione, code in enumerate(ciclo_regioni, start=1):
        etichetta = (
            f"[{posizione}/{len(regioni_da_leggere)}] Regione {code} - {REGIONI[code]}"
        )
        dettaglio(ciclo_regioni, f"{code} - {REGIONI[code]}")
        messaggio(f"{etichetta}: INIZIO")
        punti_prima, poligoni_prima, audit_prima = (
            len(points),
            len(polygons),
            len(audit),
        )
        folder = trova_cartella_regione(cfg, code)
        if folder is None:
            audit.append(
                {
                    "cod_reg": code,
                    "stato": "CARTELLA_ASSENTE",
                    "file": None,
                    "n_punti": 0,
                    "n_poligoni": 0,
                    "n_righe_template_escluse": 0,
                    "n_righe_vuote_escluse": 0,
                    "nota": "Nessuna cartella regionale individuata",
                }
            )
            messaggio(f"{etichetta}: cartella assente, Regione saltata.")
            continue
        messaggio("  Ricerca dei file ed estrazione degli eventuali ZIP...")
        with file_disponibili(folder) as files:
            ciclo_file = barra(
                files,
                f"File {code} - {REGIONI[code]}",
                totale=len(files),
                unita="file",
                lascia=False,
            )
            for path, original, internal in ciclo_file:
                dettaglio(ciclo_file, internal or path.name)
                ext = path.suffix.lower()
                np, ng = len(points), len(polygons)
                n_template, n_vuote = 0, 0
                try:
                    if ext in {".xlsx", ".xls", ".xml"}:
                        data, note = (
                            leggi_xml(path) if ext == ".xml" else leggi_excel(path, cfg)
                        )
                        if data is not None:
                            n_template = data.attrs.get("n_righe_template", 0)
                            n_vuote = data.attrs.get("n_righe_vuote", 0)
                            righe_escluse.extend(
                                {
                                    **riga,
                                    "cod_reg": code,
                                    "file_origine": original,
                                    "file_interno_zip": internal,
                                }
                                for riga in data.attrs.get("righe_escluse", [])
                            )
                            if n_template or n_vuote:
                                messaggio(
                                    f"{code} - {path.name}: escluse {n_template} righe di template "
                                    f"e {n_vuote} righe vuote/precompilate; conservati {len(data)} record."
                                )
                            points.extend(
                                standardizza_tabella(
                                    data, code, cfg, original, internal
                                )
                            )
                    else:
                        layers = (
                            gpd.list_layers(path)["name"].tolist()
                            if ext == ".gpkg"
                            else [None]
                        )
                        notes = []
                        for layer in layers:
                            pp, gg, note = leggi_vettore(
                                path, code, cfg, original, internal, layer
                            )
                            points.extend(pp)
                            polygons.extend(gg)
                            notes.append(note)
                        note = "; ".join(notes)
                    state = (
                        "LETTO"
                        if len(points) > np or len(polygons) > ng
                        else "IGNORATO"
                    )
                except Exception as exc:
                    state, note = "ERRORE_LETTURA", f"{type(exc).__name__}: {exc}"
                audit.append(
                    {
                        "cod_reg": code,
                        "file": original,
                        "file_interno_zip": internal,
                        "stato": state,
                        "n_punti": len(points) - np,
                        "n_poligoni": len(polygons) - ng,
                        "n_righe_template_escluse": n_template,
                        "n_righe_vuote_escluse": n_vuote,
                        "nota": note,
                    }
                )
        stati = [riga["stato"] for riga in audit[audit_prima:]]
        messaggio(
            f"{etichetta}: FINE - "
            f"{len(points) - punti_prima} record procedimenti, "
            f"{len(polygons) - poligoni_prima} record perimetrazioni; "
            f"file letti: {stati.count('LETTO')}, "
            f"ignorati: {stati.count('IGNORATO')}, "
            f"con errori: {stati.count('ERRORE_LETTURA')}.",
        )

    def frame(rows, prefix):
        df = pd.DataFrame(rows)
        for col in BASE_COLUMNS:
            if col not in df:
                df[col] = None
        df["record_id"] = [f"{prefix}{i:08d}" for i in range(1, len(df) + 1)]
        df["duplicato_id"] = _duplicati_regionali(df)
        df["regione_id_diversa"] = df["id_procedi"].map(regione_id).notna() & df[
            "id_procedi"
        ].map(regione_id).ne(df["cod_reg"])
        return gpd.GeoDataFrame(df, geometry="geometry", crs=cfg.crs)

    audit_df = pd.DataFrame(audit)
    audit_df.attrs["righe_escluse"] = righe_escluse
    proc, point_copies = _deduplica_punti_identici(frame(points, "P"))
    perim, polygon_copies = _deduplica_geometrie_identiche(
        frame(polygons, "G"), "perimetrazioni"
    )
    proc["duplicato_id"] = _duplicati_regionali(proc)
    perim["duplicato_id"] = _duplicati_regionali(perim)
    proc = proc.reset_index(drop=True)
    perim = perim.reset_index(drop=True)
    copy_frames = [table for table in (point_copies, polygon_copies) if not table.empty]
    copies = pd.concat(copy_frames, ignore_index=True) if copy_frames else point_copies
    audit_df.attrs["duplicati_identici"] = copies
    if len(copies):
        messaggio(
            f"Escluse {len(point_copies)} copie identiche di procedimenti e "
            f"{len(polygon_copies)} copie identiche di perimetrazioni; "
            "fonti e record conservati elencati nel foglio duplicati_identici."
        )
    return proc, perim, audit_df


def salva_shapefile(gdf, path, tipo):
    """Campi brevi espliciti: nessuna troncatura automatica dei nomi di colonna."""
    from .util import poligono_analisi

    path = Path(path)
    if path.suffix.lower() != ".shp":
        raise ValueError(f"L'output preparato deve essere uno shapefile .shp: {path}")
    columns = [
        c
        for c in (
            "record_id",
            "cod_reg",
            "id_procedi",
            "comune_ist",
            "comune_i_1",
            "comune_i_2",
            "coord_conv",
            "geom_stat",
            "geometry",
        )
        if c in gdf
    ]
    out = gdf[columns].copy()
    for col in columns:
        if (
            col != "geometry"
            and out[col]
            .map(lambda x: len(str(x).encode("utf-8")) if pd.notna(x) else 0)
            .gt(254)
            .any()
        ):
            raise ValueError(
                f"Valore troppo lungo per il DBF nel campo {col}: massimo 254 byte. Usare il CSV di tracciabilità per individuare il record."
            )
    # Le geometrie incompatibili non vengono forzate a punti/poligoni fittizi.
    if tipo == "Point":
        out["geometry"] = [
            g if g is not None and g.geom_type == "Point" else None
            for g in out.geometry
        ]
    else:
        out["geometry"] = [poligono_analisi(g)[0] for g in out.geometry]
        out["geometry"] = [
            MultiPolygon([g]) if g is not None and g.geom_type == "Polygon" else g
            for g in out.geometry
        ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="preparati_", dir=path.parent) as td:
        tmp = Path(td) / path.name
        out.to_file(
            tmp,
            driver="ESRI Shapefile",
            engine="pyogrio",
            encoding="UTF-8",
            geometry_type=tipo if tipo == "Point" else "MultiPolygon",
        )
        nuovi = list(Path(td).iterdir())
        estensioni = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx"}
        precedenti = [p for p in path.parent.glob(path.stem + ".*") if p.is_file() and p.suffix.lower() in estensioni]
        # Il manifest resta IN_CORSO fino al completamento di tutti i preparati.
        # Se la sostituzione di un componente fallisce, ripristina questo layer.
        backup = Path(td) / "backup"
        backup.mkdir()
        for precedente in precedenti:
            shutil.copy2(precedente, backup / precedente.name)
        sostituiti = []
        try:
            for file in nuovi:
                dest = path.parent / file.name
                os.replace(file, dest)
                sostituiti.append(dest)
            nomi_nuovi = {p.name for p in nuovi}
            for precedente in precedenti:
                if precedente.name not in nomi_nuovi:
                    precedente.unlink()
                    sostituiti.append(precedente)
        except OSError:
            for dest in reversed(sostituiti):
                copia = backup / dest.name
                if copia.is_file():
                    os.replace(copia, dest)
                else:
                    dest.unlink(missing_ok=True)
            raise
    return path


def _record_da_controllare(frame, layer):
    """Spiega tutti i motivi di inclusione, anche quando la geometria è OK."""
    mask = (
        frame.geom_stat.ne("OK")
        | frame.id_procedi.isna()
        | frame.duplicato_id
        | frame.regione_id_diversa
    )
    records = pd.DataFrame(frame.loc[mask].drop(columns="geometry")).copy()
    records["layer"] = layer
    counts = frame.groupby(["cod_reg", "id_procedi"], dropna=False)[
        "id_procedi"
    ].transform("size")
    records["n_occorrenze_id"] = (
        counts.where(frame.id_procedi.notna(), 0).loc[mask].astype(int)
    )
    stati = {
        "COORDINATE_MANCANTI_O_NON_NUMERICHE": "Coordinate mancanti o non numeriche",
        "CRS_ASSENTE_O_NON_RICONOSCIUTO": "CRS assente o non riconosciuto",
        "COORDINATE_GEOGRAFICHE_NON_VALIDE": "Coordinate geografiche fuori intervallo",
        "TRASFORMAZIONE_NON_FINITA": "Trasformazione con coordinate non finite",
        "TRASFORMAZIONE_FALLITA": "Trasformazione delle coordinate fallita",
        "GEOMETRIA_ASSENTE": "Geometria assente",
        "TIPO_NON_POINT": "Geometria diversa da un punto",
        "RIPARATA": (
            "Geometria originale non valida; riparazione disponibile per l'analisi"
        ),
    }

    def motivi(row):
        reasons = []
        state = testo(row.get("geom_stat"))
        if state != "OK":
            reasons.append(stati.get(state, f"Stato geometria: {state or 'assente'}"))
        if testo(row.get("id_procedi")) is None:
            reasons.append("ID del procedimento mancante")
        if row.get("duplicato_id"):
            n = row["n_occorrenze_id"]
            if layer == "perimetrazioni":
                reasons.append(
                    f"ID presente in {n} record di perimetrazioni; verificare se "
                    "sono parti dello stesso procedimento o copie da più fonti "
                    "nella stessa regione"
                )
            else:
                reasons.append(
                    f"ID presente in {n} record dei procedimenti della stessa regione"
                )
        if row.get("regione_id_diversa"):
            reasons.append("Regione nel prefisso ID diversa dalla cartella di origine")
        return "; ".join(reasons)

    records["motivo_controllo"] = [motivi(row) for row in records.to_dict("records")]
    return records


def prepara_dati(cfg, regioni=None):
    from .util import poligono_analisi

    out = cfg.path("preparati")
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "preparazione.json"
    richieste = cfg.regioni(regioni)
    prov = provenienza_preparazione(cfg, richieste)
    scrivi_json(manifest, {"stato": "IN_CORSO", "crs": cfg.crs})
    proc, perim, audit = leggi_trasmessi(cfg, regioni)
    messaggio("Lettura delle Regioni completata. Controllo delle geometrie...")
    geometrie_perim = per_regione(
        zip(perim.cod_reg, perim.geometry),
        lambda item: item[0],
        "Controllo perimetrazioni preparate",
        totale=len(perim),
    )
    for i, (_, g) in enumerate(geometrie_perim):
        _, state = poligono_analisi(g)
        if state != "VALIDA" and perim.iloc[i]["geom_stat"] == "OK":
            perim.loc[i, "geom_stat"] = state
    geometrie_proc = per_regione(
        zip(proc.cod_reg, proc.geometry),
        lambda item: item[0],
        "Controllo punti preparati",
        totale=len(proc),
    )
    for i, (_, g) in enumerate(geometrie_proc):
        if (
            g is not None
            and g.geom_type != "Point"
            and proc.iloc[i]["geom_stat"] == "OK"
        ):
            proc.loc[i, "geom_stat"] = "TIPO_NON_POINT"
    # La traccia CSV contiene i record conservati e la geometria trasformata.
    # Le copie identiche escluse mantengono la tracciabilità nel report Excel.
    messaggio("Scrittura della tracciabilità e dei controlli di preparazione...")
    for name, frame in (("procedimenti", proc), ("perimetrazioni", perim)):
        table = pd.DataFrame(frame.drop(columns="geometry"))
        table["geometry_wkt"] = frame.geometry.map(
            lambda g: g.wkt if g is not None else None
        )
        table.to_csv(
            out / f"{name}_trasmessi_tracciabilita.csv",
            sep=";",
            index=False,
            encoding="utf-8-sig",
        )
    problems = pd.concat(
        [
            _record_da_controllare(proc, "procedimenti"),
            _record_da_controllare(perim, "perimetrazioni"),
        ],
        ignore_index=True,
    )
    scrivi_excel(
        out / "controlli_preparazione.xlsx",
        {
            "file_letti": audit,
            "record_da_controllare": problems,
            "duplicati_identici": audit.attrs.get("duplicati_identici", pd.DataFrame()),
            "righe_escluse": pd.DataFrame(
                audit.attrs.get("righe_escluse", []),
                columns=[
                    "cod_reg",
                    "file_origine",
                    "file_interno_zip",
                    "riga_origine",
                    "motivo_esclusione",
                    "id_procedi",
                    "comune_ist",
                    "comune_i_1",
                    "comune_i_2",
                    "coord_conv",
                    "x_originale",
                    "y_originale",
                    "sistema_riferimento",
                ],
            ),
        },
    )
    # Una lettura fallita non deve produrre input incompleti per la verifica.
    if audit.get("stato", pd.Series(dtype=str)).eq("ERRORE_LETTURA").any():
        raise ValueError(
            "Preparazione interrotta: controllare gli ERRORE_LETTURA in controlli_preparazione.xlsx. Gli shapefile non sono stati aggiornati."
        )
    if proc.empty:
        raise ValueError(
            "Nessun procedimento letto. Consultare controlli_preparazione.xlsx."
        )
    messaggio("Scrittura degli shapefile preparati...")
    messaggio(f"Esportazione: {cfg.path('procedimenti_trasmessi').name}")
    salva_shapefile(proc, cfg.path("procedimenti_trasmessi"), "Point")
    messaggio(f"Esportazione: {cfg.path('perimetrazioni_trasmesse').name}")
    salva_shapefile(perim, cfg.path("perimetrazioni_trasmesse"), "MultiPolygon")
    if prov != provenienza_preparazione(cfg, richieste):
        raise ValueError("Input modificati durante la preparazione: rieseguire la preparazione.")
    scrivi_json(
        manifest,
        {
            "stato": "COMPLETATA",
            "provenienza": prov,
            "impronta_output": impronta_preparati(cfg),
            "regioni_richieste": richieste,
            "regioni_lette": sorted(proc.cod_reg.dropna().unique()),
            "n_record_punti": len(proc),
            "n_record_perimetrazioni": len(perim),
            "n_copie_identiche_escluse": len(audit.attrs["duplicati_identici"]),
            "n_copie_punti_escluse": int(
                audit.attrs["duplicati_identici"].layer.eq("procedimenti").sum()
            ),
            "n_copie_perimetrazioni_escluse": int(
                audit.attrs["duplicati_identici"].layer.eq("perimetrazioni").sum()
            ),
            "crs": cfg.crs,
        },
    )
    messaggio("Preparazione completata.")
    return proc, perim, audit
