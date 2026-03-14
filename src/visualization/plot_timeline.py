"""
Mission timeline (Gantt-style) chart.

Two sections on a shared time axis:
  - Ground-station access windows  →  horizontal bars per station
  - Orbital events                 →  diamond markers per event type
"""

from typing import List, Dict, Any
import plotly.graph_objects as go


_ACCESS_COLORS = [
    "#4da6ff", "#66ccff", "#88dd88", "#ffdd44",
    "#ff9955", "#ff88cc", "#aaddff", "#ffaa44",
]

_EVENT_COLORS: Dict[str, str] = {
    "Ascending Node":  "#4da6ff",
    "Descending Node": "#66aaff",
    "Apoapsis":        "#ff9955",
    "Periapsis":       "#ffdd44",
    "Umbra Entry":     "#888888",
    "Umbra Exit":      "#bbbbbb",
    "Penumbra Entry":  "#666677",
    "Penumbra Exit":   "#9999aa",
    "Eclipse Change":  "#aaaaaa",
}


def make_timeline_chart(
    events: List[Dict[str, Any]],
    access_windows: List[Dict[str, Any]],
    theme: dict,
) -> go.Figure:
    """
    Gantt-style mission timeline figure.

    Access windows are drawn as horizontal bars (AOS → LOS) grouped by station.
    Orbital events are drawn as diamond markers at their elapsed time.
    X axis: elapsed time [hours].
    """
    accent  = theme.get("accent_color",  "#cc0000")
    text_c  = theme.get("text_color",    "#ffffff")
    grid_c  = theme.get("grid_color",    "#2a2a2a")
    bg      = theme.get("bg_color",      "#0a0a0a")
    plot_bg = theme.get("plot_bg",       "#111111")

    fig = go.Figure()

    # ── Access windows ─────────────────────────────────────────────────
    stations = sorted({w["gs_name"] for w in access_windows}) if access_windows else []
    for si, station in enumerate(stations):
        color = _ACCESS_COLORS[si % len(_ACCESS_COLORS)]
        wins  = [w for w in access_windows if w["gs_name"] == station]
        bases  = [w["aos_sec"] / 3600 for w in wins]
        widths = [(w["los_sec"] - w["aos_sec"]) / 3600 for w in wins]
        cdata  = [
            [w.get("aos_utc", ""), w.get("los_utc", ""),
             w.get("duration_sec", 0) / 60, w.get("max_elevation_deg", 0)]
            for w in wins
        ]
        fig.add_trace(go.Bar(
            x=widths,
            y=[station] * len(wins),
            base=bases,
            orientation="h",
            marker=dict(color=color, opacity=0.85, line=dict(width=0)),
            name=station,
            legendgroup=station,
            customdata=cdata,
            hovertemplate=(
                f"<b>{station}</b><br>"
                "AOS: %{customdata[0]}<br>"
                "LOS: %{customdata[1]}<br>"
                "Duration: %{customdata[2]:.1f} min<br>"
                "Max El: %{customdata[3]:.1f}°<extra></extra>"
            ),
        ))

    # ── Orbital events ─────────────────────────────────────────────────
    event_types = sorted({e["event_type"] for e in events}) if events else []
    for etype in event_types:
        color = _EVENT_COLORS.get(etype, accent)
        evs   = [e for e in events if e["event_type"] == etype]
        x_vals = [e["time_sec"] / 3600 for e in evs]
        cdata  = [[e.get("utc_str", ""), e.get("description", "")] for e in evs]
        fig.add_trace(go.Scatter(
            x=x_vals,
            y=[etype] * len(x_vals),
            mode="markers",
            marker=dict(
                color=color, size=10, symbol="diamond",
                line=dict(width=0.5, color="#ffffff"),
            ),
            name=etype,
            legendgroup=etype,
            customdata=cdata,
            hovertemplate=(
                f"<b>{etype}</b><br>"
                "%{customdata[0]}<br>"
                "%{customdata[1]}<extra></extra>"
            ),
        ))

    n_rows = len(stations) + len(event_types)
    height = max(300, n_rows * 36 + 160)

    fig.update_layout(
        barmode="overlay",
        paper_bgcolor=bg,
        plot_bgcolor=plot_bg,
        font=dict(color=text_c),
        title=dict(
            text="Mission Timeline",
            font=dict(size=16, color=accent),
            x=0.5, xanchor="center",
        ),
        xaxis=dict(
            title="Elapsed Time [h]",
            title_font=dict(size=11, color=text_c),
            tickfont=dict(size=9, color=text_c),
            gridcolor=grid_c,
            zeroline=False,
        ),
        yaxis=dict(
            tickfont=dict(size=10, color=text_c),
            gridcolor=grid_c,
            automargin=True,
        ),
        legend=dict(
            font=dict(color=text_c, size=9),
            bgcolor=bg,
            bordercolor=grid_c,
            borderwidth=1,
        ),
        showlegend=True,
        height=height,
        margin=dict(l=20, r=20, t=50, b=50),
    )
    return fig
