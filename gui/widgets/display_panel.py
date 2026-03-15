"""
Display panel (right side of the main window).

Contains tabbed views:
  - 3D Orbit  (Three.js / WebGL via QWebEngineView — 60 FPS, hardware accelerated)
  - Ground Track (Plotly)
  - Time Series  (Plotly)
  - Keplerian Elements (Plotly)
  - Events / Access table
"""

import json
from typing import List, Dict, Any

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton,
    QTextEdit, QSizePolicy, QLineEdit, QComboBox, QSlider,
)

# ---------------------------------------------------------------------------
# Cartopy / Matplotlib ground track (preferred over Plotly Scattergeo)
# ---------------------------------------------------------------------------
try:
    # Import the Qt backend class directly – no matplotlib.use() needed.
    # matplotlib.use() raises if a backend is already set (which happens when
    # plotly or any other library touched matplotlib first), so avoid it here.
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigCanvas
    from matplotlib.figure import Figure
    import cartopy.crs as _ccrs
    import cartopy.feature as _cfeature
    _HAS_CARTOPY = True
except Exception as _cartopy_err:
    import logging as _log
    _log.getLogger(__name__).warning("Cartopy unavailable: %s", _cartopy_err)
    _HAS_CARTOPY = False

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    _HAS_WEBENGINE = True
except ImportError:
    _HAS_WEBENGINE = False


# ---------------------------------------------------------------------------
# Plotly helper
# ---------------------------------------------------------------------------

def _fig_to_html(fig: go.Figure) -> str:
    return pio.to_html(fig, include_plotlyjs="cdn", full_html=True,
                       config={"displayModeBar": True, "scrollZoom": True})


# ---------------------------------------------------------------------------
# Generic Plotly view
# ---------------------------------------------------------------------------

class PlotView(QWidget):
    """Renders a Plotly figure inside a QWebEngineView."""

    def __init__(self, placeholder_text: str = "No data yet."):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if _HAS_WEBENGINE:
            self._view = QWebEngineView()
            self._view.setSizePolicy(QSizePolicy.Policy.Expanding,
                                     QSizePolicy.Policy.Expanding)
            layout.addWidget(self._view)
            self._view.setHtml(
                f'<html><body style="margin:0;background:#111;display:flex;'
                f'align-items:center;justify-content:center;height:100vh;">'
                f'<p style="color:#555;font-family:Segoe UI;font-size:14px;">'
                f'{placeholder_text}</p></body></html>'
            )
        else:
            lbl = QLabel(
                "⚠  PySide6-WebEngine not installed.\n\n"
                "pip install PySide6-WebEngine\n\n" + placeholder_text
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color:#888; font-size:13px;")
            layout.addWidget(lbl)
            self._view = None

    def show_figure(self, fig: go.Figure):
        if self._view:
            self._view.setHtml(_fig_to_html(fig))

    def show_html(self, html: str):
        if self._view:
            self._view.setHtml(html)


# ---------------------------------------------------------------------------
# Cartopy ground-track view
# ---------------------------------------------------------------------------

class CartopyGroundTrackView(QWidget):
    """
    Ground track rendered with Cartopy+Matplotlib embedded directly in Qt.

    Architecture
    ────────────
    • The static map (land, ocean, coastlines, gridlines, orbit scatter,
      hazard-area polygons, ground stations) is drawn once per propagation run.
    • The satellite marker uses ``animated=True`` so it is excluded from the
      static render; per-frame updates use Matplotlib blitting
      (restore_region → draw_artist → blit) which only touches a single artist,
      giving smooth 30 FPS without redrawing the whole map.
    • On area-visibility toggle the background is simply redrawn and saved again.
    """

    _SPEEDS = [1, 2, 5, 10, 30, 100]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        if not _HAS_CARTOPY:
            lbl = QLabel(
                "Cartopy is not installed.\n\n"
                "pip install cartopy\n\n"
                "Restart the application after installing."
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color:#888; font-size:13px;")
            layout.addWidget(lbl)
            self._ready = False
            return

        self._ready = True

        # ── Controls bar ──────────────────────────────────────────────
        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(8, 3, 8, 3)
        ctrl.setSpacing(8)

        self._btn_play = QPushButton("▶")
        self._btn_play.setFixedSize(32, 26)
        self._btn_play.clicked.connect(self._toggle_play)
        ctrl.addWidget(self._btn_play)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 0)
        self._slider.sliderMoved.connect(self._seek)
        ctrl.addWidget(self._slider, 1)

        ctrl.addWidget(QLabel("Speed:"))
        self._speed_cb = QComboBox()
        for v in ["1×", "2×", "5×", "10×", "30×", "100×"]:
            self._speed_cb.addItem(v)
        self._speed_cb.setCurrentIndex(2)
        self._speed_cb.setFixedWidth(62)
        self._speed_cb.currentIndexChanged.connect(
            lambda i: setattr(self, "_speed", self._SPEEDS[i])
        )
        ctrl.addWidget(self._speed_cb)

        self._areas_btn = QPushButton("Areas ●")
        self._areas_btn.setFixedHeight(26)
        self._areas_btn.setObjectName("secondaryBtn")
        self._areas_btn.setEnabled(False)
        self._areas_btn.clicked.connect(self._toggle_areas)
        ctrl.addWidget(self._areas_btn)

        self._info_lbl = QLabel("—")
        self._info_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        ctrl.addWidget(self._info_lbl, 1)

        ctrl_widget = QWidget()
        ctrl_widget.setLayout(ctrl)
        ctrl_widget.setFixedHeight(32)
        layout.addWidget(ctrl_widget)

        # ── Matplotlib canvas ─────────────────────────────────────────
        self._fig    = Figure(facecolor="#0a0a0a", tight_layout=True)
        self._canvas = FigCanvas(self._fig)
        self._canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self._canvas)

        # Animation state
        self._df            = None
        self._ax            = None
        self._sat_dot       = None
        self._hover_ann     = None   # floating lat/lon annotation
        self._area_artists  = []     # list of (patch, line, label) per visible area
        self._areas_visible = True
        self._speed         = 5
        self._frame         = 0
        self._playing       = False
        self._bg            = None

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._step)

        self._canvas.mpl_connect("resize_event",        self._on_resize)
        self._canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self._canvas.mpl_connect("axes_leave_event",    self._on_axes_leave)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_data(self, df, theme: dict,
                    ground_stations: list, hazard_areas: list):
        if not self._ready:
            return
        self._timer.stop()
        self._playing = False
        self._btn_play.setText("▶")
        self._df    = df
        self._frame = 0
        self._build_map(df, theme, ground_stations, hazard_areas)
        n = len(df)
        self._slider.setRange(0, max(0, n - 1))
        self._slider.setValue(0)
        if n > 0:
            self._update_frame(0)

    # ------------------------------------------------------------------
    # Map construction (runs once per propagation result)
    # ------------------------------------------------------------------

    def _build_map(self, df, theme: dict,
                   ground_stations: list, hazard_areas: list):
        accent = theme.get("accent_color", "#cc0000")
        bg     = theme.get("bg_color",     "#0a0a0a")

        self._fig.clear()
        self._area_artists.clear()

        proj = _ccrs.PlateCarree()
        ax   = self._fig.add_subplot(1, 1, 1, projection=proj)
        ax.set_global()
        ax.set_facecolor("#0d1a2a")
        self._fig.patch.set_facecolor(bg)

        # ── Base map features ──────────────────────────────────────────
        ax.add_feature(_cfeature.LAND,      facecolor="#1e2a3a", zorder=0)
        ax.add_feature(_cfeature.OCEAN,     facecolor="#0d1a2a", zorder=0)
        ax.add_feature(_cfeature.COASTLINE, edgecolor="#506070",
                       linewidth=0.5, zorder=1)
        ax.add_feature(_cfeature.BORDERS,   edgecolor="#405060",
                       linewidth=0.3, zorder=1)

        # ── Lat / lon grid with labels ─────────────────────────────────
        gl = ax.gridlines(
            crs=proj, draw_labels=True,
            linewidth=0.5, color="#2a3a4a", alpha=0.9,
            x_inline=False, y_inline=False,
        )
        gl.top_labels   = False
        gl.right_labels = False
        gl.xlabel_style = dict(color="#888888", fontsize=7)
        gl.ylabel_style = dict(color="#888888", fontsize=7)

        # ── Hazard area polygons ───────────────────────────────────────
        for area in hazard_areas:
            if not area.get("enabled", True):
                continue
            verts = area.get("vertices", [])
            if len(verts) < 3:
                continue
            color  = area.get("color", "#ff6600")
            p_lons = [v[1] for v in verts] + [verts[0][1]]
            p_lats = [v[0] for v in verts] + [verts[0][0]]
            patch  = ax.fill(p_lons, p_lats,
                             color=color, alpha=0.25,
                             transform=proj, zorder=2)[0]
            line,  = ax.plot(p_lons, p_lats,
                             color=color, linewidth=1.2,
                             transform=proj, zorder=2)
            lbl    = ax.text(
                sum(p_lons[:-1]) / len(verts),
                sum(p_lats[:-1]) / len(verts),
                area.get("name", ""),
                color=color, fontsize=7, ha="center", va="center",
                transform=proj, zorder=2,
            )
            self._area_artists.append((patch, line, lbl))

        # ── Orbit track (eclipse-coloured scatter) ─────────────────────
        eclipse_colors = {0: "#f0c040", 1: "#a0a0ff", 2: "#606060"}
        for state, color in eclipse_colors.items():
            mask = df["eclipse"] == state
            if not mask.any():
                continue
            seg = df[mask]
            ax.scatter(
                seg["lon"].values, seg["lat"].values,
                c=color, s=0.8, alpha=0.85,
                transform=proj, zorder=3, linewidths=0,
            )

        # ── Ground stations ────────────────────────────────────────────
        for gs in ground_stations:
            ax.plot(gs["lon"], gs["lat"], "^",
                    color=accent, markersize=7,
                    markeredgecolor="white", markeredgewidth=0.4,
                    transform=proj, zorder=4)
            ax.text(gs["lon"] + 2, gs["lat"] + 2,
                    gs.get("name", ""),
                    color=accent, fontsize=7,
                    transform=proj, zorder=4)

        # ── Satellite marker (animated – excluded from static blit bg) ─
        r0 = df.iloc[0]
        self._sat_dot, = ax.plot(
            [float(r0["lon"])], [float(r0["lat"])],
            "*", color=accent, markersize=13,
            markeredgecolor="white", markeredgewidth=0.5,
            transform=proj, zorder=5, animated=True,
        )

        # ── Hover annotation (animated, hidden until mouse moves) ──────
        self._hover_ann = ax.annotate(
            "",
            xy=(0, 0), xytext=(12, -20),
            textcoords="offset points",
            bbox=dict(boxstyle="round,pad=0.35", fc="#111827",
                      ec=accent, alpha=0.88, linewidth=0.8),
            fontsize=8, color="#e8e8e8",
            transform=proj,
            animated=True,
            visible=False,
        )

        self._ax = ax
        self._canvas.draw()
        self._bg = self._canvas.copy_from_bbox(self._fig.bbox)

        has_areas = bool(self._area_artists)
        self._areas_btn.setEnabled(has_areas)
        if has_areas:
            self._areas_visible = True
            self._areas_btn.setText("Areas ●")

    # ------------------------------------------------------------------
    # Blit helper — draws all animated artists over the saved background
    # ------------------------------------------------------------------

    def _blit_foreground(self):
        """Restore static background, then draw all animated artists."""
        if self._bg is None or self._ax is None:
            self._canvas.draw_idle()
            return
        self._canvas.restore_region(self._bg)
        if self._sat_dot is not None:
            self._ax.draw_artist(self._sat_dot)
        if self._hover_ann is not None and self._hover_ann.get_visible():
            self._ax.draw_artist(self._hover_ann)
        self._canvas.blit(self._fig.bbox)

    # ------------------------------------------------------------------
    # Per-frame update — O(1) via blitting
    # ------------------------------------------------------------------

    def _update_frame(self, i: int):
        if self._df is None or self._sat_dot is None:
            return
        i   = max(0, min(i, len(self._df) - 1))
        row = self._df.iloc[i]

        self._sat_dot.set_data([float(row["lon"])], [float(row["lat"])])
        self._blit_foreground()

        from src.orbit_engine.math_utils import jd_to_utc_str
        utc = jd_to_utc_str(float(row["epoch_jd"]))
        self._info_lbl.setText(
            f"{utc}  "
            f"Lat {row.lat:.3f}°  Lon {row.lon:.3f}°  "
            f"Alt {row.alt:.1f} km"
        )
        self._slider.blockSignals(True)
        self._slider.setValue(i)
        self._slider.blockSignals(False)

    # ------------------------------------------------------------------
    # Mouse hover — floating lat/lon annotation
    # ------------------------------------------------------------------

    def _on_mouse_move(self, event):
        if self._hover_ann is None:
            return
        if event.inaxes is not self._ax or event.xdata is None:
            if self._hover_ann.get_visible():
                self._hover_ann.set_visible(False)
                self._blit_foreground()
            return

        lon, lat = event.xdata, event.ydata
        # Clamp to valid geographic range
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            return

        self._hover_ann.set_text(f"Lat {lat:+.3f}°\nLon {lon:+.3f}°")
        self._hover_ann.xy = (lon, lat)
        # Flip tooltip to the left when near the right edge
        x_frac = (lon + 180) / 360
        self._hover_ann.set_position((-72, -20) if x_frac > 0.8 else (12, -20))
        self._hover_ann.set_visible(True)
        self._blit_foreground()

    def _on_axes_leave(self, _event):
        if self._hover_ann is not None and self._hover_ann.get_visible():
            self._hover_ann.set_visible(False)
            self._blit_foreground()

    # ------------------------------------------------------------------
    # Resize: must rebuild blit background
    # ------------------------------------------------------------------

    def _on_resize(self, _event):
        if self._sat_dot is None:
            return
        self._canvas.draw()
        self._bg = self._canvas.copy_from_bbox(self._fig.bbox)

    # ------------------------------------------------------------------
    # Controls
    # ------------------------------------------------------------------

    def _toggle_areas(self):
        if not self._area_artists:
            return
        self._areas_visible = not self._areas_visible
        for patch, line, lbl in self._area_artists:
            patch.set_visible(self._areas_visible)
            line.set_visible(self._areas_visible)
            lbl.set_visible(self._areas_visible)
        self._areas_btn.setText(
            "Areas ●" if self._areas_visible else "Areas ○"
        )
        # Redraw static background with updated visibility
        self._canvas.draw()
        self._bg = self._canvas.copy_from_bbox(self._fig.bbox)
        self._update_frame(self._frame)

    def _step(self):
        if self._df is None:
            return
        self._frame = (self._frame + self._speed) % len(self._df)
        self._update_frame(self._frame)

    def _toggle_play(self):
        if self._playing:
            self._timer.stop()
            self._playing = False
            self._btn_play.setText("▶")
        else:
            self._timer.start()
            self._playing = True
            self._btn_play.setText("⏸")

    def _seek(self, value: int):
        self._frame = value
        self._update_frame(value)


# ---------------------------------------------------------------------------
# 3-D orbit view  (Three.js / WebGL)
# ---------------------------------------------------------------------------

class Orbit3DView(QWidget):
    """
    Hardware-accelerated 3-D orbit viewer.

    Architecture
    ────────────
    • A single QWebEngineView hosts a Three.js scene that runs its own
      requestAnimationFrame loop at 60 FPS entirely on the GPU.
    • The orbit track, Earth and axes are uploaded to GPU buffers once per
      propagation run via buildScene(data).
    • Each animation tick only calls moveSat(x,y,z) — a tiny JS string
      sent over the Qt↔Chromium bridge — so Python-side overhead is O(1).
    • Because the rendering happens inside Chromium's own surface,
      it is fully isolated from Qt's D3D11/RHI window compositor and
      requires no QOpenGLWidget.
    """

    _SPEEDS = [1, 2, 5, 10, 30, 100]

    # ------------------------------------------------------------------
    # Three.js scene HTML — orbit data injected separately via JS
    # ------------------------------------------------------------------
    # Three.js r128 — last version with examples/js/ non-module structure.
    # OrbitControls are implemented inline to remove the second CDN dependency
    # and eliminate any version-mismatch script failures.
    # IMPORTANT: orbitGroup and satMesh are declared first so they are always
    # initialised even if later setup code throws (prevents TDZ errors).
    _BASE_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { margin:0; padding:0; }
  body { background:#06060f; overflow:hidden; }
  #overlay {
    position: fixed; top: 10px; left: 10px;
    background: rgba(12,12,18,0.88);
    color: #e8e8e8;
    padding: 7px 11px;
    font: 11.5px/1.6 'Segoe UI', 'Consolas', monospace;
    border: 1px solid #cc0000;
    border-radius: 5px;
    display: none;
    pointer-events: none;
  }
  #legend {
    position: fixed; bottom: 14px; left: 12px;
    font: 10.5px 'Segoe UI', monospace;
    color: #aaa;
    pointer-events: none;
  }
  .ldot { display:inline-block; width:9px; height:9px;
          border-radius:50%; margin-right:4px; vertical-align:middle; }
</style>
</head>
<body>
<div id="overlay"></div>
<div id="legend"></div>
<div style="position:fixed; bottom:14px; right:12px;">
  <button id="btn-sun" onclick="toggleSunVector()"
    style="background:rgba(20,20,30,0.85); color:#ffee44;
           border:1px solid #ffee44; border-radius:4px;
           padding:4px 10px; cursor:pointer; font:11px 'Segoe UI',monospace;
           opacity:0.45;">
    &#9728; Sun vector
  </button>
</div>

<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js"></script>
<script>
// ── Declare mutable scene handles FIRST ─────────────────────────────────
// These must be initialised before any code that could throw, so that
// moveSat() / buildScene() never hit the temporal dead zone.
var orbitGroup = null;
var satMesh    = null;
var sunArrow   = null;

// ── Renderer ─────────────────────────────────────────────────────────────
var renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.setClearColor(0x06060f, 1);
document.body.appendChild(renderer.domElement);

// ── Scene / Camera ───────────────────────────────────────────────────────
var scene  = new THREE.Scene();
var camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 10, 5e6);
camera.up.set(0, 0, 1);   // ECI: Z is north pole / "up"

// ── Inline orbit controls (rotate / zoom / pan) ──────────────────────────
var _oc = {
  theta:    -0.6,
  phi:       1.1,
  radius:    22000,
  tx: 0, ty: 0, tz: 0,        // look-at target
  down: false, right: false,
  lx: 0, ly: 0
};

function _ocUpdate() {
  var sp = Math.sin(_oc.phi), cp = Math.cos(_oc.phi);
  var st = Math.sin(_oc.theta), ct = Math.cos(_oc.theta);
  // Spherical coords with Z as polar axis:
  //   X = r * sin(phi) * cos(theta)
  //   Y = r * sin(phi) * sin(theta)
  //   Z = r * cos(phi)
  camera.position.set(
    _oc.tx + _oc.radius * sp * ct,
    _oc.ty + _oc.radius * sp * st,
    _oc.tz + _oc.radius * cp
  );
  camera.lookAt(_oc.tx, _oc.ty, _oc.tz);
}

renderer.domElement.addEventListener('contextmenu', function(e){ e.preventDefault(); });
renderer.domElement.addEventListener('mousedown', function(e){
  _oc.down  = true;
  _oc.right = (e.button === 2 || e.button === 1);
  _oc.lx = e.clientX; _oc.ly = e.clientY;
});
window.addEventListener('mouseup',   function(){ _oc.down = false; });
window.addEventListener('mousemove', function(e){
  if (!_oc.down) return;
  var dx = e.clientX - _oc.lx, dy = e.clientY - _oc.ly;
  _oc.lx = e.clientX; _oc.ly = e.clientY;
  if (_oc.right) {
    // Pan: move target along camera right & up vectors
    var fwd   = new THREE.Vector3(); camera.getWorldDirection(fwd);
    var right = new THREE.Vector3().crossVectors(fwd, camera.up).normalize();
    var up    = camera.up.clone().normalize();
    var scale = _oc.radius * 0.0008;
    _oc.tx -= right.x * dx * scale - up.x * dy * scale;
    _oc.ty -= right.y * dx * scale - up.y * dy * scale;
    _oc.tz -= right.z * dx * scale - up.z * dy * scale;
  } else {
    _oc.theta -= dx * 0.006;
    _oc.phi    = Math.max(0.05, Math.min(Math.PI - 0.05, _oc.phi - dy * 0.006));
  }
  _ocUpdate();
});
renderer.domElement.addEventListener('wheel', function(e){
  _oc.radius = Math.max(7500, Math.min(2e5, _oc.radius * (1 + e.deltaY * 0.001)));
  _ocUpdate();
  e.preventDefault();
}, { passive: false });

_ocUpdate();   // set initial camera position

// ── Lighting ─────────────────────────────────────────────────────────────
scene.add(new THREE.AmbientLight(0x334466, 1.4));
var sun = new THREE.DirectionalLight(0xfff4e0, 1.6);
sun.position.set(2e5, 1e5, 1e5);
scene.add(sun);

// ── Static starfield ─────────────────────────────────────────────────────
(function() {
  var n = 3000, pos = new Float32Array(n * 3);
  for (var i = 0; i < n * 3;) {
    var th = Math.random() * Math.PI * 2;
    var ph = Math.acos(2 * Math.random() - 1);
    var r  = 8e5 + Math.random() * 2e5;
    pos[i++] = r * Math.sin(ph) * Math.cos(th);
    pos[i++] = r * Math.sin(ph) * Math.sin(th);
    pos[i++] = r * Math.cos(ph);
  }
  var geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  scene.add(new THREE.Points(
    geo,
    new THREE.PointsMaterial({ color: 0xffffff, size: 700, sizeAttenuation: true })
  ));
})();

// ── Scene builder — called from Python via runJavaScript ─────────────────
function buildScene(d) {
  if (orbitGroup) scene.remove(orbitGroup);
  orbitGroup = new THREE.Group();
  satMesh    = null;

  // Earth — MeshBasicMaterial: flat colour, no lighting
  orbitGroup.add(new THREE.Mesh(
    new THREE.SphereGeometry(6378.137, 64, 40),
    new THREE.MeshBasicMaterial({ color: 0x1a3d8a, transparent: true, opacity: 0.85 })
  ));

  // Atmosphere halo
  orbitGroup.add(new THREE.Mesh(
    new THREE.SphereGeometry(6528, 64, 40),
    new THREE.MeshBasicMaterial({
      color: 0x3366bb, transparent: true, opacity: 0.07, side: THREE.BackSide
    })
  ));

  // Orbit track — per-vertex eclipse colour
  var n   = d.x.length;
  var pos = new Float32Array(n * 3);
  var col = new Float32Array(n * 3);
  var eclC = { 0:[0.96,0.79,0.28], 1:[0.65,0.65,1.00], 2:[0.45,0.45,0.45] };
  var maxR = 0;
  for (var i = 0; i < n; i++) {
    pos[i*3]=d.x[i]; pos[i*3+1]=d.y[i]; pos[i*3+2]=d.z[i];
    var c = eclC[d.e[i]] || [0.8,0.8,0.8];
    col[i*3]=c[0]; col[i*3+1]=c[1]; col[i*3+2]=c[2];
    var r = Math.sqrt(d.x[i]*d.x[i] + d.y[i]*d.y[i] + d.z[i]*d.z[i]);
    if (r > maxR) maxR = r;
  }
  var tGeo = new THREE.BufferGeometry();
  tGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  tGeo.setAttribute('color',    new THREE.BufferAttribute(col, 3));
  orbitGroup.add(new THREE.Line(
    tGeo, new THREE.LineBasicMaterial({ vertexColors: THREE.VertexColors })
  ));

  // ECI axes + labels
  var axLen = maxR * 1.28;
  var axes = [
    [axLen, 0,     0,     '#ff4444', 'X'],
    [0,     axLen, 0,     '#44ee44', 'Y'],
    [0,     0,     axLen, '#5588ff', 'Z']
  ];
  axes.forEach(function(a) {
    // Line
    var g = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(0,0,0), new THREE.Vector3(a[0],a[1],a[2])
    ]);
    orbitGroup.add(new THREE.Line(
      g, new THREE.LineBasicMaterial({ color: a[3], transparent: true, opacity: 0.40 })
    ));
    // Label — canvas texture sprite (no extra CDN needed)
    var cv = document.createElement('canvas');
    cv.width = 64; cv.height = 64;
    var ctx = cv.getContext('2d');
    ctx.fillStyle = a[3];
    ctx.font = 'bold 52px Segoe UI, Arial';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(a[4], 32, 34);
    var sprite = new THREE.Sprite(new THREE.SpriteMaterial({
      map: new THREE.CanvasTexture(cv), transparent: true, opacity: 0.75
    }));
    sprite.position.set(a[0] * 1.08, a[1] * 1.08, a[2] * 1.08);
    sprite.scale.set(maxR * 0.07, maxR * 0.07, 1);
    orbitGroup.add(sprite);
  });

  // Maneuver markers
  var markerR = maxR * 0.013;
  (d.maneuvers || []).forEach(function(m) {
    var mesh = new THREE.Mesh(
      new THREE.SphereGeometry(markerR * 1.3, 8, 8),
      new THREE.MeshBasicMaterial({ color: 0xff8800 })
    );
    mesh.position.set(m[0], m[1], m[2]);
    orbitGroup.add(mesh);
  });

  // Satellite marker
  satMesh = new THREE.Mesh(
    new THREE.SphereGeometry(maxR * 0.013, 12, 10),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(d.accent) })
  );
  satMesh.position.set(d.x[0], d.y[0], d.z[0]);
  orbitGroup.add(satMesh);

  // Sun direction vector (hidden by default, toggled by button)
  var sd = new THREE.Vector3(d.sun[0], d.sun[1], d.sun[2]).normalize();
  sunArrow = new THREE.ArrowHelper(
    sd,
    new THREE.Vector3(0, 0, 0),
    maxR * 1.5,        // length
    0xffee44,          // yellow
    maxR * 0.09,       // head length
    maxR * 0.045       // head width
  );
  sunArrow.visible = false;
  orbitGroup.add(sunArrow);

  scene.add(orbitGroup);

  // Fit camera
  _oc.radius = maxR * 2.9; _oc.tx = 0; _oc.ty = 0; _oc.tz = 0;
  _ocUpdate();

  document.getElementById('legend').innerHTML =
    '<span class="ldot" style="background:#f5ca47"></span>Sunlit&nbsp;&nbsp;' +
    '<span class="ldot" style="background:#a6a6ff"></span>Penumbra&nbsp;&nbsp;' +
    '<span class="ldot" style="background:#737373"></span>Umbra';
}

function moveSat(x, y, z) {
  if (satMesh) satMesh.position.set(x, y, z);
}

function moveSun(sx, sy, sz) {
  if (sunArrow) {
    sunArrow.setDirection(new THREE.Vector3(sx, sy, sz).normalize());
  }
}

function toggleSunVector() {
  if (sunArrow) {
    sunArrow.visible = !sunArrow.visible;
    var btn = document.getElementById('btn-sun');
    btn.style.opacity = sunArrow.visible ? '1' : '0.45';
  }
}

function updateInfo(html) {
  var el = document.getElementById('overlay');
  el.innerHTML = html;
  el.style.display = 'block';
}

// ── Render loop ───────────────────────────────────────────────────────────
(function animate() {
  requestAnimationFrame(animate);
  renderer.render(scene, camera);
})();

window.addEventListener('resize', function() {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
});
</script>
</body>
</html>"""

    # ------------------------------------------------------------------
    # Python widget
    # ------------------------------------------------------------------

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        if not _HAS_WEBENGINE:
            lbl = QLabel(
                "PySide6-WebEngine not installed.\n\n"
                "pip install PySide6-WebEngine"
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #888; font-size: 13px;")
            layout.addWidget(lbl)
            self._view = None
            return

        # ── Controls bar ──────────────────────────────────────────────
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(8, 3, 8, 3)
        ctrl_row.setSpacing(8)

        self._btn_play = QPushButton("▶")
        self._btn_play.setFixedSize(32, 26)
        self._btn_play.clicked.connect(self._toggle_play)
        ctrl_row.addWidget(self._btn_play)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 0)
        self._slider.sliderMoved.connect(self._seek)
        ctrl_row.addWidget(self._slider, 1)

        ctrl_row.addWidget(QLabel("Speed:"))
        self._speed_cb = QComboBox()
        for v in ["1×", "2×", "5×", "10×", "30×", "100×"]:
            self._speed_cb.addItem(v)
        self._speed_cb.setCurrentIndex(2)   # 5× default
        self._speed_cb.setFixedWidth(62)
        self._speed_cb.currentIndexChanged.connect(
            lambda i: setattr(self, "_speed", self._SPEEDS[i])
        )
        ctrl_row.addWidget(self._speed_cb)

        ctrl_row.addWidget(QLabel("Frame:"))
        self._frame_cb = QComboBox()
        for f in ["J2000", "MOD", "TOD", "ITRF"]:
            self._frame_cb.addItem(f)
        self._frame_cb.setFixedWidth(72)
        self._frame_cb.currentTextChanged.connect(self._on_frame_changed)
        ctrl_row.addWidget(self._frame_cb)

        self._time_lbl = QLabel("— h")
        self._time_lbl.setFixedWidth(90)
        self._time_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        ctrl_row.addWidget(self._time_lbl)

        ctrl_widget = QWidget()
        ctrl_widget.setLayout(ctrl_row)
        ctrl_widget.setFixedHeight(32)
        layout.addWidget(ctrl_widget)

        # ── WebEngine view ────────────────────────────────────────────
        self._view = QWebEngineView()
        self._view.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Expanding)
        layout.addWidget(self._view)

        # Animation state
        self._df              = None
        self._df_transformed  = None
        self._frame           = 0
        self._speed           = 5
        self._playing         = False
        self._page_ready      = False
        self._pending_build_js = None
        self._theme           = {}
        self._maneuver_times  = []
        self._current_frame   = "J2000"

        self._timer = QTimer(self)
        self._timer.setInterval(33)          # ~30 FPS from Python side
        self._timer.timeout.connect(self._step)

        # Load the Three.js page once; orbit data injected after loadFinished
        self._view.loadFinished.connect(self._on_load_finished)
        self._view.setHtml(self._BASE_HTML, QUrl("https://cdn.jsdelivr.net"))

    # ------------------------------------------------------------------
    # Page lifecycle
    # ------------------------------------------------------------------

    def _on_load_finished(self, ok: bool):
        self._page_ready = True
        if self._pending_build_js:
            self._view.page().runJavaScript(self._pending_build_js)
            self._pending_build_js = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_data(self, df, theme: dict, maneuver_times, events):
        if self._view is None:
            return

        self._timer.stop()
        self._playing = False
        self._btn_play.setText("▶")

        self._df    = df
        self._frame = 0
        self._theme = theme
        self._maneuver_times = maneuver_times
        self._df_transformed = df  # J2000 by default
        self._current_frame = self._frame_cb.currentText()

        js = self._build_scene_js(df, theme, maneuver_times or [])
        if self._page_ready:
            self._view.page().runJavaScript(js)
        else:
            self._pending_build_js = js

        n = len(df) if df is not None else 0
        self._slider.setRange(0, max(0, n - 1))
        self._slider.setValue(0)
        if n > 0:
            self._update_frame(0)

    # ------------------------------------------------------------------
    # Scene data serialisation
    # ------------------------------------------------------------------

    @staticmethod
    def _sun_direction(jd: float):
        """Low-precision Sun direction unit vector in ECI at the given Julian date."""
        import math
        n     = jd - 2451545.0
        g     = math.radians((357.528 + 0.9856003 * n) % 360)
        lam   = (math.radians((280.460 + 0.9856474 * n) % 360)
                 + math.radians(1.915) * math.sin(g)
                 + math.radians(0.020) * math.sin(2 * g))
        eps   = math.radians(23.439)
        return [round(math.cos(lam), 6),
                round(math.cos(eps) * math.sin(lam), 6),
                round(math.sin(eps) * math.sin(lam), 6)]

    def _build_scene_js(self, df, theme: dict, maneuver_times: list) -> str:
        x = [round(v, 2) for v in df["x"].tolist()]
        y = [round(v, 2) for v in df["y"].tolist()]
        z = [round(v, 2) for v in df["z"].tolist()]
        e = df["eclipse"].astype(int).tolist()

        maneuvers = []
        for mt in maneuver_times:
            idx = int((df["elapsed_sec"] - mt).abs().argsort().iloc[0])
            r   = df.iloc[idx]
            maneuvers.append([round(r.x, 2), round(r.y, 2), round(r.z, 2)])

        sun = self._sun_direction(float(df["epoch_jd"].iloc[0]))

        data = {
            "x": x, "y": y, "z": z, "e": e,
            "maneuvers": maneuvers,
            "sun": sun,
            "accent": theme.get("accent_color", "#cc0000"),
        }
        return f"buildScene({json.dumps(data, separators=(',', ':'))})"

    # ------------------------------------------------------------------
    # Frame selector handler
    # ------------------------------------------------------------------

    def _on_frame_changed(self, frame: str):
        self._current_frame = frame
        if self._df is not None:
            from src.orbit_engine.frames import transform_df
            r_arr, _ = transform_df(self._df, frame)
            # patch df columns in a copy for scene building
            import pandas as pd
            df2 = self._df.copy()
            df2['x'] = r_arr[:, 0]
            df2['y'] = r_arr[:, 1]
            df2['z'] = r_arr[:, 2]
            self._df_transformed = df2
            js = self._build_scene_js(df2, self._theme, self._maneuver_times or [])
            if self._page_ready:
                self._view.page().runJavaScript(js)
            else:
                self._pending_build_js = js
            self._update_frame(self._frame)

    # ------------------------------------------------------------------
    # Per-frame update  (O(1) — one tiny JS call)
    # ------------------------------------------------------------------

    def _update_frame(self, i: int):
        if self._df is None or self._view is None:
            return
        i     = max(0, min(i, len(self._df) - 1))
        row   = self._df.iloc[i]
        row_t = self._df_transformed.iloc[i] if self._df_transformed is not None else row

        # Move satellite and update sun vector direction for this epoch
        sun = self._sun_direction(float(row.epoch_jd))
        self._view.page().runJavaScript(
            f"moveSat({row_t.x:.2f},{row_t.y:.2f},{row_t.z:.2f});"
            f"moveSun({sun[0]},{sun[1]},{sun[2]})"
        )

        # Update HTML overlay inside the WebView
        ecl_str = {0: "Sunlit", 1: "Penumbra", 2: "Umbra"}.get(
            int(row.eclipse), "?"
        )
        h = row.elapsed_sec / 3600.0
        info_html = (
            f"<b>{h:.3f} h</b> &nbsp;({row.elapsed_sec:.0f} s)<br>"
            f"Alt&nbsp;{row.alt:.1f} km<br>"
            f"Lat&nbsp;{row.lat:.2f}°&nbsp;&nbsp;Lon&nbsp;{row.lon:.2f}°<br>"
            f"&beta;&nbsp;=&nbsp;{row.beta_angle:.1f}°&nbsp;&nbsp;|&nbsp;&nbsp;{ecl_str}"
        )
        self._view.page().runJavaScript(
            f"updateInfo({json.dumps(info_html)})"
        )

        self._time_lbl.setText(f"{h:.3f} h")
        self._slider.blockSignals(True)
        self._slider.setValue(i)
        self._slider.blockSignals(False)

    # ------------------------------------------------------------------
    # Animation controls
    # ------------------------------------------------------------------

    def _step(self):
        if self._df is None:
            return
        self._frame = (self._frame + self._speed) % len(self._df)
        self._update_frame(self._frame)

    def _toggle_play(self):
        if self._playing:
            self._timer.stop()
            self._playing = False
            self._btn_play.setText("▶")
        else:
            self._timer.start()
            self._playing = True
            self._btn_play.setText("⏸")

    def _seek(self, value: int):
        self._frame = value
        self._update_frame(value)


# ---------------------------------------------------------------------------
# Event / access-window table
# ---------------------------------------------------------------------------

class EventTable(QWidget):

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.tabs = QTabWidget()

        # ── Orbital Events ─────────────────────────────────────────────
        events_widget = QWidget()
        ev_layout = QVBoxLayout(events_widget)
        ev_layout.setContentsMargins(0, 4, 0, 0)
        ev_layout.setSpacing(4)

        ev_filter = QHBoxLayout()
        ev_filter.addWidget(QLabel("Filter:"))
        self._ev_search = QLineEdit()
        self._ev_search.setPlaceholderText("Search UTC / description…")
        ev_filter.addWidget(self._ev_search, 2)
        self._ev_type_cb = QComboBox()
        self._ev_type_cb.addItem("All types")
        ev_filter.addWidget(self._ev_type_cb, 1)
        ev_layout.addLayout(ev_filter)

        self._event_tbl = QTableWidget(0, 4)
        self._event_tbl.setHorizontalHeaderLabels(
            ["UTC Time", "Elapsed [h]", "Event Type", "Description"])
        self._event_tbl.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self._event_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._event_tbl.setAlternatingRowColors(True)
        ev_layout.addWidget(self._event_tbl)

        # ── Access Windows ─────────────────────────────────────────────
        access_widget = QWidget()
        ac_layout = QVBoxLayout(access_widget)
        ac_layout.setContentsMargins(0, 4, 0, 0)
        ac_layout.setSpacing(4)

        ac_filter = QHBoxLayout()
        ac_filter.addWidget(QLabel("Station:"))
        self._acc_station_cb = QComboBox()
        self._acc_station_cb.addItem("All stations")
        ac_filter.addWidget(self._acc_station_cb, 1)
        ac_filter.addStretch()
        ac_layout.addLayout(ac_filter)

        self._access_tbl = QTableWidget(0, 6)
        self._access_tbl.setHorizontalHeaderLabels(
            ["Station", "AOS (UTC)", "LOS (UTC)", "Duration [s]",
             "Duration [min]", "Max El [°]"])
        self._access_tbl.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self._access_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._access_tbl.setAlternatingRowColors(True)
        ac_layout.addWidget(self._access_tbl)

        # ── Area Passes ────────────────────────────────────────────────
        area_widget = QWidget()
        ap_layout = QVBoxLayout(area_widget)
        ap_layout.setContentsMargins(0, 4, 0, 0)
        ap_layout.setSpacing(4)

        ap_filter = QHBoxLayout()
        ap_filter.addWidget(QLabel("Area:"))
        self._ap_area_cb = QComboBox()
        self._ap_area_cb.addItem("All areas")
        ap_filter.addWidget(self._ap_area_cb, 1)
        ap_filter.addStretch()
        ap_layout.addLayout(ap_filter)

        self._area_tbl = QTableWidget(0, 5)
        self._area_tbl.setHorizontalHeaderLabels(
            ["Area", "Entry (UTC)", "Exit (UTC)", "Duration [s]", "Duration [min]"])
        self._area_tbl.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self._area_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._area_tbl.setAlternatingRowColors(True)
        ap_layout.addWidget(self._area_tbl)

        # ── Eclipse Stats ──────────────────────────────────────────────
        self._eclipse_txt = QTextEdit()
        self._eclipse_txt.setReadOnly(True)
        self._eclipse_txt.setPlaceholderText(
            "Eclipse statistics will appear here after a run.")

        self.tabs.addTab(events_widget,     "Orbital Events")
        self.tabs.addTab(access_widget,     "Access Windows")
        self.tabs.addTab(area_widget,       "Area Passes")
        self.tabs.addTab(self._eclipse_txt, "Eclipse Stats")
        layout.addWidget(self.tabs)

        self._ap_area_cb.currentTextChanged.connect(self._apply_area_filter)

        self._ev_search.textChanged.connect(self._apply_event_filter)
        self._ev_type_cb.currentTextChanged.connect(self._apply_event_filter)
        self._acc_station_cb.currentTextChanged.connect(self._apply_access_filter)
        # _ap_area_cb connected after widget construction above

    # ------------------------------------------------------------------

    def _apply_event_filter(self):
        text        = self._ev_search.text().lower()
        type_filter = self._ev_type_cb.currentText()
        all_types   = type_filter == "All types"
        for r in range(self._event_tbl.rowCount()):
            etype = (self._event_tbl.item(r, 2) or QTableWidgetItem()).text()
            desc  = (self._event_tbl.item(r, 3) or QTableWidgetItem()).text()
            utc   = (self._event_tbl.item(r, 0) or QTableWidgetItem()).text()
            type_ok = all_types or etype == type_filter
            text_ok = (not text) or (
                text in utc.lower() or text in etype.lower() or text in desc.lower()
            )
            self._event_tbl.setRowHidden(r, not (type_ok and text_ok))

    def _apply_access_filter(self):
        station_filter = self._acc_station_cb.currentText()
        all_stations   = station_filter == "All stations"
        for r in range(self._access_tbl.rowCount()):
            name = (self._access_tbl.item(r, 0) or QTableWidgetItem()).text()
            self._access_tbl.setRowHidden(
                r, not (all_stations or name == station_filter))

    def _apply_area_filter(self):
        area_filter = self._ap_area_cb.currentText()
        all_areas   = area_filter == "All areas"
        for r in range(self._area_tbl.rowCount()):
            name = (self._area_tbl.item(r, 0) or QTableWidgetItem()).text()
            self._area_tbl.setRowHidden(r, not (all_areas or name == area_filter))

    # ------------------------------------------------------------------

    def populate_events(self, events: List[Dict[str, Any]]):
        self._event_tbl.setRowCount(0)
        types_seen: List[str] = []
        for ev in events:
            r     = self._event_tbl.rowCount()
            self._event_tbl.insertRow(r)
            t     = float(ev.get("time_sec", 0))
            etype = str(ev.get("event_type", ""))
            self._event_tbl.setItem(r, 0, QTableWidgetItem(
                str(ev.get("utc_str", f"{t:.1f} s"))))
            self._event_tbl.setItem(r, 1, QTableWidgetItem(f"{t/3600:.3f}"))
            self._event_tbl.setItem(r, 2, QTableWidgetItem(etype))
            self._event_tbl.setItem(r, 3, QTableWidgetItem(
                str(ev.get("description", ""))))
            if etype and etype not in types_seen:
                types_seen.append(etype)

        self._ev_type_cb.blockSignals(True)
        current = self._ev_type_cb.currentText()
        self._ev_type_cb.clear()
        self._ev_type_cb.addItem("All types")
        for t in sorted(types_seen):
            self._ev_type_cb.addItem(t)
        idx = self._ev_type_cb.findText(current)
        self._ev_type_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self._ev_type_cb.blockSignals(False)
        self._apply_event_filter()

    def populate_access(self, windows: List[Dict[str, Any]]):
        self._access_tbl.setRowCount(0)
        stations_seen: List[str] = []
        for w in windows:
            r    = self._access_tbl.rowCount()
            self._access_tbl.insertRow(r)
            dur  = float(w.get("duration_sec", 0))
            name = str(w.get("gs_name", ""))
            self._access_tbl.setItem(r, 0, QTableWidgetItem(name))
            self._access_tbl.setItem(r, 1, QTableWidgetItem(
                str(w.get("aos_utc", f"{w.get('aos_sec',0):.1f} s"))))
            self._access_tbl.setItem(r, 2, QTableWidgetItem(
                str(w.get("los_utc", f"{w.get('los_sec',0):.1f} s"))))
            self._access_tbl.setItem(r, 3, QTableWidgetItem(f"{dur:.1f}"))
            self._access_tbl.setItem(r, 4, QTableWidgetItem(f"{dur/60:.2f}"))
            self._access_tbl.setItem(r, 5, QTableWidgetItem(
                f"{w.get('max_elevation_deg', 0):.2f}"
                f"  ({w.get('max_el_utc', '')})"))
            if name and name not in stations_seen:
                stations_seen.append(name)

        self._acc_station_cb.blockSignals(True)
        current = self._acc_station_cb.currentText()
        self._acc_station_cb.clear()
        self._acc_station_cb.addItem("All stations")
        for s in sorted(stations_seen):
            self._acc_station_cb.addItem(s)
        idx = self._acc_station_cb.findText(current)
        self._acc_station_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self._acc_station_cb.blockSignals(False)
        self._apply_access_filter()

    def populate_area_passes(self, passes: List[Dict[str, Any]]):
        self._area_tbl.setRowCount(0)
        areas_seen: List[str] = []
        for p in passes:
            r    = self._area_tbl.rowCount()
            self._area_tbl.insertRow(r)
            dur  = float(p.get("duration_sec", 0))
            name = str(p.get("area_name", ""))
            self._area_tbl.setItem(r, 0, QTableWidgetItem(name))
            self._area_tbl.setItem(r, 1, QTableWidgetItem(
                str(p.get("entry_utc", f"{p.get('entry_sec', 0):.1f} s"))))
            self._area_tbl.setItem(r, 2, QTableWidgetItem(
                str(p.get("exit_utc",  f"{p.get('exit_sec',  0):.1f} s"))))
            self._area_tbl.setItem(r, 3, QTableWidgetItem(f"{dur:.1f}"))
            self._area_tbl.setItem(r, 4, QTableWidgetItem(f"{dur/60:.2f}"))
            if name and name not in areas_seen:
                areas_seen.append(name)

        self._ap_area_cb.blockSignals(True)
        current = self._ap_area_cb.currentText()
        self._ap_area_cb.clear()
        self._ap_area_cb.addItem("All areas")
        for a in sorted(areas_seen):
            self._ap_area_cb.addItem(a)
        idx = self._ap_area_cb.findText(current)
        self._ap_area_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self._ap_area_cb.blockSignals(False)
        self._apply_area_filter()

    def populate_eclipse_stats(self, stats: Dict[str, Any]):
        lines = []
        for key, val in stats.items():
            lines.append(f"{key}: {val:.2f}" if isinstance(val, float)
                         else f"{key}: {val}")
        self._eclipse_txt.setPlainText("\n".join(lines))


# ---------------------------------------------------------------------------
# Top-level display panel
# ---------------------------------------------------------------------------

class DisplayPanel(QWidget):
    """Right-side tabbed display panel."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()

        self._orbit3d     = Orbit3DView()
        self._groundtrack = (CartopyGroundTrackView() if _HAS_CARTOPY
                             else PlotView("Run a simulation to see the ground track.\n\n(Install cartopy for the full view)"))
        self._timeseries  = PlotView("Run a simulation to see orbital parameters over time.")
        self._keplerian   = PlotView("Run a simulation to see Keplerian elements.")
        self._timeline    = PlotView("Run a simulation to see the mission timeline.")
        self._events_view = EventTable()

        self.tabs.addTab(self._orbit3d,     "3D Orbit")
        self.tabs.addTab(self._groundtrack, "Ground Track")
        self.tabs.addTab(self._timeseries,  "Time Series")
        self.tabs.addTab(self._keplerian,   "Keplerian")
        self.tabs.addTab(self._timeline,    "Timeline")
        self.tabs.addTab(self._events_view, "Events & Access")

        layout.addWidget(self.tabs)

    # ------------------------------------------------------------------

    def show_orbit3d_data(self, df, theme: dict,
                          maneuver_times=None, events=None):
        self._orbit3d.update_data(df, theme, maneuver_times, events)
        self.tabs.setCurrentWidget(self._orbit3d)

    def show_ground_track(self, df, theme: dict,
                          ground_stations: list = None,
                          hazard_areas: list = None):
        if _HAS_CARTOPY:
            self._groundtrack.update_data(
                df, theme, ground_stations or [], hazard_areas or []
            )
        else:
            # Fallback: render via Plotly HTML
            from src.visualization.plot_spatial import make_ground_track_html
            html = make_ground_track_html(
                df, theme,
                ground_stations=ground_stations,
                hazard_areas=hazard_areas,
            )
            self._groundtrack.show_html(html)

    def show_timeseries(self, fig: go.Figure):
        self._timeseries.show_figure(fig)

    def show_keplerian(self, fig: go.Figure):
        self._keplerian.show_figure(fig)

    def show_timeline(self, fig: go.Figure):
        self._timeline.show_figure(fig)

    def show_events(self, events, access_windows, eclipse_stats,
                    theme: dict = None, area_passes=None):
        self._events_view.populate_events(events)
        self._events_view.populate_access(access_windows)
        self._events_view.populate_area_passes(area_passes or [])
        self._events_view.populate_eclipse_stats(eclipse_stats)
        if theme is not None:
            from src.visualization.plot_timeline import make_timeline_html
            html = make_timeline_html(events, access_windows, theme)
            self._timeline.show_html(html)
