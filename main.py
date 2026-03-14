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


def _load_config(config_path: str) -> dict:
    import yaml
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # Resolve GMAT install path relative to the project root
    project_root = Path(__file__).parent
    gmat_path = cfg.get("gmat", {}).get("install_path", "./GMAT_R2025a")
    if not os.path.isabs(gmat_path):
        cfg.setdefault("gmat", {})["install_path"] = str(
            (project_root / gmat_path).resolve()
        )
    return cfg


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

    # Qt application – must be created before any Qt object
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("Orbit Analyzer")
    app.setOrganizationName("OrbitAnalyzer")

    from gui.app import MainWindow
    window = MainWindow(config)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
