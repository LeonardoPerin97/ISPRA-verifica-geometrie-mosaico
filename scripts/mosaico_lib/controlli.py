"""Controlli spaziali con lookup per ID e indici limitati al sottoinsieme regionale."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re

import geopandas as gpd
import pandas as pd

from .avanzamento import barra, messaggio, per_regione
from .config import REGIONI
from .provenienza import leggi_preparazione, provenienza_verifica
from .util import (
    ERRORI_COMUNE,
    OK,
    aggrega_poligoni,
    codice,
    coord_conv,
    errori_elementari,
    id_completo,
    leggi_layer,
    punto_valido,
    regione_id,
    richiedi_colonne,
    righe_meta,
    scrivi_excel,
    scrivi_json,
    testo,
    trova_colonna,
)


def prepara_layer_controllo(proc, perim, comuni, cfg):
    proc, perim, comuni = (df.to_crs(cfg.crs).copy() for df in (proc, perim, comuni))
    for key in (
        "id_procedi",
        "cod_reg",
        "comune_ist",
        "comune_i_1",
        "comune_i_2",
        "coord_conv",
        "record_id",
    ):
        col = trova_colonna(proc.columns, [key])
        if col and col != key:
            proc.rename(columns={col: key}, inplace=True)
    for df in (proc, perim):
        col = trova_colonna(df.columns, ["id_procedi"])
        if col and col != "id_procedi":
            df.rename(columns={col: "id_procedi"}, inplace=True)
        richiedi_colonne(df, ["id_procedi", "geometry"], "Procedimenti/perimetrazioni")
        df["id_procedi"] = df.id_procedi.map(id_completo)
        if "cod_reg" not in df:
            df["cod_reg"] = df.id_procedi.map(regione_id)
        else:
            df["cod_reg"] = df.cod_reg.map(lambda x: codice(x, 2)).fillna(
                df.id_procedi.map(regione_id)
            )
    for key in ("comune_ist", "comune_i_1", "comune_i_2"):
        if key not in proc:
            proc[key] = None
        proc[key] = proc[key].map(lambda x: codice(x, 6))
    if "coord_conv" not in proc:
        proc["coord_conv"] = None
    proc["coord_conv"] = proc.coord_conv.map(coord_conv)
    if "record_id" not in proc:
        proc["record_id"] = [f"R{i:08d}" for i in range(1, len(proc) + 1)]
    for target, source in cfg.valori.get("campi_comuni", {}).items():
        col = trova_colonna(comuni.columns, [source])
        if col and col != target:
            comuni.rename(columns={col: target}, inplace=True)
    richiedi_colonne(comuni, ["istat_comu", "istat_regi", "geometry"], "Comuni")
    comuni["istat_comu"] = comuni.istat_comu.map(lambda x: codice(x, 6))
    comuni["istat_regi"] = comuni.istat_regi.map(lambda x: codice(x, 2))
    if "nome_comun" not in comuni:
        comuni["nome_comun"] = comuni.istat_comu
    return proc, perim, comuni


def carica_dati(cfg, fonte):
    if fonte == "trasmessi":
        leggi_preparazione(cfg)
    paths = cfg.layer_paths(fonte)
    layers = [
        leggi_layer(p, cfg, name, fonte if name != "comuni" else None)
        for p, name in zip(paths, ("procedimenti", "perimetrazioni", "comuni"))
    ]
    return prepara_layer_controllo(*layers, cfg)


class RicercaSpaziale:
    def __init__(self, lookup, crs):
        entries = [
            (key, value["geometry"])
            for key, value in lookup.items()
            if value["geometry"] is not None
        ]
        self.frame = gpd.GeoDataFrame(
            entries, columns=["id", "geometry"], geometry="geometry", crs=crs
        )
        self.index = self.frame.sindex

    def contiene(self, point):
        if not punto_valido(point) or self.frame.empty:
            return []
        idx = self.index.query(point, predicate="intersects")
        return sorted(set(self.frame.iloc[idx]["id"].tolist()))


class RicercheRegionali:
    """Costruisce ogni indice regionale solo quando serve e lo riusa per i punti successivi."""

    def __init__(self, comuni, perim, comune_map, perim_map, crs):
        self.crs = crs
        self.lookup = {"comuni": comune_map, "perimetrazioni": perim_map}
        self.ids = {
            "comuni": {
                reg: set(group.istat_comu.dropna())
                for reg, group in comuni.groupby("istat_regi")
            },
            "perimetrazioni": {
                reg: set(group.id_procedi.dropna())
                for reg, group in perim.groupby(perim.id_procedi.map(regione_id))
            },
        }
        self.cache = {}

    def contiene(self, point, regione, layer):
        regione = codice(regione, 2)
        if regione not in REGIONI:
            return []  # Nessuna ricerca nazionale di ripiego per record senza regione.
        if layer == "comuni" and regione in {"21", "22"}:
            regione = "04"  # Codice Trentino-Alto Adige nel layer dei comuni.
        key = (layer, regione)
        if key not in self.cache:
            lookup = self.lookup[layer]
            regionale = {
                pid: lookup[pid]
                for pid in self.ids[layer].get(regione, ())
                if pid in lookup
            }
            self.cache[key] = RicercaSpaziale(regionale, self.crs)
        return self.cache[key].contiene(point)


def misura(point, info, soglia, assente):
    if info is None:
        return None, None, assente
    geom = info["geometry"]
    if not punto_valido(point) or geom is None:
        return None, None, "NON_CALCOLABILE"
    inside = bool(geom.covers(point))  # comprende il bordo, come nel codice originale
    distance = float(point.distance(geom))
    if info["n_record"] != info["n_utilizzabili"] and not inside:
        # La distanza dai soli frammenti disponibili non è la distanza dall'intero poligono.
        return None, None, "GEOMETRIA_INCOMPLETA"
    return (
        inside,
        distance,
        "DENTRO"
        if inside
        else ("FUORI_VICINO" if distance <= soglia else "FUORI_LONTANO"),
    )


def errore_poligono(info, dentro, classe, scope, dichiarato=True):
    if info is None:
        if scope == "COMUNE":
            return ["COMUNE_NON_TROVATO" if dichiarato else "COMUNE_NON_DICHIARATO"]
        return []  # assenza di perimetrazione: regola conservata dall'originale
    if info["geometry"] is None:
        return [f"{scope}_GEOMETRIA_NON_VALIDA"]
    errors = []
    if info["n_utilizzabili"] != info["n_record"]:
        errors.append(f"{scope}_GEOMETRIA_INCOMPLETA")
    if dentro is False:
        errors.append(
            f"PUNTO_FUORI_{scope}_{'VICINO' if classe == 'FUORI_VICINO' else 'LONTANO'}"
        )
    return errors


def verifica_frame(proc, perim, comuni, cfg):
    """Mantiene una riga per record di input, senza join molti-a-molti."""
    comune_map = aggrega_poligoni(
        comuni, "istat_comu", "Preparazione poligoni comunali"
    )
    perim_map = aggrega_poligoni(perim, "id_procedi", "Preparazione perimetrazioni")
    ricerche = RicercheRegionali(comuni, perim, comune_map, perim_map, cfg.crs)
    names = (
        comuni.dropna(subset=["istat_comu"])
        .drop_duplicates("istat_comu")
        .set_index("istat_comu")["nome_comun"]
        .to_dict()
    )
    duplicates = set(
        proc.loc[
            proc.id_procedi.notna() & proc.id_procedi.duplicated(keep=False),
            "id_procedi",
        ]
    )
    rows = []
    soglia = cfg.valori["soglia_vicino_m"]
    soglia_centroide = cfg.soglia_centroide_m
    centroidi = {}
    for row in per_regione(
        proc.to_dict("records"),
        lambda r: r.get("cod_reg"),
        "Verifica dei procedimenti",
        totale=len(proc),
    ):
        point, pid, comune = row["geometry"], row["id_procedi"], row["comune_ist"]
        cp, pp = comune_map.get(comune), perim_map.get(pid)
        inc, dc, cc = misura(point, cp, soglia, "COMUNE_NON_CONTROLLABILE")
        inp, dp, pc = misura(point, pp, soglia, "SENZA_PERIMETRAZIONE")
        distanza_centroide = vicino_centroide = None
        # Un esito esterno determinato richiede una perimetrazione utilizzabile per intero.
        if inp is False:
            if pid not in centroidi:
                geom = pp["geometry"]
                ammissibile = geom.geom_type == "MultiPolygon" or not geom.equals(
                    geom.convex_hull
                )
                centroidi[pid] = geom.centroid if ammissibile else None
            centroide = centroidi[pid]
            if punto_valido(centroide):
                distanza_centroide = float(point.distance(centroide))
                vicino_centroide = distanza_centroide <= soglia_centroide
        errors = []
        if pid is None:
            errors.append("ID_PROCEDIMENTO_ASSENTE")
        elif regione_id(pid) not in REGIONI:
            errors.append("ID_PROCEDIMENTO_NON_VALIDO")
        elif testo(row.get("cod_reg")) and row["cod_reg"] != regione_id(pid):
            errors.append("REGIONE_ID_DISCORDANTE")
        if pid in duplicates:
            errors.append("ID_PROCEDIMENTO_DUPLICATO")
        if not punto_valido(point):
            errors.append(
                "PUNTO_GEOMETRIA_ASSENTE"
                if point is None or point.is_empty
                else "PUNTO_GEOMETRIA_NON_VALIDA"
            )
        errors += errore_poligono(pp, inp, pc, "PERIMETRAZIONE")
        errors += errore_poligono(cp, inc, cc, "COMUNE", comune is not None)
        standard = ";".join(errors) if errors else "OK"
        secondari = list(
            dict.fromkeys(
                x
                for x in (row.get("comune_i_1"), row.get("comune_i_2"))
                if x and x != comune
            )
        )
        matching = [
            x
            for x in secondari
            if punto_valido(point)
            and x in comune_map
            and comune_map[x]["geometry"] is not None
            and comune_map[x]["geometry"].covers(point)
        ]
        if not secondari:
            esito_sec = "NON_APPLICABILE"
        elif not (set(errors) & ERRORI_COMUNE):
            esito_sec = (
                "OUTPUT_GIA_OK" if not errors else "NESSUN_ERRORE_COMUNE_DA_CORREGGERE"
            )
        elif matching:
            esito_sec = "PUNTO_DENTRO_COMUNE_SECONDARIO"
        else:
            esito_sec = (
                "PUNTO_FUORI_DAI_COMUNI_SECONDARI"
                if punto_valido(point)
                else "NON_CALCOLABILE"
            )
        residual = (
            [e for e in errors if e not in ERRORI_COMUNE]
            if esito_sec == "PUNTO_DENTRO_COMUNE_SECONDARIO"
            else errors
        )
        con_secondari = (
            ";".join(residual)
            if residual
            else ("OK_COMUNE_SECONDARIO" if errors else "OK")
        )
        final = con_secondari if cfg.valori["usa_comuni_secondari"] else standard
        findc = punto_valido(point) and (
            cp is None or cp["geometry"] is None or inc is not True
        )
        findp = punto_valido(point) and (
            pp is None or pp["geometry"] is None or inp is not True
        )
        regione_ricerca = row.get("cod_reg") or regione_id(pid)
        realc = ricerche.contiene(point, regione_ricerca, "comuni") if findc else []
        realp = (
            ricerche.contiene(point, regione_ricerca, "perimetrazioni") if findp else []
        )

        def dichiarato(info, inside, classe, scope):
            if info is None:
                return (
                    "SENZA_PERIMETRAZIONE_ASSOCIATA"
                    if scope == "PERIMETRAZIONE"
                    else ("COMUNE_NON_TROVATO" if comune else "COMUNE_NON_DICHIARATO")
                )
            if info["geometry"] is None:
                return f"{scope}_GEOMETRIA_NON_VALIDA"
            if inside is True:
                return f"DENTRO_{scope}_DICHIARAT{'A' if scope == 'PERIMETRAZIONE' else 'O'}"
            if inside is False:
                return f"FUORI_{scope}_{'VICINO' if classe == 'FUORI_VICINO' else 'LONTANO'}"
            return f"ESITO_{scope}_NON_DETERMINATO"

        output = {k: v for k, v in row.items() if k != "geometry"}
        output.update(
            {
                "cod_reg": row.get("cod_reg") or regione_id(pid) or "NA",
                "regione_label": REGIONI.get(row.get("cod_reg"), "Non attribuibile"),
                "nome_comun": names.get(comune),
                "x": point.x if punto_valido(point) else None,
                "y": point.y if punto_valido(point) else None,
                "crs_coordinate": cfg.crs,
                "tipo_coordinate": {
                    "SI": "Coordinate convenzionali",
                    "NO": "Coordinate reali",
                }.get(row["coord_conv"], "Tipo coordinate non disponibile"),
                "match_comune": cp is not None,
                "match_perimetrazione": pp is not None,
                "punto_in_comune_dichiarato": inc,
                "punto_in_perimetrazione": inp,
                "distanza_da_comune_m": dc,
                "distanza_da_perimetrazione_m": dp,
                "distanza_da_centroide_perimetrazione_m": distanza_centroide,
                "punto_esterno_vicino_al_centroide": vicino_centroide,
                "classe_distanza_comune": cc,
                "classe_distanza_perimetrazione": pc,
                "esito_comune_dichiarato": dichiarato(cp, inc, cc, "COMUNE"),
                "esito_perimetrazione_dichiarata": dichiarato(
                    pp, inp, pc, "PERIMETRAZIONE"
                ),
                "comune_contenente_reale": ";".join(realc) or None,
                "nome_comune_contenente_reale": ";".join(
                    str(names.get(x, x)) for x in realc
                )
                or None,
                "perimetrazione_contenente_reale": ";".join(realp) or None,
                "esito_ricerca_comune_reale": "NON_CALCOLABILE"
                if not punto_valido(point)
                else (
                    "TROVATO"
                    if realc
                    else ("NON_TROVATO" if findc else "NON_NECESSARIA")
                ),
                "esito_ricerca_perimetrazione_reale": "NON_CALCOLABILE"
                if not punto_valido(point)
                else (
                    "TROVATA"
                    if realp
                    else ("NON_TROVATA" if findp else "NON_NECESSARIA")
                ),
                "comuni_secondari_contenenti_punto": ";".join(matching) or None,
                "esito_controllo_comuni_secondari": esito_sec,
                "tipo_errore_standard": standard,
                "tipo_errore_con_secondari": con_secondari,
                "tipo_errore": final,
                "esito_ok": final in OK,
                "n_parti_perimetrazione": pp["n_record"] if pp else 0,
                "n_parti_perimetrazione_utilizzabili": pp["n_utilizzabili"]
                if pp
                else 0,
                "n_geometrie_perimetrazione_riparate": pp["n_riparate"] if pp else 0,
                "n_geometrie_comune_riparate": cp["n_riparate"] if cp else 0,
            }
        )
        rows.append(output)
    return pd.DataFrame(rows)


def riepilogo_controlli(df, col="tipo_errore"):
    ok = df[col].isin(OK)
    metrics = {
        "N record controllati": len(df),
        "N procedimenti distinti con ID": df.id_procedi.nunique(),
        "N record senza ID": df.id_procedi.isna().sum(),
        "Record OK": ok.sum(),
        "Record con almeno un problema": (~ok).sum(),
        "N record con perimetrazione": df.match_perimetrazione.sum(),
        "N record senza perimetrazione": (~df.match_perimetrazione).sum(),
        "Punto dentro comune dichiarato": df.punto_in_comune_dichiarato.eq(True).sum(),
        "Punto fuori comune dichiarato": df.punto_in_comune_dichiarato.eq(False).sum(),
        "Punto dentro perimetrazione": df.punto_in_perimetrazione.eq(True).sum(),
        "Punto fuori perimetrazione": df.punto_in_perimetrazione.eq(False).sum(),
        "OK con comuni secondari": df.tipo_errore_con_secondari.eq(
            "OK_COMUNE_SECONDARIO"
        ).sum(),
    }
    if "punto_esterno_vicino_al_centroide" in df:
        metrics["Punto esterno vicino al centroide"] = df.punto_esterno_vicino_al_centroide.eq(True).sum()
    return pd.DataFrame(metrics.items(), columns=["Indicatore", "Valore"])


def esegui_verifica(cfg, fonte="mosaico", regioni=None):
    if fonte == "entrambe":
        return {
            f: esegui_verifica(cfg, f, regioni)
            for f in barra(
                ("mosaico", "trasmessi"), "Fonti da verificare", totale=2, unita="fonte"
            )
        }
    messaggio(f"Avvio verifica geometrica: fonte {fonte}.")
    prov = provenienza_verifica(cfg, fonte)
    proc, perim, comuni = carica_dati(cfg, fonte)
    requested = cfg.regioni(regioni)
    if requested:
        proc = proc[proc.cod_reg.isin(requested)].copy()
    if proc.empty:
        raise ValueError(
            f"Nessun procedimento da analizzare per fonte={fonte}, regioni={requested}"
        )
    result = verifica_frame(proc, perim, comuni, cfg)
    out = cfg.path(f"output_{fonte}")
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "esecuzione.json"
    meta = {
        "schema_version": 1,
        "fonte": fonte,
        "crs": cfg.crs,
        "soglia_vicino_m": cfg.valori["soglia_vicino_m"],
        "soglia_centroide_m": cfg.soglia_centroide_m,
        "usa_comuni_secondari": cfg.valori["usa_comuni_secondari"],
        "ambito_ricerca_spaziale": "REGIONALE",
        "data_utc": datetime.now(timezone.utc).isoformat(),
        "input": [str(p) for p in cfg.layer_paths(fonte)],
        "regioni_richieste": requested,
    }
    # Un'esecuzione interrotta non viene letta come un risultato completo.
    scrivi_json(manifest, {**meta, "stato": "IN_CORSO", "files": []})
    files = []
    gruppi = result.groupby("cod_reg", dropna=False, sort=True)
    for reg, df in per_regione(
        gruppi,
        lambda item: item[0],
        f"Output verifica {fonte}",
        totale=gruppi.ngroups,
        unita="regione",
    ):
        df = df.sort_values(
            ["id_procedi", "record_id"], na_position="last"
        ).reset_index(drop=True)
        file = out / f"output_{reg}.xlsx"
        scrivi_excel(
            file,
            {
                "controlli": df,
                "riepilogo": riepilogo_controlli(df),
                "errori_elementari": errori_elementari(df),
                "tipi_errore": df.tipo_errore.value_counts()
                .rename_axis("tipo_errore")
                .reset_index(name="conteggio"),
                "metadati": righe_meta(meta),
            },
        )
        files.append(file.name)
        messaggio(
            f"{fonte} {reg}: {len(df)} record, {int(df.esito_ok.sum())} OK -> {file}"
        )
    # Il report deve avere lo stesso ambito regionale dei procedimenti analizzati.
    perim_input = perim.loc[perim.cod_reg.isin(requested)] if requested else perim
    orphan = perim_input.loc[
        perim_input.id_procedi.isna() | ~perim_input.id_procedi.isin(proc.id_procedi)
    ].copy()
    orphan["geometry_wkt"] = orphan.geometry.map(
        lambda g: g.wkt if g is not None else None
    )
    scrivi_excel(
        out / "anomalie_input.xlsx",
        {"perimetrazioni_senza_punto": pd.DataFrame(orphan.drop(columns="geometry"))},
    )
    if prov != provenienza_verifica(cfg, fonte):
        raise ValueError("Input modificati durante la verifica: rieseguire la verifica.")
    if fonte == "trasmessi":
        leggi_preparazione(cfg)
    scrivi_json(
        manifest,
        {**meta, "stato": "COMPLETATA", "files": files, "n_record": len(result), "provenienza": prov},
    )
    messaggio(f"Verifica {fonte} completata: {len(result)} record.")
    return result


def leggi_controlli(folder):
    """Usa il manifest per escludere file residui di precedenti esecuzioni."""
    folder = Path(folder)
    manifest = folder / "esecuzione.json"
    meta = {}
    pattern = r"(?:out|output)_(?:\d{2}|NA)\.xlsx"
    if manifest.is_file():
        meta = json.loads(manifest.read_text(encoding="utf-8"))
        if meta.get("stato") != "COMPLETATA":
            raise ValueError(
                f"Esecuzione incompleta in {folder}. Rieseguire verifica_geometrie.py."
            )
        elenco = meta.get("files")
        if not isinstance(elenco, list) or not all(isinstance(n, str) and re.fullmatch(pattern, n) for n in elenco) or len(elenco) != len(set(elenco)):
            raise ValueError(f"Elenco dei file regionali non valido in {manifest}.")
        files = [folder / n for n in elenco]
    else:
        files = sorted(
            p
            for p in folder.glob("*.xlsx")
            if re.fullmatch(pattern, p.name)
        )
    if not files:
        raise FileNotFoundError(f"Nessun output regionale in {folder}")
    dfs = []
    file_con_centroide = set()
    for p in barra(
        files, f"Lettura controlli: {folder.name}", totale=len(files), unita="file"
    ):
        messaggio(f"Lettura risultati: {p.name}")
        df = pd.read_excel(
            p,
            sheet_name="controlli",
            dtype={
                "id_procedi": str,
                "cod_reg": str,
                "perimetrazione_contenente_reale": str,
                "comune_ist": str,
                "comune_i_1": str,
                "comune_i_2": str,
            },
        )
        richiedi_colonne(df, ["id_procedi", "tipo_errore"], str(p))
        if "punto_esterno_vicino_al_centroide" in df:
            file_con_centroide.add(p.name)
        df["id_procedi"] = df.id_procedi.map(id_completo)
        if "cod_reg" not in df:
            df["cod_reg"] = p.stem.split("_")[-1]
        df["cod_reg"] = df.cod_reg.map(lambda x: codice(x, 2) or "NA")
        df["file_output"] = p.name
        dfs.append(df)
    result = pd.concat(dfs, ignore_index=True)
    result.attrs["file_con_centroide"] = file_con_centroide
    return result, meta
