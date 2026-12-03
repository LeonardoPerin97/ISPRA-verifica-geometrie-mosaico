"""Impronte per riconoscere risultati prodotti con input o parametri diversi."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json

COMPONENTI_SHAPEFILE = frozenset({".shp", ".shx", ".dbf", ".prj", ".cpg", ".qpj"})
FORMATI_TRASMESSI = frozenset({".xlsx", ".xls", ".xml", ".shp", ".gpkg", ".geojson", ".zip"})
MODULI_BASE = ("config.py", "crs.py", "util.py", "provenienza.py")
PARAMETRI_PREP = ("crs_metrico", "excel", "crs_origine_per_regione", "campi_perimetrazioni_trasmesse")
PARAMETRI_VERIFICA = (
    "crs_metrico", "soglia_vicino_m", "soglia_centroide_m", "campi_comuni",
    "crs_mancante_per_layer", "usa_comuni_secondari",
)


@lru_cache(maxsize=2048)
def _sha_file(path, stato):
    with path.open("rb") as file:
        digest = sha256()
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    if _stato(path) != stato:
        raise ValueError(f"File modificato durante la lettura: {path.name}")
    return digest.hexdigest()


def _stato(path):
    s = path.stat()
    return s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino


def _impronta_files(files):
    paths = sorted(set(p.resolve() for p in files))
    return {str(p): _sha_file(p, _stato(p)) for p in paths}


def membri_layer(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Layer non trovato: {path}")
    if path.suffix.lower() != ".shp":
        return [path]
    return sorted(p for p in path.parent.glob(path.stem + ".*") if p.is_file() and p.suffix.lower() in COMPONENTI_SHAPEFILE)


def _impronta_codice(*moduli):
    folder = Path(__file__).resolve().parent
    return {n: _sha_file(folder / n, _stato(folder / n)) for n in (*MODULI_BASE, *moduli)}


def _parametri(cfg, chiavi):
    return {k: cfg.valori.get(k) for k in chiavi}


def provenienza_preparazione(cfg, richieste):
    from .config import REGIONI
    from .preparazione import trova_cartella_regione

    files = set()
    for code in richieste or REGIONI:
        folder = trova_cartella_regione(cfg, code)
        if folder is None:
            continue
        for p in folder.rglob("*"):
            if not p.is_file() or p.name.startswith(("~$", "._")) or "__MACOSX" in p.parts:
                continue
            if p.suffix.lower() in FORMATI_TRASMESSI:
                files.update(membri_layer(p))
    return {
        "parametri": _parametri(cfg, PARAMETRI_PREP),
        "codice": _impronta_codice("preparazione.py"),
        "input": _impronta_files(files),
    }


def impronta_preparati(cfg):
    folder = cfg.path("preparati")
    files = [folder / f"{name}_trasmessi_tracciabilita.csv" for name in ("procedimenti", "perimetrazioni")]
    for key in ("procedimenti_trasmessi", "perimetrazioni_trasmesse"):
        files.extend(membri_layer(cfg.path(key)))
    return _impronta_files(files)


def leggi_preparazione(cfg, *, obbligatoria=False, verifica_output=True):
    path = cfg.path("preparati") / "preparazione.json"
    if not obbligatoria and not path.is_file():
        return {}
    meta = json.loads(path.read_text(encoding="utf-8"))
    if meta.get("stato") != "COMPLETATA" or meta.get("crs") != cfg.crs:
        raise ValueError("Preparazione incompleta o CRS modificato: rigenerare i dati preparati.")
    salvata = meta.get("provenienza")
    if salvata is not None:
        # Una preparazione fatta con un filtro esplicito deve poter essere riusata
        # anche nel confronto con un diverso filtro: si ricontrollano i suoi input.
        try:
            corrente = provenienza_preparazione(cfg, meta.get("regioni_richieste"))
            if salvata != corrente or (verifica_output and meta.get("impronta_output") != impronta_preparati(cfg)):
                raise ValueError("input, parametri, codice o file preparati cambiati")
        except (OSError, ValueError) as exc:
            raise ValueError(f"Dati preparati da rigenerare: {exc}.") from exc
    return meta


def provenienza_verifica(cfg, fonte):
    files = [f for path in cfg.layer_paths(fonte) for f in membri_layer(path)]
    parametri = _parametri(cfg, PARAMETRI_VERIFICA)
    parametri["usa_comuni_secondari"] = cfg.valori.get("_usa_comuni_secondari_config", parametri["usa_comuni_secondari"])
    return {
        "parametri": parametri,
        "regioni_config": cfg.regioni(),
        "codice": _impronta_codice("controlli.py"),
        "input": _impronta_files(files),
    }


def avviso_verifica(cfg, fonte, meta):
    salvata = meta.get("provenienza")
    if salvata is None:
        return "Risultati precedenti al controllo delle impronte. Rigenera la verifica per confermare che corrispondano agli input attuali."
    try:
        corrente = provenienza_verifica(cfg, fonte)
        if fonte == "trasmessi":
            leggi_preparazione(cfg)
    except (OSError, ValueError) as exc:
        return f"Impossibile confermare che i risultati siano aggiornati: {exc}"
    if corrente != salvata:
        return "Input, configurazione o codice diversi da quelli dell'esecuzione mostrata. Rigenera la verifica per aggiornare i risultati."
    return None


def richiedi_verifica_aggiornata(cfg, fonte, meta):
    if meta.get("provenienza") is None:
        # Gli output già generati restano leggibili, con provenienza non verificabile.
        return
    if messaggio := avviso_verifica(cfg, fonte, meta):
        raise ValueError(messaggio)
