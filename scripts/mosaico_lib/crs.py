"""Lettura delle definizioni CRS e normalizzazione comune delle etichette."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import pandas as pd
from pyproj import CRS
from pyproj.exceptions import CRSError


def _testo(value):
    if isinstance(value, CRS):
        return value.to_wkt()
    if value is None or pd.isna(value):
        return None
    value = str(value).strip()
    return (
        None if value.lower() in {"", "nan", "none", "null", "<na>", "nat"} else value
    )


def _parti(value):
    """Separa solo gli insiemi di CRS, senza spezzare nomi o definizioni WKT."""
    parti, inizio, profondita, virgolette = [], 0, 0, False
    for i, char in enumerate(value):
        if char == '"' and (i == 0 or value[i - 1] != "\\"):
            virgolette = not virgolette
        elif not virgolette:
            if char in "[{(":
                profondita += 1
            elif char in "]})":
                profondita -= 1
            elif char == ";" and profondita == 0:
                parti.append(value[inizio:i])
                inizio = i + 1
    if inizio and profondita == 0 and not virgolette:
        return [*parti, value[inizio:]]
    return [value]


@lru_cache(maxsize=1024)
def _crs_definizione(value):
    # Un campo di input deve definire un solo CRS. PROJ può ignorare code di un WKT.
    if len(_parti(value)) > 1:
        return None
    try:
        return CRS.from_user_input(value)
    except (CRSError, ValueError):
        return None


def crs_da_definizione(value):
    """Legge una definizione formale; non applica ipotesi testuali o CRS di default."""
    if isinstance(value, CRS):
        return value
    value = _testo(value)
    return _crs_definizione(value) if value is not None else None


def normalizza_crs(value):
    """Usa EPSG solo se equivalente; conserva CRS personalizzati e metadati mancanti."""
    value = _testo(value)
    return _normalizza_crs_testo(value) if value is not None else None


@lru_cache(maxsize=1024)
def _normalizza_crs_testo(value):
    if value in {"NON_DISPONIBILE", "ASSENTE_NELLA_FONTE"}:
        return value
    parti = _parti(value)
    if len(parti) > 1:
        valori = {normalizza_crs(p) for p in parti}
        return ";".join(sorted(v for v in valori if v is not None)) or None
    crs = _crs_definizione(value)
    if crs is not None:
        epsg = crs.to_epsg()
        if epsg is not None and crs.equals(CRS.from_epsg(epsg)):
            return f"EPSG:{epsg}"
    return value


def interpreta_crs(value):
    """Prima legge la definizione completa, poi le descrizioni regionali note."""
    value = _testo(value)
    return _interpreta_crs_testo(value) if value is not None else None


@lru_cache(maxsize=1024)
def _interpreta_crs_testo(value):
    if len(_parti(value)) > 1:
        return None
    s = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]", "", s)
    # Queste sono denominazioni del template, non definizioni di trasformazioni.
    if s in {
        "gbo",
        "gbovest",
        "gbwest",
        "gbfusoovest",
        "gaussboagaovest",
        "montemarioovest",
    }:
        return "EPSG:3003"
    if s in {"gbe", "gbest", "gbeast", "gbfusoest", "gaussboagaest", "montemarioest"}:
        return "EPSG:3004"
    if _crs_definizione(value) is not None:
        return _normalizza_crs_testo(value)
    # Un WKT/JSON/PROJ malformato non va interpretato cercando numeri al suo interno.
    if re.match(r"^[A-Z_]*(?:CRS|CS)\s*\[", value, re.IGNORECASE) or value.startswith(
        ("{", "+")
    ):
        return None
    match = re.search(r"\bepsg\s*[:=]?\s*(\d{4,6})\b", value, re.IGNORECASE)
    if match is None:
        match = re.fullmatch(r"(\d{4,6})(?:\.0+)?", value)
    if match:
        esplicito = f"EPSG:{int(match.group(1))}"
        return (
            normalizza_crs(esplicito)
            if crs_da_definizione(esplicito) is not None
            else None
        )
    if "utm" in s:
        # La zona deve essere adiacente a UTM/zone/fuso, mai in un parametro numerico.
        zone = set(re.findall(r"(?:utm(?:zone|zona|fuso)?|fuso)(32|33|34)(?!\d)", s))
        if len(zone) != 1:
            return None
        zona = int(next(iter(zone)))
        sud = bool(
            re.search(
                r"(?:utm(?:zone|zona|fuso)?|fuso)(?:32|33|34)s(?:ud|outh)?(?:$|[^a-z])",
                s,
            )
        )
        sistemi = []
        if "wgs84" in s or "wgs1984" in s:
            sistemi.append((32700 if sud else 32600) + zona)
        elif sud:
            return None
        if "ed50" in s:
            sistemi.append(23000 + zona)
        if "rdn2008" in s:
            sistemi.append(6707 + zona - 32)
        elif "etrs89" in s:
            sistemi.append(25800 + zona)
        return f"EPSG:{sistemi[0]}" if len(sistemi) == 1 else None
    if s in {"gbo", "gbovest", "gbwest", "gbfusoovest"} or (
        ("gaussboaga" in s or "montemario" in s) and ("ovest" in s or "west" in s)
    ):
        return "EPSG:3003"
    if s in {"gbe", "gbest", "gbeast", "gbfusoest"} or (
        ("gaussboaga" in s or "montemario" in s) and ("est" in s or "east" in s)
    ):
        return "EPSG:3004"
    if "wgs84" in s:
        return "EPSG:4326"
    if "etrs89" in s:
        return "EPSG:4258"
    return None
