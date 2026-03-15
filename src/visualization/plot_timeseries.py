"""
Time-series visualization: orbital elements, altitude, beta angle, eclipse.
"""

from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def _jd_to_utc(jd_series: pd.Series) -> pd.Series:
    """Convert a Julian-date Series to UTC datetime (timezone-aware)."""
    return pd.to_datetime(
        (jd_series - 2440587.5) * 86400.0, unit="s", utc=True
    )


def make_timeseries_plots(
    df: pd.DataFrame,
    theme: dict,
    maneuver_times: Optional[List[float]] = None,
) -> go.Figure:
    """
    Multi-subplot time-series figure.

    Subplots (top to bottom):
        1. Altitude [km]
        2. Semi-major axis [km]
        3. Eccentricity
        4. Inclination [deg]
        5. Beta angle [deg]
        6. Eclipse state (0 / 1 / 2)
    """
    accent  = theme.get("accent_color",  "#cc0000")
    text_c  = theme.get("text_color",    "#ffffff")
    grid_c  = theme.get("grid_color",    "#2a2a2a")
    bg      = theme.get("bg_color",      "#0a0a0a")
    plot_bg = theme.get("plot_bg",       "#111111")

    t_utc = _jd_to_utc(df["epoch_jd"])

    subplot_specs = [
        ("Altitude",        "alt",        "km",    "#4da6ff"),
        ("Semi-major Axis", "sma",        "km",    "#66ccff"),
        ("Eccentricity",    "ecc",        "",      "#ff9955"),
        ("Inclination",     "inc",        "deg",   "#88dd88"),
        ("Beta Angle",      "beta_angle", "deg",   "#ffdd44"),
        ("Eclipse State",   "eclipse",    "0/1/2", "#aaaaaa"),
    ]
    n_rows      = len(subplot_specs)
    row_heights = [1.8, 1.5, 1.5, 1.5, 1.5, 1.0]

    fig = make_subplots(
        rows=n_rows, cols=1,
        shared_xaxes=True,
        row_heights=row_heights,
        vertical_spacing=0.03,
    )

    for row_i, (title, col, unit, color) in enumerate(subplot_specs, start=1):
        if col not in df.columns:
            continue
        if col == "eclipse":
            fig.add_trace(go.Scatter(
                x=t_utc, y=df[col],
                mode="lines",
                fill="tozeroy",
                fillcolor="rgba(80,80,120,0.4)",
                line=dict(color=color, width=1),
                name="Eclipse",
                hovertemplate="%{x|%Y-%m-%d %H:%M:%S}  state=%{y}<extra></extra>",
            ), row=row_i, col=1)
        else:
            fig.add_trace(go.Scatter(
                x=t_utc, y=df[col],
                mode="lines",
                line=dict(color=color, width=1.5),
                name=title,
                hovertemplate=f"%{{x|%Y-%m-%d %H:%M:%S}}  {title}=%{{y:.4g}} {unit}<extra></extra>",
            ), row=row_i, col=1)

        fig.update_yaxes(
            title_text=f"{title}" + (f" [{unit}]" if unit else ""),
            title_font=dict(size=10, color=text_c),
            tickfont=dict(size=9, color=text_c),
            gridcolor=grid_c,
            zeroline=False,
            row=row_i, col=1,
        )

    if maneuver_times:
        epoch_jd0 = float(df["epoch_jd"].iloc[0])
        for mt in maneuver_times:
            vline_utc = _jd_to_utc(pd.Series([epoch_jd0 + mt / 86400.0])).iloc[0]
            fig.add_vline(
                x=vline_utc,
                line=dict(color=accent, width=1.5, dash="dot"),
            )

    fig.update_xaxes(
        title_text="UTC",
        title_font=dict(size=11, color=text_c),
        tickfont=dict(size=9, color=text_c),
        tickformat="%Y-%m-%d\n%H:%M",
        gridcolor=grid_c,
        zeroline=False,
        row=n_rows, col=1,
    )

    fig.update_layout(
        paper_bgcolor=bg,
        plot_bgcolor=plot_bg,
        font=dict(color=text_c),
        title=dict(
            text="Orbital Parameters vs Time",
            font=dict(size=16, color=accent),
            x=0.5, xanchor="center",
        ),
        showlegend=False,
        height=950,
        margin=dict(l=70, r=20, t=50, b=20),
    )
    return fig


def make_keplerian_plot(df: pd.DataFrame, theme: dict) -> go.Figure:
    """Six-panel Keplerian element plots (SMA, ECC, INC, RAAN, AOP, TA)."""
    accent  = theme.get("accent_color",  "#cc0000")
    text_c  = theme.get("text_color",    "#ffffff")
    grid_c  = theme.get("grid_color",    "#2a2a2a")
    bg      = theme.get("bg_color",      "#0a0a0a")
    plot_bg = theme.get("plot_bg",       "#111111")

    t_utc = _jd_to_utc(df["epoch_jd"])

    elements = [
        ("SMA [km]",   "sma",  "#4da6ff"),
        ("ECC",        "ecc",  "#ff9955"),
        ("INC [deg]",  "inc",  "#88dd88"),
        ("RAAN [deg]", "raan", "#ffdd44"),
        ("AOP [deg]",  "aop",  "#ff88cc"),
        ("TA [deg]",   "ta",   "#aaddff"),
    ]

    fig = make_subplots(
        rows=3, cols=2,
        vertical_spacing=0.08,
        horizontal_spacing=0.10,
    )

    for idx, (ylabel, col, color) in enumerate(elements):
        r, c = divmod(idx, 2)
        if col not in df.columns:
            continue
        fig.add_trace(go.Scatter(
            x=t_utc, y=df[col],
            mode="lines",
            line=dict(color=color, width=1.5),
            name=ylabel,
            hovertemplate=f"%{{x|%Y-%m-%d %H:%M:%S}}  {ylabel}=%{{y:.4g}}<extra></extra>",
        ), row=r + 1, col=c + 1)
        fig.update_yaxes(
            title_text=ylabel,
            title_font=dict(size=10, color=text_c),
            tickfont=dict(size=9, color=text_c),
            gridcolor=grid_c,
            zeroline=False,
            row=r + 1, col=c + 1,
        )
        fig.update_xaxes(
            title_text="UTC" if r == 2 else "",
            tickfont=dict(size=8, color=text_c),
            tickformat="%Y-%m-%d\n%H:%M" if r == 2 else "%m-%d\n%H:%M",
            gridcolor=grid_c,
            zeroline=False,
            row=r + 1, col=c + 1,
        )

    fig.update_layout(
        paper_bgcolor=bg,
        plot_bgcolor=plot_bg,
        font=dict(color=text_c),
        title=dict(
            text="Keplerian Elements",
            font=dict(size=16, color=accent),
            x=0.5, xanchor="center",
        ),
        showlegend=False,
        height=750,
        margin=dict(l=60, r=20, t=50, b=20),
    )
    return fig
