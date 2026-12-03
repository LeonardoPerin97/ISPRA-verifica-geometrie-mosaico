import json

import geopandas as gpd
import pytest
from pyproj import CRS
from shapely.geometry import Point, box

from conftest import salva
from mosaico_lib import util
from mosaico_lib.confronti import (
    confronto_punti_frame, confronto_poligoni_frame, esegui_confronto_esiti, esegui_confronto_geometrie,
)
from mosaico_lib.controlli import esegui_verifica, leggi_controlli, prepara_layer_controllo, verifica_frame
from mosaico_lib.crs import interpreta_crs
from mosaico_lib.preparazione import leggi_vettore, prepara_dati
from mosaico_lib.provenienza import avviso_verifica, leggi_preparazione
from mosaico_lib.report import crea_report


@pytest.mark.parametrize("tipo, atteso", [("Point", (1, 0)), ("MultiPoint", (1, 0)), ("Polygon", (0, 1))])
def test_layer_tutto_nullo(progetto, tipo, atteso):
    path, cfg = progetto
    file = path.parent / "sintetico.shp"
    salva(gpd.GeoDataFrame({"id_procedi": ["12_TEST"]}, geometry=[None], crs=cfg.crs), file, geometry_type=tipo)
    punti, poligoni, _ = leggi_vettore(file, "12", cfg, str(file), "")
    assert (len(punti), len(poligoni)) == atteso
    assert (punti or poligoni)[0]["geom_stat"] == "GEOMETRIA_ASSENTE"


def test_regole_base_e_parte_mancante(progetto, layer):
    _, cfg = progetto
    p, g, c = layer
    parti = gpd.GeoDataFrame({"id_procedi": ["12_A", "12_A"]}, geometry=[g.geometry.iloc[0], None], crs=cfg.crs)
    r = verifica_frame(*prepara_layer_controllo(p, parti, c, cfg), cfg)
    assert len(r) == 3
    assert r.iloc[0].punto_in_perimetrazione
    assert r.iloc[0].tipo_errore == "PERIMETRAZIONE_GEOMETRIA_INCOMPLETA"
    assert r.iloc[1].tipo_errore == "OK_COMUNE_SECONDARIO"
    assert r.iloc[2].tipo_errore == "ID_PROCEDIMENTO_ASSENTE"


def test_match_punti_al_limite_e_duplicati(progetto):
    _, cfg = progetto
    a = gpd.GeoDataFrame({"id_procedi": ["12_A"]}, geometry=[Point(0, 0)], crs=cfg.crs)
    b = gpd.GeoDataFrame({"id_procedi": ["12_A", "12_A"]}, geometry=[Point(3, 4), Point(4, 4)], crs=cfg.crs)
    r = confronto_punti_frame(a, b.iloc[:1], 5).iloc[0]
    assert r.distanza_m == 5
    assert r.esito_confronto == "PRESENTE_IN_ENTRAMBI_COORDINATE_OK"
    assert confronto_punti_frame(a, b, 5).iloc[0].esito_confronto == "PRESENTE_IN_ENTRAMBI_AMBIGUO_DUPLICATI"


def test_poligoni_identici(progetto):
    _, cfg = progetto
    a = gpd.GeoDataFrame({"id_procedi": ["12_A"]}, geometry=[box(0, 0, 10, 10)], crs=cfg.crs)
    r = confronto_poligoni_frame(a, a, cfg).iloc[0]
    assert r.iou == 1 and r.hausdorff_m == 0
    assert r.esito_confronto == "PRESENTE_IN_ENTRAMBI_GEOMETRIA_OK"


def test_wkt_fuso_33():
    assert interpreta_crs(CRS("EPSG:25833").to_wkt()) == "EPSG:25833"


def test_json_precedente_preservato_in_caso_di_errore(tmp_path, monkeypatch):
    p = tmp_path / "manifest.json"
    util.scrivi_json(p, {"stato": "COMPLETATA"})

    def fallisce(source, target):
        raise OSError("Sostituzione non riuscita")

    monkeypatch.setattr(util.os, "replace", fallisce)
    with pytest.raises(OSError):
        util.scrivi_json(p, {"stato": "IN_CORSO"})
    assert json.loads(p.read_text()) == {"stato": "COMPLETATA"}
    assert list(tmp_path.iterdir()) == [p]


def test_pipeline_completa_e_modifica_impostazioni(originali):
    _, cfg = originali
    prepara_dati(cfg)
    esegui_verifica(cfg, "entrambe")
    punti, _ = esegui_confronto_geometrie(cfg, "punti")
    poligoni, _ = esegui_confronto_geometrie(cfg, "poligoni")
    esiti, _ = esegui_confronto_esiti(cfg)
    assert len(punti) == len(esiti) == 2 and len(poligoni) == 1
    assert len(crea_report(cfg, "mosaico")[1]) == 1
    _, meta = leggi_controlli(cfg.path("output_mosaico"))
    assert avviso_verifica(cfg, "mosaico", meta) is None
    cfg.valori["soglia_vicino_m"] = 50
    assert "diversi" in avviso_verifica(cfg, "mosaico", meta)
    with pytest.raises(ValueError, match="Rigenera"):
        crea_report(cfg, "mosaico")


@pytest.mark.parametrize("file_modificato", ["originale", "preparato"])
def test_preparati_obsoleti(originali, file_modificato):
    _, cfg = originali
    prepara_dati(cfg)
    assert leggi_preparazione(cfg)["stato"] == "COMPLETATA"
    path = (
        cfg.path("dati_trasmessi") / "12_Fittizia" / "punti.dbf" if file_modificato == "originale"
        else cfg.path("preparati") / "procedimenti_trasmessi_tracciabilita.csv"
    )
    with path.open("ab") as f:
        f.write(b"\n")
    with pytest.raises(ValueError, match="Dati preparati da rigenerare"):
        esegui_confronto_geometrie(cfg, "punti")


def test_manifest_mantiene_compatibilita(progetto):
    _, cfg = progetto
    util.scrivi_json(cfg.path("preparati") / "preparazione.json", {"stato": "COMPLETATA", "crs": cfg.crs})
    assert leggi_preparazione(cfg)["stato"] == "COMPLETATA"
    assert "precedenti" in avviso_verifica(cfg, "mosaico", {})


def test_componenti_shapefile_ripristinati_se_aggiornamento_fallisce(progetto, layer, monkeypatch):
    from mosaico_lib import preparazione

    path, _ = progetto
    punti = layer[0].copy()
    destinazione = path.parent / "punti.shp"
    preparazione.salva_shapefile(punti, destinazione, "Point")
    precedenti = {p.name: p.read_bytes() for p in path.parent.glob("punti.*")}
    punti.geometry = punti.geometry.translate(xoff=100)
    originale = preparazione.os.replace
    tentativi = 0

    def fallisce_al_secondo(source, target):
        nonlocal tentativi
        if source.parent.name.startswith("preparati_"):
            tentativi += 1
            if tentativi == 2:
                raise OSError("Componente non sostituibile")
        return originale(source, target)

    monkeypatch.setattr(preparazione.os, "replace", fallisce_al_secondo)
    with pytest.raises(OSError, match="Componente non sostituibile"):
        preparazione.salva_shapefile(punti, destinazione, "Point")
    assert {p.name: p.read_bytes() for p in path.parent.glob("punti.*")} == precedenti


def test_verifica_con_opzione_cli_senza_secondari(originali):
    import subprocess
    import sys
    from conftest import ROOT

    path, cfg = originali
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/verifica_geometrie.py"), "--config", str(path), "--senza-comuni-secondari"],
        check=True, capture_output=True,
    )
    risultati, meta = leggi_controlli(cfg.path("output_mosaico"))
    assert meta["usa_comuni_secondari"] is False
    assert avviso_verifica(cfg, "mosaico", meta) is None
    assert risultati.loc[risultati.id_procedi == "12_B", "tipo_errore"].item() == "PUNTO_FUORI_COMUNE_VICINO"
