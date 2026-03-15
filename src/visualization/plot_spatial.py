"""
Spatial visualization: 3D orbit and 2D ground track.

make_3d_orbit()      – static Plotly figure (no frames)
make_3d_orbit_html() – complete HTML page with fast custom-JS animation.
                       Uses Plotly.update() per frame instead of Plotly.animate(),
                       avoiding a full scene redraw on every tick (~5-10× faster).
make_ground_track()  – 2D Plotly geo-scatter figure
"""

import json
from typing import Optional, Dict, Any, List
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

_EARTH_RADIUS    = 6378.137  # km
_EARTH_MESH      = 36        # sphere resolution (36×18 ≈ 4× fewer verts than 72×36)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _plotly_template(theme: dict) -> dict:
    return dict(
        paper_bgcolor=theme.get("bg_color",  "#0a0a0a"),
        plot_bgcolor =theme.get("plot_bg",   "#111111"),
        font=dict(color=theme.get("text_color", "#ffffff")),
    )


def _eci_axis_traces(axis_len: float) -> List[Any]:
    """
    Scatter3d shafts + Cone arrowheads + text labels for the ECI frame.

    X (red)   → vernal equinox
    Y (green) → 90° from X in equatorial plane
    Z (blue)  → North Pole
    """
    axes = [
        ("X", [axis_len, 0, 0],        "#ff4444", "ECI X (Vernal Equinox)"),
        ("Y", [0, axis_len, 0],        "#44dd44", "ECI Y"),
        ("Z", [0, 0, axis_len],        "#4488ff", "ECI Z (North Pole)"),
    ]
    cone_frac  = 0.10   # arrowhead = 10 % of full axis length
    shaft_frac = 0.90   # shaft ends at 90 %

    traces: List[Any] = []
    for short_lbl, tip, color, legend_lbl in axes:
        tx, ty, tz = tip
        ux, uy, uz = tx / axis_len, ty / axis_len, tz / axis_len

        traces.append(go.Scatter3d(
            x=[0, tx * shaft_frac], y=[0, ty * shaft_frac], z=[0, tz * shaft_frac],
            mode="lines",
            line=dict(color=color, width=4),
            name=legend_lbl,
            legendgroup="ECI Frame",
            legendgrouptitle=dict(text="ECI Frame") if short_lbl == "X" else None,
            showlegend=True,
            hoverinfo="skip",
        ))
        traces.append(go.Cone(
            x=[tx], y=[ty], z=[tz],
            u=[ux * axis_len * cone_frac],
            v=[uy * axis_len * cone_frac],
            w=[uz * axis_len * cone_frac],
            colorscale=[[0, color], [1, color]],
            showscale=False,
            sizemode="absolute",
            sizeref=1,
            anchor="tip",
            legendgroup="ECI Frame",
            showlegend=False,
            hoverinfo="skip",
        ))
        traces.append(go.Scatter3d(
            x=[tx * 1.08], y=[ty * 1.08], z=[tz * 1.08],
            mode="text",
            text=[short_lbl],
            textfont=dict(color=color, size=13),
            legendgroup="ECI Frame",
            showlegend=False,
            hoverinfo="skip",
        ))
    return traces


def _build_static_figure(
    df: pd.DataFrame,
    theme: dict,
    maneuver_times: Optional[List[float]],
) -> tuple:
    """
    Build the static Plotly figure and return (fig, sat_trace_idx, initial_annotation).
    The satellite marker is placed at t=0; no animation frames are embedded.
    """
    accent = theme.get("accent_color",  "#cc0000")
    surf   = theme.get("surface_color", "#1a1a1a")
    grid   = theme.get("grid_color",    "#2a2a2a")
    text_c = theme.get("text_color",    "#ffffff")
    tmpl   = _plotly_template(theme)

    # Earth sphere (lighter mesh)
    u = np.linspace(0, 2 * np.pi, _EARTH_MESH)
    v = np.linspace(0, np.pi,     _EARTH_MESH // 2)
    ex = _EARTH_RADIUS * np.outer(np.cos(u), np.sin(v))
    ey = _EARTH_RADIUS * np.outer(np.sin(u), np.sin(v))
    ez = _EARTH_RADIUS * np.outer(np.ones_like(u), np.cos(v))

    traces: List[Any] = [
        go.Surface(
            x=ex, y=ey, z=ez,
            colorscale=[[0, "#1a3a5c"], [1, "#2a6ab0"]],
            showscale=False, opacity=0.6,
            name="Earth", hoverinfo="skip",
        )
    ]

    # ECI axes
    orbit_radius = float(df[["x", "y", "z"]].pow(2).sum(axis=1).pow(0.5).max())
    traces.extend(_eci_axis_traces(orbit_radius * 1.30))

    # Orbit track – contiguous eclipse segments
    eclipse_colors = {0: "#f0c040", 1: "#a0a0ff", 2: "#606060"}
    eclipse_labels = {0: "Sunlit",  1: "Penumbra", 2: "Umbra"}
    legend_shown   = {0: False, 1: False, 2: False}

    ecl_vals   = df["eclipse"].values
    change_idx = np.where(np.diff(ecl_vals) != 0)[0] + 1
    seg_starts = np.concatenate([[0], change_idx])
    seg_ends   = np.concatenate([change_idx, [len(df)]])

    for start, end in zip(seg_starts, seg_ends):
        seg   = df.iloc[start:end]
        state = int(ecl_vals[start])
        show  = not legend_shown[state]
        legend_shown[state] = True
        traces.append(go.Scatter3d(
            x=seg["x"], y=seg["y"], z=seg["z"],
            mode="lines",
            line=dict(color=eclipse_colors[state], width=2),
            name=eclipse_labels[state],
            legendgroup=eclipse_labels[state],
            showlegend=show,
            hovertemplate=(
                "t=%{customdata[0]:.0f} s<br>"
                "alt=%{customdata[1]:.1f} km<extra></extra>"
            ),
            customdata=np.column_stack([seg["elapsed_sec"], seg["alt"]]),
        ))

    # Maneuver markers
    if maneuver_times:
        for mt in maneuver_times:
            row = df.iloc[(df["elapsed_sec"] - mt).abs().argsort()[:1]]
            if not row.empty:
                traces.append(go.Scatter3d(
                    x=row["x"], y=row["y"], z=row["z"],
                    mode="markers",
                    marker=dict(color=accent, size=6, symbol="diamond"),
                    name="Maneuver",
                    hovertemplate="Maneuver<br>t=%{customdata:.0f} s<extra></extra>",
                    customdata=row["elapsed_sec"],
                ))

    # Start / End markers
    for label, idx, sym in [("Start", 0, "circle"), ("End", -1, "square")]:
        row = df.iloc[[idx]]
        traces.append(go.Scatter3d(
            x=row["x"], y=row["y"], z=row["z"],
            mode="markers",
            marker=dict(color=accent, size=5, symbol=sym),
            name=label,
        ))

    # Satellite marker (static at t=0; JS will update it)
    sat_trace_idx = len(traces)
    r0 = df.iloc[0]
    traces.append(go.Scatter3d(
        x=[float(r0["x"])], y=[float(r0["y"])], z=[float(r0["z"])],
        mode="markers",
        marker=dict(size=10, color=accent, symbol="circle",
                    line=dict(color="#ffffff", width=1)),
        name="Satellite",
        hoverinfo="skip",
    ))

    # Initial state annotation
    ecl_lbl = {0: "Sunlit", 1: "Penumbra", 2: "Umbra"}.get(int(r0["eclipse"]), "?")
    initial_ann = dict(
        xref="paper", yref="paper",
        x=0.01, y=0.99, xanchor="left", yanchor="top",
        text=(
            f"<b>0.000 h</b>  (0 s)<br>"
            f"Alt {r0['alt']:.1f} km<br>"
            f"Lat {r0['lat']:.2f}°  Lon {r0['lon']:.2f}°<br>"
            f"β = {r0['beta_angle']:.1f}°  |  {ecl_lbl}"
        ),
        font=dict(color=text_c, size=11),
        bgcolor=surf, bordercolor=accent, borderwidth=1, borderpad=5,
        showarrow=False,
    )

    ax_style = dict(
        backgroundcolor=tmpl["paper_bgcolor"],
        gridcolor=grid, showbackground=True,
        zerolinecolor=grid,
        tickfont=dict(color=text_c, size=9),
    )

    fig = go.Figure(data=traces)
    fig.update_layout(
        **tmpl,
        title=dict(text="3D Orbit", font=dict(size=16, color=accent),
                   x=0.5, xanchor="center"),
        scene=dict(
            xaxis=dict(**ax_style, title="X [km]"),
            yaxis=dict(**ax_style, title="Y [km]"),
            zaxis=dict(**ax_style, title="Z [km]"),
            aspectmode="data",
        ),
        legend=dict(bgcolor=surf, bordercolor=grid, borderwidth=1,
                    font=dict(color=text_c, size=10), x=1.0, y=0.85),
        annotations=[initial_ann],
        margin=dict(l=0, r=10, t=50, b=10),
    )
    return fig, sat_trace_idx, initial_ann


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def make_3d_orbit(
    df: pd.DataFrame,
    theme: dict,
    maneuver_times: Optional[List[float]] = None,
    events: Optional[List[Dict[str, Any]]] = None,
) -> go.Figure:
    """Return a static Plotly 3D orbit figure (no animation frames)."""
    fig, _, _ = _build_static_figure(df, theme, maneuver_times)
    return fig


def make_3d_orbit_html(
    df: pd.DataFrame,
    theme: dict,
    maneuver_times: Optional[List[float]] = None,
    events: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Return a complete HTML page with fast custom-JS animation.

    Instead of Plotly's built-in frame system (full scene redraw per tick),
    this uses Plotly.update() driven by requestAnimationFrame.  Only the
    satellite trace and the info annotation are touched each tick – all other
    geometry stays untouched in the WebGL buffer.

    The satellite position data is embedded as a compact Float32 JS array
    (all propagation steps; ~9 numbers × ~1441 points ≈ 13 KB).
    """
    accent = theme.get("accent_color",  "#cc0000")
    surf   = theme.get("surface_color", "#1a1a1a")
    text_c = theme.get("text_color",    "#ffffff")
    border = theme.get("border_color",  "#3a3a3a")

    fig, sat_trace_idx, _ = _build_static_figure(df, theme, maneuver_times)

    # Compact animation data – all rows (no subsampling needed since the
    # JS loop handles frame-rate via requestAnimationFrame throttling).
    # Each entry: [x, y, z, elapsed_sec, alt, lat, lon, beta_angle, eclipse]
    anim_data = [
        [
            round(float(r.x),          2),
            round(float(r.y),          2),
            round(float(r.z),          2),
            round(float(r.elapsed_sec),0),
            round(float(r.alt),        1),
            round(float(r.lat),        3),
            round(float(r.lon),        3),
            round(float(r.beta_angle), 2),
            int(r.eclipse),
        ]
        for r in df.itertuples(index=False)
    ]

    div_id   = "orbit-3d-div"
    base_html = pio.to_html(
        fig,
        include_plotlyjs="cdn",
        full_html=True,
        div_id=div_id,
        config={"displayModeBar": True, "scrollZoom": True},
    )

    # Unix epoch milliseconds for the simulation start (used in JS Date)
    # JD 2440587.5 == 1970-01-01 00:00:00 UTC
    epoch_unix_ms = (float(df["epoch_jd"].iloc[0]) - 2440587.5) * 86400.0 * 1000.0

    n_frames = len(anim_data)
    inject = f"""
<style>
#oab-bar {{
    position: fixed; bottom: 0; left: 0; right: 0;
    display: flex; align-items: center; gap: 8px;
    background: rgba(22,22,22,0.96);
    border-top: 1px solid {border};
    padding: 6px 14px;
    z-index: 9999;
    font-family: "Segoe UI", sans-serif;
    font-size: 12px; color: {text_c};
    box-sizing: border-box;
}}
.oab-btn {{
    background: {accent}; color: #fff; border: none;
    border-radius: 4px; padding: 4px 12px;
    cursor: pointer; font-size: 15px; flex-shrink: 0;
}}
.oab-btn:hover {{ filter: brightness(1.25); }}
#oab-slider {{
    flex: 1; accent-color: {accent};
    cursor: pointer; height: 4px; min-width: 0;
}}
#oab-label  {{ min-width: 180px; text-align: right; flex-shrink: 0; font-size: 11px; }}
#oab-speed  {{
    background: {surf}; color: {text_c};
    border: 1px solid {border}; border-radius: 3px;
    padding: 2px 4px; font-size: 11px; flex-shrink: 0;
}}
.oab-lbl {{ font-size: 11px; color: #888; flex-shrink: 0; }}
</style>

<div id="oab-bar">
  <button class="oab-btn" id="oab-play" onclick="oabToggle()">&#9654;</button>
  <input  type="range" id="oab-slider"
          min="0" max="{n_frames - 1}" value="0"
          oninput="oabSeek(parseInt(this.value))">
  <span  id="oab-label">0.000 h</span>
  <span  class="oab-lbl">Speed</span>
  <select id="oab-speed" onchange="oabSetSpeed(this.value)">
    <option value="1">1&times;</option>
    <option value="2">2&times;</option>
    <option value="5" selected>5&times;</option>
    <option value="10">10&times;</option>
    <option value="30">30&times;</option>
  </select>
</div>

<script>
(function() {{
    /* ---- data ---- */
    const DATA       = {json.dumps(anim_data, separators=(',', ':'))};
    const N          = DATA.length;
    const SAT        = {sat_trace_idx};   /* satellite trace index in the figure */
    const DIV        = document.getElementById('{div_id}');
    const ECLS       = ['Sunlit', 'Penumbra', 'Umbra'];
    const EPOCH_MS   = {epoch_unix_ms};   /* simulation start as Unix ms          */

    let idx = 0, playing = false, raf = null, lastTs = 0;
    let speed  = 5;          /* data-points to advance per rendered frame  */
    const INTERVAL = 33;     /* target frame interval in ms (~30 FPS)       */

    /* Convert elapsed seconds to a UTC string */
    function toUTC(elapsed_sec) {{
        const d = new Date(EPOCH_MS + elapsed_sec * 1000);
        return d.getUTCFullYear()
            + '-' + String(d.getUTCMonth()+1).padStart(2,'0')
            + '-' + String(d.getUTCDate()).padStart(2,'0')
            + ' ' + String(d.getUTCHours()).padStart(2,'0')
            + ':' + String(d.getUTCMinutes()).padStart(2,'0')
            + ':' + String(d.getUTCSeconds()).padStart(2,'0')
            + ' UTC';
    }}

    /* ---- render one frame ---- */
    function render(i) {{
        const d = DATA[i];
        const tH  = (d[3] / 3600).toFixed(3);
        const utc = toUTC(d[3]);
        const info = '<b>' + utc + '</b><br>'
            + 'Elapsed ' + tH + ' h  (' + d[3].toFixed(0) + ' s)<br>'
            + 'Alt '   + d[4].toFixed(1) + ' km<br>'
            + 'Lat '   + d[5].toFixed(2) + '\u00b0  Lon ' + d[6].toFixed(2) + '\u00b0<br>'
            + '\u03b2 = ' + d[7].toFixed(1) + '\u00b0  |  ' + (ECLS[d[8]] || '?');

        /* Plotly.update = restyle + relayout in one call, single redraw */
        Plotly.update(DIV,
            {{ x: [[d[0]]], y: [[d[1]]], z: [[d[2]]] }},
            {{ 'annotations[0].text': info }},
            [SAT]
        );
        document.getElementById('oab-slider').value = i;
        document.getElementById('oab-label').textContent = utc;
    }}

    /* ---- animation loop (requestAnimationFrame throttled to INTERVAL) ---- */
    function loop(ts) {{
        if (!playing) return;
        if (ts - lastTs >= INTERVAL) {{
            idx = (idx + speed) % N;
            render(idx);
            lastTs = ts;
        }}
        raf = requestAnimationFrame(loop);
    }}

    /* ---- controls ---- */
    window.oabToggle = function() {{
        if (playing) {{
            playing = false;
            if (raf) {{ cancelAnimationFrame(raf); raf = null; }}
            document.getElementById('oab-play').innerHTML = '&#9654;';
        }} else {{
            playing = true; lastTs = 0;
            document.getElementById('oab-play').innerHTML = '&#9646;&#9646;';
            raf = requestAnimationFrame(loop);
        }}
    }};
    window.oabSeek     = function(i)  {{ idx = i; render(i); }};
    window.oabSetSpeed = function(v)  {{ speed = parseInt(v); }};

    /* ---- init: render frame 0 once Plotly is ready ---- */
    var checkReady = setInterval(function() {{
        if (DIV && DIV.data) {{ clearInterval(checkReady); render(0); }}
    }}, 100);
}})();
</script>
"""

    return base_html.replace("</body>", inject + "\n</body>")


def make_ground_track(
    df: pd.DataFrame,
    theme: dict,
    ground_stations: Optional[List[Dict[str, Any]]] = None,
) -> go.Figure:
    """Create a 2D ground track plot (static figure, no animation)."""
    accent = theme.get("accent_color", "#cc0000")
    tmpl   = _plotly_template(theme)

    eclipse_labels = {0: "Sunlit", 1: "Penumbra", 2: "Umbra"}
    eclipse_colors = {0: "#f0c040", 1: "#a0a0ff", 2: "#606060"}

    traces: List[Any] = []
    for state, color in eclipse_colors.items():
        mask = df["eclipse"] == state
        if not mask.any():
            continue
        seg = df[mask]
        traces.append(go.Scattergeo(
            lat=seg["lat"], lon=seg["lon"],
            mode="markers",
            marker=dict(size=2, color=color, opacity=0.8),
            name=eclipse_labels[state],
            hovertemplate=(
                "lat=%{lat:.2f}°  lon=%{lon:.2f}°<br>"
                "alt=%{customdata:.1f} km<extra></extra>"
            ),
            customdata=seg["alt"],
        ))

    if ground_stations:
        traces.append(go.Scattergeo(
            lat=[gs["lat"]          for gs in ground_stations],
            lon=[gs["lon"]          for gs in ground_stations],
            mode="markers+text",
            marker=dict(size=10, color=accent, symbol="triangle-up"),
            text=[gs.get("name","GS") for gs in ground_stations],
            textposition="top center",
            textfont=dict(color=accent, size=10),
            name="Ground Stations",
            hovertemplate="%{text}<br>lat=%{lat:.2f}°  lon=%{lon:.2f}°<extra></extra>",
        ))

    fig = go.Figure(data=traces)
    fig.update_layout(
        **tmpl,
        title=dict(text="Ground Track", font=dict(size=16, color=accent)),
        geo=dict(
            showland=True,       landcolor="#1e2a3a",
            showocean=True,      oceancolor="#0d1a2a",
            showcoastlines=True, coastlinecolor="#405060",
            showlakes=False,
            showcountries=True,  countrycolor="#304050",
            bgcolor=tmpl["plot_bgcolor"],
            projection_type="natural earth",
        ),
        legend=dict(
            bgcolor=theme.get("surface_color", "#1a1a1a"),
            bordercolor=theme.get("grid_color", "#2a2a2a"),
            borderwidth=1,
            font=dict(color=theme.get("text_color", "#fff"), size=10),
        ),
        margin=dict(l=0, r=0, t=40, b=0),
    )
    return fig


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def make_ground_track_html(
    df: pd.DataFrame,
    theme: dict,
    ground_stations: Optional[List[Dict[str, Any]]] = None,
    hazard_areas: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Animated ground track page.

    Background orbit traces are drawn from *df* (already downsampled by the
    caller).  A separate satellite marker trace is updated each animation tick
    via Plotly.update() so the full scene is never redrawn.
    """
    accent = theme.get("accent_color", "#cc0000")
    surf   = theme.get("surface_color", "#1a1a1a")
    text_c = theme.get("text_color",    "#ffffff")
    border = theme.get("border_color",  "#3a3a3a")
    grid_c = theme.get("grid_color",    "#2a3a4a")
    tmpl   = _plotly_template(theme)

    eclipse_labels = {0: "Sunlit", 1: "Penumbra", 2: "Umbra"}
    eclipse_colors = {0: "#f0c040", 1: "#a0a0ff", 2: "#606060"}

    traces: List[Any] = []
    for state, color in eclipse_colors.items():
        mask = df["eclipse"] == state
        if not mask.any():
            continue
        seg = df[mask]
        traces.append(go.Scattergeo(
            lat=seg["lat"], lon=seg["lon"],
            mode="markers",
            marker=dict(size=2, color=color, opacity=0.8),
            name=eclipse_labels[state],
            hovertemplate=(
                "lat=%{lat:.2f}°  lon=%{lon:.2f}°<br>"
                "alt=%{customdata:.1f} km<extra></extra>"
            ),
            customdata=seg["alt"],
        ))

    # Hazard area polygons (filled).
    # Plotly Scattergeo fill="toself" fills the interior when vertices are in
    # *clockwise* geographic order.  We reverse the user-supplied vertex list
    # so the correct (smaller) region is always shaded.
    area_trace_indices: List[int] = []
    if hazard_areas:
        for area in hazard_areas:
            if not area.get("enabled", True):
                continue
            verts = area.get("vertices", [])
            if len(verts) < 3:
                continue
            color  = area.get("color", "#ff6600")
            rverts = list(reversed(verts))          # clockwise → fill inside
            lats   = [v[0] for v in rverts] + [rverts[0][0]]
            lons   = [v[1] for v in rverts] + [rverts[0][1]]
            area_trace_indices.append(len(traces))
            traces.append(go.Scattergeo(
                lat=lats, lon=lons,
                mode="lines",
                fill="toself",
                fillcolor=_hex_to_rgba(color, 0.18),
                line=dict(color=color, width=1),
                name=str(area.get("name", "Area")),
                hovertemplate=f"{area.get('name', 'Area')}<extra></extra>",
            ))

    if ground_stations:
        traces.append(go.Scattergeo(
            lat=[gs["lat"]          for gs in ground_stations],
            lon=[gs["lon"]          for gs in ground_stations],
            mode="markers+text",
            marker=dict(size=10, color=accent, symbol="triangle-up"),
            text=[gs.get("name","GS") for gs in ground_stations],
            textposition="top center",
            textfont=dict(color=accent, size=10),
            name="Ground Stations",
            hovertemplate="%{text}<br>lat=%{lat:.2f}°  lon=%{lon:.2f}°<extra></extra>",
        ))

    # Satellite marker (position updated by JS each tick)
    r0 = df.iloc[0]
    sat_trace_idx = len(traces)
    traces.append(go.Scattergeo(
        lat=[float(r0["lat"])], lon=[float(r0["lon"])],
        mode="markers",
        marker=dict(size=12, color=accent, symbol="star",
                    line=dict(color="#ffffff", width=1)),
        name="Satellite",
        hoverinfo="skip",
    ))

    div_id = "gt-div"
    fig = go.Figure(data=traces)
    fig.update_layout(
        **tmpl,
        title=dict(text="Ground Track", font=dict(size=16, color=accent),
                   x=0.5, xanchor="center"),
        geo=dict(
            showland=True,       landcolor="#1e2a3a",
            showocean=True,      oceancolor="#0d1a2a",
            showcoastlines=True, coastlinecolor="#405060",
            showlakes=False,
            showcountries=True,  countrycolor="#304050",
            bgcolor=tmpl["paper_bgcolor"],
            projection_type="natural earth",
            # Lat/lon graticule grid
            lataxis=dict(showgrid=True,  gridwidth=0.5, gridcolor=grid_c, dtick=30),
            lonaxis=dict(showgrid=True,  gridwidth=0.5, gridcolor=grid_c, dtick=30),
        ),
        legend=dict(
            bgcolor=surf, bordercolor=border, borderwidth=1,
            font=dict(color=text_c, size=10),
        ),
        margin=dict(l=0, r=0, t=40, b=40),
    )

    base_html = pio.to_html(
        fig,
        include_plotlyjs="cdn",
        full_html=True,
        div_id=div_id,
        config={"displayModeBar": True, "scrollZoom": True},
    )

    # Compact animation data: [elapsed_sec, lat, lon, alt, eclipse]
    anim_data = [
        [
            round(float(r.elapsed_sec), 0),
            round(float(r.lat),         4),
            round(float(r.lon),         4),
            round(float(r.alt),         1),
            int(r.eclipse),
        ]
        for r in df.itertuples(index=False)
    ]
    n_frames      = len(anim_data)
    epoch_unix_ms = (float(df["epoch_jd"].iloc[0]) - 2440587.5) * 86400.0 * 1000.0
    has_areas     = len(area_trace_indices) > 0

    # CSS for the areas toggle button – active = accent bg, inactive = dim
    areas_btn_css = (
        f"background:{accent}; color:#fff; border:none; border-radius:4px;"
        f" padding:3px 9px; cursor:pointer; font-size:11px; flex-shrink:0;"
    )

    inject = f"""
<style>
#gt-bar {{
    position: fixed; bottom: 0; left: 0; right: 0;
    display: flex; align-items: center; gap: 8px;
    background: rgba(22,22,22,0.96);
    border-top: 1px solid {border};
    padding: 6px 14px;
    z-index: 9999;
    font-family: "Segoe UI", sans-serif;
    font-size: 12px; color: {text_c};
    box-sizing: border-box;
}}
.gt-btn {{
    background: {accent}; color: #fff; border: none;
    border-radius: 4px; padding: 4px 12px;
    cursor: pointer; font-size: 15px; flex-shrink: 0;
}}
.gt-btn:hover {{ filter: brightness(1.25); }}
#gt-slider {{
    flex: 1; accent-color: {accent};
    cursor: pointer; height: 4px; min-width: 0;
}}
#gt-info {{
    min-width: 310px; text-align: right; flex-shrink: 0;
    font-size: 11px; line-height: 1.4;
}}
#gt-speed {{
    background: {surf}; color: {text_c};
    border: 1px solid {border}; border-radius: 3px;
    padding: 2px 4px; font-size: 11px; flex-shrink: 0;
}}
.gt-lbl {{ font-size: 11px; color: #888; flex-shrink: 0; }}
#gt-areas-btn {{
    {areas_btn_css}
}}
#gt-areas-btn.off {{
    background: #444; color: #aaa;
}}
</style>

<div id="gt-bar">
  <button class="gt-btn" id="gt-play" onclick="gtToggle()">&#9654;</button>
  <input  type="range" id="gt-slider"
          min="0" max="{n_frames - 1}" value="0"
          oninput="gtSeek(parseInt(this.value))">
  <span  class="gt-lbl">Speed</span>
  <select id="gt-speed" onchange="gtSetSpeed(this.value)">
    <option value="1">1&times;</option>
    <option value="2">2&times;</option>
    <option value="5" selected>5&times;</option>
    <option value="10">10&times;</option>
    <option value="30">30&times;</option>
  </select>
  {'<button id="gt-areas-btn" onclick="gtToggleAreas()" title="Show/hide hazard area highlights">Areas</button>' if has_areas else ''}
  <span  id="gt-info">—</span>
</div>

<script>
(function() {{
    const DATA        = {json.dumps(anim_data, separators=(',', ':'))};
    const N           = DATA.length;
    const SAT         = {sat_trace_idx};
    const AREA_IDX    = {json.dumps(area_trace_indices)};
    const DIV         = document.getElementById('{div_id}');
    const ECLS        = ['Sunlit', 'Penumbra', 'Umbra'];
    const EPOCH_MS    = {epoch_unix_ms};
    const INTERVAL    = 33;

    let idx = 0, playing = false, raf = null, lastTs = 0, speed = 5;
    let areasVisible  = true;

    function toUTC(elapsed_sec) {{
        const d = new Date(EPOCH_MS + elapsed_sec * 1000);
        return d.getUTCFullYear()
            + '-' + String(d.getUTCMonth()+1).padStart(2,'0')
            + '-' + String(d.getUTCDate()).padStart(2,'0')
            + ' ' + String(d.getUTCHours()).padStart(2,'0')
            + ':' + String(d.getUTCMinutes()).padStart(2,'0')
            + ':' + String(d.getUTCSeconds()).padStart(2,'0')
            + ' UTC';
    }}

    function render(i) {{
        const d   = DATA[i];
        const lat = d[1], lon = d[2], alt = d[3];
        const utc = toUTC(d[0]);

        Plotly.update(DIV,
            {{ lat: [[lat]], lon: [[lon]] }},
            {{}},
            [SAT]
        );

        document.getElementById('gt-slider').value = i;
        document.getElementById('gt-info').innerHTML =
            '<b>' + utc + '</b>&nbsp;&nbsp;'
            + 'Lat&nbsp;<b>' + lat.toFixed(3) + '\u00b0</b>&nbsp;&nbsp;'
            + 'Lon&nbsp;<b>' + lon.toFixed(3) + '\u00b0</b>&nbsp;&nbsp;'
            + 'Alt&nbsp;<b>' + alt.toFixed(1) + '&nbsp;km</b>&nbsp;&nbsp;'
            + '(' + (ECLS[d[4]] || '?') + ')';
    }}

    function loop(ts) {{
        if (!playing) return;
        if (ts - lastTs >= INTERVAL) {{
            idx = (idx + speed) % N;
            render(idx);
            lastTs = ts;
        }}
        raf = requestAnimationFrame(loop);
    }}

    window.gtToggle = function() {{
        if (playing) {{
            playing = false;
            if (raf) {{ cancelAnimationFrame(raf); raf = null; }}
            document.getElementById('gt-play').innerHTML = '&#9654;';
        }} else {{
            playing = true; lastTs = 0;
            document.getElementById('gt-play').innerHTML = '&#9646;&#9646;';
            raf = requestAnimationFrame(loop);
        }}
    }};
    window.gtSeek     = function(i) {{ idx = i; render(i); }};
    window.gtSetSpeed = function(v) {{ speed = parseInt(v); }};

    window.gtToggleAreas = function() {{
        if (!AREA_IDX.length) return;
        areasVisible = !areasVisible;
        Plotly.restyle(DIV, {{ visible: areasVisible }}, AREA_IDX);
        var btn = document.getElementById('gt-areas-btn');
        if (btn) btn.className = areasVisible ? '' : 'off';
    }};

    var checkReady = setInterval(function() {{
        if (DIV && DIV.data) {{ clearInterval(checkReady); render(0); }}
    }}, 100);
}})();
</script>
"""

    return base_html.replace("</body>", inject + "\n</body>")
