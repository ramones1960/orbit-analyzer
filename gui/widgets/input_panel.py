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
    QCheckBox, QGroupBox, QScrollArea, QPushButton, QTextEdit,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QDialog, QDialogButtonBox, QColorDialog, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QStyleFactory

_FUSION = QStyleFactory.create("Fusion")


def _parse_tle(text: str) -> dict:
    """
    Parse a 2-line or 3-line TLE and return a dict with orbital elements
    ready to populate the SpacecraftTab fields.

    Raises ValueError with a human-readable message on any parse failure.
    """
    import math
    import datetime

    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError("Need at least 2 TLE lines.")

    # Accept optional name line (line 0)
    if lines[0].startswith("1 ") and len(lines) >= 2:
        name  = "Satellite"
        line1, line2 = lines[0], lines[1]
    elif len(lines) >= 3:
        name  = lines[0]
        line1, line2 = lines[1], lines[2]
    else:
        name  = "Satellite"
        line1, line2 = lines[0], lines[1]

    if not line1.startswith("1") or not line2.startswith("2"):
        raise ValueError("TLE lines must start with '1' and '2'.")

    # ── Epoch (line 1, columns 18-32) ────────────────────────────────────
    epoch_raw = line1[18:32].strip()
    yr2       = int(epoch_raw[:2])
    year      = 2000 + yr2 if yr2 < 57 else 1900 + yr2
    day_frac  = float(epoch_raw[2:])
    doy       = int(day_frac)
    frac      = day_frac - doy
    d = datetime.datetime(year, 1, 1) + datetime.timedelta(days=doy - 1 + frac)
    _MONTHS = ["Jan","Feb","Mar","Apr","May","Jun",
               "Jul","Aug","Sep","Oct","Nov","Dec"]
    epoch_str = (
        f"{d.day:02d} {_MONTHS[d.month-1]} {d.year} "
        f"{d.hour:02d}:{d.minute:02d}:{d.second:02d}"
        f".{d.microsecond // 1000:03d}"
    )

    # ── Orbital elements (line 2) ─────────────────────────────────────────
    inc  = float(line2[8:16])
    raan = float(line2[17:25])
    ecc  = float("0." + line2[26:33].strip())
    aop  = float(line2[34:42])
    ma   = float(line2[43:51])
    mm   = float(line2[52:63])  # rev / day

    # Mean motion → SMA
    mu  = 398600.4418            # km³/s²
    n   = mm * 2 * math.pi / 86400.0
    sma = (mu / n ** 2) ** (1.0 / 3.0)

    # Mean anomaly → Eccentric anomaly (Newton-Raphson)
    M = math.radians(ma)
    E = M
    for _ in range(50):
        dE = (M - E + ecc * math.sin(E)) / (1.0 - ecc * math.cos(E))
        E += dE
        if abs(dE) < 1e-12:
            break

    # Eccentric → True anomaly
    ta = math.degrees(
        2.0 * math.atan2(
            math.sqrt(1.0 + ecc) * math.sin(E / 2.0),
            math.sqrt(1.0 - ecc) * math.cos(E / 2.0),
        )
    ) % 360.0

    return {
        "name":  name.strip(),
        "epoch": epoch_str,
        "sma":   round(sma,  3),
        "ecc":   round(ecc,  7),
        "inc":   round(inc,  4),
        "raan":  round(raan, 4),
        "aop":   round(aop,  4),
        "ta":    round(ta,   4),
    }


def _header(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setObjectName("sectionHeader")
    lbl.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
    return lbl


def _dspin(value: float, minimum: float = -1e9, maximum: float = 1e9,
           decimals: int = 4, step: float = 1.0, width: int = 150) -> QDoubleSpinBox:
    sb = QDoubleSpinBox()
    sb.setStyle(_FUSION)
    sb.setRange(minimum, maximum)
    sb.setDecimals(decimals)
    sb.setValue(value)
    sb.setSingleStep(step)
    sb.setFixedWidth(width)
    return sb


def _ispin(value: int, minimum: int = 0, maximum: int = 999) -> QSpinBox:
    sb = QSpinBox()
    sb.setStyle(_FUSION)
    sb.setRange(minimum, maximum)
    sb.setValue(value)
    sb.setFixedWidth(80)
    return sb


class SpacecraftTab(QWidget):
    """Combined Spacecraft + Propagation settings tab."""

    def __init__(self, cfg: dict):
        super().__init__()
        sc = cfg.get("spacecraft", {})
        p  = cfg.get("propagator", {})

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        form = QFormLayout(inner)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(5)

        # ── Identity ───────────────────────────────────────────────────
        self.name  = QLineEdit(str(sc.get("name", "MySatellite")))
        self.name.setFixedWidth(150)
        self.epoch = QLineEdit(str(sc.get("epoch", "01 Jan 2024 00:00:00.000")))
        self.epoch.setFixedWidth(175)
        form.addRow(_header("Identity"), QWidget())
        form.addRow("Name:", self.name)
        form.addRow("Epoch:", self.epoch)

        # ── Propagation ────────────────────────────────────────────────
        form.addRow(_header("Propagation"), QWidget())

        # Duration [s] — the authoritative value used by the propagator
        dur_sec = float(p.get("duration", 86400.0))
        self.duration = _dspin(dur_sec, 60.0, 3.15e7, 0, 3600.0, width=160)
        form.addRow("Duration [s]:", self.duration)

        # Day / hour helper: fill in days+hours then press "→ Set" to write seconds
        dur_days_init  = int(dur_sec // 86400)
        dur_hours_init = (dur_sec % 86400) / 3600.0

        dh_row = QHBoxLayout()
        dh_row.setSpacing(4)
        self._dur_days = QSpinBox()
        self._dur_days.setStyle(_FUSION)
        self._dur_days.setRange(0, 3650)
        self._dur_days.setValue(dur_days_init)
        self._dur_days.setSuffix(" d")
        self._dur_days.setFixedWidth(82)
        self._dur_hours = QDoubleSpinBox()
        self._dur_hours.setStyle(_FUSION)
        self._dur_hours.setRange(0.0, 23.9)
        self._dur_hours.setDecimals(1)
        self._dur_hours.setSingleStep(1.0)
        self._dur_hours.setValue(dur_hours_init)
        self._dur_hours.setSuffix(" h")
        self._dur_hours.setFixedWidth(82)
        self._dur_apply_btn = QPushButton("→ Set")
        self._dur_apply_btn.setFixedWidth(48)
        self._dur_apply_btn.setObjectName("secondaryBtn")
        self._dur_apply_btn.setToolTip("Convert days + hours to seconds and apply")
        self._dur_apply_btn.clicked.connect(self._apply_dur_dh)
        dh_row.addWidget(self._dur_days)
        dh_row.addWidget(self._dur_hours)
        dh_row.addWidget(self._dur_apply_btn)
        dh_row.addStretch()
        dh_container = QWidget()
        dh_container.setLayout(dh_row)
        form.addRow("", dh_container)

        self.integrator = QComboBox()
        self.integrator.addItems(["PrinceDormand78", "RungeKutta89", "AdamsBashforthMoulton"])
        self.integrator.setCurrentText(str(p.get("integrator", "PrinceDormand78")))
        self.integrator.setFixedWidth(175)
        self.step_size  = _dspin(float(p.get("step_size",   60.0)),  1.0, 86400.0, 1, 10.0)
        self.min_step   = _dspin(float(p.get("min_step",  0.001)),   0.0, 1000.0,  4, 0.001)
        self.max_step   = _dspin(float(p.get("max_step", 2700.0)),   1.0, 86400.0, 1, 10.0)
        self.accuracy   = QLineEdit(str(p.get("accuracy", "1e-12")))
        self.accuracy.setFixedWidth(90)
        form.addRow("Integrator:",     self.integrator)
        form.addRow("Step Size [s]:",  self.step_size)
        form.addRow("Min Step [s]:",   self.min_step)
        form.addRow("Max Step [s]:",   self.max_step)
        form.addRow("Accuracy:",       self.accuracy)

        # ── TLE Import ─────────────────────────────────────────────────
        form.addRow(_header("TLE Import"), QWidget())

        self.tle_text = QTextEdit()
        self.tle_text.setPlaceholderText(
            "Paste 2- or 3-line TLE here, then click Apply:\n\n"
            "ISS (ZARYA)\n"
            "1 25544U 98067A   24001.50000000  .00002182  00000+0  39882-4 0  9990\n"
            "2 25544  51.6416  70.3874 0002596 188.1487 341.8831 15.49567218431043"
        )
        self.tle_text.setFixedHeight(80)
        mono = QFont("Courier New", 8)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.tle_text.setFont(mono)
        form.addRow(self.tle_text)

        tle_btn_row = QHBoxLayout()
        tle_btn_row.setSpacing(8)
        self._tle_apply_btn = QPushButton("Apply TLE")
        self._tle_apply_btn.setFixedWidth(90)
        self._tle_apply_btn.clicked.connect(self._on_tle_apply)
        self._tle_status = QLabel("")
        self._tle_status.setWordWrap(True)
        self._tle_status.setStyleSheet("font-size: 9px;")
        tle_btn_row.addWidget(self._tle_apply_btn)
        tle_btn_row.addWidget(self._tle_status, 1)
        tle_btn_container = QWidget()
        tle_btn_container.setLayout(tle_btn_row)
        form.addRow(tle_btn_container)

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

    def _apply_dur_dh(self):
        sec = self._dur_days.value() * 86400.0 + self._dur_hours.value() * 3600.0
        self.duration.setValue(max(60.0, sec))

    def _on_tle_apply(self):
        text = self.tle_text.toPlainText().strip()
        if not text:
            self._tle_status.setStyleSheet("font-size:9px; color:#888;")
            self._tle_status.setText("No TLE text entered.")
            return
        try:
            d = _parse_tle(text)
        except (ValueError, IndexError) as exc:
            self._tle_status.setStyleSheet("font-size:9px; color:#cc4444;")
            self._tle_status.setText(f"Parse error: {exc}")
            return

        # Populate fields
        self.name.setText(d["name"])
        self.epoch.setText(d["epoch"])
        self.sma.setValue(d["sma"])
        self.ecc.setValue(d["ecc"])
        self.inc.setValue(d["inc"])
        self.raan.setValue(d["raan"])
        self.aop.setValue(d["aop"])
        self.ta.setValue(d["ta"])

        self._tle_status.setStyleSheet("font-size:9px; color:#44cc44;")
        self._tle_status.setText(
            f"✓ {d['name']}  |  "
            f"SMA {d['sma']:.1f} km  "
            f"INC {d['inc']:.2f}°"
        )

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


_DEFAULT_HAZARD_AREAS = [
    {
        "name":     "SAA",
        "color":    "#ff6600",
        "enabled":  True,
        "vertices": [
            [-5,  -90], [-5,  -30], [-20, -10],
            [-40,   0], [-50, -15], [-50, -80],
        ],
    },
    {
        "name":     "GPS Jamming (E. Mediterranean)",
        "color":    "#cc00ff",
        "enabled":  True,
        "vertices": [
            [30, 22], [30, 42], [40, 42], [40, 22],
        ],
    },
    {
        "name":     "GPS Jamming (Middle East)",
        "color":    "#ff44cc",
        "enabled":  True,
        "vertices": [
            [22, 34], [22, 60], [32, 60], [32, 34],
        ],
    },
]


class _AreaEditDialog(QDialog):
    """Modal dialog for creating / editing a single hazard area."""

    def __init__(self, area: dict = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Hazard Area")
        self.setMinimumWidth(330)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._name_edit = QLineEdit(
            area.get("name", "New Area") if area else "New Area"
        )
        form.addRow("Name:", self._name_edit)

        self._color = area.get("color", "#ff6600") if area else "#ff6600"
        self._color_btn = QPushButton()
        self._color_btn.setFixedSize(80, 24)
        self._refresh_color_btn()
        self._color_btn.clicked.connect(self._pick_color)
        form.addRow("Color:", self._color_btn)
        layout.addLayout(form)

        layout.addWidget(QLabel(
            "Vertices — one  lat, lon  per line\n"
            "  (minimum 3 points; polygon is closed automatically):"
        ))

        self._verts_edit = QTextEdit()
        mono = QFont("Courier New", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._verts_edit.setFont(mono)
        self._verts_edit.setMinimumHeight(130)
        if area:
            self._verts_edit.setPlainText(
                "\n".join(f"{v[0]}, {v[1]}" for v in area.get("vertices", []))
            )
        layout.addWidget(self._verts_edit)

        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet("color: #cc4444; font-size: 9px;")
        self._err_lbl.setWordWrap(True)
        layout.addWidget(self._err_lbl)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _refresh_color_btn(self):
        self._color_btn.setStyleSheet(
            f"background-color:{self._color}; border:1px solid #555;"
        )

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._color), self, "Pick Colour")
        if c.isValid():
            self._color = c.name()
            self._refresh_color_btn()

    def _on_accept(self):
        if not self._name_edit.text().strip():
            self._err_lbl.setText("Name must not be empty.")
            return
        verts = self._parse_vertices()
        if verts is None:
            return
        if len(verts) < 3:
            self._err_lbl.setText("Need at least 3 valid lat, lon points.")
            return
        self.accept()

    def _parse_vertices(self):
        verts = []
        for line in self._verts_edit.toPlainText().splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.replace(",", " ").split()
            if len(parts) < 2:
                self._err_lbl.setText(f"Cannot parse line: '{line}'")
                return None
            try:
                lat, lon = float(parts[0]), float(parts[1])
            except ValueError:
                self._err_lbl.setText(f"Non-numeric value in: '{line}'")
                return None
            if not (-90 <= lat <= 90):
                self._err_lbl.setText(f"Latitude {lat} out of range [-90, 90].")
                return None
            if not (-180 <= lon <= 180):
                self._err_lbl.setText(f"Longitude {lon} out of range [-180, 180].")
                return None
            verts.append([lat, lon])
        return verts

    def result_area(self) -> dict:
        return {
            "name":     self._name_edit.text().strip(),
            "color":    self._color,
            "enabled":  True,
            "vertices": self._parse_vertices() or [],
        }


class HazardAreasTab(QWidget):
    """Table of geographic hazard areas with enable/disable, add, edit, remove."""

    def __init__(self, cfg: dict):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        hdr = QLabel("Hazard Areas")
        hdr.setObjectName("sectionHeader")
        layout.addWidget(hdr)

        info = QLabel(
            "Highlighted on the ground track.\n"
            "Pass time windows → Events & Access → Area Passes."
        )
        info.setWordWrap(True)
        info.setStyleSheet("font-size: 9px; color: #aaa;")
        layout.addWidget(info)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["✓", "Name", "Color", "Pts"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for col, w in [(0, 32), (2, 52), (3, 40)]:
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, w)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.doubleClicked.connect(self._edit_area)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        for label, slot in [("Add", self._add_area),
                             ("Edit", self._edit_area),
                             ("Remove", self._remove_area)]:
            b = QPushButton(label)
            b.setObjectName("secondaryBtn")
            b.clicked.connect(slot)
            btn_row.addWidget(b)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        areas = cfg.get("hazard_areas", _DEFAULT_HAZARD_AREAS)
        for a in areas:
            self._insert_row(a)

    # ------------------------------------------------------------------

    def _insert_row(self, area: dict):
        r = self.table.rowCount()
        self.table.insertRow(r)

        chk = QCheckBox()
        chk.setChecked(bool(area.get("enabled", True)))
        chk.setStyleSheet("margin-left:8px;")
        self.table.setCellWidget(r, 0, chk)

        name_item = QTableWidgetItem(str(area.get("name", "")))
        name_item.setData(Qt.ItemDataRole.UserRole, area)
        self.table.setItem(r, 1, name_item)

        color = area.get("color", "#888888")
        swatch = QPushButton()
        swatch.setFixedHeight(18)
        swatch.setEnabled(False)
        swatch.setStyleSheet(
            f"background-color:{color}; border:1px solid #555; border-radius:2px;"
        )
        self.table.setCellWidget(r, 2, swatch)

        self.table.setItem(
            r, 3, QTableWidgetItem(f"{len(area.get('vertices', []))} pt")
        )

    def _row_area(self, row: int) -> dict:
        item = self.table.item(row, 1)
        return dict(item.data(Qt.ItemDataRole.UserRole) or {}) if item else {}

    def _update_row(self, row: int, area: dict):
        self.table.item(row, 1).setText(area.get("name", ""))
        self.table.item(row, 1).setData(Qt.ItemDataRole.UserRole, area)
        color = area.get("color", "#888888")
        sw = self.table.cellWidget(row, 2)
        if sw:
            sw.setStyleSheet(
                f"background-color:{color}; border:1px solid #555; border-radius:2px;"
            )
        self.table.item(row, 3).setText(f"{len(area.get('vertices', []))} pt")

    def _add_area(self):
        dlg = _AreaEditDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._insert_row(dlg.result_area())

    def _edit_area(self):
        rows = list({i.row() for i in self.table.selectedItems()})
        if not rows:
            return
        row  = rows[0]
        area = self._row_area(row)
        dlg  = _AreaEditDialog(area=area, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_area = dlg.result_area()
            chk = self.table.cellWidget(row, 0)
            new_area["enabled"] = chk.isChecked() if chk else True
            self._update_row(row, new_area)

    def _remove_area(self):
        for r in sorted({i.row() for i in self.table.selectedItems()}, reverse=True):
            self.table.removeRow(r)

    def read(self) -> list:
        areas = []
        for r in range(self.table.rowCount()):
            area = dict(self._row_area(r))
            chk  = self.table.cellWidget(r, 0)
            area["enabled"] = chk.isChecked() if chk else True
            areas.append(area)
        return areas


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
    export_csv_requested   = Signal()
    export_oem_requested   = Signal(str)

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
        self.ha_tab    = HazardAreasTab(self._config)
        self.theme_tab = ThemeTab(self._config.get("visualization", {}).get("theme", {}))

        self.tabs.addTab(self.sc_tab,    "Spacecraft")
        self.tabs.addTab(self.fm_tab,    "Forces")
        self.tabs.addTab(self.gs_tab,    "Gnd Stations")
        self.tabs.addTab(self.man_tab,   "Maneuvers")
        self.tabs.addTab(self.ha_tab,    "Haz Areas")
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

        # Export CSV button
        export_row = QHBoxLayout()
        export_row.setContentsMargins(12, 0, 12, 10)
        self.export_btn = QPushButton("⬇  Export CSV")
        self.export_btn.setFixedHeight(28)
        self.export_btn.setObjectName("secondaryBtn")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_csv_requested)
        export_row.addWidget(self.export_btn)
        layout.addLayout(export_row)

        # OEM export row
        oem_row = QHBoxLayout()
        oem_row.setContentsMargins(12, 0, 12, 10)
        self._oem_frame_cb = QComboBox()
        for f in ["J2000", "MOD", "TOD", "ITRF"]:
            self._oem_frame_cb.addItem(f)
        self._oem_frame_cb.setFixedWidth(75)
        self.export_oem_btn = QPushButton("Export OEM")
        self.export_oem_btn.setFixedHeight(28)
        self.export_oem_btn.setObjectName("secondaryBtn")
        self.export_oem_btn.setEnabled(False)
        self.export_oem_btn.clicked.connect(
            lambda: self.export_oem_requested.emit(self._oem_frame_cb.currentText())
        )
        oem_row.addWidget(self._oem_frame_cb)
        oem_row.addWidget(self.export_oem_btn)
        layout.addLayout(oem_row)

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
        cfg["hazard_areas"]    = self.ha_tab.read()
        theme = self.theme_tab.current_theme()
        cfg.setdefault("visualization", {})["theme"] = theme
        return cfg

    def set_running(self, running: bool):
        self.run_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def set_export_enabled(self, enabled: bool):
        self.export_btn.setEnabled(enabled)

    def set_oem_enabled(self, enabled: bool):
        self.export_oem_btn.setEnabled(enabled)
