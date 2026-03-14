"""
Display panel (right side of the main window).

Contains tabbed views:
  - 3D Orbit (Plotly via WebEngineView)
  - Ground Track (Plotly)
  - Time Series (Plotly)
  - Keplerian Elements (Plotly)
  - Events / Access table
"""

import json
from typing import Optional, List, Dict, Any

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton,
    QSplitter, QTextEdit, QSizePolicy, QLineEdit, QComboBox,
)
from PySide6.QtCore import Qt

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    _HAS_WEBENGINE = True
except ImportError:
    _HAS_WEBENGINE = False


def _fig_to_html(fig: go.Figure) -> str:
    """Convert a Plotly figure to a self-contained HTML string."""
    return pio.to_html(fig, include_plotlyjs="cdn", full_html=True,
                       config={"displayModeBar": True, "scrollZoom": True})


class PlotView(QWidget):
    """A widget that shows a Plotly figure in a QWebEngineView (or fallback)."""

    def __init__(self, placeholder_text: str = "No data yet."):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if _HAS_WEBENGINE:
            self._view = QWebEngineView()
            self._view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            layout.addWidget(self._view)
            self._set_placeholder(placeholder_text)
        else:
            lbl = QLabel(
                f"⚠  PySide6-WebEngine not installed.\n\n"
                f"Install it with:  pip install PySide6-WebEngine\n\n"
                f"{placeholder_text}"
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color:#888; font-size:13px;")
            layout.addWidget(lbl)
            self._view = None

    def _set_placeholder(self, text: str):
        html = f"""<html><body style="margin:0;background:#111;
            display:flex;align-items:center;justify-content:center;height:100vh;">
            <p style="color:#555;font-family:Segoe UI;font-size:14px;">{text}</p>
            </body></html>"""
        if self._view:
            self._view.setHtml(html)

    def show_figure(self, fig: go.Figure):
        if self._view:
            self._view.setHtml(_fig_to_html(fig))

    def show_html(self, html: str):
        """Load a pre-built HTML string directly (used for custom-JS plots)."""
        if self._view:
            self._view.setHtml(html)


class EventTable(QWidget):
    """Table view for orbital events and access windows."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.tabs = QTabWidget()

        # ── Orbital Events tab ─────────────────────────────────────────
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
        self._event_tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._event_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._event_tbl.setAlternatingRowColors(True)
        ev_layout.addWidget(self._event_tbl)

        # ── Access Windows tab ─────────────────────────────────────────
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
        self._access_tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._access_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._access_tbl.setAlternatingRowColors(True)
        ac_layout.addWidget(self._access_tbl)

        # ── Eclipse Stats tab ──────────────────────────────────────────
        self._eclipse_txt = QTextEdit()
        self._eclipse_txt.setReadOnly(True)
        self._eclipse_txt.setPlaceholderText("Eclipse statistics will appear here after a run.")

        self.tabs.addTab(events_widget,       "Orbital Events")
        self.tabs.addTab(access_widget,       "Access Windows")
        self.tabs.addTab(self._eclipse_txt,   "Eclipse Stats")
        layout.addWidget(self.tabs)

        # Connect filter signals
        self._ev_search.textChanged.connect(self._apply_event_filter)
        self._ev_type_cb.currentTextChanged.connect(self._apply_event_filter)
        self._acc_station_cb.currentTextChanged.connect(self._apply_access_filter)

    # ------------------------------------------------------------------
    # Filter helpers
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
            self._access_tbl.setRowHidden(r, not (all_stations or name == station_filter))

    # ------------------------------------------------------------------
    # Public populate methods
    # ------------------------------------------------------------------

    def populate_events(self, events: List[Dict[str, Any]]):
        self._event_tbl.setRowCount(0)
        types_seen: List[str] = []
        for ev in events:
            r = self._event_tbl.rowCount()
            self._event_tbl.insertRow(r)
            t     = float(ev.get("time_sec", 0))
            etype = str(ev.get("event_type", ""))
            self._event_tbl.setItem(r, 0, QTableWidgetItem(str(ev.get("utc_str", f"{t:.1f} s"))))
            self._event_tbl.setItem(r, 1, QTableWidgetItem(f"{t/3600:.3f}"))
            self._event_tbl.setItem(r, 2, QTableWidgetItem(etype))
            self._event_tbl.setItem(r, 3, QTableWidgetItem(str(ev.get("description", ""))))
            if etype and etype not in types_seen:
                types_seen.append(etype)

        # Rebuild type combo without triggering filter mid-rebuild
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
            r   = self._access_tbl.rowCount()
            self._access_tbl.insertRow(r)
            dur  = float(w.get("duration_sec", 0))
            name = str(w.get("gs_name", ""))
            self._access_tbl.setItem(r, 0, QTableWidgetItem(name))
            self._access_tbl.setItem(r, 1, QTableWidgetItem(str(w.get("aos_utc", f"{w.get('aos_sec',0):.1f} s"))))
            self._access_tbl.setItem(r, 2, QTableWidgetItem(str(w.get("los_utc", f"{w.get('los_sec',0):.1f} s"))))
            self._access_tbl.setItem(r, 3, QTableWidgetItem(f"{dur:.1f}"))
            self._access_tbl.setItem(r, 4, QTableWidgetItem(f"{dur/60:.2f}"))
            self._access_tbl.setItem(r, 5, QTableWidgetItem(f"{w.get('max_elevation_deg', 0):.2f}  ({w.get('max_el_utc', '')})"))
            if name and name not in stations_seen:
                stations_seen.append(name)

        # Rebuild station combo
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

    def populate_eclipse_stats(self, stats: Dict[str, Any]):
        lines = []
        for key, val in stats.items():
            if isinstance(val, float):
                lines.append(f"{key}: {val:.2f}")
            else:
                lines.append(f"{key}: {val}")
        self._eclipse_txt.setPlainText("\n".join(lines))


class DisplayPanel(QWidget):
    """
    Right-side tabbed display panel.

    Tabs: 3D Orbit | Ground Track | Time Series | Keplerian | Events & Access
    """

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()

        self._orbit3d     = PlotView("Run a simulation to see the 3D orbit.")
        self._groundtrack = PlotView("Run a simulation to see the ground track.")
        self._timeseries  = PlotView("Run a simulation to see orbital parameters over time.")
        self._keplerian   = PlotView("Run a simulation to see Keplerian elements.")
        self._timeline    = PlotView("Run a simulation to see the mission timeline.")
        self._events_view = EventTable()

        self.tabs.addTab(self._orbit3d,    "3D Orbit")
        self.tabs.addTab(self._groundtrack,"Ground Track")
        self.tabs.addTab(self._timeseries, "Time Series")
        self.tabs.addTab(self._keplerian,  "Keplerian")
        self.tabs.addTab(self._timeline,   "Timeline")
        self.tabs.addTab(self._events_view,"Events & Access")

        layout.addWidget(self.tabs)

    # ------------------------------------------------------------------
    # Public update methods
    # ------------------------------------------------------------------

    def show_orbit3d(self, fig: go.Figure):
        self._orbit3d.show_figure(fig)
        self.tabs.setCurrentWidget(self._orbit3d)

    def show_orbit3d_html(self, html: str):
        self._orbit3d.show_html(html)
        self.tabs.setCurrentWidget(self._orbit3d)

    def show_ground_track(self, fig: go.Figure):
        self._groundtrack.show_figure(fig)

    def show_timeseries(self, fig: go.Figure):
        self._timeseries.show_figure(fig)

    def show_keplerian(self, fig: go.Figure):
        self._keplerian.show_figure(fig)

    def show_timeline(self, fig: go.Figure):
        self._timeline.show_figure(fig)

    def show_events(self, events, access_windows, eclipse_stats, theme: dict = None):
        self._events_view.populate_events(events)
        self._events_view.populate_access(access_windows)
        self._events_view.populate_eclipse_stats(eclipse_stats)
        if theme is not None:
            from src.visualization.plot_timeline import make_timeline_chart
            fig = make_timeline_chart(events, access_windows, theme)
            self._timeline.show_figure(fig)
