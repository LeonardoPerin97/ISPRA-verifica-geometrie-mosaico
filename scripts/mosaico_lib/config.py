"""Configurazione unica; i percorsi relativi partono sempre da config.json."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path

from pyproj import CRS

REGIONI = {
    "01": "Piemonte",
    "02": "Valle d'Aosta",
    "03": "Lombardia",
    "04": "Trentino-Alto Adige",
    "05": "Veneto",
    "06": "Friuli-Venezia Giulia",
    "07": "Liguria",
    "08": "Emilia-Romagna",
    "09": "Toscana",
    "10": "Umbria",
    "11": "Marche",
    "12": "Lazio",
    "13": "Abruzzo",
    "14": "Molise",
    "15": "Campania",
    "16": "Puglia",
    "17": "Basilicata",
    "18": "Calabria",
    "19": "Sicilia",
    "20": "Sardegna",
    "21": "Bolzano",
    "22": "Trento",
}
FONTI = ("mosaico", "trasmessi")
OUTPUT_KEYS = {
    "preparati",
    "procedimenti_trasmessi",
    "perimetrazioni_trasmesse",
    "output_mosaico",
    "output_trasmessi",
    "confronto_punti",
    "confronto_poligoni",
    "confronto_esiti",
    "report_mosaico",
    "report_trasmessi",
    "figure",
}


def valida_crs_metrico(value):
    crs = CRS.from_user_input(value)
    if (
        not crs.is_projected
        or not crs.axis_info
        or any(
            not math.isclose(a.unit_conversion_factor, 1.0) for a in crs.axis_info[:2]
        )
    ):
        raise ValueError(f"Il CRS di analisi deve essere proiettato in metri: {value}")
    return crs


@dataclass(frozen=True)
class Config:
    root: Path
    valori: dict

    def path(self, key):
        p = Path(self.valori["percorsi"][key]).expanduser()
        return (p if p.is_absolute() else self.root / p).resolve()

    @property
    def crs(self):
        return self.valori["crs_metrico"]

    @property
    def soglia_centroide_m(self):
        return self.valori.get("soglia_centroide_m", 10.0)

    def layer_paths(self, fonte):
        if fonte not in FONTI:
            raise ValueError(f"Fonte non riconosciuta: {fonte}")
        return (
            self.path(
                "procedimenti_mosaico"
                if fonte == "mosaico"
                else "procedimenti_trasmessi"
            ),
            self.path(
                "perimetrazioni_mosaico"
                if fonte == "mosaico"
                else "perimetrazioni_trasmesse"
            ),
            self.path("comuni"),
        )

    def regioni(self, richieste=None):
        values = richieste if richieste is not None else self.valori.get("regioni")
        if values is None:
            return None
        result = list(dict.fromkeys(str(x).zfill(2) for x in values))
        if not result or any(x not in REGIONI for x in result):
            raise ValueError(f"Elenco regioni non valido: {values}")
        return result


def carica_config(path=None):
    if path is None:
        path = Path(__file__).resolve().parents[2] / "config.json"
    path = Path(path).expanduser().resolve()
    with path.open(encoding="utf-8-sig") as f:
        values = json.load(f)
    cfg = Config(path.parent, values)
    valida_crs_metrico(cfg.crs)
    values.setdefault("soglia_centroide_m", cfg.soglia_centroide_m)
    for key in (
        "soglia_vicino_m",
        "soglia_centroide_m",
        "tolleranza_punti_m",
        "tolleranza_area_mq",
        "tolleranza_hausdorff_m",
    ):
        x = values[key]
        if (
            isinstance(x, bool)
            or not isinstance(x, (int, float))
            or not math.isfinite(x)
            or x < 0
        ):
            raise ValueError(f"Parametro {key} non valido: {x}")
    if not 0 <= values["soglia_iou"] <= 1:
        raise ValueError("soglia_iou deve essere tra 0 e 1")
    if not isinstance(values["usa_comuni_secondari"], bool):
        raise ValueError("usa_comuni_secondari deve essere true oppure false")
    cfg.regioni()
    originals = cfg.root / "dati_originali"
    inputs = [
        cfg.path(k)
        for k in (
            "dati_trasmessi",
            "procedimenti_mosaico",
            "perimetrazioni_mosaico",
            "comuni",
        )
    ]
    for key in OUTPUT_KEYS:
        out = cfg.path(key)
        if (
            out == originals
            or originals in out.parents
            or any(out == p or (p.is_dir() and p in out.parents) for p in inputs)
        ):
            raise ValueError(
                f"L'output {key} non può sovrascrivere i dati originali: {out}"
            )
    return cfg
