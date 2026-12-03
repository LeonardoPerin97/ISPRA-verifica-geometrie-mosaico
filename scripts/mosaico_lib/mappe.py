"""Mappe statiche e interattive con gli stessi dati usati dalla verifica."""

from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .controlli import carica_dati
from .util import id_completo, poligono_analisi, punto_valido


def seleziona_geometrie(proc, perim, comuni, ids):
    ids = [id_completo(x) for x in ids]
    p = proc[proc.id_procedi.isin(ids)].copy()
    if p.empty:
        raise ValueError(f"Procedimento non trovato nella fonte selezionata: {ids}")
    codes = set(
        x for col in ("comune_ist", "comune_i_1", "comune_i_2") for x in p[col].dropna()
    )
    c = comuni[comuni.istat_comu.isin(codes)].copy()
    c["ruolo"] = c.istat_comu.map(
        lambda x: "Comune principale" if x in set(p.comune_ist) else "Comune secondario"
    )
    return p, perim[perim.id_procedi.isin(ids)].copy(), c


def plot_procedimenti(proc, perim, comuni, ids):
    p, g, c = seleziona_geometrie(proc, perim, comuni, ids)
    fig, ax = plt.subplots(figsize=(10, 8))
    handles = []
    for role, color in (
        ("Comune principale", "#537D96"),
        ("Comune secondario", "#A68A46"),
    ):
        sel = c[c.ruolo.eq(role)].copy()
        sel["geometry"] = sel.geometry.map(lambda x: poligono_analisi(x)[0])
        if sel.geometry.notna().any():
            sel.plot(ax=ax, facecolor=color, edgecolor=color, alpha=0.18, linewidth=1)
            handles.append(Patch(color=color, alpha=0.3, label=role))
    valid_g = g.copy()
    valid_g["geometry"] = valid_g.geometry.map(lambda x: poligono_analisi(x)[0])
    if valid_g.geometry.notna().any():
        valid_g.plot(ax=ax, facecolor="#E7B54A", edgecolor="#9D7223", alpha=0.45)
        handles.append(Patch(color="#E7B54A", alpha=0.5, label="Perimetrazione"))
    points = p[p.geometry.map(punto_valido)]
    if not points.empty:
        points.plot(ax=ax, color="#B83939", markersize=50, zorder=5)
        handles.append(
            Line2D(
                [], [], marker="o", linestyle="", color="#B83939", label="Procedimento"
            )
        )
        for row in points.itertuples():
            ax.annotate(
                row.id_procedi,
                (row.geometry.x, row.geometry.y),
                xytext=(6, 6),
                textcoords="offset points",
                fontsize=8,
            )
    else:
        ax.text(
            0.02, 0.02, "Geometria del punto non disponibile", transform=ax.transAxes
        )
    if handles:
        ax.legend(handles=handles, loc="best")
    ax.set_title(" / ".join(ids))
    ax.set_xlabel(f"Est (m) — {proc.crs}")
    ax.set_ylabel("Nord (m)")
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.grid(alpha=0.15)
    fig.tight_layout()
    return fig


def plot_controllo_spaziale(cfg, id_procedi, fonte="mosaico"):
    return plot_procedimenti(*carica_dati(cfg, fonte), [id_procedi])


def mappa_interattiva(proc, perim, comuni, ids):
    import folium

    p, g, c = seleziona_geometrie(proc, perim, comuni, ids)
    frames = []
    for name, df, color in (("Comuni", c, "#537D96"), ("Perimetrazioni", g, "#D1A038")):
        df = df.copy()
        df["geometry"] = df.geometry.map(lambda x: poligono_analisi(x)[0])
        df = df[df.geometry.notna()].to_crs(4326)
        frames.append((name, df, color))
    valid_p = p[p.geometry.map(punto_valido)].to_crs(4326)
    bounds = []
    m = folium.Map(tiles=None, location=[42, 12], zoom_start=6)
    folium.TileLayer("OpenStreetMap", name="Sfondo OpenStreetMap").add_to(m)
    for name, df, color in frames:
        if not df.empty:
            folium.GeoJson(
                df[["geometry"]].to_json(),
                name=name,
                style_function=lambda feature, color=color: {
                    "color": color,
                    "fillColor": color,
                    "weight": 2,
                    "fillOpacity": 0.15,
                },
            ).add_to(m)
            bounds.append(df.total_bounds)
    group = folium.FeatureGroup(name="Punti dei procedimenti")
    for row in valid_p.itertuples():
        folium.CircleMarker(
            [row.geometry.y, row.geometry.x],
            radius=5,
            color="#B83939",
            fill=True,
            tooltip=str(row.id_procedi),
        ).add_to(group)
    group.add_to(m)
    if not valid_p.empty:
        bounds.append(valid_p.total_bounds)
    if bounds:
        m.fit_bounds(
            [
                [min(b[1] for b in bounds), min(b[0] for b in bounds)],
                [max(b[3] for b in bounds), max(b[2] for b in bounds)],
            ],
            max_zoom=17,
        )
    folium.LayerControl().add_to(m)
    return m
