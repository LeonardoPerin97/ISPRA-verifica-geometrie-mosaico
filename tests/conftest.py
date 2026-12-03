import json
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point, box

from mosaico_lib.config import carica_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def progetto(tmp_path):
    dati = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    dati["regioni"] = ["12"]
    path = tmp_path / "config.json"
    path.write_text(json.dumps(dati), encoding="utf-8")
    return path, carica_config(path)


@pytest.fixture
def layer(progetto):
    _, cfg = progetto
    x, y = 500000, 4600000
    comuni = gpd.GeoDataFrame(
        {"istat_comu": ["058001", "058002"], "istat_regi": ["12", "12"], "nome_comun": ["A", "B"]},
        geometry=[box(x, y, x + 20, y + 20), box(x + 25, y, x + 50, y + 25)], crs=cfg.crs,
    )
    punti = gpd.GeoDataFrame(
        {"id_procedi": ["12_A", "12_B", None], "cod_reg": ["12"] * 3,
         "comune_ist": ["058001"] * 3, "comune_i_1": [None, "058002", None], "coord_conv": ["NO"] * 3},
        geometry=[Point(x, y + 5), Point(x + 30, y + 10), Point(x + 5, y + 5)], crs=cfg.crs,
    )
    poligoni = gpd.GeoDataFrame(
        {"id_procedi": ["12_A"]}, geometry=[box(x, y, x + 15, y + 15)], crs=cfg.crs,
    )
    return punti, poligoni, comuni


def salva(frame, path, **kwargs):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_file(path, engine="pyogrio", index=False, **kwargs)


@pytest.fixture
def originali(progetto, layer):
    path, cfg = progetto
    punti, poligoni, comuni = layer
    for k, frame in zip(("procedimenti_mosaico", "perimetrazioni_mosaico", "comuni"), layer):
        salva(frame, cfg.path(k))
    folder = cfg.path("dati_trasmessi") / "12_Fittizia"
    # Si toglie l'ID nullo: il caso è coperto dalla fonte MOSAICO.
    salva(punti.iloc[:2], folder / "punti.shp")
    salva(poligoni, folder / "poligoni.shp")
    return path, cfg
