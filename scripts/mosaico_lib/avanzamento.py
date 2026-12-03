"""Barre tqdm per notebook/terminale e messaggi che non interrompono le barre."""

from __future__ import annotations

import sys
import warnings

from .config import REGIONI

try:
    with warnings.catch_warnings():
        # In assenza dei widget, tqdm.auto usa la barra testuale.
        warnings.filterwarnings("ignore", message=r"IProgress not found.*")
        from tqdm.auto import tqdm as _tqdm
except ImportError:
    _tqdm = None

_installazione_segnalata = False


def messaggio(testo):
    if _tqdm is None:
        print(testo, flush=True)
    else:
        _tqdm.write(str(testo), file=sys.stdout)
        sys.stdout.flush()


def barra(iterabile, descrizione, totale=None, unita="record", lascia=True):
    """Il totale conta elementi reali; le operazioni singole non hanno percentuali simulate."""
    global _installazione_segnalata
    if _tqdm is None:
        if not _installazione_segnalata:
            messaggio(
                "Per le barre di avanzamento installare tqdm e ipywidgets, poi riavviare il kernel."
            )
            _installazione_segnalata = True
        return iterabile
    return _tqdm(
        iterabile,
        total=totale,
        desc=descrizione,
        unit=unita,
        leave=lascia,
        dynamic_ncols=True,
        mininterval=0.3,
        file=sys.stdout,
    )


def dettaglio(avanzamento, testo):
    setter = getattr(avanzamento, "set_postfix_str", None)
    if setter is not None:
        setter(testo, refresh=False)


def etichetta_regione(codice):
    code = str(codice).zfill(2) if codice is not None else "NA"
    return f"Regione {code} - {REGIONI.get(code, 'Non attribuibile')}"


def per_regione(
    iterabile, regione_di, descrizione, totale=None, unita="record", lascia=True
):
    """Barra complessiva con Regione corrente; non riordina né filtra i record."""
    avanzamento = barra(iterabile, descrizione, totale, unita, lascia)
    ultima_regione = None
    viste = set()
    try:
        for elemento in avanzamento:
            label = etichetta_regione(regione_di(elemento))
            if label != ultima_regione:
                dettaglio(avanzamento, label)
                if label not in viste:
                    messaggio(f"{descrizione}: {label}")
                    viste.add(label)
                ultima_regione = label
            yield elemento
    finally:
        close = getattr(avanzamento, "close", None)
        if close is not None:
            close()
