"""
Input configuration panel (left side of the main window).

Provides tabbed forms for:
  - Spacecraft initial conditions
  - Force model settings
  - Propagator settings
  - Ground stations
  - Maneuvers
  - Theme customisation
"""

from typing import Dict, Any, List
import copy

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox,
    QCheckBox, QGroupBox, QScrollArea, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QDialog, QDialogButtonBox, QColorDialog, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont


def _header(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setObjectName("sectionHeader")
    lbl.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
    return lbl


def _dspin(value: float, minimum: float = -1e9, maximum: float = 1e9,
           decimals: int = 4, step: float = 1.0) -> QDoubleSpinBox:
    sb = QDoubleSpinBox()
    sb.setRange(minimum, maximum)
    sb.setDecimals(decimals)
    sb.setValue(value)
    sb.setSingleStep(step)
    sb.setMinimumWidth(120)
    return sb


def _ispin(value: int, minimum: int = 0, maximum: int = 999) -> QSpinBox:
    sb = QSpinBox()
    sb.setRange(minimum, maximum)
    sb.setValue(value)
    return sb


class SpacecraftTab(QWidget):
    """Combined Spacecraft + Propagation settings tab."""

    def __init__(self, cfg: dict):
        super().__init__()
        sc = cfg.get("spacecraft", {})
        p  = cfg.get("propagator", {})

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        form = QFormLayout(inner)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setSpacing(8)

        # ── Identity ───────────────────────────────────────────────────
        self.name  = QLineEdit(str(sc.get("name", "MySatellite")))
        self.epoch = QLineEdit(str(sc.get("epoch", "01 Jan 2024 00:00:00.000")))
        form.addRow(_header("Identity"), QWidget())
        form.addRow("Name:", self.name)
        form.addRow("Epoch:", self.epoch)

        # ── Propagation ────────────────────────────────────────────────
        form.addRow(_header("Propagation"), QWidget())
        self.duration   = _dspin(float(p.get("duration",   86400.0)), 60.0, 3.15e7, 0, 3600.0)
        self.integrator = QComboBox()
        self.integrator.addItems(["PrinceDormand78", "RungeKutta89", "AdamsBashforthMoulton"])
        self.integrator.setCurrentText(str(p.get("integrator", "PrinceDormand78")))
        self.step_size  = _dspin(float(p.get("step_size",   60.0)),  1.0, 86400.0, 1, 10.0)
        self.min_step   = _dspin(float(p.get("min_step",  0.001)),   0.0, 1000.0,  4, 0.001)
        self.max_step   = _dspin(float(p.get("max_step", 2700.0)),   1.0, 86400.0, 1, 10.0)
        self.accuracy   = QLineEdit(str(p.get("accuracy", "1e-12")))
        form.addRow("Duration [s]:",   self.duration)
        form.addRow("Integrator:",     self.integrator)
        form.addRow("Step Size [s]:",  self.step_size)
        form.addRow("Min Step [s]:",   self.min_step)
        form.addRow("Max Step [s]:",   self.max_step)
        form.addRow("Accuracy:",       self.accuracy)

        # ── Keplerian State ────────────────────────────────────────────
        form.addRow(_header("Keplerian State"), QWidget())
        self.sma  = _dspin(float(sc.get("sma",  6778.0)), 6400, 1e7,   3, 10.0)
        self.ecc  = _dspin(float(sc.get("ecc",  0.001)),  0.0,  0.999, 6, 0.001)
        self.inc  = _dspin(float(sc.get("inc",  51.6)),   0.0,  180.0, 4, 1.0)
        self.raan = _dspin(float(sc.get("raan", 0.0)),    0.0,  360.0, 4, 1.0)
        self.aop  = _dspin(float(sc.get("aop",  0.0)),    0.0,  360.0, 4, 1.0)
        self.ta   = _dspin(float(sc.get("ta",   0.0)),    0.0,  360.0, 4, 1.0)
        form.addRow("SMA [km]:",   self.sma)
        form.addRow("ECC:",        self.ecc)
        form.addRow("INC [deg]:",  self.inc)
        form.addRow("RAAN [deg]:", self.raan)
        form.addRow("AOP [deg]:",  self.aop)
        form.addRow("TA [deg]:",   self.ta)

        # ── Physical Properties ────────────────────────────────────────
        form.addRow(_header("Physical Properties"), QWidget())
        self.dry_mass  = _dspin(float(sc.get("dry_mass",  100.0)), 0.1, 1e6,  2, 1.0)
        self.drag_area = _dspin(float(sc.get("drag_area",   2.0)), 0.0, 1e4,  3, 0.1)
        self.cd        = _dspin(float(sc.get("cd",          2.2)), 0.0, 10.0, 3, 0.1)
        self.srp_area  = _dspin(float(sc.get("srp_area",    2.0)), 0.0, 1e4,  3, 0.1)
        self.cr        = _dspin(float(sc.get("cr",          1.8)), 0.0, 10.0, 3, 0.1)
        form.addRow("Dry Mass [kg]:",  self.dry_mass)
        form.addRow("Drag Area [m²]:", self.drag_area)
        form.addRow("Cd:",             self.cd)
        form.addRow("SRP Area [m²]:",  self.srp_area)
        form.addRow("Cr:",             self.cr)

        inner.setLayout(form)
        scroll.setWidget(inner)
        layout.addWidget(scroll)

    def read_spacecraft(self) -> dict:
        return {
            "name":              self.name.text(),
            "epoch":             self.epoch.text(),
            "date_format":       "UTCGregorian",
            "coordinate_system": "EarthMJ2000Eq",
            "state_type":        "Keplerian",
            "sma":               self.sma.value(),
            "ecc":               self.ecc.value(),
            "inc":               self.inc.value(),
            "raan":              self.raan.value(),
            "aop":               self.aop.value(),
            "ta":                self.ta.value(),
            "dry_mass":          self.dry_mass.value(),
            "drag_area":         self.drag_area.value(),
            "cd":                self.cd.value(),
            "srp_area":          self.srp_area.value(),
            "cr":                self.cr.value(),
        }

    def read_propagator(self) -> dict:
        try:
            acc = float(self.accuracy.text())
        except ValueError:
            acc = 1e-12
        return {
            "integrator": self.integrator.currentText(),
            "step_size":  self.step_size.value(),
            "min_step":   self.min_step.value(),
            "max_step":   self.max_step.value(),
            "accuracy":   acc,
            "duration":   self.duration.value(),
        }


class ForceModelTab(QWidget):
    def __init__(self, cfg: dict):
        super().__init__()
        fm = cfg.get("force_model", {})
        grav = fm.get("gravity", {})
        drag_cfg = fm.get("drag", {})
        tb  = fm.get("third_body", {})
        srp_cfg = fm.get("srp", {})

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Gravity
        grav_box = QGroupBox("Earth Gravity")
        gf = QFormLayout(grav_box)
        self.grav_model = QComboBox()
        self.grav_model.addItems(["JGM2", "JGM3", "EGM96", "GGM02C"])
        self.grav_model.setCurrentText(str(grav.get("model", "JGM3")))
        self.grav_degree = _ispin(int(grav.get("degree", 8)), 2, 70)
        self.grav_order  = _ispin(int(grav.get("order",  8)), 2, 70)
        gf.addRow("Model:", self.grav_model)
        gf.addRow("Degree:", self.grav_degree)
        gf.addRow("Order:",  self.grav_order)
        layout.addWidget(grav_box)

        # Third body
        tb_box = QGroupBox("Third-Body Perturbations")
        tf = QVBoxLayout(tb_box)
        self.tb_moon    = QCheckBox("Moon");    self.tb_moon.setChecked(bool(tb.get("moon", True)))
        self.tb_sun     = QCheckBox("Sun");     self.tb_sun.setChecked(bool(tb.get("sun", True)))
        self.tb_jupiter = QCheckBox("Jupiter"); self.tb_jupiter.setChecked(bool(tb.get("jupiter", False)))
        self.tb_venus   = QCheckBox("Venus");   self.tb_venus.setChecked(bool(tb.get("venus", False)))
        for cb in [self.tb_moon, self.tb_sun, self.tb_jupiter, self.tb_venus]:
            tf.addWidget(cb)
        layout.addWidget(tb_box)

        # Drag
        drag_box = QGroupBox("Atmospheric Drag")
        df2 = QFormLayout(drag_box)
        self.drag_enabled = QCheckBox("Enable"); self.drag_enabled.setChecked(bool(drag_cfg.get("enabled", True)))
        self.drag_model = QComboBox()
        self.drag_model.addItems(["JacchiaRoberts", "MSISE90", "HarrisPriester"])
        self.drag_model.setCurrentText(str(drag_cfg.get("model", "JacchiaRoberts")))
        df2.addRow(self.drag_enabled)
        df2.addRow("Model:", self.drag_model)
        layout.addWidget(drag_box)

        # SRP
        srp_box = QGroupBox("Solar Radiation Pressure")
        sf = QVBoxLayout(srp_box)
        self.srp_enabled = QCheckBox("Enable"); self.srp_enabled.setChecked(bool(srp_cfg.get("enabled", True)))
        sf.addWidget(self.srp_enabled)
        layout.addWidget(srp_box)

        layout.addStretch()

    def read(self) -> dict:
        return {
            "central_body": "Earth",
            "gravity": {
                "model":  self.grav_model.currentText(),
                "degree": self.grav_degree.value(),
                "order":  self.grav_order.value(),
            },
            "drag": {
                "enabled": self.drag_enabled.isChecked(),
                "model":   self.drag_model.currentText(),
            },
            "third_body": {
                "moon":    self.tb_moon.isChecked(),
                "sun":     self.tb_sun.isChecked(),
                "jupiter": self.tb_jupiter.isChecked(),
                "venus":   self.tb_venus.isChecked(),
            },
            "srp":       {"enabled": self.srp_enabled.isChecked()},
            "solid_tide":{"enabled": False},
            "ocean_tide":{"enabled": False},
            "relativity": {"enabled": False},
        }


class GroundStationTab(QWidget):
    def __init__(self, cfg: dict):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        lbl = QLabel("Ground Stations")
        lbl.setObjectName("sectionHeader")
        layout.addWidget(lbl)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Lat [°]", "Lon [°]", "Alt [km]", "Min El [°]"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.setObjectName("secondaryBtn")
        add_btn.clicked.connect(self._add_row)
        rem_btn = QPushButton("Remove")
        rem_btn.setObjectName("secondaryBtn")
        rem_btn.clicked.connect(self._remove_row)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(rem_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Populate
        for gs in cfg.get("ground_stations", []):
            self._add_row_data(
                str(gs.get("name", "")),
                float(gs.get("lat", 0)),
                float(gs.get("lon", 0)),
                float(gs.get("alt", 0)),
                float(gs.get("min_elevation", 5)),
            )

    def _add_row(self):
        self._add_row_data("NewGS", 0.0, 0.0, 0.0, 5.0)

    def _add_row_data(self, name: str, lat: float, lon: float, alt: float, min_el: float):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(name))
        for c, val in enumerate([lat, lon, alt, min_el], start=1):
            self.table.setItem(r, c, QTableWidgetItem(str(val)))

    def _remove_row(self):
        rows = {i.row() for i in self.table.selectedItems()}
        for r in sorted(rows, reverse=True):
            self.table.removeRow(r)

    def read(self) -> list:
        stations = []
        for r in range(self.table.rowCount()):
            try:
                stations.append({
                    "name":         self.table.item(r, 0).text(),
                    "lat":          float(self.table.item(r, 1).text()),
                    "lon":          float(self.table.item(r, 2).text()),
                    "alt":          float(self.table.item(r, 3).text()),
                    "min_elevation":float(self.table.item(r, 4).text()),
                })
            except (AttributeError, ValueError):
                pass
        return stations


class ManeuverTab(QWidget):
    def __init__(self, cfg: dict):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        lbl = QLabel("Impulsive Maneuvers")
        lbl.setObjectName("sectionHeader")
        layout.addWidget(lbl)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Name", "Time [s]", "Frame", "ΔVx [km/s]", "ΔVy [km/s]", "ΔVz [km/s]"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add"); add_btn.setObjectName("secondaryBtn")
        add_btn.clicked.connect(self._add_row)
        rem_btn = QPushButton("Remove"); rem_btn.setObjectName("secondaryBtn")
        rem_btn.clicked.connect(self._remove_row)
        btn_row.addWidget(add_btn); btn_row.addWidget(rem_btn); btn_row.addStretch()
        layout.addLayout(btn_row)

        for m in cfg.get("maneuvers", []) or []:
            self._add_row_data(
                str(m.get("name", "Burn")),
                float(m.get("time", 0)),
                str(m.get("coordinate_system", "VNB")),
                float(m.get("dv_x", 0)),
                float(m.get("dv_y", 0)),
                float(m.get("dv_z", 0)),
            )

    def _add_row(self):
        self._add_row_data("Burn", 3600.0, "VNB", 0.05, 0.0, 0.0)

    def _add_row_data(self, name, time, frame, dvx, dvy, dvz):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(str(name)))
        self.table.setItem(r, 1, QTableWidgetItem(str(time)))
        # Frame combo
        combo = QComboBox(); combo.addItems(["VNB", "EarthMJ2000Eq"])
        combo.setCurrentText(str(frame))
        self.table.setCellWidget(r, 2, combo)
        for c, val in enumerate([dvx, dvy, dvz], start=3):
            self.table.setItem(r, c, QTableWidgetItem(str(val)))

    def _remove_row(self):
        rows = {i.row() for i in self.table.selectedItems()}
        for r in sorted(rows, reverse=True):
            self.table.removeRow(r)

    def read(self) -> list:
        maneuvers = []
        for r in range(self.table.rowCount()):
            try:
                combo = self.table.cellWidget(r, 2)
                frame = combo.currentText() if combo else "VNB"
                maneuvers.append({
                    "name":               self.table.item(r, 0).text(),
                    "time":               float(self.table.item(r, 1).text()),
                    "coordinate_system":  frame,
                    "dv_x":               float(self.table.item(r, 3).text()),
                    "dv_y":               float(self.table.item(r, 4).text()),
                    "dv_z":               float(self.table.item(r, 5).text()),
                })
            except (AttributeError, ValueError):
                pass
        return maneuvers


class ThemeTab(QWidget):
    """Allow the user to customise theme colours."""
    theme_changed = Signal(dict)

    def __init__(self, theme: dict):
        super().__init__()
        self._theme = dict(theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        layout.addWidget(_header("Colour Scheme"))

        self._buttons: Dict[str, QPushButton] = {}
        colour_keys = [
            ("bg_color",      "Background"),
            ("surface_color", "Surface"),
            ("accent_color",  "Accent"),
            ("text_color",    "Text"),
            ("plot_bg",       "Plot Background"),
        ]
        for key, label in colour_keys:
            row = QHBoxLayout()
            row.addWidget(QLabel(label + ":"))
            btn = QPushButton()
            btn.setFixedSize(80, 24)
            btn.setObjectName("secondaryBtn")
            color = self._theme.get(key, "#888888")
            btn.setStyleSheet(f"background-color:{color}; border:1px solid #555;")
            btn.clicked.connect(lambda checked, k=key: self._pick_color(k))
            self._buttons[key] = btn
            row.addWidget(btn)
            row.addStretch()
            layout.addLayout(row)

        apply_btn = QPushButton("Apply Theme")
        apply_btn.clicked.connect(self._emit_theme)
        layout.addWidget(apply_btn)
        layout.addStretch()

    def _pick_color(self, key: str):
        current = QColor(self._theme.get(key, "#ffffff"))
        color = QColorDialog.getColor(current, self, "Pick Colour")
        if color.isValid():
            hex_color = color.name()
            self._theme[key] = hex_color
            self._buttons[key].setStyleSheet(
                f"background-color:{hex_color}; border:1px solid #555;"
            )

    def _emit_theme(self):
        self.theme_changed.emit(dict(self._theme))

    def current_theme(self) -> dict:
        return dict(self._theme)


class InputPanel(QWidget):
    """
    Left-side tabbed input panel.

    Signals:
        run_requested(config: dict)
        stop_requested()
        theme_changed(theme: dict)
        archive_save_requested(name: str)
        archive_load_requested(entry_id: str)
    """
    run_requested          = Signal(dict)
    stop_requested         = Signal()
    theme_changed          = Signal(dict)
    archive_save_requested = Signal(str)
    archive_load_requested = Signal(str)

    def __init__(self, config: dict, archive_manager=None):
        super().__init__()
        self._config = copy.deepcopy(config)
        self._archive_manager = archive_manager
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        header = QLabel("ORBIT ANALYZER")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setStyleSheet(
            "font-size:15px; font-weight:bold; letter-spacing:3px; "
            "color:#cc0000; padding:10px; "
            "border-bottom:1px solid #3a3a3a;"
        )
        layout.addWidget(header)

        # Tabs
        self.tabs = QTabWidget()
        self.sc_tab    = SpacecraftTab(self._config)
        self.fm_tab    = ForceModelTab(self._config)
        self.gs_tab    = GroundStationTab(self._config)
        self.man_tab   = ManeuverTab(self._config)
        self.theme_tab = ThemeTab(self._config.get("visualization", {}).get("theme", {}))

        self.tabs.addTab(self.sc_tab,    "Spacecraft")
        self.tabs.addTab(self.fm_tab,    "Forces")
        self.tabs.addTab(self.gs_tab,    "Gnd Stations")
        self.tabs.addTab(self.man_tab,   "Maneuvers")
        self.tabs.addTab(self.theme_tab, "Theme")

        # Archive tab (optional – requires ArchiveManager)
        self.archive_panel = None
        if self._archive_manager is not None:
            from gui.widgets.archive_panel import ArchivePanel
            self.archive_panel = ArchivePanel(self._archive_manager)
            self.tabs.addTab(self.archive_panel, "Archives")
            self.archive_panel.save_requested.connect(self.archive_save_requested)
            self.archive_panel.load_requested.connect(self.archive_load_requested)

        layout.addWidget(self.tabs)

        self.theme_tab.theme_changed.connect(self.theme_changed)

        # Run / Stop buttons
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(12, 8, 12, 12)
        self.run_btn  = QPushButton("▶  RUN")
        self.stop_btn = QPushButton("■  STOP")
        self.stop_btn.setEnabled(False)
        self.stop_btn.setObjectName("secondaryBtn")
        self.run_btn.setFixedHeight(36)
        self.stop_btn.setFixedHeight(36)
        self.run_btn.clicked.connect(self._on_run)
        self.stop_btn.clicked.connect(self.stop_requested)
        btn_row.addWidget(self.run_btn)
        btn_row.addWidget(self.stop_btn)
        layout.addLayout(btn_row)

    def _on_run(self):
        cfg = self.collect_config()
        self.run_requested.emit(cfg)

    def collect_config(self) -> dict:
        cfg = copy.deepcopy(self._config)
        cfg["spacecraft"]      = self.sc_tab.read_spacecraft()
        cfg["propagator"]      = self.sc_tab.read_propagator()
        cfg["force_model"]     = self.fm_tab.read()
        cfg["ground_stations"] = self.gs_tab.read()
        cfg["maneuvers"]       = self.man_tab.read()
        theme = self.theme_tab.current_theme()
        cfg.setdefault("visualization", {})["theme"] = theme
        return cfg

    def set_running(self, running: bool):
        self.run_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
