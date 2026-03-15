"""
Orbit Analyzer – entry point.

Usage:
    python main.py [--config path/to/config.yaml]
"""

import sys
import os
import argparse
import logging
from pathlib import Path


def _setup_logging():
    import logging.handlers

    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler – INFO and above
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(fmt)

    # Rotating file handler – DEBUG and above (2 MB × 3 backups)
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / "orbit_analyzer.log"
    file_h = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_h.setLevel(logging.DEBUG)
    file_h.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(console)
    root.addHandler(file_h)

    logging.getLogger(__name__).info("Logging initialised – file: %s", log_file)


def _make_app_icon():
    """Draw a programmatic 256×256 app icon: space background, Earth, orbit ellipse, satellite."""
    import math, random
    from PySide6.QtGui import (
        QPixmap, QPainter, QColor, QRadialGradient, QLinearGradient,
        QPen, QBrush, QIcon, QConicalGradient,
    )
    from PySide6.QtCore import QPointF, QRectF, Qt

    S = 256
    cx, cy = S / 2, S / 2

    px = QPixmap(S, S)
    px.fill(QColor(0, 0, 0, 0))
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # ── Background: deep space radial gradient ─────────────────────────────
    bg = QRadialGradient(cx, cy, S * 0.72)
    bg.setColorAt(0.0, QColor(10, 14, 40))
    bg.setColorAt(1.0, QColor(0, 0, 8))
    p.fillRect(0, 0, S, S, QBrush(bg))

    # ── Stars ──────────────────────────────────────────────────────────────
    rng = random.Random(42)
    for _ in range(110):
        sx = rng.uniform(0, S)
        sy = rng.uniform(0, S)
        r  = rng.uniform(0.3, 1.2)
        a  = rng.randint(120, 255)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, a))
        p.drawEllipse(QPointF(sx, sy), r, r)

    # ── Orbit ellipse (drawn in two halves: behind / in-front of Earth) ────
    # Tilted ellipse: semi-axes 95×38 px, tilt 28°
    ea, eb   = 95, 38
    tilt_deg = 28
    tilt_rad = math.radians(tilt_deg)
    cos_t, sin_t = math.cos(tilt_rad), math.sin(tilt_rad)
    earth_r = 46   # Earth circle radius (px)

    def orbit_pt(angle_deg):
        a = math.radians(angle_deg)
        lx = ea * math.cos(a)
        ly = eb * math.sin(a)
        wx = cx + cos_t * lx - sin_t * ly
        wy = cy + sin_t * lx + cos_t * ly
        return wx, wy

    def is_behind(angle_deg):
        # point is "behind" Earth when local-y is positive (below centre before tilt)
        a = math.radians(angle_deg)
        return eb * math.sin(a) > 0

    orbit_color = QColor(0xcc, 0x00, 0x00)  # accent red

    # Behind-Earth segment (dashed, dim)
    pen_back = QPen(QColor(0x88, 0x00, 0x00, 160), 2.0, Qt.PenStyle.DashLine)
    pen_back.setDashPattern([4, 4])
    p.setPen(pen_back)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pts_back = [orbit_pt(a) for a in range(0, 361, 3) if is_behind(a)]
    for i in range(len(pts_back) - 1):
        p.drawLine(QPointF(*pts_back[i]), QPointF(*pts_back[i + 1]))

    # ── Earth: blue radial gradient with atmosphere ring ──────────────────
    # Atmosphere glow
    atm = QRadialGradient(cx, cy, earth_r + 10)
    atm.setColorAt(0.0,  QColor(30, 100, 200, 0))
    atm.setColorAt(0.75, QColor(30, 100, 200, 0))
    atm.setColorAt(1.0,  QColor(60, 140, 255, 100))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(atm))
    p.drawEllipse(QPointF(cx, cy), earth_r + 10, earth_r + 10)

    # Earth body
    earth_grad = QRadialGradient(cx - earth_r * 0.28, cy - earth_r * 0.28, earth_r * 1.4)
    earth_grad.setColorAt(0.0, QColor(60, 130, 220))
    earth_grad.setColorAt(0.5, QColor(25, 80, 160))
    earth_grad.setColorAt(1.0, QColor(5, 20, 60))
    p.setBrush(QBrush(earth_grad))
    p.drawEllipse(QPointF(cx, cy), earth_r, earth_r)

    # Terminator shadow on Earth
    shadow = QRadialGradient(cx + earth_r * 0.5, cy + earth_r * 0.3, earth_r * 1.1)
    shadow.setColorAt(0.0, QColor(0, 0, 0, 0))
    shadow.setColorAt(0.6, QColor(0, 0, 0, 0))
    shadow.setColorAt(1.0, QColor(0, 0, 0, 160))
    p.setBrush(QBrush(shadow))
    p.drawEllipse(QPointF(cx, cy), earth_r, earth_r)

    # ── In-front-of-Earth orbit segment (solid, bright) ───────────────────
    pen_front = QPen(orbit_color, 2.5, Qt.PenStyle.SolidLine)
    pen_front.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen_front)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pts_front = [orbit_pt(a) for a in range(0, 361, 3) if not is_behind(a)]
    for i in range(len(pts_front) - 1):
        p.drawLine(QPointF(*pts_front[i]), QPointF(*pts_front[i + 1]))

    # ── Satellite dot: glowing yellow-white ───────────────────────────────
    sat_angle = -35   # degrees on the orbit
    sx, sy = orbit_pt(sat_angle)

    # Outer glow
    glow = QRadialGradient(sx, sy, 11)
    glow.setColorAt(0.0, QColor(255, 240, 160, 200))
    glow.setColorAt(1.0, QColor(255, 200,  80,   0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(QPointF(sx, sy), 11, 11)

    # Core dot
    p.setBrush(QColor(255, 255, 220))
    p.drawEllipse(QPointF(sx, sy), 4, 4)

    p.end()
    return QIcon(px)


def _load_config(config_path: str) -> dict:
    import yaml
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    _setup_logging()

    parser = argparse.ArgumentParser(description="Orbit Analyzer (GMAT Python API)")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).parent / "config" / "default_config.yaml"),
        help="Path to YAML configuration file",
    )
    args = parser.parse_args()

    config_path = args.config
    if not Path(config_path).exists():
        print(f"Config not found: {config_path}")
        sys.exit(1)

    config = _load_config(config_path)

    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setApplicationName("Orbit Analyzer")
    app.setOrganizationName("OrbitAnalyzer")

    icon = _make_app_icon()
    app.setWindowIcon(icon)

    from gui.app import MainWindow
    window = MainWindow(config)
    window.setWindowIcon(icon)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
