"""Contenuti e compilazione del modello Excel regionale fornito dall'utente."""

from __future__ import annotations

from copy import copy
import math
import os
from pathlib import Path
import re
import tempfile

import pandas as pd

from .config import REGIONI
from .util import OK, codice, testo


COLONNE_ELENCO = (
    "cod_reg", "perimetrazione_contenente_reale", "nome_comun",
    "nome_comune_contenente_reale", "tipo_errore",
    "distanza_da_perimetrazione_m", "distanza_da_comune_m",
)
DESCRIZIONI_ELENCO = (
    "Codice regionale del procedimento: id_procedi senza il prefisso della regione e il separatore iniziale. Esempio: 03_MI027.0005 diventa MI027.0005.",
    "Codici regionali delle perimetrazioni che contengono il punto, senza prefisso regionale. Più codici sono separati da punto e virgola.",
    "Nome del comune principale dichiarato nel procedimento.",
    "Nome del comune il cui poligono contiene il punto, se individuato,  nel caso di punto fuori dal poligono del comune dichiarato.",
    "Tipologia dell'esito o della criticità rilevata. OK_COMUNE_SECONDARIO identifica un punto che non ricade nel comune principale ma in uno dei comuni secondari associati. Le criticità riguardano punti fuori dal comune, fuori dalla perimetrazione, vicino o lontano.",
    "Distanza in metri dalla perimetrazione associata. Zero se interno o sul bordo; vuoto se non calcolabile o non applicabile.",
    "Distanza in metri dal comune principale. Zero se interno o sul bordo; vuoto se non calcolabile.",
)
ERRORI_SPAZIALI = (
    ("PUNTO_FUORI_COMUNE_VICINO", "Punti fuori dal comune vicini"),
    ("PUNTO_FUORI_COMUNE_LONTANO", "Punti fuori dal comune lontani"),
    ("PUNTO_FUORI_PERIMETRAZIONE_VICINO", "Punti fuori dalla perimetrazione vicini"),
    ("PUNTO_FUORI_PERIMETRAZIONE_LONTANO", "Punti fuori dalla perimetrazione lontani"),
)
CAMPO_CENTROIDE = "punto_esterno_vicino_al_centroide"
INTESTAZIONE_CENTROIDE = "Punto esterno vicino al centroide"
CENTROIDE_NON_DISPONIBILE = "Non disponibile"


def codice_regionale_procedimento(value):
    """Codice esposto nel report; il campo cod_reg degli input resta la regione."""
    value = testo(value)
    return re.sub(r"^\d{2}_", "", value) if value is not None else None


def _codici_perimetrazioni_contenenti(value):
    value = testo(value)
    if value is None:
        return None
    codici = map(codice_regionale_procedimento, value.split(";"))
    return ";".join(filter(None, codici)) or None


def _valore_excel(value):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def seleziona_record_report(group, col, includi_recuperati=True):
    esito = group[col].fillna("ESITO_NON_DISPONIBILE").astype(str)
    mask = ~esito.isin(OK)
    if includi_recuperati:
        mask |= esito.eq("OK_COMUNE_SECONDARIO")
    result = group.loc[mask].copy()
    result["esito_report"] = esito.loc[mask]
    result["criticita_report"] = ~result.esito_report.isin(OK)
    return result.sort_values("id_procedi", kind="stable", na_position="last")


def dettaglio_csv_report(selected):
    """Espone gli stessi codici/esiti del report, conservando i valori di origine."""
    result = selected.copy()
    result["codice_regione"] = result.get("cod_reg")
    result["cod_reg"] = result.id_procedi.map(codice_regionale_procedimento)
    if "tipo_errore" in result:
        result["tipo_errore_finale_originale"] = result.tipo_errore
    result["tipo_errore"] = result.esito_report
    if "esito_ok" in result:
        result["esito_ok_finale_originale"] = result.esito_ok
    result["esito_ok"] = ~result.criticita_report
    return result


def dati_report_regionale(group, col, meta, reg, fonte, modalita, includi_recuperati=True):
    """Conteggi per record: gli errori elementari non diventano un totale di ID."""
    n = len(group)
    esito = group[col].fillna("ESITO_NON_DISPONIBILE").astype(str)
    errori = esito.map(lambda s: {part.strip() for part in s.split(";") if part.strip()} - OK)
    critici = ~esito.isin(OK)
    comune = errori.map(lambda s: any(e.startswith("PUNTO_FUORI_COMUNE_") for e in s))
    perim = errori.map(lambda s: any(e.startswith("PUNTO_FUORI_PERIMETRAZIONE_") for e in s))
    n_critici = int(critici.sum())
    if "match_perimetrazione" in group:
        match = group.match_perimetrazione.map(
            lambda v: str(v).strip().lower() in {"true", "1", "si", "sì"}
            if pd.notna(v) else False
        )
        n_perim = int(match.sum())
    elif "esito_perimetrazione_dichiarata" in group:
        x = group.esito_perimetrazione_dichiarata
        n_perim = int((x.notna() & x.ne("SENZA_PERIMETRAZIONE_ASSOCIATA")).sum())
    else:
        n_perim = None
    tipo = group.get("tipo_coordinate", pd.Series(index=group.index, dtype=object))
    n_reali = int(tipo.eq("Coordinate reali").sum())
    n_convenzionali = int(tipo.eq("Coordinate convenzionali").sum())
    soglia = float(meta.get("soglia_vicino_m", 200))
    soglia_label = f"{soglia:g}"
    metriche = [
        {"codice": "OK", "indicatore": "Punti OK", "n": int(esito.eq("OK").sum())},
        {"codice": "OK_COMUNE_SECONDARIO", "indicatore": "Punti OK comune secondario", "n": int(esito.eq("OK_COMUNE_SECONDARIO").sum())},
    ]
    for key, label in ERRORI_SPAZIALI:
        limite = f"≤ {soglia_label} m" if key.endswith("VICINO") else f"> {soglia_label} m"
        metriche.append({"codice": key, "indicatore": f"{label} ({limite})", "n": int(errori.map(lambda e: key in e).sum())})
    disponibili = pd.Series(CAMPO_CENTROIDE in group, index=group.index)
    if "file_con_centroide" in group.attrs:
        disponibili = group.file_output.isin(group.attrs["file_con_centroide"])
    vicini = group.get(CAMPO_CENTROIDE, pd.Series(False, index=group.index)).eq(True)
    segnalazioni = pd.Series(None, index=group.index, dtype=object)
    segnalazioni.loc[perim & ~disponibili] = CENTROIDE_NON_DISPONIBILE
    segnalazioni.loc[perim & disponibili & ~vicini] = "No"
    segnalazioni.loc[perim & disponibili & vicini] = "Sì"
    n_centroide = (
        int(segnalazioni.eq("Sì").sum())
        if disponibili.any() and not (perim & ~disponibili).any()
        else CENTROIDE_NON_DISPONIBILE
    )
    soglia_centroide = meta.get("soglia_centroide_m")
    soglia_centroide_label = None if soglia_centroide is None else f"{float(soglia_centroide):g} m"
    vicinanza = (
        f"a non più di {soglia_centroide_label} dal centroide" if soglia_centroide_label
        else "vicino al centroide"
    )
    descrizione_centroide = (
        f"Sì se il punto esterno è {vicinanza} dell’intera perimetrazione associata, "
        "se multipoligonale o non convessa. No negli altri casi di punto esterno. "
        "Non disponibile se la verifica del centroide manca nel file di origine."
    )
    selected = seleziona_record_report(
        group.assign(_segnalazione_centroide=segnalazioni), col, includi_recuperati
    )
    elenco = []
    for _, row in selected.iterrows():
        record = []
        for field in COLONNE_ELENCO:
            value = row.get("esito_report") if field == "tipo_errore" else row.get(field)
            if field == "cod_reg":
                value = testo(codice_regionale_procedimento(row.get("id_procedi")))
            elif field == "perimetrazione_contenente_reale":
                value = _codici_perimetrazioni_contenenti(value)
            record.append(_valore_excel(value))
        record.append(_valore_excel(row["_segnalazione_centroide"]))
        elenco.append(record)
    usa_sec = (False if modalita == "standard" else True if modalita == "secondari"
               else meta.get("usa_comuni_secondari"))
    if usa_sec is None and esito.eq("OK_COMUNE_SECONDARIO").any():
        usa_sec = True
    n_id = int(group.id_procedi.nunique())
    return {
        "cod_reg": codice(reg, 2) or "NA", "regione": REGIONI.get(codice(reg, 2), "Non attribuibile"),
        "fonte": fonte, "fonte_label": "dati trasmessi dalla Regione" if fonte == "trasmessi" else "dati caricati in MOSAICO",
        "modalita": modalita, "colonna_esito": col, "usa_secondari": usa_sec,
        "crs": meta.get("crs"), "soglia_m": soglia, "data_esecuzione": meta.get("data_utc"),
        "n_record": n, "n_id_distinti": n_id, "n_id_assenti": int(group.id_procedi.isna().sum()),
        "n_perimetrazione": n_perim, "n_reali": n_reali, "n_convenzionali": n_convenzionali,
        "n_tipo_non_disponibile": n - n_reali - n_convenzionali,
        "n_ok": n - n_critici, "n_critici": n_critici,
        "n_errori_comune": int((critici & comune).sum()), "n_errori_perimetrazione": int((critici & perim).sum()),
        "n_entrambi": int((critici & comune & perim).sum()),
        "n_altre_criticita": int((critici & ~comune & ~perim).sum()),
        "n_recuperati": int(esito.eq("OK_COMUNE_SECONDARIO").sum()),
        "n_elencati": len(selected), "includi_recuperati": bool(includi_recuperati),
        "metriche": metriche, "colonne": [*COLONNE_ELENCO, INTESTAZIONE_CENTROIDE],
        "indicatore_centroide": (
            f"Di cui entro {soglia_centroide_label} dal centroide della perimetrazione"
            if soglia_centroide_label else "Di cui vicini al centroide della perimetrazione"
        ),
        "n_centroide": n_centroide,
        "descrizioni_colonne": [*DESCRIZIONI_ELENCO, descrizione_centroide], "record": elenco,
    }


def testi_descrizione(d):
    """Aggiorna soltanto i testi variabili nelle celle del modello scelto."""
    regione = d["regione"]
    soglia = f'{d["soglia_m"]:g}'
    return {
        "A1": f"Descrizione controlli - Regione {regione}",
        "A3": f"Verifica di coerenza spaziale dei dati 2024 della Regione {regione}.",
        "A7": f"I punti esterni sono vicini quando la distanza minima dal poligono è minore o uguale a {soglia} metri, lontani quando è superiore. La distanza è dal poligono, non dal suo centroide. Questa soglia è stata utilizzata come criterio operativo per distinguere le anomalie potenzialmente riconducibili a disallineamenti geometrici o approssimazioni localizzative dai casi più distanti dal poligono associato.",
        "A18": "Il foglio record_da_verificare contiene i record con almeno una criticità e i casi OK_COMUNE_SECONDARIO." if d["includi_recuperati"] else "Il foglio record_da_verificare contiene esclusivamente i record con almeno una criticità.",
        "A20": f"Totale: {d['n_record']} record.",
    }


def scrivi_report_template(path, dati, template):
    """Compila il modello con le librerie già utilizzate dalla pipeline Python."""
    from openpyxl import load_workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import TableColumn
    from openpyxl.workbook.properties import CalcProperties

    template, path = Path(template), Path(path)
    if not template.is_file():
        raise FileNotFoundError(f"Modello Excel assente: {template}. Copiare anche la cartella templates dell'aggiornamento.")
    book = load_workbook(template)
    for sheet in ("descrizione_controlli", "riepilogo", "record_da_verificare"):
        if sheet not in book.sheetnames:
            raise ValueError(f"Foglio {sheet!r} assente nel modello {template}")
    for cell, value in testi_descrizione(dati).items():
        book["descrizione_controlli"][cell] = value
    s = book["riepilogo"]
    s["A1"] = f"Riepilogo controlli - Regione {dati['regione']}"
    for row, key in ((5,"n_record"),(6,"n_perimetrazione"),(7,"n_reali"),(8,"n_convenzionali")):
        s[f"B{row}"] = dati[key]
    s["A5"] = "Procedimenti controllati" if dati["n_record"] == dati["n_id_distinti"] else "Record controllati"
    if dati["n_tipo_non_disponibile"]:
        s["A9"], s["B9"] = "Record con tipo di coordinate non disponibile", dati["n_tipo_non_disponibile"]
    else:
        s["A9"], s["B9"] = None, None
    for row, metric in enumerate(dati["metriche"], 13):
        s[f"A{row}"], s[f"B{row}"] = metric["indicatore"], metric["n"]
        s[f"C{row}"] = f'=IF($B$5=0,"",B{row}/$B$5)'
    s["A19"], s["B19"] = dati["indicatore_centroide"], dati["n_centroide"]
    for col in "AB":
        s[f"{col}19"]._style = copy(s[f"{col}17"]._style)
    for row, label, key in (
        (20,"Procedimenti con almeno una criticità","n_critici"),
        (21,"Con errori sia di comune sia di perimetrazione","n_entrambi"),
        (22,"Casi OK recuperati tramite comuni secondari","n_recuperati"),
        (23,"Record riportati nell'elenco","n_elencati"),
    ):
        s[f"A{row}"], s[f"B{row}"] = label, dati[key]
        s[f"C{row}"] = f'=IF($B$5=0,"",B{row}/$B$5)'
    # La riga aggiuntiva è utile soltanto quando esistono esiti non spaziali.
    if dati["n_altre_criticita"]:
        s["A24"], s["B24"] = "Record con altre criticità", dati["n_altre_criticita"]
        s["C24"] = '=IF($B$5=0,"",B24/$B$5)'
        for j in range(1, 4):
            s.cell(24,j)._style = copy(s.cell(23,j)._style)
    else:
        for cell in s[24]:
            cell.value = None
    ws = book["record_da_verificare"]
    ultima_colonna = len(dati["colonne"])
    lettera_centroide = get_column_letter(ultima_colonna)
    for row in range(1, 5):
        cell = ws.cell(row, ultima_colonna)
        cell._style = copy(ws.cell(row, ultima_colonna - 1)._style)
        if row >= 3:
            cell.number_format = "General"
            alignment = copy(cell.alignment)
            alignment.horizontal = "center"
            cell.alignment = alignment
    ws.column_dimensions[lettera_centroide].width = 37
    ws["B2"] = dati["descrizioni_colonne"][1]
    ws.cell(2, ultima_colonna, dati["descrizioni_colonne"][-1])
    styles = [[copy(c._style) for c in ws[row]] for row in (3,4)]
    if ws.max_row >= 3:
        ws.delete_rows(3, ws.max_row - 2)
    for j, field in enumerate(dati["colonne"], 1):
        ws.cell(1, j, field)
    for i, values in enumerate(dati["record"], 3):
        for j, value in enumerate(values, 1):
            cell = ws.cell(i, j)
            cell._style = copy(styles[(i-3)%2][j-1])
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"
            if j in (6,7):
                cell.number_format = "0.0"
        max_lines = max((math.ceil(len(str(v or "")) / max(8, ws.column_dimensions[ws.cell(1,j).column_letter].width - 2)) for j,v in enumerate(values,1)), default=1)
        ws.row_dimensions[i].height = max(24, min(120, 15 * max_lines + 6))
    ws.freeze_panes = "B3"
    area_elenco = f"A1:{lettera_centroide}{max(3, len(dati['record'])+2)}"
    if ws.tables:
        for table in ws.tables.values():
            if len(table.tableColumns) < ultima_colonna:
                table.tableColumns.append(TableColumn(
                    id=ultima_colonna, name=dati["colonne"][-1]
                ))
            table.ref = area_elenco
            if table.autoFilter is not None:
                table.autoFilter.ref = area_elenco
        ws.auto_filter.ref = None
    else:
        ws.auto_filter.ref = area_elenco
    ws.print_title_rows = "1:2"
    ws.conditional_formatting._cf_rules.clear()
    area = f"E3:E{max(3,len(dati['record'])+2)}"
    for formula, fill in (
        ('ISNUMBER(SEARCH("LONTANO",E3))', 'FFC7CE'),
        ('AND(ISNUMBER(SEARCH("VICINO",E3)),NOT(ISNUMBER(SEARCH("LONTANO",E3))))', 'FFEB9C'),
        ('E3="OK_COMUNE_SECONDARIO"', 'E2F0D9'),
    ):
        ws.conditional_formatting.add(area, FormulaRule(formula=[formula], fill=PatternFill("solid", fgColor=fill), stopIfTrue=True))
    book.calculation = CalcProperties(fullCalcOnLoad=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".xlsx", prefix=".report_", dir=path.parent)
    os.close(fd)
    try:
        book.save(temp)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return path
